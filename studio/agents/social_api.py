#!/usr/bin/env python3
"""
Zero-Chrome Direct Social Publishing API Hub (`studio/agents/social_api.py`).

One Master Studio App (`Client ID` + `Client Secret` in git-ignored `studio/.env`) serves
UNLIMITED channels cleanly via isolated per-channel OAuth tokens saved in:
    `studio/state/tokens/<channel_slug>/<platform>.json`

Stage 1 (Active):
  - YouTube Data API v3 (OAuth 2.0 + Auto-Refresh + Resumable Chunked Video Upload)
    Supports `private` (Safe Draft), `unlisted`, `public`, and `scheduled` (`publishAt`).
Stage 2 (Plug-in Ready):
  - Meta Graph API (Instagram Reels + Facebook Reels via `rupload.facebook.com`)
Stage 3 (Plug-in Ready):
  - TikTok Content Posting API (Draft/Inbox mode via `video.upload`)

Pure Python stdlib only (`urllib`, `http.client`, `json`, `secrets`) — zero heavy SDK bloat!
"""

from __future__ import annotations

import http.client
import json
import os
import re
import secrets
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from bus import QuotaLimitReached, get_channel_config, load_studio_config

STUDIO_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = STUDIO_DIR / ".env"
TOKENS_DIR = STUDIO_DIR / "state" / "tokens"

ALLOWED_ENV_KEYS = {
    "YOUTUBE_CLIENT_ID",
    "YOUTUBE_CLIENT_SECRET",
    "META_APP_ID",
    "META_APP_SECRET",
    "TIKTOK_CLIENT_KEY",
    "TIKTOK_CLIENT_SECRET",
}

YOUTUBE_AUTH_ENDPOINT = "https://accounts.google.com/o/oauth2/v2/auth"
YOUTUBE_TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"
YOUTUBE_CHANNELS_ENDPOINT = "https://www.googleapis.com/youtube/v3/channels"
YOUTUBE_UPLOAD_ENDPOINT = "https://www.googleapis.com/upload/youtube/v3/videos"
YOUTUBE_SCOPES = (
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
)

CHUNK_SIZE_BYTES = 8 * 1024 * 1024  # 8 MB (multiple of 256 KB required by Google Resumable Upload)

_TOKEN_LOCK = threading.Lock()
_OAUTH_STATES: dict[str, dict[str, Any]] = {}
_OAUTH_STATE_TTL_SEC = 900  # 15 minutes


# ---------------------------------------------------------------------------
# Safe Local `.env` Management (NEVER logs or exposes raw secrets!)
# ---------------------------------------------------------------------------

def load_studio_env(path: Path = ENV_PATH) -> dict[str, str]:
    vals: dict[str, str] = {}
    if path.exists():
        for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip()
            v = v.strip().strip('"').strip("'")
            if k:
                vals[k] = v
    return vals


def get_env_value(key: str) -> str:
    env_map = load_studio_env()
    val = env_map.get(key)
    if val is not None and val.strip():
        return val.strip()
    return os.environ.get(key, "").strip()


def mask_value(val: str) -> str:
    s = (val or "").strip()
    if not s:
        return ""
    if len(s) <= 10:
        return s[:2] + "•" * max(4, len(s) - 2)
    return f"{s[:6]}••••{s[-6:]}"


def save_studio_env_keys(updates: dict[str, str], path: Path = ENV_PATH) -> dict[str, bool]:
    """Safely update allowlisted API credential keys inside local git-ignored `studio/.env`."""
    clean_updates: dict[str, str] = {}
    for k, v in updates.items():
        if k not in ALLOWED_ENV_KEYS:
            raise ValueError(f"Unsupported credential key: {k}")
        clean_updates[k] = str(v or "").strip().replace("\r", "").replace("\n", "")

    with _TOKEN_LOCK:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines() if path.exists() else []
        remaining = dict(clean_updates)
        new_lines: list[str] = []
        for raw in lines:
            stripped = raw.strip()
            replaced = False
            if stripped and not stripped.startswith("#") and "=" in stripped:
                k = stripped.split("=", 1)[0].strip()
                if k in remaining:
                    new_lines.append(f"{k}={remaining.pop(k)}")
                    replaced = True
            if not replaced:
                new_lines.append(raw)

        if remaining:
            if new_lines and new_lines[-1].strip():
                new_lines.append("")
            new_lines.append("# Direct Publishing API Credentials (Local Only)")
            for k, v in remaining.items():
                new_lines.append(f"{k}={v}")

        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
        tmp.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
        os.replace(tmp, path)

    return {k: bool(v) for k, v in clean_updates.items()}


