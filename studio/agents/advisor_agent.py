#!/usr/bin/env python3
r"""
Content Creator Advisor Agent (`advisor_agent.py`) — Strategy & Cross-Agent Coordinator.

Identity:
  - agent_id:   `content-advisor`
  - channel_id: `hq`
  - station:    `advisor_desk`

Grounded in the installed `content-creator` skill:
  `~/.agents/skills/content-creator/`
  (Brand Voice Analyzer + SEO Optimizer + Social Media Optimization frameworks)
  + Obsidian creative specs (`ranking-shorts-spec.md`, `ai-hook-opener-spec.md`).

Strict Role Isolation:
  - Receives a job assignment ONLY from the CEO via a JSON Handoff Ticket (`ceo_to_advisor.json`).
  - Crafts the Creative Brief (viral title, human-to-cat Flow Omni hook strategy, SEO-checked
    captions, hashtags, and CTAs).
  - NEVER scrapes, NEVER generates AI clips, NEVER runs Remotion, and NEVER uploads itself!
  - Instead, delegates each single-responsibility stage to its own isolated worker subprocess
    via structured JSON Handoff Tickets:
      1. Channel Office -> `scraper_agent.py`   (TikTok / Instagram / Reddit / X ONLY)
      2. External AI Studio -> `flow_agent.py`  (`shared-flow-agent`: Omni 1.2 / Nano Banana 2.1)
      3. Channel Office -> `editor_agent.py`    (Remotion 5-clip render + QC)
      4. Channel Office -> `publisher_agent.py` (YT / TikTok / IG / FB)
  - Checkpoints after EVERY worker finishes. If any worker hits a usage/quota limit (exit code 75),
    immediately pauses the entire company cleanly (`status="paused_quota"`) until refill!
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import date
from pathlib import Path
from typing import Any

from bus import (
    EXIT_QUOTA_PAUSED,
    STATE_DIR,
    StudioBus,
    get_channel_config,
    load_studio_config,
    write_ticket,
)

VIDIQ_RESEARCH_PATH = STATE_DIR / "vidiq_research.json"

AGENTS_DIR = Path(__file__).resolve().parent
SKILLS_ROOT = Path(os.environ.get("STUDIO_SKILLS_DIR") or (Path.home() / ".agents" / "skills"))
CONTENT_CREATOR_SKILL_DIR = SKILLS_ROOT / "content-creator"

AGENT_ID = "content-advisor"
CHANNEL_ID = "hq"
ROLE = "content_advisor"
STATION = "advisor_desk"


def run_content_creator_seo_check(caption_text: str, primary_keyword: str, secondary_csv: str) -> dict[str, Any]:
    """Invoke the installed `content-creator` skill's SEO & Brand Voice tools cleanly."""
    seo_script = CONTENT_CREATOR_SKILL_DIR / "scripts" / "seo_optimizer.py"
    voice_script = CONTENT_CREATOR_SKILL_DIR / "scripts" / "brand_voice_analyzer.py"
    tmp_file = AGENTS_DIR.parent / "state" / "_advisor_draft_copy.md"
    tmp_file.parent.mkdir(parents=True, exist_ok=True)
    tmp_file.write_text(f"# {primary_keyword}\n\n{caption_text}\n", encoding="utf-8")

    audit: dict[str, Any] = {"skill": "content-creator", "skill_found": CONTENT_CREATOR_SKILL_DIR.exists()}
    if voice_script.exists():
        p = subprocess.run([sys.executable, str(voice_script), str(tmp_file), "json"], capture_output=True, text=True, timeout=15)
        if p.returncode == 0 and p.stdout.strip().startswith("{"):
            try:
                audit["brand_voice"] = json.loads(p.stdout)
            except Exception:
                pass
    if seo_script.exists():
        p = subprocess.run([sys.executable, str(seo_script), str(tmp_file), primary_keyword, secondary_csv], capture_output=True, text=True, timeout=15)
        if p.returncode == 0:
            audit["seo_check"] = p.stdout.strip()[:400]
    tmp_file.unlink(missing_ok=True)
    return audit


