#!/usr/bin/env python3
"""
Live Multi-Agent Pre-Production Strategy Meeting (`meeting_room.py`).

REAL impact — zero fake chatter!
When enabled (`--with-meeting` or `CALL CREW MEETING`):
  1. Summons all 6 agents into the 3D Meeting Room (`meeting_1`..`meeting_6`).
  2. WHILE the avatars walk to the table, resumes **Berlin's onboarded Strategist session**
     (`berlin_plan_strategy_meeting` in `vision_brain.py`) with real `studio.db` history,
     recent clip rejection lessons, and cached vidIQ keywords (0 vidIQ credits spent).
  3. Produces an **episode-specific Strategy Brief** that ACTUALLY changes downstream execution:
       - Fresh high-CTR non-repeated title + topic color
       - 3 laser-targeted TikTok/Instagram search queries for Rio
       - Episode-specific `rio_visual_criteria` & `rio_avoid` injected straight into Rio's Vision check
       - Episode-specific `denver_pacing_notes` injected straight into Denver's Vision edit pass
       - Tailored caption + hashtags
  4. Streams those real decisions into the 3D War Room, logs minutes to Obsidian, and atomically
     persists `latest_meeting.json` + passes `approved_brief` straight to Berlin/Rio/Denver!
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from advisor_agent import VIDIQ_RESEARCH_PATH, build_creative_brief, run_content_creator_seo_check
from bus import DB_PATH, STATE_DIR, StudioBus, get_channel_config, get_default_channel_slug, get_department_agent_id, load_studio_config
from vision_brain import berlin_plan_strategy_meeting

MEETINGS_STATE_DIR = STATE_DIR / "meetings"
MEETING_EVENT_URL = "http://127.0.0.1:8787/api/meeting/event"

def get_meeting_seats(channel_slug: str | None = None, channel_id: str = "channel-01") -> dict[str, dict[str, str]]:
    return {
        "ceo": {
            "seat": "meeting_1",
            "name": "The Professor",
            "role": "ceo",
            "channel_id": "hq",
            "home_station": "ceo_desk",
            "accent": "#e11d48",
        },
        "content-advisor": {
            "seat": "meeting_2",
            "name": "Luke",
            "role": "content_advisor",
            "channel_id": "hq",
            "home_station": "advisor_desk",
            "accent": "#f59e0b",
        },
        "shared-flow-agent": {
            "seat": "meeting_3",
            "name": "Flow",
            "role": "flow_creator",
            "channel_id": "shared_ai",
            "home_station": "flow_studio",
            "accent": "#06b6d4",
        },
        get_department_agent_id("scraper"): {
            "seat": "meeting_4",
            "name": "SIMO",
            "role": "scraper",
            "channel_id": channel_id,
            "home_station": "scout_terminal",
            "accent": "#38bdf8",
        },
        get_department_agent_id("editor"): {
            "seat": "meeting_5",
            "name": "SYC",
            "role": "editor",
            "channel_id": channel_id,
            "home_station": "edit_bay",
            "accent": "#a855f7",
        },
        get_department_agent_id("publisher"): {
            "seat": "meeting_6",
            "name": "PJ",
            "role": "publisher",
            "channel_id": channel_id,
            "home_station": "upload_tower",
            "accent": "#10b981",
        },
        "systems-engineer": {
            "seat": "meeting_7",
            "name": "Palermo",
            "role": "systems_engineer",
            "channel_id": "hq",
            "home_station": "rd_lab",
            "accent": "#84cc16",
        },
    }


MEETING_SEATS: dict[str, dict[str, str]] = get_meeting_seats()


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _post_meeting_event(payload: dict[str, Any]) -> None:
    try:
        req = urllib.request.Request(
            MEETING_EVENT_URL,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=0.6):
            pass
    except Exception:
        pass


def _short_bubble(text: str, max_len: int = 96) -> str:
    clean = " ".join(text.strip().split())
    if len(clean) <= max_len:
        return clean
    return clean[: max_len - 1].rsplit(" ", 1)[0] + "…"


def _inspect_real_status(bus: StudioBus, ch: dict[str, Any]) -> dict[str, Any]:
    snap = bus.get_snapshot()
    jobs = snap.get("recent_jobs", [])
    uploads = snap.get("recent_uploads", [])
    ch_jobs = [j for j in jobs if j.get("channel_id") == ch.get("channel_id")]
    last_job = ch_jobs[0] if ch_jobs else (jobs[0] if jobs else None)
    past_titles = [str(j.get("title") or "").strip() for j in ch_jobs if j.get("title")]

    recent_rejections: list[str] = []
    try:
        if DB_PATH.exists():
            con = sqlite3.connect(str(DB_PATH))
            rows = con.execute(
                "SELECT reason FROM rejected_clips ORDER BY rejected_at DESC LIMIT 10"
            ).fetchall()
            con.close()
            recent_rejections = [str(r[0]) for r in rows if r and r[0]]
    except Exception:
        pass

    vidiq_keywords: list[str] = []
    if VIDIQ_RESEARCH_PATH.exists():
        try:
            vd = json.loads(VIDIQ_RESEARCH_PATH.read_text(encoding="utf-8"))
            vidiq_keywords = [str(k) for k in (vd.get("trending_keywords") or vd.get("keywords") or [])[:12]]
        except Exception:
            pass

    rendered_count = 0
    try:
        out_root = Path(load_studio_config().get("output_dir", ""))
        if out_root.exists():
            rendered_count = sum(1 for _ in out_root.rglob("*.mp4"))
    except Exception:
        rendered_count = 0

    ok_plats = sorted({u["platform"].upper() for u in uploads if u.get("status") == "ok"})
    return {
        "used_clips": snap.get("used_clips_count", 0),
        "rendered_count": rendered_count,
        "jobs_total": len(jobs),
        "last_job_title": last_job["title"] if last_job else None,
        "past_titles": past_titles,
        "recent_rejections": recent_rejections,
        "vidiq_keywords": vidiq_keywords,
        "ok_plats": ok_plats,
    }


def _build_strategy_brief(
    bus: StudioBus,
    ch: dict[str, Any],
    real: dict[str, Any],
    agenda: str | None,
    has_custom_hook: bool,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Run Berlin's real onboarded strategy session; fall back cleanly to build_creative_brief if unavailable."""
    enriched_agenda = agenda
    try:
        from relay_bridge import get_latest_france_stats_summary

        stats_note = get_latest_france_stats_summary(ch["slug"])
        if stats_note:
            enriched_agenda = f"{agenda}\n\n{stats_note}" if agenda else stats_note
    except Exception:
        pass
    try:
        from grok_bridge import get_luke_grok_intel_summary

        grok_note = get_luke_grok_intel_summary()
        if grok_note:
            enriched_agenda = f"{enriched_agenda}\n\n{grok_note}" if enriched_agenda else grok_note
    except Exception:
        pass
    trend_titles: list[str] = []
    try:
        from strategy_tools import run_last30days_trend_scan

        trend_topic = (agenda or ch.get("niche") or ch.get("display_name") or "funny viral animal moments").strip()[:70]
        tr = run_last30days_trend_scan(
            trend_topic,
            channel_slug=ch["slug"],
            niche=str(ch.get("niche") or ""),
            channel_id=str(ch.get("channel_id") or "hq"),
            max_age_hours=6.0,
        )
        trend_titles = list(tr.get("trending_titles") or [])[:6]
    except Exception:
        trend_titles = []
    try:
        sp = berlin_plan_strategy_meeting(
            ch["display_name"],
            ch["handle"],
            channel_slug=ch["slug"],
            channel_niche=ch.get("niche"),
            agenda=enriched_agenda,
            past_titles=real["past_titles"],
            recent_rejections=real["recent_rejections"],
            vidiq_keywords=real["vidiq_keywords"],
            trend_titles=trend_titles,
            has_custom_hook=has_custom_hook,
        )
        title = f"Ranking {sp['keyword1']} {sp['topic']} Moments"
        hashtags = sp["hashtags"] or list(ch["publishing"].get("hashtags", ["#cats", "#funnycats", "#shorts"]))
        caption = sp["caption"] or (
            f"{title} 😂🐾\n\nWait till you see #1... which clip broke you the most? Comment below! 👇\n\n"
            + " ".join(hashtags[:5])
        )
        ig_qa: dict[str, Any] = {}
        try:
            from strategy_tools import run_ig_quality_gate

            ig_qa = run_ig_quality_gate(
                title,
                caption,
                hashtags,
                channel_id=str(ch.get("channel_id") or "hq"),
                handoff_to_pj=False,
            )
            title = ig_qa.get("cleaned_title") or title
            caption = ig_qa.get("ig_caption") or caption
            hashtags = ig_qa.get("ig_hashtags") or hashtags[:5]
        except Exception:
            ig_qa = {}
        skill_audit = run_content_creator_seo_check(
            caption,
            primary_keyword=f"{sp['topic']} moments",
            secondary_csv="funny cats,ranking shorts,viral cat",
        )
        brief = {
            "title": title,
            "preset": {
                "keyword1": sp["keyword1"],
                "topic": sp["topic"],
                "topicColor": sp["topicColor"],
                "search_queries": sp["search_queries"],
                "ai_hook_prompt": "",
            },
            "meeting_directives": {
                "strategy_sourced": True,
                "berlin_session_id": sp.get("session_id"),
                "berlin_model": sp.get("model"),
                "rio_visual_criteria": sp["rio_visual_criteria"],
                "rio_avoid": sp["rio_avoid"],
                "denver_pacing_notes": sp["denver_pacing_notes"],
                "last30days_trends": trend_titles,
            },
            "hook_strategy": {
                "primary_method": "user_custom_hook" if has_custom_hook else "all_real_5_clips",
                "omni_prompt": "",
            },
            "caption": caption,
            "ig_caption": ig_qa.get("ig_caption") or caption,
            "hashtags": hashtags[:5],
            "engagement_bait_numbering": bool(ch["remotion"].get("engagementBait", True)),
            "strict_clip_count": 5,
            "content_creator_skill_audit": skill_audit,
            "ig_qa": ig_qa,
        }
        return brief, sp
    except Exception as exc:
        fallback = build_creative_brief(bus, ch, custom_direction=agenda)
        fallback["meeting_directives"] = {
            "strategy_sourced": False,
            "fallback_reason": str(exc)[:180],
            "rio_visual_criteria": "",
            "rio_avoid": "",
            "denver_pacing_notes": "",
        }
        return fallback, {"ok": False, "error": str(exc)[:180], "meeting_lines": {}}


