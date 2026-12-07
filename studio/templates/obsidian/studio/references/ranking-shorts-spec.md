---
title: Ranking Shorts Reference Spec (Remotion)
type: reference-spec
tags: [studio, reference, remotion, ranking]
---

# Ranking Shorts Production Spec (Remotion 9:16)

## 1. Core Format & Pacing Blueprint
- **Canvas:** `1080×1920` (9:16 vertical, `30 fps`).
- **Header Style:** Solid pure black `#000000` top bar (`0%–18.2%` height); video cleanly framed below.
- **Fixed 2-Line Title Pattern:**
  - Line 1: `Ranking` (white) + `<Keyword1>` (`#FF1A1A` red: *Funniest / Best / Wildest / Weirdest*)
  - Line 2: `<2-Word Topic>` (bright accent hex, e.g. `#00E5FF` cyan or `#FF9F1C` orange) + `Moments` (white)
- **Strict Clip Count:** **5 clips total** from distinct creators / distinct source videos.
- **Adaptive Clip-Aware Pacing:** Preserve natural comedic build-ups (`3.5s–5.5s` before peak + `1.5s–2.5s` aftermath) on build-up clips, and start at `0.0s` (`4.5s–7.5s`) on instant-action clips. Target **`30s–50s`** total (`<= 54s`), NEVER slicing off the jump or punchline!
- **Compact Ranking Text:** Keep left-side rank numbers (`~50px` at 1080×1920) and inline labels (`~38px` + 1 inline emoji) compact so they don't cover the video frame.
- **Engagement-Bait Numbering:** `1., 2., 3., 6., 4.` revealed bottom-to-top (`4. → 6. → 3. → 2. → 1.`), saving `#1` climax for last.
- **No Mid-Screen Reaction Emojis:** Emojis belong ONLY inline beside ranking labels.
- **Audio & Loudness:** Target **`-14.0 LUFS`** normalized audio with subtle `pop.wav` SFX on label reveals.
- **AI Hook Default:** **OFF** by default (5/5 real Vision-verified clips from TikTok & Instagram). Only use a Clip #1 hook when the owner explicitly supplies a custom `.mp4` or link.
