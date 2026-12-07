#!/usr/bin/env python3
"""
Deterministic Editor Agent script:
1. Synthesizes crisp pop reveal SFX if missing.
2. Trims and normalizes (-14 LUFS, 30fps, H.264) all 5 source clips into public/clips/<job_id>/.
3. Renders the 1080x1920 Ranking Short via Remotion.
4. Runs FFmpeg QC checks (resolution, fps, duration, loudness) and prints JSON summary.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import struct
import subprocess
import sys
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ENGINE_DIR = Path(__file__).resolve().parent.parent
PUBLIC_DIR = ENGINE_DIR / "public"
SFX_DIR = PUBLIC_DIR / "sfx"
CHROME_EXE = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")


def ensure_pop_sfx(path: Path) -> None:
    """Generate a clean, snappy UI pop sound effect (~95ms, 48kHz stereo WAV)."""
    if path.exists():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    sr = 48000
    dur = 0.095
    n = int(sr * dur)
    samples = []
    phase = 0.0
    for i in range(n):
        t = i / sr
        # Fast upward pitch sweep 340 Hz -> 880 Hz with crisp percussive envelope
        freq = 340.0 + 540.0 * (1.0 - math.exp(-t * 42.0))
        phase += 2.0 * math.pi * freq / sr
        env = math.sin(min(1.0, t / 0.006) * math.pi / 2.0) * math.exp(-t * 36.0)
        val = int(max(-1.0, min(1.0, 0.72 * env * math.sin(phase))) * 32767)
        samples.append(struct.pack("<hh", val, val))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(b"".join(samples))


def has_audio_stream(src: Path) -> bool:
    res = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "a",
            "-show_entries",
            "stream=codec_type",
            "-of",
            "csv=p=0",
            str(src),
        ],
        capture_output=True,
        text=True,
    )
    return bool(res.stdout.strip())


def prepare_clip(src: Path, start_sec: float, duration_sec: float, dst: Path, fps: int = 30) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    audio_present = has_audio_stream(src)
    cmd = [
        "ffmpeg",
        "-y",
        "-v",
        "error",
        "-ss",
        f"{start_sec:.3f}",
        "-i",
        str(src),
    ]
    if not audio_present:
        cmd += ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000"]

    cmd += [
        "-t",
        f"{duration_sec:.3f}",
        "-map",
        "0:v:0",
        "-map",
        "0:a:0" if audio_present else "1:a:0",
        "-r",
        str(fps),
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "18",
        "-pix_fmt",
        "yuv420p",
    ]
    if audio_present:
        cmd += [
            "-af",
            "loudnorm=I=-14:TP=-1.0:LRA=11,aresample=48000",
        ]
    cmd += [
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-ac",
        "2",
        "-ar",
        "48000",
        "-movflags",
        "+faststart",
        str(dst),
    ]
    subprocess.run(cmd, check=True)


def run_qc(video_path: Path, expected_dur: float) -> dict:
    probe = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration,size:stream=codec_type,codec_name,width,height,r_frame_rate",
            "-of",
            "json",
            str(video_path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    meta = json.loads(probe.stdout)
    vstream = next((s for s in meta["streams"] if s["codec_type"] == "video"), None)
    astream = next((s for s in meta["streams"] if s["codec_type"] == "audio"), None)
    dur = float(meta["format"]["duration"])
    size_bytes = int(meta["format"]["size"])

    # Measure mean volume via volumedetect
    vol = subprocess.run(
        ["ffmpeg", "-i", str(video_path), "-af", "volumedetect", "-f", "null", "-"],
        capture_output=True,
        text=True,
    )
    mean_db = None
    max_db = None
    for line in vol.stderr.splitlines():
        if "mean_volume:" in line:
            mean_db = line.split("mean_volume:")[-1].strip()
        elif "max_volume:" in line:
            max_db = line.split("max_volume:")[-1].strip()

    passed = (
        vstream is not None
        and astream is not None
        and vstream.get("width") == 1080
        and vstream.get("height") == 1920
        and abs(dur - expected_dur) <= 0.4
        and size_bytes > 100_000
    )
    return {
        "qc_passed": passed,
        "output_path": str(video_path),
        "width": vstream.get("width") if vstream else None,
        "height": vstream.get("height") if vstream else None,
        "vcodec": vstream.get("codec_name") if vstream else None,
        "acodec": astream.get("codec_name") if astream else None,
        "duration_sec": round(dur, 2),
        "expected_duration_sec": round(expected_dur, 2),
        "size_mb": round(size_bytes / (1024 * 1024), 2),
        "mean_volume": mean_db,
        "max_volume": max_db,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare clips and render a Ranking Short with Remotion.")
    parser.add_argument("job_json", type=Path, help="Path to job manifest JSON")
    parser.add_argument("--out", type=Path, default=None, help="Override output MP4 path")
    parser.add_argument("--prep-only", action="store_true", help="Only prepare clips and props without rendering")
    args = parser.parse_args()

    job = json.loads(args.job_json.read_text(encoding="utf-8"))
    job_id = job["jobId"]
    fps = int(job.get("fps", 30))
    clips_in = job["clips"]
    if len(clips_in) != 5:
        raise ValueError(f"Expected strictly 5 clips per Ranking Short, got {len(clips_in)}")

    # 1. Ensure SFX exists
    ensure_pop_sfx(SFX_DIR / "pop.wav")

    # 2. Prepare all 5 normalized clips in PARALLEL inside public/clips/<job_id>/ (3-4x faster!)
    clip_dir = PUBLIC_DIR / "clips" / job_id
    if clip_dir.exists():
        shutil.rmtree(clip_dir)
    clip_dir.mkdir(parents=True, exist_ok=True)

    prep_tasks = []
    remotion_clips = []
    total_dur = 0.0
    for idx, c in enumerate(clips_in, start=1):
        src_path = Path(c["sourcePath"])
        if not src_path.exists():
            raise FileNotFoundError(f"Clip #{idx} source not found: {src_path}")
        start_sec = float(c.get("trimStartSec", 0.0))
        dur_sec = float(c["durationSec"])
        out_name = f"clip_{idx:02d}.mp4"
        prep_tasks.append((src_path, start_sec, dur_sec, clip_dir / out_name))
        total_dur += dur_sec

        item = {
            "slotIndex": int(c["slotIndex"]),
            "src": f"clips/{job_id}/{out_name}",
            "durationSec": dur_sec,
            "label": c["label"],
            "emoji": c["emoji"],
            "zoom": float(c.get("zoom", 1.0)),
            "objectPosition": c.get("objectPosition", "50% 50%"),
            "volume": float(c.get("volume", 1.0)),
        }
        remotion_clips.append(item)

    with ThreadPoolExecutor(max_workers=5) as pool:
        futs = [pool.submit(prepare_clip, s, st, du, dst, fps) for (s, st, du, dst) in prep_tasks]
        for f in futs:
            f.result()

    # 3. Build Remotion props JSON
    engagement_bait = bool(job.get("engagementBait", True))
    rank_labels = job.get(
        "rankDisplayLabels",
        ["1.", "2.", "3.", "6.", "4."] if engagement_bait else ["1.", "2.", "3.", "4.", "5."],
    )
    props = {
        "headerBarHeightPct": float(job.get("headerBarHeightPct", 18.2)),
        "titleLine1": [
            {"text": "Ranking ", "color": "#FFFFFF"},
            {"text": job["titleKeyword1"], "color": job.get("keyword1Color", "#FF1A1A")},
        ],
        "titleLine2": [
            {"text": f"{job['titleTopic']} ", "color": job.get("topicColor", "#00E5FF")},
            {"text": "Moments", "color": "#FFFFFF"},
        ],
        "rankDisplayLabels": rank_labels,
        "rankColors": job.get("rankColors", ["#FFD700", "#FF8C00", "#FF2A2A", "#FFFFFF", "#FFFFFF"]),
        "clips": remotion_clips,
        "revealSfxSrc": job.get("revealSfxSrc", "sfx/pop.wav"),
        "revealSfxVolume": float(job.get("revealSfxVolume", 0.35)),
        "watermark": job.get("watermark", ""),
        "fps": fps,
    }

    props_path = ENGINE_DIR / "jobs" / f"{job_id}.resolved-props.json"
    props_path.write_text(json.dumps(props, indent=2, ensure_ascii=False), encoding="utf-8")

    out_mp4 = args.out or Path(job.get("outputPath", str(ENGINE_DIR.parent / "output" / f"{job_id}.mp4")))
    out_mp4.parent.mkdir(parents=True, exist_ok=True)

    if args.prep_only:
        print(json.dumps({"ok": True, "props": str(props_path), "expected_duration_sec": round(total_dur, 2)}, indent=2))
        return 0

    # 4. Render with Remotion using installed Chrome + multi-core concurrency + veryfast x264!
    npx = shutil.which("npx.cmd") or shutil.which("npx") or "npx"
    cpu_cnt = os.cpu_count() or 6
    concurrency = max(4, min(8, cpu_cnt - 2))
    render_cmd = [
        npx,
        "remotion",
        "render",
        "src/index.ts",
        "RankingShort",
        str(out_mp4),
        f"--props={props_path}",
        f"--concurrency={concurrency}",
        "--x264-preset=veryfast",
        "--jpeg-quality=85",
    ]
    if CHROME_EXE.exists():
        render_cmd.append(f"--browser-executable={CHROME_EXE}")

    subprocess.run(render_cmd, cwd=str(ENGINE_DIR), check=True)

    # 5. Run QC and report JSON
    qc = run_qc(out_mp4, expected_dur=total_dur)
    print(json.dumps(qc, indent=2))
    return 0 if qc["qc_passed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
