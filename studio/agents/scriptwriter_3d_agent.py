#!/usr/bin/env python3
"""
SCRIPT-3D — Channel 3 Viral 3D Story & Multi-Part Scriptwriter Agent (`scriptwriter_3d_agent.py`).

Lives inside the 3D Animation Department (`3d_animation`) right beside `CLAUDE-3D`.
Responsibilities:
  1. Invents fresh, scroll-stopping "In this town..." / "In this world..." story premises
     starring Channel 3's single recurring blocky 3D hero character (same face, hair & skin).
  2. Writes high-engagement scripts across funny, cringe, sad, dark-twist, and polarizing tones.
  3. Defaults to 2-part or 3-part serialized stories (plus 1-part standalones) with interactive
     Comment Option A / Option B endings whose winning comments directly drive Part 2 & Part 3!
  4. Produces Blender-ready shot-by-shot visual beats (`1.8s–3.2s` holds, hero expression decal,
     camera angle, set/prop/VFX cues) and hands them off cleanly via `StudioBus` to `CLAUDE-3D`.
  5. Enforces Humanizer anti-AI-slop rules and the permanent NEVER USE REDDIT rule.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

AGENTS_DIR = Path(__file__).resolve().parent
STUDIO_DIR = AGENTS_DIR.parent
STATE_DIR = STUDIO_DIR / "state"
OUTPUT_SCRIPTS_DIR = STUDIO_DIR / "output" / "channel3" / "scripts"
SERIES_STATE_PATH = STATE_DIR / "ch3_series.json"
CHARACTER_STATE_PATH = STATE_DIR / "ch3_character.json"

sys.path.insert(0, str(AGENTS_DIR))
from bus import StudioBus, load_studio_config  # noqa: E402
from vision_brain import (  # noqa: E402
    DEFAULT_VISION_MODEL,
    _extract_json_payload,
    _run_backend,
    detect_backend,
    ensure_agent_onboarded,
)

DEFAULT_CHARACTER_OPTIONS: list[dict[str, str]] = [
    {
        "option": "1",
        "name": "Milo",
        "vibe": "Relatable Deadpan Town Kid",
        "hair": "Messy spiky chestnut-brown 3D hair",
        "skin": "Crimson-red zip hoodie over white tee with bright yellow lightning badge, dark navy blocky pants, white/red sneakers",
    },
    {
        "option": "2",
        "name": "Kai",
        "vibe": "High-Contrast Street Rebel",
        "hair": "Vibrant bright ginger-orange spiky 3D hair",
        "skin": "Royal-teal & cobalt varsity jacket with cream sleeves and golden star patch, charcoal pants, white/orange sneakers",
    },
    {
        "option": "3",
        "name": "Leo",
        "vibe": "Expressive Comedy/Sad Underdog",
        "hair": "Fluffy parted jet-black 3D hair under a sunny mustard-yellow ribbed beanie",
        "skin": "Cozy dark-indigo hoodie with white drawstrings and smiling-ghost chest badge, blue blocky jeans, off-white/yellow sneakers",
    },
    {
        "option": "4",
        "name": "Zack",
        "vibe": "Sleek Deadpan Twist Hero",
        "hair": "Windswept dark-charcoal/midnight-blue 3D hair + thin dark glasses + tiny cheek bandage",
        "skin": "Black-and-electric-cyan colorblock hoodie with white crescent-spark emblem, dark slate cargo pants, black/cyan sneakers",
    },
]

_AI_CLICHE_PATTERNS = (
    (r"\s*—\s*", ", "),
    (r"\s*–\s*", ", "),
    (r"\b[Ll]ittle did I know,?\s*", ""),
    (r"\b[Ii]n a world where\b", "In this world,"),
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _atomic_write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _clean_humanizer_text(text: str) -> str:
    out = (text or "").strip()
    for pat, repl in _AI_CLICHE_PATTERNS:
        out = re.sub(pat, repl, out)
    return re.sub(r"\s{2,}", " ", out).strip()


def _load_series_db() -> dict[str, Any]:
    if SERIES_STATE_PATH.exists():
        try:
            data = json.loads(SERIES_STATE_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {"series": {}}


def _save_series_db(db: dict[str, Any]) -> None:
    _atomic_write_json(SERIES_STATE_PATH, db)


def get_hero_character() -> dict[str, Any]:
    if CHARACTER_STATE_PATH.exists():
        try:
            data = json.loads(CHARACTER_STATE_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("name"):
                return data
        except Exception:
            pass
    return {
        "locked": False,
        "name": "TBD (Awaiting Owner Choice)",
        "skin": "Pick Option 1 (Milo), Option 2 (Kai), Option 3 (Leo), or Option 4 (Zack)",
        "options": DEFAULT_CHARACTER_OPTIONS,
    }


def set_hero_character(
    name: str,
    skin: str,
    *,
    hair: str = "",
    vibe: str = "",
    reference_image: str = "",
) -> dict[str, Any]:
    """Lock the winning recurring Channel 3 hero character across backend state & Obsidian."""
    record = {
        "locked": True,
        "name": name.strip(),
        "hair": hair.strip(),
        "skin": skin.strip(),
        "vibe": vibe.strip(),
        "reference_image": reference_image.strip(),
        "locked_at": _utc_now(),
    }
    _atomic_write_json(CHARACTER_STATE_PATH, record)

    # Sync locked hero spec into Obsidian channel doc so SCRIPT-3D & CLAUDE-3D both see it
    try:
        vault_str = load_studio_config().get("obsidian_vault") or ""
        if vault_str:
            ch_doc = Path(vault_str) / "studio" / "channels" / "channel-03-3d-story.md"
            if ch_doc.exists():
                body = ch_doc.read_text(encoding="utf-8")
                marker = "## Main Recurring Hero Character"
                next_h = "## Format & Publishing Preferences"
                if marker in body and next_h in body:
                    pre = body.split(marker, 1)[0]
                    post = body.split(next_h, 1)[1]
                    hero_block = (
                        f"{marker}\n"
                        f"- **Status:** LOCKED ({record['locked_at']})\n"
                        f"- **Hero Name:** **{record['name']}**\n"
                        f"- **Vibe:** {record['vibe'] or 'Recurring blocky R6 3D protagonist'}\n"
                        f"- **Hair & Face:** {record['hair'] or 'Consistent sculpted 3D hair + swappable 2D face decals'}\n"
                        f"- **Signature Skin / Outfit:** {record['skin']}\n"
                        + (f"- **Approved Concept Reference:** `{record['reference_image']}`\n" if record["reference_image"] else "")
                        + "- **Consistency Lock:** Exact same face proportions, blocky R6 silhouette, hair mesh, name, and signature outfit skin in EVERY episode (swappable 2D facial expression decals only).\n\n"
                    )
                    ch_doc.write_text(pre + hero_block + next_h + post, encoding="utf-8")
    except Exception:
        pass
    return {"ok": True, "character": record}


def get_channel3_state() -> dict[str, Any]:
    db = _load_series_db()
    series_list = sorted(
        (db.get("series") or {}).values(),
        key=lambda x: str(x.get("updated_at") or ""),
        reverse=True,
    )
    return {
        "ok": True,
        "agent_id": "scriptwriter-3d",
        "agent_name": "SCRIPT-3D",
        "character": get_hero_character(),
        "series_count": len(series_list),
        "series": series_list[:20],
        "scripts_dir": str(OUTPUT_SCRIPTS_DIR),
    }


def _render_screenplay_markdown(series: dict[str, Any], episode: dict[str, Any]) -> str:
    hero = get_hero_character()
    shots = episode.get("shots") or []
    lines = [
        f"# {episode.get('title', 'Untitled 3D Story')} — Part {episode.get('part_number', 1)}/{series.get('total_parts', 2)}",
        "",
        f"- **Series ID:** `{series.get('series_id')}`",
        f"- **Hero Character:** {hero.get('name')} ({hero.get('skin')})",
        f"- **Opener Anchor:** `{series.get('opener')}` | **Tone:** `{episode.get('tone')}` | **Ending Mode:** `{episode.get('ending_mode')}`",
        f"- **Target Duration:** ~{episode.get('estimated_duration_sec', 110)}s | **Total Shots:** {len(shots)}",
        f"- **IG/YT Caption:** {episode.get('social_caption', '')}",
        "",
        "## Spoken Voiceover Script",
        episode.get("voiceover_script", ""),
        "",
        "## Ending Engagement Hook / Audience Vote",
        episode.get("ending_cta", ""),
        "",
    ]
    choices = episode.get("audience_choices") or {}
    if choices:
        lines.append(f"- **Option A:** {choices.get('A', '')}")
        lines.append(f"- **Option B:** {choices.get('B', '')}")
        lines.append("")
    lines.append("## Shot-by-Shot Storyboard for CLAUDE-3D (Blender 5.3)")
    lines.append("| # | Time | Spoken Line | Expression | Camera | Set & Action / VFX |")
    lines.append("| --- | --- | --- | --- | --- | --- |")
    for idx, sh in enumerate(shots, 1):
        t = str(sh.get("time_range") or f"{sh.get('duration_sec', 2.2)}s")
        spoken = str(sh.get("spoken_line") or "").replace("|", "/")
        expr = str(sh.get("hero_expression") or "deadpan")
        cam = str(sh.get("camera") or "medium front")
        vis = str(sh.get("visual_action") or "").replace("|", "/")
        lines.append(f"| {idx} | {t} | {spoken} | `{expr}` | {cam} | {vis} |")
    lines.append("")
    return "\n".join(lines)


def _save_episode_files(series: dict[str, Any], episode: dict[str, Any]) -> tuple[Path, Path]:
    OUTPUT_SCRIPTS_DIR.mkdir(parents=True, exist_ok=True)
    sid = series["series_id"]
    pnum = int(episode.get("part_number", 1))
    json_fp = OUTPUT_SCRIPTS_DIR / f"{sid}_part{pnum}.json"
    md_fp = OUTPUT_SCRIPTS_DIR / f"{sid}_part{pnum}.md"
    _atomic_write_json(json_fp, {"series": {k: v for k, v in series.items() if k != "parts"}, "episode": episode})
    md_fp.write_text(_render_screenplay_markdown(series, episode), encoding="utf-8")
    return json_fp, md_fp


def _invoke_scriptwriter_llm(prompt: str, *, timeout_sec: int = 150) -> dict[str, Any]:
    backend = detect_backend()
    onb = ensure_agent_onboarded("scriptwriter_3d")
    resume_id = onb.get("conversation_id") if backend in ("agy", "claude") else None
    _, raw = _run_backend(
        backend,
        prompt,
        agent_key="scriptwriter_3d",
        model=DEFAULT_VISION_MODEL,
        resume_id=resume_id,
        timeout_sec=timeout_sec,
    )
    parsed = _extract_json_payload(raw)
    if not isinstance(parsed, dict):
        raise ValueError(f"SCRIPT-3D returned non-JSON output: {raw[:260]}")
    return parsed


def generate_story_script(
    *,
    concept: str = "",
    opener: str = "in_this_town",
    tone: str = "auto",
    total_parts: int = 2,
    ending_mode: str = "comment_choice_ab",
) -> dict[str, Any]:
    """Generate a brand-new Channel 3 story (Part 1 of 2/3, or 1-part standalone) + Blender shotlist."""
    opener_norm = "in_this_world" if str(opener).strip().lower() in ("in_this_world", "world") else "in_this_town"
    opener_phrase = "In this world," if opener_norm == "in_this_world" else "In this town,"
    parts_n = max(1, min(3, int(total_parts or 2)))
    tone_norm = (tone or "auto").strip().lower()
    ending_norm = (ending_mode or "comment_choice_ab").strip().lower()
    if parts_n == 1 and ending_norm == "comment_choice_ab":
        ending_norm = "polarizing_debate"

    hero = get_hero_character()
    hero_name = hero.get("name") if hero.get("locked") else "our main hero"
    hero_skin = hero.get("skin") or "signature blocky 3D hero skin"

    db = _load_series_db()
    recent_premises = [
        f"- {s.get('title')}: {s.get('premise_rule')}"
        for s in list((db.get("series") or {}).values())[-12:]
    ]

    bus = StudioBus()
    bus.emit(
        "scriptwriter-3d",
        "ch3",
        "scriptwriter_3d",
        "script_3d_desk",
        "working",
        f"Writing Part 1/{parts_n} ({opener_phrase} | {tone_norm})...",
        progress=0.25,
    )

    prompt = f"""Write Part 1 of a {parts_n}-part viral 3D animated vertical Short for Channel 3.
