#!/usr/bin/env python3
"""
La Casa del Contenido — Standalone France Publisher & Auto-Stats Relay (`france-relay/relay_app.py`).

100% Pure Python Standard Library (ZERO pip installs, ZERO Chrome windows, ~15 MB RAM!).
Runs quietly on the France PC so ALL channel logins, OAuth tokens, uploads, and stats queries
stay strictly in France:
  - Local 1-Page Setup & Monitor UI:  http://127.0.0.1:8790
  - Background Queue Poller:          Watches shared Google Drive `queue/` every 20s
                                      Downloads .mp4 -> Uploads to YT/IG/FB/TT -> Writes `results/`
                                      -> Pings Telegram -> Auto-cleans Drive `queue/`!
  - Background Auto-Stats Sync:       Pulls live YT/IG/FB/TT views, likes, comments & followers
                                      every 3 hours (and on demand) -> Writes `stats/stats_latest.json`!
"""

from __future__ import annotations

import html
import json
import os
import secrets
import shutil
import sys
import threading
import time
import urllib.parse
import webbrowser
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

RELAY_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(RELAY_DIR))

from drive_client import DriveClient, build_drive_auth_url, exchange_drive_code  # noqa: E402
from platforms import (  # noqa: E402
    atomic_write_json,
    facebook_upload_reel,
    instagram_upload_reel,
    meta_auth_url,
    meta_exchange_code,
    meta_fetch_stats,
    meta_select_page,
    read_json,
    send_telegram_ping,
    tiktok_auth_url,
    tiktok_exchange_code,
    tiktok_fetch_stats,
    tiktok_upload_video,
    youtube_auth_url,
    youtube_exchange_code,
    youtube_fetch_stats,
    youtube_upload_video,
)

CONFIG_PATH = RELAY_DIR / "relay_config.json"
EXAMPLE_CONFIG_PATH = RELAY_DIR / "relay_config.example.json"
TOKENS_DIR = RELAY_DIR / "tokens"
STATE_DIR = RELAY_DIR / "state"
TMP_DIR = RELAY_DIR / "tmp"
LOGS_DIR = RELAY_DIR / "logs"

DRIVE_TOKEN_PATH = TOKENS_DIR / "google_drive.json"
PROCESSED_PATH = STATE_DIR / "processed_jobs.json"
LOCAL_STATS_PATH = STATE_DIR / "stats_latest.json"
FOLDERS_CACHE_PATH = STATE_DIR / "drive_folders.json"

_LOCK = threading.Lock()
_OAUTH_STATES: dict[str, dict[str, Any]] = {}
_LOG_LINES: list[str] = []
_WAKE_QUEUE = threading.Event()
_WAKE_STATS = threading.Event()
_WORKER_STATUS: dict[str, Any] = {
    "queue_state": "starting",
    "last_poll_at": None,
    "last_stats_at": None,
    "active_job": None,
    "processed_count": 0,
}


def log(msg: str) -> None:
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{ts}] {msg}"
    with _LOCK:
        _LOG_LINES.append(line)
        if len(_LOG_LINES) > 120:
            del _LOG_LINES[:-120]
    try:
        LOGS_DIR.mkdir(parents=True, exist_ok=True)
        with (LOGS_DIR / f"relay-{datetime.now().strftime('%Y-%m-%d')}.log").open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except Exception:
        pass
    try:
        print(line, flush=True)
    except Exception:
        pass


def load_config() -> dict[str, Any]:
    if not CONFIG_PATH.exists() and EXAMPLE_CONFIG_PATH.exists():
        shutil.copyfile(EXAMPLE_CONFIG_PATH, CONFIG_PATH)
    cfg = read_json(CONFIG_PATH, {}) or {}
    cfg.setdefault("host", "127.0.0.1")
    cfg.setdefault("port", 8790)
    cfg.setdefault("poll_interval_sec", 20)
    cfg.setdefault("stats_interval_min", 180)
    cfg.setdefault("channels", [])
    return cfg


def save_config(patch: dict[str, Any]) -> dict[str, Any]:
    with _LOCK:
        cfg = load_config()
        cfg.update(patch)
        atomic_write_json(CONFIG_PATH, cfg)
        return cfg


def get_drive_client(cfg: dict[str, Any] | None = None) -> DriveClient:
    c = cfg or load_config()
    return DriveClient(
        DRIVE_TOKEN_PATH,
        str(c.get("google_client_id") or ""),
        str(c.get("google_client_secret") or ""),
    )


def resolve_relay_folders(drv: DriveClient, cfg: dict[str, Any], force_refresh: bool = False) -> dict[str, str]:
    root_id = str(cfg.get("drive_folder_id") or "").strip()
    if not root_id:
        raise RuntimeError("drive_folder_id is empty in relay_config.json! Paste the shared Google Drive Folder ID first.")
    cached = read_json(FOLDERS_CACHE_PATH)
    if not force_refresh and isinstance(cached, dict) and cached.get("root_id") == root_id and cached.get("queue_id"):
        return cached
    folders = drv.ensure_relay_structure(root_folder_id=root_id)
    atomic_write_json(FOLDERS_CACHE_PATH, folders)
    return folders


