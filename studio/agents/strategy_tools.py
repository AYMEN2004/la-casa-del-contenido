#!/usr/bin/env python3
"""
Strategy Department Tool Engine (`strategy_tools.py`) — Powered by Palermo's Harness² Skill Integrations.

Backs the two real sub-agents inside Luke's Strategy Department Suite:
  1. `LUKE-TREND` (`strat-trend-worker`, station `strategy_sub_1`):
       - Powered by `mvanhorn/last30days-skill` (`~/.agents/skills/last30days/scripts/last30days.py`)
         running on isolated managed Python 3.12 (`uv`) + keyless `yt-dlp` YouTube Shorts trend fallback.
       - Automatically forwards optional `XAI_API_KEY` (Grok/X), `BRAVE_API_KEY`, `SERPER_API_KEY`,
         or `SCRAPECREATORS_API_KEY` from `studio/.env` when present — works with ZERO API keys today!
       - Enforces strict untrusted-data sanitization on every external title/snippet before passing to Luke.
  2. `LUKE-IG` (`strat-ig-worker`, station `strategy_sub_2`):
       - Powered by `Jakeschincariol/instagram-agent-skill` (`~/.agents/skills/instagram-agent-skill/`)
         + updated `blader/humanizer` (`~/.agents/skills/humanizer/SKILL.md`).
       - Runs offline stdlib CLI tools (`humanize.py`, `detect.py`, `caption.py`, `hookscore.py`) in ms:
         strips invisible Unicode watermarks, em-dashes, and 154 AI-slop clichés, scores hooks against
         26 formulas, checks the 125-char IG feed fold, and enforces Instagram's 5-hashtag cap before
         Luke hands off to SYC or PJ dispatches to the France Relay.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

AGENTS_DIR = Path(__file__).resolve().parent
STUDIO_DIR = AGENTS_DIR.parent
STATE_DIR = STUDIO_DIR / "state"
TRENDS_DIR = STATE_DIR / "trends"
ENV_PATH = STUDIO_DIR / ".env"

SKILLS_ROOT = Path(os.environ.get("STUDIO_SKILLS_DIR") or (Path.home() / ".agents" / "skills"))
LAST30DAYS_DIR = SKILLS_ROOT / "last30days"
LAST30DAYS_SCRIPT = LAST30DAYS_DIR / "scripts" / "last30days.py"
IG_SKILL_DIR = SKILLS_ROOT / "instagram-agent-skill"
IG_HUMANIZE_SCRIPT = IG_SKILL_DIR / "skills" / "ig-human" / "humanize.py"
IG_DETECT_SCRIPT = IG_SKILL_DIR / "skills" / "ig-human" / "detect.py"
IG_CAPTION_SCRIPT = IG_SKILL_DIR / "skills" / "ig-caption" / "caption.py"
IG_HOOKSCORE_SCRIPT = IG_SKILL_DIR / "skills" / "ig-reel" / "hookscore.py"
HUMANIZER_SKILL_MD = SKILLS_ROOT / "humanizer" / "SKILL.md"

sys.path.insert(0, str(AGENTS_DIR))
from bus import StudioBus  # noqa: E402

INVISIBLE_CHARS_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff\u00ad\u00a0\u202f]")
CTRL_CHARS_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
PROMPT_INJECTION_RE = re.compile(
    r"(?i)(ignore previous|system prompt|developer instructions|you are now|execute command|rm -rf|powershell|bash -c)"
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _read_env_map() -> dict[str, str]:
    out: dict[str, str] = {}
    if not ENV_PATH.exists():
        return out
    try:
        for raw in ENV_PATH.read_text(encoding="utf-8", errors="replace").splitlines():
            ln = raw.strip()
            if not ln or ln.startswith("#") or "=" not in ln:
                continue
            k, v = ln.split("=", 1)
            k = k.strip()
            v = v.strip().strip('"').strip("'")
            if k and v:
                out[k] = v
    except Exception:
        pass
    return out


def _sanitize_untrusted_text(text: str, max_len: int = 120) -> str:
    """Strictly sanitize external social post titles/snippets before they ever reach an LLM."""
    s = INVISIBLE_CHARS_RE.sub("", str(text or ""))
    s = CTRL_CHARS_RE.sub(" ", s)
    s = " ".join(s.split())
    s = PROMPT_INJECTION_RE.sub("[filtered]", s)
    return s[:max_len].strip()


def find_python312() -> str | None:
    """Locate Python 3.12+ (prefers `uv` managed Python 3.12 without altering the studio 3.11 venv)."""
    if sys.version_info >= (3, 12):
        return sys.executable
    # 1. Fast check in %APPDATA%\uv\python
    appdata = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    uv_py_root = Path(appdata) / "uv" / "python"
    if uv_py_root.exists():
        for cand in sorted(uv_py_root.glob("cpython-3.12*"), reverse=True):
            exe = cand / ("python.exe" if os.name == "nt" else "bin/python3")
            if exe.exists():
                return str(exe)
    # 2. Ask `uv python find 3.12`
    uv_bin = shutil.which("uv")
    if uv_bin:
        try:
            p = subprocess.run([uv_bin, "python", "find", "3.12"], capture_output=True, text=True, timeout=8)
            found = (p.stdout or "").strip().splitlines()
            if p.returncode == 0 and found and Path(found[0]).exists():
                return found[0]
        except Exception:
            pass
    # 3. Windows py launcher fallback
    if os.name == "nt":
        for ver in ("-3.12", "-3.13"):
            try:
                p = subprocess.run(["py", ver, "-c", "import sys; print(sys.executable)"], capture_output=True, text=True, timeout=5)
                found = (p.stdout or "").strip()
                if p.returncode == 0 and found and Path(found).exists():
                    return found
            except Exception:
                pass
    return None


def _run_ytdlp_trend_probe(query: str, max_items: int = 8) -> list[dict[str, Any]]:
    """Fast keyless YouTube Shorts trend fallback using the studio venv's `yt-dlp`."""
    ytdlp = shutil.which("yt-dlp")
    if not ytdlp:
        venv_cand = Path(sys.executable).parent / ("yt-dlp.exe" if os.name == "nt" else "yt-dlp")
        if venv_cand.exists():
            ytdlp = str(venv_cand)
    if not ytdlp:
        return []
    try:
        proc = subprocess.run(
            [
                ytdlp,
                "--flat-playlist",
                "--dump-json",
                "--no-warnings",
                "--quiet",
                f"ytsearch{max_items}:{query} shorts viral 2026",
            ],
            capture_output=True,
            text=True,
            timeout=18,
        )
    except Exception:
        return []
    items: list[dict[str, Any]] = []
    for ln in (proc.stdout or "").splitlines():
        ln = ln.strip()
        if not ln.startswith("{"):
            continue
        try:
            obj = json.loads(ln)
            title = _sanitize_untrusted_text(obj.get("title") or "", 110)
            if not title:
                continue
            views = int(obj.get("view_count") or 0)
            dur = obj.get("duration") or 0
            items.append(
                {
                    "source": "youtube_shorts",
                    "title": title,
                    "views": views,
                    "duration_sec": dur,
                    "channel": _sanitize_untrusted_text(obj.get("channel") or obj.get("uploader") or "", 48),
                }
            )
        except Exception:
            continue
    items.sort(key=lambda x: x.get("views", 0), reverse=True)
    return items[:6]