def _build_real_war_room_turns(
    ch: dict[str, Any],
    brief: dict[str, Any],
    sp: dict[str, Any],
    real: dict[str, Any],
    agenda: str | None,
    has_custom_hook: bool,
) -> list[dict[str, str]]:
    title = brief["title"]
    queries = ", ".join(f"'{q}'" for q in brief["preset"].get("search_queries", [])[:3])
    md = brief.get("meeting_directives") or {}
    lines = sp.get("meeting_lines") or {}

    prof_open = (
        f"Pre-production War Room open for '{agenda}'. {real['used_clips']} used clips tracked. Luke, lock the strategy."
        if agenda
        else f"Pre-production War Room open for {ch['display_name']}. {real['used_clips']} used clips tracked. Luke, pitch a fresh non-repeated angle."
    )
    berlin_pitch = (
        lines.get("berlin_pitch")
        or f"Locking '{title}'. Queries: {queries}. Visual rule for SIMO: {md.get('rio_visual_criteria') or 'strict visual topic match'}."
    )
    rio_plan = (
        lines.get("rio_plan")
        or f"Scanning TikTok + IG in parallel for {queries}. Vision gate enforcing: {md.get('rio_visual_criteria') or '100% real topic match'}."
    )
    denver_plan = (
        lines.get("denver_plan")
        or f"12-frame Vision edit locked. Episode pacing brief: {md.get('denver_pacing_notes') or 'preserve natural build-ups and full payoffs'}."
    )
    nairobi_status = (
        "Custom Clip #1 hook provided by owner — AI Lab standing by (0 Flow credits)."
        if has_custom_hook
        else "AI hook OFF per owner rule — 5/5 real clips mode; AI Lab on standby."
    )
    plat_note = ", ".join(real["ok_plats"]) if real["ok_plats"] else "ready"
    helsinki_plan = f"Standing by for verified render ({plat_note}). Will skip upload in Semi Production or stage safe drafts in Full Production."
    prof_close = (
        lines.get("professor_signoff")
        or f"Strategy brief '{title}' approved and dispatched directly to SIMO & SYC's sessions. Execute."
    )

    slug = ch["slug"]
    palermo_note = (
        f"Systems healthy — tracking {real.get('used_clips', 0)} clips & {real.get('rendered_count', real.get('jobs_total', 0))} renders. "
        "Any bottleneck from this run will be logged to R&D Lab for Harness² review."
    )
    return [
        {"speaker_id": "ceo", "text": prof_open},
        {"speaker_id": "content-advisor", "text": berlin_pitch},
        {"speaker_id": get_department_agent_id("scraper"), "text": rio_plan},
        {"speaker_id": get_department_agent_id("editor"), "text": denver_plan},
        {"speaker_id": "shared-flow-agent", "text": nairobi_status},
        {"speaker_id": get_department_agent_id("publisher"), "text": helsinki_plan},
        {"speaker_id": "systems-engineer", "text": palermo_note},
        {"speaker_id": "ceo", "text": prof_close},
    ]