# ---------------------------------------------------------------------------
# Isolated Per-Channel Token Vault (`studio/state/tokens/<slug>/<platform>.json`)
# ---------------------------------------------------------------------------

def _safe_slug(slug: str) -> str:
    clean = re.sub(r"[^a-zA-Z0-9_-]", "", str(slug or "").strip())
    if not clean:
        raise ValueError("Invalid channel slug")
    return clean


def _token_path(channel_slug: str, platform: str) -> Path:
    plat = re.sub(r"[^a-z0-9_]", "", str(platform or "").strip().lower())
    if plat not in ("youtube", "meta", "instagram", "facebook", "tiktok"):
        raise ValueError(f"Unsupported platform '{platform}'")
    return TOKENS_DIR / _safe_slug(channel_slug) / f"{plat}.json"


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def load_channel_token(channel_slug: str, platform: str) -> dict[str, Any] | None:
    path = _token_path(channel_slug, platform)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def save_channel_token(channel_slug: str, platform: str, data: dict[str, Any]) -> None:
    with _TOKEN_LOCK:
        _atomic_write_json(_token_path(channel_slug, platform), data)


def delete_channel_token(channel_slug: str, platform: str) -> bool:
    path = _token_path(channel_slug, platform)
    with _TOKEN_LOCK:
        if path.exists():
            path.unlink()
            return True
    return False


def has_api_connection(channel_slug: str, platform: str) -> bool:
    plat = (platform or "").strip().lower()
    if plat == "youtube":
        tok = load_channel_token(channel_slug, "youtube")
        return bool(tok and (tok.get("refresh_token") or tok.get("access_token")))
    if plat in ("instagram", "facebook"):
        tok = load_channel_token(channel_slug, "meta")
        return bool(tok and tok.get("access_token") and (tok.get("ig_user_id") if plat == "instagram" else tok.get("page_id")))
    if plat == "tiktok":
        tok = load_channel_token(channel_slug, "tiktok")
        return bool(tok and (tok.get("refresh_token") or tok.get("access_token")))
    return False


def get_publish_hub_status(base_url: str = "http://127.0.0.1:8787") -> dict[str, Any]:
    """Return full sanitized connection matrix for the 3D HQ `PUB` Hub (ZERO raw secrets!)."""
    cfg = load_studio_config()
    yt_cid = get_env_value("YOUTUBE_CLIENT_ID")
    yt_sec = get_env_value("YOUTUBE_CLIENT_SECRET")
    meta_id = get_env_value("META_APP_ID")
    meta_sec = get_env_value("META_APP_SECRET")
    tt_key = get_env_value("TIKTOK_CLIENT_KEY")
    tt_sec = get_env_value("TIKTOK_CLIENT_SECRET")

    clean_base = base_url.rstrip("/")
    apps = {
        "youtube": {
            "configured": bool(yt_cid and yt_sec),
            "client_id_masked": mask_value(yt_cid),
            "redirect_uri": f"{clean_base}/api/publish/oauth/youtube/callback",
            "stage": "active",
        },
        "meta": {
            "configured": bool(meta_id and meta_sec),
            "app_id_masked": mask_value(meta_id),
            "redirect_uri": f"{clean_base}/api/publish/oauth/meta/callback",
            "stage": "stage_2",
        },
        "tiktok": {
            "configured": bool(tt_key and tt_sec),
            "client_key_masked": mask_value(tt_key),
            "redirect_uri": f"{clean_base}/api/publish/oauth/tiktok/callback",
            "stage": "stage_3",
        },
    }

    channels_out: list[dict[str, Any]] = []
    for ch in cfg.get("channels") or []:
        slug = ch["slug"]
        yt_tok = load_channel_token(slug, "youtube")
        meta_tok = load_channel_token(slug, "meta")
        tt_tok = load_channel_token(slug, "tiktok")

        channels_out.append(
            {
                "channel_id": ch["channel_id"],
                "slug": slug,
                "display_name": ch["display_name"],
                "handle": ch.get("handle", ""),
                "niche": ch.get("niche", ""),
                "hashtags": (ch.get("publishing") or {}).get("hashtags") or ["#shorts", "#viral"],
                "connections": {
                    "youtube": {
                        "connected": bool(yt_tok and (yt_tok.get("refresh_token") or yt_tok.get("access_token"))),
                        "account_name": (yt_tok or {}).get("account_name"),
                        "account_handle": (yt_tok or {}).get("account_handle"),
                        "account_id": (yt_tok or {}).get("account_id"),
                        "subscribers": (yt_tok or {}).get("subscriber_count"),
                        "connected_at": (yt_tok or {}).get("connected_at"),
                        "mode": "api",
                    },
                    "instagram": {
                        "connected": bool(meta_tok and meta_tok.get("ig_user_id")),
                        "account_name": (meta_tok or {}).get("ig_username"),
                        "stage": "stage_2",
                    },
                    "facebook": {
                        "connected": bool(meta_tok and meta_tok.get("page_id")),
                        "account_name": (meta_tok or {}).get("page_name"),
                        "stage": "stage_2",
                    },
                    "tiktok": {
                        "connected": bool(tt_tok and (tt_tok.get("refresh_token") or tt_tok.get("access_token"))),
                        "account_name": (tt_tok or {}).get("account_name"),
                        "stage": "stage_3",
                    },
                },
            }
        )

    return {
        "ok": True,
        "apps": apps,
        "channels": channels_out,
    }


