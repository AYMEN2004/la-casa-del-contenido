# Two-Stage HyperFrames + Remotion Benchmark Report

**Verdict:** `VIABLE (ALL STAGES PASSED)`

## Environment
- Chrome executable: `C:\Program Files\Google\Chrome\Application\chrome.exe`
- Remotion `node_modules` junction source: `C:\Users\mark computer\Videos\yt\studio\remotion-engine\node_modules`
- Target spec: `1080x1920`, `30 fps`, `8.0s` (`240` frames), H.264 + AAC stereo

## Render Timings
| Stage | Status | Elapsed (s) | Return Code | Output |
| --- | --- | ---: | ---: | --- |
| stage1_cold | PASS | 75.488 | 0 | `stage1_cold.mp4` |
| stage1_warm | PASS | 37.610 | 0 | `stage1_warm.mp4` |
| stage2_overlay | PASS | 71.868 | 0 | `stage2_output.mp4` |
| baseline | PASS | 37.119 | 0 | `baseline_output.mp4` |

## FFprobe Telemetry
| Clip | Resolution | FPS | Duration (s) | Video/Audio | Start PTS Drift (ms) | Dur Drift (ms) | Bitrate (kbps) | Size (MB) |
| --- | --- | ---: | ---: | --- | ---: | ---: | ---: | ---: |
| Stage 1 (HyperFrames) | 1080x1920 | 30.0 | 8.0 | h264/aac | 0.0 | 0.0 | 1782.4 | 1.7 |
| Stage 2 (Remotion OffthreadVideo) | 1080x1920 | 30.0 | 8.0 | h264/aac | 0.0 | 0.0 | 2606.6 | 2.486 |
| Baseline (Remotion Single-Stage) | 1080x1920 | 30.0 | 8.0 | h264/aac | 0.0 | 0.0 | 1416.6 | 1.351 |

## Re-Encode & Pipeline Overhead
- Stage 1 Cold -> Warm speedup: 37.878s
- Two-Stage Warm Total (Stage 1 Warm + Stage 2): 109.478s
- Single-Stage Baseline Total: 37.119s
- Two-Stage vs Baseline Time Delta: +72.359s
- Stage 2 vs Stage 1 File Size Delta (re-encode overhead): +46.24%
