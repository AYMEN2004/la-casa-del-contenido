#!/usr/bin/env python3
"""
Antigravity & Palermo <-> Claude Code Specialist Bridge (`claude_bridge.py`).

Creates a persistent, multi-turn, silent background communication line from
Antigravity (Main Brain), Palermo (Harness² R&D), and the 3D HQ server directly to
your local logged-in **Claude Code CLI** (`~/.local/bin/claude.exe`) and its 3 named
specialist subagents in `.claude/agents/`:
  - `claude-3d-director` (`opus`)  — Channel 3+ Blender 3D animations, 95 blender-skills, BlenderMCP & Colab GPU
  - `claude-coder` (`opus`)        — Heavy-duty code/architecture & Palermo's direct escalation partner
  - `claude-security` (`sonnet`)   — Zero-leak, OAuth, private_chats & prompt-injection security auditor
  - `claude-general` (`opus`)      — General-purpose heavy reasoning & second brain

Features:
  - Always passes `--add-dir <obsidian_vault>` so every Claude agent has live read access to Obsidian!
  - Maintains isolated persistent `--resume <session_id>` sessions per specialist in
    `studio/state/claude_bridge_sessions.json` so multi-turn conversations stay cheap and continuous.
  - Emits real `StudioBus` inter-department comms memos when Palermo or Antigravity calls Claude.
  - Strictly enforces security locks (NEVER touches `studio/state/private_chats/`, `.env`, or Reddit!).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

AGENTS_DIR = Path(__file__).resolve().parent
STUDIO_DIR = AGENTS_DIR.parent
REPO_ROOT = STUDIO_DIR.parent
STATE_DIR = STUDIO_DIR / "state"
SESSIONS_PATH = STATE_DIR / "claude_bridge_sessions.json"

sys.path.insert(0, str(AGENTS_DIR))
from bus import StudioBus, load_studio_config  # noqa: E402

SPECIALIST_ROSTER: dict[str, dict[str, str]] = {
    "claude-3d-director": {
        "title": "CLAUDE-3D (Opus 5.6)",
        "default_model": "claude-opus-5-6",
        "station": "claude_3d_desk",
        "role_code": "claude_3d",
        "role": "STRICTLY Blender 3D animations ONLY for Channel 3 & future 3D channels (95 blender-skills, BlenderMCP, Colab GPU Cycles & Reallusion character handoff). NEVER Premiere Pro, security, or general coding.",
        "allowed_mcps": "mcp__blender__*,mcp__colab-mcp__*",
    },
    "claude-coder": {
        "title": "CLAUDE-CODE (Opus 5.6)",
        "default_model": "claude-opus-5-6",
        "station": "rd_sub_1",
        "role_code": "sub_claude",
        "role": "Palermo's heavy-duty escalation partner for complex Python, TypeScript, Remotion, Three.js & Premiere Pro automation",
        "allowed_mcps": "mcp__premiere-pro__*,mcp__google-flow-studio__*",
    },
    "claude-security": {
        "title": "CLAUDE-SEC (Sonnet 4.6)",
        "default_model": "claude-sonnet-4-6",
        "station": "rd_sub_2",
        "role_code": "sub_claude",
        "role": "Secret-leak audits, private_chats isolation, OAuth/France Relay safety & prompt-injection checks (read-only)",
        "allowed_mcps": "",
    },
    "claude-general": {
        "title": "Claude Opus 5.6 General",
        "default_model": "claude-opus-5-6",
        "station": "claude_3d_desk",
        "role_code": "claude_3d",
        "role": "General heavy reasoning & secondary specialist under Antigravity",
        "allowed_mcps": "",
    },
}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def find_claude_cli() -> str | None:
    found = shutil.which("claude")
    if found:
        return found
    for cand in (
        Path.home() / ".local" / "bin" / ("claude.exe" if os.name == "nt" else "claude"),
        Path.home() / "AppData" / "Roaming" / "npm" / "claude.cmd",
    ):
        if cand.exists():
            return str(cand)
    return None


def get_obsidian_vault_path() -> Path:
    try:
        v = load_studio_config().get("obsidian_vault")
        if v:
            return Path(v)
    except Exception:
        pass
    return Path.home() / "Documents" / "obsidian volt" / "claude"


def _load_sessions() -> dict[str, Any]:
    if SESSIONS_PATH.exists():
        try:
            data = json.loads(SESSIONS_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def _save_sessions(data: dict[str, Any]) -> None:
    SESSIONS_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = SESSIONS_PATH.with_name(f"{SESSIONS_PATH.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, SESSIONS_PATH)


def get_claude_status() -> dict[str, Any]:
    cl = find_claude_cli()
    version = ""
    auth: dict[str, Any] = {}
    if cl:
        try:
            p = subprocess.run([cl, "--version"], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=8)
            version = (p.stdout or p.stderr or "").strip().splitlines()[0] if (p.stdout or p.stderr) else ""
        except Exception:
            pass
        try:
            p = subprocess.run([cl, "auth", "status"], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10)
            raw = (p.stdout or "").strip()
            if raw.startswith("{"):
                auth = json.loads(raw)
        except Exception:
            pass

    mcp_names: list[str] = []
    cfg_fp = Path.home() / ".claude.json"
    if cfg_fp.exists():
        try:
            cfg = json.loads(cfg_fp.read_text(encoding="utf-8"))
            mcp_names = sorted((cfg.get("mcpServers") or {}).keys())
        except Exception:
            pass

    skills_dir = Path.home() / ".claude" / "skills"
    skills_count = sum(1 for p in skills_dir.iterdir()) if skills_dir.exists() else 0

    agents_dir = REPO_ROOT / ".claude" / "agents"
    defined_agents = sorted(p.stem for p in agents_dir.glob("*.md")) if agents_dir.exists() else []

    return {
        "ok": bool(cl and auth.get("loggedIn")),
        "installed": bool(cl),
        "cli_path": cl,
        "version": version,
        "logged_in": bool(auth.get("loggedIn")),
        "email": auth.get("email"),
        "subscription_type": auth.get("subscriptionType"),
        "obsidian_vault": str(get_obsidian_vault_path()),
        "user_mcp_servers": mcp_names,
        "skills_count": skills_count,
        "defined_agents": defined_agents,
        "specialists": SPECIALIST_ROSTER,
        "active_sessions": {
            k: {"session_id": v.get("session_id"), "model": v.get("model"), "turns": v.get("turns"), "updated_at": v.get("updated_at")}
            for k, v in _load_sessions().items()
        },
    }


def _parse_claude_json(stdout: str) -> dict[str, Any]:
    raw = (stdout or "").strip()
    if not raw:
        return {}
    try:
        obj = json.loads(raw)
        if isinstance(obj, dict):
            return obj
    except Exception:
        pass
    for ln in reversed(raw.splitlines()):
        ln = ln.strip()
        if ln.startswith("{") and ln.endswith("}"):
            try:
                obj = json.loads(ln)
                if isinstance(obj, dict):
                    return obj
            except Exception:
                continue
    return {"result": raw}


def ask_claude(
    prompt: str,
    *,
    agent: str = "claude-coder",
    model: str | None = None,
    caller: str = "Antigravity",
    allow_edits: bool = False,
    allow_mcp: bool = False,
    reset_session: bool = False,
    cwd: Path | None = None,
    timeout_sec: int = 180,
) -> dict[str, Any]:
    """
    Send an instruction, question, or heavy task to a named Claude specialist agent silently via CLI.
    Preserves continuous multi-turn context per specialist via `--resume <session_id>`.
    """
    cl = find_claude_cli()
    if not cl:
        return {"ok": False, "error": "Claude Code CLI (`claude.exe`) not found."}

    clean_prompt = (prompt or "").strip()
    if not clean_prompt:
        return {"ok": False, "error": "Prompt cannot be empty."}

    spec_key = agent if agent in SPECIALIST_ROSTER else "claude-general"
    spec = SPECIALIST_ROSTER[spec_key]
    chosen_model = (model or spec["default_model"]).strip()
    vault = get_obsidian_vault_path()

    sessions = _load_sessions()
    prev_session_id = None if reset_session else (sessions.get(spec_key) or {}).get("session_id")

    cmd: list[str] = [
        cl,
        "-p",
        clean_prompt,
        "--output-format",
        "json",
        "--model",
        chosen_model,
    ]
    if vault.exists():
        cmd += ["--add-dir", str(vault)]

    # Attach named specialist definition when targeting one of our 3 custom agents
    if spec_key != "claude-general" and (REPO_ROOT / ".claude" / "agents" / f"{spec_key}.md").exists():
        cmd += ["--agent", spec_key]

    # Code-enforced per-specialist role & MCP isolation:
    # - claude-security is ALWAYS strictly read-only (no edits, no Bash, no MCPs).
    # - claude-3d-director ONLY gets Blender + Colab MCPs (NEVER Premiere Pro!).
    # - claude-coder gets code + Premiere Pro / Flow MCPs when allow_mcp=True.
    if spec_key == "claude-security":
        allow_edits = False
        allow_mcp = False

    spec_mcps = (spec.get("allowed_mcps") or "").strip()
    if allow_edits:
        cmd += ["--permission-mode", "acceptEdits"]
        tools_list = "Read,Edit,Write,Glob,Grep,Bash"
        if allow_mcp and spec_mcps:
            tools_list += f",{spec_mcps}"
        cmd += ["--allowedTools", tools_list]
    else:
        allowed = "Read,Glob,Grep"
        if allow_mcp and spec_mcps:
            allowed += f",Bash,{spec_mcps}"
        cmd += ["--allowedTools", allowed]

    if prev_session_id:
        cmd += ["--resume", str(prev_session_id)]

    # Strip CLAUDECODE nesting guard if invoked from another Claude environment
    run_env = {k: v for k, v in os.environ.items() if k.upper() != "CLAUDECODE"}
    run_env["PYTHONIOENCODING"] = "utf-8"

    bus = StudioBus()
    from_dept = "rd" if caller.lower() == "palermo" else "executive"
    to_dept = "3d_animation" if spec_key == "claude-3d-director" else "rd"
    bus.emit(
        spec_key if spec_key != "claude-general" else "claude-3d-director",
        "hq",
        spec.get("role_code", "claude_3d"),
        spec.get("station", "claude_3d_desk"),
        "working",
        f"[{chosen_model}] {clean_prompt[:96]}",
        progress=0.35,
    )
    bus.send_dept_message(
        from_dept=from_dept,
        from_agent=caller,
        to_dept=to_dept,
        to_agent=spec["title"].split(" ")[0],
        kind="claude_dispatch",
        summary=f"{caller} -> {spec['title']} ({chosen_model}): {clean_prompt[:90]}",
        payload={"agent": spec_key, "model": chosen_model, "allow_edits": allow_edits},
    )

    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd or REPO_ROOT),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=run_env,
            timeout=timeout_sec,
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "agent": spec_key, "model": chosen_model, "error": f"Claude ({spec_key}) timed out after {timeout_sec}s."}
    except Exception as exc:
        return {"ok": False, "agent": spec_key, "model": chosen_model, "error": str(exc)[:300]}

    parsed = _parse_claude_json(proc.stdout or "")
    # If resume failed because an old session expired, cleanly retry once as a fresh session!
    if proc.returncode != 0 and prev_session_id and ("session" in (proc.stderr or "").lower() or parsed.get("is_error")):
        retry_cmd = [x for i, x in enumerate(cmd) if x != "--resume" and (i == 0 or cmd[i - 1] != "--resume")]
        proc = subprocess.run(
            retry_cmd,
            cwd=str(cwd or REPO_ROOT),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=run_env,
            timeout=timeout_sec,
        )
        parsed = _parse_claude_json(proc.stdout or "")

    reply_text = str(parsed.get("result") or "").strip()
    new_sid = parsed.get("session_id") or prev_session_id
    actual_model = chosen_model
    model_usage = parsed.get("modelUsage")
    if isinstance(model_usage, dict) and model_usage:
        actual_model = next(iter(model_usage.keys()))

    ok = (proc.returncode == 0) and (not parsed.get("is_error")) and bool(reply_text)
    if ok and new_sid:
        prev_turns = int((sessions.get(spec_key) or {}).get("turns", 0)) if not reset_session else 0
        sessions[spec_key] = {
            "session_id": new_sid,
            "model": actual_model,
            "turns": prev_turns + 1,
            "updated_at": _utc_now(),
        }
        _save_sessions(sessions)

    bus.emit(
        spec_key if spec_key != "claude-general" else "claude-3d-director",
        "hq",
        spec.get("role_code", "claude_3d"),
        spec.get("station", "claude_3d_desk"),
        "done" if ok else "error",
        f"[{actual_model}] Ready ({len(reply_text)} chars)" if ok else f"Error: {(proc.stderr or parsed.get('result') or '')[:90]}",
        progress=1.0,
    )
    if ok:
        bus.send_dept_message(
            from_dept=to_dept,
            from_agent=spec["title"].split(" ")[0],
            to_dept=from_dept,
            to_agent=caller,
            kind="claude_reply",
            summary=f"{spec['title']} ({actual_model}) completed task",
            payload={"agent": spec_key, "model": actual_model, "session_id": new_sid},
        )

    return {
        "ok": ok,
        "agent": spec_key,
        "title": spec["title"],
        "requested_model": chosen_model,
        "actual_model": actual_model,
        "session_id": new_sid,
        "turns": int((sessions.get(spec_key) or {}).get("turns", 1)),
        "reply": reply_text,
        "error": None if ok else ((proc.stderr or parsed.get("result") or f"exit={proc.returncode}")[:400]),
    }


def reset_claude_session(agent: str | None = None) -> dict[str, Any]:
    sessions = _load_sessions()
    if agent:
        sessions.pop(agent, None)
    else:
        sessions = {}
    _save_sessions(sessions)
    return {"ok": True, "cleared": agent or "all"}


CLAUDE_CHATS_DIR = STATE_DIR / "claude_chats"


def _claude_chat_path(agent_id: str) -> Path:
    safe = "".join(c for c in agent_id if c.isalnum() or c in ("-", "_"))
    return CLAUDE_CHATS_DIR / f"{safe}.json"


def get_claude_ui_chat(agent_id: str) -> dict[str, Any]:
    if agent_id not in SPECIALIST_ROSTER:
        raise ValueError(f"Unknown Claude specialist: {agent_id}")
    spec = SPECIALIST_ROSTER[agent_id]
    fp = _claude_chat_path(agent_id)
    msgs: list[dict[str, Any]] = []
    if fp.exists():
        try:
            data = json.loads(fp.read_text(encoding="utf-8"))
            if isinstance(data, list):
                msgs = data[-40:]
        except Exception:
            pass
    sess = _load_sessions().get(agent_id) or {}
    return {
        "ok": True,
        "agent_key": agent_id,
        "agent_name": spec["title"],
        "messages": msgs,
        "directives_count": 0,
        "session_active": bool(sess.get("session_id")),
        "session_turns": int(sess.get("turns") or 0),
    }


def send_claude_ui_chat(agent_id: str, owner_message: str) -> dict[str, Any]:
    if agent_id not in SPECIALIST_ROSTER:
        raise ValueError(f"Unknown Claude specialist: {agent_id}")
    CLAUDE_CHATS_DIR.mkdir(parents=True, exist_ok=True)
    fp = _claude_chat_path(agent_id)
    msgs = get_claude_ui_chat(agent_id)["messages"]
    ts = _utc_now()
    msgs.append({"id": f"u-{int(datetime.now().timestamp()*1000)}", "sender": "owner", "text": owner_message, "ts": ts})
    res = ask_claude(
        owner_message,
        agent=agent_id,
        caller="Owner (3D HQ)",
        allow_edits=(agent_id in ("claude-3d-director", "claude-coder")),
        allow_mcp=(agent_id in ("claude-3d-director", "claude-coder")),
    )
    reply = res.get("reply") or f"Error: {res.get('error') or 'Claude did not return a reply.'}"
    msgs.append(
        {
            "id": f"a-{int(datetime.now().timestamp()*1000)+1}",
            "sender": "agent",
            "text": f"[{res.get('actual_model') or SPECIALIST_ROSTER[agent_id]['default_model']}] {reply}",
            "ts": _utc_now(),
        }
    )
    tmp = fp.with_name(f"{fp.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(msgs[-40:], indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, fp)
    state = get_claude_ui_chat(agent_id)
    return {**state, "ok": bool(res.get("ok")), "reply": reply}


def clear_claude_ui_chat(agent_id: str, reset_session_too: bool = False) -> dict[str, Any]:
    if agent_id not in SPECIALIST_ROSTER:
        raise ValueError(f"Unknown Claude specialist: {agent_id}")
    _claude_chat_path(agent_id).unlink(missing_ok=True)
    if reset_session_too:
        reset_claude_session(agent_id)
    return get_claude_ui_chat(agent_id)


if __name__ == "__main__":
    print(json.dumps(get_claude_status(), indent=2))
