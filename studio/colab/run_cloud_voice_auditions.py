#!/usr/bin/env python3
"""
La Casa del Contenido — Cloud Voice Studio Runner for Google Colab T4 GPU (`run_cloud_voice_auditions.py`).

Executed automatically via `colab-mcp` on Google Colab's free NVIDIA T4 GPU (zero local PC lag!).
Auditions 3 expressive, breathing, emotionally acted voices on Episode 1 ("Zero Balance Makes You Invisible"):
  1. `Chatterbox` (Resemble AI, MIT) cloned directly from Sample 3's youthful timbre + high emotion dial (`exaggeration=0.95`)
  2. `Qwen3-TTS 1.7B CustomVoice` (`Ryan`) with shot-by-shot emotional acting instructions + natural breaths
  3. `Qwen3-TTS 1.7B CustomVoice` (`Aiden`) with shot-by-shot emotional acting instructions + natural breaths

All 3 outputs pass through SYC's clean high-pitch + energetic `1.25x`-feel mastering filter (preserving natural
human breathing pauses while trimming only long dead air >0.38s!) and cache model weights in Google Drive
(`LaCasa_3D_Library/hf_cache/`) so future episodes load fast.
"""
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import time
import numpy as np
import soundfile as sf
import torch

EP1_TEST_SHOTS = [
    {
        "shot": 1,
        "emotion": "deadpan",
        "instruct": "Energetic bright young male storyteller, punchy intriguing hook, natural quick breath after comma.",
        "exaggeration": 0.85,
        "text": "In this town, your bank balance floats above your head.",
    },
    {
        "shot": 2,
        "emotion": "shocked",
        "instruct": "Young male storyteller, sudden dramatic warning with rising urgent energy and slight disbelief.",
        "exaggeration": 1.05,
        "text": "Hit zero, and you turn completely invisible to everyone!",
    },
    {
        "shot": 3,
        "emotion": "cringe",
        "instruct": "Dry sarcastic young male voice, amused exasperation, natural conversational rhythm.",
        "exaggeration": 0.90,
        "text": "Rich kids walk around with giant green numbers glowing, and everyone treats them like celebrities.",
    },
    {
        "shot": 4,
        "emotion": "scared",
        "instruct": "Tense hushed dramatic storytelling tone, building suspense then sudden shock.",
        "exaggeration": 1.15,
        "text": "Yesterday, I watched a guy buy one iced coffee. His balance dropped from five dollars... to zero. He vanished right in front of the cashier!",
    },
    {
        "shot": 5,
        "emotion": "sad",
        "instruct": "Quiet, vulnerable, nervous young male voice, sincere worry with a small sigh.",
        "exaggeration": 0.95,
        "text": "My name is Zack, and my balance is fourteen. Fourteen bucks has to last me until Friday... or I get erased.",
    },
    {
        "shot": 6,
        "emotion": "shocked",
        "instruct": "Excited urgent cliffhanger CTA, high engaging energy inviting viewers to vote in comments.",
        "exaggeration": 1.10,
        "text": "Comment A to keep the thousand dollar card, or B to save the invisible kid. Top comments decide Part 2!",
    },
]


def master_expressive_audio(src_wav: pathlib.Path, dst_mp3: pathlib.Path, *, pitch: float = 1.12, tempo: float = 1.16) -> pathlib.Path:
    """Keep natural human breaths (<0.38s), cleanly lift pitch & energy with rubberband, broadcast EQ + -14 LUFS."""
    af = (
        f"silenceremove=stop_periods=-1:stop_duration=0.38:stop_threshold=-42dB,"
        f"rubberband=pitch={pitch:.3f}:tempo={tempo:.3f}:pitchq=quality,"
        f"highpass=f=85,equalizer=f=3400:t=q:w=1.4:g=2.5,"
        f"acompressor=threshold=-16dB:ratio=3:attack=5:release=65,"
        f"loudnorm=I=-14:TP=-1.5:LRA=9"
    )
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(src_wav), "-af", af, "-ar", "44100", "-b:a", "192k", str(dst_mp3)], check=True)
    return dst_mp3


