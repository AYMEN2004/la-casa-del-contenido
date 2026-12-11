import React from "react";
import {
  AbsoluteFill,
  OffthreadVideo,
  interpolate,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";

export interface Stage2OverlayProps {
  stage1Video: string;
  title: string;
  subtitle: string;
}

const RANK_SEGMENTS = [
  { startFrame: 0, endFrame: 60, rank: "#4", color: "#00E5FF", caption: "LOCAL AI PIPELINES TAKE OVER" },
  { startFrame: 60, endFrame: 120, rank: "#3", color: "#FFD700", caption: "ZERO CLOUD RENDERING LATENCY" },
  { startFrame: 120, endFrame: 180, rank: "#2", color: "#FF8C00", caption: "CODE-DRIVEN KINETIC OVERLAYS" },
  { startFrame: 180, endFrame: 240, rank: "#1", color: "#FF2A2A", caption: "SUB-SECOND DETERMINISTIC CUTS" },
];

export const Stage2Overlay: React.FC<Stage2OverlayProps> = ({
  stage1Video,
  title,
  subtitle,
}) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();

  const activeSegment =
    RANK_SEGMENTS.find((seg) => frame >= seg.startFrame && frame < seg.endFrame) ??
    RANK_SEGMENTS[RANK_SEGMENTS.length - 1];

  const segmentFrame = frame - activeSegment.startFrame;
  const badgeSpring = spring({
    frame: segmentFrame,
    fps,
    config: { damping: 14, stiffness: 220, mass: 0.7 },
  });

  const headerSpring = spring({
    frame,
    fps,
    config: { damping: 16, stiffness: 180, mass: 0.8 },
  });

  const progressPct = Math.min(100, Math.max(0, (frame / Math.max(1, durationInFrames - 1)) * 100));
  const captionOpacity = interpolate(segmentFrame, [0, 6, 52, 60], [0, 1, 1, 0.25], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const captionY = interpolate(segmentFrame, [0, 8], [24, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  return (
    <AbsoluteFill style={{ backgroundColor: "#05070B", fontFamily: "Inter, Arial, sans-serif" }}>
      {/* Stage 1 HyperFrames MP4 ingested via OffthreadVideo */}
      <AbsoluteFill>
        <OffthreadVideo
          src={staticFile(stage1Video)}
          style={{ width: "100%", height: "100%", objectFit: "cover" }}
        />
      </AbsoluteFill>

      {/* Top Progress Bar */}
      <div
        style={{
          position: "absolute",
          top: 0,
          left: 0,
          width: "100%",
          height: 12,
          backgroundColor: "rgba(255, 255, 255, 0.16)",
        }}
      >
        <div
          style={{
            width: `${progressPct}%`,
            height: "100%",
            background: "linear-gradient(90deg, #00E5FF 0%, #FFD700 50%, #FF2A2A 100%)",
          }}
        />
      </div>

      {/* Top Header Overlay */}
      <div
        style={{
          position: "absolute",
          top: 56,
          left: 48,
          right: 48,
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          transform: `translateY(${interpolate(headerSpring, [0, 1], [-30, 0])}px)`,
          opacity: headerSpring,
        }}
      >
        <div
          style={{
            padding: "10px 24px",
            borderRadius: 999,
            backgroundColor: "rgba(10, 14, 24, 0.78)",
            border: "2px solid rgba(255, 255, 255, 0.2)",
            color: "#00E5FF",
            fontSize: 26,
            fontWeight: 800,
            letterSpacing: 3,
          }}
        >
          {subtitle}
        </div>
        <div
          style={{
            marginTop: 14,
            color: "#FFFFFF",
            fontSize: 56,
            fontWeight: 900,
            letterSpacing: -1,
            textShadow: "0 6px 24px rgba(0, 0, 0, 0.75)",
          }}
        >
          {title}
        </div>
      </div>

      {/* Kinetic Rank Badge */}
      <div
        style={{
          position: "absolute",
          top: 260,
          left: 56,
          transform: `scale(${interpolate(badgeSpring, [0, 1], [0.6, 1])})`,
          opacity: badgeSpring,
          backgroundColor: "rgba(10, 14, 24, 0.85)",
          border: `4px solid ${activeSegment.color}`,
          borderRadius: 24,
          padding: "16px 30px",
          boxShadow: "0 12px 32px rgba(0, 0, 0, 0.5)",
        }}
      >
        <span
          style={{
            color: activeSegment.color,
            fontSize: 64,
            fontWeight: 900,
            lineHeight: 1,
          }}
        >
          {activeSegment.rank}
        </span>
      </div>

      {/* Kinetic Bottom Captions */}
      <div
        style={{
          position: "absolute",
          bottom: 180,
          left: 56,
          right: 56,
          display: "flex",
          justifyContent: "center",
          opacity: captionOpacity,
          transform: `translateY(${captionY}px)`,
        }}
      >
        <div
          style={{
            backgroundColor: "rgba(8, 12, 20, 0.86)",
            borderLeft: `8px solid ${activeSegment.color}`,
            borderRadius: 18,
            padding: "24px 32px",
            color: "#FFFFFF",
            fontSize: 44,
            fontWeight: 800,
            textAlign: "center",
            letterSpacing: 0.5,
            boxShadow: "0 16px 40px rgba(0, 0, 0, 0.55)",
          }}
        >
          {activeSegment.caption}
        </div>
      </div>
    </AbsoluteFill>
  );
};
