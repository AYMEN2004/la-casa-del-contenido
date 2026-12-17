import React from "react";
import { Composition } from "remotion";
import { Stage2Overlay, type Stage2OverlayProps } from "../Stage2Overlay";
import { BaselineShort } from "../BaselineShort";

const DEFAULT_STAGE2_PROPS: Stage2OverlayProps = {
  stage1Video: "stage1_input.mp4",
  title: "5 TECH SHIFTS",
  subtitle: "TWO-STAGE PIPELINE",
};

export const RemotionRoot: React.FC = () => {
  return (
    <>
      <Composition
        id="Stage2Overlay"
        component={Stage2Overlay}
        width={1080}
        height={1920}
        fps={30}
        durationInFrames={240}
        defaultProps={DEFAULT_STAGE2_PROPS}
      />
      <Composition
        id="BaselineShort"
        component={BaselineShort}
        width={1080}
        height={1920}
        fps={30}
        durationInFrames={240}
        defaultProps={{
          audioSrc: "stage1_audio.wav",
          title: "5 TECH SHIFTS",
          subtitle: "SINGLE-STAGE BASELINE",
        }}
      />
    </>
  );
};
