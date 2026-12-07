import * as THREE from "three";

function finalizePixelTex(canvas: HTMLCanvasElement, repeatX = 1, repeatY = 1): THREE.CanvasTexture {
  const tex = new THREE.CanvasTexture(canvas);
  tex.magFilter = THREE.NearestFilter;
  tex.minFilter = THREE.NearestFilter;
  tex.generateMipmaps = false;
  tex.colorSpace = THREE.SRGBColorSpace;
  if (repeatX > 1 || repeatY > 1) {
    tex.wrapS = THREE.RepeatWrapping;
    tex.wrapT = THREE.RepeatWrapping;
    tex.repeat.set(repeatX, repeatY);
  }
  tex.needsUpdate = true;
  return tex;
}

export function makeTileFloorTex(
  c1: string,
  c2: string,
  grout: string,
  repeatX = 6,
  repeatY = 6
): THREE.CanvasTexture {
  const c = document.createElement("canvas");
  c.width = 16;
  c.height = 16;
  const ctx = c.getContext("2d")!;
  ctx.fillStyle = grout;
  ctx.fillRect(0, 0, 16, 16);
  ctx.fillStyle = c1;
  ctx.fillRect(0, 0, 7, 7);
  ctx.fillRect(8, 8, 7, 7);
  ctx.fillStyle = c2;
  ctx.fillRect(8, 0, 7, 7);
  ctx.fillRect(0, 8, 7, 7);
  return finalizePixelTex(c, repeatX, repeatY);
}

export function makeWoodFloorTex(repeatX = 5, repeatY = 5): THREE.CanvasTexture {
  const c = document.createElement("canvas");
  c.width = 16;
  c.height = 16;
  const ctx = c.getContext("2d")!;
  const colors = ["#5c3d28", "#6b472f", "#533622", "#754f34"];
  for (let row = 0; row < 4; row++) {
    ctx.fillStyle = colors[row % colors.length];
    ctx.fillRect(0, row * 4, 16, 4);
    ctx.fillStyle = "#3c2618";
    ctx.fillRect(0, row * 4 + 3, 16, 1);
    const seam = (row * 5 + 3) % 16;
    ctx.fillRect(seam, row * 4, 1, 4);
  }
  return finalizePixelTex(c, repeatX, repeatY);
}

export function makeGrassTex(repeatX = 12, repeatY = 12): THREE.CanvasTexture {
  const c = document.createElement("canvas");
  c.width = 16;
  c.height = 16;
  const ctx = c.getContext("2d")!;
  ctx.fillStyle = "#223b2c";
  ctx.fillRect(0, 0, 16, 16);
  const specks = [
    [2, 3, "#2d4f3a"],
    [7, 1, "#1c3124"],
    [11, 5, "#335c42"],
    [4, 10, "#2d4f3a"],
    [13, 12, "#1c3124"],
    [9, 14, "#335c42"],
    [1, 13, "#2a4836"],
    [14, 2, "#2a4836"],
  ] as const;
  for (const [x, y, col] of specks) {
    ctx.fillStyle = col;
    ctx.fillRect(x, y, 2, 2);
  }
  return finalizePixelTex(c, repeatX, repeatY);
}

