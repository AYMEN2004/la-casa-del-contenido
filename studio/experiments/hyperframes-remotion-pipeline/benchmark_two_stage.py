#!/usr/bin/env python3
"""
Two-Stage HyperFrames -> Remotion OffthreadVideo Benchmark (Windows 11)

Measures:
  (a) Stage 1 HyperFrames Cold + Warm render timings (1080x1920, 30fps, 8s + audio)
  (b) Stage 2 Remotion OffthreadVideo render timing
  (c) Single-stage Remotion-only BaselineShort render timing
  (d) ffprobe inspection on all 3 MP4s (resolution, fps, duration, A/V PTS drift, bitrate, size, re-encode overhead)
  (e) Truthful REPORT.md generated strictly from measured results
"""

from __future__ import annotations

import json
import math
import os
import shutil
import struct
import subprocess
import sys
import time
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any

EXP_DIR = Path(__file__).resolve().parent
REPO_ROOT = EXP_DIR.parent.parent.parent
RENDERS_DIR = EXP_DIR / "renders"
PUBLIC_DIR = EXP_DIR / "public"
REPORT_PATH = EXP_DIR / "REPORT.md"

CHROME_CANDIDATES = [
    Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
    Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
]


@dataclass
class RenderResult:
    name: str
    success: bool
    elapsed_sec: float
    output_path: Path
    returncode: int
    error_tail: str = ""


def find_chrome() -> Path:
    env_chrome = os.environ.get("CHROME_EXE", "").strip()
    if env_chrome:
        p = Path(env_chrome)
        if p.exists():
            return p
    for cand in CHROME_CANDIDATES:
        if cand.exists():
            return cand
    which_chrome = shutil.which("chrome") or shutil.which("chrome.exe")
    if which_chrome:
        return Path(which_chrome)
    raise FileNotFoundError(
        "System Chrome not found. Expected at C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe"
    )


def find_npx() -> str:
    npx = shutil.which("npx.cmd") or shutil.which("npx")
    if not npx:
        raise FileNotFoundError("npx.cmd / npx not found on PATH.")
    return npx


def resolve_live_node_modules() -> Path:
    env_dir = os.environ.get("STUDIO_LIVE_REMOTION_DIR", "").strip()
    if env_dir:
        candidate = Path(env_dir) / "node_modules"
        if candidate.is_dir():
            return candidate
        raise FileNotFoundError(
            f"STUDIO_LIVE_REMOTION_DIR is set to {env_dir!r}, but {candidate} does not exist."
        )
    fallback = REPO_ROOT / "studio" / "remotion-engine" / "node_modules"
    if fallback.is_dir():
        return fallback
    raise FileNotFoundError(
        "Could not locate existing Remotion node_modules via STUDIO_LIVE_REMOTION_DIR or studio/remotion-engine/node_modules."
    )


def create_node_modules_junction(target_nm: Path) -> tuple[Path, bool]:
    local_nm = EXP_DIR / "node_modules"
    if local_nm.exists():
        return local_nm, False
    subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(local_nm), str(target_nm)],
        check=True,
        capture_output=True,
        text=True,
    )
    return local_nm, True


def remove_node_modules_junction(local_nm: Path) -> None:
    if local_nm.exists():
        # rmdir removes a Windows directory junction without touching target contents.
        subprocess.run(
            ["cmd", "/c", "rmdir", str(local_nm)],
            check=True,
            capture_output=True,
            text=True,
        )


def generate_editorial_audio(wav_path: Path, duration_sec: float = 8.0) -> None:
    """Synthesize a clean 48kHz stereo WAV with beat accents at 0s, 2s, 4s, 6s."""
    wav_path.parent.mkdir(parents=True, exist_ok=True)
    sr = 48000
    total_samples = int(sr * duration_sec)
    cut_times = (0.0, 2.0, 4.0, 6.0)
    frames = bytearray()

    for i in range(total_samples):
        t = i / sr
        # Subtle warm bass bed (110 Hz + 55 Hz)
        bed = 0.14 * math.sin(2.0 * math.pi * 110.0 * t) + 0.10 * math.sin(2.0 * math.pi * 55.0 * t)
        # Cut accent chime every 2.0s
        chime = 0.0
        for ct in cut_times:
            dt = t - ct
            if 0.0 <= dt < 0.35:
                env = math.sin(min(1.0, dt / 0.01) * math.pi / 2.0) * math.exp(-dt * 12.0)
                chime += 0.48 * env * math.sin(2.0 * math.pi * 660.0 * dt)

        val = max(-0.95, min(0.95, bed + chime))
        pcm = int(val * 32767)
        frames.extend(struct.pack("<hh", pcm, pcm))

    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(bytes(frames))


