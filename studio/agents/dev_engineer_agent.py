#!/usr/bin/env python3
"""
Palermo — Chief Systems Engineer & Harness² Self-Improvement Agent (`dev_engineer_agent.py`).

Safe Two-Stage Autonomous Engineering Architecture (Security-Locks-in-Code):
  1. **Evidence-Only R&D Audit (`run_rd_audit`):**
       - Reads ONLY structured studio telemetry (SQLite job/upload counts & statuses, scheduler
         run history, sanitized tail of `studio/logs/*.log`, installed skills count, repo file list)
         + Obsidian owner context (`USER-PROFILE.md`, `DECISIONS.md`).
       - NEVER reads `studio/.env`, `channels.json` secrets, `private_chats/*`, `profiles/`,
         or raw scraped TikTok/Instagram captions (zero prompt-injection surface!).
       - Follows Google Research **Harness²**: outputs `KEEP_BASE` when no genuine improvement
         is justified, or 1–3 concrete, ranked Upgrade Proposals saved to `studio/state/rd_proposals.json`.
  2. **Sandboxed Git Worktree Prototyping (`prototype_proposal`):**
       - Triggered ONLY when the owner explicitly approves a proposal!
       - Spins up an isolated `git worktree` on branch `dev/<proposal_id>` under
         `studio/state/worktrees/<proposal_id>` so the LIVE studio on `main` is 100% untouched!
       - Runs a hard post-edit **Forbidden-Path Security Guard** + automated verification
         (`py_compile` for all changed `.py` files + `tsc --noEmit` / `vite build` if frontend changed).
  3. **Human-Gated Merge & 1-Click Rollback (`merge_proposal` / `rollback_proposal` / `discard_proposal`):**
       - Nothing EVER merges to `main` automatically — ONLY when the owner clicks `MERGE TO MAIN`!
       - Records `merge_commit` for clean 1-click `git revert --no-edit` rollback anytime.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

AGENTS_DIR = Path(__file__).resolve().parent
STUDIO_DIR = AGENTS_DIR.parent
REPO_ROOT = STUDIO_DIR.parent
STATE_DIR = STUDIO_DIR / "state"
LOGS_DIR = STUDIO_DIR / "logs"
PROPOSALS_PATH = STATE_DIR / "rd_proposals.json"
ECOSYSTEM_LAST_PATH = STATE_DIR / "rd_last_ecosystem.json"
WORKTREES_DIR = STATE_DIR / "worktrees"
SKILLS_ROOT = Path(os.environ.get("STUDIO_SKILLS_DIR") or (Path.home() / ".agents" / "skills"))
ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
STOPWORDS = {
    "a", "an", "the", "for", "to", "in", "on", "of", "and", "or", "with", "our", "my",
    "we", "need", "want", "find", "skill", "skills", "help", "me", "do", "make", "best",
    "good", "that", "matches", "project", "how", "can", "use", "using", "tool", "agent",
}

AGENT_ID = "systems-engineer"
CHANNEL_ID = "hq"
ROLE = "systems_engineer"
STATION = "rd_lab"

FORBIDDEN_PATH_PATTERNS = (
    re.compile(r"(^|/)\.env($|\.(?!example$))", re.I),
    re.compile(r"channels\.json$", re.I),
    re.compile(r"private_chats/", re.I),
    re.compile(r"(^|/)profiles/", re.I),
    re.compile(r"(^|/)\.git/", re.I),
    re.compile(r"open-.*-login\.bat$", re.I),
)

sys.path.insert(0, str(AGENTS_DIR))
from bus import StudioBus  # noqa: E402
from vision_brain import DEFAULT_VISION_MODEL, detect_backend, palermo_rd_audit, palermo_vet_ecosystem  # noqa: E402

_RD_LOCK = threading.Lock()


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _atomic_write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def load_rd_store() -> dict[str, Any]:
    default = {
        "last_audit_at": None,
        "last_verdict": None,
        "last_summary": "",
        "proposals": [],
    }
    if PROPOSALS_PATH.exists():
        try:
            saved = json.loads(PROPOSALS_PATH.read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                default.update(saved)
        except Exception:
            pass
    return default


def save_rd_store(store: dict[str, Any]) -> None:
    _atomic_write_json(PROPOSALS_PATH, store)


def _slug_id(title: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (title or "upgrade").lower()).strip("-")[:28]
    stamp = datetime.now().strftime("%m%d-%H%M%S")
    return f"rd-{stamp}-{slug or 'idea'}"


def _emit(status: str, message: str, progress: float = 0.0) -> None:
    try:
        StudioBus().emit(AGENT_ID, CHANNEL_ID, ROLE, STATION, status, message, progress=progress)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# 1. Safe Structured Telemetry Collector (Zero Secrets / Zero Scraped Captions!)
# ---------------------------------------------------------------------------

def collect_safe_telemetry() -> dict[str, Any]:
    """Gather ONLY safe, structured studio metrics & operational logs for Palermo's Harness² audit."""
    bus = StudioBus()
    snap = bus.get_snapshot()

    recent_jobs = [
        {
            "job_id": j.get("job_id"),
            "status": j.get("status"),
            "stage": j.get("current_stage"),
            "paused_reason": (j.get("paused_reason") or "")[:120],
            "created_at": j.get("created_at"),
        }
        for j in (snap.get("recent_jobs") or [])[:12]
    ]
    recent_uploads = [
        {
            "platform": u.get("platform"),
            "status": u.get("status"),
            "mode": u.get("mode"),
            "error": (u.get("error") or "")[:120],
        }
        for u in (snap.get("recent_uploads") or [])[:12]
    ]

    # Scheduler summary (no secrets)
    sched_info: dict[str, Any] = {}
    sched_state_fp = STATE_DIR / "scheduler_state.json"
    if sched_state_fp.exists():
        try:
            ss = json.loads(sched_state_fp.read_text(encoding="utf-8"))
            sched_info = {
                "completed_dates": ss.get("completed_date_by_channel", {}),
                "retries": ss.get("retries_by_day_channel", {}),
                "recent_runs": [
                    {
                        "date": r.get("date"),
                        "mode": r.get("mode"),
                        "ok": r.get("ok"),
                        "elapsed_sec": r.get("elapsed_sec"),
                        "error": str(r.get("error") or "")[:140],
                    }
                    for r in (ss.get("recent_runs") or [])[:5]
                ],
            }
        except Exception:
            pass

    # Recent scheduler log tail (strictly sanitized, no tokens)
    log_tail: list[str] = []
    if LOGS_DIR.exists():
        sched_logs = sorted(LOGS_DIR.glob("scheduler-*.log"), reverse=True)
        if sched_logs:
            lines = sched_logs[0].read_text(encoding="utf-8", errors="replace").splitlines()[-20:]
            token_re = re.compile(r"(?<!\d)\d{8,12}:[A-Za-z0-9_-]{30,}")
            log_tail = [token_re.sub("<REDACTED>", ln[:180]) for ln in lines]

    # Tracked codebase map (file paths only — helps Palermo target exact real modules!)
    tracked_files: list[str] = []
    try:
        out = subprocess.check_output(
            ["git", "ls-files"],
            cwd=str(REPO_ROOT),
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=8,
        )
        tracked_files = [ln.strip() for ln in out.splitlines() if ln.strip()][:90]
    except Exception:
        pass

    installed_names = [s["name"] for s in list_installed_skills()]

    return {
        "captured_at": _utc_now(),
        "used_clips_count": snap.get("used_clips_count", 0),
        "installed_skills_count": len(installed_names),
        "installed_skills": installed_names[:45],
        "recent_jobs": recent_jobs,
        "recent_uploads": recent_uploads,
        "scheduler": sched_info,
        "recent_scheduler_log": log_tail,
        "tracked_repo_files": tracked_files,
    }


