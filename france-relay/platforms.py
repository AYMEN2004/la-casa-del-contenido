#!/usr/bin/env python3
"""
4-Platform Zero-Chrome Official Publishing & Live Stats Engine (`france-relay/platforms.py`).

Pure Python stdlib only — runs locally on the France PC so ALL channel tokens, uploads,
and analytics queries execute strictly from France:
  1. YouTube Data API v3         -> Resumable Upload (Draft / Schedule / Public) + Live Channel & Video Stats
  2. Meta Graph API (IG + FB)    -> Local Resumable Reels Upload (`rupload.facebook.com`) + Live Insights/Stats
  3. TikTok Content + Display API-> Inbox/Draft Upload (`video.upload`) + Live Followers & Video Stats
  4. Telegram Instant Status Ping-> Optional instant notification back to HQ Telegram group
"""

from __future__ import annotations

import hashlib
import http.client
import json
import math
import os
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

GRAPH_VER = "v21.0"
GRAPH_BASE = f"https://graph.facebook.com/{GRAPH_VER}"
YT_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
YT_TOKEN_URL = "https://oauth2.googleapis.com/token"
YT_API_BASE = "https://www.googleapis.com/youtube/v3"
YT_UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos"
YT_SCOPES = (
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
)

META_AUTH_URL = f"https://www.facebook.com/{GRAPH_VER}/dialog/oauth"
META_SCOPES = (
    "pages_show_list",
    "pages_read_engagement",
    "pages_manage_posts",
    "instagram_basic",
    "instagram_content_publish",
    "instagram_manage_insights",
)

TIKTOK_AUTH_URL = "https://www.tiktok.com/v2/auth/authorize/"
TIKTOK_TOKEN_URL = "https://open.tiktokapis.com/v2/oauth/token/"
TIKTOK_API_BASE = "https://open.tiktokapis.com/v2"
TIKTOK_SCOPES = (
    "user.info.basic",
    "user.info.stats",
    "video.list",
    "video.upload",
)

YT_CHUNK = 8 * 1024 * 1024
TT_CHUNK = 10 * 1024 * 1024  # 10 MB (TikTok requires 5 MB - 64 MB per chunk)


# ---------------------------------------------------------------------------
# Generic Stdlib Helpers
# ---------------------------------------------------------------------------

def atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def read_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _http_request(
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    form_data: dict[str, Any] | None = None,
    json_body: dict[str, Any] | None = None,
    timeout: int = 35,
) -> dict[str, Any]:
    hdrs = {"Accept": "application/json", **(headers or {})}
    raw_body: bytes | None = None
    if form_data is not None:
        raw_body = urllib.parse.urlencode({k: str(v) for k, v in form_data.items()}).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/x-www-form-urlencoded")
    elif json_body is not None:
        raw_body = json.dumps(json_body, ensure_ascii=False).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json; charset=UTF-8")

    req = urllib.request.Request(url, data=raw_body, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            txt = resp.read().decode("utf-8", errors="replace").strip()
            return json.loads(txt) if txt else {}
    except urllib.error.HTTPError as exc:
        err = exc.read().decode("utf-8", errors="replace")[:700]
        raise RuntimeError(f"HTTP {exc.code} ({urllib.parse.urlparse(url).netloc}): {err}") from exc


def _normalize_publish_at_utc(raw: str | None) -> str | None:
    s = (raw or "").strip()
    if not s:
        return None
    dt = datetime.fromisoformat(s.replace("Z", "+00:00")) if s.endswith("Z") else datetime.fromisoformat(s)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.now().astimezone().tzinfo)
    dt_utc = dt.astimezone(timezone.utc)
    if dt_utc <= datetime.now(timezone.utc):
        return None
    return dt_utc.strftime("%Y-%m-%dT%H:%M:%SZ")


def _safe_int(val: Any) -> int:
    try:
        return int(val or 0)
    except Exception:
        return 0


def _token_file(tokens_dir: Path, channel_slug: str, platform: str) -> Path:
    safe_ch = re.sub(r"[^a-zA-Z0-9_-]", "", channel_slug)
    return tokens_dir / safe_ch / f"{platform}.json"


# ---------------------------------------------------------------------------
# 1. YOUTUBE DATA API v3 (OAuth + Upload + Live Stats)
# ---------------------------------------------------------------------------

def youtube_auth_url(client_id: str, redirect_uri: str, state: str) -> str:
    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(YT_SCOPES),
        "access_type": "offline",
        "include_granted_scopes": "true",
        "prompt": "consent select_account",
        "state": state,
    }
    return f"{YT_AUTH_URL}?{urllib.parse.urlencode(params)}"


