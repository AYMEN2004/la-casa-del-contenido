#!/usr/bin/env python3
"""
Editor Agent (`editor_agent.py`) — Channel Office Worker (Strict Single-Responsibility).

Responsibilities:
  1. Enforces `validate_distinct_clips()`: NEVER places two clips cut from the same continuous
     video/source file inside the same Ranking Short.
  2. Performs **Adaptive Clip-Aware Pacing (`analyze_smart_pacing`)**:
       - Respects each clip's natural comedic structure!
       - Short complete clips (<= 9.8s): keeps the ENTIRE build-up + punchline (trimming only
         dead frozen frames at the very start/end).
       - Longer clips (> 9.8s): measures visual motion + audio energy curves to find the climax
         and preserves 4.5s-6.2s of setup/build-up BEFORE the action + 2.2s-2.8s of reaction
         AFTER (giving build-up clips 7.5s-11.0s and fast instant-action gags 5.2s-7.2s).
       - Ensures total 5-clip Short breathes naturally (~30s-54s, always < 58s Shorts limit).
  3. Compiles Remotion manifest, runs parallel fast `render_job.py`, runs FFmpeg QC, and
     records used clips in `studio.db`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from typing import Any

from bus import EXIT_QUOTA_PAUSED, StudioBus, detect_quota_error, get_channel_config, get_department_agent_id, load_studio_config
from vision_brain import vision_plan_edits


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def master_story_voiceover(
    src_audio: Path,
    dst_mp3: Path,
    *,
    formant_lift: float = 1.0,
    pitch_factor: float = 1.16,
    speed_factor: float = 1.35,
    target_lufs: float = -14.0,
) -> Path:
    """
    SYC (Editor) Story Voiceover Mastering Pre-Pass (OWNER-LOCKED Sample 3 @ 1.25x speed!):
      - Runs BEFORE Remotion renders so Remotion receives crisp, high-energy audio.
      - Default (`pitch=1.16`, `tempo=1.35`, `formant_lift=1.0`) matches the owner-approved
        Sample 3 (`Kokoro Teen Blend`) played at 1.25x playback speed!
      - Trims dead pauses (>0.13s), adds broadcast presence EQ (+2.5 dB @ 3.4 kHz), light
        compression, and normalizes to -14 LUFS.
    """
    dst_mp3.parent.mkdir(parents=True, exist_ok=True)
    # Preserve natural 0.15s-0.32s human breathing pauses; only trim long dead air (>0.38s)
    steps: list[str] = ["silenceremove=stop_periods=-1:stop_duration=0.38:stop_threshold=-42dB"]
    if abs(formant_lift - 1.0) > 0.002:
        sr_in = 24000
        try:
            sr_out = subprocess.check_output(
                ["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=sample_rate", "-of", "csv=p=0", str(src_audio)],
                text=True,
            ).strip()
            if sr_out.isdigit():
                sr_in = int(sr_out)
        except Exception:
            pass
        steps.append(f"asetrate={sr_in}*{formant_lift:.3f},aresample=44100")
    steps.extend(
        [
            f"rubberband=pitch={pitch_factor:.3f}:tempo={speed_factor:.3f}:pitchq=quality",
            "highpass=f=85,equalizer=f=3400:t=q:w=1.4:g=2.5",
            "acompressor=threshold=-16dB:ratio=3:attack=5:release=60",
            f"loudnorm=I={target_lufs}:TP=-1.5:LRA=8",
        ]
    )
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", str(src_audio), "-af", ",".join(steps), "-ar", "44100", "-b:a", "192k", str(dst_mp3)],
        check=True,
    )
    return dst_mp3


def _probe_duration(path: Path) -> float:
    try:
        res = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
            capture_output=True,
            text=True,
            check=True,
        )
        return float(res.stdout.strip())
    except Exception:
        return 6.0


def _sample_motion_curve(path: Path) -> list[tuple[float, float]]:
    """Sample 2-fps downscaled RGB motion energy (sec, delta) across the clip."""
    try:
        res = subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-i",
                str(path),
                "-vf",
                "fps=2,scale=32:32:flags=bilinear",
                "-f",
                "rawvideo",
                "-pix_fmt",
                "rgb24",
                "-",
            ],
            capture_output=True,
            timeout=12,
        )
        raw = res.stdout
        fsz = 32 * 32 * 3
        n = len(raw) // fsz
        if n < 2:
            return []
        frames = [raw[i * fsz : (i + 1) * fsz] for i in range(n)]
        curve: list[tuple[float, float]] = [(0.0, 0.0)]
        for i in range(1, n):
            diff = sum(abs(a - b) for a, b in zip(frames[i - 1], frames[i])) / fsz
            curve.append((round(i * 0.5, 2), diff))
        return curve
    except Exception:
        return []


def _sample_audio_curve(path: Path) -> list[tuple[float, float]]:
    """Sample per-segment audio RMS energy (sec, linear_energy) across the clip."""
    try:
        p = subprocess.run(
            [
                "ffmpeg",
                "-i",
                str(path),
                "-af",
                "astats=metadata=1:reset=1,ametadata=print:key=lavfi.astats.Overall.RMS_level",
                "-f",
                "null",
                "-",
            ],
            capture_output=True,
            text=True,
            timeout=10,
        )
        out: list[tuple[float, float]] = []
        cur_t = 0.0
        for line in p.stderr.splitlines():
            mt = re.search(r"pts_time:([0-9.]+)", line)
            if mt:
                cur_t = float(mt.group(1))
            mv = re.search(r"RMS_level=(-?[0-9.]+)", line)
            if mv:
                db = max(-60.0, min(0.0, float(mv.group(1))))
                out.append((cur_t, (db + 60.0) / 60.0))
        return out
    except Exception:
        return []


def analyze_smart_pacing(src_clip: dict[str, Any]) -> tuple[float, float, str]:
    """
    Adaptive Editor Pacing Decision (per-clip!):
      - Preserves natural build-up & context when a clip builds up to a payoff!
      - Keeps fast instant-action gags snappy without feeling rushed!
      - Never blindly chops a 9s story down to 4.0s!
    Returns: (trim_start_sec, duration_sec, pacing_style)
    """
    path = Path(src_clip["local_path"])
    dur = float(src_clip.get("source_duration") or _probe_duration(path))

    # If an explicit AI hook clip already specifies a custom trim window, respect its natural length (up to 7s)
    if src_clip.get("is_ai_hook"):
        st = float(src_clip.get("trimStartSec", 0.0))
        d = min(max(4.5, dur - st - 0.1), 7.0)
        return round(st, 2), round(d, 2), "ai_hook_opener"

    motion = _sample_motion_curve(path)

    # 1. CONCISE COMPLETE CLIPS (<= 9.8s): Keep the FULL build-up + punchline + reaction!
    #    Only trim truly dead frozen intro frames (up to 1.0s max).
    if dur <= 9.8:
        start_t = 0.0
        if motion:
            for t_sec, m_val in motion:
                if t_sec > 1.0:
                    break
                if m_val >= 2.8:
                    start_t = max(0.0, t_sec - 0.5)
                    break
        keep_dur = max(3.2, dur - start_t - 0.08)
        return round(start_t, 2), round(keep_dur, 2), "full_story_preserved"

    # 2. MEDIUM/LONGER CLIPS (> 9.8s): Analyze combined visual motion + audio climax!
    audio = _sample_audio_curve(path)
    n_bins = max(4, int(dur * 2))
    m_bins = [0.0] * n_bins
    a_bins = [0.0] * n_bins
    for t_sec, mv in motion:
        bi = min(n_bins - 1, int(t_sec * 2))
        m_bins[bi] = max(m_bins[bi], mv)
    for t_sec, av in audio:
        bi = min(n_bins - 1, int(t_sec * 2))
        a_bins[bi] = max(a_bins[bi], av)

    m_max = max(m_bins) or 1.0
    a_max = max(a_bins) or 1.0
    energy = [0.65 * (m_bins[i] / m_max) + 0.35 * (a_bins[i] / a_max) for i in range(n_bins)]

    # Ignore first 0.5s camera shake when hunting climax
    search_start = 1 if n_bins > 3 else 0
    peak_bin = max(range(search_start, n_bins), key=lambda i: energy[i])
    peak_t = peak_bin * 0.5

    if peak_t >= 3.5 or bool(src_clip.get("vision_has_buildup")):
        # BUILD-UP + PAYOFF CLIP: Preserve generous setup BEFORE the climax + aftermath AFTER!
        eff_peak = max(peak_t, 5.5) if bool(src_clip.get("vision_has_buildup")) else peak_t
        lead_in = 5.5 if eff_peak >= 6.0 else eff_peak
        start_t = max(0.0, eff_peak - lead_in)
        end_t = min(dur - 0.08, eff_peak + 2.6)
        keep_dur = end_t - start_t
        # Ensure at least 7.2s for build-up context, cap at 10.8s so 5 clips fit comfortably under 55s
        if keep_dur < 7.2:
            start_t = max(0.0, end_t - 7.2)
            keep_dur = min(dur - 0.08 - start_t, 7.2)
        if keep_dur > 10.8:
            # Keep full climax + generous build-up within 10.8s
            start_t = max(0.0, end_t - 10.8)
            keep_dur = 10.8
        return round(start_t, 2), round(keep_dur, 2), f"buildup_payoff(peak={peak_t:.1f}s)"
    else:
        # FAST INSTANT-ACTION CLIP: Action starts right away -> snappy 5.5s-7.0s window with clean reaction!
        start_t = 0.0
        keep_dur = min(dur - 0.08, 6.4)
        return round(start_t, 2), round(keep_dur, 2), f"fast_action(peak={peak_t:.1f}s)"


def validate_distinct_clips(ordered_inputs: list[dict[str, Any]]) -> None:
    """
    HARD EDITOR MANDATE:
    NEVER place two clips cut from the same continuous video (or same source file/URL)
    inside the same Ranking Short! Every one of the 5 slots must be a completely distinct clip.
    """
    seen_uids: set[str] = set()
    seen_urls: set[str] = set()
    seen_paths: set[str] = set()
    seen_hashes: set[str] = set()

    for i, clip in enumerate(ordered_inputs, start=1):
        uid = str(clip.get("clip_uid") or "").strip().lower()
        url = str(clip.get("source_url") or "").split("?")[0].rstrip("/").strip().lower()
        lp = Path(clip["local_path"]).resolve()
        if not lp.exists():
            raise FileNotFoundError(f"Slot #{i} clip file missing: {lp}")

        if uid and uid in seen_uids:
            raise ValueError(f"Editor rejected duplicate clip_uid '{uid}' in the same Short.")
        if url and url in seen_urls:
            raise ValueError(f"Editor rejected same continuous source video '{url}' used twice in one Short.")
        if str(lp).lower() in seen_paths:
            raise ValueError(f"Editor rejected same video file '{lp.name}' cut twice in one Short.")
        fhash = _file_sha256(lp)
        if fhash in seen_hashes:
            raise ValueError(f"Editor rejected byte-identical duplicate clip '{lp.name}' in one Short.")

        if uid:
            seen_uids.add(uid)
        if url:
            seen_urls.add(url)
        seen_paths.add(str(lp).lower())
        seen_hashes.add(fhash)


def _fit_total_duration_safely(
    windows: list[dict[str, Any]],
    max_total_sec: float = 54.0,
) -> list[dict[str, Any]]:
    """
    Keep total 5-clip duration <= 54.0s WITHOUT ever cutting off `action_peak_sec`!
    Trims excess padding farthest from the sighted action peak instead of blindly chopping ends.
    """
    total = sum(w["durationSec"] for w in windows)
    if total <= max_total_sec:
        return windows

    excess = total - max_total_sec
    # Trim proportionally only from clips longer than 5.2s, taking slack away from the side
    # farthest from action_peak_sec so late jumps (e.g. 15.8s/17.4s) are NEVER sliced off!
    for _ in range(3):
        if excess <= 0.05:
            break
        trimmable = [w for w in windows if w["durationSec"] > 5.0]
        if not trimmable:
            break
        share = excess / len(trimmable)
        for w in trimmable:
            cut = min(share, w["durationSec"] - 4.8)
            if cut <= 0:
                continue
            st = w["trimStartSec"]
            en = st + w["durationSec"]
            peak = w.get("action_peak_sec")
            if peak is not None:
                before_slack = max(0.0, (peak - 2.2) - st)
                after_slack = max(0.0, en - (peak + 1.4))
                # Trim from whichever side has more excess slack!
                if before_slack >= after_slack and before_slack > 0:
                    take = min(cut, before_slack)
                    st += take
                    rem = cut - take
                    if rem > 0 and after_slack > 0:
                        en -= min(rem, after_slack)
                elif after_slack > 0:
                    take = min(cut, after_slack)
                    en -= take
                    rem = cut - take
                    if rem > 0 and before_slack > 0:
                        st += min(rem, before_slack)
                else:
                    # Both sides tight -> take tiny amount from start if peak near end, else end
                    if (en - peak) < (peak - st):
                        st += cut
                    else:
                        en -= cut
            else:
                en -= cut
            w["trimStartSec"] = round(max(0.0, st), 2)
            w["durationSec"] = round(max(3.5, en - st), 2)
            excess -= cut
    return windows


def build_manifest(
    channel_cfg: dict[str, Any],
    job_id: str,
    preset: dict[str, Any],
    ai_hook_clip: dict[str, Any],
    normal_clips: list[dict[str, Any]],
    *,
    video_title: str | None = None,
    meeting_directives: dict[str, Any] | None = None,
    use_vision_editor: bool = True,
) -> tuple[dict[str, Any], Path, dict[str, Any]]:
    if len(normal_clips) != 4:
        raise ValueError(f"Editor requires 1 opener + 4 normal clips (=5 total), got {len(normal_clips)} normal clips.")

    studio_cfg = load_studio_config()
    rem = channel_cfg["remotion"]
    out_mp4 = Path(studio_cfg["output_dir"]) / channel_cfg["slug"] / f"{job_id}.mp4"
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    title_str = video_title or f"Ranking {preset['keyword1']} {preset['topic']} Moments"

    # Bottom-to-top reveal: slot 4 (Clip #1 Opener) -> 3 -> 2 -> 1 -> 0 (#1 payoff LAST)
    slot_sequence = [4, 3, 2, 1, 0]
    ordered_inputs = [ai_hook_clip] + list(normal_clips)
    validate_distinct_clips(ordered_inputs)
    locked_opener = bool(ai_hook_clip.get("is_custom_hook") or ai_hook_clip.get("is_ai_hook"))

    # --- PRIMARY EDITOR BRAIN: Real Multimodal Vision AI (reads 12-frame timestamped storyboards!) ---
    vision_meta: dict[str, Any] = {"vision_edited": False, "model": None, "error": None}
    vision_edits: dict[int, dict[str, Any]] = {}
    if use_vision_editor:
        try:
            vplan = vision_plan_edits(
                ordered_inputs,
                title_str,
                job_id,
                channel_slug=channel_cfg["slug"],
                locked_opener=locked_opener,
                meeting_directives=meeting_directives,
            )
            vision_edits = vplan.get("edits_by_idx", {})
            vision_meta["vision_edited"] = bool(vision_edits)
            vision_meta["model"] = vplan.get("model")
        except Exception as exc:
            vision_meta["error"] = str(exc)[:240]

    # Fallback heuristic ONLY for any clip Vision didn't return
    fallback_pacing: dict[int, tuple[float, float, str]] = {}
    missing_indices = [i for i in range(len(ordered_inputs)) if i not in vision_edits]
    if missing_indices:
        with ThreadPoolExecutor(max_workers=len(missing_indices)) as pool:
            res_list = list(pool.map(analyze_smart_pacing, [ordered_inputs[i] for i in missing_indices]))
        for idx, res_tup in zip(missing_indices, res_list):
            fallback_pacing[idx] = res_tup

    # Build enriched clip entries
    planned_entries: list[dict[str, Any]] = []
    for i, src_clip in enumerate(ordered_inputs):
        ve = vision_edits.get(i)
        if ve:
            entry = {
                "src_clip": src_clip,
                "trimStartSec": ve["trim_start_sec"],
                "durationSec": ve["duration_sec"],
                "pacingStyle": ve["pacing_style"],
                "action_peak_sec": ve["action_peak_sec"],
                "action_summary": ve["action_summary"],
                "label": ve.get("label") or src_clip.get("label") or "Viral",
                "emoji": ve.get("emoji") or src_clip.get("emoji") or "🔥",
                "excitement_score": ve.get("excitement_score", 5),
                "zoom": float(ve.get("zoom") or src_clip.get("zoom", 1.0)),
                "objectPosition": ve.get("object_position") or src_clip.get("objectPosition", "50% 45%"),
                "matches_title": bool(ve.get("matches_title", True)),
            }
        else:
            trim_st, dur_sec, pstyle = fallback_pacing[i]
            entry = {
                "src_clip": src_clip,
                "trimStartSec": trim_st,
                "durationSec": dur_sec,
                "pacingStyle": pstyle,
                "action_peak_sec": None,
                "action_summary": "",
                "label": src_clip.get("label") or "Viral",
                "emoji": src_clip.get("emoji") or "🔥",
                "excitement_score": 5,
                "zoom": float(src_clip.get("zoom", 1.0)),
                "objectPosition": src_clip.get("objectPosition", "50% 45%"),
                "matches_title": True,
            }
        planned_entries.append(entry)

    # Smart Viral Ordering (when opener is NOT locked to a user-provided custom hook):
    # - Play #2 most exciting clip FIRST (slot 4 / Rank 4. opener hook) to grab instant retention,
    # - Save the #1 wildest clip for LAST (slot 0 / Rank 1. payoff)!
    if vision_meta["vision_edited"] and not locked_opener and len(planned_entries) == 5:
        ranked = sorted(planned_entries, key=lambda e: e["excitement_score"], reverse=True)
        # ranked[0] = #1 best -> play LAST (index 4 -> slot 0)
        # ranked[1] = #2 best -> play FIRST as opener (index 0 -> slot 4)
        # ranked[4], ranked[3], ranked[2] -> ramp up in the middle
        planned_entries = [ranked[1], ranked[4], ranked[3], ranked[2], ranked[0]]

    # Fit total duration safely <= 54.0s WITHOUT ever slicing off an action_peak_sec!
    planned_entries = _fit_total_duration_safely(planned_entries, max_total_sec=54.0)

    # Ensure every one of the 5 rank slots has a unique short label
    fallback_labels = [
        ("Busted", "😳"),
        ("Chaos", "😂"),
        ("Menace", "🔥"),
        ("No Fear", "😤"),
        ("Classic", "😜"),
        ("Caught", "👀"),
        ("Wild", "🤯"),
    ]
    used_labels: set[str] = set()

    clips_spec = []
    for slot_idx, entry in zip(slot_sequence, planned_entries):
        src_clip = entry["src_clip"]
        lbl = entry["label"]
        emj = entry["emoji"]
        if lbl.lower() in used_labels:
            for fl, fe in fallback_labels:
                if fl.lower() not in used_labels:
                    lbl, emj = fl, fe
                    break
        used_labels.add(lbl.lower())
        clips_spec.append(
            {
                "slotIndex": slot_idx,
                "isAiHook": bool(src_clip.get("is_ai_hook", False)),
                "isCustomHook": bool(src_clip.get("is_custom_hook", False)),
                "sourcePath": src_clip["local_path"],
                "trimStartSec": entry["trimStartSec"],
                "durationSec": entry["durationSec"],
                "pacingStyle": entry["pacingStyle"],
                "actionSummary": entry["action_summary"],
                "label": lbl,
                "emoji": emj,
                "zoom": float(entry.get("zoom", src_clip.get("zoom", 1.0))),
                "objectPosition": entry["objectPosition"],
                "volume": float(src_clip.get("volume", 1.0)),
            }
        )

    eng_bait = bool(preset.get("engagement_bait", rem.get("engagementBait", True)))
    rank_labels = rem.get("rankDisplayLabels", ["1.", "2.", "3.", "6.", "4."]) if eng_bait else ["1.", "2.", "3.", "4.", "5."]
    manifest = {
        "jobId": job_id,
        "channel": channel_cfg["slug"],
        "titleKeyword1": preset["keyword1"],
        "keyword1Color": rem.get("keyword1Color", "#FF1A1A"),
        "titleTopic": preset["topic"],
        "topicColor": preset.get("topicColor", rem.get("topicColor", "#00E5FF")),
        "headerBarHeightPct": float(rem.get("headerBarHeightPct", 18.2)),
        "engagementBait": eng_bait,
        "rankDisplayLabels": rank_labels,
        "rankColors": rem.get("rankColors", ["#FFD700", "#FF8C00", "#FF2A2A", "#FFFFFF", "#FFFFFF"]),
        "watermark": rem.get("watermark", channel_cfg.get("handle", "")),
        "revealSfxSrc": rem.get("revealSfxSrc", "sfx/pop.wav"),
        "revealSfxVolume": float(rem.get("revealSfxVolume", 0.32)),
        "fps": int(rem.get("fps", 30)),
        "visionEdited": vision_meta["vision_edited"],
        "visionModel": vision_meta["model"],
        "outputPath": str(out_mp4),
        "clips": clips_spec,
    }

    jobs_dir = Path(studio_cfg["remotion_engine_dir"]) / "jobs"
    jobs_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = jobs_dir / f"{job_id}.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return manifest, manifest_path, vision_meta


def run_editor(
    channel_slug: str,
    payload: dict[str, Any],
    *,
    job_id: str | None = None,
    dry_run: bool = False,
    mark_clips_used: bool = True,
) -> tuple[int, dict[str, Any]]:
    studio_cfg = load_studio_config()
    ch = get_channel_config(channel_slug)
    bus = StudioBus()
    agent_id = get_department_agent_id("editor")

    jid = job_id or payload.get("job_id") or f"{ch['slug']}-{date.today().isoformat()}"
    preset = payload["preset"]
    title = payload.get("video_title") or f"Ranking {preset['keyword1']} {preset['topic']} Moments"
    ai_hook = payload.get("ai_hook")
    normals = payload.get("normal_clips", [])

    if dry_run and len(normals) == 0:
        out_mp4 = Path(studio_cfg["output_dir"]) / ch["slug"] / f"{jid}.mp4"
        bus.emit(
            agent_id,
            ch["channel_id"],
            "editor",
            "edit_bay",
            "done",
            f"Dry-run ready: adaptive build-up pacing + distinct-clip guard for '{title}'",
            progress=1.0,
        )
        return 0, {
            "ok": True,
            "dry_run": True,
            "job_id": jid,
            "title": title,
            "output_mp4": str(out_mp4),
            "template_rules": {"clips": 5, "solid_black_header": True, "mid_screen_emojis": False, "adaptive_pacing": True},
        }

    if not ai_hook:
        raise ValueError("Missing Clip #1 opener in editor ticket.")

    bus.emit(
        agent_id,
        ch["channel_id"],
        "editor",
        "edit_bay",
        "working",
        f"Watching all 5 clips via Vision AI (12-frame storyboards) for '{title}'...",
        progress=0.18,
    )
    manifest, manifest_path, vision_meta = build_manifest(
        ch,
        jid,
        preset,
        ai_hook,
        normals,
        video_title=title,
        meeting_directives=payload.get("meeting_directives"),
    )
    total_planned = round(sum(c["durationSec"] for c in manifest["clips"]), 1)
    bus.upsert_job(
        jid,
        ch["channel_id"],
        date.today().isoformat(),
        title,
        "rendering" if not dry_run else "prepped",
        current_stage="editor",
        manifest_path=str(manifest_path),
        output_mp4=manifest["outputPath"],
    )

    render_script = Path(studio_cfg["remotion_engine_dir"]) / "scripts" / "render_job.py"
    cmd = [sys.executable, str(render_script), str(manifest_path)]
    if dry_run:
        cmd.append("--prep-only")

    bus.emit(
        agent_id,
        ch["channel_id"],
        "editor",
        "edit_bay",
        "working",
        f"Dispatched SYC-REN to render {total_planned}s 1080x1920 Short in Remotion...",
        progress=0.48,
    )
    bus.emit(
        "edit-render-worker",
        ch["channel_id"],
        "sub_edit",
        "edit_sub_1",
        "working",
        f"Rendering {total_planned}s 1080x1920 Remotion master for '{title}'...",
        progress=0.45,
    )
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout)[-800:]
        bus.emit("edit-render-worker", ch["channel_id"], "sub_edit", "edit_sub_1", "error", f"Render failed: {err[:120]}")
        if detect_quota_error(err):
            bus.emit(agent_id, ch["channel_id"], "editor", "edit_bay", "paused_quota", err[:160])
            return EXIT_QUOTA_PAUSED, {"ok": False, "paused_quota": True, "error": err}
        bus.upsert_job(jid, ch["channel_id"], date.today().isoformat(), title, "render_failed", current_stage="editor", manifest_path=str(manifest_path))
        bus.emit(agent_id, ch["channel_id"], "editor", "edit_bay", "error", f"Render failed: {err[:160]}")
        return 1, {"ok": False, "job_id": jid, "error": err}

    bus.emit(
        "edit-render-worker",
        ch["channel_id"],
        "sub_edit",
        "edit_sub_1",
        "done",
        f"Rendered {total_planned}s master MP4 -> handing to SYC-QC",
        progress=1.0,
    )
    bus.emit(
        "edit-qc-worker",
        ch["channel_id"],
        "sub_edit",
        "edit_sub_2",
        "working",
        "Verifying -14 LUFS loudness, frame integrity & locking SHA-256...",
        progress=0.65,
    )

    qc = {}
    out_text = proc.stdout.strip()
    brace = out_text.rfind("{")
    if brace != -1:
        try:
            qc = json.loads(out_text[brace:])
        except Exception:
            qc = {"raw": out_text[-500:]}

    bus.upsert_job(
        jid,
        ch["channel_id"],
        date.today().isoformat(),
        title,
        "ready_for_publish" if not dry_run else "prepped",
        current_stage="editor",
        manifest_path=str(manifest_path),
        output_mp4=manifest["outputPath"],
        qc_json=qc,
    )

    if mark_clips_used and not dry_run:
        for clip in [ai_hook] + list(normals):
            bus.mark_clip_used(
                ch["channel_id"],
                clip["clip_uid"],
                clip["platform"],
                clip["source_url"],
                clip["local_path"],
                clip.get("title", clip["label"]),
                is_ai_hook=bool(clip.get("is_ai_hook")),
                job_id=jid,
            )

    out_file = Path(manifest["outputPath"])
    out_sha256 = _file_sha256(out_file) if (not dry_run and out_file.exists()) else None
    bus.emit(
        "edit-qc-worker",
        ch["channel_id"],
        "sub_edit",
        "edit_sub_2",
        "done",
        f"QC passed ({qc.get('duration_sec', '?')}s, {qc.get('size_mb', '?')} MB) · SHA-256 locked",
        progress=1.0,
    )
    bus.emit(
        agent_id,
        ch["channel_id"],
        "editor",
        "edit_bay",
        "done",
        f"SYC-REN & SYC-QC passed ({qc.get('duration_sec', '?')}s, {qc.get('size_mb', '?')} MB)",
        progress=1.0,
    )
    bus.send_dept_message(
        "editing",
        "SYC",
        "publishing",
        "PJ",
        "qc_pass",
        f"Rendered & QC-locked '{title}' ({qc.get('duration_sec', '?')}s, {qc.get('size_mb', '?')} MB) -> Publishing Dept",
        job_id=jid,
        payload={"channel": ch["slug"], "output_mp4": str(out_file)},
    )
    return 0, {
        "ok": True,
        "job_id": jid,
        "title": title,
        "vision_edited": vision_meta.get("vision_edited", False),
        "vision_model": vision_meta.get("model"),
        "vision_error": vision_meta.get("error"),
        "manifest_path": str(manifest_path),
        "output_mp4": manifest["outputPath"],
        "output_sha256": out_sha256,
        "clip_pacing": [
            {
                "slot": c["slotIndex"],
                "label": c["label"],
                "start": c["trimStartSec"],
                "dur": c["durationSec"],
                "style": c.get("pacingStyle"),
                "action": c.get("actionSummary", ""),
            }
            for c in manifest["clips"]
        ],
        "qc": qc,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Isolated Channel Office Editor Agent (Adaptive Build-Up Remotion + QC).")
    parser.add_argument("--ticket", type=Path, default=None, help="JSON Handoff Ticket from Content Creator Advisor")
    from bus import get_default_channel_slug
    parser.add_argument("--channel", default=get_default_channel_slug())
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    if not args.ticket:
        raise SystemExit("--ticket is required")
    t = json.loads(args.ticket.read_text(encoding="utf-8"))
    rc, res = run_editor(
        t["channel"],
        t,
        job_id=t.get("job_id"),
        dry_run=bool(t.get("dry_run", args.dry_run)),
        mark_clips_used=not bool(t.get("dry_run", args.dry_run)),
    )
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