# ---------------------------------------------------------------------------
# 1B. On-Demand Ecosystem Lookup (`skills.sh` + GitHub Repos — Never Bloat!)
# ---------------------------------------------------------------------------

def _npx_bin() -> str:
    return "npx.cmd" if os.name == "nt" else "npx"


def list_installed_skills() -> list[dict[str, str]]:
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
        out.append({"name": name, "folder": d.name, "description": desc[:200]})
    return out


def _derive_queries(need: str) -> list[str]:
    tokens = [t.lower() for t in re.findall(r"[A-Za-z0-9][A-Za-z0-9+._-]*", need)]
    kws = [t for t in tokens if t not in STOPWORDS and len(t) > 1]
    queries: list[str] = []
    if len(kws) >= 2:
        queries.append(" ".join(kws[:2]))
    if kws:
        queries.append(kws[0])
    if len(kws) >= 3:
        queries.append(" ".join(kws[1:3]))
    if not queries:
        queries.append(need.strip()[:40] or "video automation")
    seen: set[str] = set()
    return [q for q in queries if not (q in seen or seen.add(q))][:3]


def _search_skills_sh(query: str) -> list[dict[str, str]]:
    try:
        proc = subprocess.run(
            [_npx_bin(), "--yes", "skills", "find", query],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=30,
        )
    except Exception:
        return []
    clean = ANSI_RE.sub("", proc.stdout or "")
    lines = [ln.strip() for ln in clean.splitlines() if ln.strip()]
    out: list[dict[str, str]] = []
    i = 0
    while i < len(lines):
        m = re.match(r"^([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+@[A-Za-z0-9_.:-]+)(?:\s+([0-9.,]+[KMB]?\s+installs?))?$", lines[i], re.I)
        if m:
            pkg = m.group(1)
            installs = (m.group(2) or "unknown").strip()
            url = ""
            if i + 1 < len(lines) and "skills.sh/" in lines[i + 1]:
                um = re.search(r"https?://\S+", lines[i + 1])
                if um:
                    url = um.group(0)
                i += 1
            out.append({"package": pkg, "installs": installs, "url": url, "install_cmd": f"npx skills add {pkg} -g -y"})
        i += 1
    return out