def invent_creative_concept(
    bus: StudioBus,
    ch: dict[str, Any],
    custom_direction: str | None = None,
) -> dict[str, Any]:
    """
    Berlin's autonomous creative ideation engine (zero rigid presets!):
    Dynamically invents a fresh Ranking <Superlative> <2-Word Topic> Moments concept
    avoiding all previously used titles in studio.db, OR honors an explicit custom
    direction from the user/Professor.
    """
    import random

    past_titles = {
        str(j.get("title", "")).strip().lower()
        for j in bus.get_snapshot().get("recent_jobs", [])
        if j.get("channel_id") == ch.get("channel_id")
    }

    # Build channel-scoped topic pool: use `topic_presets` from channels.json for multi-niche channels
    # (e.g. All-Animals Channel 2!), falling back to curated cat topics only for cat-specific channels!
    niche_low = str(ch.get("niche") or "").lower()
    is_all_animals = ("all animal" in niche_low) or ("animal" in niche_low and "cat" not in niche_low)

    cfg_presets = ch.get("topic_presets") or []
    topic_pool: list[tuple[str, str, list[str], list[str], list[str]]] = []
    if is_all_animals and cfg_presets:
        for p in cfg_presets:
            t = str(p.get("topic") or "Animal Fail").strip()
            col = str(p.get("topicColor") or "#00E5FF")
            kw_main = str(p.get("keyword1") or "Funniest")
            kws = list(dict.fromkeys([kw_main, "Funniest", "Wildest", "Craziest", "Best"]))
            qs = list(p.get("search_queries") or [f"{t.lower()} funny real", f"{t.lower()} viral"])
            topic_pool.append((t, col, kws, list(p.get("reddit_subs") or ["FunnyAnimals"]), qs))
    else:
        topic_pool = [
            ("Orange Cat", "#FF9F1C", ["Funniest", "Wildest", "Weirdest", "Best", "Clumsiest"], ["OneOrangeBraincell", "StartledCats"], ["orange cat behavior funny", "orange cat fail", "ginger cat chaos"]),
            ("Black Cat", "#00E5FF", ["Weirdest", "Funniest", "Wildest", "Best"], ["blackcats", "StartledCats"], ["black cat behavior funny", "black cat fail", "void cat chaos"]),
            ("Cat Prank", "#FFE600", ["Funniest", "Best", "Wildest", "Sneakiest"], ["StartledCats", "CatSlaps"], ["cat startled jump funny", "cat cucumber prank real", "cat prank reaction"]),
            ("Cat vs Dog", "#00E5FF", ["Funniest", "Best", "Wildest"], ["CatsAndDogsBFF", "CatSlaps"], ["cat slaps dog funny", "cat vs dog funny real", "cat scares dog"]),
            ("Cat Fail", "#38BDF8", ["Funniest", "Clumsiest", "Wildest", "Best"], ["miscatculations", "Catculations"], ["cat jump fail real", "funny cat fail caught on camera", "clumsy cat fall"]),
            ("Smart Cat", "#10B981", ["Smartest", "Funniest", "Best", "Wildest"], ["CatsBeingCats", "FunnyAnimals"], ["smart cat opens door", "clever cat caught on camera"]),
            ("Ninja Cat", "#A855F7", ["Wildest", "Funniest", "Best"], ["StartledCats", "miscatculations"], ["cat parkour jump fail", "cat wall jump funny"]),
            ("Grumpy Cat", "#F43F5E", ["Funniest", "Best", "Wildest"], ["CatSlaps", "CatsBeingCats"], ["angry cat slap funny", "spicy cat attitude", "grumpy cat reaction real"]),
            ("Kitten Fail", "#FACC15", ["Funniest", "Clumsiest", "Cutest", "Best"], ["StartledCats", "FunnyAnimals"], ["funny kitten fail", "clumsy kitten jump", "chaotic kitten real"]),
            ("Sneaky Cat", "#FB923C", ["Sneakiest", "Funniest", "Best"], ["CatsBeingCats", "CatSlaps"], ["cat stealing food caught on camera", "sneaky cat busted funny"]),
            ("Midnight Cat", "#818CF8", ["Wildest", "Weirdest", "Funniest"], ["StartledCats", "blackcats"], ["cat 3am zoomies funny", "crazy cat zoomies real"]),
        ]

    if custom_direction and custom_direction.strip():
        raw_dir = custom_direction.strip()
        low_dir = raw_dir.lower()
        explicit_kw = next(
            (kw for kw in ("Funniest", "Weirdest", "Best", "Wildest", "Cringiest", "Clumsiest", "Sneakiest", "Smartest", "Cutest") if kw.lower() in low_dir),
            None,
        )
        cleaned = raw_dir
        if explicit_kw:
            cleaned = " ".join(w for w in raw_dir.split() if w.lower() != explicit_kw.lower()).strip()
        words = [w for w in cleaned.split() if w]
        default_noun = "Animal" if is_all_animals else "Cat"
        topic = " ".join(words[:2]).title() if len(words) >= 2 else (f"{words[0].title()} {default_noun}" if words else f"{default_noun} Fail")
        keyword1 = explicit_kw or random.choice(["Funniest", "Best", "Wildest"])
        color = "#FF9F1C" if "orange" in topic.lower() else "#00E5FF"
        subs = ["FunnyAnimals"] if is_all_animals else (["OneOrangeBraincell", "StartledCats"] if "orange" in topic.lower() else ["StartledCats", "CatsBeingCats", "FunnyAnimals"])
        queries = [f"{topic.lower()} funny real", f"{topic.lower()} fail", raw_dir]
    else:
        chosen = None
        shuffled_topics = list(topic_pool)
        random.shuffle(shuffled_topics)
        for topic, color, kw_choices, subs, queries in shuffled_topics:
            kw = random.choice(kw_choices)
            cand_title = f"ranking {kw.lower()} {topic.lower()} moments"
            if cand_title not in past_titles:
                chosen = (kw, topic, color, subs, queries)
                break
        if not chosen:
            topic, color, kw_choices, subs, queries = random.choice(topic_pool)
            chosen = (random.choice(kw_choices), topic, color, subs, queries)
        keyword1, topic, color, subs, queries = chosen

    hook_styles = [
        f"Photorealistic vertical 9:16 smartphone video of a hilarious {topic.lower()} standing upright on two legs in a normal sunlit apartment doing a dramatic viral human dance straight at the camera, crisp fur detail, handheld realism, no text, no watermark",
        f"Photorealistic vertical 9:16 selfie-stick video of a mischievous {topic.lower()} pulling an absurd harmless prank with deadpan eye contact and chaotic comedy timing, natural daylight, no text, no watermark",
        f"Photorealistic vertical 9:16 home security camera clip of a chaotic {topic.lower()} attempting a dramatic human stunt in a living room and reacting with wide shocked eyes, crisp lighting, no text, no watermark",
    ]

    return {
        "keyword1": keyword1,
        "topic": topic,
        "topicColor": color,
        "reddit_subs": subs,
        "search_queries": queries,
        "ai_hook_prompt": random.choice(hook_styles),
    }


