#!/usr/bin/env python3
"""
Local Kokoro-82M Voice Studio (`studio/agents/voice_studio.py`).

100% local, offline, CPU-friendly British Male voice briefing generator for Telegram
and future studio narration — zero cloud fees, zero GPU required, zero always-on RAM
(loads Kokoro ONNX on demand, synthesizes crisp 48kHz Opus `.ogg` voice notes for
Telegram's native `sendVoice` waveform player, then immediately releases RAM).

Default voice: `bm_george` (refined British Male, `lang="en-gb"`).
"""

from __future__ import annotations

import argparse
import gc
import json
import os
import re
import shutil
import subprocess
import tempfile
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any

STUDIO_DIR = Path(__file__).resolve().parent.parent
MODELS_DIR = STUDIO_DIR / "downloads" / "models" / "kokoro"
WHISPER_DIR = STUDIO_DIR / "downloads" / "models" / "whisper"
STATE_DIR = STUDIO_DIR / "state"
LOGS_DIR = STUDIO_DIR / "logs"
PREFS_PATH = STATE_DIR / "voice_prefs.json"

MODEL_FILE = MODELS_DIR / "kokoro-v1.0.onnx"
VOICES_FILE = MODELS_DIR / "voices-v1.0.bin"

MODEL_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx"
VOICES_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin"

BRITISH_MALE_VOICES: dict[str, str] = {
    "bm_george": "Refined, authoritative British male (Chief of Staff — Default)",
    "bm_daniel": "Warm, calm, smooth British male (News Anchor)",
    "bm_lewis": "Crisp, articulate, energetic British male (Executive Strategist)",
    "bm_fable": "Expressive, dramatic British male (Storyteller)",
}

DEFAULT_VOICE = "bm_george"
DEFAULT_SPEED = 1.0