def create_state(kind: str, channel_slug: str = "") -> str:
    now = time.time()
    with _LOCK:
        for k in [k for k, v in _OAUTH_STATES.items() if now - v.get("ts", 0) > 900]:
            del _OAUTH_STATES[k]
        st = secrets.token_urlsafe(22)
        _OAUTH_STATES[st] = {"kind": kind, "channel_slug": channel_slug, "ts": now}
        return st


def consume_state(state: str, expected_kind: str) -> dict[str, Any]:
    with _LOCK:
        rec = _OAUTH_STATES.pop(str(state or "").strip(), None)
    if not rec or rec.get("kind") != expected_kind:
        raise ValueError("Invalid or expired OAuth state. Please click Connect again.")
    return rec


def _channel_meta(cfg: dict[str, Any], slug: str) -> dict[str, Any]:
    for c in cfg.get("channels") or []:
        if c.get("slug") == slug:
            return c
    return {"slug": slug, "display_name": slug, "category_id": "15", "hashtags": ["#shorts", "#viral"]}


def _load_processed() -> dict[str, Any]:
    return read_json(PROCESSED_PATH, {"jobs": {}}) or {"jobs": {}}


def _save_processed(data: dict[str, Any]) -> None:
    with _LOCK:
        atomic_write_json(PROCESSED_PATH, data)


# ---------------------------------------------------------------------------
# Background Worker 1: Google Drive Queue -> 4-Platform Upload -> Results
# ---------------------------------------------------------------------------