def build_manual_brief(ch: dict[str, Any], manual_spec: dict[str, Any]) -> dict[str, Any]:
    """Build a structured creative brief from the owner's Manual Mode form / Telegram message."""
    raw_title = " ".join(str(manual_spec.get("title") or "").strip().split())
    if not raw_title:
        raw_title = "Ranking Funniest Cat Moments"

    # Strip leading 'Ranking' and trailing 'Moments' to extract clean Keyword1 + Topic for 2-line Remotion header
    body = raw_title
    if body.lower().startswith("ranking "):
        body = body[8:].strip()
    if body.lower().endswith(" moments"):
        body = body[:-8].strip()
    words = [w for w in body.split() if w]
    if len(words) >= 3:
        keyword1 = words[0].title()
        topic = " ".join(words[1:3]).title()
    elif len(words) == 2:
        keyword1 = "Funniest"
        topic = " ".join(words).title()
    elif len(words) == 1:
        keyword1 = "Funniest"
        topic = f"{words[0].title()} Cat"
    else:
        keyword1 = "Funniest"
        topic = "Cat Fail"

    title = f"Ranking {keyword1} {topic} Moments"
    topic_color = str(manual_spec.get("topic_color") or ch["remotion"].get("topicColor", "#00E5FF")).strip()
    if not topic_color.startswith("#") or len(topic_color) != 7:
        topic_color = "#00E5FF"

    style_notes = str(manual_spec.get("style_notes") or "").strip()
    eng_bait = bool(manual_spec.get("engagement_bait", ch["remotion"].get("engagementBait", True)))

    hashtags = list(ch["publishing"].get("hashtags", ["#cats", "#funnycats", "#shorts"]))
    topic_tag = "#" + "".join(topic.lower().split())
    if topic_tag not in hashtags:
        hashtags.insert(0, topic_tag)

    custom_caption = str(manual_spec.get("caption") or "").strip()
    caption = custom_caption or (
        f"{title} 😂🐾\n\n"
        f"Wait till you see #1... which clip broke you the most? Comment below! 👇\n\n"
        f"{' '.join(hashtags[:5])}"
    )
    ig_qa: dict[str, Any] = {}
    try:
        from strategy_tools import run_ig_quality_gate

        ig_qa = run_ig_quality_gate(title, caption, hashtags, channel_id=str(ch.get("channel_id") or "hq"))
        title = ig_qa.get("cleaned_title") or title
        caption = ig_qa.get("ig_caption") or caption
        hashtags = ig_qa.get("ig_hashtags") or hashtags[:5]
    except Exception:
        ig_qa = {}

    return {
        "title": title,
        "manual_mode": True,
        "preset": {
            "keyword1": keyword1,
            "topic": topic,
            "topicColor": topic_color,
            "engagement_bait": eng_bait,
            "search_queries": [],
            "ai_hook_prompt": "",
        },
        "meeting_directives": {
            "strategy_sourced": bool(style_notes),
            "rio_visual_criteria": "",
            "rio_avoid": "",
            "denver_pacing_notes": style_notes,
        },
        "hook_strategy": {
            "primary_method": "manual_owner_hook" if manual_spec.get("hook_source") else "manual_5_clips",
            "omni_prompt": "",
        },
        "caption": caption,
        "ig_caption": ig_qa.get("ig_caption") or caption,
        "hashtags": hashtags[:5],
        "ig_qa": ig_qa,
        "engagement_bait_numbering": eng_bait,
        "strict_clip_count": 5,
    }


def build_creative_brief(bus: StudioBus, ch: dict[str, Any], custom_direction: str | None = None) -> dict[str, Any]:
    preset = invent_creative_concept(bus, ch, custom_direction=custom_direction)
    title = f"Ranking {preset['keyword1']} {preset['topic']} Moments"

    hashtags = list(ch["publishing"].get("hashtags", ["#cats", "#funnycats", "#shorts"]))
    topic_tag = "#" + "".join(preset["topic"].lower().split())
    if topic_tag not in hashtags:
        hashtags.insert(0, topic_tag)

    caption = (
        f"{title} 😂🐾\n\n"
        f"Wait till you see #1... which clip broke you the most? Comment below! 👇\n\n"
        f"{' '.join(hashtags[:5])}"
    )
    ig_qa: dict[str, Any] = {}
    try:
        from strategy_tools import run_ig_quality_gate

        ig_qa = run_ig_quality_gate(title, caption, hashtags, channel_id=str(ch.get("channel_id") or "hq"))
        title = ig_qa.get("cleaned_title") or title
        caption = ig_qa.get("ig_caption") or caption
        hashtags = ig_qa.get("ig_hashtags") or hashtags[:5]
    except Exception:
        ig_qa = {}

    skill_audit = run_content_creator_seo_check(
        caption,
        primary_keyword=f"{preset['topic']} moments",
        secondary_csv="funny cats,ranking shorts,viral cat",
    )

    return {
        "title": title,
        "preset": preset,
        "hook_strategy": {
            "primary_method": "human_to_cat_character_swap_or_weird_ai_skit",
            "model_video": "Omni 1.2 Flash",
            "model_image": "Nano Banana 2.1",
            "omni_prompt": preset["ai_hook_prompt"],
            "allow_viral_wildcard_hook": True,
        },
        "caption": caption,
        "ig_caption": ig_qa.get("ig_caption") or caption,
        "hashtags": hashtags[:5],
        "ig_qa": ig_qa,
        "engagement_bait_numbering": bool(ch["remotion"].get("engagementBait", True)),
        "strict_clip_count": 5,
        "content_creator_skill_audit": skill_audit,
    }


