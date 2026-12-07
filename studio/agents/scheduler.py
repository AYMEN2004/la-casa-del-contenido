#!/usr/bin/env python3
"""
Locked Daily Automation Scheduler (`studio/agents/scheduler.py`) — Phase 4A.

Implements all 5 unattended-automation laws from `ai-agent-hq-architect`:
  1. **Three User-Selectable Modes (switchable live from the 3D HQ UI):**
       - `manual_only`  : On-demand only (zero scheduled runs)
       - `semi_daily`   : 1 daily Short rendered + QC'd per enabled channel (NO upload; sends Telegram preview if configured)
       - `drafts_daily` : 1 daily Short rendered + staged as SAFE DRAFTS on YT/TT/IG/FB (NEVER publishes live automatically!)
  2. **Disk Lock (`studio/state/scheduler.lock`):** Prevents overlapping runs across restarts.
  3. **Atomic Disk State (`studio/state/scheduler_state.json`):** Survives PC restarts; never runs twice in one day.
  4. **Same-Day Catch-Up ONLY:** If PC was off for days, catches up TODAY ONLY (never replays weeks of backlog!).
  5. **Kill Switch + Bounded Retries + Time Limit + Daily Log (`studio/logs/scheduler-YYYY-MM-DD.log`).**
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

STUDIO_DIR = Path(__file__).resolve().parent.parent
AGENTS_DIR = Path(__file__).resolve().parent
STATE_DIR = STUDIO_DIR / "state"
LOGS_DIR = STUDIO_DIR / "logs"

CONFIG_PATH = STATE_DIR / "scheduler_config.json"
STATE_PATH = STATE_DIR / "scheduler_state.json"
LOCK_PATH = STATE_DIR / "scheduler.lock"

VALID_MODES = ("manual_only", "semi_daily", "drafts_daily")

sys.path.insert(0, str(AGENTS_DIR))
from bus import load_studio_config  # noqa: E402


# ---------------------------------------------------------------------------
# Atomic JSON Persistence + Daily Logging
# ---------------------------------------------------------------------------

def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def log_scheduler(message: str) -> Path:
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    today = datetime.now().strftime("%Y-%m-%d")
    ts = datetime.now().strftime("%H:%M:%S")
    log_file = LOGS_DIR / f"scheduler-{today}.log"
    with log_file.open("a", encoding="utf-8") as fh:
        fh.write(f"[{today} {ts}] {message}\n")
    return log_file


# ---------------------------------------------------------------------------
# Config & State Loaders (Safe Defaults)
# ---------------------------------------------------------------------------

def default_scheduler_config() -> dict[str, Any]:
    cfg = load_studio_config()
    enabled = [c["slug"] for c in cfg.get("channels", []) if c.get("enabled", True)] or ["channel1"]
    return {
        "mode": "manual_only",       # "manual_only" | "semi_daily" | "drafts_daily"
        "run_time": "09:00",         # Local PC HH:MM (24-hour)
        "channels": enabled,
        "with_meeting": True,        # Run Berlin's real Pre-Production Strategy Meeting first
        "max_retries": 2,
        "timeout_min": 25,
        "kill_switch": False,
        "notify_telegram": True,
        "updated_at": datetime.now().isoformat(timespec="seconds"),
    }


def load_scheduler_config() -> dict[str, Any]:
    base = default_scheduler_config()
    if CONFIG_PATH.exists():
        try:
            saved = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                base.update(saved)
        except Exception:
            pass
    if base.get("mode") not in VALID_MODES:
        base["mode"] = "manual_only"
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(base.get("run_time", ""))):
        base["run_time"] = "09:00"
    return base


def save_scheduler_config(patch: dict[str, Any]) -> dict[str, Any]:
    cur = load_scheduler_config()
    if "mode" in patch:
        m = str(patch["mode"]).strip().lower()
        if m not in VALID_MODES:
            raise ValueError(f"Invalid mode '{m}'. Allowed: {VALID_MODES}")
        cur["mode"] = m
    if "run_time" in patch:
        rt = str(patch["run_time"]).strip()
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", rt):
            raise ValueError(f"Invalid run_time '{rt}'. Expected HH:MM (24-hour, e.g. 09:00).")
        cur["run_time"] = rt
    if "channels" in patch and isinstance(patch["channels"], list):
        valid_slugs = {c["slug"] for c in load_studio_config().get("channels", [])}
        chosen = [str(s) for s in patch["channels"] if str(s) in valid_slugs]
        if chosen:
            cur["channels"] = chosen
    if "with_meeting" in patch:
        cur["with_meeting"] = bool(patch["with_meeting"])
    if "max_retries" in patch:
        cur["max_retries"] = max(1, min(5, int(patch["max_retries"])))
    if "timeout_min" in patch:
        cur["timeout_min"] = max(5, min(90, int(patch["timeout_min"])))
    if "kill_switch" in patch:
        cur["kill_switch"] = bool(patch["kill_switch"])
    if "notify_telegram" in patch:
        cur["notify_telegram"] = bool(patch["notify_telegram"])

    cur["updated_at"] = datetime.now().isoformat(timespec="seconds")
    _atomic_write_json(CONFIG_PATH, cur)
    log_scheduler(f"Config updated: mode={cur['mode']} run_time={cur['run_time']} kill_switch={cur['kill_switch']} channels={cur['channels']}")
    return cur


def load_scheduler_state() -> dict[str, Any]:
    default = {
        "completed_date_by_channel": {},   # {"channel1": "2026-12-07"}
        "retries_by_day_channel": {},      # {"2026-12-07:channel1": 1}
        "active_run": None,
        "last_run": None,
        "recent_runs": [],
    }
    if STATE_PATH.exists():
        try:
            saved = json.loads(STATE_PATH.read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                default.update(saved)
        except Exception:
            pass
    return default


def save_scheduler_state(state: dict[str, Any]) -> None:
    _atomic_write_json(STATE_PATH, state)


# ---------------------------------------------------------------------------
# Pure Testable Due-Task Engine (Same-Day Catch-Up ONLY!)
# ---------------------------------------------------------------------------

def compute_due_channels(
    cfg: dict[str, Any],
    state: dict[str, Any],
    now: datetime | None = None,
) -> list[str]:
    """
    Pure deterministic function (unit-testable without clock/subprocess!).
    Returns channels due RIGHT NOW following Module 5.5 laws:
      - Returns [] if mode == 'manual_only' OR kill_switch is True.
      - Uses LOCAL PC date & HH:MM (never UTC midnight drift).
      - Only triggers if current HH:MM >= run_time AND channel has NOT completed today.
      - Same-day catch-up ONLY: never replays previous missed days!
      - Respects bounded max_retries per day.
    """
    if cfg.get("kill_switch"):
        return []
    if cfg.get("mode") not in ("semi_daily", "drafts_daily"):
        return []

    now_dt = now or datetime.now()
    today = now_dt.strftime("%Y-%m-%d")
    cur_hm = now_dt.strftime("%H:%M")
    target_hm = str(cfg.get("run_time") or "09:00")

    if cur_hm < target_hm:
        return []

    done_map = state.get("completed_date_by_channel") or {}
    retry_map = state.get("retries_by_day_channel") or {}
    max_retries = int(cfg.get("max_retries", 2))

    due: list[str] = []
    for ch_slug in cfg.get("channels") or []:
        if done_map.get(ch_slug) == today:
            continue
        day_key = f"{today}:{ch_slug}"
        if int(retry_map.get(day_key, 0)) >= max_retries:
            continue
        due.append(ch_slug)
    return due


# ---------------------------------------------------------------------------
# PID Disk Lock (Never Run Two Scheduled Jobs Simultaneously)
# ---------------------------------------------------------------------------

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


def acquire_lock(channel_slug: str) -> bool:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    if LOCK_PATH.exists():
        try:
            data = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
            if _pid_alive(int(data.get("pid", 0))):
                return False
        except Exception:
            pass
    _atomic_write_json(
        LOCK_PATH,
        {"pid": os.getpid(), "channel": channel_slug, "acquired_at": datetime.now().isoformat(timespec="seconds")},
    )
    return True


def release_lock() -> None:
    try:
        LOCK_PATH.unlink(missing_ok=True)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Optional Telegram Ping When Daily Short Completes
# ---------------------------------------------------------------------------

def _notify_telegram_if_configured(summary_text: str, mp4_path: Path | None = None) -> None:
    try:
        from telegram_bot import TelegramAPI, load_local_env, parse_id_set

        load_local_env()
        token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
        if not token:
            return
        targets = sorted(parse_id_set(os.environ.get("TELEGRAM_ALLOWED_USERS")) | parse_id_set(os.environ.get("TELEGRAM_ALLOWED_CHATS")))
        if not targets:
            return
        tg = TelegramAPI(token)
        for cid in targets[:2]:
            tg.send_message(cid, summary_text)
            if mp4_path and mp4_path.exists():
                tg.send_video(cid, mp4_path, caption=f"📅 Daily Automated Short: {mp4_path.name}")
    except Exception as exc:
        log_scheduler(f"Telegram notify skipped: {exc}")


# ---------------------------------------------------------------------------
# Execute Scheduled Channel Production (Always Safe: Semi OR Safe Drafts ONLY!)
# ---------------------------------------------------------------------------

def run_scheduled_channel(channel_slug: str, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = cfg or load_scheduler_config()
    mode = cfg.get("mode", "semi_daily")
    if mode == "manual_only":
        return {"ok": False, "skipped": True, "reason": "Scheduler is in manual_only mode"}
    if cfg.get("kill_switch"):
        return {"ok": False, "skipped": True, "reason": "Kill switch is active"}
    if not acquire_lock(channel_slug):
        return {"ok": False, "skipped": True, "reason": "Another scheduled run already holds scheduler.lock"}

    today = datetime.now().strftime("%Y-%m-%d")
    day_key = f"{today}:{channel_slug}"
    state = load_scheduler_state()
    started_at = datetime.now().isoformat(timespec="seconds")
    state["active_run"] = {"channel": channel_slug, "mode": mode, "started_at": started_at}
    save_scheduler_state(state)

    skip_publish = mode == "semi_daily"
    timeout_sec = int(cfg.get("timeout_min", 25)) * 60
    cmd = [
        sys.executable,
        str(AGENTS_DIR / "ceo_orchestrator.py"),
        "run",
        "--channel",
        channel_slug,
    ]
    if cfg.get("with_meeting", True):
        cmd.append("--with-meeting")
    if skip_publish:
        cmd.append("--skip-publish")
    # HARD SAFETY LOCK: Scheduler NEVER passes `--live`! Only Semi or Safe Drafts!

    log_scheduler(f"START scheduled run: channel={channel_slug} mode={mode} cmd={' '.join(cmd)}")
    t0 = time.time()
    result_rec: dict[str, Any] = {
        "channel": channel_slug,
        "date": today,
        "mode": mode,
        "started_at": started_at,
        "ok": False,
        "title": None,
        "output_mp4": None,
        "error": None,
    }
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_sec)
        report: dict[str, Any] = {}
        out_txt = (proc.stdout or "").strip()
        brace = out_txt.rfind("{")
        if brace != -1:
            try:
                report = json.loads(out_txt[brace:])
            except Exception:
                pass
        ok = proc.returncode == 0 and bool(report.get("ok", proc.returncode == 0))
        result_rec["ok"] = ok
        result_rec["returncode"] = proc.returncode
        result_rec["elapsed_sec"] = round(time.time() - t0, 1)
        result_rec["title"] = report.get("title")
        result_rec["output_mp4"] = (report.get("editor") or {}).get("output_mp4")
        if not ok:
            result_rec["error"] = report.get("error") or (proc.stderr or out_txt)[-300:] or f"Exit code {proc.returncode}"
    except subprocess.TimeoutExpired:
        result_rec["elapsed_sec"] = round(time.time() - t0, 1)
        result_rec["error"] = f"Timed out after {cfg.get('timeout_min', 25)} minutes"
    except Exception as exc:
        result_rec["elapsed_sec"] = round(time.time() - t0, 1)
        result_rec["error"] = str(exc)[:300]
    finally:
        release_lock()

    # Persist outcome atomically
    state = load_scheduler_state()
    state["active_run"] = None
    result_rec["finished_at"] = datetime.now().isoformat(timespec="seconds")
    if result_rec["ok"]:
        state.setdefault("completed_date_by_channel", {})[channel_slug] = today
    else:
        rmap = state.setdefault("retries_by_day_channel", {})
        rmap[day_key] = int(rmap.get(day_key, 0)) + 1
    state["last_run"] = result_rec
    recent = list(state.get("recent_runs") or [])
    recent.insert(0, result_rec)
    state["recent_runs"] = recent[:20]
    save_scheduler_state(state)

    log_scheduler(
        f"END scheduled run: channel={channel_slug} ok={result_rec['ok']} elapsed={result_rec.get('elapsed_sec')}s title={result_rec.get('title')} err={result_rec.get('error')}"
    )

    if cfg.get("notify_telegram", True):
        mp4 = Path(result_rec["output_mp4"]) if result_rec.get("output_mp4") else None
        if result_rec["ok"]:
            mode_lbl = "Semi Production (Render Only)" if skip_publish else "Safe Drafts (YT/TT/IG/FB)"
            _notify_telegram_if_configured(
                f"📅 Daily Automation Done ({mode_lbl})\n📺 {channel_slug}\n🏷️ {result_rec.get('title') or 'New Short'}",
                mp4_path=mp4,
            )
        else:
            _notify_telegram_if_configured(
                f"⚠️ Daily Automation Failed ({channel_slug}): {result_rec.get('error', 'unknown error')[:240]}"
            )

    return result_rec


def get_scheduler_snapshot() -> dict[str, Any]:
    cfg = load_scheduler_config()
    state = load_scheduler_state()
    now = datetime.now()
    today = now.strftime("%Y-%m-%d")
    due = compute_due_channels(cfg, state, now)
    done_today = {
        ch: (state.get("completed_date_by_channel") or {}).get(ch) == today
        for ch in cfg.get("channels") or []
    }
    return {
        "config": cfg,
        "today": today,
        "now_time": now.strftime("%H:%M"),
        "due_now": due,
        "done_today": done_today,
        "locked": LOCK_PATH.exists(),
        "active_run": state.get("active_run"),
        "last_run": state.get("last_run"),
        "recent_runs": (state.get("recent_runs") or [])[:5],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Locked Daily Automation Scheduler (Manual / Semi Daily / Safe Drafts Daily).")
    parser.add_argument("--status", action="store_true", help="Print live scheduler config + state JSON")
    parser.add_argument("--set-mode", choices=list(VALID_MODES), default=None)
    parser.add_argument("--set-time", default=None, help="Daily local HH:MM time (e.g. 09:00)")
    parser.add_argument("--kill-switch", choices=["on", "off"], default=None)
    parser.add_argument("--tick", action="store_true", help="Run any channel currently due today (same-day catch-up only)")
    args = parser.parse_args()

    patch: dict[str, Any] = {}
    if args.set_mode:
        patch["mode"] = args.set_mode
    if args.set_time:
        patch["run_time"] = args.set_time
    if args.kill_switch:
        patch["kill_switch"] = args.kill_switch == "on"
    if patch:
        save_scheduler_config(patch)

    if args.tick:
        cfg = load_scheduler_config()
        state = load_scheduler_state()
        due = compute_due_channels(cfg, state)
        results = [run_scheduled_channel(ch, cfg) for ch in due]
        print(json.dumps({"ok": True, "due": due, "results": results}, indent=2, ensure_ascii=False))
        return 0

    print(json.dumps(get_scheduler_snapshot(), indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