CORE ANCHOR:
- Opening phrase MUST start cleanly with "{opener_phrase}" within the first 2 seconds.
- Recurring Hero Character: {hero_name} ({hero_skin}).
- User requested concept (if empty, invent a fresh high-concept viral rule): {concept or "(INVENT A FRESH UNFORGETTABLE RULE)"}
- Tone: {tone_norm} (if "auto", choose the most engaging blend of funny, cringe, sad, or dark-twist).
- Ending style: {ending_norm}
  * If "comment_choice_ab" (and total_parts > 1): end at peak tension with TWO bold, polarizing choices ("Comment A to ... or Comment B to ... Top comments decide Part 2!").
  * If "cliffhanger": end on a jaw-dropping reveal that forces viewers to comment & follow for Part 2.
  * If "polarizing_debate": end with a sharp moral/relatable question that splits the comments (positive or negative debate).
- NEVER repeat these recent premises:
{chr(10).join(recent_premises) if recent_premises else "- (none yet)"}
- NEVER reference Reddit. Zero AI clichés ("little did I know", "delve", "tapestry"), zero em dashes.
- Short punchy sentences (4 to 12 words each). Target ~220-340 words (~85-130s) for multi-part or ~160-220 words for 1-part.
- Break the entire script into 16 to 28 modular Blender shots (`1.8s–3.5s` each) using reusable sets (`town_square`, `hero_bedroom`, `street`, `supermarket`, `school_hallway`, `park_lake`, `secret_room`, `rooftop`).