def _call_flow_mcp(tool_name: str, arguments: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """Invoke the External Google Flow Studio via its real local MCP server (JSON-RPC 2.0 over stdio)."""
    mcp_script = AGENTS_DIR.parent / "mcp" / "flow_mcp_server.py"
    reqs = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": tool_name, "arguments": arguments}},
    ]
    payload_str = "\n".join(json.dumps(r, ensure_ascii=False) for r in reqs) + "\n"
    proc = subprocess.run(
        [sys.executable, str(mcp_script)],
        input=payload_str,
        capture_output=True,
        text=True,
        timeout=300,
    )
    for line in reversed(proc.stdout.splitlines()):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            msg = json.loads(line)
            if msg.get("id") == 2 and "result" in msg:
                res_obj = msg["result"]
                content = res_obj.get("content", [])
                if content and content[0].get("text"):
                    txt = content[0]["text"]
                    try:
                        parsed = json.loads(txt)
                    except Exception:
                        parsed = {"ok": False, "error": txt}
                    if parsed.get("paused_quota"):
                        return EXIT_QUOTA_PAUSED, parsed
                    return (0 if parsed.get("ok") else 1), parsed
        except Exception:
            continue
    return 1, {"ok": False, "error": (proc.stderr or proc.stdout)[-400:] or "Flow MCP call failed"}


def _dispatch_worker(script_name: str, args: list[str], result_file: Path) -> tuple[int, dict[str, Any]]:
    """Run a single specialist worker in its own strictly isolated Python subprocess."""
    cmd = [sys.executable, str(AGENTS_DIR / script_name), *args]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    payload: dict[str, Any] = {}
    if result_file.exists():
        try:
            payload = json.loads(result_file.read_text(encoding="utf-8"))
        except Exception:
            payload = {"raw": result_file.read_text(encoding="utf-8", errors="replace")[-500:]}
    elif proc.stdout.strip():
        brace = proc.stdout.rfind("{")
        if brace != -1:
            try:
                payload = json.loads(proc.stdout[brace:])
            except Exception:
                payload = {"stdout": proc.stdout[-500:]}
    if not payload and proc.stderr.strip():
        payload = {"ok": False, "error": proc.stderr[-500:]}
    return proc.returncode, payload