def process_queue_once() -> int:
    cfg = load_config()
    drv = get_drive_client(cfg)
    if not drv.is_connected() or not str(cfg.get("drive_folder_id") or "").strip():
        _WORKER_STATUS["queue_state"] = "waiting_setup"
        return 0

    _WORKER_STATUS["queue_state"] = "polling"
    _WORKER_STATUS["last_poll_at"] = datetime.now().isoformat(timespec="seconds")
    folders = resolve_relay_folders(drv, cfg)
    q_files = drv.list_files(folders["queue_id"], page_size=50)
    json_files = [f for f in q_files if str(f.get("name", "")).lower().endswith(".json")]
    if not json_files:
        _WORKER_STATUS["queue_state"] = "idle"
        return 0

    proc_db = _load_processed()
    handled = 0

    for jf in json_files:
        try:
            job = drv.download_json(jf["id"])
        except Exception as exc:
            log(f"Failed reading queue manifest {jf.get('name')}: {exc}")
            continue

        job_id = str(job.get("job_id") or Path(str(jf["name"])).stem)
        if job_id in proc_db.get("jobs", {}):
            # Already processed earlier; remove lingering manifest cleanly
            try:
                drv.delete_file(jf["id"])
            except Exception:
                pass
            continue

        ch_slug = str(job.get("channel") or "")
        ch_meta = _channel_meta(cfg, ch_slug)
        title = str(job.get("title") or job_id)
        caption = str(job.get("caption") or title)
        hashtags = list(job.get("hashtags") or ch_meta.get("hashtags") or ["#shorts", "#viral"])
        platforms = [str(p).lower() for p in (job.get("platforms") or ["youtube", "instagram", "facebook", "tiktok"])]
        privacy = str(job.get("privacy") or "private").lower()
        publish_at = job.get("publish_at") or None
        video_file_id = str(job.get("video_file_id") or "").strip()
        video_name = str(job.get("video_name") or f"{job_id}.mp4")

        if not video_file_id:
            # Find matching mp4 in queue folder by name
            mp4_match = next((f for f in q_files if f.get("name") == video_name), None)
            if mp4_match:
                video_file_id = mp4_match["id"]

        if not video_file_id:
            log(f"[{job_id}] Missing video_file_id in queue manifest; waiting...")
            continue

        _WORKER_STATUS["queue_state"] = "uploading"
        _WORKER_STATUS["active_job"] = f"{ch_meta.get('display_name', ch_slug)}: {title}"
        log(f"[{job_id}] Picked up job for {ch_slug} -> platforms={platforms} | downloading {video_name}...")

        local_mp4 = TMP_DIR / f"{job_id}.mp4"
        results: list[dict[str, Any]] = []
        try:
            drv.download_file(video_file_id, local_mp4)
            log(f"[{job_id}] Downloaded ({round(local_mp4.stat().st_size / (1024 * 1024), 2)} MB). Uploading from France...")

            for plat in platforms:
                try:
                    if plat == "youtube":
                        r = youtube_upload_video(
                            ch_slug,
                            local_mp4,
                            title,
                            caption,
                            hashtags,
                            privacy=privacy,
                            publish_at=publish_at,
                            category_id=str(ch_meta.get("category_id") or "15"),
                            client_id=str(cfg.get("google_client_id") or ""),
                            client_secret=str(cfg.get("google_client_secret") or ""),
                            tokens_dir=TOKENS_DIR,
                        )
                    elif plat == "instagram":
                        r = instagram_upload_reel(ch_slug, local_mp4, caption, TOKENS_DIR)
                    elif plat == "facebook":
                        r = facebook_upload_reel(
                            ch_slug,
                            local_mp4,
                            caption,
                            draft_mode=(privacy == "private" and not publish_at),
                            publish_at=publish_at,
                            tokens_dir=TOKENS_DIR,
                        )
                    elif plat == "tiktok":
                        r = tiktok_upload_video(
                            ch_slug,
                            local_mp4,
                            caption,
                            client_key=str(cfg.get("tiktok_client_key") or ""),
                            client_secret=str(cfg.get("tiktok_client_secret") or ""),
                            tokens_dir=TOKENS_DIR,
                            direct_post=bool(cfg.get("tiktok_direct_post", False)),
                        )
                    else:
                        r = {"ok": False, "platform": plat, "error": f"Unknown platform '{plat}'"}
                    results.append(r)
                    log(f"[{job_id}] {plat.upper()} -> OK ({r.get('mode', '')}) {r.get('post_url', '')}")
                except Exception as exc:
                    err_msg = str(exc)[:320]
                    results.append({"ok": False, "platform": plat, "origin": "france_relay", "error": err_msg})
                    log(f"[{job_id}] {plat.upper()} -> ERROR: {err_msg}")

            all_ok = len(results) > 0 and all(r.get("ok") for r in results)
            any_ok = any(r.get("ok") for r in results)
            result_doc = {
                "job_id": job_id,
                "channel": ch_slug,
                "display_name": ch_meta.get("display_name", ch_slug),
                "title": title,
                "ok": all_ok,
                "partial_ok": any_ok and not all_ok,
                "origin": "france_relay",
                "finished_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "results": results,
            }
            drv.upload_json(folders["results_id"], f"{job_id}_result.json", result_doc, overwrite=True)

            # Record processed + clean up Drive queue so storage stays near 0%
            proc_db.setdefault("jobs", {})[job_id] = result_doc
            _save_processed(proc_db)
            _WORKER_STATUS["processed_count"] = len(proc_db.get("jobs", {}))

            try:
                drv.delete_file(jf["id"])
                drv.delete_file(video_file_id)
            except Exception as exc:
                log(f"[{job_id}] Queue cleanup note: {exc}")

            # Optional Telegram notification back to owner!
            lines = [
                f"🇫🇷 France Relay Finished: {ch_meta.get('display_name', ch_slug)}",
                f"🏷️ {title}",
            ]
            for r in results:
                if r.get("ok"):
                    extra = f" — {r['post_url']}" if r.get("post_url") else ""
                    lines.append(f"  ✅ {r['platform'].upper()} ({r.get('mode', 'ok')}){extra}")
                else:
                    lines.append(f"  ⚠️ {r['platform'].upper()}: {str(r.get('error', 'failed'))[:110]}")
            send_telegram_ping(
                str(cfg.get("telegram_bot_token") or ""),
                cfg.get("telegram_chat_id") or "",
                "\n".join(lines),
                thread_id=cfg.get("telegram_thread_id"),
            )
            handled += 1
        except Exception as exc:
            log(f"[{job_id}] Fatal job error: {exc}")
        finally:
            _WORKER_STATUS["active_job"] = None
            if local_mp4.exists():
                try:
                    local_mp4.unlink()
                except Exception:
                    pass

    _WORKER_STATUS["queue_state"] = "idle"
    return handled


# ---------------------------------------------------------------------------
# Background Worker 2: Auto-Stats Sync -> Drive `stats/stats_latest.json`
# ---------------------------------------------------------------------------

