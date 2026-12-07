#!/usr/bin/env python3
"""
Safe, Idempotent Studio Bootstrap & Update Utility (`studio/scripts/init_studio.py`).

Works identically on a fresh `git clone` AND after any `git pull origin main`:
  - NEVER overwrites existing `studio/.env`, `studio/config/channels.json`, `studio/state/studio.db`,
    Chrome `profiles/`, or customized Obsidian notes!
  - Creates missing local directories (`studio/state`, `studio/downloads`, `studio/output`, `studio/logs`).
  - Seeds `studio/.env` from `.env.example` and `studio/config/channels.json` from `channels.example.json`
    ONLY if they do not exist yet.
  - Generates a local Chrome CDP login launcher (`open-<slug>-login.bat`, ignored by git) if missing.
  - Copies any missing template bibles into a custom Obsidian vault if configured (without overwriting).
  - `--check`: prints a read-only JSON health report (0 tokens / 0 credits / 0 file changes).
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import shutil
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
STUDIO_DIR = SCRIPT_DIR.parent
REPO_ROOT = STUDIO_DIR.parent
AGENTS_DIR = STUDIO_DIR / "agents"
TEMPLATE_VAULT = STUDIO_DIR / "templates" / "obsidian"

sys.path.insert(0, str(AGENTS_DIR))


def _find_chrome() -> str | None:
    candidates = [
        Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Google" / "Chrome" / "Application" / "chrome.exe",
        Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "Google" / "Chrome" / "Application" / "chrome.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Google" / "Chrome" / "Application" / "chrome.exe",
    ]
    for p in candidates:
        if p.exists():
            return str(p)
    return shutil.which("chrome") or shutil.which("google-chrome")


def _slugify(raw: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9_-]+", "", (raw or "").strip().lower())
    return s or "channel1"


def _write_login_bat(path: Path, slug: str, cdp_port: int) -> None:
    content = (
        "@echo off\n"
        "setlocal\n"
        f"title Chrome CDP Profile — {slug} (Port {cdp_port})\n"
        'set "REPO_ROOT=%~dp0"\n'
        'if "%REPO_ROOT:~-1%"=="\\" set "REPO_ROOT=%REPO_ROOT:~0,-1%"\n'
        'set "CHROME=%ProgramFiles%\\Google\\Chrome\\Application\\chrome.exe"\n'
        'if not exist "%CHROME%" set "CHROME=%ProgramFiles(x86)%\\Google\\Chrome\\Application\\chrome.exe"\n'
        'if not exist "%CHROME%" set "CHROME=%LOCALAPPDATA%\\Google\\Chrome\\Application\\chrome.exe"\n'
        'if not exist "%CHROME%" (\n'
        '  echo ERROR: Google Chrome not found in standard locations.\n'
        "  pause\n"
        "  exit /b 1\n"
        ")\n"
        f'start "" "%CHROME%" --remote-debugging-port={cdp_port} --user-data-dir="%REPO_ROOT%\\profiles\\{slug}" --no-first-run --no-default-browser-check "https://studio.youtube.com" "https://www.tiktok.com" "https://www.instagram.com"\n'
    )
    path.write_text(content, encoding="utf-8")


def _seed_vault_if_custom(vault_path: Path) -> list[str]:
    copied: list[str] = []
    if not TEMPLATE_VAULT.exists():
        return copied
    try:
        if vault_path.resolve() == TEMPLATE_VAULT.resolve():
            return copied
    except Exception:
        pass
    vault_path.mkdir(parents=True, exist_ok=True)
    for src in TEMPLATE_VAULT.rglob("*.md"):
        rel = src.relative_to(TEMPLATE_VAULT)
        dst = vault_path / rel
        if rel.name == "USER-PROFILE.example.md":
            dst = vault_path / "memory" / "USER-PROFILE.md"
        if not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            copied.append(str(dst))
    return copied


def run_check() -> dict[str, Any]:
    required_pkgs = ["fastapi", "uvicorn", "pydantic", "playwright", "yt_dlp", "PIL", "requests"]
    missing_pkgs = [p for p in required_pkgs if importlib.util.find_spec(p) is None]

    backend: str | None = None
    backend_err: str | None = None
    try:
        import vision_brain  # noqa: E402
        backend = vision_brain.detect_backend()
    except Exception as exc:
        backend_err = str(exc)

    config_path = STUDIO_DIR / "config" / "channels.json"
    env_path = STUDIO_DIR / "env" if False else STUDIO_DIR / ".env"
    hq_dist = STUDIO_DIR / "hq-web" / "dist" / "index.html"
    remotion_nm = STUDIO_DIR / "remotion-engine" / "node_modules"

    report = {
        "ok": False,
        "repo_root": str(REPO_ROOT),
        "python": sys.executable,
        "python_version": sys.version.split()[0],
        "missing_python_packages": missing_pkgs,
        "tools": {
            "git": shutil.which("git"),
            "node": shutil.which("node"),
            "npm": shutil.which("npm") or shutil.which("npm.cmd"),
            "ffmpeg": shutil.which("ffmpeg"),
            "ffprobe": shutil.which("ffprobe"),
            "chrome": _find_chrome(),
        },
        "ai_backend": {
            "active": backend,
            "error": backend_err,
            "detected_clis": {
                "agy": bool(shutil.which("agy")),
                "claude": bool(shutil.which("claude")),
                "codex": bool(shutil.which("codex")),
            },
        },
        "files": {
            "channels_json_exists": config_path.exists(),
            "studio_env_exists": env_path.exists(),
            "hq_web_built": hq_dist.exists(),
            "remotion_deps_installed": remotion_nm.exists(),
            "template_vault_exists": TEMPLATE_VAULT.exists(),
        },
    }
    report["ok"] = (
        not missing_pkgs
        and bool(report["tools"]["node"])
        and bool(report["tools"]["ffmpeg"])
        and bool(report["tools"]["ffprobe"])
        and bool(report["tools"]["chrome"])
        and bool(backend)
        and config_path.exists()
        and hq_dist.exists()
        and remotion_nm.exists()
    )
    return report


def run_init(args: argparse.Namespace) -> dict[str, Any]:
    actions: list[str] = []

    # 1. Ensure local runtime directories exist
    for rel in ("studio/state", "studio/downloads", "studio/downloads/hooks", "studio/output", "studio/logs", "profiles"):
        d = REPO_ROOT / rel
        if not d.exists():
            d.mkdir(parents=True, exist_ok=True)
            actions.append(f"created_dir:{rel}")

    # 2. Seed studio/.env ONLY if missing (never overwrite secrets!)
    env_example = STUDIO_DIR / ".env.example"
    env_file = STUDIO_DIR / ".env"
    if not env_file.exists() and env_example.exists():
        shutil.copy2(env_example, env_file)
        actions.append("created:studio/.env (from .env.example)")
    else:
        actions.append("kept_existing:studio/.env")

    # 3. Seed studio/config/channels.json ONLY if missing (never overwrite owner channels!)
    cfg_example = STUDIO_DIR / "config" / "channels.example.json"
    cfg_file = STUDIO_DIR / "config" / "channels.json"
    if not cfg_file.exists() and cfg_example.exists():
        cfg = json.loads(cfg_example.read_text(encoding="utf-8"))
        if args.vault:
            cfg["obsidian_vault"] = str(Path(args.vault).expanduser().resolve())
        ch = cfg["channels"][0]
        slug = _slugify(args.slug) if args.slug else ch["slug"]
        ch["slug"] = slug
        ch["chrome_profile_dir"] = f"profiles/{slug}"
        ch["desktop_launcher"] = f"open-{slug}-login.bat"
        if args.name:
            ch["display_name"] = args.name.strip()
        if args.handle:
            handle = args.handle.strip()
            if not handle.startswith("@"):
                handle = f"@{handle}"
            ch["handle"] = handle
            ch["remotion"]["watermark"] = handle
        if args.niche:
            ch["niche"] = args.niche.strip()
        cfg_file.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        actions.append(f"created:studio/config/channels.json (slug={slug})")
    else:
        actions.append("kept_existing:studio/config/channels.json")

    # 4. Ensure channel Chrome profile dir + local login launcher exist (without overwriting)
    if cfg_file.exists():
        cfg = json.loads(cfg_file.read_text(encoding="utf-8"))
        for ch in cfg.get("channels", []):
            slug = ch.get("slug") or "channel1"
            cdp_port = int(ch.get("cdp_port") or 9231)
            prof_raw = ch.get("chrome_profile_dir") or f"profiles/{slug}"
            prof_dir = Path(prof_raw)
            if not prof_dir.is_absolute():
                prof_dir = REPO_ROOT / prof_dir
            prof_dir.mkdir(parents=True, exist_ok=True)

            launcher_raw = ch.get("desktop_launcher") or f"open-{slug}-login.bat"
            launcher_path = Path(launcher_raw)
            if not launcher_path.is_absolute():
                launcher_path = REPO_ROOT / launcher_path
            if not launcher_path.exists():
                _write_login_bat(launcher_path, slug, cdp_port)
                actions.append(f"created:{launcher_path.name}")

        # 5. Seed custom Obsidian vault with any missing template bibles (never overwrites!)
        vault_raw = args.vault or cfg.get("obsidian_vault")
        if vault_raw:
            vp = Path(vault_raw).expanduser()
            if not vp.is_absolute():
                vp = REPO_ROOT / vp
            copied = _seed_vault_if_custom(vp)
            if copied:
                actions.append(f"seeded_vault_files:{len(copied)}")

    return {"ok": True, "actions": actions, "health": run_check()}


def main() -> int:
    parser = argparse.ArgumentParser(description="Safe bootstrap, health check & post-pull update helper for La Casa del Contenido.")
    parser.add_argument("--check", action="store_true", help="Read-only health check (no files modified)")
    parser.add_argument("--update", action="store_true", help="Safe post-git-pull refresh (preserves all local configs & secrets)")
    parser.add_argument("--slug", default=None, help="Initial channel slug when creating channels.json (e.g. mycats)")
    parser.add_argument("--name", default=None, help="Initial channel display name (e.g. 'Daily Cat Moments')")
    parser.add_argument("--handle", default=None, help="Initial channel handle / watermark (e.g. '@DailyCatMoments')")
    parser.add_argument("--niche", default=None, help="Initial channel niche description")
    parser.add_argument("--vault", default=None, help="Optional custom Obsidian vault folder path")
    args = parser.parse_args()

    res = run_check() if args.check else run_init(args)
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