def _search_github_repos(query: str) -> list[dict[str, Any]]:
    """Lightweight read-only GitHub public repo search (no API key needed, strictly untrusted metadata)."""
    q = urllib.parse.quote(f"{query} archived:false")
    url = f"https://api.github.com/search/repositories?q={q}&sort=stars&order=desc&per_page=6"
    req = urllib.request.Request(
        url,
        headers={"Accept": "application/vnd.github+json", "User-Agent": "LaCasaDelContenido-RD/1.0"},
    )
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
    except Exception:
        return []
    out: list[dict[str, Any]] = []
    for item in (data.get("items") or [])[:6]:
        out.append(
            {
                "repo": str(item.get("full_name") or ""),
                "stars": int(item.get("stargazers_count") or 0),
                "language": str(item.get("language") or ""),
                "description": str(item.get("description") or "")[:180],
                "url": str(item.get("html_url") or ""),
                "updated_at": str(item.get("updated_at") or "")[:10],
            }
        )
    return out


def search_ecosystem(need: str) -> dict[str, Any]:
    """On-demand vetted lookup across local skills, `skills.sh`, and GitHub public repos."""
    clean_need = (need or "").strip()
    if not clean_need:
        raise ValueError("Describe what capability or tool you want Palermo to check.")
    with _RD_LOCK:
        _emit("working", f"Searching skills.sh & GitHub for '{clean_need[:38]}'...", progress=0.3)
        installed = list_installed_skills()
        queries = _derive_queries(clean_need)

        with ThreadPoolExecutor(max_workers=4) as pool:
            sh_futs = [pool.submit(_search_skills_sh, q) for q in queries[:2]]
            gh_fut = pool.submit(_search_github_repos, queries[0])
            sh_cands: list[dict[str, str]] = []
            seen_pkg: set[str] = set()
            for f in sh_futs:
                for item in f.result():
                    k = item["package"].lower()
                    if k not in seen_pkg:
                        seen_pkg.add(k)
                        sh_cands.append(item)
            gh_cands = gh_fut.result()

        _emit("working", f"Vetting {len(sh_cands)} skills.sh + {len(gh_cands)} GitHub results...", progress=0.7)
        try:
            res = palermo_vet_ecosystem(clean_need, queries, installed, sh_cands, gh_cands)
            _atomic_write_json(ECOSYSTEM_LAST_PATH, res)
            _emit("done", f"Ecosystem check done — pick: {res.get('best_pick') or 'KEEP_BASE'}", progress=1.0)
            return res
        except Exception as exc:
            _emit("error", f"Ecosystem lookup error: {str(exc)[:140]}")
            return {"ok": False, "error": str(exc)[:300]}


