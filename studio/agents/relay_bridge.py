#!/usr/bin/env python3
"""
Algeria Studio <-> France Relay Bridge (`studio/agents/relay_bridge.py`).

Connects your local 3D HQ in Algeria to the shared Google Drive Relay folder:
  - `queue/`   : Uploads finished Shorts (.mp4) + atomic JSON manifest for France PC to publish
  - `results/` : Pulls completed upload results & live URLs from France into `studio.db`
  - `stats/`   : Syncs live YT / IG / FB / TT performance stats into 3D HQ, `/report`, and Berlin!
  - `export_friend_relay_zip()` : Builds a 1-click ready-to-send `france-relay-bundle.zip`
                                  pre-filled with your Master App keys & Drive folder ID
                                  (ZERO local channel tokens or private files included!).
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

STUDIO_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = STUDIO_DIR.parent
FRANCE_RELAY_DIR = REPO_DIR / "france-relay"
STATE_DIR = STUDIO_DIR / "state"
OUTPUT_DIR = STUDIO_DIR / "output"

if str(FRANCE_RELAY_DIR) not in sys.path:
    sys.path.insert(0, str(FRANCE_RELAY_DIR))

from drive_client import DriveClient, build_drive_auth_url, exchange_drive_code  # noqa: E402
from bus import StudioBus, get_channel_config, get_department_agent_id, load_studio_config  # noqa: E402
from social_api import (  # noqa: E402
    _infer_youtube_category,
    consume_oauth_state,
    create_oauth_state,
    get_env_value,
    mask_value,
)

RELAY_DRIVE_TOKEN = STATE_DIR / "tokens" / "france_relay_drive.json"
RELAY_STATE_PATH = STATE_DIR / "france_relay_state.json"
FRANCE_STATS_PATH = STATE_DIR / "france_stats.json"
TOPICS_PATH = STATE_DIR / "telegram_topics.json"

_BRIDGE_LOCK = threading.Lock()


def _atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def load_relay_state() -> dict[str, Any]:
    default = {
        "drive_folder_id": "",
        "drive_folder_url": "",
        "folders": {},
        "queued_jobs": [],
        "results": [],
        "last_sync_at": None,
        "last_bundle_path": None,
    }
    saved = _read_json(RELAY_STATE_PATH, {})
    if isinstance(saved, dict):
        default.update(saved)
    return default


def save_relay_state(data: dict[str, Any]) -> None:
    with _BRIDGE_LOCK:
        _atomic_write_json(RELAY_STATE_PATH, data)


def load_france_stats() -> dict[str, Any]:
    data = _read_json(FRANCE_STATS_PATH, {})
    return data if isinstance(data, dict) else {}


def _get_drive_client() -> DriveClient:
    return DriveClient(
        RELAY_DRIVE_TOKEN,
        get_env_value("YOUTUBE_CLIENT_ID"),
        get_env_value("YOUTUBE_CLIENT_SECRET"),
    )


def get_france_relay_snapshot(base_url: str = "http://127.0.0.1:8787") -> dict[str, Any]:
    """Sanitized status payload for the 3D HQ `PUB` Hub (ZERO raw secrets!)."""
    st = load_relay_state()
    drv = _get_drive_client()
    tok = drv.load_token() or {}
    stats = load_france_stats()
    clean_base = base_url.rstrip("/")

    google_ok = bool(get_env_value("YOUTUBE_CLIENT_ID") and get_env_value("YOUTUBE_CLIENT_SECRET"))
    meta_ok = bool(get_env_value("META_APP_ID") and get_env_value("META_APP_SECRET"))
    tt_ok = bool(get_env_value("TIKTOK_CLIENT_KEY") and get_env_value("TIKTOK_CLIENT_SECRET"))

    return {
        "ok": True,
        "drive_connected": drv.is_connected(),
        "drive_email": tok.get("email", ""),
        "drive_folder_id": st.get("drive_folder_id", ""),
        "drive_folder_url": st.get("drive_folder_url", ""),
        "redirect_uri": f"{clean_base}/api/relay/oauth/drive/callback",
        "friend_redirect_uris": {
            "google_drive": "http://127.0.0.1:8790/oauth/drive/callback",
            "youtube": "http://127.0.0.1:8790/oauth/youtube/callback",
            "meta": "http://127.0.0.1:8790/oauth/meta/callback",
            "tiktok": "http://127.0.0.1:8790/oauth/tiktok/callback",
        },
        "apps": {
            "google": {"configured": google_ok, "masked": mask_value(get_env_value("YOUTUBE_CLIENT_ID"))},
            "meta": {"configured": meta_ok, "masked": mask_value(get_env_value("META_APP_ID"))},
            "tiktok": {"configured": tt_ok, "masked": mask_value(get_env_value("TIKTOK_CLIENT_KEY"))},
        },
        "queued_jobs": (st.get("queued_jobs") or [])[:15],
        "results": (st.get("results") or [])[:15],
        "last_sync_at": st.get("last_sync_at"),
        "last_bundle_path": st.get("last_bundle_path"),
        "stats": stats,
    }


# ---------------------------------------------------------------------------
# OAuth & Drive Folder Provisioning (Algeria Side)
# ---------------------------------------------------------------------------

def start_relay_drive_oauth(redirect_uri: str) -> dict[str, str]:
    cid = get_env_value("YOUTUBE_CLIENT_ID")
    sec = get_env_value("YOUTUBE_CLIENT_SECRET")
    if not cid or not sec:
        raise ValueError("Save your Google Client ID & Client Secret in the PUB tab first (enable Google Drive API in the same project!).")
    state = create_oauth_state("relay", "google_drive")
    return {
        "auth_url": build_drive_auth_url(cid, redirect_uri, state),
        "state": state,
        "redirect_uri": redirect_uri,
    }


def complete_relay_drive_oauth(code: str, state: str, redirect_uri: str) -> dict[str, Any]:
    consume_oauth_state(state, "google_drive")
    cid = get_env_value("YOUTUBE_CLIENT_ID")
    sec = get_env_value("YOUTUBE_CLIENT_SECRET")
    tok = exchange_drive_code(code, cid, sec, redirect_uri, RELAY_DRIVE_TOKEN)
    # Auto-provision `LaCasa_France_Relay/{queue,results,stats}` right away!
    st = load_relay_state()
    folder_info: dict[str, Any] = {}
    try:
        folder_info = setup_relay_folder(st.get("drive_folder_id") or None)
    except Exception:
        folder_info = {}
    return {
        "ok": True,
        "email": tok.get("email", ""),
        **folder_info,
    }


def setup_relay_folder(folder_id: str | None = None) -> dict[str, Any]:
    drv = _get_drive_client()
    folders = drv.ensure_relay_structure(root_folder_id=(folder_id or "").strip() or None)
    st = load_relay_state()
    st["drive_folder_id"] = folders["root_id"]
    st["drive_folder_url"] = folders["root_url"]
    st["folders"] = folders
    save_relay_state(st)
    return {
        "ok": True,
        "drive_folder_id": folders["root_id"],
        "drive_folder_url": folders["root_url"],
        "folders": folders,
    }


# ---------------------------------------------------------------------------
# Push Video to France Queue (Atomic: .mp4 FIRST -> .json Manifest SECOND!)
# ---------------------------------------------------------------------------

def queue_video_for_france(
    channel_slug: str,
    video_path: Path,
    title: str,
    *,
    caption: str | None = None,
    hashtags: list[str] | None = None,
    platforms: list[str] | None = None,
    privacy: str = "private",
    publish_at: str | None = None,
) -> dict[str, Any]:
    mp4 = Path(video_path)
    if not mp4.is_file():
        raise FileNotFoundError(f"Video file not found: {mp4}")

    ch = get_channel_config(channel_slug)
    drv = _get_drive_client()
    if not drv.is_connected():
        raise RuntimeError("Connect Google Drive in the PUB -> FRANCE RELAY panel first.")

    st = load_relay_state()
    folders = st.get("folders") or {}
    if not folders.get("queue_id"):
        res_f = setup_relay_folder(st.get("drive_folder_id") or None)
        folders = res_f["folders"]
        st = load_relay_state()

    job_id = f"fr-{ch['slug']}-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
    tags = hashtags or (ch.get("publishing") or {}).get("hashtags") or ["#shorts", "#viral"]
    clean_title = (title or mp4.stem).strip()
    clean_caption = (caption or "").strip() or f"{clean_title}\n\n{' '.join(tags)}"
    plats = [str(p).strip().lower() for p in (platforms or ["youtube", "instagram", "facebook", "tiktok"]) if str(p).strip()]

    # Pre-publish LUKE-IG Quality Gate: humanize prose + enforce Instagram's 5-hashtag cap before PJ dispatches!
    ig_qa_meta: dict[str, Any] = {}
    try:
        from strategy_tools import run_ig_quality_gate

        ig_qa = run_ig_quality_gate(
            clean_title,
            clean_caption,
            tags,
            channel_id=str(ch.get("channel_id") or "hq"),
            job_id=job_id,
            handoff_to_pj=True,
        )
        clean_title = ig_qa.get("cleaned_title") or clean_title
        if "instagram" in plats:
            clean_caption = ig_qa.get("ig_caption") or clean_caption
            tags = ig_qa.get("ig_hashtags") or tags[:5]
        else:
            clean_caption = ig_qa.get("cleaned_caption") or clean_caption
            tags = ig_qa.get("all_hashtags") or tags[:8]
        ig_qa_meta = {
            "human_score": ig_qa.get("human_score"),
            "hook_score": ig_qa.get("hook_score"),
            "ig_hashtags": ig_qa.get("ig_hashtags"),
            "passed": ig_qa.get("passed"),
        }
    except Exception:
        ig_qa_meta = {}

    bus = StudioBus()
    agent_id = get_department_agent_id("publisher")
    bus.emit(
        agent_id,
        ch["channel_id"],
        "publisher",
        "upload_tower",
        "working",
        f"Dispatched PJ-API -> France Drive Relay ({', '.join(p.upper() for p in plats)})...",
        progress=0.1,
    )
    bus.emit(
        "pub-api-worker",
        ch["channel_id"],
        "sub_pub",
        "pub_sub_1",
        "working",
        f"Uploading '{clean_title}' to France Relay Drive queue...",
        progress=0.15,
    )

    def _prog(frac: float, msg: str) -> None:
        bus.emit("pub-api-worker", ch["channel_id"], "sub_pub", "pub_sub_1", "working", msg, progress=min(0.95, 0.15 + frac * 0.8))
        bus.emit(agent_id, ch["channel_id"], "publisher", "upload_tower", "working", msg, progress=min(0.92, 0.1 + frac * 0.8))

    # STEP 1: Upload full .mp4 binary first
    vid_file = drv.upload_file_resumable(
        folders["queue_id"],
        mp4,
        remote_name=f"{job_id}.mp4",
        progress_cb=_prog,
    )
    vid_id = str(vid_file.get("id") or "")
    if not vid_id:
        raise RuntimeError("Drive upload finished without returning a file ID.")

    # STEP 2: Atomically commit JSON manifest (France worker only picks up jobs once JSON appears!)
    manifest = {
        "job_id": job_id,
        "channel": ch["slug"],
        "display_name": ch["display_name"],
        "title": clean_title,
        "caption": clean_caption,
        "hashtags": tags,
        "ig_qa": ig_qa_meta,
        "platforms": plats,
        "privacy": (privacy or "private").strip().lower(),
        "publish_at": (publish_at or "").strip() or None,
        "video_file_id": vid_id,
        "video_name": f"{job_id}.mp4",
        "size_mb": round(mp4.stat().st_size / (1024 * 1024), 2),
        "queued_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    drv.upload_json(folders["queue_id"], f"{job_id}.json", manifest, overwrite=True)

    queued = list(st.get("queued_jobs") or [])
    queued.insert(0, {**manifest, "status": "queued_for_france"})
    st["queued_jobs"] = queued[:30]
    save_relay_state(st)

    bus.emit(
        "pub-api-worker",
        ch["channel_id"],
        "sub_pub",
        "pub_sub_1",
        "done",
        f"Queued '{clean_title}' -> France Relay ({', '.join(p.upper() for p in plats)})",
        progress=1.0,
    )
    bus.emit(
        agent_id,
        ch["channel_id"],
        "publisher",
        "upload_tower",
        "done",
        f"PJ-API queued '{clean_title}' for France Relay ({', '.join(p.upper() for p in plats)})!",
        progress=1.0,
    )
    return {"ok": True, "job": manifest}


# ---------------------------------------------------------------------------
# Sync Upload Results & Live Stats Back From France -> 3D HQ + SQLite + Berlin
# ---------------------------------------------------------------------------

def sync_from_france() -> dict[str, Any]:
    drv = _get_drive_client()
    if not drv.is_connected():
        return {"ok": False, "error": "Google Drive is not connected yet."}

    st = load_relay_state()
    folders = st.get("folders") or {}
    if not folders.get("results_id") or not folders.get("stats_id"):
        if not st.get("drive_folder_id"):
            return {"ok": False, "error": "Relay folder is not set up yet."}
        res_f = setup_relay_folder(st["drive_folder_id"])
        folders = res_f["folders"]
        st = load_relay_state()

    bus = StudioBus()
    existing_results = {r.get("job_id"): r for r in (st.get("results") or []) if isinstance(r, dict)}
    new_results_count = 0

    # 1. Pull completed upload results from France
    r_files = drv.list_files(folders["results_id"], page_size=50)
    for rf in r_files:
        if not str(rf.get("name", "")).lower().endswith(".json"):
            continue
        try:
            doc = drv.download_json(rf["id"])
        except Exception:
            continue
        jid = str(doc.get("job_id") or "")
        if not jid:
            continue
        if jid not in existing_results:
            new_results_count += 1
            ch_slug = str(doc.get("channel") or "")
            try:
                ch_id = get_channel_config(ch_slug)["channel_id"]
            except Exception:
                ch_id = ch_slug or "channel-01"
            for item in doc.get("results") or []:
                bus.record_upload(
                    jid,
                    ch_id,
                    str(item.get("platform") or "unknown"),
                    "ok" if item.get("ok") else "error",
                    str(item.get("mode") or "france_relay"),
                    post_url=item.get("post_url"),
                    error=item.get("error"),
                )
        existing_results[jid] = doc
        # Mark matching queued job as completed
        for q in st.get("queued_jobs") or []:
            if q.get("job_id") == jid:
                q["status"] = "uploaded_from_france" if doc.get("ok") else "partial_or_error"
                q["finished_at"] = doc.get("finished_at")
        # Clean up synced result file from Drive so folder stays tidy
        try:
            drv.delete_file(rf["id"])
        except Exception:
            pass

    merged_results = sorted(existing_results.values(), key=lambda x: str(x.get("finished_at") or ""), reverse=True)[:30]
    st["results"] = merged_results
    st["last_sync_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    save_relay_state(st)

    # 2. Pull latest multi-platform stats from Drive `stats/stats_latest.json` via PJ-STAT!
    stats_updated = False
    s_files = drv.list_files(folders["stats_id"], name_equals="stats_latest.json", page_size=5)
    if s_files:
        bus.emit("pub-stats-worker", "hq", "sub_pub", "pub_sub_2", "working", "Syncing live YT/IG/FB/TT stats from France...", progress=0.5)
        try:
            stats_doc = drv.download_json(s_files[0]["id"])
            if isinstance(stats_doc, dict) and stats_doc.get("channels") is not None:
                _atomic_write_json(FRANCE_STATS_PATH, stats_doc)
                stats_updated = True
                ch_cnt = len(stats_doc.get("channels") or {})
                bus.emit("pub-stats-worker", "hq", "sub_pub", "pub_sub_2", "done", f"Synced live stats for {ch_cnt} channel(s) -> Luke", progress=1.0)
                bus.send_dept_message(
                    "publishing",
                    "PJ-STAT",
                    "strategy",
                    "Luke",
                    "stats_sync",
                    f"Synced live multi-platform views & follower stats from France ({ch_cnt} channels) -> Strategy Dept",
                    payload={"channels": list((stats_doc.get("channels") or {}).keys())},
                )
        except Exception as exc:
            bus.emit("pub-stats-worker", "hq", "sub_pub", "pub_sub_2", "warning", f"Stats sync note: {str(exc)[:100]}", progress=1.0)

    return {
        "ok": True,
        "new_results": new_results_count,
        "stats_updated": stats_updated,
        "last_sync_at": st["last_sync_at"],
    }


def get_latest_france_stats_summary(channel_slug: str | None = None) -> str:
    """Compact plain-text performance summary injected into Berlin strategy & Telegram `/report`."""
    stats = load_france_stats()
    channels = stats.get("channels") or {}
    if not channels:
        return ""
    lines: list[str] = [f"Live Multi-Platform Stats from France (synced {stats.get('updated_at', 'recent')}):"]
    targets = [channel_slug] if channel_slug and channel_slug in channels else list(channels.keys())
    for slug in targets:
        ch = channels.get(slug) or {}
        summ = ch.get("summary") or {}
        plats = ch.get("platforms") or {}
        plat_bits: list[str] = []
        for pname in ("youtube", "instagram", "facebook", "tiktok"):
            pd = plats.get(pname)
            if isinstance(pd, dict) and pd.get("ok"):
                fol = pd.get("subscribers") if pname == "youtube" else pd.get("followers")
                vws = pd.get("total_views")
                bit = f"{pname.upper()}: {fol:,} fol"
                if vws is not None:
                    bit += f", {vws:,} views"
                plat_bits.append(bit)
        lines.append(
            f"- {ch.get('display_name', slug)}: {summ.get('total_followers', 0):,} total followers | "
            f"{summ.get('total_views', 0):,} tracked views" + (f" ({' · '.join(plat_bits)})" if plat_bits else "")
        )
        for tv in (summ.get("top_videos") or [])[:3]:
            lines.append(f"    • Top [{str(tv.get('platform', '')).upper()}] {tv.get('views', 0):,} views — {str(tv.get('title', ''))[:65]}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 1-Click Clean Friend Bundle Zip Exporter (ZERO Algeria Personal Tokens!)
# ---------------------------------------------------------------------------

def export_friend_relay_zip(*, include_telegram_ping: bool = True) -> dict[str, Any]:
    """
    Build `studio/output/france-relay-bundle.zip` pre-configured with your Master App keys,
    shared `drive_folder_id`, and channel roster — ready to drag-and-drop to your friend in France!
    NEVER includes any Algeria tokens, Chrome profiles, or private chat files.
    """
    cfg = load_studio_config()
    st = load_relay_state()
    topics = _read_json(TOPICS_PATH, {}) or {}
    hq_cid = topics.get("hq_chat_id") or ""
    reports_tid = ((topics.get("topics") or {}).get("reports") or {}).get("thread_id")

    ch_entries = []
    for ch in cfg.get("channels") or []:
        ch_entries.append(
            {
                "slug": ch["slug"],
                "display_name": ch["display_name"],
                "handle": ch.get("handle", ""),
                "niche": ch.get("niche", ""),
                "category_id": _infer_youtube_category(ch),
                "hashtags": (ch.get("publishing") or {}).get("hashtags") or ["#shorts", "#viral"],
            }
        )

    relay_cfg = {
        "relay_name": "La Casa del Contenido — France Publisher Relay",
        "host": "127.0.0.1",
        "port": 8790,
        "poll_interval_sec": 20,
        "stats_interval_min": 180,
        "drive_folder_id": st.get("drive_folder_id", ""),
        "google_client_id": get_env_value("YOUTUBE_CLIENT_ID"),
        "google_client_secret": get_env_value("YOUTUBE_CLIENT_SECRET"),
        "meta_app_id": get_env_value("META_APP_ID"),
        "meta_app_secret": get_env_value("META_APP_SECRET"),
        "tiktok_client_key": get_env_value("TIKTOK_CLIENT_KEY"),
        "tiktok_client_secret": get_env_value("TIKTOK_CLIENT_SECRET"),
        "tiktok_direct_post": False,
        "telegram_bot_token": get_env_value("TELEGRAM_BOT_TOKEN") if include_telegram_ping else "",
        "telegram_chat_id": hq_cid if include_telegram_ping else "",
        "telegram_thread_id": reports_tid if include_telegram_ping else None,
        "channels": ch_entries,
    }

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    zip_path = OUTPUT_DIR / "france-relay-bundle.zip"
    files_to_pack = [
        "drive_client.py",
        "platforms.py",
        "relay_app.py",
        "start-france-relay.bat",
        "install-autostart.ps1",
        "README_FOR_FRIEND.txt",
    ]
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for fname in files_to_pack:
            src = FRANCE_RELAY_DIR / fname
            if src.exists():
                zf.write(src, arcname=f"france-relay/{fname}")
        zf.writestr(
            "france-relay/relay_config.json",
            json.dumps(relay_cfg, indent=2, ensure_ascii=False),
        )

    st["last_bundle_path"] = str(zip_path)
    save_relay_state(st)
    return {
        "ok": True,
        "zip_path": str(zip_path),
        "size_kb": round(zip_path.stat().st_size / 1024, 1),
        "channels_included": [c["slug"] for c in ch_entries],
        "has_drive_folder": bool(relay_cfg["drive_folder_id"]),
        "apps_included": {
            "google": bool(relay_cfg["google_client_id"]),
            "meta": bool(relay_cfg["meta_app_id"]),
            "tiktok": bool(relay_cfg["tiktok_client_key"]),
        },
    }
