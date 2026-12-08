#!/usr/bin/env python3
"""
Strictly Isolated Direct Per-Agent Private Chat (`studio/agents/agent_chat.py`).

Privacy & Non-Interference Guarantees:
  1. Each of the 7 studio agents (`professor`, `berlin`, `nairobi`, `rio`, `denver`, `helsinki`, `tokyo`)
     has its OWN separate private chat history file (`studio/state/private_chats/<agent_key>.json`),
     its OWN private directives file (`studio/state/private_chats/<agent_key>_directives.md`),
     and its OWN isolated AI conversation session (`studio/state/agent_sessions.json[agent_key]`).
  2. When the owner sends a message in an agent's private chat, ONLY that specific agent's session
     receives and reads the message. No other agent, orchestrator, or external Mastermind chat
     reads or interferes with it.
  3. Private message contents are NEVER logged to the shared `events.jsonl` live feed or SQLite DB!
     Only a generic presence pulse ("Private chat with Owner") animates that agent's 3D avatar.
  4. Role-scoped executable actions are strictly whitelisted per agent in code (least privilege).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

AGENTS_DIR = Path(__file__).resolve().parent
STUDIO_DIR = AGENTS_DIR.parent
PRIVATE_CHATS_DIR = STUDIO_DIR / "state" / "private_chats"
OUTPUT_DIR = STUDIO_DIR / "output"

sys.path.insert(0, str(AGENTS_DIR))
from bus import StudioBus, get_default_channel_slug  # noqa: E402
from vision_brain import (  # noqa: E402
    _load_sessions,
    _private_directives_path,
    direct_agent_chat_turn,
)

_AGENT_LOCKS: dict[str, threading.Lock] = {}
_LOCK_GUARD = threading.Lock()


def _get_lock(agent_key: str) -> threading.Lock:
    with _LOCK_GUARD:
        if agent_key not in _AGENT_LOCKS:
            _AGENT_LOCKS[agent_key] = threading.Lock()
        return _AGENT_LOCKS[agent_key]


def resolve_agent_key(agent_id_or_key: str) -> str:
    raw = (agent_id_or_key or "").strip().lower()
    if raw in ("ceo", "professor", "the-professor"):
        return "professor"
    if raw in ("content-advisor", "berlin", "advisor"):
        return "berlin"
    if raw in ("shared-flow-agent", "nairobi", "flow"):
        return "nairobi"
    if raw in ("rio", "scraper") or raw.endswith("-scraper"):
        return "rio"
    if raw in ("denver", "editor") or raw.endswith("-editor"):
        return "denver"
    if raw in ("helsinki", "publisher") or raw.endswith("-publisher"):
        return "helsinki"
    if raw in ("skill-scout", "tokyo"):
        return "tokyo"
    if raw in ("systems-engineer", "palermo", "rd", "engineer", "dev"):
        return "palermo"
    raise ValueError(f"Unknown studio agent: '{agent_id_or_key}'")


AGENT_META: dict[str, dict[str, str]] = {
    "professor": {
        "name": "The Professor",
        "role": "ceo",
        "station": "ceo_desk",
        "channel_id": "hq",
        "actions_help": (
            '- `{"type": "studio_status", "params": {}}` — check live rendered shorts, recent jobs, and scheduler status.\n'
            '- `{"type": "dispatch_semi", "params": {"direction": "<optional topic>"}}` — start a Semi Production run (render-only, NO upload).'
        ),
    },
    "berlin": {
        "name": "Berlin",
        "role": "content_advisor",
        "station": "advisor_desk",
        "channel_id": "hq",
        "actions_help": (
            '- `{"type": "recent_jobs", "params": {}}` — inspect recent episode titles in studio.db so you avoid repeats.'
        ),
    },
    "nairobi": {
        "name": "Nairobi",
        "role": "flow_creator",
        "station": "flow_studio",
        "channel_id": "shared_ai",
        "actions_help": (
            '- `{"type": "inspect_flow", "params": {}}` — inspect live Google Flow Studio browser settings (0 credits spent).'
        ),
    },
    "rio": {
        "name": "Rio",
        "role": "scraper",
        "station": "scout_terminal",
        "channel_id": "channel-01",
        "actions_help": (
            '- `{"type": "used_clips_summary", "params": {}}` — check total used clips already tracked in studio.db.'
        ),
    },
    "denver": {
        "name": "Denver",
        "role": "editor",
        "station": "edit_bay",
        "channel_id": "channel-01",
        "actions_help": (
            '- `{"type": "recent_renders", "params": {}}` — list the latest rendered MP4 Shorts in studio/output/.'
        ),
    },
    "helsinki": {
        "name": "Helsinki",
        "role": "publisher",
        "station": "upload_tower",
        "channel_id": "channel-01",
        "actions_help": (
            '- `{"type": "recent_uploads", "params": {}}` — check the latest upload/draft status records in studio.db.'
        ),
    },
    "tokyo": {
        "name": "Tokyo",
        "role": "skill_scout",
        "station": "skill_lab",
        "channel_id": "hq",
        "actions_help": (
            '- `{"type": "list_installed_skills", "params": {}}` — list locally installed agent skills.\n'
            '- `{"type": "scout_skills", "params": {"need": "<capability>"}}` — run a live `npx skills find` search on skills.sh.\n'
            '- `{"type": "install_skill", "params": {"package": "<owner/repo@skill>"}}` — install a specific skill globally ONLY if explicitly requested.'
        ),
    },
    "palermo": {
        "name": "Palermo",
        "role": "systems_engineer",
        "station": "rd_lab",
        "channel_id": "hq",
        "actions_help": (
            '- `{"type": "list_proposals", "params": {}}` — list current R&D upgrade proposals and their statuses.\n'
            '- `{"type": "run_rd_audit", "params": {"focus": "<optional focus>"}}` — run an evidence-only Harness² R&D audit (KEEP_BASE if healthy).\n'
            '- `{"type": "queue_proposal", "params": {"title": "<short title>", "goal": "<exact spec>"}}` — add a custom upgrade proposal to the R&D inbox for owner approval before sandbox building.'
        ),
    },
}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _chat_path(agent_key: str) -> Path:
    return PRIVATE_CHATS_DIR / f"{agent_key}.json"


def _atomic_write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _load_messages(agent_key: str) -> list[dict[str, Any]]:
    p = _chat_path(agent_key)
    if not p.exists():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _count_directives(agent_key: str) -> int:
    dp = _private_directives_path(agent_key)
    if not dp.exists():
        return 0
    lines = [ln for ln in dp.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip().startswith("- ")]
    return len(lines)


def _append_private_directive(agent_key: str, directive: str) -> None:
    dp = _private_directives_path(agent_key)
    dp.parent.mkdir(parents=True, exist_ok=True)
    clean = " ".join(directive.strip().split())[:320]
    if not clean:
        return
    if not dp.exists():
        header = (
            f"# Private Owner Directives — {AGENT_META[agent_key]['name']} ONLY\n\n"
            "> Strictly private to this agent. Never shared with other agents or external chats.\n\n"
        )
        dp.write_text(header, encoding="utf-8")
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    with dp.open("a", encoding="utf-8") as fh:
        fh.write(f"- [{stamp}] {clean}\n")


def _execute_role_action(agent_key: str, action: dict[str, Any] | None) -> dict[str, Any] | None:
    """Strictly whitelisted per-agent action executor (security locks in code)."""
    if not action or not isinstance(action, dict):
        return None
    atype = str(action.get("type") or "").strip().lower()
    params = action.get("params") if isinstance(action.get("params"), dict) else {}
    if not atype:
        return None

    try:
        if agent_key == "professor":
            if atype == "studio_status":
                snap = StudioBus().get_snapshot()
                return {
                    "type": atype,
                    "ok": True,
                    "summary": f"{snap['used_clips_count']} used clips tracked, {len(snap.get('recent_jobs', []))} recent jobs.",
                }
            if atype == "dispatch_semi":
                slug = get_default_channel_slug()
                cmd = [sys.executable, str(AGENTS_DIR / "ceo_orchestrator.py"), "run", "--channel", slug, "--skip-publish"]
                direction = str(params.get("direction") or "").strip()
                if direction:
                    cmd += ["--direction", direction]
                proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return {
                    "type": atype,
                    "ok": True,
                    "summary": f"Dispatched Semi Production (render-only, PID {proc.pid})" + (f" for '{direction}'" if direction else ""),
                }

        elif agent_key == "berlin" and atype == "recent_jobs":
            jobs = StudioBus().get_snapshot().get("recent_jobs", [])[:8]
            titles = [f"{j['title']} ({j['status']})" for j in jobs]
            return {"type": atype, "ok": True, "summary": "Recent jobs: " + ("; ".join(titles) if titles else "none yet.")}

        elif agent_key == "nairobi" and atype == "inspect_flow":
            from flow_agent import inspect_flow
            res = inspect_flow()
            if res.get("ok"):
                st = res.get("settings") or {}
                return {
                    "type": atype,
                    "ok": True,
                    "summary": f"Flow ready: {st.get('mode')} {st.get('aspect')} {st.get('duration_sec') or ''}s {st.get('count')} ({st.get('model')})",
                }
            return {"type": atype, "ok": False, "summary": str(res.get("error") or "Flow not connected")[:200]}

        elif agent_key == "rio" and atype == "used_clips_summary":
            snap = StudioBus().get_snapshot()
            return {"type": atype, "ok": True, "summary": f"Tracking {snap['used_clips_count']} used clips in studio.db (zero repeats)."}

        elif agent_key == "denver" and atype == "recent_renders":
            mp4s = sorted(OUTPUT_DIR.rglob("*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True)[:5] if OUTPUT_DIR.exists() else []
            names = [f"{p.name} ({round(p.stat().st_size / 1048576, 1)} MB)" for p in mp4s]
            return {"type": atype, "ok": True, "summary": "Latest renders: " + (", ".join(names) if names else "none yet.")}

        elif agent_key == "helsinki" and atype == "recent_uploads":
            ups = StudioBus().get_snapshot().get("recent_uploads", [])[:6]
            items = [f"{u['platform']}:{u['status']}({u['mode']})" for u in ups]
            return {"type": atype, "ok": True, "summary": "Recent uploads: " + (", ".join(items) if items else "none yet.")}

        elif agent_key == "tokyo":
            if atype == "list_installed_skills":
                from skill_scout_agent import list_installed_skills
                skills = list_installed_skills()
                return {"type": atype, "ok": True, "summary": f"{len(skills)} installed skills: " + ", ".join(s["name"] for s in skills[:12])}
            if atype == "scout_skills":
                need = str(params.get("need") or "").strip()
                if not need:
                    return {"type": atype, "ok": False, "summary": "Missing `need` to search."}
                from skill_scout_agent import run_scout
                res = run_scout(need)
                best = res.get("best_pick") or "none"
                return {"type": atype, "ok": bool(res.get("ok")), "summary": f"Scanned {res.get('candidates_scanned', 0)} candidates — best pick: {best}"}
            if atype == "install_skill":
                pkg = str(params.get("package") or "").strip()
                if not pkg:
                    return {"type": atype, "ok": False, "summary": "Missing skill package."}
                from skill_scout_agent import run_install
                res = run_install(pkg)
                return {"type": atype, "ok": bool(res.get("ok")), "summary": f"Install {pkg}: {'OK' if res.get('ok') else res.get('error', 'failed')}"}

        elif agent_key == "palermo":
            if atype == "list_proposals":
                from dev_engineer_agent import load_rd_store
                st = load_rd_store()
                props = st.get("proposals") or []
                items = [f"{p['title']} [{p['status']}]" for p in props[:6]]
                return {"type": atype, "ok": True, "summary": f"{len(props)} proposal(s): " + ("; ".join(items) if items else "none queued yet.")}
            if atype == "run_rd_audit":
                from dev_engineer_agent import run_rd_audit
                focus = str(params.get("focus") or "").strip() or None
                res = run_rd_audit(focus=focus)
                return {
                    "type": atype,
                    "ok": bool(res.get("ok")),
                    "summary": f"Verdict={res.get('verdict')} ({len(res.get('added') or [])} new proposal(s)): {str(res.get('summary') or '')[:160]}",
                }
            if atype == "queue_proposal":
                from dev_engineer_agent import queue_custom_proposal
                title = str(params.get("title") or "").strip()
                goal = str(params.get("goal") or "").strip()
                if not title or not goal:
                    return {"type": atype, "ok": False, "summary": "Need both title and goal to queue a proposal."}
                res = queue_custom_proposal(title, goal, source="owner_chat")
                return {"type": atype, "ok": True, "summary": f"Queued '{res['proposal']['title']}' in R&D tab (awaiting your Approve & Prototype)."}

    except Exception as exc:
        return {"type": atype, "ok": False, "summary": f"Action error: {str(exc)[:200]}"}
    return None


def _emit_private_presence(agent_id: str, agent_key: str, status: str, label: str) -> None:
    """Animate ONLY that agent's 3D avatar without EVER writing private chat text into shared logs!"""
    try:
        meta = AGENT_META[agent_key]
        StudioBus().emit(
            agent_id,
            meta["channel_id"],
            meta["role"],
            meta["station"],
            status,
            label,
            progress=0.5 if status == "working" else 1.0,
        )
    except Exception:
        pass