/** The Professor's iconic La Casa de Papel heist blueprint chalkboard */
export function makeChalkboardTex(): THREE.CanvasTexture {
  const c = document.createElement("canvas");
  c.width = 96;
  c.height = 48;
  const ctx = c.getContext("2d")!;
  ctx.fillStyle = "#16241d";
  ctx.fillRect(0, 0, 96, 48);
  // Wooden chalk tray border
  ctx.strokeStyle = "#6e472b";
  ctx.lineWidth = 3;
  ctx.strokeRect(1.5, 1.5, 93, 45);

  // Subtle blueprint grid
  ctx.fillStyle = "rgba(255,255,255,0.06)";
  for (let x = 8; x < 92; x += 8) ctx.fillRect(x, 4, 1, 40);
  for (let y = 8; y < 44; y += 8) ctx.fillRect(4, y, 88, 1);

  // Heist plan flowchart in chalk & crimson red
  ctx.fillStyle = "#f43f5e";
  ctx.fillRect(7, 7, 26, 5);
  ctx.fillStyle = "#e2e8f0";
  ctx.fillRect(8, 15, 18, 9); // CEO box
  ctx.fillStyle = "#f59e0b";
  ctx.fillRect(36, 15, 18, 9); // Advisor box
  ctx.fillStyle = "#06b6d4";
  ctx.fillRect(66, 8, 22, 10); // Flow Lab
  ctx.fillStyle = "#10b981";
  ctx.fillRect(66, 26, 22, 12); // Channel Office

  // Red chalk connector lines
  ctx.fillStyle = "#f43f5e";
  ctx.fillRect(26, 19, 10, 2);
  ctx.fillRect(54, 15, 12, 2);
  ctx.fillRect(54, 22, 4, 10);
  ctx.fillRect(58, 30, 8, 2);

  // Mini "1. 2. 3. 6. 4." viral bait bars at bottom-left
  const rankCols = ["#ffd700", "#ff8c00", "#ff2a2a", "#ffffff", "#ffffff"];
  rankCols.forEach((col, i) => {
    ctx.fillStyle = col;
    ctx.fillRect(8, 28 + i * 3, 4, 2);
    ctx.fillStyle = "rgba(255,255,255,0.75)";
    ctx.fillRect(14, 28 + i * 3, 14 + (i % 3) * 4, 2);
  });

  // Tiny red origami crane icon top-center
  ctx.fillStyle = "#e11d48";
  ctx.fillRect(42, 6, 6, 4);
  ctx.fillRect(40, 8, 3, 2);
  ctx.fillRect(47, 5, 3, 2);

  return finalizePixelTex(c);
}