def sync_stats_once() -> dict[str, Any]:
    cfg = load_config()
    drv = get_drive_client(cfg)
    if not drv.is_connected() or not str(cfg.get("drive_folder_id") or "").strip():
        return {"ok": False, "error": "Drive relay not connected yet"}

    folders = resolve_relay_folders(drv, cfg)
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
    report: dict[str, Any] = {
        "updated_at": now_iso,
        "origin": "france_relay",
        "channels": {},
    }

    for ch in cfg.get("channels") or []:
        slug = str(ch.get("slug") or "")
        if not slug:
            continue
        ch_stats: dict[str, Any] = {
            "slug": slug,
            "display_name": ch.get("display_name", slug),
            "handle": ch.get("handle", ""),
            "platforms": {},
        }
        # YouTube
        if (TOKENS_DIR / slug / "youtube.json").exists():
            try:
                ch_stats["platforms"]["youtube"] = youtube_fetch_stats(
                    slug,
                    str(cfg.get("google_client_id") or ""),
                    str(cfg.get("google_client_secret") or ""),
                    TOKENS_DIR,
                )
            except Exception as exc:
                ch_stats["platforms"]["youtube"] = {"ok": False, "error": str(exc)[:220]}

        # Meta (Instagram + Facebook)
        if (TOKENS_DIR / slug / "meta.json").exists():
            try:
                mres = meta_fetch_stats(slug, TOKENS_DIR)
                if mres.get("instagram"):
                    ch_stats["platforms"]["instagram"] = mres["instagram"]
                if mres.get("facebook"):
                    ch_stats["platforms"]["facebook"] = mres["facebook"]
            except Exception as exc:
                ch_stats["platforms"]["instagram"] = {"ok": False, "error": str(exc)[:220]}

        # TikTok
        if (TOKENS_DIR / slug / "tiktok.json").exists():
            try:
                ch_stats["platforms"]["tiktok"] = tiktok_fetch_stats(
                    slug,
                    str(cfg.get("tiktok_client_key") or ""),
                    str(cfg.get("tiktok_client_secret") or ""),
                    TOKENS_DIR,
                )
            except Exception as exc:
                ch_stats["platforms"]["tiktok"] = {"ok": False, "error": str(exc)[:220]}

        # Compute channel totals for clean HQ dashboard summary
        tot_followers = 0
        tot_views = 0
        top_videos: list[dict[str, Any]] = []
        for pname, pdata in ch_stats["platforms"].items():
            if not isinstance(pdata, dict) or not pdata.get("ok"):
                continue
            tot_followers += int(pdata.get("subscribers") or pdata.get("followers") or 0)
            tot_views += int(pdata.get("total_views") or 0)
            for v in pdata.get("recent_videos") or []:
                top_videos.append({**v, "platform": pname})
        top_videos.sort(key=lambda x: int(x.get("views") or 0), reverse=True)
        ch_stats["summary"] = {
            "total_followers": tot_followers,
            "total_views": tot_views,
            "top_videos": top_videos[:6],
        }
        report["channels"][slug] = ch_stats

    atomic_write_json(LOCAL_STATS_PATH, report)
    drv.upload_json(folders["stats_id"], "stats_latest.json", report, overwrite=True)
    _WORKER_STATUS["last_stats_at"] = datetime.now().isoformat(timespec="seconds")
    log(f"Synced live stats to Drive for {len(report['channels'])} channel(s).")
    return {"ok": True, "stats": report}


def _queue_loop() -> None:
    time.sleep(3)
    while True:
        cfg = load_config()
        interval = max(10, int(cfg.get("poll_interval_sec") or 20))
        try:
            process_queue_once()
        except Exception as exc:
            _WORKER_STATUS["queue_state"] = f"error: {str(exc)[:80]}"
            log(f"Queue poll error: {exc}")
        _WAKE_QUEUE.wait(timeout=interval)
        _WAKE_QUEUE.clear()


def _stats_loop() -> None:
    time.sleep(15)
    while True:
        cfg = load_config()
        interval_sec = max(300, int(cfg.get("stats_interval_min") or 180) * 60)
        try:
            sync_stats_once()
        except Exception as exc:
            log(f"Auto-stats sync error: {exc}")
        _WAKE_STATS.wait(timeout=interval_sec)
        _WAKE_STATS.clear()


# ---------------------------------------------------------------------------
# Local 1-Page Setup & Status Web UI (http://127.0.0.1:8790)
# ---------------------------------------------------------------------------

def build_status_payload() -> dict[str, Any]:
    cfg = load_config()
    drv = get_drive_client(cfg)
    drv_tok = drv.load_token() or {}
    channels_out: list[dict[str, Any]] = []
    for ch in cfg.get("channels") or []:
        slug = str(ch.get("slug") or "")
        yt = read_json(TOKENS_DIR / slug / "youtube.json") or {}
        meta = read_json(TOKENS_DIR / slug / "meta.json") or {}
        tt = read_json(TOKENS_DIR / slug / "tiktok.json") or {}
        channels_out.append(
            {
                "slug": slug,
                "display_name": ch.get("display_name", slug),
                "handle": ch.get("handle", ""),
                "youtube": {
                    "connected": bool(yt.get("refresh_token") or yt.get("access_token")),
                    "account": yt.get("account_name") or yt.get("account_handle") or "",
                },
                "meta": {
                    "connected": bool(meta.get("page_access_token")),
                    "page_id": meta.get("page_id") or "",
                    "page_name": meta.get("page_name") or "",
                    "ig_username": meta.get("ig_username") or "",
                    "available_pages": [
                        {
                            "page_id": p.get("page_id"),
                            "page_name": p.get("page_name"),
                            "ig_username": p.get("ig_username"),
                        }
                        for p in (meta.get("available_pages") or [])
                    ],
                },
                "tiktok": {
                    "connected": bool(tt.get("refresh_token") or tt.get("access_token")),
                    "account": tt.get("account_handle") or tt.get("account_name") or "",
                },
            }
        )

    proc = _load_processed().get("jobs", {})
    recent_jobs = sorted(proc.values(), key=lambda x: str(x.get("finished_at") or ""), reverse=True)[:12]
    with _LOCK:
        logs = list(_LOG_LINES[-40:])

    return {
        "ok": True,
        "relay_name": cfg.get("relay_name", "La Casa France Relay"),
        "port": int(cfg.get("port") or 8790),
        "drive": {
            "connected": drv.is_connected(),
            "email": drv_tok.get("email", ""),
            "folder_id": str(cfg.get("drive_folder_id") or ""),
        },
        "apps": {
            "google": bool(cfg.get("google_client_id") and cfg.get("google_client_secret")),
            "meta": bool(cfg.get("meta_app_id") and cfg.get("meta_app_secret")),
            "tiktok": bool(cfg.get("tiktok_client_key") and cfg.get("tiktok_client_secret")),
        },
        "worker": dict(_WORKER_STATUS),
        "channels": channels_out,
        "recent_jobs": recent_jobs,
        "logs": logs,
    }


