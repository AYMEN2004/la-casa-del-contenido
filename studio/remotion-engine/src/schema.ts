export type TitleSpan = {
  text: string;
  color: string;
};

export type RankingClipItem = {
  /** Index into the 5 displayed ranking rows (0 = top row "1.", 4 = bottom row) */
  slotIndex: number;
  /** Path relative to public/ (e.g. "clips/test-01/clip_01.mp4") */
  src: string;
  /** Exact duration in seconds of this prepared clip */
  durationSec: number;
  /** Short 1-2 word ranking label (e.g. "Dancing") */
  label: string;
  /** Single expressive emoji shown inline right next to the ranking label */
  emoji: string;
  /** Optional subtle zoom > 1.0 to crop out tiny edge watermarks (e.g. 1.07) */
  zoom?: number;
  /** Optional CSS object-position (default "50% 50%") */
  objectPosition?: string;
  /** Audio volume multiplier (default 1.0) */
  volume?: number;
};

export type RankingShortProps = {
  /** Top solid black header height as % of 1920px height (reference Style B = 18.2%) */
  headerBarHeightPct: number;
  /** Line 1 spans: e.g. [{text: "Ranking ", color: "#FFFFFF"}, {text: "Funniest", color: "#FF1A1A"}] */
  titleLine1: TitleSpan[];
  /** Line 2 spans: e.g. [{text: "Cat Fail ", color: "#00E5FF"}, {text: "Moments", color: "#FFFFFF"}] */
  titleLine2: TitleSpan[];
  /** Exactly 5 displayed rank numbers (supports normal ["1.","2.","3.","4.","5."] or engagement bait ["1.","2.","3.","6.","4."]) */
  rankDisplayLabels: [string, string, string, string, string];
  /** Color of each of the 5 rank numbers */
  rankColors: [string, string, string, string, string];
  /** Strictly 5 clips in playback order (Clip 0 = weird AI opener hook; Clips 1..4 = normal viral clips) */
  clips: RankingClipItem[];
  /** Optional subtle reveal SFX relative to public/ (e.g. "sfx/pop.wav") */
  revealSfxSrc?: string;
  /** Volume of reveal SFX (default 0.35) */
  revealSfxVolume?: number;
  /** Optional subtle centered watermark at y=84% (e.g. "@YourChannel") */
  watermark?: string;
  /** Output frames per second (default 30) */
  fps?: number;
};

export const DEFAULT_RANKING_PROPS: RankingShortProps = {
  headerBarHeightPct: 18.2,
  titleLine1: [
    { text: "Ranking ", color: "#FFFFFF" },
    { text: "Funniest", color: "#FF1A1A" },
  ],
  titleLine2: [
    { text: "Cat Fail ", color: "#00E5FF" },
    { text: "Moments", color: "#FFFFFF" },
  ],
  rankDisplayLabels: ["1.", "2.", "3.", "6.", "4."],
  rankColors: ["#FFD700", "#FF8C00", "#FF2A2A", "#FFFFFF", "#FFFFFF"],
  clips: [
    {
      slotIndex: 4,
      src: "clips/test-01/clip_01_ai_hook.mp4",
      durationSec: 4.5,
      label: "Dancing",
      emoji: "🕺",
      zoom: 1.0,
    },
    {
      slotIndex: 3,
      src: "clips/test-01/clip_02_spider.mp4",
      durationSec: 3.5,
      label: "Spiderman",
      emoji: "🕷️",
      zoom: 1.0,
    },
    {
      slotIndex: 2,
      src: "clips/test-01/clip_03_rocket.mp4",
      durationSec: 3.8,
      label: "Rocket",
      emoji: "🚀",
      zoom: 1.0,
    },
    {
      slotIndex: 1,
      src: "clips/test-01/clip_04_bath.mp4",
      durationSec: 4.5,
      label: "Bath",
      emoji: "🛁",
      zoom: 1.0,
    },
    {
      slotIndex: 0,
      src: "clips/test-01/clip_05_splash.mp4",
      durationSec: 4.7,
      label: "Splash",
      emoji: "💦",
      zoom: 1.0,
    },
  ],
  revealSfxSrc: "sfx/pop.wav",
  revealSfxVolume: 0.35,
  watermark: "@YourChannel",
  fps: 30,
};
