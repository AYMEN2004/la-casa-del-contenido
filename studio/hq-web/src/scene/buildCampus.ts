import * as THREE from "three";
import {
  makeGrassTex,
  makeScreenTex,
  makeSignTex,
  makeTileFloorTex,
  makeWoodFloorTex,
} from "./pixelTextures";
import type { LiveBoards } from "./liveBoards";

export interface StationCoord {
  x: number;
  z: number;
  facingY: number;
  seated?: boolean;
  activity?: "work" | "coffee" | "arcade" | "couch" | "meeting" | "restroom";
}

/**
 * Exact desk chairs + break spots inside the unified Roof-Cutaway Corporate HQ Building
 * (Building interior: x in [-16.6, 17.6], z in [-12.4, 12.4]).
 */
export const STATION_COORDS: Record<string, StationCoord> = {
  // Core work desks (EVERY agent sits in their chair directly facing their computer!)
  ceo_desk: { x: -12.9, z: -9.15, facingY: 0, seated: true, activity: "work" },
  advisor_desk: { x: -5.4, z: -9.15, facingY: 0, seated: true, activity: "work" },
  flow_studio: { x: 12.6, z: -9.15, facingY: 0, seated: true, activity: "work" },
  scout_terminal: { x: -14.0, z: 2.7, facingY: Math.PI, seated: true, activity: "work" },
  edit_bay: { x: -9.1, z: 2.7, facingY: Math.PI, seated: true, activity: "work" },
  upload_tower: { x: -4.2, z: 2.7, facingY: Math.PI, seated: true, activity: "work" },
  rd_lab: { x: 6.2, z: 10.8, facingY: Math.PI, seated: true, activity: "work" },
  skill_lab: { x: 13.8, z: 10.8, facingY: Math.PI, seated: true, activity: "work" },

  // Executive Meeting Room (8 well-spaced chairs around the walnut conference table — NEVER used for random idle!)
  meeting_1: { x: 0.65, z: -8.8, facingY: Math.PI / 2, seated: true, activity: "meeting" },
  meeting_2: { x: 2.4, z: -10.5, facingY: 0, seated: true, activity: "meeting" },
  meeting_3: { x: 4.8, z: -10.5, facingY: 0, seated: true, activity: "meeting" },
  meeting_4: { x: 6.55, z: -8.8, facingY: -Math.PI / 2, seated: true, activity: "meeting" },
  meeting_5: { x: 2.1, z: -7.1, facingY: Math.PI, seated: true, activity: "meeting" },
  meeting_6: { x: 5.1, z: -7.1, facingY: Math.PI, seated: true, activity: "meeting" },
  meeting_7: { x: 3.6, z: -7.1, facingY: Math.PI, seated: true, activity: "meeting" },
  meeting_8: { x: 3.6, z: -10.5, facingY: 0, seated: true, activity: "meeting" },

  // Rare Idle Break Spots (Cafeteria / Gaming Lounge / Restroom ONLY — NO meeting room!)
  cafe_counter: { x: 12.4, z: 0.9, facingY: Math.PI, seated: false, activity: "coffee" },
  cafe_table_1: { x: 11.4, z: 3.5, facingY: Math.PI / 2, seated: true, activity: "coffee" },
  cafe_table_2: { x: 14.8, z: 3.5, facingY: Math.PI / 2, seated: true, activity: "coffee" },
  arcade_1: { x: 2.3, z: 0.4, facingY: Math.PI, seated: false, activity: "arcade" },
  arcade_2: { x: 4.2, z: 0.4, facingY: Math.PI, seated: false, activity: "arcade" },
  gaming_couch: { x: 6.6, z: 3.4, facingY: Math.PI, seated: true, activity: "couch" },
  ping_pong: { x: 1.65, z: 3.6, facingY: Math.PI / 2, seated: false, activity: "arcade" },
  restroom_sink: { x: -12.6, z: 9.2, facingY: Math.PI, seated: false, activity: "restroom" },
};

/** Strictly non-meeting break spots used ONLY occasionally when no task is running */
export const IDLE_BREAK_SPOTS: string[] = [
  "cafe_counter",
  "cafe_table_1",
  "cafe_table_2",
  "arcade_1",
  "arcade_2",
  "gaming_couch",
  "ping_pong",
  "restroom_sink",
];

export interface CampusFX {
  omniOrb: THREE.Mesh;
  bananaOrb: THREE.Mesh;
  signalBeams: THREE.Mesh[];
  flowParticles: THREE.Mesh[];
  serverLights: THREE.Mesh[];
  arcadeScreens: THREE.Mesh[];
}

function solid(
  w: number,
  h: number,
  d: number,
  color: string | number,
  emissive?: string,
  emissiveIntensity = 0
): THREE.Mesh {
  const m = new THREE.Mesh(
    new THREE.BoxGeometry(w, h, d),
    new THREE.MeshStandardMaterial({
      color,
      roughness: 0.82,
      metalness: 0.08,
      emissive: emissive ?? 0x000000,
      emissiveIntensity,
    })
  );
  m.castShadow = true;
  m.receiveShadow = true;
  return m;
}

function glassPane(w: number, h: number, d: number, color = "#94a3b8", opacity = 0.16): THREE.Mesh {
  return new THREE.Mesh(
    new THREE.BoxGeometry(w, h, d),
    new THREE.MeshStandardMaterial({
      color,
      transparent: true,
      opacity,
      roughness: 0.15,
      metalness: 0.2,
    })
  );
}

/** Realistic voxel office swivel chair with backrest so agents clearly SIT at desks & conference table! */
function makeOfficeChair(x: number, z: number, facingY: number, accentCol = "#334155"): THREE.Group {
  const g = new THREE.Group();
  g.position.set(x, 0.16, z);
  g.rotation.y = facingY;
  const base = solid(0.54, 0.06, 0.54, "#0f172a");
  base.position.y = 0.03;
  const stem = solid(0.11, 0.36, 0.11, "#1e293b");
  stem.position.y = 0.21;
  const seat = solid(0.62, 0.1, 0.58, accentCol);
  seat.position.y = 0.42;
  const back = solid(0.6, 0.62, 0.1, accentCol);
  back.position.set(0, 0.74, -0.25);
  g.add(base, stem, seat, back);
  return g;
}