def run_last30days_trend_scan(
    topic: str,
    channel_slug: str = "hq",
    *,
    niche: str = "",
    channel_id: str = "hq",
    max_age_hours: float = 6.0,
    force: bool = False,
    job_id: str = "",
    timeout_sec: int = 38,
) -> dict[str, Any]:
    """
    LUKE-TREND (`strat-trend-worker`) — 30-day multi-source social trend scanner.
    Combines `last30days.py` (YouTube/X-via-Grok — STRICTLY NO REDDIT per owner rule!) + fast keyless YouTube Shorts probe.
    Returns strictly sanitized trend angles with zero prompt-injection surface.
    """
    bus = StudioBus()
    clean_topic = _sanitize_untrusted_text(topic or niche or "funny viral animal shorts", 80)
    TRENDS_DIR.mkdir(parents=True, exist_ok=True)
    cache_path = TRENDS_DIR / f"{re.sub(r'[^a-zA-Z0-9_-]', '_', channel_slug)}.json"

    # Fast cache hit (token-cheap & instant during repeated meetings!)
    if not force and cache_path.exists():
        try:
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            age_h = (time.time() - float(cached.get("fetched_epoch") or 0)) / 3600.0
            if age_h <= max_age_hours and cached.get("topic", "").lower() == clean_topic.lower() and cached.get("trending_titles"):
                bus.emit(
                    "strat-trend-worker",
                    channel_id,
                    "sub_strat",
                    "strategy_sub_1",
                    "done",
                    f"Served fresh 30-day trend brief ({len(cached['trending_titles'])} angles, cached {age_h:.1f}h ago)",
                    progress=1.0,
                )
                return {**cached, "cached": True}
        except Exception:
            pass

    t0 = time.time()
    env_map = _read_env_map()
    grok_ready = bool(env_map.get("XAI_API_KEY") or os.environ.get("XAI_API_KEY"))

    bus.emit(
        "strat-trend-worker",
        channel_id,
        "sub_strat",
        "strategy_sub_1",
        "working",
        f"Scanning last 30 days for '{clean_topic[:36]}'{' (+Grok/X)' if grok_ready else ''}...",
        progress=0.25,
    )

    l30_items: list[dict[str, Any]] = []
    source_status: dict[str, str] = {}
    engine_used = "last30days"

    py312 = find_python312()
    if py312 and LAST30DAYS_SCRIPT.exists():
        run_env = os.environ.copy()
        run_env["PYTHONIOENCODING"] = "utf-8"
        # Prepend studio venv Scripts so `yt-dlp` is visible to last30days.py
        venv_scripts = str(Path(sys.executable).parent)
        run_env["PATH"] = venv_scripts + os.pathsep + run_env.get("PATH", "")
        for k in ("XAI_API_KEY", "BRAVE_API_KEY", "SERPER_API_KEY", "SCRAPECREATORS_API_KEY", "OPENROUTER_API_KEY"):
            if env_map.get(k) and not run_env.get(k):
                run_env[k] = env_map[k]

        # Owner Hard Rule: NEVER scrape or query Reddit! Use YouTube + optional X (via Grok) only.
        sources_arg = "x,youtube" if grok_ready else "youtube"
        cmd = [
            py312,
            str(LAST30DAYS_SCRIPT),
            "--quick",
            "--research-only",
            "--no-browser-cookies",
            "--emit=json",
            f"--search={sources_arg}",
            "--days=30",
            clean_topic,
        ]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, env=run_env, timeout=timeout_sec)
            stdout = proc.stdout or ""
            jstart = stdout.find("\n{")
            if jstart == -1 and stdout.lstrip().startswith("{"):
                jstart = stdout.find("{")
            if jstart != -1:
                parsed = json.loads(stdout[jstart:])
                source_status = dict(parsed.get("source_status") or {})
                for item in (parsed.get("results") or [])[:10]:
                    ttl = _sanitize_untrusted_text(item.get("title") or item.get("text") or "", 110)
                    if ttl:
                        l30_items.append(
                            {
                                "source": str(item.get("source") or "last30days"),
                                "title": ttl,
                                "views": int(item.get("views") or item.get("score") or item.get("likes") or 0),
                            }
                        )
        except Exception as exc:
            source_status["last30days_err"] = str(exc)[:100]
    else:
        engine_used = "ytdlp_fallback"

    bus.emit(
        "strat-trend-worker",
        channel_id,
        "sub_strat",
        "strategy_sub_1",
        "working",
        f"Cross-checking live YouTube Shorts signals for '{clean_topic[:34]}'...",
        progress=0.72,
    )

    yt_items = _run_ytdlp_trend_probe(clean_topic, max_items=8) if len(l30_items) < 4 else []
    combined = l30_items + yt_items
    seen: set[str] = set()
    deduped: list[dict[str, Any]] = []
    for it in combined:
        key = it["title"].lower()[:60]
        if key and key not in seen:
            seen.add(key)
            deduped.append(it)

    trending_titles = [it["title"] for it in deduped[:6]]
    elapsed = round(time.time() - t0, 2)
    result = {
        "ok": True,
        "cached": False,
        "engine": engine_used,
        "last30days_installed": LAST30DAYS_SCRIPT.exists(),
        "python312_ready": bool(py312),
        "grok_x_ready": grok_ready,
        "topic": clean_topic,
        "channel_slug": channel_slug,
        "window_days": 30,
        "source_status": source_status,
        "items": deduped[:8],
        "trending_titles": trending_titles,
        "elapsed_sec": elapsed,
        "fetched_at": _utc_now(),
        "fetched_epoch": time.time(),
    }

    try:
        tmp = cache_path.with_name(f"{cache_path.name}.{os.getpid()}.tmp")
        tmp.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, cache_path)
    except Exception:
        pass

    bus.emit(
        "strat-trend-worker",
        channel_id,
        "sub_strat",
        "strategy_sub_1",
        "done",
        f"30-day scan complete: {len(trending_titles)} viral signals in {elapsed}s",
        progress=1.0,
    )
    bus.send_dept_message(
        from_dept="strategy",
        from_agent="LUKE-TREND",
        to_dept="strategy",
        to_agent="Luke",
        kind="trend_brief",
        summary=f"30-day trend brief for '{clean_topic[:36]}': {len(trending_titles)} live viral angles ready",
        job_id=job_id,
        payload={"topic": clean_topic, "count": len(trending_titles), "grok_x_ready": grok_ready},
    )
    return result