def coordinate_channel_job(ticket: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    cfg = load_studio_config()
    ch = get_channel_config(ticket["channel"])
    bus = StudioBus()

    job_id = ticket["job_id"]
    run_date = ticket.get("run_date", date.today().isoformat())
    custom_direction = ticket.get("custom_direction")
    manual_spec = ticket.get("manual_spec")
    custom_hook_raw = ticket.get("custom_hook_path")
    custom_hook_path = Path(str(custom_hook_raw).strip().strip('"')) if custom_hook_raw and str(custom_hook_raw).strip() else None
    if custom_hook_path and not custom_hook_path.exists():
        bus.emit(AGENT_ID, CHANNEL_ID, ROLE, STATION, "error", f"Custom hook file not found: {custom_hook_path}")
        return 1, {"ok": False, "stage": "brief", "error": f"Custom hook file not found: {custom_hook_path}"}
    dry_run = bool(ticket.get("dry_run", False))
    use_flow = bool(ticket.get("use_flow", False)) and custom_hook_path is None and not manual_spec
    live_publish = bool(ticket.get("live_publish", False))
    skip_publish = bool(ticket.get("skip_publish", False))
    simulate_quota_at = ticket.get("simulate_quota_at")

    # Resume checkpoint if present
    checkpoint: dict[str, Any] = dict(ticket.get("checkpoint") or {})
    completed = set(checkpoint.get("completed_stages", []))

    # --- STAGE 1: Content Creator Advisor (Berlin) builds Manual Brief, Meeting Brief, or Auto Brief ---
    if "brief" not in completed:
        if manual_spec:
            brief = build_manual_brief(ch, manual_spec)
            bus.emit(AGENT_ID, CHANNEL_ID, ROLE, STATION, "working", f"Manual Mode: executing owner brief '{brief['title']}'...", progress=0.14)
        elif ticket.get("approved_brief"):
            brief = ticket["approved_brief"]
            bus.emit(AGENT_ID, CHANNEL_ID, ROLE, STATION, "working", f"Executing Meeting-approved brief: '{brief['title']}'...", progress=0.14)
        else:
            bus.emit(AGENT_ID, CHANNEL_ID, ROLE, STATION, "working", f"Inventing fresh creative concept for {ch['display_name']}...", progress=0.12)
            brief = build_creative_brief(bus, ch, custom_direction=custom_direction)
        checkpoint["brief"] = brief
        completed.add("brief")
        checkpoint["completed_stages"] = sorted(completed)
        bus.save_checkpoint(job_id, ch["channel_id"], run_date, brief["title"], "scraping", checkpoint)
    else:
        brief = checkpoint["brief"]

    title = brief["title"]
    preset = brief["preset"]

    # Determine Clip #1 opener mode per user mandate:
    # - AI hook is OFF by default (5/5 REAL visually-verified viral cat clips!).
    # - If the user explicitly supplies their own hook video (`custom_hook_path`), Rio scrapes 4 real clips
    #   and Denver puts the user's hook in Clip #1 Opener (`4.`, slot 4).
    ai_trend_hook = bool(ticket.get("ai_trend_hook", False)) and custom_hook_path is None
    need_separate_opener = (custom_hook_path is not None) or use_flow or ai_trend_hook
    needed_real_clips = 4 if need_separate_opener else 5

    # --- STAGE 2: Dispatch Channel Office SCRAPER (strictly TikTok, IG, Reddit, X — 100% REAL CATS, viral ranked!) ---
    if "scraper" not in completed:
        bus.emit(
            AGENT_ID,
            CHANNEL_ID,
            ROLE,
            STATION,
            "working",
            f"Delegating {needed_real_clips} REAL viral cat clips (TT/IG/Reddit/X) to {ch['slug']}-scraper...",
            progress=0.25,
        )
        if simulate_quota_at == "scraper":
            paused = bus.pause_company_for_quota(job_id, ch["channel_id"], run_date, title, "scraper", checkpoint, "Simulated scraper usage limit")
            return EXIT_QUOTA_PAUSED, paused

        vidiq_ctx: dict[str, Any] | None = None
        if VIDIQ_RESEARCH_PATH.exists():
            try:
                vidiq_ctx = json.loads(VIDIQ_RESEARCH_PATH.read_text(encoding="utf-8"))
            except Exception:
                vidiq_ctx = None

        if manual_spec:
            scrape_ticket = write_ticket(
                job_id,
                "advisor_to_scraper",
                {
                    "job_id": job_id,
                    "channel": ch["slug"],
                    "manual_mode": True,
                    "clip_sources": list(manual_spec.get("clip_urls") or []),
                    "hook_source": manual_spec.get("hook_source"),
                    "dry_run": dry_run,
                },
            )
        else:
            scrape_ticket = write_ticket(
                job_id,
                "advisor_to_scraper",
                {
                    "job_id": job_id,
                    "channel": ch["slug"],
                    "preset": preset,
                    "needed_normal": needed_real_clips,
                    "sources": ch["scraping"]["sources"],
                    "vidiq_context": vidiq_ctx,
                    "meeting_directives": brief.get("meeting_directives"),
                    "dry_run": dry_run,
                },
            )
        bus.send_dept_message(
            "strategy",
            "Luke",
            "scouting",
            "SIMO",
            "brief",
            f"Dispatched '{title}' brief ({needed_real_clips} clips) -> Scouting Dept",
            job_id=job_id,
            payload={"channel": ch["slug"], "topic": preset.get("topic")},
        )
        scrape_out = scrape_ticket.parent / "scraper_result.json"
        rc, scrape_res = _dispatch_worker("scraper_agent.py", ["--ticket", str(scrape_ticket), "--out", str(scrape_out)], scrape_out)
        if rc == EXIT_QUOTA_PAUSED or scrape_res.get("paused_quota"):
            paused = bus.pause_company_for_quota(job_id, ch["channel_id"], run_date, title, "scraper", checkpoint, scrape_res.get("error", "Scraper quota limit"))
            return EXIT_QUOTA_PAUSED, paused
        if rc != 0 or not scrape_res.get("ok"):
            # Auto-pivot ONCE in Automatic Mode when a narrow topic is flooded with AI slop or low real-clip supply!
            if not manual_spec and not dry_run:
                failed_topic = str(preset.get("topic") or "").lower()
                recent_titles = " ".join(
                    str(j.get("title") or "").lower()
                    for j in (bus.get_snapshot().get("recent_jobs") or [])[:6]
                    if j.get("channel_id") == ch.get("channel_id")
                )
                niche_low = str(ch.get("niche") or "").lower()
                is_all_animals = ("all animal" in niche_low) or ("animal" in niche_low and "cat" not in niche_low)
                if is_all_animals:
                    fallback_pool = [
                        ("Funniest", "Dog Fail", "#FF9F1C", ["funny dog fail real", "clumsy dog jump fail", "dog funny moments viral"]),
                        ("Wildest", "Animal Fail", "#00E5FF", ["funny animal fails caught on camera", "hilarious animals real", "funny pets chaos"]),
                        ("Sneakiest", "Raccoon Heist", "#A855F7", ["sneaky raccoon stealing food", "funny raccoon caught on camera", "raccoon chaos real"]),
                        ("Smartest", "Clever Animal", "#10B981", ["smart dog opens door funny", "clever animals caught on camera", "genius pet moments"]),
                        ("Craziest", "Wild Animal", "#FFE600", ["funny wild animals caught on camera", "crazy animal reaction real", "funny bird duck chaos"]),
                    ]
                else:
                    fallback_pool = [
                        ("Sneakiest", "Cat Heist", "#FF9F1C", ["sneaky cat stealing food", "cat heist funny", "mischievous cat caught"]),
                        ("Wildest", "Orange Cat", "#FFE600", ["orange cat behavior funny", "crazy orange cat viral", "orange cat chaos"]),
                        ("Craziest", "Cat Jump", "#A855F7", ["cat crazy jump parkour", "cat jumping high fail", "ninja cat jump"]),
                        ("Funniest", "Cat Fail", "#00E5FF", ["funny cat fail viral", "cat jumping fail funny", "clumsy cat funny"]),
                        ("Spiciest", "Grumpy Cat", "#F43F5E", ["angry cat slap funny", "spicy cat attitude", "grumpy cat reaction"]),
                    ]
                pick = next(
                    (f for f in fallback_pool if f[1].lower() != failed_topic and f[1].lower() not in recent_titles),
                    next((f for f in fallback_pool if f[1].lower() != failed_topic), fallback_pool[0]),
                )
                kw1, new_topic, new_color, new_queries = pick
                preset = {
                    "keyword1": kw1,
                    "topic": new_topic,
                    "topicColor": new_color,
                    "search_queries": new_queries,
                    "ai_hook_prompt": "",
                }
                title = f"Ranking {kw1} {new_topic} Moments"
                brief["title"] = title
                brief["preset"] = preset
                bus.emit(
                    AGENT_ID,
                    CHANNEL_ID,
                    ROLE,
                    STATION,
                    "working",
                    f"Low real-clip supply on '{failed_topic}' — pivoting SIMO to '{title}'...",
                    progress=0.32,
                )
                retry_ticket = write_ticket(
                    job_id,
                    "advisor_to_scraper_retry",
                    {
                        "job_id": job_id,
                        "channel": ch["slug"],
                        "preset": preset,
                        "needed_normal": needed_real_clips,
                        "sources": ch["scraping"]["sources"],
                        "vidiq_context": vidiq_ctx,
                        "meeting_directives": None,
                        "dry_run": dry_run,
                    },
                )
                retry_out = retry_ticket.parent / "scraper_result_retry.json"
                rc, scrape_res = _dispatch_worker("scraper_agent.py", ["--ticket", str(retry_ticket), "--out", str(retry_out)], retry_out)
                if rc == EXIT_QUOTA_PAUSED or scrape_res.get("paused_quota"):
                    paused = bus.pause_company_for_quota(job_id, ch["channel_id"], run_date, title, "scraper", checkpoint, scrape_res.get("error", "Scraper quota limit"))
                    return EXIT_QUOTA_PAUSED, paused

        if rc != 0 or not scrape_res.get("ok"):
            bus.emit(AGENT_ID, CHANNEL_ID, ROLE, STATION, "error", f"{ch['slug']}-scraper could not gather {needed_real_clips} topic-matched real clips")
            return 1, {"ok": False, "stage": "scraper", "job_id": job_id, "title": title, "scraper": scrape_res}

        # Post-scrape Relativity Check (ONLY for automatic scraping — never override owner's Manual Mode title!)
        matched_cnt = int(scrape_res.get("topic_matched_count", len(scrape_res.get("normal_clips", []))))
        total_got = len(scrape_res.get("normal_clips", []))
        if not manual_spec and not dry_run and total_got > 0 and matched_cnt < max(1, total_got - 1):
            niche_low = str(ch.get("niche") or "").lower()
            is_all_animals = ("all animal" in niche_low) or ("animal" in niche_low and "cat" not in niche_low)
            preset["topic"] = "Animal Fail" if is_all_animals else "Cat Fail"
            preset["topicColor"] = "#00E5FF"
            title = f"Ranking {preset['keyword1']} {preset['topic']} Moments"
            brief["title"] = title
            brief["preset"] = preset

        checkpoint["scraper"] = scrape_res
        completed.add("scraper")
        checkpoint["completed_stages"] = sorted(completed)
        bus.save_checkpoint(job_id, ch["channel_id"], run_date, title, "ai_hook", checkpoint)
    else:
        scrape_res = checkpoint["scraper"]

    # --- STAGE 3: External Shared AI STUDIO via MCP (`google-flow-studio`) ONLY when AI opener is requested! ---
    if "ai_hook" not in completed:
        if simulate_quota_at == "flow":
            paused = bus.pause_company_for_quota(job_id, ch["channel_id"], run_date, title, "ai_hook", checkpoint, "Simulated Google Flow credit/usage limit")
            return EXIT_QUOTA_PAUSED, paused

        ai_hook_clip = None
        flow_res: dict[str, Any] = {"ok": True, "skipped": True, "reason": "All-real 5-clip mode (AI hook disabled by default)"}

        if manual_spec and scrape_res.get("hook_clip"):
            ai_hook_clip = scrape_res["hook_clip"]
            flow_res = {"ok": True, "mode": "manual_owner_hook", "clip": ai_hook_clip.get("source_url")}
        elif custom_hook_path is not None:
            ai_hook_clip = {
                "clip_uid": f"custom_hook:{custom_hook_path.stem}:{int(custom_hook_path.stat().st_mtime)}",
                "platform": "custom_hook",
                "source_url": str(custom_hook_path),
                "uploader": "user_provided",
                "title": custom_hook_path.stem,
                "local_path": str(custom_hook_path),
                "trimStartSec": 0.0,
                "durationSec": 5.5,
                "label": "Opener",
                "emoji": "🔥",
                "zoom": 1.0,
                "is_ai_hook": False,
                "is_custom_hook": True,
            }
            flow_res = {"ok": True, "mode": "user_custom_hook", "clip": str(custom_hook_path)}
        elif use_flow:
            bus.send_dept_message(
                "strategy",
                "Luke",
                "ai_lab",
                "Flow",
                "brief",
                f"Requested Clip #1 AI Hook for '{title}' -> AI Lab",
                job_id=job_id,
            )
            bus.emit(
                AGENT_ID,
                CHANNEL_ID,
                ROLE,
                STATION,
                "working",
                "Calling External Google Flow MCP (Flow / Omni 1.2) to generate Clip #1 AI trend hook...",
                progress=0.45,
            )
            hook_out_path = Path(cfg["downloads_dir"]) / "shared_ai" / f"{job_id}_omni_hook.mp4"
            flow_aspect = str(ticket.get("flow_aspect", "9:16"))
            flow_duration_sec = int(ticket.get("flow_duration_sec", 5))
            flow_count = str(ticket.get("flow_count", "x1"))
            flow_resolution = str(ticket.get("flow_resolution", "720p"))
            rc, flow_res = _call_flow_mcp(
                "flow_generate_video_omni",
                {
                    "prompt": brief["hook_strategy"]["omni_prompt"],
                    "requesting_channel": ch["slug"],
                    "aspect": flow_aspect,
                    "duration_sec": flow_duration_sec,
                    "count": flow_count,
                    "resolution": flow_resolution,
                    "submode": "Ingredients",
                    "output_path": str(hook_out_path),
                    "dry_run": dry_run,
                },
            )
            if rc == EXIT_QUOTA_PAUSED or flow_res.get("paused_quota"):
                paused = bus.pause_company_for_quota(job_id, ch["channel_id"], run_date, title, "ai_hook", checkpoint, flow_res.get("error", "Google Flow quota limit"))
                return EXIT_QUOTA_PAUSED, paused
            if rc != 0 or not flow_res.get("ok"):
                bus.emit(AGENT_ID, CHANNEL_ID, ROLE, STATION, "error", "Shared Flow Studio MCP failed to generate AI hook")
                return 1, {"ok": False, "stage": "ai_hook", "job_id": job_id, "title": title, "flow": flow_res}

            if not dry_run and hook_out_path.exists():
                ai_hook_clip = {
                    "clip_uid": f"google_flow:{job_id}",
                    "platform": "google_flow",
                    "source_url": flow_res.get("project_url", "https://flow.google.com/"),
                    "uploader": "shared-flow-agent",
                    "title": f"Omni Hook: {preset['topic']}",
                    "local_path": str(hook_out_path),
                    "trimStartSec": 0.0,
                    "durationSec": 4.8,
                    "label": "Wild",
                    "emoji": "🤯",
                    "zoom": 1.0,
                    "is_ai_hook": True,
                }
        elif ai_trend_hook:
            pool_dir = Path(ch["scraping"].get("ai_hook_pool_dir", ""))
            if pool_dir.exists():
                for mp4 in sorted(pool_dir.glob("*ai*.mp4")):
                    uid = f"local_ai:{mp4.stem}"
                    if not bus.is_clip_used(ch["channel_id"], uid):
                        ai_hook_clip = {
                            "clip_uid": uid,
                            "platform": "local_ai",
                            "source_url": str(mp4),
                            "uploader": "trend_ai_vault",
                            "title": mp4.stem,
                            "local_path": str(mp4),
                            "trimStartSec": 0.3 if "dance" in mp4.stem.lower() else 0.0,
                            "durationSec": 4.5,
                            "label": "Dancing" if "dance" in mp4.stem.lower() else "Prank",
                            "emoji": "🕺" if "dance" in mp4.stem.lower() else "🤯",
                            "zoom": 1.07 if "vs dog" in mp4.stem.lower() else 1.0,
                            "is_ai_hook": True,
                        }
                        flow_res = {"ok": True, "mode": "trend_ai_vault", "clip": mp4.name}
                        break

        # If all-real mode (or no local AI hook available), promote the #1 highest-viral REAL clip as Clip #1 opener!
        normal_list = list(scrape_res.get("normal_clips", []))
        if ai_hook_clip is None and len(normal_list) == 5:
            ai_hook_clip = {**normal_list[0], "is_ai_hook": False}
            scrape_res["normal_clips"] = normal_list[1:]

        checkpoint["flow"] = flow_res
        checkpoint["ai_hook_clip"] = ai_hook_clip
        completed.add("ai_hook")
        checkpoint["completed_stages"] = sorted(completed)
        bus.save_checkpoint(job_id, ch["channel_id"], run_date, title, "editor", checkpoint)
    else:
        flow_res = checkpoint["flow"]
        ai_hook_clip = checkpoint.get("ai_hook_clip")

    # --- STAGE 4: Dispatch Channel Office EDITOR (Remotion 5-clip render + QC) ---
    if "editor" not in completed:
        bus.emit(AGENT_ID, CHANNEL_ID, ROLE, STATION, "working", f"Delegating 5-clip Remotion assembly to {ch['slug']}-editor...", progress=0.68)
        editor_ticket = write_ticket(
            job_id,
            "advisor_to_editor",
            {
                "job_id": job_id,
                "channel": ch["slug"],
                "preset": preset,
                "video_title": title,
                "ai_hook": ai_hook_clip,
                "normal_clips": scrape_res.get("normal_clips", []),
                "meeting_directives": brief.get("meeting_directives"),
                "dry_run": dry_run,
            },
        )
        editor_out = editor_ticket.parent / "editor_result.json"
        rc, editor_res = _dispatch_worker("editor_agent.py", ["--ticket", str(editor_ticket), "--out", str(editor_out)], editor_out)
        if rc == EXIT_QUOTA_PAUSED or editor_res.get("paused_quota"):
            paused = bus.pause_company_for_quota(job_id, ch["channel_id"], run_date, title, "editor", checkpoint, editor_res.get("error", "Editor quota limit"))
            return EXIT_QUOTA_PAUSED, paused
        if rc != 0 or not editor_res.get("ok"):
            bus.emit(AGENT_ID, CHANNEL_ID, ROLE, STATION, "error", f"{ch['slug']}-editor failed")
            return 1, {"ok": False, "stage": "editor", "job_id": job_id, "title": title, "editor": editor_res}

        checkpoint["editor"] = editor_res
        completed.add("editor")
        checkpoint["completed_stages"] = sorted(completed)
        bus.save_checkpoint(job_id, ch["channel_id"], run_date, title, "publisher", checkpoint)
    else:
        editor_res = checkpoint["editor"]

    # --- STAGE 5: Dispatch Channel Office PUBLISHER (YT / TikTok / IG / FB) ---
    if skip_publish:
        pub_res = {"ok": True, "skipped": True}
    elif "publisher" not in completed:
        bus.emit(AGENT_ID, CHANNEL_ID, ROLE, STATION, "working", f"Delegating 4-platform upload to {ch['slug']}-publisher...", progress=0.86)
        pub_video = editor_res.get("output_mp4") or str(Path(cfg["output_dir"]) / "test-01-lona-cat-fail.mp4")
        if dry_run and not Path(pub_video).exists():
            pub_video = str(Path(cfg["output_dir"]) / "test-01-lona-cat-fail.mp4")

        pub_ticket = write_ticket(
            job_id,
            "advisor_to_publisher",
            {
                "job_id": job_id,
                "channel": ch["slug"],
                "video_path": pub_video,
                "expected_sha256": editor_res.get("output_sha256"),
                "title": title,
                "caption": brief["caption"],
                "platforms": ch["publishing"]["platforms"],
                "draft_mode": not live_publish,
                "dry_run": dry_run,
            },
        )
        pub_out = pub_ticket.parent / "publisher_result.json"
        rc, pub_res = _dispatch_worker("publisher_agent.py", ["--ticket", str(pub_ticket), "--out", str(pub_out)], pub_out)
        if rc == EXIT_QUOTA_PAUSED or pub_res.get("paused_quota"):
            paused = bus.pause_company_for_quota(job_id, ch["channel_id"], run_date, title, "publisher", checkpoint, pub_res.get("error", "Publisher rate limit"))
            return EXIT_QUOTA_PAUSED, paused

        checkpoint["publisher"] = pub_res
        if pub_res.get("ok"):
            completed.add("publisher")
            checkpoint["completed_stages"] = sorted(completed)
    else:
        pub_res = checkpoint["publisher"]

    overall_ok = bool(editor_res.get("ok") and pub_res.get("ok"))
    bus.save_checkpoint(
        job_id,
        ch["channel_id"],
        run_date,
        title,
        "completed" if overall_ok else "attention",
        checkpoint,
        status="completed" if overall_ok else "attention",
    )
    bus.emit(
        AGENT_ID,
        CHANNEL_ID,
        ROLE,
        STATION,
        "done" if overall_ok else "warning",
        f"Completed supervision of '{title}' for {ch['display_name']} -> reporting to CEO",
        progress=1.0,
    )

    return (
        0 if overall_ok else 1,
        {
            "ok": overall_ok,
            "job_id": job_id,
            "channel": ch["slug"],
            "display_name": ch["display_name"],
            "title": title,
            "brief": brief,
            "scraper": scrape_res,
            "flow": flow_res,
            "editor": editor_res,
            "publisher": pub_res,
        },
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Content Creator Advisor Agent (strategy & isolated worker delegation).")
    parser.add_argument("--ticket", type=Path, required=True, help="JSON Handoff Ticket from CEO")
    parser.add_argument("--out", type=Path, required=True, help="Output JSON report back to CEO")
    args = parser.parse_args()

    ticket = json.loads(args.ticket.read_text(encoding="utf-8"))
    rc, res = coordinate_channel_job(ticket)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
