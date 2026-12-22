#!/usr/bin/env python3
"""
Shared SQLite state ledger + live JSONL/HTTP event bus + Quota Pause/Resume checkpoints.

Org Hierarchy enforced across all telemetry & 3D Pixel-Art HQ stations:
  - CEO Orchestrator      (`ceo`,             channel="hq",        station="ceo_desk")
  - Content Advisor       (`content-advisor`, channel="hq",        station="advisor_desk")
  - Shared AI Studio      (`shared-flow-agent`, channel="shared_ai", station="flow_studio")  [OUTSIDE channels]
  - Inside each Channel Office (e.g. `channel-01` / `<channel_slug>`):
      - `<slug>-scraper`   (station="scout_terminal")  [ONLY TikTok, Instagram, X — NEVER Reddit]
      - `<slug>-editor`    (station="edit_bay")        [ONLY Remotion render + QC]
      - `<slug>-publisher` (station="upload_tower")    [ONLY 4-platform uploads]
"""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

STUDIO_DIR = Path(__file__).resolve().parent.parent
WORKSPACE_ROOT = STUDIO_DIR.parent
CONFIG_PATH = STUDIO_DIR / "config" / "channels.json"
EXAMPLE_CONFIG_PATH = STUDIO_DIR / "config" / "channels.example.json"
STATE_DIR = STUDIO_DIR / "state"
HANDOFFS_DIR = STATE_DIR / "handoffs"
DB_PATH = STATE_DIR / "studio.db"
EVENTS_PATH = STATE_DIR / "events.jsonl"

EXIT_QUOTA_PAUSED = 75

QUOTA_SIGNALS = (
    "429",
    "rate limit",
    "rate_limit",
    "too many requests",
    "quota exceeded",
    "usage limit",
    "credit limit",
    "out of credits",
    "insufficient credits",
    "daily limit reached",
    "generation limit",
    "try again later",
    "resource exhausted",
)


class QuotaLimitReached(RuntimeError):
    """Raised whenever an agent hits an API, Flow credit, or platform rate/usage limit."""

    def __init__(self, service: str, detail: str, retry_after_sec: int = 900):
        super().__init__(f"[{service}] Usage/quota limit reached: {detail}")
        self.service = service
        self.detail = detail
        self.retry_after_sec = retry_after_sec


def detect_quota_error(text: str) -> bool:
    low = (text or "").lower()
    return any(sig in low for sig in QUOTA_SIGNALS)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _resolve_studio_path(val: str | None) -> str:
    if not val:
        return ""
    p = Path(val).expanduser()
    if p.is_absolute():
        return str(p)
    return str((WORKSPACE_ROOT / p).resolve())


def load_studio_config() -> dict[str, Any]:
    path = CONFIG_PATH if CONFIG_PATH.exists() else EXAMPLE_CONFIG_PATH
    cfg = json.loads(path.read_text(encoding="utf-8"))
    for key in ("obsidian_vault", "remotion_engine_dir", "output_dir", "downloads_dir"):
        if cfg.get(key):
            cfg[key] = _resolve_studio_path(cfg[key])
    for ch in cfg.get("channels", []):
        for key in ("chrome_profile_dir", "desktop_launcher"):
            if ch.get(key):
                ch[key] = _resolve_studio_path(ch[key])
        scraping = ch.get("scraping")
        if isinstance(scraping, dict) and scraping.get("ai_hook_pool_dir"):
            scraping["ai_hook_pool_dir"] = _resolve_studio_path(scraping["ai_hook_pool_dir"])
    return cfg


def get_default_channel_slug() -> str:
    try:
        cfg = load_studio_config()
        channels = cfg.get("channels") or []
        for ch in channels:
            if ch.get("enabled", True) and ch.get("slug"):
                return str(ch["slug"])
        if channels and channels[0].get("slug"):
            return str(channels[0]["slug"])
    except Exception:
        pass
    return "channel1"


