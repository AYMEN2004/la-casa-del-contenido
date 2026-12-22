import * as THREE from "three";
import type { AvatarType } from "../types";

export interface VoxelCharacterRig {
  root: THREE.Group;
  head: THREE.Group;
  leftArm: THREE.Group;
  rightArm: THREE.Group;
  leftLeg: THREE.Group;
  rightLeg: THREE.Group;
  beacon: THREE.Mesh;
  dataCube: THREE.Mesh;
  coffeeCup: THREE.Group;
  avatarType: AvatarType | string;
}

function box(
  w: number,
  h: number,
  d: number,
  color: string | number,
  emissive?: string | number,
  emissiveIntensity = 0
): THREE.Mesh {
  const geo = new THREE.BoxGeometry(w, h, d);
  const mat = new THREE.MeshStandardMaterial({
    color,
    roughness: 0.78,
    metalness: 0.08,
    emissive: emissive ?? 0x000000,
    emissiveIntensity,
  });
  const m = new THREE.Mesh(geo, mat);
  m.castShadow = true;
  m.receiveShadow = true;
  return m;
}

/**
 * Builds an articulated 3D pixel-art voxel character.
 * Features custom bespoke sculpt for **The Professor** (La Casa de Papel):
 * dark tailored suit, white shirt, crimson-dark tie, signature rectangular glasses,
 * sculpted dark beard, tousled hair, and tiny origami crane accessory!
 */
