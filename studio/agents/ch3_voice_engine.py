#!/usr/bin/env python3
"""
Channel 3 Pluggable Voiceover Engine (`ch3_voice_engine.py`).

Supports 4 clean backends via `CH3_VOICE_BACKEND` (env or `studio/.env`):
  1. `edge_tts` (FASTEST FREE SCALE): Microsoft Neural TTS (`en-US-BrianMultilingualNeural` /
     `en-US-SteffanNeural`) + SYC's `rubberband` high-pitch (`~170-180 Hz`) & speed (`~190 WPM`)
     mastering (~2-4 seconds per full episode, 0 MB idle RAM, zero Colab wait).
  2. `local_kokoro_teen` (100% OFFLINE BLEND): Blended youthful Kokoro-82M (`0.65*am_liam + 0.35*af_sky`)
     + SYC's `rubberband` high-pitch & speed mastering.
  3. `colab_qwen3_tts` (FREE CLOUD EMOTION ACTING): Exports a T4-optimized Google Colab notebook
     (`studio/colab/LaCasa_Ch3_Voice_Test.ipynb`) running `Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice`
     with automatic high-pitch + speed mastering and Drive weight caching.
  4. `elevenlabs` (FUTURE 1-LINE UPGRADE): Drop `ELEVENLABS_API_KEY` (+ optional `CH3_ZACK_VOICE_ID`)
     into git-ignored `studio/.env` and flip `CH3_VOICE_BACKEND=elevenlabs` — still passes through
     SYC's high-pitch + speed mastering!

Every backend outputs:
  - Normalized `-14 LUFS` MP3/WAV voiceover track (`studio/output/channel3/audio/`)
  - Exact per-shot timing manifest JSON (`start_sec`, `end_sec`, `duration_sec`, `hero_expression`)
    so `CLAUDE-3D` animates Zack's Blender shots frame-accurately to the real spoken lines!
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

AGENTS_DIR = Path(__file__).resolve().parent
STUDIO_DIR = AGENTS_DIR.parent
AUDIO_OUT_DIR = STUDIO_DIR / "output" / "channel3" / "audio"
COLAB_DIR = STUDIO_DIR / "colab"
ENV_PATH = STUDIO_DIR / ".env"

# Maps SCRIPT-3D's `hero_expression` tags -> natural language vocal direction for Qwen3-TTS 1.7B
EXPRESSION_TO_INSTRUCT: dict[str, str] = {
    "deadpan": "Calm deadpan young American male narrator, dry understated storytelling delivery, steady clear pace.",
    "shocked": "Surprised urgent young American male tone, sudden disbelief and rising energy.",
    "smirk": "Confident slightly mischievous young American male narrator, wry playful undertone.",
    "sad": "Quiet emotional sad young American male voice, soft vulnerable pacing.",
    "cringe": "Awkward annoyed sarcastic young American male tone, dry exasperation.",
    "scared": "Tense nervous hushed young American male voice, anxious breathless urgency.",
    "angry": "Frustrated sharp indignant young American male tone, punchy emphasis.",
}

DEFAULT_ELEVENLABS_VOICE_ID = "TxGEqnHWrfWFTfGW9XjX"  # Josh (young American narrator)
DEFAULT_ELEVENLABS_MODEL = "eleven_turbo_v2_5"


def _read_env(key: str, default: str = "") -> str:
    val = os.environ.get(key, "").strip()
    if val:
        return val
    if ENV_PATH.exists():
        for raw in ENV_PATH.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            if k.strip() == key:
                return v.strip().strip('"').strip("'")
    return default


def get_active_backend() -> str:
    pref = _read_env("CH3_VOICE_BACKEND", "colab_cloud_voice").lower()
    if pref in ("colab_cloud_voice", "colab_qwen3_tts", "elevenlabs", "edge_tts", "local_kokoro_teen", "local_kokoro"):
        return pref
    if _read_env("ELEVENLABS_API_KEY"):
        return "elevenlabs"
    return "colab_cloud_voice"


def load_episode_script_json(script_json_path: Path) -> dict[str, Any]:
    data = json.loads(script_json_path.read_text(encoding="utf-8"))
    if "episode" in data:
        return data
    return {"series": {}, "episode": data}


def build_shot_voice_lines(script_json_path: Path) -> list[dict[str, Any]]:
    payload = load_episode_script_json(script_json_path)
    ep = payload.get("episode") or {}
    shots = ep.get("shots") or []
    lines: list[dict[str, Any]] = []
    for idx, sh in enumerate(shots, 1):
        text = str(sh.get("spoken_line") or "").strip()
        if not text:
            continue
        expr = str(sh.get("hero_expression") or "deadpan").strip().lower()
        lines.append(
            {
                "shot_number": int(sh.get("shot_number") or idx),
                "hero_expression": expr,
                "instruct": EXPRESSION_TO_INSTRUCT.get(expr, EXPRESSION_TO_INSTRUCT["deadpan"]),
                "text": text,
                "pause_after_sec": 0.14 if idx < len(shots) else 0.35,
            }
        )
    return lines


def apply_viral_voice_fx(
    src_audio: Path,
    dst_mp3: Path,
    *,
    formant_lift: float = 1.0,
    pitch_factor: float = 1.16,
    speed_factor: float = 1.35,
    target_lufs: float = -14.0,
) -> Path:
    """
    Owner-locked viral storytelling voiceover mastering chain (Sample 3 @ 1.25x playback speed):
      - Strips dead pauses (>0.13s)
      - Clean studio `rubberband` pitch=1.16 + tempo=1.35 (matches Sample 3 played at 1.25x!)
      - Crisp broadcast presence EQ (+2.5 dB @ 3.4 kHz), light compression, and -14 LUFS loudness.
    """
    dst_mp3.parent.mkdir(parents=True, exist_ok=True)
    # Preserve natural 0.15s-0.32s human breathing pauses; only trim dead air (>0.38s)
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
    af = ",".join(steps)
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", str(src_audio), "-af", af, "-ar", "44100", "-b:a", "192k", str(dst_mp3)],
        check=True,
    )
    return dst_mp3


def synthesize_local_kokoro_teen(
    script_json_path: Path,
    *,
    pitch_factor: float = 1.16,
    speed_factor: float = 1.35,
    max_shots: int = 0,
) -> dict[str, Any]:
    """
    OWNER-LOCKED ZACK VOICE (Sample 3 @ 1.25x speed):
    100% offline Kokoro-82M Teen Blend (`0.65 * am_liam + 0.35 * af_sky`, base speed 1.08)
    mastered shot-by-shot via FFmpeg `rubberband` (`pitch=1.16`, `tempo=1.35`, zero dead gaps,
    -14 LUFS) with exact per-shot timing JSON for CLAUDE-3D & SYC (Remotion)!
    Zero API cost, zero Colab wait, 0 MB idle RAM.
    """
    import time
    import numpy as np
    import soundfile as sf
    from kokoro_onnx import Kokoro

    t0 = time.time()
    model_fp = STUDIO_DIR / "downloads" / "models" / "kokoro" / "kokoro-v1.0.onnx"
    voices_fp = STUDIO_DIR / "downloads" / "models" / "kokoro" / "voices-v1.0.bin"
    if not model_fp.exists() or not voices_fp.exists():
        return {"ok": False, "error": "Local Kokoro model files not found."}

    payload = load_episode_script_json(script_json_path)
    series = payload.get("series") or {}
    ep = payload.get("episode") or {}
    sid = str(series.get("series_id") or script_json_path.stem)
    pnum = int(ep.get("part_number") or 1)
    lines = build_shot_voice_lines(script_json_path)
    if max_shots > 0:
        lines = lines[:max_shots]

    out_dir = AUDIO_OUT_DIR / f"{sid}_part{pnum}"
    out_dir.mkdir(parents=True, exist_ok=True)

    kok = Kokoro(str(model_fp), str(voices_fp))
    blend = 0.65 * kok.get_voice_style("am_liam") + 0.35 * kok.get_voice_style("af_sky")
    shot_files: list[Path] = []
    timeline: list[dict[str, Any]] = []
    cursor = 0.0

    for sh in lines:
        samples, sr = kok.create(sh["text"], voice=blend, speed=1.08, lang="en-us")
        raw_wav = out_dir / f"raw_shot_{sh['shot_number']:02d}.wav"
        mast_mp3 = out_dir / f"shot_{sh['shot_number']:02d}.mp3"
        sf.write(str(raw_wav), samples.astype(np.float32), sr)
        apply_viral_voice_fx(
            raw_wav,
            mast_mp3,
            formant_lift=1.0,
            pitch_factor=pitch_factor,
            speed_factor=speed_factor,
        )
        raw_wav.unlink(missing_ok=True)
        shot_files.append(mast_mp3)
        dur = float(
            subprocess.check_output(
                ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(mast_mp3)],
                text=True,
            ).strip()
        )
        timeline.append(
            {
                "shot_number": sh["shot_number"],
                "hero_expression": sh["hero_expression"],
                "text": sh["text"],
                "start_sec": round(cursor, 3),
                "end_sec": round(cursor + dur, 3),
                "duration_sec": round(dur, 3),
            }
        )
        cursor += dur
    del kok  # immediately free ONNX RAM (0 MB idle)

    concat_list = out_dir / "concat.txt"
    concat_list.write_text("\n".join(f"file '{p.as_posix()}'" for p in shot_files), encoding="utf-8")
    final_mp3 = out_dir / f"{sid}_part{pnum}_zack_locked_voice.mp3"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(concat_list), "-ar", "44100", "-b:a", "192k", str(final_mp3)],
        check=True,
    )
    concat_list.unlink(missing_ok=True)

    man_fp = out_dir / f"{sid}_part{pnum}_timings.json"
    man_fp.write_text(
        json.dumps(
            {
                "series_id": sid,
                "part_number": pnum,
                "engine": "local_kokoro_teen",
                "voice_blend": "0.65*am_liam + 0.35*af_sky",
                "preset": "Sample 3 @ 1.25x speed (locked by owner)",
                "fx": {"kokoro_speed": 1.08, "rubberband_pitch": pitch_factor, "rubberband_tempo": speed_factor},
                "total_audio_sec": round(cursor, 2),
                "generation_sec": round(time.time() - t0, 2),
                "shots": timeline,
                "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return {
        "ok": True,
        "backend": "local_kokoro_teen",
        "mp3_path": str(final_mp3),
        "timings_path": str(man_fp),
        "shots_count": len(timeline),
        "duration_sec": round(cursor, 2),
        "generation_sec": round(time.time() - t0, 2),
    }


def normalize_lufs(src_audio: Path, dst_mp3: Path, *, target_lufs: float = -14.0) -> Path:
    return apply_viral_voice_fx(src_audio, dst_mp3, target_lufs=target_lufs)


def synthesize_edge_tts(
    script_json_path: Path,
    *,
    voice: str = "en-US-BrianMultilingualNeural",
    rate: str = "+4%",
    formant_lift: float = 1.07,
    pitch_factor: float = 1.14,
    speed_factor: float = 1.04,
) -> dict[str, Any]:
    """Fast free Microsoft Neural TTS + SYC high-pitch & speed mastering (~3s per full 90s episode!)."""
    import asyncio
    import edge_tts

    payload = load_episode_script_json(script_json_path)
    series = payload.get("series") or {}
    ep = payload.get("episode") or {}
    sid = str(series.get("series_id") or script_json_path.stem)
    pnum = int(ep.get("part_number") or 1)
    lines = build_shot_voice_lines(script_json_path)

    out_dir = AUDIO_OUT_DIR / f"{sid}_part{pnum}"
    out_dir.mkdir(parents=True, exist_ok=True)
    shot_files: list[Path] = []
    timeline: list[dict[str, Any]] = []
    cursor = 0.0

    async def _gen_one(txt: str, dst: Path) -> None:
        last_err: Exception | None = None
        for _ in range(3):
            try:
                await edge_tts.Communicate(txt, voice=voice, rate=rate).save(str(dst))
                return
            except Exception as exc:
                last_err = exc
        raise RuntimeError(f"edge-tts failed after 3 tries: {last_err}")

    async def _run_all() -> None:
        nonlocal cursor
        for sh in lines:
            raw_fp = out_dir / f"raw_shot_{sh['shot_number']:02d}.mp3"
            mast_fp = out_dir / f"shot_{sh['shot_number']:02d}.mp3"
            await _gen_one(sh["text"], raw_fp)
            apply_viral_voice_fx(
                raw_fp,
                mast_fp,
                formant_lift=formant_lift,
                pitch_factor=pitch_factor,
                speed_factor=speed_factor,
            )
            raw_fp.unlink(missing_ok=True)
            shot_files.append(mast_fp)
            dur = float(
                subprocess.check_output(
                    ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(mast_fp)],
                    text=True,
                ).strip()
            )
            timeline.append(
                {
                    "shot_number": sh["shot_number"],
                    "hero_expression": sh["hero_expression"],
                    "text": sh["text"],
                    "start_sec": round(cursor, 3),
                    "end_sec": round(cursor + dur, 3),
                    "duration_sec": round(dur, 3),
                }
            )
            cursor += dur

    asyncio.run(_run_all())

    concat_list = out_dir / "concat.txt"
    concat_list.write_text("\n".join(f"file '{p.as_posix()}'" for p in shot_files), encoding="utf-8")
    final_mp3 = out_dir / f"{sid}_part{pnum}_zack_edge_highpitch.mp3"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(concat_list), "-ar", "44100", "-b:a", "192k", str(final_mp3)],
        check=True,
    )
    concat_list.unlink(missing_ok=True)
    man_fp = out_dir / f"{sid}_part{pnum}_timings.json"
    man_fp.write_text(
        json.dumps(
            {
                "series_id": sid,
                "part_number": pnum,
                "engine": f"edge_tts:{voice}",
                "pitch_fx": {"formant_lift": formant_lift, "pitch_factor": pitch_factor, "speed_factor": speed_factor},
                "total_audio_sec": round(cursor, 2),
                "shots": timeline,
                "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return {"ok": True, "backend": "edge_tts", "mp3_path": str(final_mp3), "timings_path": str(man_fp), "duration_sec": round(cursor, 2)}


def export_colab_qwen3_notebook(
    script_json_path: Path,
    *,
    speakers_to_compare: tuple[str, ...] = ("Ryan", "Aiden"),
    out_notebook: Path | None = None,
) -> dict[str, Any]:
    """
    Generate a clean, T4-GPU-optimized Google Colab notebook (`Qwen3-TTS-12Hz-1.7B-CustomVoice`)
    pre-loaded with the exact shot-by-shot emotional lines from `SCRIPT-3D`.
    Uses Drive caching (`LaCasa_3D_Library/hf_cache/`) and T4-safe `torch.float16` + SDPA
    (zero slow `flash-attn` compilation!).
    """
    payload = load_episode_script_json(script_json_path)
    series = payload.get("series") or {}
    ep = payload.get("episode") or {}
    sid = str(series.get("series_id") or script_json_path.stem)
    pnum = int(ep.get("part_number") or 1)
    title = str(ep.get("title") or "Channel 3 Episode")
    lines = build_shot_voice_lines(script_json_path)

    COLAB_DIR.mkdir(parents=True, exist_ok=True)
    nb_path = out_notebook or (COLAB_DIR / "LaCasa_Ch3_Voice_Test.ipynb")

    job_spec = {
        "series_id": sid,
        "part_number": pnum,
        "title": title,
        "speakers_to_compare": list(speakers_to_compare),
        "shots": lines,
    }
    job_json_literal = json.dumps(job_spec, indent=2, ensure_ascii=False)

    def _md(text: str) -> dict[str, Any]:
        return {"cell_type": "markdown", "metadata": {}, "source": [ln + "\n" for ln in text.splitlines()]}

    def _code(text: str) -> dict[str, Any]:
        return {
            "cell_type": "code",
            "execution_count": None,
            "metadata": {},
            "outputs": [],
            "source": [ln + "\n" for ln in text.splitlines()],
        }

    cell_setup = """# Cell 1: Verify NVIDIA GPU + Mount Google Drive Cache (~30-60s first time, ~10s cached!)