def run_timed_cmd(
    name: str,
    cmd: list[str],
    output_path: Path,
    cwd: Path,
    env: dict[str, str],
    timeout_sec: int = 300,
) -> RenderResult:
    if output_path.exists():
        output_path.unlink()
    t0 = time.perf_counter()
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd),
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout_sec,
        )
        elapsed = time.perf_counter() - t0
        ok = proc.returncode == 0 and output_path.exists() and output_path.stat().st_size > 0
        tail = ""
        if not ok:
            combined = (proc.stderr or "") + "\n" + (proc.stdout or "")
            tail = "\n".join(combined.strip().splitlines()[-15:])
        return RenderResult(
            name=name,
            success=ok,
            elapsed_sec=round(elapsed, 3),
            output_path=output_path,
            returncode=proc.returncode,
            error_tail=tail,
        )
    except subprocess.TimeoutExpired as exc:
        elapsed = time.perf_counter() - t0
        return RenderResult(
            name=name,
            success=False,
            elapsed_sec=round(elapsed, 3),
            output_path=output_path,
            returncode=-1,
            error_tail=f"Timed out after {timeout_sec}s: {exc}",
        )
    except Exception as exc:
        elapsed = time.perf_counter() - t0
        return RenderResult(
            name=name,
            success=False,
            elapsed_sec=round(elapsed, 3),
            output_path=output_path,
            returncode=-1,
            error_tail=str(exc),
        )


def parse_fps(rate_str: str | None) -> float | None:
    if not rate_str or rate_str == "0/0":
        return None
    if "/" in rate_str:
        num, den = rate_str.split("/", 1)
        den_f = float(den)
        return round(float(num) / den_f, 3) if den_f else None
    return round(float(rate_str), 3)