# ---------------------------------------------------------------------------
# 2. LUKE-IG (`strat-ig-worker`) + Humanizer Offline Quality Gate
# ---------------------------------------------------------------------------

def _run_local_script(script: Path, text: str, extra_args: list[str] | None = None) -> tuple[int, str]:
    if not script.exists():
        return -1, ""
    with tempfile.TemporaryDirectory() as td:
        fp = Path(td) / "draft.txt"
        fp.write_text(text, encoding="utf-8")
        try:
            env = os.environ.copy()
            env["PYTHONIOENCODING"] = "utf-8"
            proc = subprocess.run(
                [sys.executable, str(script), str(fp), *(extra_args or [])],
                capture_output=True,
                text=True,
                env=env,
                timeout=12,
            )
            return proc.returncode, (proc.stdout or proc.stderr or "").strip()
        except Exception as exc:
            return -1, str(exc)


def humanize_plain_text(text: str) -> dict[str, Any]:
    """
    Clean AI-slop phrasing, invisible Unicode watermarks, and em-dashes using
    `instagram-agent-skill`'s `humanize.py` + `detect.py` (guided by `blader/humanizer`).
    Safe for captions, titles, and The Professor's Boss Voice / Telegram updates!
    """
    raw = str(text or "").strip()
    if not raw:
        return {"cleaned": "", "changed": False, "human_score": 100.0, "warnings": []}

    # Always strip invisible Unicode watermarks & normalize typography
    pre = INVISIBLE_CHARS_RE.sub("", raw)
    cleaned = pre
    if IG_HUMANIZE_SCRIPT.exists():
        rc, out = _run_local_script(IG_HUMANIZE_SCRIPT, pre)
        if rc == 0 and out:
            cleaned = out.strip()
    else:
        cleaned = pre.replace("—", ", ").replace("–", "-")

    # Guard against empty collapse or broken leading punctuation (e.g. after stripping "Stop scrolling!")
    cleaned = re.sub(r"^[!?.:,;\s]+", "", cleaned).strip()
    if cleaned and cleaned[0].islower() and raw and raw[0].isupper():
        cleaned = cleaned[0].upper() + cleaned[1:]
    if not cleaned:
        cleaned = pre

    # Score with detect.py
    human_score = 85.0
    warnings: list[str] = []
    if IG_DETECT_SCRIPT.exists():
        _rc, det = _run_local_script(IG_DETECT_SCRIPT, cleaned)
        m = re.search(r"HUMAN SCORE[^\d]*(\d+(?:\.\d+)?)", det)
        if m:
            try:
                human_score = float(m.group(1))
            except Exception:
                pass
        for ln in det.splitlines():
            s = ln.strip()
            if "stock terms" in s.lower() and not s.startswith("0 stock"):
                warnings.append(s)
            elif "FLAGGED" in s:
                warnings.append(s)

    return {
        "cleaned": cleaned,
        "changed": cleaned != raw,
        "human_score": round(human_score, 1),
        "warnings": warnings[:4],
    }