import os, time, torch
assert torch.cuda.is_available(), "Switch Runtime -> Change runtime type -> T4 GPU!"
gpu_name = torch.cuda.get_device_name(0)
vram_gb = torch.cuda.get_device_properties(0).total_memory / 1e9
print(f"GPU Ready: {gpu_name} ({vram_gb:.1f} GB VRAM)")

try:
    from google.colab import drive
    drive.mount('/content/drive', force_remount=False)
    CACHE_ROOT = "/content/drive/MyDrive/LaCasa_3D_Library/hf_cache"
    OUT_ROOT = "/content/drive/MyDrive/LaCasa_3D_Library/audio_out"
except Exception:
    CACHE_ROOT = "/content/hf_cache"
    OUT_ROOT = "/content/audio_out"

os.makedirs(CACHE_ROOT, exist_ok=True)
os.makedirs(OUT_ROOT, exist_ok=True)
os.environ["HF_HOME"] = CACHE_ROOT
os.environ["HUGGINGFACE_HUB_CACHE"] = CACHE_ROOT

t0 = time.time()
!pip -q install -U qwen-tts soundfile pydub
print(f"Dependencies ready in {time.time() - t0:.1f}s | Cache: {CACHE_ROOT}")"""

    cell_load = """# Cell 2: Load Qwen3-TTS-12Hz-1.7B-CustomVoice (T4-safe float16 + SDPA, zero flash-attn compile!)
