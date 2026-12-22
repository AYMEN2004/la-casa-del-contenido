#!/usr/bin/env python3
"""
Live 3D Pixel-Art Company HQ Backend Server (`studio/hq-server/server.py`).

Runs on http://127.0.0.1:8787 and bridges the REAL multi-agent studio to the 3D frontend:
  - GET  /                   -> Built 3D Pixel-Art HQ web app (`studio/hq-web/dist`)
  - WS   /ws                 -> Real-time WebSocket stream of agent movements, jobs & alerts
  - POST /api/event          -> Instant push endpoint called by `bus.py` (`StudioBus.emit`)
  - GET  /api/snapshot       -> Current SQLite snapshot + crew roster + recent events + outputs
  - POST /api/ceo/run        -> Spawns real `ceo_orchestrator.py run` subprocess live!
  - POST /api/ceo/resume     -> Resumes any quota-paused job from its exact SQLite checkpoint
  - GET  /api/outputs        -> Lists rendered Ranking Shorts MP4s
  - GET  /api/video/{rel}    -> Streams rendered MP4 directly into the 3D HQ side preview player
"""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

STUDIO_DIR = Path(__file__).resolve().parent.parent
AGENTS_DIR = STUDIO_DIR / "agents"
WEB_DIST_DIR = STUDIO_DIR / "hq-web" / "dist"
OUTPUT_DIR = STUDIO_DIR / "output"

sys.path.insert(0, str(AGENTS_DIR))
from agent_chat import clear_private_chat, get_private_chat, send_private_chat  # noqa: E402
from bus import (  # noqa: E402
    DEPARTMENT_SUBAGENTS,
    EVENTS_PATH,
    StudioBus,
    get_default_channel_slug,
    load_studio_config,
)
from dev_engineer_agent import (  # noqa: E402
    ECOSYSTEM_LAST_PATH,
    discard_proposal,
    install_vetted_skill,
    list_installed_skills,
    load_rd_store,
    merge_proposal,
    prototype_proposal,
    queue_custom_proposal,
    rollback_proposal,
    run_rd_audit,
    search_ecosystem,
)
from scheduler import (  # noqa: E402
    compute_due_channels,
    get_scheduler_snapshot,
    load_scheduler_config,
    load_scheduler_state,
    run_scheduled_channel,
    save_scheduler_config,
    stop_active_scheduled_run,
)
from publisher_agent import run_publisher  # noqa: E402
from relay_bridge import (  # noqa: E402
    complete_relay_drive_oauth,
    export_friend_relay_zip,
    get_france_relay_snapshot,
    queue_video_for_france,
    setup_relay_folder,
    start_relay_drive_oauth,
    sync_from_france,
)
from social_api import (  # noqa: E402
    build_youtube_auth_url,
    complete_youtube_oauth,
    delete_channel_token,
    get_publish_hub_status,
    save_studio_env_keys,
)

def get_crew_roster() -> dict[str, dict[str, Any]]:
    """Build canonical named crew roster dynamically from the primary channel in channels.json."""
    try:
        cfg = load_studio_config()
        chs = cfg.get("channels") or []
        ch = next((c for c in chs if c.get("enabled", True)), chs[0] if chs else {})
    except Exception:
        ch = {}
    slug = str(ch.get("slug") or "channel1")
    ch_id = str(ch.get("channel_id") or "channel-01")
    display = str(ch.get("display_name") or "Channel 01")
    return {
        "ceo": {
            "name": "The Professor",
            "subtitle": "CEO & Mastermind",
            "department": "executive",
            "is_subagent": False,
            "office": "hq_ceo",
            "home_station": "ceo_desk",
            "accent": "#e11d48",
            "avatar_type": "professor",
            "bio": "Sergio Marquina. Single point of contact with you. Never touches worker tasks directly—delegates strategy strictly to Luke.",
        },
        "content-advisor": {
            "name": "Luke",
            "subtitle": "Head of Strategy Dept",
            "department": "strategy",
            "is_subagent": False,
            "office": "hq_advisor",
            "home_station": "advisor_desk",
            "accent": "#f59e0b",
            "avatar_type": "berlin",
            "bio": "Head of Strategy Department (with sub-agents LUKE-TREND & LUKE-IG). Runs 30-day viral trend hunts, scores hooks, enforces Instagram's 5-hashtag & humanizer QA gate, reads live stats from PJ, and dispatches briefs to SIMO & Flow.",
        },
        "shared-flow-agent": {
            "name": "Flow",
            "subtitle": "Head of AI Generation Lab",
            "department": "ai_lab",
            "is_subagent": False,
            "office": "shared_ai",
            "home_station": "flow_studio",
            "accent": "#06b6d4",
            "avatar_type": "nairobi",
            "bio": "Leads the standalone External AI Generation Lab outside all channel offices. Forges viral AI hooks & visual assets.",
        },
        f"{slug}-scraper": {
            "name": "SIMO",
            "subtitle": "Head of Scouting Dept",
            "department": "scouting",
            "is_subagent": False,
            "office": "dept_scouting",
            "home_station": "scout_terminal",
            "accent": "#38bdf8",
            "avatar_type": "rio",
            "bio": f"Leads the Scouting Department (with sub-agents SIMO-TT & SIMO-DL). Hunts fresh viral clips across TikTok & Instagram and hands verified batches to SYC.",
        },
        f"{slug}-editor": {
            "name": "SYC",
            "subtitle": "Head of Editing Dept",
            "department": "editing",
            "is_subagent": False,
            "office": "dept_editing",
            "home_station": "edit_bay",
            "accent": "#a855f7",
            "avatar_type": "denver",
            "bio": f"Leads the Editing Department (with sub-agents SYC-REN & SYC-QC). Directs 12-frame Vision edits, Remotion renders, -14 LUFS QC & SHA-256 handoff to PJ.",
        },
        f"{slug}-publisher": {
            "name": "PJ",
            "subtitle": "Head of Publishing Dept",
            "department": "publishing",
            "is_subagent": False,
            "office": "dept_publishing",
            "home_station": "upload_tower",
            "accent": "#10b981",
            "avatar_type": "helsinki",
            "bio": f"Leads the Publishing Department (with sub-agents PJ-API & PJ-STAT). Dispatches Shorts via Zero-Chrome APIs & France Relay and feeds live stats back to Luke.",
        },
        "systems-engineer": {
            "name": "Palermo",
            "subtitle": "Head of R&D Engineering",
            "department": "rd",
            "is_subagent": False,
            "office": "hq_rd",
            "home_station": "rd_lab",
            "accent": "#84cc16",
            "avatar_type": "palermo",
            "bio": "Chief Systems Engineer, Harness² R&D & On-Demand Ecosystem Researcher (with Claude escalation partners CLAUDE-CODE & CLAUDE-SEC). Audits studio telemetry and prototypes approved builds in isolated Git worktrees.",
        },
        "claude-3d-director": {
            "name": "CLAUDE-3D",
            "subtitle": "Head of 3D Dept • Opus 5.6",
            "department": "3d_animation",
            "is_subagent": False,
            "office": "dept_3d",
            "home_station": "claude_3d_desk",
            "accent": "#f97316",
            "avatar_type": "claude_3d",
            "bio": "Claude Opus 5.6 Lead 3D Animation Director — STRICTLY Blender 3D animations only (Channel 3 & future 3D channels) using 95 blender-skills, BlenderMCP, Colab NVIDIA GPU Cycles, and Reallusion character handoffs.",
        },
        **{
            w["agent_id"]: {
                "name": w["name"],
                "subtitle": w["subtitle"],
                "department": w["parent_dept"],
                "is_subagent": True,
                "office": "hq_advisor" if w["parent_dept"] == "strategy" else ("hq_rd" if w["parent_dept"] == "rd" else ("dept_3d" if w["parent_dept"] == "3d_animation" else f"dept_{w['parent_dept']}")),
                "home_station": w["station"],
                "accent": w["accent"],
                "avatar_type": w["avatar_type"],
                "bio": f"Specialist sub-agent inside the {w['parent_dept'].title()} Department ({w['subtitle']}).",
            }
            for workers in DEPARTMENT_SUBAGENTS.values()
            for w in workers
        },
    }