def _save_obsidian_minutes(
    meeting_id: str,
    ch: dict[str, Any],
    brief: dict[str, Any],
    agenda: str | None,
    turns: list[dict[str, Any]],
) -> Path | None:
    try:
        vault = Path(load_studio_config()["obsidian_vault"])
        m_dir = vault / "studio" / "meetings"
        m_dir.mkdir(parents=True, exist_ok=True)
        today = date.today().isoformat()
        note = m_dir / f"{today}-{meeting_id}.md"
        md = brief.get("meeting_directives") or {}
        queries = ", ".join(f"`{q}`" for q in brief["preset"].get("search_queries", []))
        lines = [
            "---",
            f"title: Strategy Meeting — {brief['title']}",
            "type: meeting-minutes",
            f"created: {today}",
            f"updated: {today}",
            "tags: [studio, meeting, strategy]",
            "---",
            "",
            f"# Pre-Production Strategy Meeting: {brief['title']}",
            "",
            f"- **Meeting ID:** `{meeting_id}`",
            f"- **Channel:** {ch['display_name']} (`{ch['handle']}`)",
            f"- **Agenda:** {agenda or 'Autonomous viral concept'}",
            f"- **Luke AI Strategy Active:** `{md.get('strategy_sourced', False)}`",
            f"- **Locked Search Queries:** {queries}",
            f"- **SIMO Visual Criteria:** {md.get('rio_visual_criteria') or 'Standard Scout Bible'}",
            f"- **SIMO Avoid:** {md.get('rio_avoid') or 'Standard anti-AI / anti-static rules'}",
            f"- **SYC Pacing & Label Brief:** {md.get('denver_pacing_notes') or 'Standard Editor Bible'}",
            "",
            "## War Room Transcript",
            "",
        ]
        for t in turns:
            lines.append(f"- **{t['speaker_name']}** (`{t['ts'][11:19]}`): {t['text']}")
        note.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return note
    except Exception:
        return None