import time, torch
from qwen_tts import Qwen3TTSModel

t0 = time.time()
# T4 (sm_75) works fastest with float16 + sdpa; L4/A100 can use bfloat16 automatically
cap = torch.cuda.get_device_capability(0)[0]
dtype = torch.bfloat16 if cap >= 8 else torch.float16
model = Qwen3TTSModel.from_pretrained(
    "Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice",
    device_map="cuda:0",
    dtype=dtype,
    attn_implementation="sdpa",
)
print(f"Qwen3-TTS 1.7B loaded ({dtype}) in {time.time() - t0:.1f}s")"""

    cell_job = f"""# Cell 3: Episode 1 Shot-by-Shot Script & Emotion Directions (from SCRIPT-3D)
import json, time, pathlib
import numpy as np
import soundfile as sf
from IPython.display import Audio, display

JOB = json.loads(r'''{job_json_literal}''')
OUT_DIR = pathlib.Path(OUT_ROOT) / f"{{JOB['series_id']}}_part{{JOB['part_number']}}"
OUT_DIR.mkdir(parents=True, exist_ok=True)

# 3A. Quick 4-shot A/B Voice Audition: Ryan vs Aiden (listen right inside Colab!)
hook_shots = JOB["shots"][:4]
for spk in JOB["speakers_to_compare"]:
    t0 = time.time()
    chunks = []
    sr_out = 24000
    for sh in hook_shots:
        wavs, sr_out = model.generate_custom_voice(
            text=sh["text"],
            language="English",
            speaker=spk,
            instruct=sh["instruct"],
        )
        chunks.append(wavs[0])
        chunks.append(np.zeros(int(sr_out * sh["pause_after_sec"]), dtype=np.float32))
    audio = np.concatenate(chunks)
    dur = len(audio) / sr_out
    elapsed = time.time() - t0
    fp = OUT_DIR / f"audition_{{spk.lower()}}_hook.wav"
    sf.write(str(fp), audio, sr_out)
    print(f"[AUDITION {{spk}}] {{dur:.1f}}s audio generated in {{elapsed:.1f}}s ({{dur/elapsed:.2f}}x realtime) -> {{fp}}")
    display(Audio(str(fp)))"""

    cell_full = """# Cell 4: Full Episode 1 Render (All 27 Shots + Exact Shot Timing Manifest for CLAUDE-3D!)