def probe_mp4(video_path: Path) -> dict[str, Any]:
    if not video_path.exists():
        return {"exists": False, "path": str(video_path)}

    res = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration,size,bit_rate:stream=codec_type,codec_name,width,height,r_frame_rate,avg_frame_rate,start_time,duration,bit_rate",
            "-of",
            "json",
            str(video_path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    meta = json.loads(res.stdout)
    fmt = meta.get("format", {})
    streams = meta.get("streams", [])
    vstream = next((s for s in streams if s.get("codec_type") == "video"), None)
    astream = next((s for s in streams if s.get("codec_type") == "audio"), None)

    size_bytes = int(fmt.get("size", 0) or 0)
    bitrate_bps = int(fmt.get("bit_rate", 0) or 0)
    dur_sec = float(fmt.get("duration", 0.0) or 0.0)

    v_start = float(vstream.get("start_time", 0.0)) if vstream and vstream.get("start_time") is not None else None
    a_start = float(astream.get("start_time", 0.0)) if astream and astream.get("start_time") is not None else None
    v_dur = float(vstream.get("duration", dur_sec)) if vstream and vstream.get("duration") is not None else None
    a_dur = float(astream.get("duration", dur_sec)) if astream and astream.get("duration") is not None else None

    pts_start_drift_ms = round(abs(v_start - a_start) * 1000.0, 2) if (v_start is not None and a_start is not None) else None
    pts_dur_drift_ms = round(abs(v_dur - a_dur) * 1000.0, 2) if (v_dur is not None and a_dur is not None) else None

    return {
        "exists": True,
        "path": str(video_path),
        "width": vstream.get("width") if vstream else None,
        "height": vstream.get("height") if vstream else None,
        "vcodec": vstream.get("codec_name") if vstream else None,
        "acodec": astream.get("codec_name") if astream else None,
        "has_audio": astream is not None,
        "fps": parse_fps(vstream.get("r_frame_rate")) if vstream else None,
        "duration_sec": round(dur_sec, 3),
        "pts_start_drift_ms": pts_start_drift_ms,
        "pts_dur_drift_ms": pts_dur_drift_ms,
        "bitrate_kbps": round(bitrate_bps / 1000.0, 1) if bitrate_bps else None,
        "size_bytes": size_bytes,
        "size_mb": round(size_bytes / (1024 * 1024), 3),
    }


def write_report(
    chrome_exe: Path,
    node_modules_target: Path,
    results: list[RenderResult],
    probes: dict[str, dict[str, Any]],
) -> None:
    by_name = {r.name: r for r in results}
    s1_cold = by_name["stage1_cold"]
    s1_warm = by_name["stage1_warm"]
    s2 = by_name["stage2_overlay"]
    base = by_name["baseline"]

    all_passed = all(r.success for r in results)
    p_s1 = probes.get("stage1", {})
    p_s2 = probes.get("stage2", {})
    p_base = probes.get("baseline", {})

    # Re-encode overhead calculations
    two_stage_warm_total = (
        round(s1_warm.elapsed_sec + s2.elapsed_sec, 3)
        if (s1_warm.success and s2.success)
        else None
    )
    time_overhead_vs_baseline = (
        round(two_stage_warm_total - base.elapsed_sec, 3)
        if (two_stage_warm_total is not None and base.success)
        else None
    )
    size_overhead_pct = None
    if p_s1.get("size_bytes") and p_s2.get("size_bytes"):
        size_overhead_pct = round(
            ((p_s2["size_bytes"] - p_s1["size_bytes"]) / p_s1["size_bytes"]) * 100.0, 2
        )

    # Honest verdict
    audio_ok = all(p.get("has_audio", False) for p in (p_s1, p_s2, p_base) if p.get("exists"))
    res_ok = all(
        p.get("width") == 1080 and p.get("height") == 1920
        for p in (p_s1, p_s2, p_base)
        if p.get("exists")
    )
    if not all_passed:
        failed_names = [r.name for r in results if not r.success]
        verdict = f"NOT VIABLE (FAILED: {', '.join(failed_names)})"
    elif not audio_ok or not res_ok:
        verdict = "NOT VIABLE (QC MISMATCH: missing audio stream or wrong resolution)"
    else:
        verdict = "VIABLE (ALL STAGES PASSED)"

    lines = [
        "# Two-Stage HyperFrames + Remotion Benchmark Report",
        "",
        f"**Verdict:** `{verdict}`",
        "",
        "## Environment",
        f"- Chrome executable: `{chrome_exe}`",
        f"- Remotion `node_modules` junction source: `{node_modules_target}`",
        "- Target spec: `1080x1920`, `30 fps`, `8.0s` (`240` frames), H.264 + AAC stereo",
        "",
        "## Render Timings",
        "| Stage | Status | Elapsed (s) | Return Code | Output |",
        "| --- | --- | ---: | ---: | --- |",
    ]

    for r in results:
        status = "PASS" if r.success else "FAIL"
        lines.append(
            f"| {r.name} | {status} | {r.elapsed_sec:.3f} | {r.returncode} | `{r.output_path.name}` |"
        )

    lines += [
        "",
        "## FFprobe Telemetry",
        "| Clip | Resolution | FPS | Duration (s) | Video/Audio | Start PTS Drift (ms) | Dur Drift (ms) | Bitrate (kbps) | Size (MB) |",
        "| --- | --- | ---: | ---: | --- | ---: | ---: | ---: | ---: |",
    ]

    for label, p in [("Stage 1 (HyperFrames)", p_s1), ("Stage 2 (Remotion OffthreadVideo)", p_s2), ("Baseline (Remotion Single-Stage)", p_base)]:
        if not p.get("exists"):
            lines.append(f"| {label} | N/A | N/A | N/A | N/A | N/A | N/A | N/A | N/A |")
            continue
        res_str = f"{p.get('width')}x{p.get('height')}"
        codecs = f"{p.get('vcodec')}/{p.get('acodec') or 'NONE'}"
        s_drift = f"{p['pts_start_drift_ms']}" if p.get("pts_start_drift_ms") is not None else "N/A"
        d_drift = f"{p['pts_dur_drift_ms']}" if p.get("pts_dur_drift_ms") is not None else "N/A"
        br = f"{p['bitrate_kbps']}" if p.get("bitrate_kbps") is not None else "N/A"
        lines.append(
            f"| {label} | {res_str} | {p.get('fps')} | {p.get('duration_sec')} | {codecs} | {s_drift} | {d_drift} | {br} | {p.get('size_mb')} |"
        )

    lines += [
        "",
        "## Re-Encode & Pipeline Overhead",
        f"- Stage 1 Cold -> Warm speedup: "
        + (
            f"{round(s1_cold.elapsed_sec - s1_warm.elapsed_sec, 3)}s"
            if (s1_cold.success and s1_warm.success)
            else "N/A (Stage 1 failed)"
        ),
        f"- Two-Stage Warm Total (Stage 1 Warm + Stage 2): "
        + (f"{two_stage_warm_total:.3f}s" if two_stage_warm_total is not None else "N/A"),
        f"- Single-Stage Baseline Total: "
        + (f"{base.elapsed_sec:.3f}s" if base.success else "N/A"),
        f"- Two-Stage vs Baseline Time Delta: "
        + (f"{time_overhead_vs_baseline:+.3f}s" if time_overhead_vs_baseline is not None else "N/A"),
        f"- Stage 2 vs Stage 1 File Size Delta (re-encode overhead): "
        + (f"{size_overhead_pct:+.2f}%" if size_overhead_pct is not None else "N/A"),
    ]

    failures = [r for r in results if not r.success]
    if failures:
        lines += ["", "## Failure Details"]
        for f in failures:
            lines += [
                f"### `{f.name}` (rc={f.returncode})",
                "```text",
                f.error_tail or "(no stderr/stdout captured)",
                "```",
            ]

    REPORT_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    RENDERS_DIR.mkdir(parents=True, exist_ok=True)
    PUBLIC_DIR.mkdir(parents=True, exist_ok=True)

    chrome_exe = find_chrome()
    npx = find_npx()
    target_nm = resolve_live_node_modules()

    # Generate 8.0s editorial audio track for Stage 1 and BaselineShort
    stage1_audio = EXP_DIR / "stage1_audio.wav"
    generate_editorial_audio(stage1_audio, duration_sec=8.0)
    shutil.copy2(stage1_audio, PUBLIC_DIR / "stage1_audio.wav")

    env = os.environ.copy()
    env["PUPPETEER_EXECUTABLE_PATH"] = str(chrome_exe)
    env["CHROME_PATH"] = str(chrome_exe)
    env["HYPERFRAMES_CHROME_PATH"] = str(chrome_exe)

    local_nm, created_junction = create_node_modules_junction(target_nm)
    results: list[RenderResult] = []
    probes: dict[str, dict[str, Any]] = {}

    try:
        # (a) Stage 1 HyperFrames Cold + Warm
        s1_cold_out = RENDERS_DIR / "stage1_cold.mp4"
        s1_warm_out = RENDERS_DIR / "stage1_warm.mp4"

        s1_cold = run_timed_cmd(
            name="stage1_cold",
            cmd=[
                npx,
                "--yes",
                "hyperframes",
                "render",
                "--composition",
                "stage1_editorial.html",
                "--output",
                str(s1_cold_out),
            ],
            output_path=s1_cold_out,
            cwd=EXP_DIR,
            env=env,
        )
        results.append(s1_cold)

        s1_warm = run_timed_cmd(
            name="stage1_warm",
            cmd=[
                npx,
                "--yes",
                "hyperframes",
                "render",
                "--composition",
                "stage1_editorial.html",
                "--output",
                str(s1_warm_out),
            ],
            output_path=s1_warm_out,
            cwd=EXP_DIR,
            env=env,
        )
        results.append(s1_warm)

        # (b) Stage 2 Remotion OffthreadVideo
        stage1_artifact = s1_warm_out if s1_warm.success else (s1_cold_out if s1_cold.success else None)
        s2_out = RENDERS_DIR / "stage2_output.mp4"
        if stage1_artifact is not None:
            shutil.copy2(stage1_artifact, PUBLIC_DIR / "stage1_input.mp4")
            s2_res = run_timed_cmd(
                name="stage2_overlay",
                cmd=[
                    npx,
                    "remotion",
                    "render",
                    "src/index.ts",
                    "Stage2Overlay",
                    str(s2_out),
                    f"--browser-executable={chrome_exe}",
                    "--concurrency=6",
                    "--x264-preset=veryfast",
                ],
                output_path=s2_out,
                cwd=EXP_DIR,
                env=env,
            )
        else:
            s2_res = RenderResult(
                name="stage2_overlay",
                success=False,
                elapsed_sec=0.0,
                output_path=s2_out,
                returncode=-1,
                error_tail="Skipped because Stage 1 HyperFrames did not produce an MP4.",
            )
        results.append(s2_res)

        # (c) Single-stage Remotion BaselineShort
        base_out = RENDERS_DIR / "baseline_output.mp4"
        base_res = run_timed_cmd(
            name="baseline",
            cmd=[
                npx,
                "remotion",
                "render",
                "src/index.ts",
                "BaselineShort",
                str(base_out),
                f"--browser-executable={chrome_exe}",
                "--concurrency=6",
                "--x264-preset=veryfast",
            ],
            output_path=base_out,
            cwd=EXP_DIR,
            env=env,
        )
        results.append(base_res)

        # (d) ffprobe on all 3 MP4s
        if stage1_artifact is not None:
            probes["stage1"] = probe_mp4(stage1_artifact)
        if s2_res.success:
            probes["stage2"] = probe_mp4(s2_out)
        if base_res.success:
            probes["baseline"] = probe_mp4(base_out)

        # (e) Write truthful REPORT.md
        write_report(chrome_exe, target_nm, results, probes)

        summary = {
            "all_passed": all(r.success for r in results),
            "report_path": str(REPORT_PATH),
            "timings": {r.name: {"success": r.success, "elapsed_sec": r.elapsed_sec} for r in results},
            "probes": probes,
        }
        print(json.dumps(summary, indent=2))
        return 0 if summary["all_passed"] else 1
    finally:
        if created_junction:
            remove_node_modules_junction(local_nm)


if __name__ == "__main__":
    raise SystemExit(main())