DASHBOARD_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>La Casa France Relay — Publisher & Stats</title>
  <style>
    :root { --bg:#0b101b; --card:#111827; --border:#24324d; --cyan:#22d3ee; --green:#10b981; --amber:#f59e0b; --rose:#f43f5e; --text:#f8fafc; --muted:#94a3b8; }
    * { box-sizing: border-box; }
    body { margin:0; background:var(--bg); color:var(--text); font-family: "Segoe UI", Consolas, sans-serif; padding:24px; }
    .wrap { max-width: 960px; margin: 0 auto; display: flex; flex-direction: column; gap: 16px; }
    .hdr { display:flex; justify-content:space-between; align-items:center; border-bottom:1px solid var(--border); padding-bottom:14px; flex-wrap:wrap; gap:10px; }
    .hdr h1 { margin:0; font-size:20px; letter-spacing:0.4px; }
    .pill { font-size:12px; padding:4px 10px; border-radius:999px; border:1px solid var(--border); color:var(--muted); }
    .pill.ok { border-color:var(--green); color:#6ee7b7; background:rgba(16,185,129,0.12); }
    .card { background:var(--card); border:1px solid var(--border); border-radius:8px; padding:16px; display:flex; flex-direction:column; gap:12px; }
    .card h2 { margin:0; font-size:14px; color:var(--cyan); text-transform:uppercase; letter-spacing:0.6px; }
    .row { display:flex; gap:10px; align-items:center; flex-wrap:wrap; }
    input, select { background:#09101d; border:1px solid #334155; color:var(--text); padding:8px 10px; border-radius:5px; font-size:13px; }
    button { background:#0e7490; color:#fff; border:1px solid var(--cyan); padding:8px 13px; border-radius:5px; font-weight:600; font-size:12.5px; cursor:pointer; }
    button:hover:not(:disabled) { background:#0891b2; }
    button:disabled { opacity:0.45; cursor:not-allowed; }
    button.green { background:#047857; border-color:var(--green); }
    button.subtle { background:#1e293b; border-color:#475569; color:#cbd5e1; }
    .ch-grid { display:grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap:12px; }
    .ch-card { background:#0a111f; border:1px solid #1e293b; border-radius:6px; padding:12px; display:flex; flex-direction:column; gap:9px; }
    .plat-line { display:flex; justify-content:space-between; align-items:center; gap:8px; font-size:13px; padding:6px 8px; background:#0f172a; border-radius:5px; }
    .muted { color:var(--muted); font-size:12.5px; }
    .log-box { background:#060a12; border:1px solid #1e293b; border-radius:6px; padding:10px; font-family:Consolas,monospace; font-size:11.5px; color:#cbd5e1; max-height:200px; overflow:auto; white-space:pre-wrap; }
    .toast { padding:9px 12px; border-radius:6px; border:1px solid var(--cyan); background:rgba(34,211,238,0.1); color:#cffafe; font-size:13px; display:none; }
  </style>
</head>
<body>
  <div class="wrap">
    <div class="hdr">
      <h1>🇫🇷 La Casa del Contenido — France Publisher &amp; Stats Relay</h1>
      <span id="workerBadge" class="pill">Loading…</span>
    </div>
    <div id="toast" class="toast"></div>

    <div class="card">
      <h2>Step 1 — Shared Google Drive Queue</h2>
      <div class="row">
        <span id="driveState" class="pill">Checking…</span>
        <button id="btnDriveConnect" onclick="startOAuth('drive','')">Connect Google Drive</button>
        <input id="folderInput" placeholder="Shared Google Drive Folder ID" style="min-width:290px;flex:1" />
        <button class="subtle" onclick="saveFolderId()">Save Folder ID</button>
      </div>
      <div class="muted">Keep this PC connected to the shared <code>LaCasa_France_Relay</code> Google Drive folder. Every video dropped into <code>queue/</code> uploads automatically from France and auto-deletes after publishing.</div>
    </div>

    <div class="card">
      <h2>Step 2 — Connect Your Channels (Tokens Stay 100% on This PC in France)</h2>
      <div id="channelsGrid" class="ch-grid"></div>
    </div>

    <div class="card">
      <h2>Step 3 — Live Queue &amp; Automatic Stats Sync</h2>
      <div class="row">
        <button class="green" onclick="triggerAction('/api/poll-now', 'Checking Google Drive queue now…')">Check Queue Now</button>
        <button onclick="triggerAction('/api/stats-now', 'Fetching live YT / IG / FB / TT stats & syncing to Drive…')">Sync Stats Now</button>
        <span id="metaLine" class="muted"></span>
      </div>
      <div id="jobsList" class="muted">No completed jobs yet.</div>
      <div id="logBox" class="log-box">Waiting for activity…</div>
    </div>
  </div>
<script>
let state = null;
function showToast(msg) {
  const el = document.getElementById('toast');
  el.textContent = msg;
  el.style.display = 'block';
  setTimeout(() => { el.style.display = 'none'; }, 5000);
}
async function loadStatus() {
  const res = await fetch('/api/status');
  state = await res.json();
  const wb = document.getElementById('workerBadge');
  wb.textContent = 'Worker: ' + (state.worker.active_job || state.worker.queue_state || 'idle');
  wb.className = 'pill ' + (state.drive.connected ? 'ok' : '');

  const ds = document.getElementById('driveState');
  ds.textContent = state.drive.connected ? ('✅ Connected: ' + (state.drive.email || 'Google Drive')) : 'Not connected';
  ds.className = 'pill ' + (state.drive.connected ? 'ok' : '');
  const fi = document.getElementById('folderInput');
  if (document.activeElement !== fi) fi.value = state.drive.folder_id || '';
  document.getElementById('btnDriveConnect').disabled = !state.apps.google;

  const grid = document.getElementById('channelsGrid');
  grid.innerHTML = '';
  for (const ch of state.channels) {
    const div = document.createElement('div');
    div.className = 'ch-card';
    let pagePicker = '';
    if (ch.meta.connected && ch.meta.available_pages && ch.meta.available_pages.length > 1) {
      const opts = ch.meta.available_pages.map(p =>
        `<option value="${p.page_id}" ${p.page_id === ch.meta.page_id ? 'selected' : ''}>${p.page_name}${p.ig_username ? ' / @' + p.ig_username : ''}</option>`
      ).join('');
      pagePicker = `<div class="row"><select onchange="selectMetaPage('${ch.slug}', this.value)" style="flex:1">${opts}</select></div>`;
    }
    div.innerHTML = `
      <div class="row" style="justify-content:space-between">
        <strong>${ch.display_name}</strong>
        <span class="muted">${ch.handle || ch.slug}</span>
      </div>
      <div class="plat-line">
        <span>${ch.youtube.connected ? '✅ YouTube: ' + ch.youtube.account : 'YouTube Shorts'}</span>
        <button ${!state.apps.google ? 'disabled title="Google Client ID missing in relay_config.json"' : ''} onclick="startOAuth('youtube','${ch.slug}')">${ch.youtube.connected ? 'Reconnect' : 'Connect YT'}</button>
      </div>
      <div class="plat-line">
        <span>${ch.meta.connected ? '✅ Meta: ' + (ch.meta.ig_username ? '@' + ch.meta.ig_username : ch.meta.page_name) : 'Instagram + Facebook'}</span>
        <button ${!state.apps.meta ? 'disabled title="Meta App ID missing in relay_config.json"' : ''} onclick="startOAuth('meta','${ch.slug}')">${ch.meta.connected ? 'Reconnect' : 'Connect IG/FB'}</button>
      </div>
      ${pagePicker}
      <div class="plat-line">
        <span>${ch.tiktok.connected ? '✅ TikTok: ' + ch.tiktok.account : 'TikTok Drafts + Stats'}</span>
        <button ${!state.apps.tiktok ? 'disabled title="TikTok Client Key missing in relay_config.json"' : ''} onclick="startOAuth('tiktok','${ch.slug}')">${ch.tiktok.connected ? 'Reconnect' : 'Connect TT'}</button>
      </div>
    `;
    grid.appendChild(div);
  }

  document.getElementById('metaLine').textContent =
    `Last poll: ${state.worker.last_poll_at || '—'} · Last stats sync: ${state.worker.last_stats_at || '—'} · Jobs done: ${state.worker.processed_count || 0}`;

  const jl = document.getElementById('jobsList');
  if (state.recent_jobs && state.recent_jobs.length) {
    jl.innerHTML = state.recent_jobs.slice(0, 6).map(j => {
      const badges = (j.results || []).map(r => `${r.ok ? '✅' : '⚠️'} ${r.platform.toUpperCase()}`).join(' · ');
      return `<div style="padding:4px 0;border-bottom:1px solid #1e293b"><strong>${j.display_name}</strong> — ${j.title} <span style="float:right">${badges}</span></div>`;
    }).join('');
  }
  document.getElementById('logBox').textContent = (state.logs || []).join('\\n') || 'Ready.';
}
async function startOAuth(kind, slug) {
  const res = await fetch('/api/oauth/start', {
    method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({ kind, channel: slug })
  });
  const data = await res.json();
  if (!data.ok) { showToast('⚠️ ' + (data.error || 'Could not start OAuth')); return; }
  window.open(data.auth_url, '_blank');
  showToast('Opened sign-in tab — complete login & click Allow!');
}
async function saveFolderId() {
  const fid = document.getElementById('folderInput').value.trim();
  const res = await fetch('/api/config', {
    method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({ drive_folder_id: fid })
  });
  const data = await res.json();
  showToast(data.ok ? '✅ Saved Google Drive Folder ID!' : ('⚠️ ' + data.error));
  loadStatus();
}
async function selectMetaPage(slug, pageId) {
  const res = await fetch('/api/meta/select-page', {
    method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({ channel: slug, page_id: pageId })
  });
  const data = await res.json();
  showToast(data.ok ? '✅ Updated Facebook Page & Instagram link!' : ('⚠️ ' + data.error));
  loadStatus();
}
async function triggerAction(path, msg) {
  showToast(msg);
  await fetch(path, { method: 'POST' });
  setTimeout(loadStatus, 1500);
}
loadStatus();
setInterval(loadStatus, 5000);
</script>
</body>
</html>
"""


def _result_page(ok: bool, title: str, detail: str) -> bytes:
    color = "#10b981" if ok else "#f43f5e"
    page = f"""<!doctype html><html><head><meta charset="utf-8"><title>{html.escape(title)}</title>
    <style>body{{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;background:#0b101b;color:#f8fafc;font-family:Segoe UI,sans-serif}}
    .box{{max-width:440px;padding:26px;background:#111827;border:2px solid {color};border-radius:8px;text-align:center}}
    h1{{margin:0 0 10px;color:{color};font-size:19px}}p{{color:#cbd5e1;font-size:14px;line-height:1.5}}
    button{{background:{color};color:#051014;border:none;padding:9px 18px;border-radius:5px;font-weight:700;cursor:pointer}}</style>
    </head><body><div class="box"><h1>{'✅' if ok else '⚠️'} {html.escape(title)}</h1><p>{html.escape(detail)}</p>
    <button onclick="window.close()">Close Tab</button></div></body></html>"""
    return page.encode("utf-8")


class RelayHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args: Any) -> None:
        return  # Silence noisy per-request stderr logs

    def _send_json(self, payload: dict[str, Any], code: int = 200) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _send_html(self, raw: bytes, code: int = 200) -> None:
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        return json.loads(self.rfile.read(length).decode("utf-8", errors="replace"))

    def _base_url(self) -> str:
        cfg = load_config()
        return f"http://127.0.0.1:{int(cfg.get('port') or 8790)}"

    def do_GET(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        if path == "/":
            self._send_html(DASHBOARD_HTML.encode("utf-8"))
            return
        if path == "/api/status":
            self._send_json(build_status_payload())
            return
        if path.startswith("/oauth/") and path.endswith("/callback"):
            kind = path.split("/")[2].lower()
            err = (qs.get("error") or [""])[0]
            code = (qs.get("code") or [""])[0]
            st = (qs.get("state") or [""])[0]
            if err:
                self._send_html(_result_page(False, "Connection Cancelled", f"Provider returned: {err}"), 400)
                return
            try:
                rec = consume_state(st, kind)
                cfg = load_config()
                redir = f"{self._base_url()}/oauth/{kind}/callback"
                slug = rec.get("channel_slug", "")
                if kind == "drive":
                    res = exchange_drive_code(
                        code,
                        str(cfg.get("google_client_id") or ""),
                        str(cfg.get("google_client_secret") or ""),
                        redir,
                        DRIVE_TOKEN_PATH,
                    )
                    log(f"Connected Google Drive ({res.get('email', 'ok')})")
                    _WAKE_QUEUE.set()
                    self._send_html(_result_page(True, "Google Drive Connected!", "Return to your France Relay page — the queue is live!"))
                elif kind == "youtube":
                    res = youtube_exchange_code(
                        code,
                        slug,
                        str(cfg.get("google_client_id") or ""),
                        str(cfg.get("google_client_secret") or ""),
                        redir,
                        TOKENS_DIR,
                    )
                    log(f"Connected YouTube for {slug}: {res.get('account_name')}")
                    self._send_html(_result_page(True, f"YouTube Connected ({res.get('account_name')})!", f"Saved locally in France for {slug}."))
                elif kind == "meta":
                    res = meta_exchange_code(
                        code,
                        slug,
                        str(cfg.get("meta_app_id") or ""),
                        str(cfg.get("meta_app_secret") or ""),
                        redir,
                        TOKENS_DIR,
                    )
                    log(f"Connected Meta (IG/FB) for {slug}: Page={res.get('page_name')} IG={res.get('ig_username')}")
                    self._send_html(_result_page(True, "Instagram & Facebook Connected!", f"Linked Page: {res.get('page_name') or 'selected'}. Return to France Relay to confirm."))
                elif kind == "tiktok":
                    res = tiktok_exchange_code(
                        code,
                        slug,
                        str(cfg.get("tiktok_client_key") or ""),
                        str(cfg.get("tiktok_client_secret") or ""),
                        redir,
                        TOKENS_DIR,
                    )
                    log(f"Connected TikTok for {slug}: {res.get('account_name')}")
                    self._send_html(_result_page(True, f"TikTok Connected ({res.get('account_name')})!", f"Saved locally in France for {slug}."))
                else:
                    raise ValueError(f"Unsupported OAuth kind: {kind}")
            except Exception as exc:
                log(f"OAuth {kind} error: {exc}")
                self._send_html(_result_page(False, "Connection Failed", str(exc)[:300]), 400)
            return

        self._send_json({"ok": False, "error": "Not found"}, 404)

    def do_POST(self) -> None:  # noqa: N802
        path = urllib.parse.urlparse(self.path).path
        try:
            body = self._read_json_body()
        except Exception:
            self._send_json({"ok": False, "error": "Invalid JSON"}, 400)
            return

        if path == "/api/config":
            patch = {}
            if "drive_folder_id" in body:
                patch["drive_folder_id"] = str(body["drive_folder_id"] or "").strip()
            if patch:
                save_config(patch)
                if FOLDERS_CACHE_PATH.exists():
                    FOLDERS_CACHE_PATH.unlink(missing_ok=True)
                _WAKE_QUEUE.set()
            self._send_json({"ok": True})
            return

        if path == "/api/meta/select-page":
            try:
                meta_select_page(str(body.get("channel") or ""), str(body.get("page_id") or ""), TOKENS_DIR)
                self._send_json({"ok": True})
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, 400)
            return

        if path == "/api/poll-now":
            _WAKE_QUEUE.set()
            self._send_json({"ok": True})
            return

        if path == "/api/stats-now":
            threading.Thread(target=lambda: sync_stats_once(), daemon=True).start()
            self._send_json({"ok": True})
            return

        if path == "/api/oauth/start":
            kind = str(body.get("kind") or "").lower()
            slug = str(body.get("channel") or "")
            cfg = load_config()
            redir = f"{self._base_url()}/oauth/{kind}/callback"
            try:
                st = create_state(kind, slug)
                if kind == "drive":
                    cid = str(cfg.get("google_client_id") or "").strip()
                    if not cid:
                        raise ValueError("Missing google_client_id in relay_config.json")
                    url = build_drive_auth_url(cid, redir, st)
                elif kind == "youtube":
                    cid = str(cfg.get("google_client_id") or "").strip()
                    if not cid:
                        raise ValueError("Missing google_client_id in relay_config.json")
                    url = youtube_auth_url(cid, redir, st)
                elif kind == "meta":
                    aid = str(cfg.get("meta_app_id") or "").strip()
                    if not aid:
                        raise ValueError("Missing meta_app_id in relay_config.json")
                    url = meta_auth_url(aid, redir, st)
                elif kind == "tiktok":
                    ck = str(cfg.get("tiktok_client_key") or "").strip()
                    if not ck:
                        raise ValueError("Missing tiktok_client_key in relay_config.json")
                    url = tiktok_auth_url(ck, redir, st, include_direct_publish=bool(cfg.get("tiktok_direct_post", False)))
                else:
                    raise ValueError(f"Unknown OAuth kind: {kind}")
                self._send_json({"ok": True, "auth_url": url, "redirect_uri": redir})
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, 400)
            return

        self._send_json({"ok": False, "error": "Not found"}, 404)


def main() -> int:
    open_ui = "--no-browser" not in sys.argv
    cfg = load_config()
    host = str(cfg.get("host") or "127.0.0.1")
    port = int(cfg.get("port") or 8790)

    threading.Thread(target=_queue_loop, daemon=True).start()
    threading.Thread(target=_stats_loop, daemon=True).start()

    server = ThreadingHTTPServer((host, port), RelayHandler)
    url = f"http://{host}:{port}"
    log(f"France Publisher & Auto-Stats Relay ONLINE at {url} (0 Chrome, ~15 MB RAM)")
    if open_ui:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        log("France Relay stopped cleanly.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
