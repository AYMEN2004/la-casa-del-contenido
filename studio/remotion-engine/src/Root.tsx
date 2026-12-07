import React from "react";
import { Composition } from "remotion";
import { RankingShort } from "./RankingShort";
import { DEFAULT_RANKING_PROPS, type RankingShortProps } from "./schema";

export const RemotionRoot: React.FC = () => {
  return (
    <Composition
      id="RankingShort"
      component={RankingShort}
      width={1080}
      height={1920}
      fps={30}
      durationInFrames={630}
      defaultProps={DEFAULT_RANKING_PROPS}
      calculateMetadata={({ props }) => {
        const p = props as RankingShortProps;
        const fps = p.fps ?? 30;
        const totalFrames = p.clips.reduce(
          (sum, clip) => sum + Math.max(1, Math.round(clip.durationSec * fps)),
          0
        );
        return {
          fps,
          durationInFrames: Math.max(1, totalFrames),
          width: 1080,
          height: 1920,
        };
      }}
    />
  );
};