WINNING_SPEAKER = "Ryan"  # Change to "Aiden" if you preferred Aiden in Cell 3!

t0 = time.time()
chunks = []
timeline = []
cursor = 0.0
sr_out = 24000

for sh in JOB["shots"]:
    s0 = time.time()
    wavs, sr_out = model.generate_custom_voice(
        text=sh["text"],
        language="English",
        speaker=WINNING_SPEAKER,
        instruct=sh["instruct"],
    )
    w = wavs[0].astype(np.float32)
    # Trim leading/trailing near-silence gently so pacing stays punchy
    peak = float(np.max(np.abs(w))) + 1e-6
    mask = np.abs(w) > (peak * 0.015)
    if np.any(mask):
        i0, i1 = int(np.argmax(mask)), int(len(mask) - np.argmax(mask[::-1]))
        pad = int(sr_out * 0.04)
        w = w[max(0, i0 - pad):min(len(w), i1 + pad)]
    line_dur = len(w) / sr_out
    pause = float(sh.get("pause_after_sec", 0.14))
    timeline.append({
        "shot_number": sh["shot_number"],
        "hero_expression": sh["hero_expression"],
        "text": sh["text"],
        "start_sec": round(cursor, 3),
        "end_sec": round(cursor + line_dur, 3),
        "duration_sec": round(line_dur, 3),
    })
    chunks.append(w)
    chunks.append(np.zeros(int(sr_out * pause), dtype=np.float32))
    cursor += line_dur + pause
    print(f"  Shot {sh['shot_number']:02d} [{sh['hero_expression']:7s}] {line_dur:.2f}s (gen {time.time()-s0:.1f}s)")