def install_vetted_skill(package: str) -> dict[str, Any]:
    pkg = (package or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:@[A-Za-z0-9_.:-]+)?", pkg):
        return {"ok": False, "error": f"Invalid skill package format: {pkg}"}
    with _RD_LOCK:
        _emit("working", f"Installing vetted skill {pkg}...", progress=0.5)
        proc = subprocess.run(
            [_npx_bin(), "--yes", "skills", "add", pkg, "-g", "-y"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=90,
        )
        ok = proc.returncode == 0
        out = ANSI_RE.sub("", (proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
        _emit("done" if ok else "error", f"Installed {pkg}!" if ok else f"Install failed for {pkg}", progress=1.0)
        return {"ok": ok, "package": pkg, "output_tail": out[-600:], "installed": list_installed_skills()}


# ---------------------------------------------------------------------------
# 2. Evidence-Only R&D Audit & Manual Proposal Creation
# ---------------------------------------------------------------------------

def run_rd_audit(focus: str | None = None) -> dict[str, Any]:
    with _RD_LOCK:
        _emit("working", "Auditing studio telemetry & logs (Harness²)...", progress=0.25)
        try:
            telemetry = collect_safe_telemetry()
            store = load_rd_store()
            existing_titles = [p.get("title", "") for p in store.get("proposals", [])]

            _emit("working", "Evaluating evidence against owner profile (KEEP_BASE vs PROPOSE)...", progress=0.6)
            res = palermo_rd_audit(telemetry, focus=focus, existing_titles=existing_titles)

            added: list[dict[str, Any]] = []
            if res.get("verdict") == "PROPOSE":
                for raw in (res.get("proposals") or [])[:3]:
                    title = str(raw.get("title") or "").strip()[:110]
                    if not title or title.lower() in {t.lower() for t in existing_titles}:
                        continue
                    pid = _slug_id(title)
                    prop = {
                        "id": pid,
                        "title": title,
                        "plain_problem": str(raw.get("plain_problem") or raw.get("evidence") or "").strip()[:260],
                        "plain_fix": str(raw.get("plain_fix") or raw.get("why_it_fits_owner") or "").strip()[:260],
                        "source": "meeting" if (focus and "meeting" in focus.lower()) else "rd_audit",
                        "category": str(raw.get("category") or "workflow"),
                        "impact": str(raw.get("impact") or "medium"),
                        "effort": str(raw.get("effort") or "small"),
                        "evidence": str(raw.get("evidence") or "")[:400],
                        "why_it_fits_owner": str(raw.get("why_it_fits_owner") or "")[:360],
                        "target_files": [str(f) for f in (raw.get("target_files") or [])[:8]],
                        "implementation_plan": str(raw.get("implementation_plan") or "")[:1000],
                        "verification_steps": [str(v) for v in (raw.get("verification_steps") or [])[:5]],
                        "status": "proposed",  # proposed | building | prototype_ready | merged | discarded | failed
                        "branch": None,
                        "worktree": None,
                        "diff_stat": None,
                        "changed_files": [],
                        "verify_report": None,
                        "merge_commit": None,
                        "created_at": _utc_now(),
                        "updated_at": _utc_now(),
                    }
                    store["proposals"].insert(0, prop)
                    added.append(prop)
                    existing_titles.append(title)

            store["proposals"] = store["proposals"][:30]
            store["last_audit_at"] = _utc_now()
            store["last_verdict"] = res.get("verdict")
            store["last_summary"] = res.get("summary") or ""
            save_rd_store(store)

            done_msg = (
                f"Harness² audit: KEEP_BASE (studio healthy, 0 changes needed)"
                if res.get("verdict") == "KEEP_BASE"
                else f"Harness² audit: {len(added)} new upgrade proposal(s) queued for your approval"
            )
            _emit("done", done_msg, progress=1.0)
            return {
                "ok": True,
                "verdict": res.get("verdict"),
                "summary": res.get("summary"),
                "added": added,
                "store": store,
            }
        except Exception as exc:
            _emit("error", f"R&D audit error: {str(exc)[:140]}")
            return {"ok": False, "error": str(exc)[:300]}


def queue_custom_proposal(
    title: str,
    goal: str,
    *,
    source: str = "owner",
    category: str = "workflow",
    target_files: list[str] | None = None,
) -> dict[str, Any]:
    clean_title = (title or "").strip()[:110]
    clean_goal = (goal or "").strip()[:1200]
    if not clean_title or not clean_goal:
        raise ValueError("Both title and goal are required.")
    with _RD_LOCK:
        store = load_rd_store()
        pid = _slug_id(clean_title)
        prop = {
            "id": pid,
            "title": clean_title,
            "plain_problem": "Requested by you for Palermo to build.",
            "plain_fix": clean_goal[:260],
            "source": source,
            "category": category,
            "impact": "high",
            "effort": "medium",
            "evidence": f"Requested directly by {source}",
            "why_it_fits_owner": clean_goal[:320],
            "target_files": target_files or [],
            "implementation_plan": clean_goal,
            "verification_steps": ["py_compile modified Python files", "tsc && vite build if frontend changed"],
            "status": "proposed",
            "branch": None,
            "worktree": None,
            "diff_stat": None,
            "changed_files": [],
            "verify_report": None,
            "merge_commit": None,
            "created_at": _utc_now(),
            "updated_at": _utc_now(),
        }
        store["proposals"].insert(0, prop)
        store["proposals"] = store["proposals"][:30]
        save_rd_store(store)
        _emit("idle", f"Queued proposal '{clean_title}' for approval", progress=1.0)
        return {"ok": True, "proposal": prop, "store": store}


# ---------------------------------------------------------------------------
# 3. Sandboxed Git Worktree Builder (NEVER Touches Live Studio on `main`!)
# ---------------------------------------------------------------------------

def _is_forbidden_path(rel_path: str) -> bool:
    norm = re.sub(r"^(\./)+", "", rel_path.replace("\\", "/"))
    return any(rx.search(norm) for rx in FORBIDDEN_PATH_PATTERNS)


def _cleanup_worktree(wt_path: Path | None, branch: str | None) -> None:
    if wt_path and wt_path.exists():
        subprocess.run(
            ["git", "worktree", "remove", "--force", str(wt_path)],
            cwd=str(REPO_ROOT),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=20,
        )
        shutil.rmtree(wt_path, ignore_errors=True)
    subprocess.run(
        ["git", "worktree", "prune"],
        cwd=str(REPO_ROOT),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=10,
    )
    if branch:
        subprocess.run(
            ["git", "branch", "-D", branch],
            cwd=str(REPO_ROOT),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=10,
        )


def _run_sandbox_coding_cli(wt_path: Path, prompt: str, timeout_sec: int = 240) -> tuple[bool, str]:
    """Execute Palermo's implementation strictly inside the isolated worktree directory."""
    backend = detect_backend()
    if backend == "agy":
        bin_path = shutil.which("agy")
        if not bin_path:
            return False, "`agy` CLI not found"
        cmd = [
            bin_path,
            "--model",
            DEFAULT_VISION_MODEL,
            "--mode",
            "accept-edits",
            "--disable-slash-commands",
            "--print-timeout",
            f"{timeout_sec}s",
            "--print",
            prompt,
        ]
    elif backend == "claude":
        bin_path = shutil.which("claude")
        if not bin_path:
            return False, "`claude` CLI not found"
        cmd = [
            bin_path,
            "-p",
            prompt,
            "--allowedTools",
            "Read,Edit,Write,Glob,Grep",
        ]
    elif backend == "codex":
        bin_path = shutil.which("codex")
        if not bin_path:
            return False, "`codex` CLI not found"
        cmd = [
            bin_path,
            "exec",
            "--sandbox",
            "workspace-write",
            prompt,
        ]
    else:
        return False, f"Sandbox auto-prototyping requires a coding CLI (`agy`, `claude`, or `codex`); active backend is `{backend}`."

    proc = subprocess.run(
        cmd,
        cwd=str(wt_path),
        capture_output=True,
        text=True,
        timeout=timeout_sec + 30,
    )
    out = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
    return proc.returncode == 0, out[-1200:]


def _verify_worktree(wt_path: Path, changed_files: list[str]) -> dict[str, Any]:
    """Run automated syntax, security, and frontend build checks inside the sandbox worktree."""
    forbidden = [f for f in changed_files if _is_forbidden_path(f)]
    if forbidden:
        return {"ok": False, "error": f"SECURITY BLOCK: Forbidden path(s) modified: {forbidden}", "checks": []}

    checks: list[dict[str, Any]] = []
    # 1. Python syntax verification on every touched .py file
    py_files = [wt_path / f for f in changed_files if f.endswith(".py") and (wt_path / f).exists()]
    if py_files:
        cmd = [sys.executable, "-m", "py_compile", *[str(p) for p in py_files]]
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        checks.append({"name": f"py_compile ({len(py_files)} files)", "ok": p.returncode == 0, "detail": (p.stderr or "OK")[:300]})

    # 2. Frontend TypeScript check if any hq-web source file changed
    web_touched = any(f.replace("\\", "/").startswith("studio/hq-web/") for f in changed_files)
    if web_touched:
        live_nm = STUDIO_DIR / "hq-web" / "node_modules"
        wt_web = wt_path / "studio" / "hq-web"
        wt_nm = wt_web / "node_modules"
        created_junction = False
        try:
            if live_nm.exists() and not wt_nm.exists() and os.name == "nt":
                subprocess.run(["cmd", "/c", "mklink", "/J", str(wt_nm), str(live_nm)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
                created_junction = wt_nm.exists()
            npm_bin = "npm.cmd" if os.name == "nt" else "npm"
            p = subprocess.run([npm_bin, "run", "build"], cwd=str(wt_web), capture_output=True, text=True, timeout=90)
            checks.append({"name": "hq-web tsc && vite build", "ok": p.returncode == 0, "detail": (p.stderr or p.stdout)[-300:]})
        finally:
            if created_junction and wt_nm.exists():
                subprocess.run(["cmd", "/c", "rmdir", str(wt_nm)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)

    # 3. Safe Isolated Sandbox Experiment Runner (`studio/experiments/**/benchmark*.py` or `run_experiment.py`)
    exp_scripts = [
        wt_path / f
        for f in changed_files
        if f.replace("\\", "/").startswith("studio/experiments/")
        and f.endswith(".py")
        and (Path(f).name.startswith("benchmark") or Path(f).name == "run_experiment.py")
        and (wt_path / f).exists()
    ]
    experiment_report = ""
    if exp_scripts and all(c["ok"] for c in checks):
        script = exp_scripts[0]
        _emit("working", f"Running sandbox experiment '{script.name}' (isolated from live studio)...", progress=0.86)
        env = os.environ.copy()
        env["STUDIO_LIVE_REMOTION_DIR"] = str(STUDIO_DIR / "remotion-engine")
        env["STUDIO_LIVE_OUTPUT_DIR"] = str(STUDIO_DIR / "output")
        env["PYTHONIOENCODING"] = "utf-8"
        try:
            ep = subprocess.run(
                [sys.executable, str(script)],
                cwd=str(script.parent),
                env=env,
                capture_output=True,
                text=True,
                timeout=360,
            )
            exp_out = ((ep.stdout or "") + "\n" + (ep.stderr or "")).strip()
            checks.append(
                {
                    "name": f"experiment: {script.name}",
                    "ok": ep.returncode == 0,
                    "detail": exp_out[-600:] if exp_out else f"exit={ep.returncode}",
                }
            )
            # Capture generated markdown scorecard/report from the experiment folder if written!
            for rname in ("REPORT.md", "README.md", "scorecard.md"):
                rf = script.parent / rname
                if rf.exists():
                    experiment_report = rf.read_text(encoding="utf-8", errors="replace").strip()
                    break
            if not experiment_report and exp_out:
                experiment_report = exp_out[-3500:]
            if experiment_report:
                LOGS_DIR.mkdir(parents=True, exist_ok=True)
                (LOGS_DIR / f"rd-experiment-{wt_path.name}.md").write_text(experiment_report, encoding="utf-8")
        except subprocess.TimeoutExpired:
            checks.append({"name": f"experiment: {script.name}", "ok": False, "detail": "Experiment timed out after 360s"})
        except Exception as exc:
            checks.append({"name": f"experiment: {script.name}", "ok": False, "detail": str(exc)[:300]})
        finally:
            # Remove heavy temp folders (node_modules, .mp4 outputs) inside sandbox experiment before git commit
            for heavy in ("node_modules", "out", "tmp", "dist", ".hyperframes"):
                hp = script.parent / heavy
                if hp.exists() and hp.is_dir():
                    shutil.rmtree(hp, ignore_errors=True)
            for mp4 in script.parent.rglob("*.mp4"):
                mp4.unlink(missing_ok=True)

    all_ok = all(c["ok"] for c in checks) if checks else bool(changed_files)
    result: dict[str, Any] = {"ok": all_ok, "checks": checks}
    if experiment_report:
        result["experiment_report"] = experiment_report[:5000]
        result["report_file"] = str(LOGS_DIR / f"rd-experiment-{wt_path.name}.md")
    return result


def prototype_proposal(proposal_id: str) -> dict[str, Any]:
    """Build an owner-approved proposal strictly inside an isolated Git worktree branch `dev/<id>`."""
    with _RD_LOCK:
        store = load_rd_store()
        prop = next((p for p in store.get("proposals", []) if p.get("id") == proposal_id), None)
        if not prop:
            raise ValueError(f"Proposal not found: {proposal_id}")

        branch = f"dev/{proposal_id}"
        wt_path = WORKTREES_DIR / proposal_id
        _cleanup_worktree(wt_path, branch)
        WORKTREES_DIR.mkdir(parents=True, exist_ok=True)

        prop["status"] = "building"
        prop["updated_at"] = _utc_now()
        save_rd_store(store)

        _emit("working", f"Spinning up isolated sandbox branch {branch}...", progress=0.15)
        wt_proc = subprocess.run(
            ["git", "worktree", "add", "-b", branch, str(wt_path), "HEAD"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=30,
        )
        if wt_proc.returncode != 0:
            prop["status"] = "failed"
            prop["verify_report"] = {"ok": False, "error": (wt_proc.stderr or wt_proc.stdout)[:300]}
            save_rd_store(store)
            _emit("error", f"Worktree creation failed for {proposal_id}")
            return {"ok": False, "error": prop["verify_report"]["error"], "store": store}

        try:
            _emit("working", f"Prototyping '{prop['title'][:45]}' in sandbox...", progress=0.45)
            build_prompt = (
                f"You are Palermo (Systems Engineer) working strictly inside an ISOLATED GIT SANDBOX WORKTREE at: {wt_path}\n"
                f"Implement ONLY this approved upgrade cleanly and minimally:\n"
                f"- Title: {prop['title']}\n"
                f"- Category: {prop['category']}\n"
                f"- Plan: {prop['implementation_plan']}\n"
                f"- Suggested files: {json.dumps(prop.get('target_files') or [])}\n\n"
                "HARD SECURITY & HEADLESS EXECUTION RULES:\n"
                "- Use ONLY file-reading and file-editing tools (`read_file`, `edit_file`, `write_file`).\n"
                "- DO NOT run ANY terminal/shell commands (`run_command`, `python`, `git`, `npm`, etc.) — headless mode denies shell commands, and our automated verification harness will run `py_compile`, `tsc && vite build`, any `studio/experiments/**/benchmark*.py` experiment script (with `STUDIO_LIVE_REMOTION_DIR` env var pointing read-only to existing Remotion engine + node_modules), `git diff`, and `git commit` immediately after you finish editing!\n"
                "- Edit ONLY files inside this worktree directory.\n"
                "- NEVER touch `.env`, `channels.json`, `private_chats/`, `profiles/`, or run `git push`.\n"
                "- Keep changes surgical, portable (zero hardcoded user paths), and preserve existing functionality.\n"
                "- When your edits are complete, briefly summarize the exact edits you made.\n"
            )
            ok_cli, cli_out = _run_sandbox_coding_cli(wt_path, build_prompt, timeout_sec=240)

            st_out = subprocess.check_output(["git", "status", "--porcelain", "-uall"], cwd=str(wt_path), text=True, timeout=15)
            changed_files = [ln[3:].strip().split(" -> ")[-1] for ln in st_out.splitlines() if len(ln) > 3]

            _emit("working", f"Verifying {len(changed_files)} changed file(s) in sandbox...", progress=0.8)
            verify = _verify_worktree(wt_path, changed_files)
            diff_stat = subprocess.check_output(["git", "diff", "--stat"], cwd=str(wt_path), text=True, timeout=15).strip()

            if not ok_cli or not changed_files or not verify["ok"]:
                prop["status"] = "failed"
                prop["branch"] = branch
                prop["worktree"] = str(wt_path)
                prop["changed_files"] = changed_files
                prop["diff_stat"] = diff_stat or "(no tracked diff)"
                err_msg = verify.get("error") or (
                    "No files were modified in the sandbox." if not changed_files else "Automated verification checks failed."
                )
                if cli_out and "permission" in cli_out.lower():
                    err_msg = cli_out[-260:]
                prop["verify_report"] = {**verify, "error": err_msg, "cli_ok": ok_cli, "cli_tail": cli_out[-400:]}
                prop["updated_at"] = _utc_now()
                save_rd_store(store)
                _emit("error", f"Sandbox check failed for '{prop['title'][:40]}'")
                return {"ok": False, "error": err_msg, "proposal": prop, "store": store}

            # Stage and commit inside the isolated dev branch ONLY (live `main` is STILL untouched!)
            subprocess.run(["git", "add", "-A"], cwd=str(wt_path), check=True, timeout=20)
            subprocess.run(
                ["git", "commit", "-m", f"Palermo R&D prototype: {prop['title']}"],
                cwd=str(wt_path),
                check=True,
                capture_output=True,
                text=True,
                timeout=20,
            )

            prop["status"] = "prototype_ready"
            prop["branch"] = branch
            prop["worktree"] = str(wt_path)
            prop["changed_files"] = changed_files
            prop["diff_stat"] = diff_stat or f"{len(changed_files)} file(s) ready"
            prop["verify_report"] = verify
            prop["updated_at"] = _utc_now()
            save_rd_store(store)
            _emit("done", f"Prototype ready on {branch} ({len(changed_files)} files) — awaiting your Merge!", progress=1.0)
            return {"ok": True, "proposal": prop, "store": store}
        except Exception as exc:
            prop["status"] = "failed"
            prop["verify_report"] = {"ok": False, "error": str(exc)[:300]}
            prop["updated_at"] = _utc_now()
            save_rd_store(store)
            _emit("error", f"Sandbox build error: {str(exc)[:140]}")
            return {"ok": False, "error": str(exc)[:300], "store": store}


# ---------------------------------------------------------------------------
# 4. Human-Gated Merge, 1-Click Rollback & Discard
# ---------------------------------------------------------------------------

def merge_proposal(proposal_id: str) -> dict[str, Any]:
    """Merge a verified `prototype_ready` branch into live `main` (ONLY when owner clicks Merge!)."""
    with _RD_LOCK:
        store = load_rd_store()
        prop = next((p for p in store.get("proposals", []) if p.get("id") == proposal_id), None)
        if not prop:
            raise ValueError(f"Proposal not found: {proposal_id}")
        if prop.get("status") != "prototype_ready" or not prop.get("branch"):
            raise ValueError("Proposal must be in 'prototype_ready' status before merging.")

        # Safety check: refuse to merge onto a dirty live main working tree
        dirty = subprocess.check_output(["git", "status", "--porcelain"], cwd=str(REPO_ROOT), text=True, timeout=10).strip()
        if dirty:
            raise RuntimeError("Live repo has uncommitted changes — commit or stash before merging a prototype.")

        branch = prop["branch"]
        wt_path = Path(prop["worktree"]) if prop.get("worktree") else None
        _emit("working", f"Merging verified branch {branch} into main...", progress=0.5)

        mproc = subprocess.run(
            ["git", "merge", "--no-ff", branch, "-m", f"Merge Palermo upgrade: {prop['title']}"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=30,
        )
        if mproc.returncode != 0:
            subprocess.run(["git", "merge", "--abort"], cwd=str(REPO_ROOT), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            raise RuntimeError(f"Merge conflict/error: {(mproc.stderr or mproc.stdout)[:300]}")

        merge_sha = subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=str(REPO_ROOT), text=True, timeout=10).strip()
        _cleanup_worktree(wt_path, branch)

        # Rebuild frontend automatically if any hq-web files were merged
        if any(f.replace("\\", "/").startswith("studio/hq-web/") for f in (prop.get("changed_files") or [])):
            npm_bin = "npm.cmd" if os.name == "nt" else "npm"
            subprocess.run([npm_bin, "run", "build"], cwd=str(STUDIO_DIR / "hq-web"), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=90)

        prop["status"] = "merged"
        prop["merge_commit"] = merge_sha
        prop["worktree"] = None
        prop["updated_at"] = _utc_now()
        save_rd_store(store)
        _emit("done", f"Merged '{prop['title'][:40]}' ({merge_sha}) to main!", progress=1.0)
        return {"ok": True, "merge_commit": merge_sha, "proposal": prop, "store": store}


def rollback_proposal(proposal_id: str) -> dict[str, Any]:
    """Safely revert a merged Palermo commit using `git revert -m 1 --no-edit`."""
    with _RD_LOCK:
        store = load_rd_store()
        prop = next((p for p in store.get("proposals", []) if p.get("id") == proposal_id), None)
        if not prop or not prop.get("merge_commit"):
            raise ValueError("No merge commit recorded to roll back.")

        dirty = subprocess.check_output(["git", "status", "--porcelain"], cwd=str(REPO_ROOT), text=True, timeout=10).strip()
        if dirty:
            raise RuntimeError("Live repo has uncommitted changes — clean working tree before rollback.")

        sha = prop["merge_commit"]
        rproc = subprocess.run(
            ["git", "revert", "-m", "1", "--no-edit", sha],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=30,
        )
        if rproc.returncode != 0:
            subprocess.run(["git", "revert", "--abort"], cwd=str(REPO_ROOT), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            raise RuntimeError(f"Rollback failed: {(rproc.stderr or rproc.stdout)[:300]}")

        prop["status"] = "rolled_back"
        prop["updated_at"] = _utc_now()
        save_rd_store(store)
        _emit("idle", f"Rolled back commit {sha} cleanly", progress=1.0)
        return {"ok": True, "reverted": sha, "proposal": prop, "store": store}


def escalate_to_claude(
    problem: str,
    *,
    target_agent: str = "claude-coder",
    allow_edits: bool = False,
    reset_session: bool = False,
) -> dict[str, Any]:
    """
    Palermo -> Claude Specialist Escalation Line (`claude-coder`, `claude-3d-director`, `claude-security`).
    Used when Palermo hits a complex engineering, 3D Blender, or security audit task that benefits from Claude Opus/Sonnet!
    """
    clean_prob = (problem or "").strip()
    if not clean_prob:
        raise ValueError("Provide a problem or engineering brief for Claude.")
    from claude_bridge import ask_claude

    _emit("working", f"Escalating task to Claude ({target_agent})...", progress=0.45)
    prompt = (
        f"ESCALATION FROM PALERMO (Chief Systems Engineer, La Casa del Contenido):\n"
        f"{clean_prob}\n\n"
        "Respond with a clear technical answer AND a short 1-2 sentence plain-English takeaway for the studio owner."
    )
    res = ask_claude(
        prompt,
        agent=target_agent,
        caller="Palermo",
        allow_edits=allow_edits,
        allow_mcp=(target_agent == "claude-3d-director"),
        reset_session=reset_session,
    )
    _emit(
        "done" if res.get("ok") else "warning",
        f"Claude ({target_agent} / {res.get('actual_model') or 'opus'}) responded!"
        if res.get("ok")
        else f"Claude escalation issue: {str(res.get('error') or '')[:100]}",
        progress=1.0,
    )
    return res


def discard_proposal(proposal_id: str) -> dict[str, Any]:
    with _RD_LOCK:
        store = load_rd_store()
        prop = next((p for p in store.get("proposals", []) if p.get("id") == proposal_id), None)
        if not prop:
            raise ValueError(f"Proposal not found: {proposal_id}")
        wt_path = Path(prop["worktree"]) if prop.get("worktree") else None
        _cleanup_worktree(wt_path, prop.get("branch"))
        prop["status"] = "discarded"
        prop["worktree"] = None
        prop["branch"] = None
        prop["updated_at"] = _utc_now()
        save_rd_store(store)
        _emit("idle", f"Discarded proposal '{prop['title'][:40]}'", progress=1.0)
        return {"ok": True, "proposal": prop, "store": store}


def main() -> int:
    parser = argparse.ArgumentParser(description="Palermo — Chief Systems Engineer & Harness² R&D Agent.")
    parser.add_argument("--audit", action="store_true", help="Run evidence-only Harness² R&D audit")
    parser.add_argument("--focus", default=None, help="Optional owner/meeting focus for the audit")
    parser.add_argument("--status", action="store_true", help="Print current R&D proposals store")
    parser.add_argument("--prototype", default=None, help="Build approved proposal ID in isolated git worktree")
    parser.add_argument("--merge", default=None, help="Merge verified prototype ID into main")
    parser.add_argument("--rollback", default=None, help="Revert a merged proposal ID")
    parser.add_argument("--discard", default=None, help="Discard a proposal ID and delete its sandbox worktree")
    args = parser.parse_args()

    if args.audit:
        res = run_rd_audit(focus=args.focus)
    elif args.prototype:
        res = prototype_proposal(args.prototype)
    elif args.merge:
        res = merge_proposal(args.merge)
    elif args.rollback:
        res = rollback_proposal(args.rollback)
    elif args.discard:
        res = discard_proposal(args.discard)
    else:
        res = {"ok": True, "store": load_rd_store()}

    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