def get_private_chat(agent_id_or_key: str) -> dict[str, Any]:
    agent_key = resolve_agent_key(agent_id_or_key)
    sessions = _load_sessions()
    sess = sessions.get(agent_key) or {}
    return {
        "ok": True,
        "agent_key": agent_key,
        "agent_name": AGENT_META[agent_key]["name"],
        "messages": _load_messages(agent_key)[-80:],
        "directives_count": _count_directives(agent_key),
        "session_active": bool(sess.get("conversation_id")),
        "session_turns": int(sess.get("turns", 0)),
    }


def clear_private_chat(agent_id_or_key: str, *, clear_directives: bool = False) -> dict[str, Any]:
    agent_key = resolve_agent_key(agent_id_or_key)
    with _get_lock(agent_key):
        _atomic_write_json(_chat_path(agent_key), [])
        if clear_directives:
            _private_directives_path(agent_key).unlink(missing_ok=True)
    return get_private_chat(agent_key)


def send_private_chat(agent_id_or_key: str, message: str) -> dict[str, Any]:
    agent_key = resolve_agent_key(agent_id_or_key)
    clean_msg = (message or "").strip()
    if not clean_msg:
        raise ValueError("Message cannot be empty.")

    # Resolve canonical agent_id for 3D presence lighting
    slug = get_default_channel_slug()
    id_map = {
        "professor": "ceo",
        "berlin": "content-advisor",
        "nairobi": "shared-flow-agent",
        "rio": f"{slug}-scraper",
        "denver": f"{slug}-editor",
        "helsinki": f"{slug}-publisher",
        "tokyo": "skill-scout",
        "palermo": "systems-engineer",
    }
    agent_id = id_map[agent_key]
    meta = AGENT_META[agent_key]

    with _get_lock(agent_key):
        history = _load_messages(agent_key)
        owner_entry = {"id": f"m-{int(datetime.now().timestamp() * 1000)}-u", "sender": "owner", "text": clean_msg, "ts": _utc_now()}
        history.append(owner_entry)
        _atomic_write_json(_chat_path(agent_key), history[-120:])

        _emit_private_presence(agent_id, agent_key, "working", "In private 1-on-1 chat with Owner...")
        try:
            res = direct_agent_chat_turn(
                agent_key,
                clean_msg,
                role_actions_help=meta["actions_help"],
                recent_history=history[:-1],
            )
            saved_dir = res.get("remember_directive")
            if saved_dir:
                _append_private_directive(agent_key, saved_dir)
            action_res = _execute_role_action(agent_key, res.get("action"))

            agent_entry = {
                "id": f"m-{int(datetime.now().timestamp() * 1000)}-a",
                "sender": "agent",
                "text": res["reply"],
                "ts": _utc_now(),
                "directive_saved": saved_dir,
                "action_result": action_res,
            }
            history.append(agent_entry)
            _atomic_write_json(_chat_path(agent_key), history[-120:])
            return {
                "ok": True,
                "agent_key": agent_key,
                "agent_name": meta["name"],
                "reply": agent_entry,
                "messages": history[-80:],
                "directives_count": _count_directives(agent_key),
                "session_active": True,
                "session_turns": int(res.get("session_turns") or 1),
            }
        finally:
            _emit_private_presence(agent_id, agent_key, "idle", "Standing by for orders")