def get_primary_channel() -> dict[str, Any]:
    cfg = load_studio_config()
    channels = cfg.get("channels") or []
    for ch in channels:
        if ch.get("enabled", True):
            return ch
    if channels:
        return channels[0]
    raise KeyError("No channels configured in studio/config/channels.json")


def get_department_agent_id(dept: str) -> str:
    """
    Resolve the shared Department agent_id used by the 3D HQ & live roster
    (e.g. `scraper` -> `<primary_slug>-scraper`, keeping 1 lean department crew across all channels!).
    """
    primary = get_default_channel_slug()
    d = (dept or "").strip().lower()
    if d in ("scraper", "editor", "publisher"):
        return f"{primary}-{d}"
    return d


def get_channel_config(slug_or_id: str | None = None) -> dict[str, Any]:
    cfg = load_studio_config()
    target = slug_or_id or get_default_channel_slug()
    for ch in cfg["channels"]:
        if ch["slug"] == target or ch["channel_id"] == target:
            return ch
    raise KeyError(f"Channel not found in channels.json: {target}")


def write_ticket(job_id: str, name: str, payload: dict[str, Any]) -> Path:
    d = HANDOFFS_DIR / job_id
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{name}.json"
    p.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return p


class StudioBus:
    def __init__(self, db_path: Path = DB_PATH, events_path: Path = EVENTS_PATH):
        self.db_path = db_path
        self.events_path = events_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.events_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self.event_hub_url = load_studio_config().get("event_hub_url")
        except Exception:
            self.event_hub_url = None
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=15)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS used_clips (
                    clip_uid TEXT PRIMARY KEY,
                    channel_id TEXT NOT NULL,
                    platform TEXT NOT NULL,
                    source_url TEXT NOT NULL,
                    local_path TEXT,
                    title TEXT,
                    is_ai_hook INTEGER DEFAULT 0,
                    job_id TEXT,
                    used_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS jobs (
                    job_id TEXT PRIMARY KEY,
                    channel_id TEXT NOT NULL,
                    run_date TEXT NOT NULL,
                    title TEXT NOT NULL,
                    status TEXT NOT NULL,
                    current_stage TEXT DEFAULT 'init',
                    checkpoint_json TEXT,
                    paused_reason TEXT,
                    resume_after TEXT,
                    manifest_path TEXT,
                    output_mp4 TEXT,
                    qc_json TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS uploads (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_id TEXT NOT NULL,
                    channel_id TEXT NOT NULL,
                    platform TEXT NOT NULL,
                    status TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    post_url TEXT,
                    error TEXT,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS agent_states (
                    agent_id TEXT PRIMARY KEY,
                    channel_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    station TEXT NOT NULL,
                    status TEXT NOT NULL,
                    progress REAL DEFAULT 0.0,
                    message TEXT NOT NULL,
                    needs_human INTEGER DEFAULT 0,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS rejected_clips (
                    clip_uid TEXT PRIMARY KEY,
                    channel_id TEXT NOT NULL,
                    platform TEXT NOT NULL,
                    source_url TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    rejected_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS dept_messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts TEXT NOT NULL,
                    job_id TEXT DEFAULT '',
                    from_dept TEXT NOT NULL,
                    from_agent TEXT NOT NULL,
                    to_dept TEXT NOT NULL,
                    to_agent TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    payload_json TEXT
                );
                """
            )
            # Safe forward migration for existing DBs created before checkpoint columns
            cols = {r[1] for r in conn.execute("PRAGMA table_info(jobs)").fetchall()}
            for col_def in (
                ("current_stage", "TEXT DEFAULT 'init'"),
                ("checkpoint_json", "TEXT"),
                ("paused_reason", "TEXT"),
                ("resume_after", "TEXT"),
            ):
                if col_def[0] not in cols:
                    conn.execute(f"ALTER TABLE jobs ADD COLUMN {col_def[0]} {col_def[1]}")

    def prune_legacy_agents(self, allowed_agent_ids: set[str]) -> None:
        with self._connect() as conn:
            rows = conn.execute("SELECT agent_id FROM agent_states").fetchall()
            for r in rows:
                if r["agent_id"] not in allowed_agent_ids:
                    conn.execute("DELETE FROM agent_states WHERE agent_id=?", (r["agent_id"],))

    def emit(
        self,
        agent_id: str,
        channel_id: str,
        role: str,
        station: str,
        status: str,
        message: str,
        *,
        progress: float = 0.0,
        needs_human: bool = False,
        meta: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ts = utc_now()
        event = {
            "ts": ts,
            "agent_id": agent_id,
            "channel_id": channel_id,
            "role": role,
            "station": station,
            "status": status,
            "progress": round(float(progress), 3),
            "message": message,
            "needs_human": bool(needs_human),
            "meta": meta or {},
        }
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO agent_states
                    (agent_id, channel_id, role, station, status, progress, message, needs_human, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(agent_id) DO UPDATE SET
                    channel_id=excluded.channel_id,
                    role=excluded.role,
                    station=excluded.station,
                    status=excluded.status,
                    progress=excluded.progress,
                    message=excluded.message,
                    needs_human=excluded.needs_human,
                    updated_at=excluded.updated_at
                """,
                (
                    agent_id,
                    channel_id,
                    role,
                    station,
                    status,
                    float(progress),
                    message,
                    1 if needs_human else 0,
                    ts,
                ),
            )

        with self.events_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(event, ensure_ascii=False) + "\n")

        if self.event_hub_url:
            try:
                req = urllib.request.Request(
                    self.event_hub_url,
                    data=json.dumps(event).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=0.35):
                    pass
            except Exception:
                pass
        return event

    def send_dept_message(
        self,
        from_dept: str,
        from_agent: str,
        to_dept: str,
        to_agent: str,
        kind: str,
        summary: str,
        *,
        job_id: str = "",
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Persist & broadcast a real inter-department communication message (triggers 3D packet + FEED log!)."""
        ts = utc_now()
        msg = {
            "ts": ts,
            "job_id": job_id or "",
            "from_dept": from_dept,
            "from_agent": from_agent,
            "to_dept": to_dept,
            "to_agent": to_agent,
            "kind": kind,
            "summary": summary,
            "payload": payload or {},
        }
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO dept_messages
                    (ts, job_id, from_dept, from_agent, to_dept, to_agent, kind, summary, payload_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ts,
                    msg["job_id"],
                    from_dept,
                    from_agent,
                    to_dept,
                    to_agent,
                    kind,
                    summary,
                    json.dumps(payload or {}, ensure_ascii=False),
                ),
            )
            msg["id"] = cur.lastrowid

        if self.event_hub_url:
            try:
                hub_url = self.event_hub_url.replace("/api/event", "/api/dept/message")
                req = urllib.request.Request(
                    hub_url,
                    data=json.dumps(msg, ensure_ascii=False).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=0.35):
                    pass
            except Exception:
                pass
        return msg

    def get_dept_messages(self, limit: int = 30) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM dept_messages ORDER BY id DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            try:
                d["payload"] = json.loads(d.pop("payload_json") or "{}")
            except Exception:
                d["payload"] = {}
            out.append(d)
        return out

    # --- Quota Pause / Resume ("Pause the Game" until refill) ---
    def save_checkpoint(
        self,
        job_id: str,
        channel_id: str,
        run_date: str,
        title: str,
        stage: str,
        checkpoint: dict[str, Any],
        *,
        status: str = "running",
        paused_reason: str | None = None,
        retry_after_sec: int | None = None,
    ) -> None:
        ts = utc_now()
        resume_after = (
            (datetime.now(timezone.utc) + timedelta(seconds=retry_after_sec)).isoformat(timespec="seconds")
            if retry_after_sec
            else None
        )
        with self._connect() as conn:
            existing = conn.execute("SELECT created_at, manifest_path, output_mp4, qc_json FROM jobs WHERE job_id=?", (job_id,)).fetchone()
            created = existing["created_at"] if existing else ts
            manifest_path = existing["manifest_path"] if existing else None
            output_mp4 = existing["output_mp4"] if existing else None
            qc_json = existing["qc_json"] if existing else None
            conn.execute(
                """
                INSERT OR REPLACE INTO jobs
                    (job_id, channel_id, run_date, title, status, current_stage, checkpoint_json, paused_reason, resume_after, manifest_path, output_mp4, qc_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    job_id,
                    channel_id,
                    run_date,
                    title,
                    status,
                    stage,
                    json.dumps(checkpoint, ensure_ascii=False),
                    paused_reason,
                    resume_after,
                    manifest_path,
                    output_mp4,
                    qc_json,
                    created,
                    ts,
                ),
            )

    def pause_company_for_quota(
        self,
        job_id: str,
        channel_id: str,
        run_date: str,
        title: str,
        stage: str,
        checkpoint: dict[str, Any],
        reason: str,
        retry_after_sec: int = 900,
    ) -> dict[str, Any]:
        self.save_checkpoint(
            job_id,
            channel_id,
            run_date,
            title,
            stage,
            checkpoint,
            status="paused_quota",
            paused_reason=reason,
            retry_after_sec=retry_after_sec,
        )
        msg = f"PAUSED (usage limit at '{stage}'): waiting for quota refill — {reason[:120]}"
        self.emit("ceo", "hq", "ceo", "ceo_desk", "paused_quota", msg, progress=0.5)
        self.emit("content-advisor", "hq", "content_advisor", "advisor_desk", "paused_quota", msg, progress=0.5)
        return {"paused_quota": True, "job_id": job_id, "stage": stage, "reason": reason, "retry_after_sec": retry_after_sec}

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE job_id=?", (job_id,)).fetchone()
            return dict(row) if row else None

    @staticmethod
    def _pid_alive(pid: int) -> bool:
        if pid <= 0:
            return False
        if os.name == "nt":
            try:
                out = subprocess.check_output(
                    ["tasklist", "/FI", f"PID eq {pid}", "/NH"],
                    text=True,
                    stderr=subprocess.DEVNULL,
                    timeout=5,
                )
                return str(pid) in out
            except Exception:
                return False
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False

    def _has_active_pipeline_lock(self) -> bool:
        lock_path = self.db_path.parent / "scheduler.lock"
        if not lock_path.exists():
            return False
        try:
            data = json.loads(lock_path.read_text(encoding="utf-8"))
        except Exception:
            return False
        if not isinstance(data, dict):
            return False
        owner_pid = int(data.get("pid", 0) or 0)
        child_pid = int(data.get("child_pid", 0) or 0)
        target_pid = child_pid if child_pid > 0 else owner_pid
        return self._pid_alive(target_pid)

    def reconcile_stale_jobs(self, max_age_sec: int = 3600) -> int:
        """Transition orphaned 'running' jobs older than `max_age_sec` to 'interrupted'."""
        if self._has_active_pipeline_lock():
            return 0
        cutoff = datetime.now(timezone.utc) - timedelta(seconds=max(0, int(max_age_sec)))
        now_ts = utc_now()
        reason = "Marked interrupted: stale running job exceeded timeout"
        reconciled = 0
        with self._connect() as conn:
            rows = conn.execute("SELECT job_id, updated_at FROM jobs WHERE status='running'").fetchall()
            for r in rows:
                raw_ts = (r["updated_at"] or "").strip()
                if not raw_ts:
                    continue
                try:
                    dt = datetime.fromisoformat(raw_ts.replace("Z", "+00:00"))
                    if dt.tzinfo is None:
                        dt = dt.replace(tzinfo=timezone.utc)
                except ValueError:
                    continue
                if dt <= cutoff:
                    cur = conn.execute(
                        "UPDATE jobs SET status='interrupted', paused_reason=?, updated_at=? WHERE job_id=? AND status='running'",
                        (reason, now_ts, r["job_id"]),
                    )
                    reconciled += cur.rowcount
        return reconciled

    # --- Anti-duplicate & vision-rejected clip ledger ---
    def is_clip_used(self, channel_id: str, clip_uid: str) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM used_clips WHERE channel_id=? AND clip_uid=?",
                (channel_id, clip_uid),
            ).fetchone()
            if row is not None:
                return True
            rej = conn.execute(
                "SELECT 1 FROM rejected_clips WHERE channel_id=? AND clip_uid=?",
                (channel_id, clip_uid),
            ).fetchone()
            return rej is not None

    def mark_clip_rejected(
        self,
        channel_id: str,
        clip_uid: str,
        platform: str,
        source_url: str,
        reason: str,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO rejected_clips
                    (clip_uid, channel_id, platform, source_url, reason, rejected_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (clip_uid, channel_id, platform, source_url, reason[:240], utc_now()),
            )

    def mark_clip_used(
        self,
        channel_id: str,
        clip_uid: str,
        platform: str,
        source_url: str,
        local_path: str,
        title: str,
        *,
        is_ai_hook: bool = False,
        job_id: str = "",
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO used_clips
                    (clip_uid, channel_id, platform, source_url, local_path, title, is_ai_hook, job_id, used_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    clip_uid,
                    channel_id,
                    platform,
                    source_url,
                    local_path,
                    title,
                    1 if is_ai_hook else 0,
                    job_id,
                    utc_now(),
                ),
            )

    def upsert_job(
        self,
        job_id: str,
        channel_id: str,
        run_date: str,
        title: str,
        status: str,
        *,
        current_stage: str | None = None,
        manifest_path: str | None = None,
        output_mp4: str | None = None,
        qc_json: dict[str, Any] | None = None,
    ) -> None:
        ts = utc_now()
        with self._connect() as conn:
            existing = conn.execute("SELECT * FROM jobs WHERE job_id=?", (job_id,)).fetchone()
            created = existing["created_at"] if existing else ts
            stage = current_stage or (existing["current_stage"] if existing else "init")
            cp = existing["checkpoint_json"] if existing else None
            pr = existing["paused_reason"] if existing else None
            ra = existing["resume_after"] if existing else None
            mp = manifest_path or (existing["manifest_path"] if existing else None)
            om = output_mp4 or (existing["output_mp4"] if existing else None)
            qj = json.dumps(qc_json) if qc_json is not None else (existing["qc_json"] if existing else None)
            conn.execute(
                """
                INSERT OR REPLACE INTO jobs
                    (job_id, channel_id, run_date, title, status, current_stage, checkpoint_json, paused_reason, resume_after, manifest_path, output_mp4, qc_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (job_id, channel_id, run_date, title, status, stage, cp, pr, ra, mp, om, qj, created, ts),
            )

    def record_upload(
        self,
        job_id: str,
        channel_id: str,
        platform: str,
        status: str,
        mode: str,
        *,
        post_url: str | None = None,
        error: str | None = None,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO uploads (job_id, channel_id, platform, status, mode, post_url, error, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (job_id, channel_id, platform, status, mode, post_url, error, utc_now()),
            )

    def get_snapshot(self) -> dict[str, Any]:
        with self._connect() as conn:
            agents = [dict(r) for r in conn.execute("SELECT * FROM agent_states ORDER BY agent_id").fetchall()]
            jobs = [dict(r) for r in conn.execute("SELECT * FROM jobs ORDER BY updated_at DESC LIMIT 20").fetchall()]
            uploads = [dict(r) for r in conn.execute("SELECT * FROM uploads ORDER BY id DESC LIMIT 30").fetchall()]
            clip_count = conn.execute("SELECT COUNT(*) FROM used_clips").fetchone()[0]
            dept_msgs_raw = conn.execute("SELECT * FROM dept_messages ORDER BY id DESC LIMIT 30").fetchall()
        dept_msgs = []
        for r in dept_msgs_raw:
            d = dict(r)
            try:
                d["payload"] = json.loads(d.pop("payload_json") or "{}")
            except Exception:
                d["payload"] = {}
            dept_msgs.append(d)
        return {
            "ts": utc_now(),
            "used_clips_count": clip_count,
            "agents": agents,
            "recent_jobs": jobs,
            "recent_uploads": uploads,
            "dept_messages": dept_msgs,
        }


DEPARTMENT_SUBAGENTS: dict[str, list[dict[str, str]]] = {
    "strategy": [
        {
            "agent_id": "strat-trend-worker",
            "name": "LUKE-TREND",
            "subtitle": "Last 30 Days Trend Hunter",
            "parent_dept": "strategy",
            "station": "strategy_sub_1",
            "accent": "#f59e0b",
            "avatar_type": "sub_strat",
        },
        {
            "agent_id": "strat-ig-worker",
            "name": "LUKE-IG",
            "subtitle": "IG Hook, Caption & Humanizer QA",
            "parent_dept": "strategy",
            "station": "strategy_sub_2",
            "accent": "#fbbf24",
            "avatar_type": "sub_strat",
        },
    ],
    "scouting": [
        {
            "agent_id": "scout-tt-worker",
            "name": "SIMO-TT",
            "subtitle": "TikTok & IG Parallel Crawler",
            "parent_dept": "scouting",
            "station": "scout_sub_1",
            "accent": "#38bdf8",
            "avatar_type": "sub_scout",
        },
        {
            "agent_id": "scout-dl-worker",
            "name": "SIMO-DL",
            "subtitle": "Metadata, Download & Storyboard Worker",
            "parent_dept": "scouting",
            "station": "scout_sub_2",
            "accent": "#0ea5e9",
            "avatar_type": "sub_scout",
        },
    ],
    "editing": [
        {
            "agent_id": "edit-render-worker",
            "name": "SYC-REN",
            "subtitle": "Remotion Render Engine",
            "parent_dept": "editing",
            "station": "edit_sub_1",
            "accent": "#a855f7",
            "avatar_type": "sub_edit",
        },
        {
            "agent_id": "edit-qc-worker",
            "name": "SYC-QC",
            "subtitle": "Audio -14 LUFS & SHA-256 QC Inspector",
            "parent_dept": "editing",
            "station": "edit_sub_2",
            "accent": "#c084fc",
            "avatar_type": "sub_edit",
        },
    ],
    "publishing": [
        {
            "agent_id": "pub-api-worker",
            "name": "PJ-API",
            "subtitle": "Zero-Chrome API & France Relay Dispatcher",
            "parent_dept": "publishing",
            "station": "pub_sub_1",
            "accent": "#10b981",
            "avatar_type": "sub_pub",
        },
        {
            "agent_id": "pub-stats-worker",
            "name": "PJ-STAT",
            "subtitle": "Analytics & Live Stats Syncer",
            "parent_dept": "publishing",
            "station": "pub_sub_2",
            "accent": "#34d399",
            "avatar_type": "sub_pub",
        },
    ],
    "rd": [
        {
            "agent_id": "claude-coder",
            "name": "CLAUDE-CODE",
            "subtitle": "Claude Opus 5.6 Code Engineer",
            "parent_dept": "rd",
            "station": "rd_sub_1",
            "accent": "#fb923c",
            "avatar_type": "sub_claude",
        },
        {
            "agent_id": "claude-security",
            "name": "CLAUDE-SEC",
            "subtitle": "Claude Sonnet 4.6 Security Auditor",
            "parent_dept": "rd",
            "station": "rd_sub_2",
            "accent": "#ea580c",
            "avatar_type": "sub_claude",
        },
    ],
    "3d_animation": [
        {
            "agent_id": "scriptwriter-3d",
            "name": "SCRIPT-3D",
            "subtitle": "3D Story & Multi-Part Scriptwriter",
            "parent_dept": "3d_animation",
            "station": "script_3d_desk",
            "accent": "#ec4899",
            "avatar_type": "sub_script3d",
        },
    ],
}


def get_all_subagent_ids() -> set[str]:
    return {w["agent_id"] for workers in DEPARTMENT_SUBAGENTS.values() for w in workers}