# ---------------------------------------------------------------------------
# CSRF-Protected OAuth 2.0 State Registry
# ---------------------------------------------------------------------------

def create_oauth_state(channel_slug: str, platform: str) -> str:
    now = time.time()
    with _TOKEN_LOCK:
        # Prune expired states
        for k in [k for k, v in _OAUTH_STATES.items() if now - v.get("ts", 0) > _OAUTH_STATE_TTL_SEC]:
            del _OAUTH_STATES[k]
        state = secrets.token_urlsafe(24)
        _OAUTH_STATES[state] = {
            "channel_slug": _safe_slug(channel_slug),
            "platform": platform.lower(),
            "ts": now,
        }
        return state


def consume_oauth_state(state: str, expected_platform: str) -> dict[str, Any]:
    with _TOKEN_LOCK:
        rec = _OAUTH_STATES.pop(str(state or "").strip(), None)
    if not rec:
        raise ValueError("Invalid or expired OAuth state. Please click Connect again from HQ.")
    if time.time() - rec.get("ts", 0) > _OAUTH_STATE_TTL_SEC:
        raise ValueError("OAuth session timed out (15 min limit). Please click Connect again.")
    if rec.get("platform") != expected_platform.lower():
        raise ValueError("OAuth platform mismatch.")
    return rec


# ---------------------------------------------------------------------------
# HTTP Helpers (Pure Stdlib)
# ---------------------------------------------------------------------------

def _http_form_post(url: str, data: dict[str, str], timeout: int = 25) -> dict[str, Any]:
    encoded = urllib.parse.urlencode(data).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=encoded,
        headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")[:500]
        raise RuntimeError(f"HTTP {exc.code} from {urllib.parse.urlparse(url).netloc}: {body}") from exc