export function buildVoxelCharacter(avatarType: AvatarType | string, accentHex: string): VoxelCharacterRig {
  const root = new THREE.Group();

  // Palette per named crew member
  const palettes: Record<
    string,
    {
      skin: string;
      hair: string;
      jacket: string;
      shirt: string;
      tie?: string;
      pants: string;
      shoes: string;
      beard?: string;
      glasses?: boolean;
      headphones?: string;
      goggles?: string;
      origami?: boolean;
    }
  > = {
    professor: {
      skin: "#e8be9e",
      hair: "#2b1d15",
      jacket: "#1f242d", // Charcoal tailored suit
      shirt: "#f8fafc", // Crisp white dress shirt
      tie: "#9f1239", // Signature deep La Casa de Papel crimson tie
      pants: "#181c24",
      shoes: "#0c0f14",
      beard: "#261a13",
      glasses: true,
      origami: true,
    },
    berlin: {
      skin: "#ecc5a8",
      hair: "#231a14",
      jacket: "#7f1d1d", // Burgundy mastermind blazer
      shirt: "#111827", // Black turtleneck
      pants: "#111827",
      shoes: "#090d16",
    },
    nairobi: {
      skin: "#d8a47f",
      hair: "#1a1412",
      jacket: "#dc2626", // Iconic La Casa de Papel RED jumpsuit!
      shirt: "#b91c1c",
      pants: "#dc2626",
      shoes: "#111827",
      goggles: "#22d3ee", // Cyan/gold Flow AI lab visor
    },
    rio: {
      skin: "#eabfa0",
      hair: "#3b271c",
      jacket: "#0284c7", // Electric blue scout hoodie
      shirt: "#e0f2fe",
      pants: "#1e293b",
      shoes: "#f8fafc",
      headphones: "#38bdf8",
    },
    denver: {
      skin: "#e6b898",
      hair: "#2d1f16",
      jacket: "#312e81", // Indigo/purple Remotion editor bomber
      shirt: "#f1f5f9",
      pants: "#18181b",
      shoes: "#111827",
    },
    helsinki: {
      skin: "#e5b694",
      hair: "#241811",
      jacket: "#3f6212", // Tactical olive vest
      shirt: "#1f2937",
      pants: "#1c1917",
      shoes: "#0c0a09",
      beard: "#241811",
    },
    palermo: {
      skin: "#e7be9c",
      hair: "#2d1f16",
      jacket: "#1e293b", // Slate tactical systems-engineer blazer
      shirt: "#84cc16", // Electric lime Harness² accent shirt
      pants: "#0f172a",
      shoes: "#090d16",
      beard: "#2b1d15",
      goggles: "#84cc16", // Glowing lime engineering HUD visor
    },
    claude_3d: {
      skin: "#eabfa0",
      hair: "#1f1714",
      jacket: "#c2410c", // Claude Opus 5.6 signature warm coral-terracotta 3D director jacket
      shirt: "#ffedd5",
      pants: "#18181b",
      shoes: "#090d16",
      goggles: "#fb923c", // Glowing Claude coral 3D viewport visor
    },
    sub_claude: {
      skin: "#e6be9e",
      hair: "#271b14",
      jacket: "#9a3412", // Claude specialist squad dark terracotta blazer
      shirt: "#fed7aa",
      pants: "#0f172a",
      shoes: "#090d16",
      glasses: true,
    },
    sub_strat: {
      skin: "#eac2a2",
      hair: "#271b14",
      jacket: "#b45309", // Strategy squad amber-gold blazer
      shirt: "#fef3c7",
      pants: "#111827",
      shoes: "#090d16",
      glasses: true,
    },
    sub_scout: {
      skin: "#e2b898",
      hair: "#1e293b",
      jacket: "#0369a1", // Scouting squad cyan vest
      shirt: "#bae6fd",
      pants: "#0f172a",
      shoes: "#0c1220",
      headphones: "#38bdf8",
    },
    sub_edit: {
      skin: "#e6be9e",
      hair: "#271b14",
      jacket: "#5b21b6", // Editing squad purple studio hoodie
      shirt: "#e9d5ff",
      pants: "#18181b",
      shoes: "#090d16",
      headphones: "#c084fc",
    },
    sub_pub: {
      skin: "#dfb290",
      hair: "#1c1917",
      jacket: "#047857", // Publishing squad emerald ops jacket
      shirt: "#d1fae5",
      pants: "#111827",
      shoes: "#090d16",
      goggles: "#34d399",
    },
    sub_script3d: {
      skin: "#e8c0a0",
      hair: "#1e1b4b",
      jacket: "#be185d", // 3D Story & Scriptwriter rose-magenta creative jacket
      shirt: "#fce7f3",
      pants: "#111827",
      shoes: "#090d16",
      glasses: true,
      headphones: "#f472b6",
    },
  };

  const p = palettes[avatarType] ?? palettes.rio;
  if (String(avatarType).startsWith("sub_")) {
    root.scale.setScalar(0.88);
  }

  // --- LEGS (pivoted at hip y = 0.62) ---
  const leftLeg = new THREE.Group();
  leftLeg.position.set(-0.14, 0.62, 0);
  const llMesh = box(0.22, 0.5, 0.24, p.pants);
  llMesh.position.y = -0.25;
  const lShoe = box(0.23, 0.14, 0.3, p.shoes);
  lShoe.position.set(0, -0.55, 0.03);
  leftLeg.add(llMesh, lShoe);

  const rightLeg = new THREE.Group();
  rightLeg.position.set(0.14, 0.62, 0);
  const rlMesh = box(0.22, 0.5, 0.24, p.pants);
  rlMesh.position.y = -0.25;
  const rShoe = box(0.23, 0.14, 0.3, p.shoes);
  rShoe.position.set(0, -0.55, 0.03);
  rightLeg.add(rlMesh, rShoe);

  root.add(leftLeg, rightLeg);

  // --- TORSO (y = 0.62 -> 1.30) ---
  const torsoWidth = avatarType === "helsinki" ? 0.64 : 0.56;
  const torso = box(torsoWidth, 0.66, 0.32, p.jacket);
  torso.position.y = 0.96;
  root.add(torso);

  // Shirt V-front + tie / zipper details
  const shirtFront = box(0.22, 0.44, 0.04, p.shirt);
  shirtFront.position.set(0, 1.04, 0.16);
  root.add(shirtFront);

  if (p.tie) {
    const tieKnot = box(0.09, 0.08, 0.05, p.tie);
    tieKnot.position.set(0, 1.2, 0.18);
    const tieBlade = box(0.07, 0.34, 0.05, p.tie);
    tieBlade.position.set(0, 0.99, 0.18);
    // Crisp white pocket square for The Professor
    const pocketSq = box(0.09, 0.04, 0.04, "#f8fafc");
    pocketSq.position.set(0.17, 1.13, 0.165);
    root.add(tieKnot, tieBlade, pocketSq);
  } else if (avatarType === "nairobi") {
    // Jumpsuit dark center zipper stripe
    const zip = box(0.05, 0.62, 0.04, "#111827");
    zip.position.set(0, 0.96, 0.165);
    root.add(zip);
  } else if (avatarType === "berlin") {
    const pin = box(0.05, 0.05, 0.04, "#facc15", "#facc15", 0.3);
    pin.position.set(0.16, 1.14, 0.17);
    root.add(pin);
  } else if (avatarType === "tokyo") {
    // Signature choker + neon magenta jacket collar lapels
    const choker = box(0.24, 0.05, 0.24, "#090d16");
    choker.position.set(0, 1.31, 0.02);
    const lapelL = box(0.08, 0.26, 0.05, "#ec4899", "#ec4899", 0.35);
    lapelL.position.set(-0.14, 1.13, 0.17);
    const lapelR = box(0.08, 0.26, 0.05, "#ec4899", "#ec4899", 0.35);
    lapelR.position.set(0.14, 1.13, 0.17);
    root.add(choker, lapelL, lapelR);
  }

  // --- ARMS (pivoted at shoulder y = 1.24) ---
  const armOffsetX = torsoWidth / 2 + 0.1;
  const leftArm = new THREE.Group();
  leftArm.position.set(-armOffsetX, 1.22, 0);
  const laUpper = box(0.18, 0.46, 0.2, p.jacket);
  laUpper.position.y = -0.22;
  const laHand = box(0.16, 0.14, 0.16, p.skin);
  laHand.position.y = -0.5;
  leftArm.add(laUpper, laHand);

  // Tiny voxel espresso coffee cup held during Cafeteria visits!
  const coffeeCup = new THREE.Group();
  const cupBody = box(0.14, 0.18, 0.14, "#f8fafc");
  const cupSleeve = box(0.15, 0.08, 0.15, "#d97706");
  const cupLid = box(0.15, 0.04, 0.15, "#1e293b");
  cupLid.position.y = 0.1;
  coffeeCup.add(cupBody, cupSleeve, cupLid);
  coffeeCup.position.set(0, -0.52, 0.14);
  coffeeCup.visible = false;
  leftArm.add(coffeeCup);

  const rightArm = new THREE.Group();
  rightArm.position.set(armOffsetX, 1.22, 0);
  const raUpper = box(0.18, 0.46, 0.2, p.jacket);
  raUpper.position.y = -0.22;
  const raHand = box(0.16, 0.14, 0.16, p.skin);
  raHand.position.y = -0.5;
  rightArm.add(raUpper, raHand);

  // Give The Professor a tiny red origami paper crane prop near right hand!
  if (p.origami) {
    const crane = box(0.14, 0.09, 0.14, "#e11d48", "#e11d48", 0.15);
    crane.position.set(0, -0.54, 0.12);
    crane.rotation.y = Math.PI / 4;
    rightArm.add(crane);
  }

  root.add(leftArm, rightArm);

  // --- HEAD GROUP (pivoted at neck y = 1.32) ---
  const head = new THREE.Group();
  head.position.set(0, 1.32, 0);

  const skull = box(0.54, 0.54, 0.52, p.skin);
  skull.position.y = 0.28;
  head.add(skull);

  // Eyes
  const eyeL = box(0.08, 0.08, 0.04, "#0f172a");
  eyeL.position.set(-0.12, 0.31, 0.26);
  const eyeR = box(0.08, 0.08, 0.04, "#0f172a");
  eyeR.position.set(0.12, 0.31, 0.26);
  head.add(eyeL, eyeR);

  // Hair cap + sculpted voxel tufts
  const hairTop = box(0.58, 0.16, 0.56, p.hair);
  hairTop.position.set(0, 0.55, -0.01);
  const hairBack = box(0.58, 0.42, 0.16, p.hair);
  hairBack.position.set(0, 0.36, -0.22);
  const hairSideL = box(0.08, 0.26, 0.34, p.hair);
  hairSideL.position.set(-0.27, 0.42, -0.05);
  const hairSideR = box(0.08, 0.26, 0.34, p.hair);
  hairSideR.position.set(0.27, 0.42, -0.05);
  head.add(hairTop, hairBack, hairSideL, hairSideR);

  // Bespoke Professor wavy tousled fringe tufts
  if (avatarType === "professor") {
    const fringe1 = box(0.22, 0.1, 0.12, p.hair);
    fringe1.position.set(-0.12, 0.52, 0.24);
    const fringe2 = box(0.16, 0.08, 0.12, p.hair);
    fringe2.position.set(0.14, 0.54, 0.23);
    const crownTuft = box(0.36, 0.08, 0.36, "#38261c");
    crownTuft.position.set(-0.04, 0.64, 0.02);
    head.add(fringe1, fringe2, crownTuft);
  } else if (avatarType === "nairobi") {
    // High voxel ponytail
    const pony = box(0.2, 0.3, 0.18, p.hair);
    pony.position.set(0, 0.34, -0.34);
    head.add(pony);
  } else if (avatarType === "tokyo") {
    // Iconic sleek short bob with straight bangs!
    const bangs = box(0.52, 0.11, 0.09, p.hair);
    bangs.position.set(0, 0.48, 0.25);
    const bobL = box(0.1, 0.38, 0.42, p.hair);
    bobL.position.set(-0.27, 0.25, -0.02);
    const bobR = box(0.1, 0.38, 0.42, p.hair);
    bobR.position.set(0.27, 0.25, -0.02);
    head.add(bangs, bobL, bobR);
  }

  // Signature Beard (The Professor neatly trimmed / Helsinki thick Viking beard)
  if (p.beard) {
    const beardH = avatarType === "helsinki" ? 0.22 : 0.14;
    const jaw = box(0.56, beardH, 0.16, p.beard);
    jaw.position.set(0, 0.09, 0.21);
    const chin = box(0.46, 0.1, 0.26, p.beard);
    chin.position.set(0, 0.03, 0.14);
    const stache = box(0.28, 0.06, 0.06, p.beard);
    stache.position.set(0, 0.18, 0.27);
    const sideBurnL = box(0.07, 0.2, 0.14, p.beard);
    sideBurnL.position.set(-0.27, 0.2, 0.15);
    const sideBurnR = box(0.07, 0.2, 0.14, p.beard);
    sideBurnR.position.set(0.27, 0.2, 0.15);
    head.add(jaw, chin, stache, sideBurnL, sideBurnR);
  }

  // Iconic Thick Dark Rectangular Glasses for The Professor!
  if (p.glasses) {
    const frameCol = "#090d14";
    const lensCol = "#bae6fd";
    const frameTopL = box(0.2, 0.035, 0.05, frameCol);
    frameTopL.position.set(-0.13, 0.38, 0.285);
    const frameBotL = box(0.2, 0.035, 0.05, frameCol);
    frameBotL.position.set(-0.13, 0.24, 0.285);
    const frameOutL = box(0.035, 0.16, 0.05, frameCol);
    frameOutL.position.set(-0.22, 0.31, 0.285);
    const frameInL = box(0.035, 0.16, 0.05, frameCol);
    frameInL.position.set(-0.04, 0.31, 0.285);

    const frameTopR = box(0.2, 0.035, 0.05, frameCol);
    frameTopR.position.set(0.13, 0.38, 0.285);
    const frameBotR = box(0.2, 0.035, 0.05, frameCol);
    frameBotR.position.set(0.13, 0.24, 0.285);
    const frameOutR = box(0.035, 0.16, 0.05, frameCol);
    frameOutR.position.set(0.22, 0.31, 0.285);
    const frameInR = box(0.035, 0.16, 0.05, frameCol);
    frameInR.position.set(0.04, 0.31, 0.285);

    const bridge = box(0.09, 0.035, 0.05, frameCol);
    bridge.position.set(0, 0.34, 0.29);

    const lensMat = new THREE.MeshStandardMaterial({
      color: lensCol,
      transparent: true,
      opacity: 0.28,
      emissive: "#38bdf8",
      emissiveIntensity: 0.25,
    });
    const lensL = new THREE.Mesh(new THREE.BoxGeometry(0.15, 0.11, 0.02), lensMat);
    lensL.position.set(-0.13, 0.31, 0.275);
    const lensR = new THREE.Mesh(new THREE.BoxGeometry(0.15, 0.11, 0.02), lensMat);
    lensR.position.set(0.13, 0.31, 0.275);

    head.add(
      frameTopL,
      frameBotL,
      frameOutL,
      frameInL,
      frameTopR,
      frameBotR,
      frameOutR,
      frameInR,
      bridge,
      lensL,
      lensR
    );
  }

  // Retro Headphones for Rio (Scraper)
  if (p.headphones) {
    const band = box(0.64, 0.07, 0.12, p.headphones, p.headphones, 0.2);
    band.position.set(0, 0.62, 0);
    const earL = box(0.1, 0.22, 0.22, "#0f172a");
    earL.position.set(-0.32, 0.32, 0);
    const earR = box(0.1, 0.22, 0.22, "#0f172a");
    earR.position.set(0.32, 0.32, 0);
    head.add(band, earL, earR);
  }

  // Glowing AI Lab Goggles on forehead for Nairobi (External Flow Studio)
  if (p.goggles) {
    const strap = box(0.6, 0.08, 0.56, "#1e293b");
    strap.position.set(0, 0.49, 0);
    const gogL = box(0.18, 0.12, 0.08, p.goggles, p.goggles, 0.6);
    gogL.position.set(-0.12, 0.49, 0.28);
    const gogR = box(0.18, 0.12, 0.08, "#facc15", "#facc15", 0.6);
    gogR.position.set(0.12, 0.49, 0.28);
    head.add(strap, gogL, gogR);
  }

  root.add(head);

  // --- FLOATING STATUS BEACON DIAMOND (color updates live with agent status!) ---
  const beaconGeo = new THREE.OctahedronGeometry(0.18, 0);
  const beaconMat = new THREE.MeshStandardMaterial({
    color: accentHex,
    emissive: accentHex,
    emissiveIntensity: 0.7,
    roughness: 0.2,
  });
  const beacon = new THREE.Mesh(beaconGeo, beaconMat);
  beacon.position.set(0, 2.38, 0);
  root.add(beacon);

  // --- CARRIED VOXEL DATA CUBE (visible during handoff walk!) ---
  const dataCube = box(0.28, 0.28, 0.28, accentHex, accentHex, 0.85);
  dataCube.position.set(0, 1.05, 0.42);
  dataCube.visible = false;
  root.add(dataCube);

  return {
    root,
    head,
    leftArm,
    rightArm,
    leftLeg,
    rightLeg,
    beacon,
    dataCube,
    coffeeCup,
    avatarType,
  };
}
