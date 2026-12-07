import React from "react";
import {
  AbsoluteFill,
  Audio,
  OffthreadVideo,
  Sequence,
  interpolate,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import type { RankingShortProps } from "./schema";

/**
 * Heavy multi-directional black outline matching viral CapCut / Shorts ranking typography.
 */
const heavyStrokeShadow = (px = 3) =>
  [
    `${-px}px ${-px}px 0 #000`,
    `${px}px ${-px}px 0 #000`,
    `${-px}px ${px}px 0 #000`,
    `${px}px ${px}px 0 #000`,
    `0px ${-px}px 0 #000`,
    `0px ${px}px 0 #000`,
    `${-px}px 0px 0 #000`,
    `${px}px 0px 0 #000`,
    `0px ${px + 2}px 10px rgba(0, 0, 0, 0.72)`,
  ].join(", ");

const TITLE_FONT =
  '"Arial Black", "Impact", "Segoe UI Black", "Segoe UI Emoji", system-ui, sans-serif';
const LABEL_FONT =
  '"Arial Black", "Segoe UI", "Segoe UI Emoji", "Noto Color Emoji", system-ui, sans-serif';

export const RankingShort: React.FC<RankingShortProps> = ({
  headerBarHeightPct,
  titleLine1,
  titleLine2,
  rankDisplayLabels,
  rankColors,
  clips,
  revealSfxSrc,
  revealSfxVolume = 0.35,
  watermark,
}) => {
  const frame = useCurrentFrame();
  const { fps, height, width } = useVideoConfig();

  // Compute exact start & end frame for each of the 5 clips (strictly hard cuts)
  let cursor = 0;
  const scheduled = clips.map((clip, playOrder) => {
    const durationInFrames = Math.max(1, Math.round(clip.durationSec * fps));
    const startFrame = cursor;
    const endFrame = cursor + durationInFrames;
    cursor = endFrame;
    return {
      ...clip,
      playOrder,
      startFrame,
      endFrame,
      durationInFrames,
    };
  });

  // Map each display slot (0..4) to its scheduled clip info
  const slotToScheduled = new Map<number, (typeof scheduled)[number]>();
  for (const item of scheduled) {
    slotToScheduled.set(item.slotIndex, item);
  }

  const headerHeightPx = Math.round((headerBarHeightPct / 100) * height);
  const videoHeightPx = height - headerHeightPx;

  // Compact left-side ranking column so the clip stays unobstructed
  const rankStartY = Math.round(0.405 * height);
  const rankRowStep = Math.round(0.062 * height);
  const rankLeftX = Math.round(0.048 * width);

  const activeClip = scheduled.find(
    (c) => frame >= c.startFrame && frame < c.endFrame
  );

  return (
    <AbsoluteFill style={{ backgroundColor: "#000000" }}>
      {/* 1. VIDEO CANVAS (cleanly framed below solid black header bar) */}
      <div
        style={{
          position: "absolute",
          top: headerHeightPx,
          left: 0,
          width: "100%",
          height: videoHeightPx,
          overflow: "hidden",
          backgroundColor: "#000000",
        }}
      >
        {scheduled.map((clip) => (
          <Sequence
            key={`clip-${clip.playOrder}`}
            from={clip.startFrame}
            durationInFrames={clip.durationInFrames}
            layout="none"
          >
            <OffthreadVideo
              src={staticFile(clip.src)}
              volume={clip.volume ?? 1}
              style={{
                width: "100%",
                height: "100%",
                objectFit: "cover",
                objectPosition: clip.objectPosition ?? "50% 50%",
                transform:
                  clip.zoom && clip.zoom !== 1
                    ? `scale(${clip.zoom})`
                    : undefined,
                transformOrigin: "center center",
              }}
            />
          </Sequence>
        ))}
      </div>

      {/* 2. OPTIONAL SUBTLE REVEAL POP SFX AT EACH RANK LABEL APPEARANCE */}
      {revealSfxSrc
        ? scheduled.map((clip) => (
            <Sequence
              key={`sfx-${clip.playOrder}`}
              from={clip.startFrame}
              durationInFrames={Math.min(18, clip.durationInFrames)}
              layout="none"
            >
              <Audio
                src={staticFile(revealSfxSrc)}
                volume={revealSfxVolume}
              />
            </Sequence>
          ))
        : null}

      {/* 3. SOLID PURE BLACK TOP HEADER BAR WITH 2-LINE FIXED-FORMULA TITLE */}
      <div
        style={{
          position: "absolute",
          top: 0,
          left: 0,
          width: "100%",
          height: headerHeightPx,
          backgroundColor: "#000000",
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          justifyContent: "center",
          paddingTop: 46,
          paddingLeft: 32,
          paddingRight: 32,
          boxSizing: "border-box",
          gap: 4,
        }}
      >
        <div
          style={{
            fontFamily: TITLE_FONT,
            fontSize: 78,
            fontWeight: 900,
            lineHeight: 1.08,
            letterSpacing: "-0.5px",
            textAlign: "center",
            whiteSpace: "nowrap",
            textShadow: heavyStrokeShadow(4),
          }}
        >
          {titleLine1.map((span, idx) => (
            <span key={idx} style={{ color: span.color }}>
              {span.text}
            </span>
          ))}
        </div>

        <div
          style={{
            fontFamily: TITLE_FONT,
            fontSize: 66,
            fontWeight: 900,
            lineHeight: 1.1,
            letterSpacing: "-0.5px",
            textAlign: "center",
            whiteSpace: "nowrap",
            textShadow: heavyStrokeShadow(4),
          }}
        >
          {titleLine2.map((span, idx) => (
            <span key={idx} style={{ color: span.color }}>
              {span.text}
            </span>
          ))}
        </div>
      </div>

      {/* 4. COMPACT PERSISTENT LEFT-SIDE RANKING LIST (5 SLOTS, PROGRESSIVE LABEL REVEAL) */}
      <div
        style={{
          position: "absolute",
          top: rankStartY,
          left: rankLeftX,
          display: "flex",
          flexDirection: "column",
          pointerEvents: "none",
        }}
      >
        {rankDisplayLabels.map((rankText, slotIdx) => {
          const item = slotToScheduled.get(slotIdx);
          const isRevealed = item !== undefined && frame >= item.startFrame;
          const isActive =
            activeClip !== undefined && activeClip.slotIndex === slotIdx;

          const revealAge = item ? Math.max(0, frame - item.startFrame) : 0;
          const popScale = isRevealed
            ? spring({
                frame: revealAge,
                fps,
                config: { damping: 14, stiffness: 260, mass: 0.7 },
              })
            : 0;

          const labelScale = isRevealed
            ? interpolate(popScale, [0, 1], [0.6, isActive ? 1.05 : 1.0])
            : 0;

          return (
            <div
              key={`slot-${slotIdx}`}
              style={{
                height: rankRowStep,
                display: "flex",
                alignItems: "center",
                gap: 10,
              }}
            >
              {/* Rank Number (compact, always visible from frame 0) */}
              <span
                style={{
                  fontFamily: LABEL_FONT,
                  fontSize: 50,
                  fontWeight: 900,
                  color: rankColors[slotIdx] ?? "#FFFFFF",
                  lineHeight: 1,
                  minWidth: 56,
                  textShadow: heavyStrokeShadow(3),
                  transform: isActive ? "scale(1.06)" : "scale(1)",
                  transformOrigin: "left center",
                }}
              >
                {rankText}
              </span>

              {/* Progressive 1-Word Label + Inline Emoji (pops in on clip start and persists) */}
              {isRevealed && item ? (
                <span
                  style={{
                    display: "inline-flex",
                    alignItems: "center",
                    gap: 8,
                    transform: `scale(${labelScale})`,
                    transformOrigin: "left center",
                    opacity: interpolate(popScale, [0, 0.35, 1], [0, 1, 1]),
                  }}
                >
                  <span
                    style={{
                      fontFamily: LABEL_FONT,
                      fontSize: 38,
                      fontWeight: 900,
                      color: "#FFFFFF",
                      lineHeight: 1,
                      whiteSpace: "nowrap",
                      textShadow: heavyStrokeShadow(3),
                    }}
                  >
                    {item.label}
                  </span>
                  <span
                    style={{
                      fontFamily:
                        '"Segoe UI Emoji", "Apple Color Emoji", "Noto Color Emoji", sans-serif',
                      fontSize: 38,
                      lineHeight: 1,
                      textShadow: "none",
                      filter: "drop-shadow(0 2px 5px rgba(0, 0, 0, 0.7))",
                    }}
                  >
                    {item.emoji}
                  </span>
                </span>
              ) : null}
            </div>
          );
        })}
      </div>

      {/* 5. OPTIONAL CENTERED CHANNEL WATERMARK (y ≈ 84%, cleanly above platform captions) */}
      {watermark ? (
        <div
          style={{
            position: "absolute",
            top: Math.round(0.84 * height),
            left: 0,
            width: "100%",
            display: "flex",
            justifyContent: "center",
            pointerEvents: "none",
          }}
        >
          <span
            style={{
              fontFamily: LABEL_FONT,
              fontSize: 34,
              fontWeight: 800,
              color: "rgba(255, 255, 255, 0.88)",
              letterSpacing: "0.4px",
              textShadow: heavyStrokeShadow(2),
            }}
          >
            {watermark}
          </span>
        </div>
      ) : null}
    </AbsoluteFill>
  );
};
