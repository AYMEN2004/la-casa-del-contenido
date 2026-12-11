# Two-Stage HyperFrames + Remotion Pipeline Benchmark

Self-contained Windows 11 benchmark evaluating a two-stage Shorts rendering workflow:

1. **Stage 1 (HyperFrames):** `stage1_editorial.html` renders a `1080x1920`, `30 fps`, `8.0s` multi-cut editorial sequence with CSS transitions and a synthesized `48 kHz` stereo WAV audio track (`stage1_audio.wav`).
2. **Stage 2 (Remotion `OffthreadVideo`):** `Stage2Overlay.tsx` ingests the Stage 1 MP4 via `<OffthreadVideo>` and layers code-driven kinetic overlays (progress bar, header, rank badges, and captions).
3. **Baseline (Remotion Single-Stage):** `BaselineShort.tsx` renders an equivalent `8.0s` `1080x1920` `30 fps` Short directly in Remotion for an apples-to-apples comparison.

## Files

- `stage1_editorial.html` — HyperFrames HTML/CSS/audio composition (4 cuts x 2.0s).
- `Stage2Overlay.tsx` — Remotion `OffthreadVideo` overlay composition.
- `BaselineShort.tsx` — Comparable single-stage Remotion composition.
- `src/index.ts`, `src/Root.tsx`, `remotion.config.ts`, `package.json`, `tsconfig.json` — Minimal Remotion entry.
- `benchmark_two_stage.py` — Automated Windows-safe runner (`npx.cmd`, temporary `node_modules` junction from `STUDIO_LIVE_REMOTION_DIR`, system Chrome `--browser-executable` + `--concurrency=6 --x264-preset=veryfast`, `ffprobe` telemetry, and truthful `REPORT.md` output).

## Running

```powershell
$env:STUDIO_LIVE_REMOTION_DIR = "C:\path\to\studio\remotion-engine"
python studio\experiments\hyperframes-remotion-pipeline\benchmark_two_stage.py
```

The script cleans up its temporary `node_modules` junction automatically and writes measured results to `REPORT.md`.