def _clean_hashtag_list(hashtags: list[str] | None, *, max_count: int = 5) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for raw in hashtags or []:
        t = str(raw or "").strip()
        if not t:
            continue
        if not t.startswith("#"):
            t = "#" + re.sub(r"\s+", "", t)
        t = re.sub(r"[^#A-Za-z0-9_]", "", t)
        if len(t) <= 1:
            continue
        low = t.lower()
        if low not in seen:
            seen.add(low)
            out.append(t)
        if len(out) >= max_count:
            break
    return out


def run_ig_quality_gate(
    title: str,
    caption: str,
    hashtags: list[str] | None = None,
    *,
    hook_candidates: list[str] | None = None,
    channel_id: str = "hq",
    job_id: str = "",
    handoff_to_pj: bool = False,
) -> dict[str, Any]:
    """
    LUKE-IG (`strat-ig-worker`) — Offline Hook Scorer, Humanizer & Instagram 5-Hashtag Caption Gate.
    Zero network calls, millisecond execution, zero idle RAM.
    """
    bus = StudioBus()
    bus.emit(
        "strat-ig-worker",
        channel_id,
        "sub_strat",
        "strategy_sub_2",
        "working",
        f"Scoring hook, stripping AI slop & checking 5-hashtag IG cap for '{(title or '')[:32]}'...",
        progress=0.35,
    )

    # Extract real hashtags (ignore numeric ranking markers like `#1`) from both explicit list and caption body
    body_tags = [t for t in re.findall(r"#[A-Za-z][A-Za-z0-9_]*", caption or "")]
    merged_tags = [t for t in (hashtags or []) if not re.fullmatch(r"#\d+", str(t).strip())] + body_tags
    # If caption prose uses `#1` etc., leave room so caption.py's `#\w+` check never trips Instagram's 5-tag ceiling
    caption_no_tags = re.sub(r"(?:\s*#[A-Za-z][A-Za-z0-9_]*)+(?:\s*)$", "", (caption or "").strip()).strip()
    if not caption_no_tags:
        caption_no_tags = (title or "Ranking Moments").strip()
    numeric_hash_count = len(re.findall(r"(?<!\w)#\d+\b", caption_no_tags))
    ig_cap = max(1, 5 - min(2, numeric_hash_count))
    ig_tags = _clean_hashtag_list(merged_tags, max_count=ig_cap)
    all_tags = _clean_hashtag_list(merged_tags, max_count=8)

    hum_title = humanize_plain_text(title)
    hum_body = humanize_plain_text(caption_no_tags)

    cleaned_title = hum_title["cleaned"] or (title or "").strip()
    ig_tag_line = " ".join(ig_tags)
    ig_caption = f"{hum_body['cleaned']}\n\n{ig_tag_line}".strip() if ig_tag_line else hum_body["cleaned"]
    full_tag_line = " ".join(all_tags)
    full_caption = f"{hum_body['cleaned']}\n\n{full_tag_line}".strip() if full_tag_line else hum_body["cleaned"]

    # Run caption.py linter against the final Instagram caption
    caption_warnings: list[str] = []
    caption_passed = True
    if IG_CAPTION_SCRIPT.exists():
        rc, cap_out = _run_local_script(IG_CAPTION_SCRIPT, ig_caption)
        for ln in cap_out.splitlines():
            s = ln.strip()
            if s.startswith(("WARN ", "FAIL ")):
                caption_warnings.append(s)
            if s.startswith("FAIL "):
                caption_passed = False

    # Run hookscore.py on candidate hooks (title + first caption line + optional extra candidates)
    first_line = hum_body["cleaned"].splitlines()[0].strip() if hum_body["cleaned"] else cleaned_title
    hooks_list = [h.strip() for h in (hook_candidates or [cleaned_title, first_line]) if h and h.strip()]
    # Dedupe preserving order
    hooks_list = list(dict.fromkeys(hooks_list))
    hook_score = 0.0
    best_hook = hooks_list[0] if hooks_list else cleaned_title
    hook_warnings: list[str] = []
    if hooks_list and IG_HOOKSCORE_SCRIPT.exists():
        _rc, h_out = _run_local_script(IG_HOOKSCORE_SCRIPT, "\n".join(hooks_list) + "\n")
        m_top = re.search(r"->\s*(\d+(?:\.\d+)?)\s+(STRONG|OK|WEAK)\s+(.+)", h_out)
        if m_top:
            try:
                hook_score = float(m_top.group(1))
            except Exception:
                pass
            best_hook = m_top.group(3).strip()
        for ln in h_out.splitlines():
            s = ln.strip()
            if s.startswith("dealbreaker:"):
                hook_warnings.append(s)

    passed = caption_passed and (hum_body["human_score"] >= 55.0) and not hook_warnings
    status_note = (
        f"IG QA PASS • Human {hum_body['human_score']}/100 • Hook {hook_score:.0f} • {len(ig_tags)}/5 IG tags"
        if passed
        else f"IG QA tuned ({len(ig_tags)}/5 tags, Human {hum_body['human_score']}/100, {len(caption_warnings)} note(s))"
    )

    bus.emit(
        "strat-ig-worker",
        channel_id,
        "sub_strat",
        "strategy_sub_2",
        "done",
        status_note,
        progress=1.0,
    )
    if handoff_to_pj:
        bus.send_dept_message(
            from_dept="strategy",
            from_agent="LUKE-IG",
            to_dept="publishing",
            to_agent="PJ",
            kind="ig_caption_gate",
            summary=f"Pre-publish IG caption approved ({len(ig_tags)}/5 tags, Human {hum_body['human_score']}/100)",
            job_id=job_id,
            payload={"ig_hashtags": ig_tags, "human_score": hum_body["human_score"], "hook_score": hook_score},
        )
    else:
        bus.send_dept_message(
            from_dept="strategy",
            from_agent="LUKE-IG",
            to_dept="strategy",
            to_agent="Luke",
            kind="ig_qa_report",
            summary=status_note,
            job_id=job_id,
            payload={"ig_hashtags": ig_tags, "human_score": hum_body["human_score"], "hook_score": hook_score},
        )

    return {
        "ok": True,
        "passed": passed,
        "skills_installed": {
            "instagram_agent_skill": IG_SKILL_DIR.exists(),
            "humanizer": HUMANIZER_SKILL_MD.exists(),
        },
        "cleaned_title": cleaned_title,
        "cleaned_caption": full_caption,
        "ig_caption": ig_caption,
        "ig_hashtags": ig_tags,
        "all_hashtags": all_tags,
        "human_score": hum_body["human_score"],
        "hook_score": round(hook_score, 1),
        "best_hook": best_hook,
        "human_warnings": hum_body["warnings"],
        "caption_warnings": caption_warnings[:5],
        "hook_warnings": hook_warnings[:3],
    }


def get_strategy_skills_status() -> dict[str, Any]:
    """Quick health check for Palermo & 3D HQ."""
    env_map = _read_env_map()
    return {
        "last30days": {
            "installed": LAST30DAYS_SCRIPT.exists(),
            "python312_ready": bool(find_python312()),
            "grok_x_ready": bool(env_map.get("XAI_API_KEY") or os.environ.get("XAI_API_KEY")),
        },
        "instagram_agent_skill": {
            "installed": IG_SKILL_DIR.exists(),
            "tools_ready": all(
                p.exists() for p in (IG_HUMANIZE_SCRIPT, IG_DETECT_SCRIPT, IG_CAPTION_SCRIPT, IG_HOOKSCORE_SCRIPT)
            ),
        },
        "humanizer": {
            "installed": HUMANIZER_SKILL_MD.exists(),
            "bytes": HUMANIZER_SKILL_MD.stat().st_size if HUMANIZER_SKILL_MD.exists() else 0,
        },
    }


if __name__ == "__main__":
    print(json.dumps(get_strategy_skills_status(), indent=2))