function makeDesk(
  x: number,
  z: number,
  rotY: number,
  woodCol: string,
  screenTex: THREE.CanvasTexture,
  dualMonitor = false
): THREE.Group {
  const g = new THREE.Group();
  g.position.set(x, 0.16, z);
  g.rotation.y = rotY;

  const top = solid(2.5, 0.14, 1.25, woodCol);
  top.position.y = 0.85;
  g.add(top);

  for (const [lx, lz] of [
    [-1.1, -0.5],
    [1.1, -0.5],
    [-1.1, 0.5],
    [1.1, 0.5],
  ]) {
    const leg = solid(0.12, 0.82, 0.12, "#1e293b");
    leg.position.set(lx, 0.41, lz);
    g.add(leg);
  }

  const addMon = (mx: number, ry: number) => {
    const stand = solid(0.12, 0.24, 0.12, "#0f172a");
    stand.position.set(mx, 1.02, -0.28);
    const frame = solid(1.06, 0.66, 0.09, "#0f172a");
    frame.position.set(mx, 1.38, -0.28);
    frame.rotation.y = ry;
    const screen = new THREE.Mesh(
      new THREE.PlaneGeometry(0.94, 0.54),
      new THREE.MeshBasicMaterial({ map: screenTex })
    );
    screen.position.set(mx, 1.38, -0.23);
    screen.rotation.y = ry;
    g.add(stand, frame, screen);
  };

  if (dualMonitor) {
    addMon(-0.56, 0.12);
    addMon(0.56, -0.12);
  } else {
    addMon(0, 0);
  }

  const kb = solid(0.84, 0.04, 0.28, "#334155");
  kb.position.set(0, 0.94, 0.24);
  const mouse = solid(0.12, 0.04, 0.18, "#475569");
  mouse.position.set(0.56, 0.94, 0.24);
  const mug = solid(0.14, 0.16, 0.14, "#e11d48");
  mug.position.set(-0.96, 1.0, 0.24);
  g.add(kb, mouse, mug);
  return g;
}

function makePlant(x: number, z: number): THREE.Group {
  const g = new THREE.Group();
  g.position.set(x, 0.16, z);
  const pot = solid(0.46, 0.44, 0.46, "#78350f");
  pot.position.y = 0.22;
  const leaf1 = solid(0.56, 0.56, 0.56, "#15803d");
  leaf1.position.y = 0.68;
  const leaf2 = solid(0.36, 0.34, 0.36, "#22c55e");
  leaf2.position.y = 1.04;
  g.add(pot, leaf1, leaf2);
  return g;
}

function makeVoxelTree(x: number, z: number): THREE.Group {
  const g = new THREE.Group();
  g.position.set(x, 0, z);
  const trunk = solid(0.45, 1.4, 0.45, "#5c3b23");
  trunk.position.y = 0.7;
  const c1 = solid(1.8, 1.2, 1.8, "#15803d");
  c1.position.y = 1.9;
  const c2 = solid(1.25, 0.9, 1.25, "#16a34a");
  c2.position.y = 2.8;
  g.add(trunk, c1, c2);
  return g;
}

function makeArcadeCabinet(
  x: number,
  z: number,
  bodyCol: string,
  screenTex: THREE.CanvasTexture
): { group: THREE.Group; screen: THREE.Mesh } {
  const g = new THREE.Group();
  g.position.set(x, 0.16, z);
  const base = solid(0.92, 1.02, 0.85, bodyCol);
  base.position.y = 0.51;
  const upper = solid(0.92, 0.92, 0.68, bodyCol);
  upper.position.set(0, 1.44, -0.08);
  const marquee = solid(0.94, 0.24, 0.74, "#0f172a", bodyCol, 0.7);
  marquee.position.set(0, 1.96, -0.05);
  const screen = new THREE.Mesh(
    new THREE.PlaneGeometry(0.74, 0.54),
    new THREE.MeshBasicMaterial({ map: screenTex })
  );
  screen.position.set(0, 1.42, 0.27);
  const stick = solid(0.06, 0.15, 0.06, "#facc15");
  stick.position.set(-0.18, 1.09, 0.24);
  const btn = solid(0.08, 0.05, 0.08, "#ef4444", "#ef4444", 0.5);
  btn.position.set(0.16, 1.05, 0.24);
  g.add(base, upper, marquee, screen, stick, btn);
  return { group: g, screen };
}

/** Wall segment with a clean doorway cutout */
function addPartitionWithDoor(
  scene: THREE.Scene,
  x1: number,
  x2: number,
  z: number,
  doorCenterX: number,
  doorW: number,
  height = 2.6,
  glass = true,
  tint = "#64748b"
): void {
  const half = doorW / 2;
  const leftEnd = Math.max(x1, doorCenterX - half);
  const rightStart = Math.min(x2, doorCenterX + half);
  const addSeg = (a: number, b: number) => {
    const w = b - a;
    if (w < 0.2) return;
    const cx = (a + b) / 2;
    const kick = solid(w, 0.35, 0.14, "#1e293b");
    kick.position.set(cx, 0.34, z);
    scene.add(kick);
    if (glass) {
      const pane = glassPane(w, height - 0.5, 0.09, tint, 0.16);
      pane.position.set(cx, 0.5 + (height - 0.5) / 2, z);
      const rail = solid(w, 0.1, 0.16, "#334155");
      rail.position.set(cx, height, z);
      scene.add(pane, rail);
    } else {
      const wall = solid(w, height - 0.35, 0.16, "#273244");
      wall.position.set(cx, 0.5 + (height - 0.35) / 2, z);
      scene.add(wall);
    }
  };
  addSeg(x1, leftEnd);
  addSeg(rightStart, x2);
  // Door header frame
  const lintel = solid(doorW + 0.16, 0.14, 0.18, "#334155");
  lintel.position.set(doorCenterX, height, z);
  scene.add(lintel);
}