def run_meeting(
    channel_slug: str | None = None,
    *,
    agenda: str | None = None,
    use_flow: bool = False,
    has_custom_hook: bool = False,
    pace_sec: float = 2.4,
    assemble_sec: float = 4.5,
    auto_produce: bool = False,
) -> dict[str, Any]:
    bus = StudioBus()
    ch = get_channel_config(channel_slug or get_default_channel_slug())
    seats = get_meeting_seats(ch["slug"], ch.get("channel_id", "channel-01"))
    meeting_id = f"mtg-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
    MEETINGS_STATE_DIR.mkdir(parents=True, exist_ok=True)
    real = _inspect_real_status(bus, ch)
    seat_map = {aid: info["seat"] for aid, info in seats.items()}

    # Summon avatars FIRST, then run Berlin's real AI Strategy planning IN PARALLEL while they walk!
    _post_meeting_event(
        {
            "event_type": "meeting_started",
            "meeting_id": meeting_id,
            "channel": ch["slug"],
            "topic": agenda or "Drafting Episode Strategy...",
            "agenda": agenda or "Pre-Production Strategy Meeting",
            "seat_assignments": seat_map,
            "total_turns": 8,
            "ts": _utc_now(),
        }
    )
    meeting_closed = False
    try:
        for aid, info in seats.items():
            msg = "Drafting episode strategy & SIMO/SYC briefs..." if aid == "content-advisor" else "Walking to Strategy Meeting..."
            bus.emit(aid, info["channel_id"], info["role"], info["seat"], "working", msg, progress=0.08)

        with ThreadPoolExecutor(max_workers=1) as pool:
            strat_fut = pool.submit(_build_strategy_brief, bus, ch, real, agenda, has_custom_hook)
            if assemble_sec > 0:
                time.sleep(assemble_sec)
            brief, sp = strat_fut.result()

        raw_turns = _build_real_war_room_turns(ch, brief, sp, real, agenda, has_custom_hook)

        recorded_turns: list[dict[str, Any]] = []
        total = len(raw_turns)
        for idx, item in enumerate(raw_turns):
            sp_id = item["speaker_id"]
            seat_info = seats[sp_id]
            text = item["text"]
            bubble = _short_bubble(text, 96)
            ts = _utc_now()
            prog = round((idx + 1) / total, 2)

            turn_payload = {
                "event_type": "meeting_turn",
                "meeting_id": meeting_id,
                "turn_index": idx,
                "total_turns": total,
                "speaker_id": sp_id,
                "speaker_name": seat_info["name"],
                "speaker_accent": seat_info["accent"],
                "role": seat_info["role"],
                "seat": seat_info["seat"],
                "text": text,
                "bubble_text": bubble,
                "ts": ts,
            }
            recorded_turns.append(turn_payload)
            _post_meeting_event(turn_payload)

            for aid, info in seats.items():
                if aid == sp_id:
                    bus.emit(aid, info["channel_id"], info["role"], info["seat"], "working", bubble, progress=prog)
                else:
                    bus.emit(aid, info["channel_id"], info["role"], info["seat"], "done", f"Strategy Meeting ({seat_info['name']})", progress=prog)

            if pace_sec > 0:
                time.sleep(max(pace_sec, min(3.8, pace_sec * (0.75 + len(text) / 150.0))))

        minutes_path = _save_obsidian_minutes(meeting_id, ch, brief, agenda, recorded_turns)
        summary = {
            "ok": True,
            "meeting_id": meeting_id,
            "channel": ch["slug"],
            "display_name": ch["display_name"],
            "agenda": agenda,
            "approved_title": brief["title"],
            "approved_brief": brief,
            "strategy_sourced": bool((brief.get("meeting_directives") or {}).get("strategy_sourced")),
            "turns": recorded_turns,
            "obsidian_minutes": str(minutes_path) if minutes_path else None,
            "auto_produce": auto_produce,
            "ended_at": _utc_now(),
        }
        _atomic_write_json(MEETINGS_STATE_DIR / f"{meeting_id}.json", summary)
        _atomic_write_json(MEETINGS_STATE_DIR / "latest_meeting.json", summary)

        _post_meeting_event(
            {
                "event_type": "meeting_ended",
                "meeting_id": meeting_id,
                "approved_title": brief["title"],
                "obsidian_minutes": str(minutes_path) if minutes_path else None,
                "auto_produce": auto_produce,
                "ts": _utc_now(),
            }
        )
        meeting_closed = True

        for aid, info in seats.items():
            bus.emit(aid, info["channel_id"], info["role"], info["home_station"], "idle", "Returned to workstation", progress=1.0)

        return summary
    finally:
        if not meeting_closed:
            _post_meeting_event(
                {
                    "event_type": "meeting_ended",
                    "meeting_id": meeting_id,
                    "approved_title": None,
                    "obsidian_minutes": None,
                    "auto_produce": auto_produce,
                    "ts": _utc_now(),
                }
            )
            for aid, info in seats.items():
                bus.emit(aid, info["channel_id"], info["role"], info["home_station"], "idle", "Returned to workstation", progress=1.0)