def youtube_exchange_code(
    code: str,
    channel_slug: str,
    client_id: str,
    client_secret: str,
    redirect_uri: str,
    tokens_dir: Path,
) -> dict[str, Any]:
    res = _http_request(
        "POST",
        YT_TOKEN_URL,
        form_data={
            "code": code,
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        },
    )
    access = str(res.get("access_token") or "").strip()
    if not access:
        raise RuntimeError(f"YouTube OAuth returned no access_token: {res}")

    tf = _token_file(tokens_dir, channel_slug, "youtube")
    prev = read_json(tf, {}) or {}
    refresh = str(res.get("refresh_token") or prev.get("refresh_token") or "").strip()

    info = _http_request(
        "GET",
        f"{YT_API_BASE}/channels?part=snippet,statistics,contentDetails&mine=true",
        headers={"Authorization": f"Bearer {access}"},
    )
    items = info.get("items") or []
    ch = items[0] if items else {}
    snip = ch.get("snippet") or {}
    stats = ch.get("statistics") or {}
    uploads_pl = ((ch.get("contentDetails") or {}).get("relatedPlaylists") or {}).get("uploads")

    stored = {
        "platform": "youtube",
        "channel_slug": channel_slug,
        "access_token": access,
        "refresh_token": refresh,
        "expires_at": int(time.time()) + int(res.get("expires_in") or 3600),
        "account_id": ch.get("id"),
        "account_name": snip.get("title") or channel_slug,
        "account_handle": snip.get("customUrl") or "",
        "uploads_playlist_id": uploads_pl,
        "subscribers": _safe_int(stats.get("subscriberCount")),
        "connected_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    atomic_write_json(tf, stored)
    return stored


def youtube_get_access_token(
    channel_slug: str,
    client_id: str,
    client_secret: str,
    tokens_dir: Path,
) -> tuple[str, dict[str, Any]]:
    tf = _token_file(tokens_dir, channel_slug, "youtube")
    tok = read_json(tf)
    if not isinstance(tok, dict):
        raise RuntimeError(f"YouTube is not connected on this France PC for '{channel_slug}'.")
    now = int(time.time())
    access = str(tok.get("access_token") or "").strip()
    if access and int(tok.get("expires_at") or 0) > now + 120:
        return access, tok

    refresh = str(tok.get("refresh_token") or "").strip()
    if not refresh:
        raise RuntimeError(f"YouTube token expired for '{channel_slug}' (no refresh_token). Click Connect YouTube again.")
    ref = _http_request(
        "POST",
        YT_TOKEN_URL,
        form_data={
            "client_id": client_id,
            "client_secret": client_secret,
            "refresh_token": refresh,
            "grant_type": "refresh_token",
        },
    )
    new_access = str(ref.get("access_token") or "").strip()
    if not new_access:
        raise RuntimeError(f"YouTube token refresh failed: {ref}")
    tok["access_token"] = new_access
    tok["expires_at"] = now + int(ref.get("expires_in") or 3600)
    atomic_write_json(tf, tok)
    return new_access, tok


def youtube_upload_video(
    channel_slug: str,
    video_path: Path,
    title: str,
    description: str,
    hashtags: list[str],
    *,
    privacy: str = "private",
    publish_at: str | None = None,
    category_id: str = "15",
    client_id: str,
    client_secret: str,
    tokens_dir: Path,
) -> dict[str, Any]:
    access, _ = youtube_get_access_token(channel_slug, client_id, client_secret, tokens_dir)
    mp4 = Path(video_path)
    total = mp4.stat().st_size

    priv = (privacy or "private").strip().lower()
    if priv not in ("private", "unlisted", "public"):
        priv = "private"
    sched = _normalize_publish_at_utc(publish_at)
    if sched:
        priv = "private"

    clean_title = (title or mp4.stem).strip()
    if "#shorts" not in clean_title.lower() and len(clean_title) <= 91:
        clean_title = f"{clean_title} #shorts"
    clean_title = clean_title[:100]

    tags = [str(t).strip().lstrip("#") for t in (hashtags or []) if str(t).strip()]
    if "shorts" not in [t.lower() for t in tags]:
        tags.append("shorts")

    status_obj: dict[str, Any] = {"privacyStatus": priv, "selfDeclaredMadeForKids": False}
    if sched:
        status_obj["publishAt"] = sched

    meta_bytes = json.dumps(
        {
            "snippet": {
                "title": clean_title,
                "description": (description or clean_title)[:4900],
                "tags": tags[:20],
                "categoryId": category_id,
                "defaultLanguage": "en",
            },
            "status": status_obj,
        },
        ensure_ascii=False,
    ).encode("utf-8")

    init_req = urllib.request.Request(
        f"{YT_UPLOAD_URL}?uploadType=resumable&part=snippet,status",
        data=meta_bytes,
        headers={
            "Authorization": f"Bearer {access}",
            "Content-Type": "application/json; charset=UTF-8",
            "X-Upload-Content-Length": str(total),
            "X-Upload-Content-Type": "video/mp4",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(init_req, timeout=30) as resp:
            upload_uri = resp.headers.get("Location") or resp.headers.get("location")
    except urllib.error.HTTPError as exc:
        err = exc.read().decode("utf-8", errors="replace")[:500]
        raise RuntimeError(f"YouTube upload init HTTP {exc.code}: {err}") from exc

    if not upload_uri:
        raise RuntimeError("YouTube resumable upload returned no Location URI.")

    parsed = urllib.parse.urlparse(upload_uri)
    path_q = parsed.path + (f"?{parsed.query}" if parsed.query else "")
    ssl_ctx = ssl.create_default_context()

    offset = 0
    resp_json: dict[str, Any] = {}
    with mp4.open("rb") as fh:
        while offset < total:
            fh.seek(offset)
            chunk = fh.read(YT_CHUNK)
            if not chunk:
                break
            end_b = offset + len(chunk) - 1
            headers = {
                "Authorization": f"Bearer {access}",
                "Content-Length": str(len(chunk)),
                "Content-Type": "video/mp4",
                "Content-Range": f"bytes {offset}-{end_b}/{total}",
            }
            for attempt in range(3):
                conn = http.client.HTTPSConnection(parsed.netloc, timeout=180, context=ssl_ctx)
                try:
                    conn.request("PUT", path_q, body=chunk, headers=headers)
                    resp = conn.getresponse()
                    raw_body = resp.read().decode("utf-8", errors="replace")
                    if resp.status in (200, 201):
                        resp_json = json.loads(raw_body) if raw_body.strip() else {}
                        offset = total
                        break
                    if resp.status == 308:
                        rng = resp.getheader("Range") or ""
                        m = re.search(r"bytes=0-(\d+)", rng)
                        offset = int(m.group(1)) + 1 if m else end_b + 1
                        break
                    if resp.status in (500, 502, 503, 504) and attempt < 2:
                        time.sleep(2 * (attempt + 1))
                        continue
                    raise RuntimeError(f"YouTube chunk HTTP {resp.status}: {raw_body[:400]}")
                finally:
                    conn.close()

    vid_id = str(resp_json.get("id") or "").strip()
    if not vid_id:
        raise RuntimeError(f"YouTube upload returned no video ID: {resp_json}")
    mode_lbl = f"scheduled ({sched})" if sched else f"{priv}_api"
    return {
        "ok": True,
        "platform": "youtube",
        "origin": "france_relay",
        "mode": mode_lbl,
        "video_id": vid_id,
        "post_url": f"https://youtube.com/shorts/{vid_id}",
        "studio_url": f"https://studio.youtube.com/video/{vid_id}/edit",
    }


def youtube_fetch_stats(
    channel_slug: str,
    client_id: str,
    client_secret: str,
    tokens_dir: Path,
) -> dict[str, Any]:
    access, _ = youtube_get_access_token(channel_slug, client_id, client_secret, tokens_dir)
    hdrs = {"Authorization": f"Bearer {access}"}
    ch_res = _http_request("GET", f"{YT_API_BASE}/channels?part=snippet,statistics,contentDetails&mine=true", headers=hdrs)
    items = ch_res.get("items") or []
    if not items:
        return {"ok": False, "error": "No YouTube channel found on connected account"}
    ch = items[0]
    snip = ch.get("snippet") or {}
    stats = ch.get("statistics") or {}
    uploads_pl = ((ch.get("contentDetails") or {}).get("relatedPlaylists") or {}).get("uploads")

    recent_videos: list[dict[str, Any]] = []
    if uploads_pl:
        pl_res = _http_request(
            "GET",
            f"{YT_API_BASE}/playlistItems?part=contentDetails&playlistId={urllib.parse.quote(uploads_pl)}&maxResults=12",
            headers=hdrs,
        )
        vid_ids = [
            it["contentDetails"]["videoId"]
            for it in (pl_res.get("items") or [])
            if (it.get("contentDetails") or {}).get("videoId")
        ]
        if vid_ids:
            v_res = _http_request(
                "GET",
                f"{YT_API_BASE}/videos?part=snippet,statistics&id={','.join(vid_ids)}",
                headers=hdrs,
            )
            for v in v_res.get("items") or []:
                vs = v.get("statistics") or {}
                vsn = v.get("snippet") or {}
                recent_videos.append(
                    {
                        "id": v.get("id"),
                        "title": vsn.get("title", ""),
                        "published_at": vsn.get("publishedAt", ""),
                        "views": _safe_int(vs.get("viewCount")),
                        "likes": _safe_int(vs.get("likeCount")),
                        "comments": _safe_int(vs.get("commentCount")),
                        "url": f"https://youtube.com/shorts/{v.get('id')}",
                    }
                )

    return {
        "ok": True,
        "account_name": snip.get("title", ""),
        "account_handle": snip.get("customUrl", ""),
        "subscribers": _safe_int(stats.get("subscriberCount")),
        "total_views": _safe_int(stats.get("viewCount")),
        "video_count": _safe_int(stats.get("videoCount")),
        "recent_videos": recent_videos,
    }


# ---------------------------------------------------------------------------
# 2. META GRAPH API — INSTAGRAM REELS + FACEBOOK REELS (1 OAuth -> Both!)
# ---------------------------------------------------------------------------

def meta_auth_url(app_id: str, redirect_uri: str, state: str) -> str:
    params = {
        "client_id": app_id,
        "redirect_uri": redirect_uri,
        "state": state,
        "response_type": "code",
        "scope": ",".join(META_SCOPES),
    }
    return f"{META_AUTH_URL}?{urllib.parse.urlencode(params)}"


def meta_exchange_code(
    code: str,
    channel_slug: str,
    app_id: str,
    app_secret: str,
    redirect_uri: str,
    tokens_dir: Path,
) -> dict[str, Any]:
    # 1. Exchange code -> short-lived user token
    short_url = f"{GRAPH_BASE}/oauth/access_token?" + urllib.parse.urlencode(
        {
            "client_id": app_id,
            "client_secret": app_secret,
            "redirect_uri": redirect_uri,
            "code": code,
        }
    )
    short_res = _http_request("GET", short_url)
    user_tok = str(short_res.get("access_token") or "").strip()
    if not user_tok:
        raise RuntimeError(f"Meta OAuth returned no access_token: {short_res}")

    # 2. Upgrade -> 60-day long-lived user token (Page tokens derived from this NEVER expire!)
    ll_url = f"{GRAPH_BASE}/oauth/access_token?" + urllib.parse.urlencode(
        {
            "grant_type": "fb_exchange_token",
            "client_id": app_id,
            "client_secret": app_secret,
            "fb_exchange_token": user_tok,
        }
    )
    try:
        ll_res = _http_request("GET", ll_url)
        if ll_res.get("access_token"):
            user_tok = str(ll_res["access_token"]).strip()
    except Exception:
        pass

    # 3. Discover Facebook Pages + linked Instagram Business/Creator accounts
    fields = "id,name,access_token,fan_count,followers_count,instagram_business_account{id,username,followers_count,media_count}"
    pages_res = _http_request(
        "GET",
        f"{GRAPH_BASE}/me/accounts?" + urllib.parse.urlencode({"fields": fields, "access_token": user_tok, "limit": "50"}),
    )
    pages_raw = pages_res.get("data") or []
    pages_clean: list[dict[str, Any]] = []
    for pg in pages_raw:
        ig = pg.get("instagram_business_account") or {}
        pages_clean.append(
            {
                "page_id": pg.get("id"),
                "page_name": pg.get("name"),
                "page_access_token": pg.get("access_token"),
                "ig_user_id": ig.get("id"),
                "ig_username": ig.get("username"),
            }
        )

    chosen = next((p for p in pages_clean if p.get("ig_user_id")), pages_clean[0] if pages_clean else {})
    stored = {
        "platform": "meta",
        "channel_slug": channel_slug,
        "user_access_token": user_tok,
        "page_id": chosen.get("page_id"),
        "page_name": chosen.get("page_name"),
        "page_access_token": chosen.get("page_access_token"),
        "ig_user_id": chosen.get("ig_user_id"),
        "ig_username": chosen.get("ig_username"),
        "available_pages": [
            {
                "page_id": p["page_id"],
                "page_name": p["page_name"],
                "ig_user_id": p["ig_user_id"],
                "ig_username": p["ig_username"],
                "page_access_token": p["page_access_token"],
            }
            for p in pages_clean
        ],
        "connected_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    atomic_write_json(_token_file(tokens_dir, channel_slug, "meta"), stored)
    return stored


def meta_select_page(channel_slug: str, page_id: str, tokens_dir: Path) -> dict[str, Any]:
    tf = _token_file(tokens_dir, channel_slug, "meta")
    tok = read_json(tf)
    if not isinstance(tok, dict):
        raise RuntimeError(f"Meta is not connected yet for '{channel_slug}'.")
    match = next((p for p in (tok.get("available_pages") or []) if str(p.get("page_id")) == str(page_id)), None)
    if not match:
        raise ValueError(f"Page ID '{page_id}' not found in connected Meta pages.")
    tok["page_id"] = match["page_id"]
    tok["page_name"] = match["page_name"]
    tok["page_access_token"] = match["page_access_token"]
    tok["ig_user_id"] = match.get("ig_user_id")
    tok["ig_username"] = match.get("ig_username")
    atomic_write_json(tf, tok)
    return tok


def _rupload_local_mp4(upload_url: str, access_token: str, video_path: Path) -> dict[str, Any]:
    """Stream local `.mp4` directly to Meta's `rupload.facebook.com` without needing S3/public URL!"""
    mp4 = Path(video_path)
    total = mp4.stat().st_size
    parsed = urllib.parse.urlparse(upload_url)
    path_q = parsed.path + (f"?{parsed.query}" if parsed.query else "")
    ssl_ctx = ssl.create_default_context()
    conn = http.client.HTTPSConnection(parsed.netloc, timeout=300, context=ssl_ctx)
    try:
        conn.putrequest("POST", path_q)
        conn.putheader("Authorization", f"OAuth {access_token}")
        conn.putheader("offset", "0")
        conn.putheader("file_size", str(total))
        conn.putheader("Content-Length", str(total))
        conn.putheader("Content-Type", "application/octet-stream")
        conn.endheaders()
        with mp4.open("rb") as fh:
            while True:
                buf = fh.read(2 * 1024 * 1024)
                if not buf:
                    break
                conn.send(buf)
        resp = conn.getresponse()
        raw = resp.read().decode("utf-8", errors="replace")
        if resp.status not in (200, 201):
            raise RuntimeError(f"Meta rupload HTTP {resp.status}: {raw[:500]}")
        return json.loads(raw) if raw.strip() else {"ok": True}
    finally:
        conn.close()


def instagram_upload_reel(
    channel_slug: str,
    video_path: Path,
    caption: str,
    tokens_dir: Path,
) -> dict[str, Any]:
    tok = read_json(_token_file(tokens_dir, channel_slug, "meta"))
    if not isinstance(tok, dict) or not tok.get("ig_user_id") or not tok.get("page_access_token"):
        raise RuntimeError(f"Instagram Business/Creator account is not linked via Meta for '{channel_slug}'.")
    ig_id = str(tok["ig_user_id"])
    page_tok = str(tok["page_access_token"])

    # Step 1: Initialize Resumable Reels container
    init = _http_request(
        "POST",
        f"{GRAPH_BASE}/{ig_id}/media",
        form_data={
            "media_type": "REELS",
            "upload_type": "resumable",
            "caption": (caption or "")[:2100],
            "share_to_feed": "true",
            "access_token": page_tok,
        },
    )
    container_id = str(init.get("id") or "").strip()
    upload_uri = str(init.get("uri") or f"https://rupload.facebook.com/ig-api-upload/{GRAPH_VER}/{container_id}")
    if not container_id:
        raise RuntimeError(f"IG Reel init returned no container id: {init}")

    # Step 2: Stream local .mp4 binary directly to rupload.facebook.com
    _rupload_local_mp4(upload_uri, page_tok, video_path)

    # Step 3: Poll processing status until FINISHED (up to 3 min)
    deadline = time.time() + 180
    status_code = ""
    while time.time() < deadline:
        st = _http_request(
            "GET",
            f"{GRAPH_BASE}/{container_id}?" + urllib.parse.urlencode({"fields": "status_code,status", "access_token": page_tok}),
        )
        status_code = str(st.get("status_code") or "").upper()
        if status_code == "FINISHED":
            break
        if status_code in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram processing failed ({status_code}): {st}")
        time.sleep(5)
    if status_code != "FINISHED":
        raise RuntimeError(f"Instagram Reel container did not finish processing in 180s (last={status_code}).")

    # Step 4: Publish container
    pub = _http_request(
        "POST",
        f"{GRAPH_BASE}/{ig_id}/media_publish",
        form_data={"creation_id": container_id, "access_token": page_tok},
    )
    media_id = str(pub.get("id") or "")
    permalink = ""
    if media_id:
        try:
            pm = _http_request(
                "GET",
                f"{GRAPH_BASE}/{media_id}?" + urllib.parse.urlencode({"fields": "permalink", "access_token": page_tok}),
            )
            permalink = str(pm.get("permalink") or "")
        except Exception:
            pass
    return {
        "ok": True,
        "platform": "instagram",
        "origin": "france_relay",
        "mode": "reel_api",
        "media_id": media_id,
        "post_url": permalink or f"https://www.instagram.com/{tok.get('ig_username') or ''}/reels/",
    }


def facebook_upload_reel(
    channel_slug: str,
    video_path: Path,
    caption: str,
    *,
    draft_mode: bool = False,
    publish_at: str | None = None,
    tokens_dir: Path,
) -> dict[str, Any]:
    tok = read_json(_token_file(tokens_dir, channel_slug, "meta"))
    if not isinstance(tok, dict) or not tok.get("page_id") or not tok.get("page_access_token"):
        raise RuntimeError(f"Facebook Page is not connected via Meta for '{channel_slug}'.")
    page_id = str(tok["page_id"])
    page_tok = str(tok["page_access_token"])

    # Step 1: Start Facebook Reel upload
    start = _http_request(
        "POST",
        f"{GRAPH_BASE}/{page_id}/video_reels",
        form_data={"upload_phase": "start", "access_token": page_tok},
    )
    video_id = str(start.get("video_id") or "").strip()
    upload_url = str(start.get("upload_url") or f"https://rupload.facebook.com/video-upload/{GRAPH_VER}/{video_id}")
    if not video_id:
        raise RuntimeError(f"Facebook Reel start returned no video_id: {start}")

    # Step 2: Stream local .mp4 binary
    _rupload_local_mp4(upload_url, page_tok, video_path)

    # Step 3: Finish (DRAFT, SCHEDULED, or PUBLISHED)
    finish_data: dict[str, Any] = {
        "upload_phase": "finish",
        "video_id": video_id,
        "description": (caption or "")[:2100],
        "access_token": page_tok,
    }
    sched = _normalize_publish_at_utc(publish_at)
    if sched:
        ts = int(datetime.fromisoformat(sched.replace("Z", "+00:00")).timestamp())
        finish_data["video_state"] = "SCHEDULED"
        finish_data["scheduled_publish_time"] = str(ts)
        mode_lbl = f"scheduled ({sched})"
    elif draft_mode:
        finish_data["video_state"] = "DRAFT"
        mode_lbl = "draft_api"
    else:
        finish_data["video_state"] = "PUBLISHED"
        mode_lbl = "reel_api"

    fin = _http_request("POST", f"{GRAPH_BASE}/{page_id}/video_reels", form_data=finish_data)
    if not fin.get("success", True) and fin.get("error"):
        raise RuntimeError(f"Facebook Reel finish error: {fin}")
    return {
        "ok": True,
        "platform": "facebook",
        "origin": "france_relay",
        "mode": mode_lbl,
        "video_id": video_id,
        "post_url": f"https://www.facebook.com/reel/{video_id}",
    }


def meta_fetch_stats(channel_slug: str, tokens_dir: Path) -> dict[str, Any]:
    tok = read_json(_token_file(tokens_dir, channel_slug, "meta"))
    if not isinstance(tok, dict) or not tok.get("page_access_token"):
        return {"ok": False, "error": "Not connected"}
    page_tok = str(tok["page_access_token"])
    out: dict[str, Any] = {"ok": True, "instagram": None, "facebook": None}

    if tok.get("ig_user_id"):
        ig_id = str(tok["ig_user_id"])
        try:
            prof = _http_request(
                "GET",
                f"{GRAPH_BASE}/{ig_id}?" + urllib.parse.urlencode({"fields": "username,followers_count,media_count", "access_token": page_tok}),
            )
            media_res = _http_request(
                "GET",
                f"{GRAPH_BASE}/{ig_id}/media?" + urllib.parse.urlencode(
                    {"fields": "id,caption,permalink,timestamp,like_count,comments_count,media_product_type", "limit": "10", "access_token": page_tok}
                ),
            )
            vids: list[dict[str, Any]] = []
            for m in media_res.get("data") or []:
                views = 0
                try:
                    ins = _http_request(
                        "GET",
                        f"{GRAPH_BASE}/{m['id']}/insights?" + urllib.parse.urlencode({"metric": "views,plays", "access_token": page_tok}),
                    )
                    for item in ins.get("data") or []:
                        vals = item.get("values") or []
                        if vals:
                            views = max(views, _safe_int(vals[0].get("value")))
                except Exception:
                    pass
                vids.append(
                    {
                        "id": m.get("id"),
                        "title": str(m.get("caption") or "")[:70],
                        "published_at": m.get("timestamp", ""),
                        "views": views,
                        "likes": _safe_int(m.get("like_count")),
                        "comments": _safe_int(m.get("comments_count")),
                        "url": m.get("permalink", ""),
                    }
                )
            out["instagram"] = {
                "ok": True,
                "account_name": prof.get("username", tok.get("ig_username", "")),
                "followers": _safe_int(prof.get("followers_count")),
                "video_count": _safe_int(prof.get("media_count")),
                "total_views": sum(v["views"] for v in vids),
                "recent_videos": vids,
            }
        except Exception as exc:
            out["instagram"] = {"ok": False, "error": str(exc)[:220]}

    if tok.get("page_id"):
        pg_id = str(tok["page_id"])
        try:
            pg = _http_request(
                "GET",
                f"{GRAPH_BASE}/{pg_id}?" + urllib.parse.urlencode({"fields": "name,followers_count,fan_count", "access_token": page_tok}),
            )
            out["facebook"] = {
                "ok": True,
                "account_name": pg.get("name", tok.get("page_name", "")),
                "followers": _safe_int(pg.get("followers_count") or pg.get("fan_count")),
            }
        except Exception as exc:
            out["facebook"] = {"ok": False, "error": str(exc)[:220]}

    return out


# ---------------------------------------------------------------------------
# 3. TIKTOK CONTENT POSTING API (Inbox/Draft) + DISPLAY API (Live Stats)
# ---------------------------------------------------------------------------

def tiktok_auth_url(client_key: str, redirect_uri: str, state: str, *, include_direct_publish: bool = False) -> str:
    scopes = list(TIKTOK_SCOPES)
    if include_direct_publish:
        scopes.append("video.publish")
    params = {
        "client_key": client_key,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": ",".join(scopes),
        "state": state,
    }
    return f"{TIKTOK_AUTH_URL}?{urllib.parse.urlencode(params)}"


def tiktok_exchange_code(
    code: str,
    channel_slug: str,
    client_key: str,
    client_secret: str,
    redirect_uri: str,
    tokens_dir: Path,
) -> dict[str, Any]:
    res = _http_request(
        "POST",
        TIKTOK_TOKEN_URL,
        form_data={
            "client_key": client_key,
            "client_secret": client_secret,
            "code": code,
            "grant_type": "authorization_code",
            "redirect_uri": redirect_uri,
        },
    )
    access = str(res.get("access_token") or "").strip()
    if not access:
        raise RuntimeError(f"TikTok OAuth returned no access_token: {res}")

    account_name = channel_slug
    username = ""
    followers = 0
    try:
        uinfo = _http_request(
            "GET",
            f"{TIKTOK_API_BASE}/user/info/?fields=open_id,display_name,username,follower_count",
            headers={"Authorization": f"Bearer {access}"},
        )
        u = (uinfo.get("data") or {}).get("user") or {}
        account_name = u.get("display_name") or u.get("username") or channel_slug
        username = u.get("username") or ""
        followers = _safe_int(u.get("follower_count"))
    except Exception:
        pass

    stored = {
        "platform": "tiktok",
        "channel_slug": channel_slug,
        "open_id": res.get("open_id"),
        "access_token": access,
        "refresh_token": str(res.get("refresh_token") or ""),
        "scope": str(res.get("scope") or ""),
        "expires_at": int(time.time()) + int(res.get("expires_in") or 86400),
        "refresh_expires_at": int(time.time()) + int(res.get("refresh_expires_in") or 31536000),
        "account_name": account_name,
        "account_handle": f"@{username}" if username and not username.startswith("@") else username,
        "followers": followers,
        "connected_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    atomic_write_json(_token_file(tokens_dir, channel_slug, "tiktok"), stored)
    return stored


def tiktok_get_access_token(
    channel_slug: str,
    client_key: str,
    client_secret: str,
    tokens_dir: Path,
) -> tuple[str, dict[str, Any]]:
    tf = _token_file(tokens_dir, channel_slug, "tiktok")
    tok = read_json(tf)
    if not isinstance(tok, dict):
        raise RuntimeError(f"TikTok is not connected on this France PC for '{channel_slug}'.")
    now = int(time.time())
    access = str(tok.get("access_token") or "").strip()
    if access and int(tok.get("expires_at") or 0) > now + 300:
        return access, tok

    refresh = str(tok.get("refresh_token") or "").strip()
    if not refresh:
        raise RuntimeError(f"TikTok token expired for '{channel_slug}'. Reconnect TikTok.")
    ref = _http_request(
        "POST",
        TIKTOK_TOKEN_URL,
        form_data={
            "client_key": client_key,
            "client_secret": client_secret,
            "grant_type": "refresh_token",
            "refresh_token": refresh,
        },
    )
    new_access = str(ref.get("access_token") or "").strip()
    if not new_access:
        raise RuntimeError(f"TikTok refresh failed: {ref}")
    tok["access_token"] = new_access
    if ref.get("refresh_token"):
        tok["refresh_token"] = str(ref["refresh_token"])
    tok["expires_at"] = now + int(ref.get("expires_in") or 86400)
    atomic_write_json(tf, tok)
    return new_access, tok


def tiktok_upload_video(
    channel_slug: str,
    video_path: Path,
    caption: str,
    *,
    client_key: str,
    client_secret: str,
    tokens_dir: Path,
    direct_post: bool = False,
) -> dict[str, Any]:
    """
    Upload local `.mp4` directly to TikTok Inbox/Drafts (`video.upload`) in clean chunks (0 Chrome!).
    The French phone receives a native TikTok notification to review & tap Post.
    """
    access, tok = tiktok_get_access_token(channel_slug, client_key, client_secret, tokens_dir)
    mp4 = Path(video_path)
    total = mp4.stat().st_size

    # TikTok requires chunk_size == video_size for files <= 10 MB; otherwise 10 MB chunks (last chunk absorbs remainder)
    if total <= TT_CHUNK:
        chunk_size = total
        total_chunks = 1
    else:
        chunk_size = TT_CHUNK
        total_chunks = max(1, total // chunk_size)

    endpoint = (
        f"{TIKTOK_API_BASE}/post/publish/video/init/"
        if direct_post and "video.publish" in str(tok.get("scope") or "")
        else f"{TIKTOK_API_BASE}/post/publish/inbox/video/init/"
    )
    payload: dict[str, Any] = {
        "source_info": {
            "source": "FILE_UPLOAD",
            "video_size": total,
            "chunk_size": chunk_size,
            "total_chunk_count": total_chunks,
        }
    }
    if endpoint.endswith("/publish/video/init/"):
        payload["post_info"] = {
            "title": (caption or "")[:2000],
            "privacy_level": "SELF_ONLY",
        }

    init = _http_request(
        "POST",
        endpoint,
        headers={"Authorization": f"Bearer {access}", "Content-Type": "application/json; charset=UTF-8"},
        json_body=payload,
    )
    err_obj = init.get("error") or {}
    if err_obj.get("code") and err_obj.get("code") != "ok":
        raise RuntimeError(f"TikTok init error ({err_obj.get('code')}): {err_obj.get('message')}")
    data = init.get("data") or {}
    upload_url = str(data.get("upload_url") or "").strip()
    publish_id = str(data.get("publish_id") or "").strip()
    if not upload_url:
        raise RuntimeError(f"TikTok init returned no upload_url: {init}")

    parsed = urllib.parse.urlparse(upload_url)
    path_q = parsed.path + (f"?{parsed.query}" if parsed.query else "")
    ssl_ctx = ssl.create_default_context()

    with mp4.open("rb") as fh:
        for idx in range(total_chunks):
            start = idx * chunk_size
            read_len = (total - start) if idx == total_chunks - 1 else chunk_size
            fh.seek(start)
            buf = fh.read(read_len)
            end = start + len(buf) - 1
            conn = http.client.HTTPSConnection(parsed.netloc, timeout=180, context=ssl_ctx)
            try:
                conn.request(
                    "PUT",
                    path_q,
                    body=buf,
                    headers={
                        "Content-Type": "video/mp4",
                        "Content-Length": str(len(buf)),
                        "Content-Range": f"bytes {start}-{end}/{total}",
                    },
                )
                resp = conn.getresponse()
                raw = resp.read().decode("utf-8", errors="replace")
                if resp.status not in (200, 201, 206):
                    raise RuntimeError(f"TikTok chunk {idx + 1}/{total_chunks} HTTP {resp.status}: {raw[:400]}")
            finally:
                conn.close()

    return {
        "ok": True,
        "platform": "tiktok",
        "origin": "france_relay",
        "mode": "inbox_draft_api" if "/inbox/" in endpoint else "direct_api",
        "publish_id": publish_id,
        "post_url": "https://www.tiktok.com/tiktokstudio/content",
        "note": "Sent straight to TikTok Inbox/Drafts on the France phone — tap notification to post!",
    }


def tiktok_fetch_stats(
    channel_slug: str,
    client_key: str,
    client_secret: str,
    tokens_dir: Path,
) -> dict[str, Any]:
    access, tok = tiktok_get_access_token(channel_slug, client_key, client_secret, tokens_dir)
    hdrs = {"Authorization": f"Bearer {access}"}
    u_res = _http_request(
        "GET",
        f"{TIKTOK_API_BASE}/user/info/?fields=display_name,username,follower_count,likes_count,video_count",
        headers=hdrs,
    )
    u = (u_res.get("data") or {}).get("user") or {}

    vids: list[dict[str, Any]] = []
    try:
        v_res = _http_request(
            "POST",
            f"{TIKTOK_API_BASE}/video/list/?fields=id,title,view_count,like_count,comment_count,share_count,share_url,create_time",
            headers={**hdrs, "Content-Type": "application/json"},
            json_body={"max_count": 12},
        )
        for v in (v_res.get("data") or {}).get("videos") or []:
            vids.append(
                {
                    "id": v.get("id"),
                    "title": str(v.get("title") or "")[:70],
                    "views": _safe_int(v.get("view_count")),
                    "likes": _safe_int(v.get("like_count")),
                    "comments": _safe_int(v.get("comment_count")),
                    "shares": _safe_int(v.get("share_count")),
                    "url": v.get("share_url", ""),
                }
            )
    except Exception:
        pass

    return {
        "ok": True,
        "account_name": u.get("display_name") or tok.get("account_name", ""),
        "account_handle": f"@{u['username']}" if u.get("username") else tok.get("account_handle", ""),
        "followers": _safe_int(u.get("follower_count")),
        "total_likes": _safe_int(u.get("likes_count")),
        "video_count": _safe_int(u.get("video_count")),
        "total_views": sum(v["views"] for v in vids),
        "recent_videos": vids,
    }


# ---------------------------------------------------------------------------
# 4. OPTIONAL TELEGRAM INSTANT NOTIFICATION PING
# ---------------------------------------------------------------------------

def send_telegram_ping(bot_token: str, chat_id: str | int, text: str, thread_id: int | None = None) -> bool:
    tok = (bot_token or "").strip()
    cid = str(chat_id or "").strip()
    if not tok or not cid:
        return False
    body: dict[str, Any] = {"chat_id": int(cid) if cid.lstrip("-").isdigit() else cid, "text": text[:3900]}
    if thread_id:
        body["message_thread_id"] = int(thread_id)
    try:
        _http_request("POST", f"https://api.telegram.org/bot{tok}/sendMessage", json_body=body, timeout=15)
        return True
    except Exception:
        return False