CREW_ROSTER: dict[str, dict[str, Any]] = get_crew_roster()


class ConnectionManager:
    def __init__(self) -> None:
        self.clients: set[WebSocket] = set()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self.clients.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        self.clients.discard(ws)

    async def broadcast(self, message: dict[str, Any]) -> None:
        if not self.clients:
            return
        payload = json.dumps(message, ensure_ascii=False)
        dead: list[WebSocket] = []
        for ws in list(self.clients):
            try:
                await ws.send_text(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.clients.discard(ws)


ws_manager = ConnectionManager()
active_run_proc: subprocess.Popen[str] | None = None
_last_event_offset: int = 0

MEETINGS_DIR = STUDIO_DIR / "state" / "meetings"
meeting_state: dict[str, Any] = {
    "active": False,
    "meeting_id": None,
    "channel": get_default_channel_slug(),
    "topic": None,
    "agenda": None,
    "active_speaker_id": None,
    "active_bubble": None,
    "seat_assignments": {},
    "turns": [],
    "total_turns": 0,
    "approved_title": None,
    "obsidian_minutes": None,
}


def _load_latest_meeting_if_idle() -> dict[str, Any]:
    if meeting_state["active"] or meeting_state["turns"]:
        return meeting_state
    latest = MEETINGS_DIR / "latest_meeting.json"
    if latest.exists():
        try:
            data = json.loads(latest.read_text(encoding="utf-8"))
            return {
                "active": False,
                "meeting_id": data.get("meeting_id"),
                "channel": data.get("channel") or get_default_channel_slug(),
                "topic": data.get("approved_title"),
                "agenda": data.get("agenda"),
                "active_speaker_id": None,
                "active_bubble": None,
                "seat_assignments": {},
                "turns": data.get("turns", []),
                "total_turns": len(data.get("turns", [])),
                "approved_title": data.get("approved_title"),
                "obsidian_minutes": data.get("obsidian_minutes"),
            }
        except Exception:
            pass
    return meeting_state


def read_recent_events(limit: int = 60) -> list[dict[str, Any]]:
    if not EVENTS_PATH.exists():
        return []
    lines = EVENTS_PATH.read_text(encoding="utf-8", errors="replace").splitlines()
    out = []
    for ln in lines[-limit:]:
        ln = ln.strip()
        if not ln:
            continue
        try:
            out.append(json.loads(ln))
        except Exception:
            continue
    return out


def list_rendered_videos() -> list[dict[str, Any]]:
    videos: list[dict[str, Any]] = []
    if not OUTPUT_DIR.exists():
        return videos
    default_slug = get_default_channel_slug()
    for mp4 in sorted(OUTPUT_DIR.rglob("*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True):
        rel = mp4.relative_to(OUTPUT_DIR).as_posix()
        ch_slug = rel.split("/", 1)[0] if "/" in rel else default_slug
        videos.append(
            {
                "name": mp4.name,
                "rel_path": rel,
                "channel": ch_slug,
                "url": f"/api/video/{rel}",
                "size_mb": round(mp4.stat().st_size / (1024 * 1024), 2),
                "mtime": int(mp4.stat().st_mtime),
            }
        )
    return videos[:40]


def build_full_snapshot() -> dict[str, Any]:
    bus = StudioBus()
    running = active_run_proc is not None and active_run_proc.poll() is None
    if not running and not scheduler_running:
        try:
            bus.reconcile_stale_jobs()
        except Exception:
            pass
    snap = bus.get_snapshot()
    cfg = load_studio_config()

    # Merge SQLite live agent states with canonical crew roster so all 7 named characters always appear
    roster = get_crew_roster()
    state_by_id = {a["agent_id"]: a for a in snap.get("agents", [])}
    enriched_agents = []
    for agent_id, meta in roster.items():
        st = state_by_id.get(agent_id) or {
            "agent_id": agent_id,
            "channel_id": "hq" if meta["office"].startswith("hq") else meta["office"],
            "role": agent_id,
            "station": meta["home_station"],
            "status": "idle",
            "progress": 0.0,
            "message": "Standing by for orders",
            "needs_human": 0,
            "updated_at": snap["ts"],
        }
        enriched_agents.append({**st, **meta})

    # Include any future channels' agents dynamically too
    for agent_id, st in state_by_id.items():
        if agent_id not in roster:
            enriched_agents.append(
                {
                    **st,
                    "name": agent_id,
                    "subtitle": st.get("role", "Agent"),
                    "office": st.get("channel_id", "hq"),
                    "home_station": st.get("station", "ceo_desk"),
                    "accent": "#94a3b8",
                    "avatar_type": "rio",
                    "bio": "Autonomous studio agent.",
                }
            )

    running = active_run_proc is not None and active_run_proc.poll() is None
    return {
        "type": "snapshot",
        "ts": snap["ts"],
        "studio_name": cfg.get("studio_name", "Antigravity Shorts Company"),
        "pipeline_running": running,
        "used_clips_count": snap["used_clips_count"],
        "channels": cfg.get("channels", []),
        "agents": enriched_agents,
        "recent_jobs": snap.get("recent_jobs", []),
        "recent_uploads": snap.get("recent_uploads", []),
        "recent_events": read_recent_events(50),
        "dept_messages": snap.get("dept_messages", []),
        "videos": list_rendered_videos(),
        "meeting": _load_latest_meeting_if_idle(),
        "scheduler": get_scheduler_snapshot(),
        "publish_hub": get_publish_hub_status(),
        "france_relay": get_france_relay_snapshot(),
    }


async def tail_events_loop() -> None:
    """Backup file tailer so CLI runs executed outside the web UI still animate live."""
    global _last_event_offset
    if EVENTS_PATH.exists():
        _last_event_offset = EVENTS_PATH.stat().st_size
    while True:
        await asyncio.sleep(0.5)
        try:
            if not EVENTS_PATH.exists():
                continue
            size = EVENTS_PATH.stat().st_size
            if size < _last_event_offset:
                _last_event_offset = 0
            if size > _last_event_offset:
                with EVENTS_PATH.open("r", encoding="utf-8", errors="replace") as fh:
                    fh.seek(_last_event_offset)
                    chunk = fh.read()
                    _last_event_offset = fh.tell()
                for ln in chunk.splitlines():
                    ln = ln.strip()
                    if not ln:
                        continue
                    try:
                        ev = json.loads(ln)
                        meta = get_crew_roster().get(ev.get("agent_id", ""), {})
                        await ws_manager.broadcast({"type": "event", "event": {**ev, **meta}})
                    except Exception:
                        pass
        except Exception:
            pass


telegram_bot_proc: subprocess.Popen[str] | None = None


def _has_telegram_token() -> bool:
    env_file = STUDIO_DIR / ".env"
    if not env_file.exists():
        return False
    for raw in env_file.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if line.startswith("TELEGRAM_BOT_TOKEN="):
            val = line.split("=", 1)[1].strip().strip('"').strip("'")
            return bool(val)
    return False


scheduler_running: bool = False


async def scheduler_tick_loop() -> None:
    """Single-engine background daily scheduler loop (checks every 30s; same-day catch-up only)."""
    global scheduler_running
    await asyncio.sleep(6)
    while True:
        try:
            busy = scheduler_running or (active_run_proc is not None and active_run_proc.poll() is None)
            if not busy:
                cfg = load_scheduler_config()
                state = load_scheduler_state()
                due = compute_due_channels(cfg, state)
                if due:
                    ch_slug = due[0]
                    scheduler_running = True
                    await ws_manager.broadcast(build_full_snapshot())
                    try:
                        await asyncio.to_thread(run_scheduled_channel, ch_slug, cfg)
                    finally:
                        scheduler_running = False
                        await ws_manager.broadcast(build_full_snapshot())
        except Exception:
            scheduler_running = False
        await asyncio.sleep(30)


async def france_relay_sync_loop() -> None:
    """Quiet background sync pulling completed France upload results & live stats from Drive every 90s."""
    await asyncio.sleep(12)
    while True:
        try:
            snap = get_france_relay_snapshot()
            if snap.get("drive_connected") and snap.get("drive_folder_id"):
                res = await asyncio.to_thread(sync_from_france)
                if res.get("ok") and (res.get("new_results") or res.get("stats_updated")):
                    await ws_manager.broadcast(build_full_snapshot())
        except Exception:
            pass
        await asyncio.sleep(90)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global telegram_bot_proc
    try:
        StudioBus().reconcile_stale_jobs()
    except Exception:
        pass
    task = asyncio.create_task(tail_events_loop())
    sched_task = asyncio.create_task(scheduler_tick_loop())
    relay_task = asyncio.create_task(france_relay_sync_loop())
    if _has_telegram_token():
        bot_script = AGENTS_DIR / "telegram_bot.py"
        if bot_script.exists():
            telegram_bot_proc = subprocess.Popen([sys.executable, str(bot_script)])
    try:
        yield
    finally:
        task.cancel()
        sched_task.cancel()
        relay_task.cancel()
        if telegram_bot_proc is not None and telegram_bot_proc.poll() is None:
            telegram_bot_proc.terminate()


app = FastAPI(title="La Casa del Contenido — 3D Pixel-Art Company HQ", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:8787", "http://localhost:8787"],
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type"],
)


class CeoRunRequest(BaseModel):
    channel: str = Field(default_factory=get_default_channel_slug)
    direction: str | None = None
    custom_hook_path: str | None = None
    dry_run: bool = True
    use_flow: bool = False
    live: bool = False
    skip_publish: bool = False
    simulate_quota_at: str | None = None
    with_meeting: bool = False


class MeetingStartRequest(BaseModel):
    channel: str = Field(default_factory=get_default_channel_slug)
    agenda: str | None = None
    use_flow: bool = False
    auto_produce: bool = False
    dry_run: bool = False
    pace_sec: float = 3.2


class CeoResumeRequest(BaseModel):
    job_id: str
    channel: str = Field(default_factory=get_default_channel_slug)
    dry_run: bool = True
    live: bool = False


class ManualRunRequest(BaseModel):
    channel: str = Field(default_factory=get_default_channel_slug)
    title: str
    clip_urls: list[str]
    hook_source: str | None = None
    topic_color: str = "#00E5FF"
    style_notes: str | None = None
    engagement_bait: bool = True
    caption: str | None = None
    skip_publish: bool = True
    live: bool = False


class RdEcosystemRequest(BaseModel):
    need: str


class RdSkillInstallRequest(BaseModel):
    package: str


class SchedulerUpdateRequest(BaseModel):
    mode: str | None = None
    run_time: str | None = None
    with_meeting: bool | None = None
    channels: list[str] | None = None
    kill_switch: bool | None = None
    notify_telegram: bool | None = None


class DirectChatRequest(BaseModel):
    message: str


class DirectChatClearRequest(BaseModel):
    clear_directives: bool = False


class RdAuditRequest(BaseModel):
    focus: str | None = None


class RdCustomProposalRequest(BaseModel):
    title: str
    goal: str
    category: str = "workflow"


class VideoActionRequest(BaseModel):
    rel_path: str


class PublishAppConfigRequest(BaseModel):
    youtube_client_id: str | None = None
    youtube_client_secret: str | None = None
    meta_app_id: str | None = None
    meta_app_secret: str | None = None
    tiktok_client_key: str | None = None
    tiktok_client_secret: str | None = None


class OAuthStartRequest(BaseModel):
    channel: str = Field(default_factory=get_default_channel_slug)


class DisconnectPlatformRequest(BaseModel):
    channel: str
    platform: str


class DirectPublishRequest(BaseModel):
    channel: str = Field(default_factory=get_default_channel_slug)
    rel_path: str
    title: str
    caption: str | None = None
    hashtags: list[str] | None = None
    platforms: list[str] = Field(default_factory=lambda: ["youtube"])
    privacy: str = "private"  # private | unlisted | public
    publish_at: str | None = None
    api_only: bool = True


class RelayFolderRequest(BaseModel):
    folder_id: str | None = None


class RelayQueueRequest(BaseModel):
    channel: str = Field(default_factory=get_default_channel_slug)
    rel_path: str
    title: str
    caption: str | None = None
    hashtags: list[str] | None = None
    platforms: list[str] = Field(default_factory=lambda: ["youtube", "instagram", "facebook", "tiktok"])
    privacy: str = "private"
    publish_at: str | None = None


def _resolve_output_video(rel_path: str, require_mp4: bool = False) -> Path:
    clean = (rel_path or "").strip().lstrip("/\\")
    if not clean:
        raise HTTPException(status_code=400, detail="Missing rel_path")
    output_root = OUTPUT_DIR.resolve()
    target = (output_root / clean).resolve()
    try:
        target.relative_to(output_root)
    except ValueError as exc:
        raise HTTPException(status_code=403, detail="Invalid video path") from exc
    if target == output_root:
        raise HTTPException(status_code=400, detail="Invalid video path")
    if require_mp4 and target.suffix.lower() != ".mp4":
        raise HTTPException(status_code=400, detail="Only .mp4 files can be deleted")
    if not target.is_file():
        raise HTTPException(status_code=404, detail="Video not found")
    return target


@app.get("/api/snapshot")
async def api_snapshot() -> dict[str, Any]:
    return build_full_snapshot()


@app.get("/api/outputs")
async def api_outputs() -> dict[str, Any]:
    return {"videos": list_rendered_videos()}


@app.get("/api/video/{rel_path:path}")
async def api_video(rel_path: str):
    target = (OUTPUT_DIR / rel_path).resolve()
    if not str(target).startswith(str(OUTPUT_DIR.resolve())) or not target.exists():
        raise HTTPException(status_code=404, detail="Video not found")
    return FileResponse(str(target), media_type="video/mp4", filename=target.name)


def _win_desktop_name() -> str:
    if sys.platform != "win32":
        return "Default"
    try:
        import ctypes

        u32 = ctypes.windll.user32
        k32 = ctypes.windll.kernel32
        hdesk = u32.GetThreadDesktop(k32.GetCurrentThreadId())
        buf = ctypes.create_unicode_buffer(256)
        needed = ctypes.c_uint32(0)
        if u32.GetUserObjectInformationW(hdesk, 2, buf, ctypes.sizeof(buf), ctypes.byref(needed)):
            return buf.value or "Default"
    except Exception:
        pass
    return "Default"


@app.post("/api/videos/reveal")
async def api_videos_reveal(req: VideoActionRequest) -> JSONResponse:
    target = _resolve_output_video(req.rel_path)
    folder = target.parent
    revealed = True
    note = ""
    if sys.platform == "win32":
        desk = _win_desktop_name()
        if desk.lower() != "default":
            # Running inside an isolated non-interactive desktop (e.g. an AI background shell):
            # don't spawn invisible explorer.exe processes — return exact paths so the UI copies them cleanly.
            revealed = False
            note = "HQ server is running in a background terminal. Double-click open-3d-company-hq.bat to run HQ on your desktop so Explorer pops open directly."
        else:
            import os

            explorer = Path(os.environ.get("WINDIR", r"C:\Windows")) / "explorer.exe"
            si = subprocess.STARTUPINFO()
            si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            si.wShowWindow = 5  # SW_SHOW
            subprocess.Popen(
                f'"{explorer}" /select,"{target}"',
                startupinfo=si,
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
                close_fds=True,
            )
    elif sys.platform == "darwin":
        subprocess.Popen(["open", "-R", str(target)])
    else:
        subprocess.Popen(["xdg-open", str(folder)])
    return JSONResponse(
        {
            "ok": True,
            "revealed": revealed,
            "rel_path": req.rel_path,
            "file_path": str(target),
            "folder_path": str(folder),
            "note": note,
        }
    )


@app.post("/api/videos/delete")
async def api_videos_delete(req: VideoActionRequest) -> JSONResponse:
    target = _resolve_output_video(req.rel_path, require_mp4=True)
    try:
        target.unlink()
    except OSError as exc:
        raise HTTPException(status_code=500, detail=f"Failed to delete video: {exc}") from exc
    videos = list_rendered_videos()
    await ws_manager.broadcast(build_full_snapshot())
    return JSONResponse({"ok": True, "videos": videos})


@app.post("/api/event")
async def api_push_event(event: dict[str, Any]) -> dict[str, Any]:
    """Instant real-time event hook called by StudioBus.emit()."""
    meta = get_crew_roster().get(event.get("agent_id", ""), {})
    await ws_manager.broadcast({"type": "event", "event": {**event, **meta}})
    return {"ok": True}


@app.post("/api/dept/message")
async def api_push_dept_message(message: dict[str, Any]) -> dict[str, Any]:
    """Instant real-time inter-department communication hook (fires 3D flying data packet + FEED log!)."""
    await ws_manager.broadcast({"type": "dept_message", "message": message})
    return {"ok": True}


@app.get("/api/meeting/state")
async def api_meeting_state() -> dict[str, Any]:
    return _load_latest_meeting_if_idle()


@app.post("/api/meeting/event")
async def api_meeting_event(payload: dict[str, Any]) -> dict[str, Any]:
    """Instant real-time Meeting Room turn & choreography stream from `meeting_room.py`."""
    ev_type = payload.get("event_type")
    if ev_type == "meeting_started":
        meeting_state.update(
            {
                "active": True,
                "meeting_id": payload.get("meeting_id"),
                "channel": payload.get("channel") or get_default_channel_slug(),
                "topic": payload.get("topic"),
                "agenda": payload.get("agenda"),
                "active_speaker_id": None,
                "active_bubble": None,
                "seat_assignments": payload.get("seat_assignments", {}),
                "turns": [],
                "total_turns": int(payload.get("total_turns", 0)),
                "approved_title": None,
                "obsidian_minutes": None,
            }
        )
    elif ev_type == "meeting_turn":
        meeting_state["active"] = True
        meeting_state["active_speaker_id"] = payload.get("speaker_id")
        meeting_state["active_bubble"] = payload.get("bubble_text") or payload.get("text")
        turns = list(meeting_state.get("turns", []))
        turns.append(payload)
        meeting_state["turns"] = turns[-40:]
    elif ev_type == "meeting_ended":
        meeting_state["active"] = False
        meeting_state["active_speaker_id"] = None
        meeting_state["active_bubble"] = None
        meeting_state["approved_title"] = payload.get("approved_title")
        meeting_state["obsidian_minutes"] = payload.get("obsidian_minutes")

    await ws_manager.broadcast({"type": "meeting", "event_type": ev_type, "payload": payload, "meeting": dict(meeting_state)})
    return {"ok": True}


@app.post("/api/meeting/start")
async def api_meeting_start(req: MeetingStartRequest) -> JSONResponse:
    global active_run_proc
    if active_run_proc is not None and active_run_proc.poll() is None:
        return JSONResponse({"ok": False, "error": "A CEO operation or meeting is already running."}, status_code=409)

    if req.auto_produce:
        cmd = [
            sys.executable,
            str(AGENTS_DIR / "ceo_orchestrator.py"),
            "run",
            "--channel",
            req.channel,
            "--with-meeting",
            "--meeting-pace",
            str(req.pace_sec),
        ]
        if req.agenda and req.agenda.strip():
            cmd += ["--direction", req.agenda.strip()]
        if req.use_flow:
            cmd.append("--use-flow")
        if req.dry_run:
            cmd.append("--dry-run")
    else:
        cmd = [
            sys.executable,
            str(AGENTS_DIR / "meeting_room.py"),
            "--channel",
            req.channel,
            "--pace-sec",
            str(req.pace_sec),
        ]
        if req.agenda and req.agenda.strip():
            cmd += ["--agenda", req.agenda.strip()]
        if req.use_flow:
            cmd.append("--use-flow")

    active_run_proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    asyncio.create_task(_watch_subprocess(active_run_proc))
    await ws_manager.broadcast({"type": "pipeline_started", "pid": active_run_proc.pid, "channel": req.channel, "meeting": True})
    return JSONResponse({"ok": True, "pid": active_run_proc.pid, "cmd": cmd})


async def _watch_subprocess(proc: subprocess.Popen[str]) -> None:
    while proc.poll() is None:
        await asyncio.sleep(0.6)
    await ws_manager.broadcast(build_full_snapshot())


@app.get("/api/scheduler")
async def api_scheduler_get() -> dict[str, Any]:
    return {"ok": True, "scheduler": get_scheduler_snapshot()}


@app.post("/api/scheduler")
async def api_scheduler_update(req: SchedulerUpdateRequest) -> JSONResponse:
    patch = {k: v for k, v in req.model_dump().items() if v is not None}
    try:
        save_scheduler_config(patch)
    except ValueError as exc:
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)
    snap = get_scheduler_snapshot()
    await ws_manager.broadcast(build_full_snapshot())
    return JSONResponse({"ok": True, "scheduler": snap})


@app.post("/api/scheduler/stop")
async def api_scheduler_emergency_stop() -> JSONResponse:
    """Emergency Kill Switch: disables daily schedule AND stops any active CEO or scheduled subprocess."""
    global active_run_proc, scheduler_running
    save_scheduler_config({"kill_switch": True, "mode": "manual_only"})
    killed_pid = None
    if active_run_proc is not None and active_run_proc.poll() is None:
        killed_pid = active_run_proc.pid
        active_run_proc.terminate()
    sched_killed = stop_active_scheduled_run()
    scheduler_running = False
    await ws_manager.broadcast(build_full_snapshot())
    return JSONResponse({"ok": True, "killed_pid": killed_pid or sched_killed, "scheduler": get_scheduler_snapshot()})


CLAUDE_AGENT_IDS = {"claude-3d-director", "claude-coder", "claude-security"}


@app.get("/api/agents/{agent_id}/chat")
async def api_agent_chat_get(agent_id: str) -> JSONResponse:
    """Strictly isolated private chat history for ONE agent only."""
    try:
        if agent_id in CLAUDE_AGENT_IDS:
            from claude_bridge import get_claude_ui_chat

            return JSONResponse(get_claude_ui_chat(agent_id))
        return JSONResponse(get_private_chat(agent_id))
    except ValueError as exc:
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=404)


@app.post("/api/agents/{agent_id}/chat")
async def api_agent_chat_send(agent_id: str, req: DirectChatRequest) -> JSONResponse:
    """Send a private direct message/command ONLY to `agent_id`'s own isolated session."""
    msg = (req.message or "").strip()
    if not msg:
        return JSONResponse({"ok": False, "error": "Enter a message first."}, status_code=400)
    try:
        if agent_id in CLAUDE_AGENT_IDS:
            from claude_bridge import send_claude_ui_chat

            res = await asyncio.to_thread(send_claude_ui_chat, agent_id, msg)
            await ws_manager.broadcast(build_full_snapshot())
            return JSONResponse(res)
        res = await asyncio.to_thread(send_private_chat, agent_id, msg)
        return JSONResponse(res)
    except ValueError as exc:
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=404)
    except Exception as exc:
        return JSONResponse({"ok": False, "error": str(exc)[:300]}, status_code=500)