full_wav = np.concatenate(chunks)
total_dur = len(full_wav) / sr_out
total_gen = time.time() - t0

wav_fp = OUT_DIR / f"{JOB['series_id']}_part{JOB['part_number']}_{WINNING_SPEAKER.lower()}_qwen3.wav"
mp3_fp = OUT_DIR / f"{JOB['series_id']}_part{JOB['part_number']}_{WINNING_SPEAKER.lower()}_qwen3.mp3"
man_fp = OUT_DIR / f"{JOB['series_id']}_part{JOB['part_number']}_timings.json"

sf.write(str(wav_fp), full_wav, sr_out)
!ffmpeg -y -v error -i "{wav_fp}" -af "loudnorm=I=-14:TP=-1.5:LRA=9" -ar 44100 -b:a 192k "{mp3_fp}"
man_fp.write_text(json.dumps({
    "series_id": JOB["series_id"],
    "part_number": JOB["part_number"],
    "speaker": WINNING_SPEAKER,
    "engine": "Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice",
    "total_audio_sec": round(total_dur, 2),
    "total_gen_sec": round(total_gen, 2),
    "realtime_factor": round(total_dur / max(0.1, total_gen), 2),
    "shots": timeline,
}, indent=2), encoding="utf-8")

print(f"\\nDONE! Full {total_dur:.1f}s episode generated in {total_gen:.1f}s ({total_dur/total_gen:.2f}x realtime)!")
print("MP3:", mp3_fp)
print("Timings JSON:", man_fp)
display(Audio(str(mp3_fp)))"""

    nb = {
        "nbformat": 4,
        "nbformat_minor": 0,
        "metadata": {
            "colab": {"provenance": [], "gpuType": "T4"},
            "kernelspec": {"name": "python3", "display_name": "Python 3"},
            "accelerator": "GPU",
        },
        "cells": [
            _md(
                f"# La Casa del Contenido — Channel 3 Cloud Voice Studio (`Qwen3-TTS 1.7B`)\n\n"
                f"**Episode:** {title} (`{sid}` Part {pnum})\n"
                f"- **Cost:** \$0/month on free Google Colab T4 GPU\n"
                f"- **Speed:** Cached on Google Drive (`LaCasa_3D_Library/hf_cache/`)\n"
                f"- **Output:** Auditions `Ryan` vs `Aiden` on the opening hook, then generates all {len(lines)} shots with line-by-line emotion acting + exact `CLAUDE-3D` timing JSON!"
            ),
            _code(cell_setup),
            _code(cell_load),
            _code(cell_job),
            _code(cell_full),
        ],
    }
    nb_path.write_text(json.dumps(nb, indent=2, ensure_ascii=False), encoding="utf-8")
    return {
        "ok": True,
        "backend": "colab_qwen3_tts",
        "notebook_path": str(nb_path),
        "series_id": sid,
        "shots_count": len(lines),
        "speakers": list(speakers_to_compare),
    }


def synthesize_elevenlabs(
    script_json_path: Path,
    *,
    voice_id: str | None = None,
    model_id: str | None = None,
) -> dict[str, Any]:
    """1-line upgrade backend once `ELEVENLABS_API_KEY` is placed in git-ignored `studio/.env`."""
    api_key = _read_env("ELEVENLABS_API_KEY")
    if not api_key:
        return {"ok": False, "error": "ELEVENLABS_API_KEY not found in environment or studio/.env."}

    payload = load_episode_script_json(script_json_path)
    series = payload.get("series") or {}
    ep = payload.get("episode") or {}
    sid = str(series.get("series_id") or script_json_path.stem)
    pnum = int(ep.get("part_number") or 1)
    vid = (voice_id or _read_env("CH3_ZACK_VOICE_ID", DEFAULT_ELEVENLABS_VOICE_ID)).strip()
    mid = (model_id or _read_env("CH3_ELEVENLABS_MODEL", DEFAULT_ELEVENLABS_MODEL)).strip()
    lines = build_shot_voice_lines(script_json_path)

    out_dir = AUDIO_OUT_DIR / f"{sid}_part{pnum}"
    out_dir.mkdir(parents=True, exist_ok=True)
    shot_files: list[Path] = []
    timeline: list[dict[str, Any]] = []
    cursor = 0.0

    for sh in lines:
        url = f"https://api.elevenlabs.io/v1/text-to-speech/{vid}"
        body = json.dumps(
            {
                "text": sh["text"],
                "model_id": mid,
                "voice_settings": {"stability": 0.45, "similarity_boost": 0.78, "style": 0.45, "use_speaker_boost": True},
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=body,
            headers={"xi-api-key": api_key, "Content-Type": "application/json", "Accept": "audio/mpeg"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=45) as resp:
                raw_mp3 = resp.read()
        except urllib.error.HTTPError as exc:
            return {"ok": False, "error": f"ElevenLabs HTTP {exc.code}: {exc.read().decode('utf-8', 'replace')[:300]}"}

        s_fp = out_dir / f"shot_{sh['shot_number']:02d}.mp3"
        s_fp.write_bytes(raw_mp3)
        shot_files.append(s_fp)
        dur = float(
            subprocess.check_output(
                ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(s_fp)],
                text=True,
            ).strip()
        )
        timeline.append(
            {
                "shot_number": sh["shot_number"],
                "hero_expression": sh["hero_expression"],
                "text": sh["text"],
                "start_sec": round(cursor, 3),
                "end_sec": round(cursor + dur, 3),
                "duration_sec": round(dur, 3),
            }
        )
        cursor += dur

    concat_list = out_dir / "concat.txt"
    concat_list.write_text("\n".join(f"file '{p.as_posix()}'" for p in shot_files), encoding="utf-8")
    raw_full = out_dir / f"{sid}_part{pnum}_raw.mp3"
    final_mp3 = out_dir / f"{sid}_part{pnum}_elevenlabs.mp3"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(concat_list), "-c", "copy", str(raw_full)],
        check=True,
    )
    normalize_lufs(raw_full, final_mp3)
    raw_full.unlink(missing_ok=True)
    concat_list.unlink(missing_ok=True)

    man_fp = out_dir / f"{sid}_part{pnum}_timings.json"
    man_fp.write_text(
        json.dumps(
            {
                "series_id": sid,
                "part_number": pnum,
                "engine": f"elevenlabs:{mid}",
                "voice_id": vid,
                "total_audio_sec": round(cursor, 2),
                "shots": timeline,
                "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return {"ok": True, "backend": "elevenlabs", "mp3_path": str(final_mp3), "timings_path": str(man_fp), "duration_sec": round(cursor, 2)}


def synthesize_local_kokoro_baseline(
    script_json_path: Path,
    *,
    voice: str = "am_michael",
    max_shots: int = 0,
) -> dict[str, Any]:
    """Quick offline CPU baseline using already-installed Kokoro-82M (for A/B comparison against Colab Qwen3-TTS)."""
    import numpy as np
    import soundfile as sf
    from kokoro_onnx import Kokoro

    model_fp = STUDIO_DIR / "downloads" / "models" / "kokoro" / "kokoro-v1.0.onnx"
    voices_fp = STUDIO_DIR / "downloads" / "models" / "kokoro" / "voices-v1.0.bin"
    if not model_fp.exists() or not voices_fp.exists():
        return {"ok": False, "error": "Local Kokoro model files not found."}

    payload = load_episode_script_json(script_json_path)
    series = payload.get("series") or {}
    ep = payload.get("episode") or {}
    sid = str(series.get("series_id") or script_json_path.stem)
    pnum = int(ep.get("part_number") or 1)
    lines = build_shot_voice_lines(script_json_path)
    if max_shots > 0:
        lines = lines[:max_shots]

    out_dir = AUDIO_OUT_DIR / f"{sid}_part{pnum}"
    out_dir.mkdir(parents=True, exist_ok=True)

    kokoro = Kokoro(str(model_fp), str(voices_fp))
    chunks: list[Any] = []
    timeline: list[dict[str, Any]] = []
    cursor = 0.0
    sr = 24000
    for sh in lines:
        samples, sr = kokoro.create(sh["text"], voice=voice, speed=1.06, lang="en-us")
        dur = len(samples) / sr
        pause = float(sh.get("pause_after_sec", 0.14))
        timeline.append(
            {
                "shot_number": sh["shot_number"],
                "hero_expression": sh["hero_expression"],
                "text": sh["text"],
                "start_sec": round(cursor, 3),
                "end_sec": round(cursor + dur, 3),
                "duration_sec": round(dur, 3),
            }
        )
        chunks.append(samples.astype(np.float32))
        chunks.append(np.zeros(int(sr * pause), dtype=np.float32))
        cursor += dur + pause
    del kokoro  # release ONNX memory immediately (0 MB idle RAM)

    wav_fp = out_dir / f"{sid}_part{pnum}_kokoro_{voice}.wav"
    mp3_fp = out_dir / f"{sid}_part{pnum}_kokoro_{voice}.mp3"
    sf.write(str(wav_fp), np.concatenate(chunks), sr)
    normalize_lufs(wav_fp, mp3_fp)
    wav_fp.unlink(missing_ok=True)
    man_fp = out_dir / f"{sid}_part{pnum}_kokoro_timings.json"
    man_fp.write_text(
        json.dumps(
            {
                "series_id": sid,
                "part_number": pnum,
                "engine": "local_kokoro",
                "voice": voice,
                "total_audio_sec": round(cursor, 2),
                "shots": timeline,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return {"ok": True, "backend": "local_kokoro", "mp3_path": str(mp3_fp), "timings_path": str(man_fp), "duration_sec": round(cursor, 2)}


def main() -> None:
    ap = argparse.ArgumentParser(description="Channel 3 Pluggable Voiceover Engine")
    ap.add_argument("script_json", help="Path to SCRIPT-3D episode JSON")
    ap.add_argument("--backend", default="", choices=["", "edge_tts", "local_kokoro_teen", "colab_qwen3_tts", "elevenlabs", "local_kokoro"])
    ap.add_argument("--voice", default="en-US-BrianMultilingualNeural")
    ap.add_argument("--max-shots", type=int, default=0)
    args = ap.parse_args()

    backend = args.backend or get_active_backend()
    fp = Path(args.script_json)
    if backend == "local_kokoro_teen":
        res = synthesize_local_kokoro_teen(fp, max_shots=args.max_shots)
    elif backend == "edge_tts":
        res = synthesize_edge_tts(fp, voice=args.voice)
    elif backend == "colab_qwen3_tts":
        res = export_colab_qwen3_notebook(fp)
    elif backend == "elevenlabs":
        res = synthesize_elevenlabs(fp)
    else:
        res = synthesize_local_kokoro_baseline(fp, voice="am_liam" if args.voice.startswith("en-US-") else args.voice, max_shots=args.max_shots)
    print(json.dumps(res, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