def run_qwen3_auditions(out_dir: pathlib.Path) -> list[dict]:
    from qwen_tts import Qwen3TTSModel

    cap = torch.cuda.get_device_capability(0)[0]
    dtype = torch.bfloat16 if cap >= 8 else torch.float16
    t_load = time.time()
    model = Qwen3TTSModel.from_pretrained(
        "Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice",
        device_map="cuda:0",
        dtype=dtype,
        attn_implementation="sdpa",
    )
    load_sec = round(time.time() - t_load, 1)
    results = []
    for spk, pitch_f, tempo_f in [("Ryan", 1.14, 1.18), ("Aiden", 1.10, 1.18)]:
        t0 = time.time()
        chunks = []
        sr_out = 24000
        for sh in EP1_TEST_SHOTS:
            wavs, sr_out = model.generate_custom_voice(
                text=sh["text"],
                language="English",
                speaker=spk,
                instruct=sh["instruct"],
            )
            chunks.append(wavs[0].astype(np.float32))
            # Natural 0.18s human micro-breath between emotional story beats
            chunks.append(np.zeros(int(sr_out * 0.18), dtype=np.float32))
        raw_wav = out_dir / f"raw_qwen3_{spk.lower()}.wav"
        mp3_fp = out_dir / f"cloud_qwen3_{spk.lower()}_expressive.mp3"
        full = np.concatenate(chunks)
        sf.write(str(raw_wav), full, sr_out)
        master_expressive_audio(raw_wav, mp3_fp, pitch=pitch_f, tempo=tempo_f)
        gen_sec = round(time.time() - t0, 1)
        dur = round(len(full) / sr_out / tempo_f, 1)
        results.append({"engine": f"qwen3_tts:{spk}", "load_sec": load_sec, "gen_sec": gen_sec, "dur_sec": dur, "mp3": str(mp3_fp)})
    del model
    torch.cuda.empty_cache()
    return results


def run_chatterbox_audition(out_dir: pathlib.Path, ref_audio_path: pathlib.Path) -> dict:
    import torchaudio as ta
    from chatterbox.tts import ChatterboxTTS

    t_load = time.time()
    model = ChatterboxTTS.from_pretrained(device="cuda")
    load_sec = round(time.time() - t_load, 1)
    t0 = time.time()
    chunks = []
    sr_out = model.sr
    for sh in EP1_TEST_SHOTS:
        wav = model.generate(
            text=sh["text"],
            audio_prompt_path=str(ref_audio_path),
            exaggeration=sh["exaggeration"],
            cfg_weight=0.45,
            temperature=0.85,
        )
        chunks.append(wav.squeeze().cpu().numpy().astype(np.float32))
        chunks.append(np.zeros(int(sr_out * 0.18), dtype=np.float32))
    raw_wav = out_dir / "raw_chatterbox_sample3clone.wav"
    mp3_fp = out_dir / "cloud_chatterbox_sample3clone_expressive.mp3"
    full = np.concatenate(chunks)
    sf.write(str(raw_wav), full, sr_out)
    # Sample 3 ref already has the target high pitch; just gently tighten speed & broadcast EQ!
    master_expressive_audio(raw_wav, mp3_fp, pitch=1.03, tempo=1.20)
    gen_sec = round(time.time() - t0, 1)
    dur = round(len(full) / sr_out / 1.20, 1)
    del model
    torch.cuda.empty_cache()
    return {"engine": "chatterbox:sample3_clone", "load_sec": load_sec, "gen_sec": gen_sec, "dur_sec": dur, "mp3": str(mp3_fp)}


if __name__ == "__main__":
    print(json.dumps({"ready": True, "shots": len(EP1_TEST_SHOTS)}, indent=2))