@app.post("/api/agents/{agent_id}/chat/clear")
async def api_agent_chat_clear(agent_id: str, req: DirectChatClearRequest | None = None) -> JSONResponse:
    try:
        if agent_id in CLAUDE_AGENT_IDS:
            from claude_bridge import clear_claude_ui_chat

            return JSONResponse(clear_claude_ui_chat(agent_id, reset_session_too=bool(req and req.clear_directives)))
        clear_dir = bool(req.clear_directives) if req else False
        return JSONResponse(clear_private_chat(agent_id, clear_directives=clear_dir))
    except ValueError as exc:
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=404)


@app.get("/api/rd/proposals")
async def api_rd_proposals() -> dict[str, Any]:
    return {"ok": True, "store": load_rd_store()}


@app.post("/api/rd/audit")
async def api_rd_audit(req: RdAuditRequest | None = None) -> JSONResponse:
    focus = (req.focus or "").strip() or None if req else None
    res = await asyncio.to_thread(run_rd_audit, focus)
    await ws_manager.broadcast(build_full_snapshot())
    return JSONResponse(res, status_code=200 if res.get("ok") else 500)


@app.post("/api/rd/propose")
async def api_rd_propose(req: RdCustomProposalRequest) -> JSONResponse:
    try:
        res = queue_custom_proposal(req.title, req.goal, source="owner", category=req.category or "workflow")
        await ws_manager.broadcast(build_full_snapshot())
        return JSONResponse(res)
    except ValueError as exc:
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)


