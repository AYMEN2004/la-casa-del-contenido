import React from "react";
import {
  AbsoluteFill,
  Audio,
  interpolate,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";

export interface BaselineShortProps {
  audioSrc: string;
  title: string;
  subtitle: string;
}

const CUTS = [
  {
    startFrame: 0,
    endFrame: 60,
    rank: "#4",
    color: "#00E5FF",
    bgA: "#0B132B",
    bgB: "#1C2541",
    headline: "5 TECH SHIFTS",
    caption: "LOCAL AI PIPELINES TAKE OVER",
  },
  {
    startFrame: 60,
    endFrame: 120,
    rank: "#3",
    color: "#FFD700",
    bgA: "#161B33",
    bgB: "#474973",
    headline: "01 // LOCAL AI",
    caption: "ZERO CLOUD RENDERING LATENCY",
  },
  {
    startFrame: 120,
    endFrame: 180,
    rank: "#2",
    color: "#FF8C00",
    bgA: "#1A1423",
    bgB: "#3D314A",
    headline: "02 // ZERO CLOUD",
    caption: "CODE-DRIVEN KINETIC OVERLAYS",
  },
  {
    startFrame: 180,
    endFrame: 240,
    rank: "#1",
    color: "#FF2A2A",
    bgA: "#1B0B14",
    bgB: "#4A1525",
    headline: "03 // SUB-SECOND",
    caption: "SUB-SECOND DETERMINISTIC CUTS",
  },
];

export const BaselineShort: React.FC<BaselineShortProps> = ({
  audioSrc,
  title,
  subtitle,
}) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();

  const active =
    CUTS.find((cut) => frame >= cut.startFrame && frame < cut.endFrame) ??
    CUTS[CUTS.length - 1];
  const segFrame = frame - active.startFrame;

  const badgeSpring = spring({
    frame: segFrame,
    fps,
    config: { damping: 14, stiffness: 220, mass: 0.7 },
  });

  const zoom = interpolate(segFrame, [0, 60], [1.0, 1.08], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  const progressPct = Math.min(100, Math.max(0, (frame / Math.max(1, durationInFrames - 1)) * 100));
  const captionOpacity = interpolate(segFrame, [0, 6, 52, 60], [0, 1, 1, 0.25], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  return (
    <AbsoluteFill style={{ backgroundColor: "#05070B", fontFamily: "Inter, Arial, sans-serif" }}>
      <Audio src={staticFile(audioSrc)} />

      {/* Background Editorial Cut */}
      <AbsoluteFill
        style={{
          background: `linear-gradient(155deg, ${active.bgA} 0%, ${active.bgB} 100%)`,
          transform: `scale(${zoom})`,
          justifyContent: "center",
          alignItems: "center",
        }}
      >
        <div
          style={{
            width: 760,
            height: 760,
            borderRadius: "50%",
            border: `4px solid ${active.color}44`,
            display: "flex",
            justifyContent: "center",
            alignItems: "center",
          }}
        >
          <div
            style={{
              color: "#FFFFFF",
              fontSize: 82,
              fontWeight: 900,
              letterSpacing: 2,
              textAlign: "center",
              padding: "0 32px",
            }}
          >
            {active.headline}
          </div>
        </div>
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

      {/* Header */}
      <div
        style={{
          position: "absolute",
          top: 56,
          left: 48,
          right: 48,
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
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
          }}
        >
          {title}
        </div>
      </div>

      {/* Rank Badge */}
      <div
        style={{
          position: "absolute",
          top: 260,
          left: 56,
          transform: `scale(${interpolate(badgeSpring, [0, 1], [0.6, 1])})`,
          opacity: badgeSpring,
          backgroundColor: "rgba(10, 14, 24, 0.85)",
          border: `4px solid ${active.color}`,
          borderRadius: 24,
          padding: "16px 30px",
        }}
      >
        <span style={{ color: active.color, fontSize: 64, fontWeight: 900, lineHeight: 1 }}>
          {active.rank}
        </span>
      </div>

      {/* Captions */}
      <div
        style={{
          position: "absolute",
          bottom: 180,
          left: 56,
          right: 56,
          display: "flex",
          justifyContent: "center",
          opacity: captionOpacity,
        }}
      >
        <div
          style={{
            backgroundColor: "rgba(8, 12, 20, 0.86)",
            borderLeft: `8px solid ${active.color}`,
            borderRadius: 18,
            padding: "24px 32px",
            color: "#FFFFFF",
            fontSize: 44,
            fontWeight: 800,
            textAlign: "center",
          }}
        >
          {active.caption}
        </div>
      </div>
    </AbsoluteFill>
  );
};