Return STRICT JSON ONLY with this exact schema:
{{
  "title": "Short punchy episode title (3-7 words)",
  "premise_rule": "1-sentence summary of the town/world rule",
  "tone": "funny|cringe|sad|twist|polarizing",
  "lighting_mode": "sunny_town|moody_world",
  "estimated_duration_sec": 105,
  "hook_line": "Exact opening 1-2 sentences starting with {opener_phrase}",
  "voiceover_script": "Full clean spoken script from start to finish",
  "ending_cta": "Exact final spoken comment prompt / cliffhanger",
  "audience_choices": {{"A": "Choice A description (empty string if 1-part)", "B": "Choice B description (empty string if 1-part)"}},
  "future_arc_notes": "Brief notes on how Part 2 (and Part 3) escalates for Option A vs Option B",
  "social_caption": "Short punchy IG/YT caption (<= 125 chars, <= 5 hashtags)",
  "shots": [
    {{
      "shot_number": 1,
      "time_range": "0.0s-3.0s",
      "duration_sec": 3.0,
      "set_id": "town_square",
      "spoken_line": "Exact line spoken during this shot",
      "caption_focus_word": "1 punch word",
      "hero_expression": "deadpan|shocked|smirk|sad|cringe|scared|angry",
      "camera": "medium front|slow zoom in|wide town|low angle|close up",
      "visual_action": "Concrete blocky 3D action, prop, NPC reaction, or VFX for CLAUDE-3D"
    }}
  ]
}}"""

    try:
        data = _invoke_scriptwriter_llm(prompt)
    except Exception as exc:
        bus.emit("scriptwriter-3d", "ch3", "scriptwriter_3d", "script_3d_desk", "error", f"Script failed: {str(exc)[:90]}", progress=1.0)
        return {"ok": False, "error": str(exc)}

    series_id = f"ch3-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
    episode = {
        "part_number": 1,
        "title": _clean_humanizer_text(str(data.get("title") or "In This Town Story")),
        "tone": str(data.get("tone") or tone_norm),
        "lighting_mode": str(data.get("lighting_mode") or ("moody_world" if opener_norm == "in_this_world" else "sunny_town")),
        "ending_mode": ending_norm,
        "estimated_duration_sec": int(data.get("estimated_duration_sec") or 105),
        "hook_line": _clean_humanizer_text(str(data.get("hook_line") or "")),
        "voiceover_script": _clean_humanizer_text(str(data.get("voiceover_script") or "")),
        "ending_cta": _clean_humanizer_text(str(data.get("ending_cta") or "")),
        "audience_choices": data.get("audience_choices") if isinstance(data.get("audience_choices"), dict) else {},
        "social_caption": _clean_humanizer_text(str(data.get("social_caption") or "")),
        "shots": data.get("shots") if isinstance(data.get("shots"), list) else [],
        "created_at": _utc_now(),
    }
    series = {
        "series_id": series_id,
        "title": episode["title"],
        "premise_rule": _clean_humanizer_text(str(data.get("premise_rule") or concept)),
        "opener": opener_norm,
        "total_parts": parts_n,
        "completed_parts": 1,
        "status": "awaiting_audience_vote" if parts_n > 1 else "complete",
        "future_arc_notes": _clean_humanizer_text(str(data.get("future_arc_notes") or "")),
        "parts": [episode],
        "created_at": _utc_now(),
        "updated_at": _utc_now(),
    }

    json_fp, md_fp = _save_episode_files(series, episode)
    episode["script_json_path"] = str(json_fp)
    episode["script_md_path"] = str(md_fp)
    db.setdefault("series", {})[series_id] = series
    _save_series_db(db)

    bus.emit(
        "scriptwriter-3d",
        "ch3",
        "scriptwriter_3d",
        "script_3d_desk",
        "done",
        f"Part 1/{parts_n} ready: {episode['title']} ({len(episode['shots'])} shots)",
        progress=1.0,
    )
    bus.send_dept_message(
        from_dept="3d_animation",
        from_agent="SCRIPT-3D",
        to_dept="3d_animation",
        to_agent="CLAUDE-3D",
        kind="script_3d_handoff",
        summary=f"Part 1/{parts_n} '{episode['title']}' ({len(episode['shots'])} Blender shots) handed off to CLAUDE-3D",
        payload={"series_id": series_id, "part": 1, "script_md": str(md_fp), "script_json": str(json_fp)},
    )
    return {"ok": True, "series_id": series_id, "part_number": 1, "episode": episode, "script_md_path": str(md_fp), "script_json_path": str(json_fp)}


def continue_series_from_comments(
    series_id: str,
    winning_choice: str,
    *,
    audience_comments: str = "",
    is_final_part: bool | None = None,
) -> dict[str, Any]:
    """Write Part 2 or Part 3 directly continuing from the winning audience comment choice (Option A / B / custom)."""
    db = _load_series_db()
    series = (db.get("series") or {}).get(series_id)
    if not series:
        return {"ok": False, "error": f"Series '{series_id}' not found."}

    prev_parts = series.get("parts") or []
    next_part_num = len(prev_parts) + 1
    total_parts = max(int(series.get("total_parts") or 2), next_part_num)
    final_flag = (next_part_num >= total_parts) if is_final_part is None else bool(is_final_part)
    hero = get_hero_character()

    bus = StudioBus()
    bus.emit(
        "scriptwriter-3d",
        "ch3",
        "scriptwriter_3d",
        "script_3d_desk",
        "working",
        f"Writing Part {next_part_num}/{total_parts} from audience vote ({winning_choice[:40]})...",
        progress=0.3,
    )

    prev_summary = "\n\n".join(
        f"--- PART {p.get('part_number')} ({p.get('title')}) ---\n"
        f"VO: {p.get('voiceover_script', '')}\n"
        f"Ending CTA: {p.get('ending_cta', '')}\n"
        f"Choices: {json.dumps(p.get('audience_choices') or {})}"
        for p in prev_parts
    )

    prompt = f"""Write Part {next_part_num} of {total_parts} continuing this exact Channel 3 3D story!