export function buildVirtualCampus(scene: THREE.Scene, boards: LiveBoards): CampusFX {
  // =========================================================================
  // 0. EXTERIOR LANDSCAPED GROUNDS (Strictly OUTSIDE the real building!)
  // =========================================================================
  const lawn = new THREE.Mesh(
    new THREE.BoxGeometry(56, 0.6, 44),
    new THREE.MeshStandardMaterial({ map: makeGrassTex(22, 18), roughness: 0.96 })
  );
  lawn.position.set(0.5, -0.34, 0);
  lawn.receiveShadow = true;
  scene.add(lawn);

  // Exterior concrete perimeter apron & front entrance walkway
  const apron = solid(38.0, 0.08, 28.4, "#334155");
  apron.position.set(0.5, 0.0, 0);
  const walkway = solid(5.4, 0.08, 7.5, "#475569");
  walkway.position.set(0.0, 0.01, 16.5);
  scene.add(apron, walkway);

  // Exterior Corporate Monument Sign beside entrance walkway
  const monBase = solid(4.2, 0.35, 0.55, "#1e293b");
  monBase.position.set(-4.6, 0.22, 15.6);
  const monBoard = solid(4.0, 1.05, 0.24, "#0f172a");
  monBoard.position.set(-4.6, 0.92, 15.6);
  const monSign = new THREE.Mesh(
    new THREE.PlaneGeometry(3.8, 0.88),
    new THREE.MeshBasicMaterial({ map: makeSignTex("LA CASA DEL CONTENIDO", "AI MEDIA HQ", "#e11d48") })
  );
  monSign.position.set(-4.6, 0.92, 15.74);
  scene.add(monBase, monBoard, monSign);

  // =========================================================================
  // 1. UNIFIED ROOF-CUTAWAY CORPORATE BUILDING SHELL (35.2 x 25.6)
  //    Zero grass inside! Solid continuous interior slab + architectural walls!
  // =========================================================================
  const foundation = solid(35.4, 0.24, 25.8, "#1e293b");
  foundation.position.set(0.5, 0.04, 0);
  scene.add(foundation);

  // Continuous polished office corridor flooring across the entire building interior
  const interiorBaseFloor = new THREE.Mesh(
    new THREE.BoxGeometry(34.6, 0.04, 25.0),
    new THREE.MeshStandardMaterial({
      map: makeTileFloorTex("#334155", "#2b374a", "#1e293b", 22, 16),
      roughness: 0.88,
    })
  );
  interiorBaseFloor.position.set(0.5, 0.16, 0);
  interiorBaseFloor.receiveShadow = true;
  scene.add(interiorBaseFloor);

  // Subtle glowing floor data line down the central main hallway (z = -3.5)
  const mainFiber = new THREE.Mesh(
    new THREE.BoxGeometry(28.0, 0.02, 0.1),
    new THREE.MeshBasicMaterial({ color: "#06b6d4" })
  );
  mainFiber.position.set(-0.2, 0.185, -3.5);
  scene.add(mainFiber);

  // --- OUTER PERIMETER WALLS (Full height Back & Left; Low Cutaway Glass Front & Right!) ---
  // North exterior wall (z = -12.7)
  const northWall = solid(35.4, 3.9, 0.36, "#1f2937");
  northWall.position.set(0.5, 2.08, -12.7);
  const northCap = solid(35.6, 0.14, 0.46, "#64748b");
  northCap.position.set(0.5, 4.06, -12.7);
  scene.add(northWall, northCap);

  // West exterior wall (x = -17.0) with inset office windows
  const westWall = solid(0.36, 3.9, 25.8, "#1a2332");
  westWall.position.set(-17.0, 2.08, 0);
  const westCap = solid(0.46, 0.14, 26.0, "#64748b");
  westCap.position.set(-17.0, 4.06, 0);
  scene.add(westWall, westCap);

  // Architectural exterior windows along West Wall (looking out at trees)
  for (const wz of [-8.8, 1.5, 9.8]) {
    const winFrame = solid(0.42, 1.65, 3.2, "#0f172a");
    winFrame.position.set(-17.0, 2.2, wz);
    const winGlass = glassPane(0.46, 1.45, 2.95, "#38bdf8", 0.34);
    winGlass.position.set(-17.0, 2.2, wz);
    scene.add(winFrame, winGlass);
  }

  // East cutaway exterior wall (x = +18.0) — low architectural wall + subtle glass curtain so interior stays crystal clear!
  const eastLow = solid(0.32, 0.72, 25.8, "#1e293b");
  eastLow.position.set(18.0, 0.52, 0);
  const eastCap = solid(0.38, 0.08, 25.8, "#64748b");
  eastCap.position.set(18.0, 0.9, 0);
  const eastGlass = glassPane(0.08, 1.35, 25.2, "#94a3b8", 0.1);
  eastGlass.position.set(18.0, 1.62, 0);
  scene.add(eastLow, eastCap, eastGlass);

  // South cutaway facade wall (z = +12.7) with proper MAIN LOBBY DOUBLE-DOOR ENTRANCE at x in [-2.0, 2.0]!
  const southLeft = solid(15.2, 0.72, 0.32, "#1e293b");
  southLeft.position.set(-9.6, 0.52, 12.7);
  const southLeftCap = solid(15.2, 0.08, 0.38, "#64748b");
  southLeftCap.position.set(-9.6, 0.9, 12.7);
  const southLeftGlass = glassPane(14.8, 1.25, 0.08, "#94a3b8", 0.1);
  southLeftGlass.position.set(-9.6, 1.56, 12.7);

  const southRight = solid(16.2, 0.72, 0.32, "#1e293b");
  southRight.position.set(10.1, 0.52, 12.7);
  const southRightCap = solid(16.2, 0.08, 0.38, "#64748b");
  southRightCap.position.set(10.1, 0.9, 12.7);
  const southRightGlass = glassPane(15.8, 1.25, 0.08, "#94a3b8", 0.1);
  southRightGlass.position.set(10.1, 1.56, 12.7);

  // Front Entrance Pillars + Glass Canopy + Welcome Mat
  const entPillarL = solid(0.36, 2.5, 0.36, "#475569");
  entPillarL.position.set(-2.0, 1.4, 12.7);
  const entPillarR = solid(0.36, 2.5, 0.36, "#475569");
  entPillarR.position.set(2.0, 1.4, 12.7);
  const entBeam = solid(4.5, 0.24, 0.5, "#0f172a", "#e11d48", 0.45);
  entBeam.position.set(0.0, 2.7, 12.7);
  const doorMat = solid(3.2, 0.04, 1.4, "#991b1b");
  doorMat.position.set(0.0, 0.19, 12.2);
  scene.add(
    southLeft,
    southLeftCap,
    southLeftGlass,
    southRight,
    southRightCap,
    southRightGlass,
    entPillarL,
    entPillarR,
    entBeam,
    doorMat
  );

  // Corner structural columns for authentic architectural silhouette
  for (const [px, pz] of [
    [-17.0, 12.7],
    [18.0, 12.7],
    [18.0, -12.7],
    [-17.0, -12.7],
  ]) {
    const col = solid(0.46, 2.6, 0.46, "#475569");
    col.position.set(px, 1.45, pz);
    scene.add(col);
  }

  // =========================================================================
  // 2. NORTH WING: PROFESSOR OFFICE | BERLIN SUITE | MEETING ROOM | AI LAB
  // =========================================================================

  // --- 2A. THE PROFESSOR'S COMMAND OFFICE (x: -16.8 .. -9.2, z: -12.5 .. -5.0) ---
  const profFloor = new THREE.Mesh(
    new THREE.BoxGeometry(7.5, 0.04, 7.4),
    new THREE.MeshStandardMaterial({ map: makeWoodFloorTex(5, 5), roughness: 0.85 })
  );
  profFloor.position.set(-13.0, 0.185, -8.8);
  profFloor.receiveShadow = true;
  const profRug = solid(4.4, 0.02, 3.2, "#7f1d1d");
  profRug.position.set(-12.9, 0.21, -8.3);
  scene.add(profFloor, profRug);

  // LIVE DYNAMIC CEO COMMAND BOARD (Shows every agent online/working/idle in real time!)
  const ceoBoardFrame = solid(5.2, 2.65, 0.14, "#0f172a");
  ceoBoardFrame.position.set(-12.9, 2.35, -12.42);
  const ceoBoardMesh = new THREE.Mesh(
    new THREE.PlaneGeometry(5.0, 2.48),
    new THREE.MeshBasicMaterial({ map: boards.ceoTex })
  );
  ceoBoardMesh.position.set(-12.9, 2.35, -12.33);
  scene.add(ceoBoardFrame, ceoBoardMesh);

  const profSign = new THREE.Mesh(
    new THREE.PlaneGeometry(3.2, 0.68),
    new THREE.MeshBasicMaterial({ map: makeSignTex("THE PROFESSOR", "CEO COMMAND", "#e11d48") })
  );
  profSign.position.set(-12.9, 4.42, -12.5);
  scene.add(profSign);

  scene.add(makeDesk(-12.9, -7.8, Math.PI, "#452414", makeScreenTex("ceo"), true));
  scene.add(makeOfficeChair(-12.9, -9.15, 0, "#7f1d1d"));

  // Bookshelf along West Wall
  const shelf = solid(0.58, 2.4, 2.6, "#3b2314");
  shelf.position.set(-16.3, 1.38, -8.8);
  scene.add(shelf);
  ["#e11d48", "#f59e0b", "#38bdf8", "#10b981"].forEach((bc, i) => {
    const books = solid(0.32, 0.3, 1.9, bc);
    books.position.set(-16.12, 0.68 + i * 0.5, -8.8);
    scene.add(books);
  });

  // Glass partition Professor <-> Berlin + Front wall with doorway at x = -12.9
  const divProfAdv = glassPane(0.1, 2.5, 7.2, "#94a3b8", 0.18);
  divProfAdv.position.set(-9.2, 1.45, -8.7);
  scene.add(divProfAdv);
  addPartitionWithDoor(scene, -16.8, -9.2, -5.0, -12.9, 2.0, 2.5, true, "#e11d48");

  // --- 2B. BERLIN'S STRATEGY & ANALYTICS SUITE (x: -9.2 .. -1.6, z: -12.5 .. -5.0) ---
  const advFloor = new THREE.Mesh(
    new THREE.BoxGeometry(7.5, 0.04, 7.4),
    new THREE.MeshStandardMaterial({
      map: makeTileFloorTex("#262426", "#1e1c20", "#141216", 6, 6),
      roughness: 0.85,
    })
  );
  advFloor.position.set(-5.4, 0.185, -8.8);
  advFloor.receiveShadow = true;
  scene.add(advFloor);

  // LIVE DYNAMIC STRATEGY & STATS BOARD (Actual SQLite metrics, NOT a static photo!)
  const advBoardFrame = solid(5.2, 2.65, 0.14, "#0f172a");
  advBoardFrame.position.set(-5.4, 2.35, -12.42);
  const advBoardMesh = new THREE.Mesh(
    new THREE.PlaneGeometry(5.0, 2.48),
    new THREE.MeshBasicMaterial({ map: boards.advisorTex })
  );
  advBoardMesh.position.set(-5.4, 2.35, -12.33);
  scene.add(advBoardFrame, advBoardMesh);

  const advSign = new THREE.Mesh(
    new THREE.PlaneGeometry(3.2, 0.68),
    new THREE.MeshBasicMaterial({ map: makeSignTex("BERLIN — ADVISOR", "LIVE ANALYTICS", "#f59e0b") })
  );
  advSign.position.set(-5.4, 4.42, -12.5);
  scene.add(advSign);

  scene.add(makeDesk(-5.4, -7.8, Math.PI, "#3f2e21", boards.advisorTex, false));
  scene.add(makeOfficeChair(-5.4, -9.15, 0, "#92400e"));

  const divAdvMeet = glassPane(0.1, 2.5, 7.2, "#38bdf8", 0.16);
  divAdvMeet.position.set(-1.6, 1.45, -8.7);
  scene.add(divAdvMeet);
  addPartitionWithDoor(scene, -9.2, -1.6, -5.0, -5.4, 2.0, 2.5, true, "#f59e0b");

  // --- 2C. EXECUTIVE MEETING ROOM (x: -1.6 .. 8.8, z: -12.5 .. -5.0) ---
  const meetFloor = new THREE.Mesh(
    new THREE.BoxGeometry(10.3, 0.04, 7.4),
    new THREE.MeshStandardMaterial({
      map: makeTileFloorTex("#1b263b", "#162033", "#0f172a", 8, 6),
      roughness: 0.88,
    })
  );
  meetFloor.position.set(3.6, 0.185, -8.8);
  meetFloor.receiveShadow = true;
  scene.add(meetFloor);

  // LIVE DYNAMIC CONFERENCE DISPLAY (Shows real meeting topic & live turns!)
  const meetBoardFrame = solid(5.6, 2.65, 0.14, "#0f172a");
  meetBoardFrame.position.set(3.6, 2.35, -12.42);
  const meetBoardMesh = new THREE.Mesh(
    new THREE.PlaneGeometry(5.4, 2.48),
    new THREE.MeshBasicMaterial({ map: boards.meetingTex })
  );
  meetBoardMesh.position.set(3.6, 2.35, -12.33);
  scene.add(meetBoardFrame, meetBoardMesh);

  const meetSign = new THREE.Mesh(
    new THREE.PlaneGeometry(3.4, 0.68),
    new THREE.MeshBasicMaterial({ map: makeSignTex("MEETING ROOM", "BY SUMMON ONLY", "#38bdf8") })
  );
  meetSign.position.set(3.6, 4.42, -12.5);
  scene.add(meetSign);

  // Large Walnut Conference Table + Tabletop Speakerphone + 6 Spaced Chairs
  const confTable = solid(4.4, 0.14, 2.0, "#4a2c18");
  confTable.position.set(3.6, 0.96, -8.8);
  const confPed1 = solid(0.38, 0.78, 1.0, "#1e293b");
  confPed1.position.set(2.3, 0.55, -8.8);
  const confPed2 = solid(0.38, 0.78, 1.0, "#1e293b");
  confPed2.position.set(4.9, 0.55, -8.8);
  const speakerphone = solid(0.46, 0.1, 0.42, "#0f172a", "#38bdf8", 0.5);
  speakerphone.position.set(3.6, 1.08, -8.8);
  scene.add(confTable, confPed1, confPed2, speakerphone);

  scene.add(
    makeOfficeChair(0.65, -8.8, Math.PI / 2, "#9f1239"),
    makeOfficeChair(2.4, -10.5, 0, "#334155"),
    makeOfficeChair(3.6, -10.5, 0, "#4d7c0f"),
    makeOfficeChair(4.8, -10.5, 0, "#334155"),
    makeOfficeChair(6.55, -8.8, -Math.PI / 2, "#334155"),
    makeOfficeChair(2.1, -7.1, Math.PI, "#334155"),
    makeOfficeChair(3.6, -7.1, Math.PI, "#9d174d"),
    makeOfficeChair(5.1, -7.1, Math.PI, "#334155")
  );

  const divMeetFlow = glassPane(0.12, 2.5, 7.2, "#06b6d4", 0.2);
  divMeetFlow.position.set(8.8, 1.45, -8.7);
  scene.add(divMeetFlow);
  addPartitionWithDoor(scene, -1.6, 8.8, -5.0, 3.6, 2.4, 2.5, true, "#38bdf8");

  // --- 2D. EXTERNAL AI LAB — GOOGLE FLOW CLEANROOM (x: 8.8 .. 17.8, z: -12.5 .. -5.0) ---
  const flowFloor = new THREE.Mesh(
    new THREE.BoxGeometry(8.9, 0.04, 7.4),
    new THREE.MeshStandardMaterial({
      map: makeTileFloorTex("#0f172a", "#13213c", "#082f49", 7, 6),
      roughness: 0.72,
    })
  );
  flowFloor.position.set(13.3, 0.185, -8.8);
  flowFloor.receiveShadow = true;
  scene.add(flowFloor);

  const flowNeon = solid(8.8, 0.14, 0.28, "#06b6d4", "#06b6d4", 0.9);
  flowNeon.position.set(13.3, 3.7, -12.45);
  const flowSign = new THREE.Mesh(
    new THREE.PlaneGeometry(3.8, 0.68),
    new THREE.MeshBasicMaterial({ map: makeSignTex("AI LAB (FLOW MCP)", "NAIROBI • OMNI + BANANA", "#06b6d4") })
  );
  flowSign.position.set(13.3, 4.42, -12.5);
  scene.add(flowNeon, flowSign);

  const makeChamber = (cx: number, cz: number, col: string, screenKind: "omni" | "banana") => {
    const ped = solid(1.5, 0.42, 1.5, "#1e293b");
    ped.position.set(cx, 0.37, cz);
    const glass = new THREE.Mesh(
      new THREE.BoxGeometry(1.28, 1.95, 1.28),
      new THREE.MeshStandardMaterial({ color: col, transparent: true, opacity: 0.18, roughness: 0.15 })
    );
    glass.position.set(cx, 1.58, cz);
    const orb = new THREE.Mesh(
      new THREE.OctahedronGeometry(0.38, 0),
      new THREE.MeshStandardMaterial({ color: col, emissive: col, emissiveIntensity: 0.9, roughness: 0.2 })
    );
    orb.position.set(cx, 1.58, cz);
    const cap = solid(1.5, 0.18, 1.5, "#0f172a", col, 0.45);
    cap.position.set(cx, 2.62, cz);
    const panel = new THREE.Mesh(
      new THREE.PlaneGeometry(1.05, 0.65),
      new THREE.MeshBasicMaterial({ map: makeScreenTex(screenKind) })
    );
    panel.position.set(cx, 0.38, cz + 0.77);
    scene.add(ped, glass, orb, cap, panel);
    return orb;
  };

  const omniOrb = makeChamber(16.0, -10.4, "#22d3ee", "omni");
  const bananaOrb = makeChamber(16.0, -6.9, "#facc15", "banana");
  scene.add(makeDesk(12.6, -7.8, Math.PI, "#0f172a", makeScreenTex("omni"), false));
  scene.add(makeOfficeChair(12.6, -9.15, 0, "#0e7490"));
  addPartitionWithDoor(scene, 8.8, 17.8, -5.0, 12.6, 2.2, 2.5, true, "#06b6d4");

  const flowParticles: THREE.Mesh[] = [];
  for (let i = 0; i < 8; i++) {
    const pt = solid(
      0.13,
      0.13,
      0.13,
      i % 2 === 0 ? "#22d3ee" : "#facc15",
      i % 2 === 0 ? "#22d3ee" : "#facc15",
      0.9
    );
    pt.position.set(16.0 + ((i % 3) - 1) * 0.32, 0.9 + ((i * 0.26) % 1.7), i % 2 === 0 ? -10.4 : -6.9);
    scene.add(pt);
    flowParticles.push(pt);
  }

  // =========================================================================
  // 3. MIDDLE WING: OFFICE 01 (CHANNEL HQ) | GAMING LOUNGE | CAFETERIA
  // =========================================================================

  // --- 3A. OFFICE 01 — PRIMARY CHANNEL STUDIO (x: -16.8 .. -1.6, z: -2.0 .. 5.2) ---
  const ch1Floor = new THREE.Mesh(
    new THREE.BoxGeometry(15.1, 0.04, 7.1),
    new THREE.MeshStandardMaterial({
      map: makeTileFloorTex("#1e293b", "#172033", "#0f172a", 12, 6),
      roughness: 0.82,
    })
  );
  ch1Floor.position.set(-9.2, 0.185, 1.6);
  ch1Floor.receiveShadow = true;
  scene.add(ch1Floor);

  addPartitionWithDoor(scene, -16.8, -1.6, -2.0, -9.1, 2.4, 2.4, true, "#06b6d4");
  const ch1Sign = new THREE.Mesh(
    new THREE.PlaneGeometry(4.0, 0.68),
    new THREE.MeshBasicMaterial({ map: makeSignTex("OFFICE 01: CHANNEL STUDIO", "SCOUT • EDIT • PUBLISH", "#06b6d4") })
  );
  ch1Sign.position.set(-12.6, 2.86, -1.92);
  scene.add(ch1Sign);

  // Rio, Denver (with LIVE ANIMATED REMOTION MONITORS!), and Helsinki desks + swivel chairs!
  // Desks face +z toward sitting agents at z = 2.7 so we see BOTH their computer screens & them typing!
  scene.add(makeDesk(-14.0, 1.35, 0, "#1e293b", makeScreenTex("radar"), true));
  scene.add(makeOfficeChair(-14.0, 2.7, Math.PI, "#0369a1"));

  scene.add(makeDesk(-9.1, 1.35, 0, "#1e1b4b", boards.editorTex, true));
  scene.add(makeOfficeChair(-9.1, 2.7, Math.PI, "#5b21b6"));

  const rack = solid(0.85, 1.9, 0.75, "#111827");
  rack.position.set(-11.55, 1.12, 1.2);
  scene.add(rack);
  const serverLights: THREE.Mesh[] = [];
  for (let i = 0; i < 4; i++) {
    const led = solid(0.52, 0.09, 0.07, "#a855f7", "#a855f7", 0.9);
    led.position.set(-11.55, 0.64 + i * 0.34, 1.59);
    scene.add(led);
    serverLights.push(led);
  }

  scene.add(makeDesk(-4.2, 1.35, 0, "#064e3b", makeScreenTex("broadcast"), false));
  scene.add(makeOfficeChair(-4.2, 2.7, Math.PI, "#047857"));

  const signalBeams: THREE.Mesh[] = [];
  ["#ef4444", "#06b6d4", "#ec4899", "#3b82f6"].forEach((col, i) => {
    const px = -5.1 + i * 0.6;
    const base = solid(0.28, 0.38, 0.28, "#1e293b");
    base.position.set(px, 0.35, -0.35);
    const mast = solid(0.09, 1.25, 0.09, col, col, 0.7);
    mast.position.set(px, 1.15, -0.35);
    const beam = new THREE.Mesh(
      new THREE.CylinderGeometry(0.05, 0.14, 1.7, 6),
      new THREE.MeshBasicMaterial({ color: col, transparent: true, opacity: 0.2 })
    );
    beam.position.set(px, 2.5, -0.35);
    scene.add(base, mast, beam);
    signalBeams.push(beam);
  });

  // East glass divider of Office 01 along x = -1.6 (with clean bottom doorway onto vertical hall)
  const ch1EastPane = glassPane(0.1, 2.4, 4.6, "#38bdf8", 0.15);
  ch1EastPane.position.set(-1.6, 1.36, 0.3);
  scene.add(ch1EastPane);

  // --- 3B. GAMING & BREAK LOUNGE (x: 0.6 .. 8.8, z: -2.0 .. 5.2) ---
  const gameFloor = new THREE.Mesh(
    new THREE.BoxGeometry(8.1, 0.04, 7.1),
    new THREE.MeshStandardMaterial({
      map: makeTileFloorTex("#22163b", "#1a1130", "#120a24", 7, 6),
      roughness: 0.85,
    })
  );
  gameFloor.position.set(4.7, 0.185, 1.6);
  gameFloor.receiveShadow = true;
  scene.add(gameFloor);

  const gameBack = solid(8.1, 2.4, 0.18, "#1a1130");
  gameBack.position.set(4.7, 1.36, -1.95);
  const gameNeon = solid(8.1, 0.12, 0.24, "#a855f7", "#a855f7", 0.85);
  gameNeon.position.set(4.7, 2.6, -1.95);
  const gameSign = new THREE.Mesh(
    new THREE.PlaneGeometry(3.2, 0.65),
    new THREE.MeshBasicMaterial({ map: makeSignTex("GAMING LOUNGE", "BREAK AREA", "#a855f7") })
  );
  gameSign.position.set(4.7, 3.05, -1.84);
  scene.add(gameBack, gameNeon, gameSign);

  const arc1 = makeArcadeCabinet(2.3, -1.1, "#0891b2", makeScreenTex("arcade1"));
  const arc2 = makeArcadeCabinet(4.2, -1.1, "#be185d", makeScreenTex("arcade2"));
  scene.add(arc1.group, arc2.group);

  const tvFrame = solid(2.1, 1.25, 0.14, "#0f172a");
  tvFrame.position.set(6.8, 1.65, -1.78);
  const tvScr = new THREE.Mesh(
    new THREE.PlaneGeometry(1.9, 1.05),
    new THREE.MeshBasicMaterial({ map: makeScreenTex("arcade2") })
  );
  tvScr.position.set(6.8, 1.65, -1.7);
  const couchSeat = solid(2.4, 0.45, 1.0, "#b91c1c");
  couchSeat.position.set(6.6, 0.4, 3.8);
  const couchBack = solid(2.4, 0.9, 0.26, "#991b1b");
  couchBack.position.set(6.6, 0.76, 4.22);
  scene.add(tvFrame, tvScr, couchSeat, couchBack);

  const ppTop = solid(2.3, 0.1, 1.4, "#065f46");
  ppTop.position.set(3.2, 0.92, 3.6);
  const ppLine = solid(2.32, 0.11, 0.05, "#f8fafc");
  ppLine.position.set(3.2, 0.925, 3.6);
  const ppNet = solid(0.05, 0.2, 1.42, "#e2e8f0");
  ppNet.position.set(3.2, 1.08, 3.6);
  const ppLeg1 = solid(0.16, 0.76, 1.0, "#1e293b");
  ppLeg1.position.set(2.35, 0.54, 3.6);
  const ppLeg2 = solid(0.16, 0.76, 1.0, "#1e293b");
  ppLeg2.position.set(4.05, 0.54, 3.6);
  scene.add(ppTop, ppLine, ppNet, ppLeg1, ppLeg2);

  // --- 3C. CAFETERIA & ESPRESSO BAR (x: 8.8 .. 17.8, z: -2.0 .. 5.2) ---
  const cafeFloor = new THREE.Mesh(
    new THREE.BoxGeometry(8.9, 0.04, 7.1),
    new THREE.MeshStandardMaterial({
      map: makeTileFloorTex("#fef3c7", "#d97706", "#78350f", 8, 7),
      roughness: 0.85,
    })
  );
  cafeFloor.position.set(13.3, 0.185, 1.6);
  cafeFloor.receiveShadow = true;
  const cafeBack = solid(8.9, 2.4, 0.18, "#451a03");
  cafeBack.position.set(13.3, 1.36, -1.95);
  const cafeSign = new THREE.Mesh(
    new THREE.PlaneGeometry(3.2, 0.65),
    new THREE.MeshBasicMaterial({ map: makeSignTex("CAFETERIA", "ESPRESSO BAR", "#f59e0b") })
  );
  cafeSign.position.set(13.3, 2.95, -1.84);
  scene.add(cafeFloor, cafeBack, cafeSign);

  const counter = solid(5.2, 0.98, 0.95, "#78350f");
  counter.position.set(13.6, 0.65, -0.45);
  const counterTop = solid(5.3, 0.1, 1.05, "#fef3c7");
  counterTop.position.set(13.6, 1.18, -0.45);
  const espresso = solid(0.9, 0.68, 0.56, "#cbd5e1");
  espresso.position.set(12.2, 1.54, -0.5);
  const pastryCase = new THREE.Mesh(
    new THREE.BoxGeometry(1.4, 0.6, 0.65),
    new THREE.MeshStandardMaterial({ color: "#fde68a", transparent: true, opacity: 0.4 })
  );
  pastryCase.position.set(14.6, 1.52, -0.45);
  scene.add(counter, counterTop, espresso, pastryCase);

  for (const [tx, tz] of [
    [12.3, 3.5],
    [15.7, 3.5],
  ]) {
    const tbl = solid(1.25, 0.1, 1.25, "#92400e");
    tbl.position.set(tx, 0.92, tz);
    const pole = solid(0.15, 0.76, 0.15, "#1f2937");
    pole.position.set(tx, 0.54, tz);
    const cup = solid(0.14, 0.16, 0.14, "#ffffff");
    cup.position.set(tx + 0.18, 1.05, tz - 0.1);
    scene.add(
      tbl,
      pole,
      cup,
      makeOfficeChair(tx - 0.9, tz, Math.PI / 2, "#b45309"),
      makeOfficeChair(tx + 0.9, tz, -Math.PI / 2, "#b45309")
    );
  }

  // =========================================================================
  // 4. SOUTH WING: RESTROOM | OFFICE 02 | MAIN LOBBY | OFFICE 03 | OFFICE 04
  // =========================================================================

  // --- 4A. RESTROOM (WC) (x: -16.8 .. -10.8, z: 7.2 .. 12.5) ---
  const wcFloor = new THREE.Mesh(
    new THREE.BoxGeometry(5.9, 0.04, 5.2),
    new THREE.MeshStandardMaterial({
      map: makeTileFloorTex("#e2e8f0", "#99f6e4", "#64748b", 6, 5),
      roughness: 0.75,
    })
  );
  wcFloor.position.set(-13.8, 0.185, 9.8);
  wcFloor.receiveShadow = true;
  scene.add(wcFloor);
  addPartitionWithDoor(scene, -16.8, -10.8, 7.2, -12.6, 1.6, 2.2, false);
  const wcSign = new THREE.Mesh(
    new THREE.PlaneGeometry(2.1, 0.58),
    new THREE.MeshBasicMaterial({ map: makeSignTex("RESTROOM", "WC", "#14b8a6") })
  );
  wcSign.position.set(-14.6, 2.62, 7.28);
  const stall1 = solid(1.4, 1.85, 1.5, "#0f766e");
  stall1.position.set(-15.5, 1.1, 8.8);
  const stall2 = solid(1.4, 1.85, 1.5, "#0f766e");
  stall2.position.set(-15.5, 1.1, 10.8);
  const sinkBar = solid(2.2, 0.72, 0.62, "#f8fafc");
  sinkBar.position.set(-12.6, 0.54, 7.9);
  const mirror = solid(1.8, 0.82, 0.08, "#bae6fd", "#38bdf8", 0.25);
  mirror.position.set(-12.6, 1.48, 7.36);
  scene.add(wcSign, stall1, stall2, sinkBar, mirror);

  // --- 4B. MAIN RECEPTION LOBBY (x: -2.2 .. 2.2, z: 7.2 .. 12.5) ---
  const lobbyRug = solid(3.8, 0.02, 4.4, "#1e293b");
  lobbyRug.position.set(0.0, 0.19, 9.8);
  const recDesk = solid(2.2, 0.9, 0.8, "#0f172a");
  recDesk.position.set(0.0, 0.62, 8.2);
  const recTrim = solid(2.24, 0.1, 0.84, "#e11d48", "#e11d48", 0.5);
  recTrim.position.set(0.0, 1.08, 8.2);
  scene.add(lobbyRug, recDesk, recTrim, makePlant(-1.8, 11.4), makePlant(1.8, 11.4));

  // --- 4C. FURNISHED FUTURE CHANNEL OFFICE 02 (Ready for Channel 2 scaling!) ---
  const standbyTex = makeScreenTex("standby");
  [
    { name: "OFFICE 02", x: -6.4, w: 7.6, accent: "#38bdf8" },
  ].forEach((off) => {
    const fl = new THREE.Mesh(
      new THREE.BoxGeometry(off.w, 0.04, 5.2),
      new THREE.MeshStandardMaterial({
        map: makeTileFloorTex("#1e293b", "#162033", "#0f172a", 6, 4),
        roughness: 0.85,
      })
    );
    fl.position.set(off.x, 0.185, 9.8);
    fl.receiveShadow = true;
    scene.add(fl);
    addPartitionWithDoor(scene, off.x - off.w / 2, off.x + off.w / 2, 7.2, off.x, 1.8, 2.0, true, off.accent);
    const sgn = new THREE.Mesh(
      new THREE.PlaneGeometry(2.6, 0.58),
      new THREE.MeshBasicMaterial({ map: makeSignTex(off.name, "READY", off.accent) })
    );
    sgn.position.set(off.x, 2.42, 7.28);
    scene.add(
      sgn,
      makeDesk(off.x - 1.6, 9.5, 0, "#1e293b", standbyTex, false),
      makeOfficeChair(off.x - 1.6, 10.8, Math.PI, "#334155"),
      makeDesk(off.x + 1.6, 9.5, 0, "#1e293b", standbyTex, false),
      makeOfficeChair(off.x + 1.6, 10.8, Math.PI, "#334155")
    );
  });

  // --- 4C-2. R&D ENGINEERING LAB — PALERMO (x: 2.5 .. 9.9, z: 7.2 .. 12.5) ---
  const rdFloor = new THREE.Mesh(
    new THREE.BoxGeometry(7.4, 0.04, 5.2),
    new THREE.MeshStandardMaterial({
      map: makeTileFloorTex("#112118", "#0d1a13", "#09120d", 6, 4),
      roughness: 0.78,
    })
  );
  rdFloor.position.set(6.2, 0.185, 9.8);
  rdFloor.receiveShadow = true;
  scene.add(rdFloor);
  addPartitionWithDoor(scene, 2.5, 9.9, 7.2, 6.2, 2.0, 2.2, true, "#84cc16");
  const rdNeon = solid(7.2, 0.11, 0.2, "#84cc16", "#84cc16", 0.85);
  rdNeon.position.set(6.2, 2.38, 7.2);
  const rdSign = new THREE.Mesh(
    new THREE.PlaneGeometry(3.4, 0.62),
    new THREE.MeshBasicMaterial({ map: makeSignTex("R&D LAB: PALERMO", "HARNESS² • GIT SANDBOX", "#84cc16") })
  );
  rdSign.position.set(6.2, 2.78, 7.28);

  // Palermo's dual-monitor engineering workstation + glowing Blueprint Cube + sandbox server rack!
  const rdPed = solid(1.05, 0.55, 1.05, "#14261c");
  rdPed.position.set(3.75, 0.44, 9.6);
  const rdCore = new THREE.Mesh(
    new THREE.BoxGeometry(0.46, 0.46, 0.46),
    new THREE.MeshStandardMaterial({ color: "#84cc16", emissive: "#84cc16", emissiveIntensity: 0.85, wireframe: true })
  );
  rdCore.position.set(3.75, 1.25, 9.6);
  const rdRack = solid(0.75, 1.7, 0.68, "#111827");
  rdRack.position.set(8.65, 1.02, 9.6);
  const rdLed1 = solid(0.48, 0.09, 0.06, "#84cc16", "#84cc16", 0.9);
  rdLed1.position.set(8.65, 1.35, 9.95);
  const rdLed2 = solid(0.48, 0.09, 0.06, "#22d3ee", "#22d3ee", 0.9);
  rdLed2.position.set(8.65, 0.95, 9.95);
  scene.add(
    rdNeon,
    rdSign,
    makeDesk(6.2, 9.45, 0, "#122119", makeScreenTex("omni"), true),
    makeOfficeChair(6.2, 10.8, Math.PI, "#4d7c0f"),
    rdPed,
    rdCore,
    rdRack,
    rdLed1,
    rdLed2
  );
  serverLights.push(rdLed1, rdLed2);

  // --- 4D. SKILL SCOUT LAB — TOKYO (x: 10.1 .. 17.5, z: 7.2 .. 12.5) ---
  const tokyoFloor = new THREE.Mesh(
    new THREE.BoxGeometry(7.4, 0.04, 5.2),
    new THREE.MeshStandardMaterial({
      map: makeTileFloorTex("#1f1229", "#170d20", "#0f0916", 6, 4),
      roughness: 0.78,
    })
  );
  tokyoFloor.position.set(13.8, 0.185, 9.8);
  tokyoFloor.receiveShadow = true;
  scene.add(tokyoFloor);
  addPartitionWithDoor(scene, 10.1, 17.5, 7.2, 13.8, 2.0, 2.2, true, "#ec4899");
  const tokyoNeon = solid(7.2, 0.11, 0.2, "#ec4899", "#ec4899", 0.85);
  tokyoNeon.position.set(13.8, 2.38, 7.2);
  const tokyoSign = new THREE.Mesh(
    new THREE.PlaneGeometry(3.4, 0.62),
    new THREE.MeshBasicMaterial({ map: makeSignTex("SKILL LAB: TOKYO", "SKILLS.SH • OBSIDIAN", "#ec4899") })
  );
  tokyoSign.position.set(13.8, 2.78, 7.28);

  // Tokyo's dual-monitor scouting desk + magenta swivel chair + glowing Skills.sh crystal rack!
  const skillPed = solid(1.05, 0.55, 1.05, "#1e1b4b");
  skillPed.position.set(11.35, 0.44, 9.6);
  const skillGem = new THREE.Mesh(
    new THREE.OctahedronGeometry(0.32, 0),
    new THREE.MeshStandardMaterial({ color: "#ec4899", emissive: "#ec4899", emissiveIntensity: 0.9, roughness: 0.18 })
  );
  skillGem.position.set(11.35, 1.25, 9.6);
  const skillRack = solid(0.75, 1.7, 0.68, "#111827");
  skillRack.position.set(16.3, 1.02, 9.6);
  const skillLed1 = solid(0.48, 0.09, 0.06, "#ec4899", "#ec4899", 0.9);
  skillLed1.position.set(16.3, 1.35, 9.95);
  const skillLed2 = solid(0.48, 0.09, 0.06, "#22d3ee", "#22d3ee", 0.9);
  skillLed2.position.set(16.3, 0.95, 9.95);
  scene.add(
    tokyoNeon,
    tokyoSign,
    makeDesk(13.8, 9.45, 0, "#1f1229", makeScreenTex("radar"), true),
    makeOfficeChair(13.8, 10.8, Math.PI, "#9d174d"),
    skillPed,
    skillGem,
    skillRack,
    skillLed1,
    skillLed2
  );
  serverLights.push(skillLed1, skillLed2);

  // Indoor Hallway Plants (polished corporate interior details)
  scene.add(
    makePlant(-16.1, -3.5),
    makePlant(-1.9, -4.4),
    makePlant(8.4, -4.4),
    makePlant(17.1, -3.5),
    makePlant(-1.0, 6.2),
    makePlant(9.2, 6.2)
  );

  // Exterior Trees STRICTLY outside the concrete apron!
  scene.add(
    makeVoxelTree(-21.2, -14.8),
    makeVoxelTree(-21.6, -4.0),
    makeVoxelTree(-21.4, 8.5),
    makeVoxelTree(-14.0, -16.5),
    makeVoxelTree(2.0, -16.8),
    makeVoxelTree(16.5, -16.4),
    makeVoxelTree(22.2, -11.0),
    makeVoxelTree(22.5, 2.5),
    makeVoxelTree(22.0, 14.0),
    makeVoxelTree(-12.0, 16.5),
    makeVoxelTree(10.5, 16.5)
  );

  return {
    omniOrb,
    bananaOrb,
    signalBeams,
    flowParticles,
    serverLights,
    arcadeScreens: [arc1.screen, arc2.screen, tvScr],
  };
}