@app.post("/api/rd/proposals/{proposal_id}/prototype")
async def api_rd_prototype(proposal_id: str) -> JSONResponse:
    """Owner-approved sandbox prototype inside isolated Git worktree (NEVER touches live main!)."""
    try:
        res = await asyncio.to_thread(prototype_proposal, proposal_id)
        await ws_manager.broadcast(build_full_snapshot())
        return JSONResponse(res, status_code=200 if res.get("ok") else 500)
    except ValueError as exc:
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=404)


@app.post("/api/rd/proposals/{proposal_id}/merge")
async def api_rd_merge(proposal_id: str) -> JSONResponse:
    """Human-gated merge of a verified prototype branch into main."""
    try:
        res = await asyncio.to_thread(merge_proposal, proposal_id)
        await ws_manager.broadcast(build_full_snapshot())
        return JSONResponse(res)
    except (ValueError, RuntimeError) as exc:
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)


@app.post("/api/rd/proposals/{proposal_id}/rollback")
async def api_rd_rollback(proposal_id: str) -> JSONResponse:
    try:
        res = await asyncio.to_thread(rollback_proposal, proposal_id)
        await ws_manager.broadcast(build_full_snapshot())
        return JSONResponse(res)
    except (ValueError, RuntimeError) as exc:
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)


