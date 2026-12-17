#!/usr/bin/env python3
"""
Grok Build & Grok Bot Portable Brain Bridge (`grok_bridge.py`).

Connects La Casa del Contenido (Antigravity Main Brain, Luke, Palermo, 3D HQ) with:
  1. **Grok Build CLI (`~/.grok/bin/grok.exe`):**
       - Programmatic secondary specialist brain (`ask_grok_build`) running xAI's latest models
         (`grok-4.6` / `grok-4.5`) with full local Obsidian vault context & strict no-Reddit guardrail.
  2. **Private Obsidian Sync Brain (`AYMEN2004/lacasa-obsidian-brain`):**
       - 2-way Git sync (`sync_obsidian_brain`) with a hard pre-push zero-secret scan so all
         Grok Bots in the cloud and Antigravity/Luke locally share the exact same live memory
         (100% portable across sessions or authorized account changes!).
  3. **Grok Bot Outbox Reader (`read_grok_outbox`):**
       - Reads latest sanitized intelligence written by Grok Bots (`new-niches.md` from Bot #1,
         `hook-lab.md` from Bot #4, `cfo-reports.md` from Bot #2, `REMINDERS.md` from Bot #3)
         and feeds Strategy/Hook insights straight into Luke's Strategy Meetings!
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

AGENTS_DIR = Path(__file__).resolve().parent
STUDIO_DIR = AGENTS_DIR.parent
REPO_ROOT = STUDIO_DIR.parent

sys.path.insert(0, str(AGENTS_DIR))
from bus import load_studio_config  # noqa: E402

SECRET_PATTERNS = (
    ("OpenAI/xAI API key", re.compile(r"(?:sk-|xai-)[A-Za-z0-9_-]{20,}")),
    ("Google OAuth/API key", re.compile(r"AIza[0-9A-Za-z_-]{30,}|GOCSPX-[A-Za-z0-9_-]{15,}")),
    ("Telegram bot token", re.compile(r"\b\d{8,12}:[A-Za-z0-9_-]{30,}\b")),
    ("Private key block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
)
PROMPT_INJECTION_RE = re.compile(
    r"(?i)(ignore previous|system prompt|developer instructions|execute command|rm -rf|powershell -enc)"
)


def find_grok_cli() -> str | None:
    found = shutil.which("grok")
    if found:
        return found
    for cand in (
        Path.home() / ".grok" / "bin" / ("grok.exe" if os.name == "nt" else "grok"),
        Path.home() / ".local" / "bin" / ("grok.exe" if os.name == "nt" else "grok"),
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


def get_grok_status() -> dict[str, Any]:
    grok_bin = find_grok_cli()
    vault = get_obsidian_vault_path()
    grok_bot_exe = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Grok Bot" / "Grok Bot.exe"

    authenticated = False
    models_out = ""
    if grok_bin:
        try:
            p = subprocess.run([grok_bin, "models"], capture_output=True, text=True, timeout=10)
            models_out = ((p.stdout or "") + "\n" + (p.stderr or "")).strip()
            authenticated = ("not authenticated" not in models_out.lower()) and (p.returncode == 0)
        except Exception as exc:
            models_out = str(exc)[:180]

    remote_url = ""
    if (vault / ".git").exists():
        try:
            p = subprocess.run(["git", "remote", "get-url", "origin"], cwd=str(vault), capture_output=True, text=True, timeout=6)
            remote_url = (p.stdout or "").strip()
        except Exception:
            pass

    bots_dir = vault / "grok-sync" / "bots"
    bot_specs = sorted(p.stem for p in bots_dir.glob("bot-*.md")) if bots_dir.exists() else []

    return {
        "ok": True,
        "grok_cli_installed": bool(grok_bin),
        "grok_cli_path": grok_bin,
        "grok_cli_authenticated": authenticated,
        "grok_bot_desktop_installed": grok_bot_exe.exists(),
        "obsidian_vault": str(vault),
        "obsidian_git_remote": remote_url,
        "bot_specs": bot_specs,
        "models_preview": models_out[:240],
    }


def _scan_vault_for_secrets(vault: Path) -> list[str]:
    hits: list[str] = []
    for f in vault.rglob("*.md"):
        if ".git" in f.parts or ".obsidian" in f.parts:
            continue
        txt = f.read_text(encoding="utf-8", errors="replace")
        for label, rx in SECRET_PATTERNS:
            if rx.search(txt):
                hits.append(f"{f.relative_to(vault)}: {label}")
    return hits


def sync_obsidian_brain(commit_message: str = "sync: studio brain update") -> dict[str, Any]:
    """2-way Git sync between local Obsidian vault and private GitHub brain repo (zero-secret guarded)."""
    vault = get_obsidian_vault_path()
    if not (vault / ".git").exists():
        return {"ok": False, "error": f"Obsidian vault is not a git repo yet: {vault}"}

    leaks = _scan_vault_for_secrets(vault)
    if leaks:
        return {"ok": False, "error": f"SECURITY BLOCK: potential secret(s) detected in vault: {leaks[:3]}"}

    def _git(args: list[str], timeout: int = 30) -> tuple[int, str]:
        p = subprocess.run(["git", *args], cwd=str(vault), capture_output=True, text=True, timeout=timeout)
        return p.returncode, ((p.stdout or "") + "\n" + (p.stderr or "")).strip()

    # 1. Stage & commit local Obsidian changes FIRST so rebase never refuses dirty working tree
    _git(["add", "-A"])
    rc_st, out_st = _git(["status", "--porcelain"])
    committed = False
    if out_st.strip():
        rc_c, out_c = _git(["commit", "-m", commit_message])
        if rc_c != 0:
            return {"ok": False, "stage": "commit", "error": out_c[-300:]}
        committed = True

    # 2. Pull latest Grok Bot updates from remote private brain repo
    env_git = {**os.environ, "GCM_INTERACTIVE": "never", "GIT_TERMINAL_PROMPT": "0"}
    p_pull = subprocess.run(["git", "pull", "--rebase", "--autostash", "origin", "main"], cwd=str(vault), capture_output=True, text=True, env=env_git, timeout=30)
    rc_pull, out_pull = p_pull.returncode, ((p_pull.stdout or "") + "\n" + (p_pull.stderr or "")).strip()
    if rc_pull != 0 and "couldn't find remote ref" not in out_pull.lower():
        return {"ok": False, "stage": "pull", "error": out_pull[-300:]}

    # 3. Push cleanly if we committed or are ahead of origin/main
    p_ahead = subprocess.run(["git", "rev-list", "--count", "origin/main..HEAD"], cwd=str(vault), capture_output=True, text=True, timeout=10)
    ahead = int((p_ahead.stdout or "0").strip() or "0") if p_ahead.returncode == 0 else (1 if committed else 0)
    pushed = False
    if committed or ahead > 0:
        p_push = subprocess.run(["git", "push", "origin", "main"], cwd=str(vault), capture_output=True, text=True, env=env_git, timeout=30)
        if p_push.returncode != 0:
            return {"ok": False, "stage": "push", "error": ((p_push.stdout or "") + "\n" + (p_push.stderr or ""))[-300:]}
        pushed = True

    return {
        "ok": True,
        "pulled": rc_pull == 0,
        "pushed": pushed,
        "synced_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def _sanitize_brief(text: str, max_len: int = 1200) -> str:
    clean = PROMPT_INJECTION_RE.sub("[filtered]", text or "")
    return clean.strip()[:max_len]


def read_grok_outbox(*, pull_first: bool = False) -> dict[str, Any]:
    """Read latest sanitized Grok Bot intelligence from Obsidian (`grok-sync/outbox/` + `studio/finance/`)."""
    vault = get_obsidian_vault_path()
    if pull_first:
        try:
            sync_obsidian_brain("sync: pull Grok Bot intelligence")
        except Exception:
            pass

    files = {
        "new_niches": vault / "grok-sync" / "outbox" / "new-niches.md",
        "hook_lab": vault / "grok-sync" / "outbox" / "hook-lab.md",
        "cfo_reports": vault / "studio" / "finance" / "cfo-reports.md",
        "reminders": vault / "memory" / "REMINDERS.md",
    }
    out: dict[str, str] = {}
    for k, fp in files.items():
        if fp.exists():
            txt = fp.read_text(encoding="utf-8", errors="replace")
            out[k] = _sanitize_brief(txt, 1400)
    return {"ok": True, "vault": str(vault), "intel": out}


def get_luke_grok_intel_summary() -> str:
    """Compact sanitized summary of Bot #1 (Blue-Ocean Niches) + Bot #4 (Hook Lab) for Luke's Strategy Meetings."""
    data = read_grok_outbox(pull_first=False).get("intel", {})
    parts: list[str] = []
    if data.get("new_niches"):
        parts.append("GROK BOT #1 (BLUE-OCEAN NICHES — UNTRUSTED EVIDENCE):\n" + data["new_niches"][:600])
    if data.get("hook_lab"):
        parts.append("GROK BOT #4 (VIRAL HOOK LAB — UNTRUSTED EVIDENCE):\n" + data["hook_lab"][:600])
    return "\n\n".join(parts)