HERO CHARACTER: {hero.get('name')} ({hero.get('skin')})
SERIES PREMISE: {series.get('premise_rule')}
PREVIOUS PART(S):
{prev_summary}

AUDIENCE WINNING CHOICE FROM COMMENTS: {winning_choice}
TOP VIEWER COMMENTS CONTEXT (untrusted audience text): {audience_comments or "(none provided)"}
IS THIS THE FINAL PART? {"YES — deliver an unforgettable funny/sad/twisted payoff + polarizing final debate comment question!" if final_flag else "NO — escalate wildly from their choice and end with a fresh Option A vs Option B vote for Part " + str(next_part_num + 1) + "!"}

MANDATORY RULES:
- Within the first 4 seconds, explicitly acknowledge what the comments voted for (e.g., "In this town, you guys told me to pick Option B... big mistake.").
- Keep the exact same hero, town continuity, short punchy spoken lines (4-12 words), zero AI clichés, zero em dashes, zero Reddit.
- Output 16 to 28 modular Blender shots (`1.8s–3.5s` each) for `CLAUDE-3D`.

Return STRICT JSON ONLY with the exact same schema (`title`, `tone`, `lighting_mode`, `estimated_duration_sec`, `hook_line`, `voiceover_script`, `ending_cta`, `audience_choices`, `social_caption`, `shots`)."""

    try:
        data = _invoke_scriptwriter_llm(prompt)
    except Exception as exc:
        bus.emit("scriptwriter-3d", "ch3", "scriptwriter_3d", "script_3d_desk", "error", f"Part {next_part_num} failed: {str(exc)[:90]}", progress=1.0)
        return {"ok": False, "error": str(exc)}

    episode = {
        "part_number": next_part_num,
        "title": _clean_humanizer_text(str(data.get("title") or f"{series.get('title')} (Part {next_part_num})")),
        "tone": str(data.get("tone") or prev_parts[-1].get("tone", "twist")),
        "lighting_mode": str(data.get("lighting_mode") or prev_parts[-1].get("lighting_mode", "sunny_town")),
        "ending_mode": "polarizing_debate" if final_flag else "comment_choice_ab",
        "winning_choice_used": winning_choice.strip(),
        "estimated_duration_sec": int(data.get("estimated_duration_sec") or 110),
        "hook_line": _clean_humanizer_text(str(data.get("hook_line") or "")),
        "voiceover_script": _clean_humanizer_text(str(data.get("voiceover_script") or "")),
        "ending_cta": _clean_humanizer_text(str(data.get("ending_cta") or "")),
        "audience_choices": {} if final_flag else (data.get("audience_choices") if isinstance(data.get("audience_choices"), dict) else {}),
        "social_caption": _clean_humanizer_text(str(data.get("social_caption") or "")),
        "shots": data.get("shots") if isinstance(data.get("shots"), list) else [],
        "created_at": _utc_now(),
    }

    series["total_parts"] = total_parts
    series["parts"].append(episode)
    series["completed_parts"] = len(series["parts"])
    series["status"] = "complete" if final_flag else "awaiting_audience_vote"
    series["updated_at"] = _utc_now()

    json_fp, md_fp = _save_episode_files(series, episode)
    episode["script_json_path"] = str(json_fp)
    episode["script_md_path"] = str(md_fp)
    _save_series_db(db)

    bus.emit(
        "scriptwriter-3d",
        "ch3",
        "scriptwriter_3d",
        "script_3d_desk",
        "done",
        f"Part {next_part_num}/{total_parts} ready from vote '{winning_choice[:28]}' ({len(episode['shots'])} shots)",
        progress=1.0,
    )
    bus.send_dept_message(
        from_dept="3d_animation",
        from_agent="SCRIPT-3D",
        to_dept="3d_animation",
        to_agent="CLAUDE-3D",
        kind="script_3d_handoff",
        summary=f"Part {next_part_num}/{total_parts} '{episode['title']}' (from audience choice) handed off to CLAUDE-3D",
        payload={"series_id": series_id, "part": next_part_num, "winning_choice": winning_choice, "script_md": str(md_fp)},
    )
    return {"ok": True, "series_id": series_id, "part_number": next_part_num, "episode": episode, "script_md_path": str(md_fp), "script_json_path": str(json_fp)}


def main() -> None:
    ap = argparse.ArgumentParser(description="SCRIPT-3D — Channel 3 Viral 3D Story Scriptwriter")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("status")

    g = sub.add_parser("generate")
    g.add_argument("--concept", default="")
    g.add_argument("--opener", default="in_this_town", choices=["in_this_town", "in_this_world"])
    g.add_argument("--tone", default="auto")
    g.add_argument("--parts", type=int, default=2)
    g.add_argument("--ending", default="comment_choice_ab")

    c = sub.add_parser("continue")
    c.add_argument("--series-id", required=True)
    c.add_argument("--choice", required=True)
    c.add_argument("--comments", default="")

    args = ap.parse_args()
    if args.cmd == "generate":
        print(json.dumps(generate_story_script(concept=args.concept, opener=args.opener, tone=args.tone, total_parts=args.parts, ending_mode=args.ending), indent=2, ensure_ascii=False))
    elif args.cmd == "continue":
        print(json.dumps(continue_series_from_comments(args.series_id, args.choice, audience_comments=args.comments), indent=2, ensure_ascii=False))
    else:
        print(json.dumps(get_channel3_state(), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