export function makeScreenTex(kind: "ceo" | "advisor" | "radar" | "remotion" | "broadcast" | "omni" | "banana" | "meeting" | "arcade1" | "arcade2" | "standby"): THREE.CanvasTexture {
  const c = document.createElement("canvas");
  c.width = 48;
  c.height = 32;
  const ctx = c.getContext("2d")!;
  ctx.fillStyle = "#0b1120";
  ctx.fillRect(0, 0, 48, 32);

  if (kind === "ceo") {
    ctx.fillStyle = "#e11d48";
    ctx.fillRect(3, 3, 42, 4);
    ctx.fillStyle = "#10b981";
    ctx.fillRect(4, 10, 14, 8);
    ctx.fillStyle = "#06b6d4";
    ctx.fillRect(21, 10, 23, 8);
    ctx.fillStyle = "#f59e0b";
    ctx.fillRect(4, 21, 40, 6);
  } else if (kind === "advisor") {
    ctx.fillStyle = "#f59e0b";
    ctx.fillRect(3, 3, 28, 3);
    ctx.fillStyle = "#10b981";
    [24, 22, 19, 20, 15, 11, 8].forEach((y, i) => {
      ctx.fillRect(5 + i * 5, y, 4, 28 - y);
    });
  } else if (kind === "radar") {
    ctx.strokeStyle = "#38bdf8";
    ctx.lineWidth = 2;
    ctx.strokeRect(4, 4, 40, 24);
    ctx.fillStyle = "#00f2ea";
    ctx.fillRect(8, 8, 6, 6);
    ctx.fillStyle = "#ec4899";
    ctx.fillRect(18, 12, 6, 6);
    ctx.fillStyle = "#ff4500";
    ctx.fillRect(28, 8, 6, 6);
    ctx.fillStyle = "#e2e8f0";
    ctx.fillRect(36, 16, 5, 5);
  } else if (kind === "remotion") {
    const bars = ["#06b6d4", "#a855f7", "#f59e0b", "#10b981", "#e11d48"];
    bars.forEach((col, i) => {
      ctx.fillStyle = col;
      ctx.fillRect(4 + i * 8, 12 + (i % 2) * 5, 7, 4);
    });
    ctx.fillStyle = "#ffffff";
    ctx.fillRect(4, 4, 40, 5);
    ctx.fillStyle = "#ef4444";
    ctx.fillRect(22, 2, 2, 28);
  } else if (kind === "broadcast") {
    const cols = ["#ef4444", "#06b6d4", "#ec4899", "#3b82f6"];
    cols.forEach((col, i) => {
      ctx.fillStyle = col;
      ctx.fillRect(6 + i * 10, 8, 7, 18);
      ctx.fillStyle = "#ffffff";
      ctx.fillRect(8 + i * 10, 12, 3, 3);
    });
  } else if (kind === "omni") {
    ctx.fillStyle = "#164e63";
    ctx.fillRect(2, 2, 44, 28);
    ctx.fillStyle = "#22d3ee";
    for (let x = 6; x < 42; x += 4) {
      const h = 6 + ((x * 7) % 14);
      ctx.fillRect(x, 16 - Math.floor(h / 2), 2, h);
    }
    ctx.fillStyle = "#c084fc";
    ctx.fillRect(16, 4, 16, 3);
  } else if (kind === "banana") {
    ctx.fillStyle = "#292108";
    ctx.fillRect(2, 2, 44, 28);
    ctx.fillStyle = "#facc15";
    ctx.fillRect(18, 8, 6, 4);
    ctx.fillRect(22, 12, 6, 8);
    ctx.fillRect(18, 20, 6, 4);
    ctx.fillRect(14, 22, 6, 3);
    ctx.fillStyle = "#78350f";
    ctx.fillRect(16, 6, 3, 3);
  } else if (kind === "meeting") {
    ctx.fillStyle = "#0f172a";
    ctx.fillRect(0, 0, 48, 32);
    ctx.fillStyle = "#e11d48";
    ctx.fillRect(4, 4, 40, 4);
    ctx.fillStyle = "#38bdf8";
    ctx.fillRect(4, 11, 18, 16);
    ctx.fillStyle = "#10b981";
    ctx.fillRect(25, 11, 19, 7);
    ctx.fillStyle = "#f59e0b";
    ctx.fillRect(25, 20, 19, 7);
  } else if (kind === "arcade1") {
    // Space invaders retro arcade screen!
    ctx.fillStyle = "#090418";
    ctx.fillRect(0, 0, 48, 32);
    ctx.fillStyle = "#22d3ee";
    for (let i = 0; i < 4; i++) ctx.fillRect(6 + i * 10, 6, 6, 4);
    ctx.fillStyle = "#f43f5e";
    for (let i = 0; i < 4; i++) ctx.fillRect(8 + i * 10, 13, 5, 4);
    ctx.fillStyle = "#4ade80";
    ctx.fillRect(21, 25, 6, 3);
    ctx.fillStyle = "#facc15";
    ctx.fillRect(23, 19, 2, 4);
  } else if (kind === "arcade2") {
    // Retro neon racer / pacman maze screen
    ctx.fillStyle = "#0a0a23";
    ctx.fillRect(0, 0, 48, 32);
    ctx.strokeStyle = "#3b82f6";
    ctx.lineWidth = 2;
    ctx.strokeRect(4, 4, 40, 24);
    ctx.fillStyle = "#facc15";
    ctx.fillRect(10, 13, 6, 6);
    ctx.fillStyle = "#ec4899";
    ctx.fillRect(28, 13, 6, 6);
    ctx.fillStyle = "#ffffff";
    ctx.fillRect(19, 15, 2, 2);
    ctx.fillRect(23, 15, 2, 2);
  } else if (kind === "standby") {
    ctx.fillStyle = "#0f172a";
    ctx.fillRect(0, 0, 48, 32);
    ctx.fillStyle = "#334155";
    ctx.fillRect(10, 14, 28, 4);
  }
  return finalizePixelTex(c);
}

export function makeSignTex(title: string, subtitle: string, accent: string): THREE.CanvasTexture {
  const c = document.createElement("canvas");
  c.width = 256;
  c.height = 64;
  const ctx = c.getContext("2d")!;
  ctx.fillStyle = "#0f172a";
  ctx.fillRect(0, 0, 256, 64);
  ctx.strokeStyle = accent;
  ctx.lineWidth = 6;
  ctx.strokeRect(3, 3, 250, 58);

  ctx.fillStyle = accent;
  ctx.fillRect(10, 10, 8, 44);

  ctx.fillStyle = "#f8fafc";
  ctx.font = "bold 22px monospace";
  ctx.fillText(title, 28, 32);

  ctx.fillStyle = "#94a3b8";
  ctx.font = "bold 14px monospace";
  ctx.fillText(subtitle, 28, 52);

  return finalizePixelTex(c);
}