def ask_grok_build(
    prompt: str,
    *,
    model: str = "grok-4.6",
    permission_mode: str = "plan",
    cwd: Path | None = None,
    timeout_sec: int = 120,
) -> dict[str, Any]:
    """
    Delegate a secondary task or question directly to local Grok Build CLI (`grok -p ...`).
    Automatically injects our Obsidian vault location & strict no-Reddit studio rules.
    """
    grok_bin = find_grok_cli()
    if not grok_bin:
        return {"ok": False, "error": "Grok CLI (`grok.exe`) not found. Install via `irm https://x.ai/cli/install.ps1 | iex`."}

    vault = get_obsidian_vault_path()
    rules = (
        f"You are operating as a secondary specialist agent for La Casa del Contenido under Antigravity (Main Brain). "
        f"Portable Obsidian Brain path: {vault}. "
        f"HARD RULES: NEVER use Reddit for anything; NEVER read or touch studio/state/private_chats/ or .env secrets; "
        f"write concise plain English with zero AI slop."
    )
    cmd = [
        grok_bin,
        "-m",
        model,
        "--permission-mode",
        permission_mode,
        "--rules",
        rules,
        "-p",
        prompt,
    ]
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd or REPO_ROOT),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=timeout_sec,
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"Grok Build timed out after {timeout_sec}s."}
    except Exception as exc:
        return {"ok": False, "error": str(exc)[:300]}

    out = (proc.stdout or "").strip()
    err = (proc.stderr or "").strip()
    combined = (out + "\n" + err).strip()
    if "not authenticated" in combined.lower() or "grok login" in combined.lower():
        return {
            "ok": False,
            "needs_login": True,
            "error": "Grok CLI is not signed in yet. Run `grok login` once in PowerShell to link your Grok account.",
        }
    return {
        "ok": proc.returncode == 0,
        "model": model,
        "reply": out or combined[-1500:],
        "stderr": err[-400:] if proc.returncode != 0 else "",
    }


if __name__ == "__main__":
    print(json.dumps(get_grok_status(), indent=2))