@app.post("/api/rd/proposals/{proposal_id}/discard")
async def api_rd_discard(proposal_id: str) -> JSONResponse:
    try:
        res = await asyncio.to_thread(discard_proposal, proposal_id)
        await ws_manager.broadcast(build_full_snapshot())
        return JSONResponse(res)
    except ValueError as exc:
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=404)


@app.get("/api/rd/ecosystem")
async def api_rd_ecosystem_get() -> dict[str, Any]:
    last_res = None
    if ECOSYSTEM_LAST_PATH.exists():
        try:
            last_res = json.loads(ECOSYSTEM_LAST_PATH.read_text(encoding="utf-8"))
        except Exception:
            last_res = None
    return {"ok": True, "installed": list_installed_skills(), "last_lookup": last_res}


@app.post("/api/rd/ecosystem")
async def api_rd_ecosystem_search(req: RdEcosystemRequest) -> JSONResponse:
    need = (req.need or "").strip()
    if not need:
        return JSONResponse({"ok": False, "error": "Enter what capability or tool you need."}, status_code=400)
    res = await asyncio.to_thread(search_ecosystem, need)
    await ws_manager.broadcast(build_full_snapshot())
    return JSONResponse(res, status_code=200 if res.get("ok") else 500)


@app.post("/api/rd/skills/install")
async def api_rd_skill_install(req: RdSkillInstallRequest) -> JSONResponse:
    pkg = (req.package or "").strip()
    if not pkg:
        return JSONResponse({"ok": False, "error": "Missing skill package name."}, status_code=400)
    res = await asyncio.to_thread(install_vetted_skill, pkg)
    await ws_manager.broadcast(build_full_snapshot())
    return JSONResponse(res, status_code=200 if res.get("ok") else 500)