def load_voice_prefs() -> dict[str, Any]:
    env_voice = os.environ.get("KOKORO_VOICE", "").strip()
    prefs: dict[str, Any] = {"voice": env_voice or DEFAULT_VOICE, "speed": DEFAULT_SPEED}
    if PREFS_PATH.exists():
        try:
            saved = json.loads(PREFS_PATH.read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                if saved.get("voice") in BRITISH_MALE_VOICES:
                    prefs["voice"] = saved["voice"]
                if isinstance(saved.get("speed"), (int, float)):
                    prefs["speed"] = max(0.75, min(1.35, float(saved["speed"])))
        except Exception:
            pass
    if prefs["voice"] not in BRITISH_MALE_VOICES:
        prefs["voice"] = DEFAULT_VOICE
    return prefs


def save_voice_prefs(voice: str, speed: float | None = None) -> dict[str, Any]:
    if voice not in BRITISH_MALE_VOICES:
        raise ValueError(f"Unsupported British male voice '{voice}'. Choose one of: {', '.join(BRITISH_MALE_VOICES)}")
    cur = load_voice_prefs()
    cur["voice"] = voice
    if speed is not None:
        cur["speed"] = max(0.75, min(1.35, float(speed)))
    PREFS_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = PREFS_PATH.with_name(f"{PREFS_PATH.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(cur, indent=2), encoding="utf-8")
    os.replace(tmp, PREFS_PATH)
    return cur


def _download_atomic(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": "LaCasaDelContenido-VoiceStudio/1.0"})
    with urllib.request.urlopen(req, timeout=300) as resp, part.open("wb") as fh:
        shutil.copyfileobj(resp, fh, length=1024 * 256)
    os.replace(part, dest)


def ensure_kokoro_models() -> tuple[Path, Path]:
    if not VOICES_FILE.exists() or VOICES_FILE.stat().st_size < 1_000_000:
        _download_atomic(VOICES_URL, VOICES_FILE)
    if not MODEL_FILE.exists() or MODEL_FILE.stat().st_size < 50_000_000:
        _download_atomic(MODEL_URL, MODEL_FILE)
    return MODEL_FILE, VOICES_FILE


def clean_for_speech(text: str) -> str:
    """Strip emojis, markdown, URLs, and box lines so Kokoro reads clean British English."""
    out = re.sub(r"https?://\S+", "", text)
    out = out.replace("—", ", ").replace("–", ", ").replace("•", ". ")
    out = re.sub(r"[*_`#~|━─]+", " ", out)
    out = re.sub(r"[^\x20-\x7E\n]", " ", out)
    out = re.sub(r"\s+", " ", out).strip()
    return out


def _split_chunks(text: str, max_chars: int = 280) -> list[str]:
    clean = clean_for_speech(text)
    if not clean:
        return []
    sentences = re.split(r"(?<=[.!?])\s+", clean)
    chunks: list[str] = []
    cur = ""
    for s in sentences:
        s = s.strip()
        if not s:
            continue
        if len(cur) + len(s) + 1 <= max_chars:
            cur = f"{cur} {s}".strip()
        else:
            if cur:
                chunks.append(cur)
            if len(s) <= max_chars:
                cur = s
            else:
                words = s.split()
                cur = ""
                for w in words:
                    if len(cur) + len(w) + 1 <= max_chars:
                        cur = f"{cur} {w}".strip()
                    else:
                        if cur:
                            chunks.append(cur)
                        cur = w
    if cur:
        chunks.append(cur)
    return chunks


def build_spoken_executive_briefing(snap: dict[str, Any], rd: dict[str, Any] | None = None) -> str:
    """Craft a polished, natural spoken British executive briefing from live HQ snapshot data."""
    rd = rd or {}
    hour = datetime.now().hour
    greeting = "Good morning" if hour < 12 else ("Good afternoon" if hour < 18 else "Good evening")

    studio_name = str(snap.get("studio_name") or "La Casa del Contenido")
    videos = snap.get("videos") or []
    jobs = snap.get("recent_jobs") or []
    uploads = snap.get("recent_uploads") or []
    sched = snap.get("scheduler") or {}
    cfg = sched.get("config") or {}

    done_jobs = sum(1 for j in jobs if j.get("status") == "completed")
    ok_uploads = sum(1 for u in uploads if u.get("status") == "ok")
    used_clips = int(snap.get("used_clips_count", 0) or 0)
    active_props = [p for p in (rd.get("proposals") or []) if p.get("status") not in ("discarded", "rolled_back")]

    mode_raw = str(cfg.get("mode") or "manual_only")
    mode_spoken = {
        "manual_only": "paused on manual on-demand mode",
        "semi_daily": "active in semi-daily preview mode",
        "drafts_daily": "active in safe drafts daily mode",
    }.get(mode_raw, mode_raw.replace("_", " "))

    next_lbl = clean_for_speech(str(sched.get("next_run_label") or ""))
    sched_line = f"Daily automation is currently {mode_spoken}."
    if mode_raw != "manual_only" and next_lbl and "paused" not in next_lbl.lower():
        sched_line += f" {next_lbl}."

    if len(active_props) == 0:
        rd_line = "In research and development, Palermo reports all systems steady with no pending upgrades."
    elif len(active_props) == 1:
        rd_line = f"In research and development, Palermo has one active proposal awaiting your review: {active_props[0].get('title', 'an engineering upgrade')}."
    else:
        rd_line = f"In research and development, Palermo currently has {len(active_props)} active proposals ready for your review on the 3D headquarters dashboard."

    vid_word = "short" if len(videos) == 1 else "shorts"
    upload_word = "safe draft" if ok_uploads == 1 else "safe drafts"

    parts = [
        f"{greeting}, Boss. Here is your {studio_name} executive studio briefing.",
        f"You currently have {len(videos)} rendered {vid_word} ready in the library, with {used_clips} unique source clips tracked across your archive.",
        f"Your crew has completed {done_jobs} of the last {len(jobs)} production runs, and Helsinki has staged {ok_uploads} {upload_word}.",
        sched_line,
        rd_line,
        "Your full written summary and downloadable PDF dossier are attached above. Standing by for your next command.",
    ]
    return " ".join(parts)


def synthesize_ogg(
    text: str,
    out_ogg: Path,
    *,
    voice: str | None = None,
    speed: float | None = None,
) -> Path:
    """Synthesize spoken British Male audio locally via Kokoro-ONNX and encode to Telegram `.ogg` Opus."""
    import numpy as np
    import soundfile as sf
    from kokoro_onnx import Kokoro

    prefs = load_voice_prefs()
    chosen_voice = voice if voice in BRITISH_MALE_VOICES else prefs["voice"]
    chosen_speed = float(speed if speed is not None else prefs["speed"])
    chunks = _split_chunks(text)
    if not chunks:
        raise ValueError("Nothing speakable after cleaning text.")

    model_path, voices_path = ensure_kokoro_models()
    kokoro = Kokoro(str(model_path), str(voices_path))
    segments: list[Any] = []
    sample_rate = 24000
    try:
        for idx, chunk in enumerate(chunks):
            samples, sr = kokoro.create(chunk, voice=chosen_voice, speed=chosen_speed, lang="en-gb")
            sample_rate = int(sr)
            segments.append(np.asarray(samples, dtype=np.float32))
            if idx < len(chunks) - 1:
                segments.append(np.zeros(int(sample_rate * 0.22), dtype=np.float32))
    finally:
        # Immediately release ONNX session memory so idle RAM stays near 0 MB!
        del kokoro
        gc.collect()

    audio = np.concatenate(segments) if len(segments) > 1 else segments[0]
    peak = float(np.max(np.abs(audio))) if audio.size else 0.0
    if peak > 0.01:
        audio = audio * (0.92 / peak)

    out_ogg.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise RuntimeError("ffmpeg not found in PATH — required to encode Telegram Opus .ogg voice notes.")

    with tempfile.TemporaryDirectory(prefix="kokoro_tts_") as tmpd:
        wav_path = Path(tmpd) / "briefing.wav"
        sf.write(str(wav_path), audio, sample_rate, subtype="PCM_16")
        cmd = [
            ffmpeg_bin,
            "-y",
            "-v",
            "error",
            "-i",
            str(wav_path),
            "-c:a",
            "libopus",
            "-b:a",
            "48k",
            "-ar",
            "48000",
            "-ac",
            "1",
            "-application",
            "voip",
            str(out_ogg),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if proc.returncode != 0 or not out_ogg.exists() or out_ogg.stat().st_size < 512:
            raise RuntimeError(f"ffmpeg Opus encoding failed: {(proc.stderr or proc.stdout).strip()[:240]}")

    return out_ogg


def transcribe_audio(
    audio_path: Path,
    *,
    model_size: str | None = None,
) -> dict[str, Any]:
    """
    Transcribe a Telegram `.ogg`/`.mp3`/`.wav` voice note 100% locally on CPU via `faster-whisper` (`int8`).
    Loads on demand and releases RAM immediately after returning so idle RAM stays near 0 MB.
    """
    from faster_whisper import WhisperModel

    if not audio_path.exists() or audio_path.stat().st_size < 256:
        raise FileNotFoundError(f"Audio file missing or empty: {audio_path}")

    chosen_model = (model_size or os.environ.get("WHISPER_MODEL", "base")).strip() or "base"
    WHISPER_DIR.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

    model = WhisperModel(
        chosen_model,
        device="cpu",
        compute_type="int8",
        download_root=str(WHISPER_DIR),
    )
    try:
        segments, info = model.transcribe(
            str(audio_path),
            beam_size=3,
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 400},
        )
        text_parts = [seg.text.strip() for seg in segments if seg.text and seg.text.strip()]
        transcript = re.sub(r"\s+", " ", " ".join(text_parts)).strip()
        return {
            "ok": bool(transcript),
            "text": transcript,
            "language": getattr(info, "language", "en") or "en",
            "duration_sec": round(float(getattr(info, "duration", 0.0) or 0.0), 1),
            "model": chosen_model,
        }
    finally:
        del model
        gc.collect()


def main() -> int:
    parser = argparse.ArgumentParser(description="Local Kokoro-82M British Male Voice Studio & Whisper STT")
    parser.add_argument("--text", help="Text to speak into an .ogg voice file")
    parser.add_argument("--transcribe", help="Path to audio file (.ogg/.wav/.mp3) to transcribe locally")
    parser.add_argument("--out", default=str(LOGS_DIR / "voice-test.ogg"), help="Output .ogg path")
    parser.add_argument("--voice", choices=list(BRITISH_MALE_VOICES.keys()), default=None)
    parser.add_argument("--speed", type=float, default=None)
    parser.add_argument("--list-voices", action="store_true")
    args = parser.parse_args()

    if args.list_voices:
        print(json.dumps({"current": load_voice_prefs(), "voices": BRITISH_MALE_VOICES}, indent=2))
        return 0

    if args.transcribe:
        print(json.dumps(transcribe_audio(Path(args.transcribe)), indent=2, ensure_ascii=False))
        return 0

    txt = args.text or "Good evening, Boss. La Casa del Contenido local British voice studio is online and ready for your executive reports."
    out = synthesize_ogg(txt, Path(args.out), voice=args.voice, speed=args.speed)
    print(json.dumps({"ok": True, "path": str(out), "bytes": out.stat().st_size, "voice": args.voice or load_voice_prefs()["voice"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