def _http_json_get(url: str, headers: dict[str, str] | None = None, timeout: int = 20) -> dict[str, Any]:
    req = urllib.request.Request(url, headers={"Accept": "application/json", **(headers or {})}, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")[:500]
        raise RuntimeError(f"HTTP {exc.code} from {urllib.parse.urlparse(url).netloc}: {body}") from exc


# ---------------------------------------------------------------------------
# Stage 1: YouTube Data API v3 (OAuth 2.0 + Auto-Refresh + Resumable Upload)
# ---------------------------------------------------------------------------

def _require_youtube_app_creds() -> tuple[str, str]:
    cid = get_env_value("YOUTUBE_CLIENT_ID")
    sec = get_env_value("YOUTUBE_CLIENT_SECRET")
    if not cid or not sec:
        raise ValueError(
            "YouTube App credentials are not configured yet. Paste YOUTUBE_CLIENT_ID and "
            "YOUTUBE_CLIENT_SECRET once in the 3D HQ PUB tab (or studio/.env)."
        )
    return cid, sec


def build_youtube_auth_url(channel_slug: str, redirect_uri: str) -> dict[str, str]:
    # Verify channel exists in channels.json
    get_channel_config(channel_slug)
    cid, _ = _require_youtube_app_creds()
    state = create_oauth_state(channel_slug, "youtube")
    params = {
        "client_id": cid,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(YOUTUBE_SCOPES),
        "access_type": "offline",
        "include_granted_scopes": "true",
        "prompt": "consent select_account",
        "state": state,
    }
    return {
        "auth_url": f"{YOUTUBE_AUTH_ENDPOINT}?{urllib.parse.urlencode(params)}",
        "state": state,
        "redirect_uri": redirect_uri,
    }


def fetch_youtube_channel_profile(access_token: str) -> dict[str, Any]:
    url = f"{YOUTUBE_CHANNELS_ENDPOINT}?part=snippet,statistics&mine=true"
    data = _http_json_get(url, headers={"Authorization": f"Bearer {access_token}"})
    items = data.get("items") or []
    if not items:
        return {"account_id": None, "account_name": "YouTube Account", "account_handle": "", "subscriber_count": None}
    ch = items[0]
    snip = ch.get("snippet") or {}
    stats = ch.get("statistics") or {}
    return {
        "account_id": ch.get("id"),
        "account_name": snip.get("title") or "YouTube Channel",
        "account_handle": snip.get("customUrl") or "",
        "subscriber_count": int(stats["subscriberCount"]) if str(stats.get("subscriberCount", "")).isdigit() else None,
        "video_count": int(stats["videoCount"]) if str(stats.get("videoCount", "")).isdigit() else None,
    }


def complete_youtube_oauth(code: str, state: str, redirect_uri: str) -> dict[str, Any]:
    rec = consume_oauth_state(state, "youtube")
    channel_slug = rec["channel_slug"]
    cid, sec = _require_youtube_app_creds()

    tok_res = _http_form_post(
        YOUTUBE_TOKEN_ENDPOINT,
        {
            "code": code,
            "client_id": cid,
            "client_secret": sec,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        },
    )
    access_token = str(tok_res.get("access_token") or "").strip()
    if not access_token:
        raise RuntimeError(f"Google did not return an access_token: {tok_res}")

    prev = load_channel_token(channel_slug, "youtube") or {}
    refresh_token = str(tok_res.get("refresh_token") or prev.get("refresh_token") or "").strip()
    expires_in = int(tok_res.get("expires_in") or 3600)

    profile: dict[str, Any] = {}
    try:
        profile = fetch_youtube_channel_profile(access_token)
    except Exception:
        profile = {"account_name": channel_slug, "account_handle": ""}

    stored = {
        "platform": "youtube",
        "channel_slug": channel_slug,
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": tok_res.get("token_type", "Bearer"),
        "scope": tok_res.get("scope", " ".join(YOUTUBE_SCOPES)),
        "expires_at": int(time.time()) + expires_in,
        "connected_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        **profile,
    }
    save_channel_token(channel_slug, "youtube", stored)
    return {
        "ok": True,
        "channel_slug": channel_slug,
        "platform": "youtube",
        "account_name": stored.get("account_name"),
        "account_handle": stored.get("account_handle"),
        "has_refresh_token": bool(refresh_token),
    }


def get_valid_youtube_access_token(channel_slug: str) -> str:
    tok = load_channel_token(channel_slug, "youtube")
    if not tok:
        raise RuntimeError(f"YouTube is not connected for channel '{channel_slug}'. Connect it once in the HQ PUB tab.")

    now = int(time.time())
    access_token = str(tok.get("access_token") or "").strip()
    expires_at = int(tok.get("expires_at") or 0)
    if access_token and expires_at > now + 120:
        return access_token

    refresh_token = str(tok.get("refresh_token") or "").strip()
    if not refresh_token:
        raise RuntimeError(f"YouTube token expired for '{channel_slug}' and no refresh_token is saved. Reconnect once in PUB tab.")

    cid, sec = _require_youtube_app_creds()
    ref = _http_form_post(
        YOUTUBE_TOKEN_ENDPOINT,
        {
            "client_id": cid,
            "client_secret": sec,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        },
    )
    new_access = str(ref.get("access_token") or "").strip()
    if not new_access:
        raise RuntimeError(f"Failed to refresh YouTube token for '{channel_slug}': {ref}")

    tok["access_token"] = new_access
    tok["expires_at"] = now + int(ref.get("expires_in") or 3600)
    tok["refreshed_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    save_channel_token(channel_slug, "youtube", tok)
    return new_access


def _infer_youtube_category(channel_cfg: dict[str, Any]) -> str:
    niche = (channel_cfg.get("niche") or "").lower()
    if any(w in niche for w in ("cat", "dog", "animal", "pet", "wildlife")):
        return "15"  # Pets & Animals
    if any(w in niche for w in ("3d", "blender", "animation", "film")):
        return "1"   # Film & Animation
    return "24"      # Entertainment


def _normalize_publish_at_utc(raw: str | None) -> str | None:
    s = (raw or "").strip()
    if not s:
        return None
    # Accept HTML datetime-local ("2026-12-13T16:00") or full ISO-8601 with TZ
    try:
        if s.endswith("Z"):
            dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        else:
            dt = datetime.fromisoformat(s)
            if dt.tzinfo is None:
                local_tz = datetime.now().astimezone().tzinfo
                dt = dt.replace(tzinfo=local_tz)
        dt_utc = dt.astimezone(timezone.utc)
        if dt_utc <= datetime.now(timezone.utc):
            raise ValueError("Scheduled publish_at must be in the future.")
        return dt_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    except ValueError as exc:
        raise ValueError(f"Invalid schedule timestamp '{raw}': {exc}") from exc


def _check_youtube_quota_error(status_code: int, body_text: str) -> None:
    low = (body_text or "").lower()
    if status_code in (403, 429) and any(
        sig in low for sig in ("quotaexceeded", "uploadlimitexceeded", "ratelimitexceeded", "daily limit")
    ):
        raise QuotaLimitReached("youtube", f"YouTube Data API daily quota/upload limit hit (HTTP {status_code}).")


def upload_youtube_video(
    channel_slug: str,
    video_path: Path,
    title: str,
    description: str,
    *,
    hashtags: list[str] | None = None,
    privacy: str = "private",
    publish_at: str | None = None,
    category_id: str | None = None,
    progress_cb: Callable[[float, str], None] | None = None,
) -> dict[str, Any]:
    """
    Upload a local `.mp4` directly to YouTube via Data API v3 Resumable Upload (0 Chrome!).
    - `privacy`: "private" (default safe draft), "unlisted", or "public"
    - `publish_at`: optional ISO timestamp; per YouTube API spec forces `privacyStatus: "private"` + `publishAt`
    """
    mp4 = Path(video_path)
    if not mp4.is_file():
        raise FileNotFoundError(f"Video file not found: {mp4}")

    ch_cfg = get_channel_config(channel_slug)
    access_token = get_valid_youtube_access_token(channel_slug)

    priv = (privacy or "private").strip().lower()
    if priv not in ("private", "unlisted", "public"):
        raise ValueError(f"Invalid YouTube privacy '{privacy}' (expected private | unlisted | public)")

    scheduled_utc = _normalize_publish_at_utc(publish_at)
    if scheduled_utc:
        priv = "private"  # Mandatory YouTube API rule when publishAt is specified

    clean_title = (title or mp4.stem).strip()
    if "#shorts" not in clean_title.lower() and len(clean_title) <= 91:
        clean_title = f"{clean_title} #shorts"
    clean_title = clean_title[:100]

    clean_tags: list[str] = []
    for t in hashtags or (ch_cfg.get("publishing") or {}).get("hashtags") or []:
        tag = str(t).strip().lstrip("#")
        if tag and tag not in clean_tags:
            clean_tags.append(tag)
    if "shorts" not in [t.lower() for t in clean_tags]:
        clean_tags.append("shorts")

    status_obj: dict[str, Any] = {
        "privacyStatus": priv,
        "selfDeclaredMadeForKids": False,
    }
    if scheduled_utc:
        status_obj["publishAt"] = scheduled_utc

    metadata = {
        "snippet": {
            "title": clean_title,
            "description": (description or clean_title)[:4900],
            "tags": clean_tags[:20],
            "categoryId": category_id or _infer_youtube_category(ch_cfg),
            "defaultLanguage": ch_cfg.get("language", "en"),
        },
        "status": status_obj,
    }

    total_size = mp4.stat().st_size
    meta_bytes = json.dumps(metadata, ensure_ascii=False).encode("utf-8")

    # STEP 1: Initialize Resumable Upload Session
    if progress_cb:
        progress_cb(0.05, "Initializing YouTube API upload session...")
    init_url = f"{YOUTUBE_UPLOAD_ENDPOINT}?uploadType=resumable&part=snippet,status"
    init_req = urllib.request.Request(
        init_url,
        data=meta_bytes,
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json; charset=UTF-8",
            "X-Upload-Content-Length": str(total_size),
            "X-Upload-Content-Type": "video/mp4",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(init_req, timeout=30) as resp:
            upload_uri = resp.headers.get("Location") or resp.headers.get("location")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")[:600]
        _check_youtube_quota_error(exc.code, body)
        raise RuntimeError(f"YouTube upload init failed (HTTP {exc.code}): {body}") from exc

    if not upload_uri:
        raise RuntimeError("YouTube resumable upload init succeeded but returned no Location URI.")

    # STEP 2: Stream local .mp4 in 8 MB chunks directly over HTTPS (0 Chrome!)
    parsed = urllib.parse.urlparse(upload_uri)
    path_and_query = parsed.path + (f"?{parsed.query}" if parsed.query else "")
    ssl_ctx = ssl.create_default_context()

    offset = 0
    response_json: dict[str, Any] | None = None

    with mp4.open("rb") as fh:
        while offset < total_size:
            fh.seek(offset)
            chunk = fh.read(CHUNK_SIZE_BYTES)
            if not chunk:
                break
            end_byte = offset + len(chunk) - 1
            headers = {
                "Authorization": f"Bearer {access_token}",
                "Content-Length": str(len(chunk)),
                "Content-Type": "video/mp4",
                "Content-Range": f"bytes {offset}-{end_byte}/{total_size}",
            }

            last_err: Exception | None = None
            for attempt in range(3):
                conn = http.client.HTTPSConnection(parsed.netloc, timeout=180, context=ssl_ctx)
                try:
                    conn.request("PUT", path_and_query, body=chunk, headers=headers)
                    resp = conn.getresponse()
                    raw_body = resp.read().decode("utf-8", errors="replace")
                    status = resp.status
                    if status in (200, 201):
                        response_json = json.loads(raw_body) if raw_body.strip() else {}
                        offset = total_size
                        last_err = None
                        break
                    if status == 308:
                        # Chunk accepted! Advance to next offset
                        rng = resp.getheader("Range") or ""
                        m = re.search(r"bytes=0-(\d+)", rng)
                        offset = int(m.group(1)) + 1 if m else end_byte + 1
                        last_err = None
                        break
                    _check_youtube_quota_error(status, raw_body)
                    if status in (500, 502, 503, 504) and attempt < 2:
                        time.sleep(2 * (attempt + 1))
                        continue
                    raise RuntimeError(f"YouTube chunk upload error HTTP {status}: {raw_body[:400]}")
                except QuotaLimitReached:
                    raise
                except Exception as exc:
                    last_err = exc
                    if attempt < 2:
                        time.sleep(2 * (attempt + 1))
                finally:
                    conn.close()

            if last_err is not None:
                raise last_err

            if progress_cb:
                pct = min(0.95, 0.1 + 0.85 * (offset / max(1, total_size)))
                progress_cb(pct, f"Uploading to YouTube API ({round(offset / (1024 * 1024), 1)}/{round(total_size / (1024 * 1024), 1)} MB)...")

    vid_id = str((response_json or {}).get("id") or "").strip()
    if not vid_id:
        raise RuntimeError(f"YouTube upload finished without returning a video ID: {response_json}")

    mode_label = (
        f"scheduled_api ({scheduled_utc})"
        if scheduled_utc
        else ("private_draft_api" if priv == "private" else f"{priv}_api")
    )
    if progress_cb:
        progress_cb(1.0, f"Uploaded via YouTube API ({mode_label}): {vid_id}")

    return {
        "ok": True,
        "platform": "youtube",
        "backend": "youtube_data_api_v3",
        "video_id": vid_id,
        "mode": mode_label,
        "privacy": priv,
        "publish_at": scheduled_utc,
        "post_url": f"https://youtube.com/shorts/{vid_id}",
        "studio_url": f"https://studio.youtube.com/video/{vid_id}/edit",
    }