def main() -> int:
    parser = argparse.ArgumentParser(description="Live 3D HQ Pre-Production Strategy Meeting & Antigravity bridge.")
    parser.add_argument("--channel", default=None)
    parser.add_argument("--agenda", default=None)
    parser.add_argument("--use-flow", action="store_true")
    parser.add_argument("--has-custom-hook", action="store_true")
    parser.add_argument("--pace-sec", type=float, default=2.4)
    parser.add_argument("--assemble-sec", type=float, default=4.5)
    parser.add_argument("--auto-produce", action="store_true")
    parser.add_argument("--out", type=Path, default=None)

    parser.add_argument("--push", choices=["start", "turn", "end"], default=None)
    parser.add_argument("--meeting-id", default=None)
    parser.add_argument("--speaker", default="ceo")
    parser.add_argument("--text", default="")
    parser.add_argument("--topic", default="Live Antigravity Crew Sync")
    args = parser.parse_args()

    seats = get_meeting_seats(args.channel)
    if args.push == "start":
        mid = args.meeting_id or f"agy-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
        seat_map = {aid: info["seat"] for aid, info in seats.items()}
        _post_meeting_event({
            "event_type": "meeting_started",
            "meeting_id": mid,
            "channel": args.channel or get_default_channel_slug(),
            "topic": args.topic,
            "agenda": args.agenda or args.topic,
            "seat_assignments": seat_map,
            "total_turns": 0,
            "ts": _utc_now(),
        })
        print(json.dumps({"ok": True, "meeting_id": mid}))
        return 0

    if args.push == "turn":
        sp = seats.get(args.speaker, seats["ceo"])
        _post_meeting_event({
            "event_type": "meeting_turn",
            "meeting_id": args.meeting_id or "agy-live",
            "turn_index": 0,
            "total_turns": 0,
            "speaker_id": args.speaker,
            "speaker_name": sp["name"],
            "speaker_accent": sp["accent"],
            "role": sp["role"],
            "seat": sp["seat"],
            "text": args.text,
            "bubble_text": _short_bubble(args.text, 96),
            "ts": _utc_now(),
        })
        print(json.dumps({"ok": True, "speaker": sp["name"]}))
        return 0

    if args.push == "end":
        _post_meeting_event({
            "event_type": "meeting_ended",
            "meeting_id": args.meeting_id or "agy-live",
            "approved_title": args.topic,
            "auto_produce": False,
            "ts": _utc_now(),
        })
        bus = StudioBus()
        for aid, info in seats.items():
            bus.emit(aid, info["channel_id"], info["role"], info["home_station"], "idle", "Returned to workstation", progress=1.0)
        print(json.dumps({"ok": True, "ended": True}))
        return 0

    res = run_meeting(
        args.channel,
        agenda=args.agenda,
        use_flow=args.use_flow,
        has_custom_hook=args.has_custom_hook,
        pace_sec=args.pace_sec,
        assemble_sec=args.assemble_sec,
        auto_produce=args.auto_produce,
    )
    if args.out:
        _atomic_write_json(args.out, res)
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
