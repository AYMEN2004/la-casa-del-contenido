#!/usr/bin/env python3
"""
Tokyo — Dedicated Skill Scout & Ecosystem Vetting Agent (`skill_scout_agent.py`).

Strict Single-Responsibility (User Mandate):
  - ONLY Tokyo searches `skills.sh` (`npx skills find`), vets candidate skills against our
    Obsidian project context, and installs approved skills (`npx skills add <pkg> -g -y`).
  - The Mastermind (The Professor) NEVER runs `npx skills find` directly — always delegates
    skill discovery to Tokyo!
  - Tokyo NEVER scrapes social videos, NEVER edits Remotion timelines, NEVER posts to social media,
    and NEVER modifies application code.

Powered by:
  - Installed `vercel-labs/skills@find-skills` workflow (`~/.agents/skills/find-skills/SKILL.md`)
  - Persistent read-once Obsidian-onboarded agent session (`tokyo` in `vision_brain.py`)
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

AGENTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(AGENTS_DIR))

from bus import StudioBus  # noqa: E402
from vision_brain import ensure_agent_onboarded, tokyo_vet_skills  # noqa: E402

AGENT_ID = "skill-scout"
CHANNEL_ID = "hq"
ROLE = "skill_scout"
STATION = "skill_lab"
SKILLS_ROOT = Path(os.environ.get("STUDIO_SKILLS_DIR") or (Path.home() / ".agents" / "skills"))
ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
STOPWORDS = {
    "a", "an", "the", "for", "to", "in", "on", "of", "and", "or", "with", "our", "my",
    "we", "need", "want", "find", "skill", "skills", "help", "me", "do", "make", "best",
    "good", "that", "matches", "project", "how", "can", "use", "using", "tool", "agent",
}


def _npx_bin() -> str:
    return "npx.cmd" if os.name == "nt" else "npx"


def list_installed_skills() -> list[dict[str, str]]:
    """Read local installed skills inventory (`name` + 1-line `description`) cheaply from disk."""
    out: list[dict[str, str]] = []
    if not SKILLS_ROOT.exists():
        return out
    for d in sorted(SKILLS_ROOT.iterdir()):
        if not d.is_dir():
            continue
        sm = d / "SKILL.md"
        name = d.name
        desc = ""
        if sm.exists():
            txt = sm.read_text(encoding="utf-8", errors="replace")[:1500]
            m_name = re.search(r"^name:\s*(.+)$", txt, re.MULTILINE)
            if m_name:
                name = m_name.group(1).strip().strip('"').strip("'")
            m_desc = re.search(r"^description:\s*>?-?\s*\n?([\s\S]*?)(?:\n[a-zA-Z_-]+:|\n---)", txt, re.MULTILINE)
            if m_desc:
                desc = " ".join(m_desc.group(1).split())
        out.append({"name": name, "folder": d.name, "description": desc[:220]})
    return out


def derive_search_queries(need: str, explicit_queries: list[str] | None = None) -> list[str]:
    if explicit_queries:
        clean = [q.strip() for q in explicit_queries if q.strip()]
        if clean:
            return clean[:3]

    tokens = [t.lower() for t in re.findall(r"[A-Za-z0-9][A-Za-z0-9+._-]*", need)]
    keywords = [t for t in tokens if t not in STOPWORDS and len(t) > 1]
    queries: list[str] = []
    if len(keywords) >= 2:
        queries.append(" ".join(keywords[:2]))
    if keywords:
        queries.append(keywords[0])
    if len(keywords) >= 3:
        queries.append(" ".join(keywords[1:3]))
    if not queries:
        queries.append(need.strip()[:40] or "automation")
    # Deduplicate preserving order
    seen: set[str] = set()
    uniq: list[str] = []
    for q in queries:
        if q not in seen:
            seen.add(q)
            uniq.append(q)
    return uniq[:3]


def _run_skills_find(query: str) -> list[dict[str, str]]:
    """Run `npx skills find <query>` non-interactively and parse skills.sh results."""
    cmd = [_npx_bin(), "--yes", "skills", "find", query]
    try:
        proc = subprocess.run(
            cmd,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=35,
        )
    except Exception:
        return []

    clean_out = ANSI_RE.sub("", proc.stdout or "")
    lines = [ln.strip() for ln in clean_out.splitlines() if ln.strip()]
    parsed: list[dict[str, str]] = []
    i = 0
    while i < len(lines):
        ln = lines[i]
        # Format: "owner/repo@skill 12.3K installs" or "owner/repo@skill"
        m = re.match(r"^([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+@[A-Za-z0-9_.:-]+)(?:\s+([0-9.,]+[KMB]?\s+installs?))?$", ln, re.IGNORECASE)
        if m:
            pkg = m.group(1)
            installs = (m.group(2) or "unknown").strip()
            url = ""
            if i + 1 < len(lines) and "skills.sh/" in lines[i + 1]:
                um = re.search(r"https?://\S+", lines[i + 1])
                if um:
                    url = um.group(0)
                i += 1
            parsed.append(
                {
                    "package": pkg,
                    "installs": installs,
                    "url": url,
                    "install_cmd": f"npx skills add {pkg} -g -y",
                    "matched_query": query,
                }
            )
        i += 1
    return parsed


def scout_skills(need: str, *, explicit_queries: list[str] | None = None) -> dict[str, Any]:
    """Full Tokyo Skill Scout pipeline: check local skills -> search skills.sh -> vet via onboarded Obsidian session."""
    bus = StudioBus()
    bus.emit(AGENT_ID, CHANNEL_ID, ROLE, STATION, "working", f"Searching skills.sh for '{need[:42]}'...", progress=0.22)
    installed = list_installed_skills()
    queries = derive_search_queries(need, explicit_queries)

    with ThreadPoolExecutor(max_workers=len(queries)) as pool:
        batches = list(pool.map(_run_skills_find, queries))

    candidates: list[dict[str, str]] = []
    seen_pkg: set[str] = set()
    for batch in batches:
        for item in batch:
            pkg = item["package"].lower()
            if pkg not in seen_pkg:
                seen_pkg.add(pkg)
                candidates.append(item)

    bus.emit(
        AGENT_ID,
        CHANNEL_ID,
        ROLE,
        STATION,
        "working",
        f"Vetting {len(candidates)} skills.sh candidates via Obsidian context...",
        progress=0.65,
    )
    try:
        res = tokyo_vet_skills(need, queries, installed, candidates)
        best = res.get("best_pick") or "none"
        bus.emit(
            AGENT_ID,
            CHANNEL_ID,
            ROLE,
            STATION,
            "done",
            f"Best pick: {best} ({len(candidates)} scanned)",
            progress=1.0,
        )
        return res
    except Exception as exc:
        bus.emit(AGENT_ID, CHANNEL_ID, ROLE, STATION, "error", f"Skill scout error: {str(exc)[:140]}")
        return {"ok": False, "agent": "Tokyo (skill-scout)", "error": str(exc)}


def install_approved_skill(package: str) -> dict[str, Any]:
    """Install a user-approved skill globally (`npx skills add <owner/repo@skill> -g -y`)."""
    bus = StudioBus()
    pkg = package.strip()
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:@[A-Za-z0-9_.:-]+)?", pkg):
        return {"ok": False, "error": f"Invalid skill package format: {pkg}"}

    bus.emit(AGENT_ID, CHANNEL_ID, ROLE, STATION, "working", f"Installing approved skill {pkg}...", progress=0.45)
    before = {d.name for d in SKILLS_ROOT.iterdir() if d.is_dir()} if SKILLS_ROOT.exists() else set()
    proc = subprocess.run(
        [_npx_bin(), "--yes", "skills", "add", pkg, "-g", "-y"],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=90,
    )
    after = {d.name for d in SKILLS_ROOT.iterdir() if d.is_dir()} if SKILLS_ROOT.exists() else set()
    added = sorted(after - before)
    out_clean = ANSI_RE.sub("", (proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
    ok = proc.returncode == 0
    bus.emit(
        AGENT_ID,
        CHANNEL_ID,
        ROLE,
        STATION,
        "done" if ok else "error",
        f"Installed {pkg}!" if ok else f"Install failed for {pkg}",
        progress=1.0,
    )
    return {
        "ok": ok,
        "agent": "Tokyo (skill-scout)",
        "package": pkg,
        "newly_installed_folders": added,
        "output_tail": out_clean[-800:],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Tokyo — Dedicated Skill Scout Agent (find-skills + Obsidian context).")
    parser.add_argument("--need", default=None, help="Capability or task you need a skill for")
    parser.add_argument("--query", action="append", default=[], help="Optional explicit search keyword(s) for npx skills find")
    parser.add_argument("--install", default=None, help="Install an explicitly user-approved skill package (owner/repo@skill)")
    parser.add_argument("--list-installed", action="store_true", help="List currently installed local skills")
    parser.add_argument("--check-updates", action="store_true", help="Run `npx skills check` for skill updates")
    parser.add_argument("--onboard", action="store_true", help="Run one-time Obsidian onboarding for Tokyo")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()

    if args.onboard:
        res = ensure_agent_onboarded("tokyo", force=args.force)
    elif args.list_installed:
        res = {"ok": True, "installed_skills": list_installed_skills()}
    elif args.check_updates:
        p = subprocess.run([_npx_bin(), "--yes", "skills", "check"], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=45)
        res = {"ok": p.returncode == 0, "output": ANSI_RE.sub("", (p.stdout or "") + "\n" + (p.stderr or "")).strip()[-1500:]}
    elif args.install:
        res = install_approved_skill(args.install)
    elif args.need:
        res = scout_skills(args.need, explicit_queries=args.query or None)
    else:
        raise SystemExit("Provide --need <text>, --install <pkg>, --onboard, --list-installed, or --check-updates.")

    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res.get("ok", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())