@app.post("/api/manual/run")
async def api_manual_run(req: ManualRunRequest) -> JSONResponse:
    global active_run_proc
    if active_run_proc is not None and active_run_proc.poll() is None:
        return JSONResponse({"ok": False, "error": "A studio operation is already running."}, status_code=409)

    clean_urls = [str(u).strip() for u in req.clip_urls if str(u).strip()]
    clean_hook = (req.hook_source or "").strip() or None
    needed = 4 if clean_hook else 5
    if len(clean_urls) < needed:
        return JSONResponse(
            {
                "ok": False,
                "error": f"Please provide {needed} clip links" + (" (plus your Hook)" if clean_hook else " (or 1 Hook + 4 clip links)."),
            },
            status_code=400,
        )

    title_clean = req.title.strip()
    if not title_clean:
        return JSONResponse({"ok": False, "error": "Please enter a video title."}, status_code=400)

    # Verify channel exists
    cfg = load_studio_config()
    if not any(c["slug"] == req.channel for c in cfg.get("channels", [])):
        return JSONResponse({"ok": False, "error": f"Unknown channel '{req.channel}'."}, status_code=400)

    manual_dir = STUDIO_DIR / "state" / "manual_requests"
    manual_dir.mkdir(parents=True, exist_ok=True)
    req_id = f"manual-{int(__import__('time').time())}"
    spec_path = manual_dir / f"{req_id}.json"
    tmp_path = manual_dir / f"{req_id}.tmp"
    spec_payload = {
        "request_id": req_id,
        "channel": req.channel,
        "title": title_clean,
        "clip_urls": clean_urls[:needed],
        "hook_source": clean_hook,
        "topic_color": req.topic_color or "#00E5FF",
        "style_notes": (req.style_notes or "").strip(),
        "engagement_bait": bool(req.engagement_bait),
        "caption": (req.caption or "").strip() or None,
    }
    tmp_path.write_text(json.dumps(spec_payload, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp_path.replace(spec_path)

    cmd = [
        sys.executable,
        str(AGENTS_DIR / "ceo_orchestrator.py"),
        "run",
        "--channel",
        req.channel,
        "--manual-json",
        str(spec_path),
    ]
    if req.skip_publish:
        cmd.append("--skip-publish")
    if req.live:
        cmd.append("--live")

    active_run_proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    asyncio.create_task(_watch_subprocess(active_run_proc))
    await ws_manager.broadcast(
        {"type": "pipeline_started", "pid": active_run_proc.pid, "channel": req.channel, "manual": True, "request_id": req_id}
    )
    return JSONResponse({"ok": True, "pid": active_run_proc.pid, "request_id": req_id, "channel": req.channel, "title": title_clean})


@app.post("/api/ceo/run")
async def api_ceo_run(req: CeoRunRequest) -> JSONResponse:
    global active_run_proc
    if active_run_proc is not None and active_run_proc.poll() is None:
        return JSONResponse({"ok": False, "error": "A CEO operation is already running."}, status_code=409)

    cmd = [
        sys.executable,
        str(AGENTS_DIR / "ceo_orchestrator.py"),
        "run",
        "--channel",
        req.channel,
    ]
    if req.direction and req.direction.strip():
        cmd += ["--direction", req.direction.strip()]
    if req.custom_hook_path and req.custom_hook_path.strip():
        cmd += ["--custom-hook", req.custom_hook_path.strip()]
    if req.dry_run:
        cmd.append("--dry-run")
    if req.use_flow:
        cmd.append("--use-flow")
    if req.live:
        cmd.append("--live")
    if req.skip_publish:
        cmd.append("--skip-publish")
    if req.simulate_quota_at:
        cmd += ["--simulate-quota-at", req.simulate_quota_at]
    if req.with_meeting:
        cmd.append("--with-meeting")

    active_run_proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    asyncio.create_task(_watch_subprocess(active_run_proc))
    await ws_manager.broadcast({"type": "pipeline_started", "pid": active_run_proc.pid, "channel": req.channel, "dry_run": req.dry_run})
    return JSONResponse({"ok": True, "pid": active_run_proc.pid, "cmd": cmd})


@app.post("/api/ceo/resume")
async def api_ceo_resume(req: CeoResumeRequest) -> JSONResponse:
    global active_run_proc
    if active_run_proc is not None and active_run_proc.poll() is None:
        return JSONResponse({"ok": False, "error": "A CEO operation is already running."}, status_code=409)

    cmd = [
        sys.executable,
        str(AGENTS_DIR / "ceo_orchestrator.py"),
        "resume",
        "--job-id",
        req.job_id,
        "--channel",
        req.channel,
    ]
    if req.dry_run:
        cmd.append("--dry-run")
    if req.live:
        cmd.append("--live")

    active_run_proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    asyncio.create_task(_watch_subprocess(active_run_proc))
    await ws_manager.broadcast({"type": "pipeline_started", "pid": active_run_proc.pid, "channel": req.channel, "resumed_job_id": req.job_id})
    return JSONResponse({"ok": True, "pid": active_run_proc.pid})


# ---------------------------------------------------------------------------
# Zero-Chrome Direct Publishing Hub & OAuth 2.0 Routes
# ---------------------------------------------------------------------------

def _oauth_result_html(ok: bool, title: str, subtitle: str) -> HTMLResponse:
    import html as _html

    accent = "#10b981" if ok else "#f43f5e"
    icon = "✅" if ok else "⚠️"
    safe_title = _html.escape(title)
    safe_sub = _html.escape(subtitle)
    body = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <title>{safe_title} — La Casa del Contenido</title>
  <style>
    body {{
      margin: 0; min-height: 100vh; display: flex; align-items: center; justify-content: center;
      background: #0b101b; color: #f8fafc; font-family: Consolas, monospace;
    }}
    .card {{
      max-width: 460px; padding: 26px 28px; background: #111827;
      border: 2px solid {accent}; box-shadow: 5px 5px 0 rgba(0,0,0,0.8); text-align: center;
    }}
    h1 {{ font-size: 18px; margin: 0 0 10px; color: {accent}; }}
    p {{ font-size: 13px; color: #cbd5e1; line-height: 1.5; margin: 0 0 18px; }}
    button {{
      background: {accent}; color: #041016; border: none; padding: 9px 18px;
      font-weight: 700; font-family: inherit; cursor: pointer;
    }}
  </style>
</head>
<body>
  <div class="card">
    <h1>{icon} {safe_title}</h1>
    <p>{safe_sub}</p>
    <button onclick="window.close()">Close Tab</button>
  </div>
  <script>
    try {{
      if (window.opener) {{
        window.opener.postMessage({{ type: "lacasa_oauth_done", ok: {str(ok).lower()} }}, "http://127.0.0.1:8787");
      }}
    }} catch (e) {{}}
  </script>
</body>
</html>"""
    return HTMLResponse(content=body, status_code=200 if ok else 400)


@app.get("/api/publish/status")
async def api_publish_status(request: Request) -> dict[str, Any]:
    base = str(request.base_url).rstrip("/")
    return get_publish_hub_status(base)


@app.post("/api/publish/config")
async def api_publish_config(req: PublishAppConfigRequest, request: Request) -> JSONResponse:
    mapping = {
        "YOUTUBE_CLIENT_ID": req.youtube_client_id,
        "YOUTUBE_CLIENT_SECRET": req.youtube_client_secret,
        "META_APP_ID": req.meta_app_id,
        "META_APP_SECRET": req.meta_app_secret,
        "TIKTOK_CLIENT_KEY": req.tiktok_client_key,
        "TIKTOK_CLIENT_SECRET": req.tiktok_client_secret,
    }
    updates = {k: v.strip() for k, v in mapping.items() if v is not None and v.strip()}
    if not updates:
        return JSONResponse({"ok": False, "error": "Enter at least one API key/secret to save."}, status_code=400)
    try:
        save_studio_env_keys(updates)
    except Exception as exc:
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)
    base = str(request.base_url).rstrip("/")
    hub = get_publish_hub_status(base)
    await ws_manager.broadcast(build_full_snapshot())
    return JSONResponse({"ok": True, "publish_hub": hub})


@app.post("/api/publish/oauth/youtube/start")
async def api_publish_youtube_oauth_start(req: OAuthStartRequest, request: Request) -> JSONResponse:
    base = str(request.base_url).rstrip("/")
    # Canonicalize localhost -> 127.0.0.1 so it matches Google Console redirect URI reliably
    if "://localhost:" in base:
        base = base.replace("://localhost:", "://127.0.0.1:")
    redirect_uri = f"{base}/api/publish/oauth/youtube/callback"
    try:
        data = build_youtube_auth_url(req.channel, redirect_uri)
        return JSONResponse({"ok": True, **data})
    except Exception as exc:
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)


@app.get("/api/publish/oauth/youtube/callback")
async def api_publish_youtube_oauth_callback(
    request: Request,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
) -> HTMLResponse:
    if error:
        return _oauth_result_html(False, "YouTube Connection Cancelled", f"Google returned: {error}")
    if not code or not state:
        return _oauth_result_html(False, "Missing OAuth Parameters", "Missing authorization code or state. Please click Connect YouTube again from HQ.")
    base = str(request.base_url).rstrip("/")
    if "://localhost:" in base:
        base = base.replace("://localhost:", "://127.0.0.1:")
    redirect_uri = f"{base}/api/publish/oauth/youtube/callback"
    try:
        res = await asyncio.to_thread(complete_youtube_oauth, code, state, redirect_uri)
        await ws_manager.broadcast(build_full_snapshot())
        label = res.get("account_name") or res.get("channel_slug") or "YouTube Channel"
        handle = f" ({res['account_handle']})" if res.get("account_handle") else ""
        return _oauth_result_html(
            True,
            f"Connected {label}{handle}!",
            f"Saved Zero-Chrome YouTube API access for '{res['channel_slug']}'. You can close this tab and return to your 3D HQ!",
        )
    except Exception as exc:
        return _oauth_result_html(False, "YouTube Connection Failed", str(exc)[:300])


@app.post("/api/publish/disconnect")
async def api_publish_disconnect(req: DisconnectPlatformRequest, request: Request) -> JSONResponse:
    try:
        removed = delete_channel_token(req.channel, req.platform)
    except ValueError as exc:
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)
    base = str(request.base_url).rstrip("/")
    await ws_manager.broadcast(build_full_snapshot())
    return JSONResponse({"ok": True, "removed": removed, "publish_hub": get_publish_hub_status(base)})


@app.post("/api/publish/direct")
async def api_publish_direct(req: DirectPublishRequest) -> JSONResponse:
    """Direct Zero-Chrome upload triggered from the 3D HQ PUB Hub."""
    import time as _time

    target = _resolve_output_video(req.rel_path, require_mp4=True)
    clean_title = (req.title or target.stem).strip()
    if not clean_title:
        return JSONResponse({"ok": False, "error": "Enter a video title first."}, status_code=400)
    if not req.platforms:
        return JSONResponse({"ok": False, "error": "Select at least one platform."}, status_code=400)

    job_id = f"pub-{req.channel}-{int(_time.time())}"
    is_draft = req.privacy.strip().lower() == "private" and not req.publish_at
    try:
        rc, res = await asyncio.to_thread(
            run_publisher,
            req.channel,
            job_id,
            target,
            clean_title,
            caption_override=(req.caption or "").strip() or None,
            hashtags_override=req.hashtags,
            platforms=req.platforms,
            draft_mode=is_draft,
            privacy=req.privacy,
            publish_at=(req.publish_at or "").strip() or None,
            api_only=bool(req.api_only),
            dry_run=False,
        )
        await ws_manager.broadcast(build_full_snapshot())
        return JSONResponse({**res, "exit_code": rc}, status_code=200 if res.get("ok") else 400)
    except Exception as exc:
        return JSONResponse({"ok": False, "error": str(exc)[:350]}, status_code=500)


# ---------------------------------------------------------------------------
# 2-Way France Publisher Relay & Auto-Stats Routes (Google Drive Bridge)
# ---------------------------------------------------------------------------

@app.get("/api/relay/status")
async def api_relay_status(request: Request) -> dict[str, Any]:
    base = str(request.base_url).rstrip("/")
    return get_france_relay_snapshot(base)


@app.post("/api/relay/oauth/drive/start")
async def api_relay_drive_start(request: Request) -> JSONResponse:
    base = str(request.base_url).rstrip("/")
    if "://localhost:" in base:
        base = base.replace("://localhost:", "://127.0.0.1:")
    redirect_uri = f"{base}/api/relay/oauth/drive/callback"
    try:
        data = start_relay_drive_oauth(redirect_uri)
        return JSONResponse({"ok": True, **data})
    except Exception as exc:
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)


@app.get("/api/relay/oauth/drive/callback")
async def api_relay_drive_callback(
    request: Request,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
) -> HTMLResponse:
    if error:
        return _oauth_result_html(False, "Google Drive Connection Cancelled", f"Google returned: {error}")
    if not code or not state:
        return _oauth_result_html(False, "Missing OAuth Parameters", "Click Connect Drive again from your 3D HQ PUB tab.")
    base = str(request.base_url).rstrip("/")
    if "://localhost:" in base:
        base = base.replace("://localhost:", "://127.0.0.1:")
    redirect_uri = f"{base}/api/relay/oauth/drive/callback"
    try:
        res = await asyncio.to_thread(complete_relay_drive_oauth, code, state, redirect_uri)
        await ws_manager.broadcast(build_full_snapshot())
        extra = f" Auto-created shared folder ID: {res['drive_folder_id']}" if res.get("drive_folder_id") else ""
        return _oauth_result_html(
            True,
            f"Google Drive Connected ({res.get('email') or 'OK'})!",
            f"2-Way France Relay Drive queue is ready.{extra} Share that folder with your friend's Gmail, then export the Friend ZIP!",
        )
    except Exception as exc:
        return _oauth_result_html(False, "Google Drive Connection Failed", str(exc)[:300])


@app.post("/api/relay/folder")
async def api_relay_folder(req: RelayFolderRequest | None = None) -> JSONResponse:
    try:
        res = await asyncio.to_thread(setup_relay_folder, req.folder_id if req else None)
        await ws_manager.broadcast(build_full_snapshot())
        return JSONResponse({**res, "france_relay": get_france_relay_snapshot()})
    except Exception as exc:
        return JSONResponse({"ok": False, "error": str(exc)[:300]}, status_code=400)


@app.post("/api/relay/queue")
async def api_relay_queue(req: RelayQueueRequest) -> JSONResponse:
    target = _resolve_output_video(req.rel_path, require_mp4=True)
    clean_title = (req.title or target.stem).strip()
    if not clean_title:
        return JSONResponse({"ok": False, "error": "Enter a video title first."}, status_code=400)
    if not req.platforms:
        return JSONResponse({"ok": False, "error": "Select at least one platform (YT / IG / FB / TT)."}, status_code=400)
    try:
        res = await asyncio.to_thread(
            queue_video_for_france,
            req.channel,
            target,
            clean_title,
            caption=req.caption,
            hashtags=req.hashtags,
            platforms=req.platforms,
            privacy=req.privacy,
            publish_at=req.publish_at,
        )
        await ws_manager.broadcast(build_full_snapshot())
        return JSONResponse({**res, "france_relay": get_france_relay_snapshot()})
    except Exception as exc:
        return JSONResponse({"ok": False, "error": str(exc)[:350]}, status_code=400)


@app.post("/api/relay/sync")
async def api_relay_sync() -> JSONResponse:
    try:
        res = await asyncio.to_thread(sync_from_france)
        await ws_manager.broadcast(build_full_snapshot())
        return JSONResponse({**res, "france_relay": get_france_relay_snapshot()})
    except Exception as exc:
        return JSONResponse({"ok": False, "error": str(exc)[:300]}, status_code=400)


@app.post("/api/relay/export-zip")
async def api_relay_export_zip() -> JSONResponse:
    try:
        res = await asyncio.to_thread(export_friend_relay_zip)
        await ws_manager.broadcast(build_full_snapshot())
        return JSONResponse({**res, "download_url": "/api/relay/download-zip", "france_relay": get_france_relay_snapshot()})
    except Exception as exc:
        return JSONResponse({"ok": False, "error": str(exc)[:300]}, status_code=400)


@app.get("/api/relay/download-zip")
async def api_relay_download_zip():
    zpath = (OUTPUT_DIR / "france-relay-bundle.zip").resolve()
    if not zpath.is_file():
        export_friend_relay_zip()
    if not zpath.is_file():
        raise HTTPException(status_code=404, detail="France Relay ZIP not generated yet.")
    return FileResponse(str(zpath), media_type="application/zip", filename="france-relay-bundle.zip")


class StrategyTrendRequest(BaseModel):
    topic: str = ""
    channel: str = ""
    force: bool = False


class StrategyLintRequest(BaseModel):
    title: str = ""
    caption: str = ""
    hashtags: list[str] = []
    hook_candidates: list[str] = []


@app.get("/api/strategy/skills")
async def api_strategy_skills() -> JSONResponse:
    from strategy_tools import get_strategy_skills_status

    return JSONResponse({"ok": True, "skills": get_strategy_skills_status()})


@app.post("/api/strategy/trends")
async def api_strategy_trends(req: StrategyTrendRequest) -> JSONResponse:
    from strategy_tools import run_last30days_trend_scan

    ch_slug = (req.channel or get_default_channel_slug()).strip()
    try:
        ch = get_channel_config(ch_slug)
        niche = str(ch.get("niche") or "")
        ch_id = str(ch.get("channel_id") or "hq")
    except Exception:
        niche = ""
        ch_id = "hq"
    topic = (req.topic or niche or "funny viral animal shorts").strip()
    res = await asyncio.to_thread(
        run_last30days_trend_scan,
        topic,
        ch_slug,
        niche=niche,
        channel_id=ch_id,
        force=bool(req.force),
    )
    await ws_manager.broadcast(build_full_snapshot())
    return JSONResponse(res)


@app.post("/api/strategy/lint-caption")
async def api_strategy_lint_caption(req: StrategyLintRequest) -> JSONResponse:
    from strategy_tools import run_ig_quality_gate

    res = await asyncio.to_thread(
        run_ig_quality_gate,
        req.title,
        req.caption,
        req.hashtags,
        hook_candidates=req.hook_candidates or None,
    )
    await ws_manager.broadcast(build_full_snapshot())
    return JSONResponse(res)


class ClaudeAskRequest(BaseModel):
    prompt: str
    agent: str = "claude-coder"
    model: str | None = None
    allow_edits: bool = False
    allow_mcp: bool = False
    reset_session: bool = False


class PalermoEscalateRequest(BaseModel):
    problem: str
    target_agent: str = "claude-coder"
    allow_edits: bool = False


@app.get("/api/claude/status")
async def api_claude_status() -> JSONResponse:
    from claude_bridge import get_claude_status

    return JSONResponse(await asyncio.to_thread(get_claude_status))


@app.post("/api/claude/ask")
async def api_claude_ask(req: ClaudeAskRequest) -> JSONResponse:
    from claude_bridge import ask_claude

    if not req.prompt.strip():
        return JSONResponse({"ok": False, "error": "Prompt is required."}, status_code=400)
    res = await asyncio.to_thread(
        ask_claude,
        req.prompt.strip(),
        agent=req.agent or "claude-coder",
        model=req.model,
        caller="Antigravity",
        allow_edits=bool(req.allow_edits),
        allow_mcp=bool(req.allow_mcp),
        reset_session=bool(req.reset_session),
    )
    await ws_manager.broadcast(build_full_snapshot())
    return JSONResponse(res, status_code=200 if res.get("ok") else 400)


@app.post("/api/rd/escalate-claude")
async def api_rd_escalate_claude(req: PalermoEscalateRequest) -> JSONResponse:
    from dev_engineer_agent import escalate_to_claude

    if not req.problem.strip():
        return JSONResponse({"ok": False, "error": "Problem description is required."}, status_code=400)
    res = await asyncio.to_thread(
        escalate_to_claude,
        req.problem.strip(),
        target_agent=req.target_agent or "claude-coder",
        allow_edits=bool(req.allow_edits),
    )
    await ws_manager.broadcast(build_full_snapshot())
    return JSONResponse(res, status_code=200 if res.get("ok") else 400)


class Ch3CharacterRequest(BaseModel):
    name: str
    skin: str
    hair: str = ""
    vibe: str = ""
    reference_image: str = ""


class Ch3ScriptGenerateRequest(BaseModel):
    concept: str = ""
    opener: str = "in_this_town"
    tone: str = "auto"
    total_parts: int = 2
    ending_mode: str = "comment_choice_ab"


class Ch3ScriptContinueRequest(BaseModel):
    series_id: str
    winning_choice: str
    audience_comments: str = ""
    is_final_part: bool | None = None


@app.get("/api/ch3/scripts")
async def api_ch3_scripts() -> JSONResponse:
    from scriptwriter_3d_agent import get_channel3_state

    return JSONResponse(await asyncio.to_thread(get_channel3_state))


@app.post("/api/ch3/character")
async def api_ch3_set_character(req: Ch3CharacterRequest) -> JSONResponse:
    from scriptwriter_3d_agent import set_hero_character

    if not req.name.strip() or not req.skin.strip():
        return JSONResponse({"ok": False, "error": "Character name and skin are required."}, status_code=400)
    res = await asyncio.to_thread(
        set_hero_character,
        req.name.strip(),
        req.skin.strip(),
        hair=req.hair.strip(),
        vibe=req.vibe.strip(),
        reference_image=req.reference_image.strip(),
    )
    return JSONResponse(res)


@app.post("/api/ch3/scripts/generate")
async def api_ch3_generate_script(req: Ch3ScriptGenerateRequest) -> JSONResponse:
    from scriptwriter_3d_agent import generate_story_script

    res = await asyncio.to_thread(
        generate_story_script,
        concept=req.concept.strip(),
        opener=req.opener,
        tone=req.tone,
        total_parts=req.total_parts,
        ending_mode=req.ending_mode,
    )
    await ws_manager.broadcast(build_full_snapshot())
    return JSONResponse(res, status_code=200 if res.get("ok") else 400)


@app.post("/api/ch3/scripts/continue")
async def api_ch3_continue_script(req: Ch3ScriptContinueRequest) -> JSONResponse:
    from scriptwriter_3d_agent import continue_series_from_comments

    if not req.series_id.strip() or not req.winning_choice.strip():
        return JSONResponse({"ok": False, "error": "series_id and winning_choice are required."}, status_code=400)
    res = await asyncio.to_thread(
        continue_series_from_comments,
        req.series_id.strip(),
        req.winning_choice.strip(),
        audience_comments=req.audience_comments.strip(),
        is_final_part=req.is_final_part,
    )
    await ws_manager.broadcast(build_full_snapshot())
    return JSONResponse(res, status_code=200 if res.get("ok") else 400)


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket) -> None:
    await ws_manager.connect(ws)
    try:
        await ws.send_text(json.dumps(build_full_snapshot(), ensure_ascii=False))
        while True:
            msg = await ws.receive_text()
            if msg.strip() == "ping":
                await ws.send_text(json.dumps({"type": "pong"}))
            elif msg.strip() == "snapshot":
                await ws.send_text(json.dumps(build_full_snapshot(), ensure_ascii=False))
    except WebSocketDisconnect:
        ws_manager.disconnect(ws)
    except Exception:
        ws_manager.disconnect(ws)


if WEB_DIST_DIR.exists():
    assets_dir = WEB_DIST_DIR / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/")
    async def serve_index():
        return FileResponse(str(WEB_DIST_DIR / "index.html"))


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8787, log_level="info")
