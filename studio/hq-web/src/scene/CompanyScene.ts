import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import type {
  AgentRecord,
  CameraPreset,
  MeetingState,
  ProjectedLabel,
  StudioSnapshot,
} from "../types";
import {
  buildVirtualCampus,
  IDLE_BREAK_SPOTS,
  STATION_COORDS,
  type CampusFX,
  type StationCoord,
} from "./buildCampus";
import { createLiveBoards, type LiveBoards } from "./liveBoards";
import { buildVoxelCharacter, type VoxelCharacterRig } from "./voxelCharacters";

type ZoneId =
  | "prof"
  | "advisor"
  | "meeting"
  | "flow"
  | "scout"
  | "edit"
  | "publish"
  | "rd"
  | "dept3d"
  | "gaming"
  | "cafe"
  | "restroom";

interface ManagedAgent {
  record: AgentRecord;
  rig: VoxelCharacterRig;
  pos: THREE.Vector3;
  waypoints: THREE.Vector3[];
  targetFacing: number;
  isMoving: boolean;
  currentSpot: string;
  seated: boolean;
  activity: NonNullable<StationCoord["activity"]>;
  idleTimer: number;
  wasWorking: boolean;
}

interface FlyingPacket {
  mesh: THREE.Mesh;
  start: THREE.Vector3;
  end: THREE.Vector3;
  t: number;
}

const CAMERA_PRESETS: Record<
  CameraPreset,
  { pos: [number, number, number]; target: [number, number, number]; zoom: number }
> = {
  overview: { pos: [31, 30, 31], target: [0.5, 0.5, 0.0], zoom: 1.04 },
  professor: { pos: [-1, 15, 2], target: [-9.2, 1.3, -9.2], zoom: 1.9 },
  strategy: { pos: [4, 14, 2], target: [-5.4, 1.2, -8.5], zoom: 2.15 },
  meeting: { pos: [14, 15, 2], target: [3.6, 1.2, -9.2], zoom: 1.95 },
  flow: { pos: [23, 15, 2], target: [13.3, 1.2, -8.8], zoom: 2.0 },
  channel1: { pos: [1, 15, 13], target: [-9.1, 1.0, 1.8], zoom: 1.75 },
  scout: { pos: [-4, 14, 11], target: [-13.05, 1.0, 1.8], zoom: 2.15 },
  edit: { pos: [4, 14, 11], target: [-5.4, 1.0, 1.8], zoom: 2.15 },
  publish: { pos: [3, 14, 19], target: [-6.4, 1.0, 9.8], zoom: 2.15 },
  rd: { pos: [15, 15, 19], target: [6.2, 1.1, 9.8], zoom: 2.05 },
  dept3d: { pos: [23, 15, 19], target: [13.8, 1.1, 9.8], zoom: 2.05 },
  lounge: { pos: [18, 16, 14], target: [8.8, 1.0, 1.8], zoom: 1.7 },
};

const STATUS_COLORS: Record<string, string> = {
  working: "#22d3ee",
  done: "#10b981",
  idle: "#64748b",
  paused_quota: "#f59e0b",
  blocked: "#ef4444",
  error: "#ef4444",
  warning: "#f59e0b",
};

function zoneOf(spot: string): ZoneId {
  if (spot === "ceo_desk") return "prof";
  if (spot === "advisor_desk" || spot.startsWith("strategy_sub_")) return "advisor";
  if (spot.startsWith("meeting_")) return "meeting";
  if (spot === "flow_studio") return "flow";
  if (spot === "rd_lab" || spot.startsWith("rd_sub_")) return "rd";
  if (spot === "claude_3d_desk" || spot === "script_3d_desk") return "dept3d";
  if (spot === "scout_terminal" || spot.startsWith("scout_sub_")) return "scout";
  if (spot === "edit_bay" || spot.startsWith("edit_sub_")) return "edit";
  if (spot === "upload_tower" || spot.startsWith("pub_sub_")) return "publish";
  if (spot.startsWith("arcade_") || spot === "gaming_couch" || spot === "ping_pong") return "gaming";
  if (spot.startsWith("cafe_")) return "cafe";
  return "restroom";
}

/**
 * Collision-free local exit path from any specific chair/spot out to the central hall (z = -3.5).
 * Walks AROUND desks & conference tables so NO character ever clips through furniture or walls!
 */
function exitSpotToMainHall(spot: string): [number, number][] {
  switch (spot) {
    case "ceo_desk":
      // Walk around right side of Professor's desk, through doorway (-12.9, -5.0)
      return [
        [-10.6, -9.15],
        [-10.6, -6.0],
        [-12.9, -5.0],
        [-12.9, -3.5],
      ];
    case "advisor_desk":
    case "strategy_sub_1":
    case "strategy_sub_2":
      // Walk down the clear central aisle between LUKE-TREND (-7.35) & LUKE-IG (-3.45) through doorway (-5.4, -5.0)
      return [
        [-5.4, -8.1],
        [-5.4, -5.0],
        [-5.4, -3.5],
      ];
    case "flow_studio":
      // Walk around left side of Nairobi's desk, through doorway (12.6, -5.0)
      return [
        [10.5, -9.15],
        [10.5, -6.0],
        [12.6, -5.0],
        [12.6, -3.5],
      ];
    // Meeting Room seats: ALWAYS walk around the conference table perimeter (NEVER through table!)
    case "meeting_1":
      return [
        [-0.3, -8.8],
        [-0.3, -6.0],
        [3.6, -5.0],
        [3.6, -3.5],
      ];
    case "meeting_2":
      return [
        [-0.3, -10.8],
        [-0.3, -6.0],
        [3.6, -5.0],
        [3.6, -3.5],
      ];
    case "meeting_3":
      return [
        [7.5, -10.8],
        [7.5, -6.0],
        [3.6, -5.0],
        [3.6, -3.5],
      ];
    case "meeting_4":
      return [
        [7.5, -8.8],
        [7.5, -6.0],
        [3.6, -5.0],
        [3.6, -3.5],
      ];
    case "meeting_5":
      return [
        [2.1, -6.0],
        [3.6, -5.0],
        [3.6, -3.5],
      ];
    case "meeting_6":
      return [
        [5.1, -6.0],
        [3.6, -5.0],
        [3.6, -3.5],
      ];
    case "meeting_7":
      return [
        [3.6, -6.0],
        [3.6, -5.0],
        [3.6, -3.5],
      ];
    // R&D Engineering Lab (Palermo + CLAUDE-CODE + CLAUDE-SEC)
    case "rd_lab":
    case "rd_sub_1":
    case "rd_sub_2":
      return [
        [7.8, 9.75],
        [7.8, 8.0],
        [6.2, 7.2],
        [6.2, 6.2],
        [-0.5, 6.2],
        [-0.5, -3.5],
      ];
    // 3D Animation Dept (CLAUDE-3D + SCRIPT-3D): walk north through doorway (13.8, 7.2) -> south hall z = 6.2 -> vertical hall x = -0.5
    case "claude_3d_desk":
    case "script_3d_desk":
      return [
        [13.8, 10.8],
        [13.8, 7.2],
        [13.8, 6.2],
        [-0.5, 6.2],
        [-0.5, -3.5],
      ];
    // Dedicated Scouting Dept (SIMO): walk around right side of lead desk -> north door (-13.05, -2.0) -> main hall z = -3.5
    case "scout_terminal":
    case "scout_sub_1":
    case "scout_sub_2":
      return [
        [-11.3, 1.5],
        [-11.3, -0.9],
        [-13.05, -2.0],
        [-13.05, -3.5],
      ];
    // Dedicated Editing Dept (SYC): walk around right side of lead desk -> north door (-5.4, -2.0) -> main hall z = -3.5
    case "edit_bay":
    case "edit_sub_1":
    case "edit_sub_2":
      return [
        [-3.7, 1.5],
        [-3.7, -0.9],
        [-5.4, -2.0],
        [-5.4, -3.5],
      ];
    // Dedicated Publishing Dept (PJ): walk around right side of console -> north door (-6.4, 7.2) -> south hall z = 6.2 -> vertical hall x = -0.5
    case "upload_tower":
    case "pub_sub_1":
    case "pub_sub_2":
      return [
        [-4.8, 9.75],
        [-4.8, 8.0],
        [-6.4, 7.2],
        [-6.4, 6.2],
        [-0.5, 6.2],
        [-0.5, -3.5],
      ];
    // Gaming Lounge: clear center aisle z = 1.6 -> vertical hall x = -0.5
    case "arcade_1":
    case "arcade_2":
    case "gaming_couch":
    case "ping_pong":
      return [
        [STATION_COORDS[spot].x, 1.6],
        [-0.5, 1.6],
        [-0.5, -3.5],
      ];
    // Cafeteria: clear counter aisle z = 1.6 -> south corridor -> vertical hall x = -0.5
    case "cafe_counter":
    case "cafe_table_1":
    case "cafe_table_2":
      return [
        [STATION_COORDS[spot].x, 1.6],
        [9.4, 1.6],
        [9.4, 6.2],
        [-0.5, 6.2],
        [-0.5, -3.5],
      ];
    // Restroom: out north doorway (-12.6, 7.2) -> south corridor z = 6.2 -> vertical hall x = -0.5
    case "restroom_sink":
    default:
      return [
        [-12.6, 7.2],
        [-12.6, 6.2],
        [-0.5, 6.2],
        [-0.5, -3.5],
      ];
  }
}

function buildCollisionFreePath(
  fromPos: THREE.Vector3,
  fromSpot: string,
  toSpot: string,
  offsetX = 0,
  offsetZ = 0
): THREE.Vector3[] {
  const target = STATION_COORDS[toSpot] ?? STATION_COORDS.ceo_desk;
  const dest = new THREE.Vector3(target.x + offsetX, 0.2, target.z + offsetZ);
  if (fromSpot === toSpot) {
    return [dest];
  }

  const zA = zoneOf(fromSpot);
  const zB = zoneOf(toSpot);
  const pts: [number, number][] = [];

  if (zA === "gaming" && zB === "cafe") {
    pts.push([fromPos.x, 1.6], [9.4, 1.6], [target.x, 1.6]);
  } else if (zA === "cafe" && zB === "gaming") {
    pts.push([fromPos.x, 1.6], [9.4, 1.6], [target.x, 1.6]);
  } else {
    // Route cleanly through main central hallway (z = -3.5) so NO agent ever clips through separate department walls!
    pts.push(...exitSpotToMainHall(fromSpot));
    const entry = [...exitSpotToMainHall(toSpot)].reverse();
    pts.push(...entry);
  }

  const result: THREE.Vector3[] = [];
  let prev = fromPos;
  for (const [px, pz] of pts) {
    const v = new THREE.Vector3(px, 0.2, pz);
    if (v.distanceTo(prev) > 0.3) {
      result.push(v);
      prev = v;
    }
  }
  if (dest.distanceTo(prev) > 0.15 || result.length === 0) {
    result.push(dest);
  }
  return result;
}

export class CompanyScene {
  private container: HTMLElement;
  private renderer: THREE.WebGLRenderer;
  private scene: THREE.Scene;
  private camera: THREE.OrthographicCamera;
  private controls: OrbitControls;
  private liveBoards: LiveBoards;
  private campusFx: CampusFX;
  private agents = new Map<string, ManagedAgent>();
  private packets: FlyingPacket[] = [];
  private raycaster = new THREE.Raycaster();
  private pointer = new THREE.Vector2();
  private clock = new THREE.Clock();
  private rafId = 0;
  private retroPixelMode = false;
  private selectedId: string | null = null;
  private selectionRing: THREE.Mesh;

  // Live Meeting Room state (NOBODY enters Meeting Room unless meetingActive === true!)
  private meetingActive = false;
  private meetingSpeakerId: string | null = null;
  private meetingSeats: Record<string, string> = {};

  // Smooth camera glide targets
  private camGoalPos: THREE.Vector3 | null = null;
  private camGoalTarget: THREE.Vector3 | null = null;
  private camGoalZoom: number | null = null;
  private pressedKeys = new Set<string>();

  private onSelect: (agentId: string | null) => void;
  private onLabelsUpdate: (labels: ProjectedLabel[]) => void;

  constructor(
    container: HTMLElement,
    onSelect: (agentId: string | null) => void,
    onLabelsUpdate: (labels: ProjectedLabel[]) => void
  ) {
    this.container = container;
    this.onSelect = onSelect;
    this.onLabelsUpdate = onLabelsUpdate;

    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color("#0b101b");

    const w = container.clientWidth || window.innerWidth;
    const h = container.clientHeight || window.innerHeight;
    const aspect = w / h;
    const frustum = 19.2;
    this.camera = new THREE.OrthographicCamera(
      -frustum * aspect,
      frustum * aspect,
      frustum,
      -frustum,
      -140,
      260
    );
    this.camera.position.set(...CAMERA_PRESETS.overview.pos);
    this.camera.zoom = CAMERA_PRESETS.overview.zoom;
    this.camera.updateProjectionMatrix();

    this.renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: "high-performance" });
    this.renderer.setSize(w, h);
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.BasicShadowMap;
    this.renderer.domElement.style.display = "block";
    container.appendChild(this.renderer.domElement);

    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.enableDamping = true;
    this.controls.dampingFactor = 0.08;
    this.controls.enablePan = true;
    this.controls.enableRotate = true;
    this.controls.enableZoom = true;
    this.controls.screenSpacePanning = true;
    this.controls.panSpeed = 1.45;
    this.controls.rotateSpeed = 0.95;
    this.controls.zoomSpeed = 1.45;
    this.controls.target.set(...CAMERA_PRESETS.overview.target);
    this.controls.minZoom = 0.45;
    this.controls.maxZoom = 14.0;
    this.controls.minPolarAngle = 0.06;
    this.controls.maxPolarAngle = Math.PI / 2.02;
    this.controls.addEventListener("start", () => {
      this.cancelCameraGlide();
    });

    // Clean architectural daylight + crisp shadows across entire lot
    const hemi = new THREE.HemisphereLight("#e0f2fe", "#1e1b4b", 1.22);
    this.scene.add(hemi);

    const sun = new THREE.DirectionalLight("#fff7ed", 1.45);
    sun.position.set(22, 34, 20);
    sun.castShadow = true;
    sun.shadow.mapSize.set(2048, 2048);
    sun.shadow.camera.left = -30;
    sun.shadow.camera.right = 30;
    sun.shadow.camera.top = 30;
    sun.shadow.camera.bottom = -30;
    this.scene.add(sun);

    const rim = new THREE.DirectionalLight("#38bdf8", 0.42);
    rim.position.set(-22, 12, -18);
    this.scene.add(rim);

    this.selectionRing = new THREE.Mesh(
      new THREE.RingGeometry(0.52, 0.68, 16),
      new THREE.MeshBasicMaterial({ color: "#facc15", side: THREE.DoubleSide })
    );
    this.selectionRing.rotation.x = -Math.PI / 2;
    this.selectionRing.position.y = 0.24;
    this.selectionRing.visible = false;
    this.scene.add(this.selectionRing);

    this.liveBoards = createLiveBoards();
    this.campusFx = buildVirtualCampus(this.scene, this.liveBoards);

    window.addEventListener("resize", this.handleResize);
    window.addEventListener("keydown", this.handleKeyDown);
    window.addEventListener("keyup", this.handleKeyUp);
    window.addEventListener("blur", this.handleWindowBlur);
    this.renderer.domElement.addEventListener("pointerdown", this.handleClick);
    this.renderer.domElement.addEventListener("dblclick", this.handleDoubleClick);
    this.renderer.domElement.addEventListener("wheel", this.handleWheel, { passive: true });
    this.animate();
  }

  private cancelCameraGlide(): void {
    this.camGoalPos = null;
    this.camGoalTarget = null;
    this.camGoalZoom = null;
  }

  private handleWheel = (): void => {
    this.cancelCameraGlide();
  };

  private isTypingTarget(target: EventTarget | null): boolean {
    if (!(target instanceof HTMLElement)) return false;
    const tag = target.tagName.toLowerCase();
    return tag === "input" || tag === "textarea" || tag === "select" || target.isContentEditable;
  }

  private handleKeyDown = (ev: KeyboardEvent): void => {
    if (this.isTypingTarget(ev.target)) return;
    const k = ev.key.toLowerCase();
    if (
      k === "w" ||
      k === "a" ||
      k === "s" ||
      k === "d" ||
      k === "q" ||
      k === "e" ||
      k === "arrowup" ||
      k === "arrowdown" ||
      k === "arrowleft" ||
      k === "arrowright"
    ) {
      this.cancelCameraGlide();
      this.pressedKeys.add(k);
    } else if (k === "+" || k === "=") {
      this.zoomBy(1.25);
    } else if (k === "-" || k === "_") {
      this.zoomBy(0.8);
    }
  };

  private handleKeyUp = (ev: KeyboardEvent): void => {
    this.pressedKeys.delete(ev.key.toLowerCase());
  };

  private handleWindowBlur = (): void => {
    this.pressedKeys.clear();
  };

  public zoomBy(factor: number): void {
    this.cancelCameraGlide();
    const next = THREE.MathUtils.clamp(
      this.camera.zoom * factor,
      this.controls.minZoom,
      this.controls.maxZoom
    );
    this.camera.zoom = next;
    this.camera.updateProjectionMatrix();
  }

  private handleDoubleClick = (ev: MouseEvent): void => {
    const rect = this.renderer.domElement.getBoundingClientRect();
    this.pointer.x = ((ev.clientX - rect.left) / rect.width) * 2 - 1;
    this.pointer.y = -((ev.clientY - rect.top) / rect.height) * 2 + 1;
    this.raycaster.setFromCamera(this.pointer, this.camera);
    const hits = this.raycaster.intersectObjects(this.scene.children, true);
    const hit = hits.find((h) => h.object !== this.selectionRing && h.object.visible);
    if (!hit) return;
    const delta = hit.point.clone().sub(this.controls.target);
    this.camGoalTarget = hit.point.clone();
    this.camGoalPos = this.camera.position.clone().add(delta);
    const desiredZoom = Math.min(this.controls.maxZoom, Math.max(this.camera.zoom * 1.75, 4.2));
    this.camGoalZoom = desiredZoom;
  };

  public updateLiveBoards(
    snapshot: StudioSnapshot | null,
    agents: AgentRecord[],
    meeting: MeetingState | null,
    wsOnline: boolean
  ): void {
    this.liveBoards.updateFromSnapshot(snapshot, agents, meeting, wsOnline);
  }

  public setRetroPixelMode(enabled: boolean): void {
    this.retroPixelMode = enabled;
    this.renderer.domElement.style.imageRendering = enabled ? "pixelated" : "auto";
    this.handleResize();
  }

  public setSelectedAgent(agentId: string | null): void {
    this.selectedId = agentId;
    if (agentId && this.agents.has(agentId)) {
      const ag = this.agents.get(agentId)!;
      this.camGoalTarget = new THREE.Vector3(ag.pos.x, 1.1, ag.pos.z);
      this.camGoalPos = new THREE.Vector3(ag.pos.x + 11, 14, ag.pos.z + 11);
      this.camGoalZoom = 2.05;
    }
  }

  public setCameraPreset(preset: CameraPreset): void {
    const p = CAMERA_PRESETS[preset];
    this.camGoalPos = new THREE.Vector3(...p.pos);
    this.camGoalTarget = new THREE.Vector3(...p.target);
    this.camGoalZoom = p.zoom;
  }

  public setMeetingState(
    active: boolean,
    speakerId: string | null,
    seatAssignments?: Record<string, string>
  ): void {
    const wasActive = this.meetingActive;
    this.meetingActive = active;
    this.meetingSpeakerId = active ? speakerId : null;
    if (seatAssignments && Object.keys(seatAssignments).length > 0) {
      this.meetingSeats = { ...seatAssignments };
    }

    if (active) {
      this.agents.forEach((ag, id) => {
        const seat = this.meetingSeats[id];
        if (!seat || !STATION_COORDS[seat]) return;
        if (ag.currentSpot !== seat) {
          const coord = STATION_COORDS[seat];
          ag.waypoints = buildCollisionFreePath(ag.pos, ag.currentSpot, seat);
          ag.currentSpot = seat;
          ag.targetFacing = coord.facingY;
          ag.seated = Boolean(coord.seated);
          ag.activity = "meeting";
          ag.idleTimer = 30.0;
        }
      });
    } else if (wasActive) {
      // Meeting ended -> IMMEDIATELY walk everyone back to their own desks!
      this.agents.forEach((ag) => {
        const home = ag.record.home_station || "ceo_desk";
        const coord = STATION_COORDS[home] ?? STATION_COORDS.ceo_desk;
        ag.waypoints = buildCollisionFreePath(ag.pos, ag.currentSpot, home);
        ag.currentSpot = home;
        ag.targetFacing = coord.facingY;
        ag.seated = Boolean(coord.seated);
        ag.activity = "work";
        ag.idleTimer = 28.0 + Math.random() * 25.0;
      });
    }
  }

  public syncAgents(records: AgentRecord[]): void {
    records.forEach((rec, idx) => {
      // NEVER let a non-meeting state place someone in the Meeting Room!
      let workSpot = STATION_COORDS[rec.station]
        ? rec.station
        : STATION_COORDS[rec.home_station]
        ? rec.home_station
        : "ceo_desk";
      if (!this.meetingActive && workSpot.startsWith("meeting_")) {
        workSpot = rec.home_station || "ceo_desk";
      }

      let existing = this.agents.get(rec.agent_id);
      const isWorkingNow = rec.status === "working";

      if (!existing) {
        // Everyone ALWAYS starts seated at their own desk (calm, professional company!)
        const startSpot = rec.home_station && STATION_COORDS[rec.home_station] ? rec.home_station : workSpot;
        const coord = STATION_COORDS[startSpot] ?? STATION_COORDS.ceo_desk;

        const rig = buildVoxelCharacter(rec.avatar_type, rec.accent || "#38bdf8");
        rig.root.position.set(coord.x, coord.seated ? 0.08 : 0.2, coord.z);
        rig.root.rotation.y = coord.facingY;
        rig.root.userData.agentId = rec.agent_id;
        rig.root.traverse((obj) => {
          obj.userData.agentId = rec.agent_id;
        });
        this.scene.add(rig.root);

        existing = {
          record: rec,
          rig,
          pos: new THREE.Vector3(coord.x, 0.2, coord.z),
          waypoints: [],
          targetFacing: coord.facingY,
          isMoving: false,
          currentSpot: startSpot,
          seated: Boolean(coord.seated),
          activity: coord.activity ?? "work",
          // Staggered RARE break timers (24-62s) so agents stay at their desks ~80% of the time!
          idleTimer: 24.0 + idx * 7.5 + Math.random() * 6.0,
          wasWorking: isWorkingNow,
        };
        this.agents.set(rec.agent_id, existing);
      } else {
        const prevStatus = existing.record.status;
        const prevStation = existing.record.station;
        existing.record = rec;

        if (!this.meetingActive && isWorkingNow) {
          // Always return straight to own desk chair to work on computer!
          const homeSpot = rec.home_station && STATION_COORDS[rec.home_station] ? rec.home_station : workSpot;
          if (existing.currentSpot !== homeSpot || !existing.wasWorking) {
            const coord = STATION_COORDS[homeSpot] ?? STATION_COORDS.ceo_desk;
            existing.waypoints = buildCollisionFreePath(existing.pos, existing.currentSpot, homeSpot);
            existing.currentSpot = homeSpot;
            existing.targetFacing = coord.facingY;
            existing.seated = Boolean(coord.seated);
            existing.activity = "work";
            existing.idleTimer = 35.0;
          }
          if (prevStatus !== "working" || prevStation !== rec.station) {
            this.spawnHandoffPacket(rec);
          }
        } else if (this.meetingActive && this.meetingSeats[rec.agent_id]) {
          const seat = this.meetingSeats[rec.agent_id];
          if (existing.currentSpot !== seat && STATION_COORDS[seat]) {
            const coord = STATION_COORDS[seat];
            existing.waypoints = buildCollisionFreePath(existing.pos, existing.currentSpot, seat);
            existing.currentSpot = seat;
            existing.targetFacing = coord.facingY;
            existing.seated = Boolean(coord.seated);
            existing.activity = "meeting";
          }
        } else if (prevStatus === "working" && !isWorkingNow) {
          // Finished working — stay at desk cleanly for a long stretch before any break
          existing.idleTimer = 28.0 + Math.random() * 25.0;
        }
        existing.wasWorking = isWorkingNow;
      }
    });
  }

  public launchDeptPacket(fromDept: string, toDept: string, colorHex?: string): void {
    const deptStation: Record<string, string> = {
      executive: "ceo_desk",
      strategy: "advisor_desk",
      ai_lab: "flow_studio",
      scouting: "scout_terminal",
      editing: "edit_bay",
      publishing: "upload_tower",
      rd: "rd_lab",
      "3d_animation": "claude_3d_desk",
    };
    const deptColor: Record<string, string> = {
      executive: "#e11d48",
      strategy: "#f59e0b",
      ai_lab: "#06b6d4",
      scouting: "#38bdf8",
      editing: "#a855f7",
      publishing: "#10b981",
      rd: "#84cc16",
      "3d_animation": "#f97316",
    };
    const sKey = deptStation[fromDept.toLowerCase()];
    const eKey = deptStation[toDept.toLowerCase()];
    if (!sKey || !eKey || sKey === eKey) return;
    const s = STATION_COORDS[sKey];
    const e = STATION_COORDS[eKey];
    if (!s || !e) return;
    const col = colorHex || deptColor[fromDept.toLowerCase()] || "#22d3ee";
    const mesh = new THREE.Mesh(
      new THREE.BoxGeometry(0.36, 0.36, 0.36),
      new THREE.MeshBasicMaterial({ color: col })
    );
    mesh.position.set(s.x, 1.75, s.z);
    this.scene.add(mesh);
    this.packets.push({
      mesh,
      start: new THREE.Vector3(s.x, 1.75, s.z),
      end: new THREE.Vector3(e.x, 1.75, e.z),
      t: 0,
    });
  }

  private spawnHandoffPacket(rec: AgentRecord): void {
    let r: [string, string, string] | undefined;
    if (rec.agent_id === "content-advisor") {
      r = ["ceo_desk", "advisor_desk", "#e11d48"];
    } else if (rec.agent_id === "strat-trend-worker") {
      r = ["advisor_desk", "strategy_sub_1", "#f59e0b"];
    } else if (rec.agent_id === "strat-ig-worker") {
      r = ["advisor_desk", "strategy_sub_2", "#fbbf24"];
    } else if (rec.agent_id === "shared-flow-agent") {
      r = ["advisor_desk", "flow_studio", "#06b6d4"];
    } else if (rec.agent_id === "systems-engineer") {
      r = ["ceo_desk", "rd_lab", "#84cc16"];
    } else if (rec.agent_id === "claude-3d-director") {
      r = ["ceo_desk", "claude_3d_desk", "#f97316"];
    } else if (rec.agent_id === "scriptwriter-3d") {
      r = ["script_3d_desk", "claude_3d_desk", "#ec4899"];
    } else if (rec.agent_id === "claude-coder") {
      r = ["rd_lab", "rd_sub_1", "#fb923c"];
    } else if (rec.agent_id === "claude-security") {
      r = ["rd_lab", "rd_sub_2", "#ea580c"];
    } else if (rec.role === "scraper" || rec.agent_id.endsWith("-scraper")) {
      r = ["advisor_desk", "scout_terminal", "#f59e0b"];
    } else if (rec.agent_id === "scout-tt-worker") {
      r = ["scout_terminal", "scout_sub_1", "#38bdf8"];
    } else if (rec.agent_id === "scout-dl-worker") {
      r = ["scout_terminal", "scout_sub_2", "#0ea5e9"];
    } else if (rec.role === "editor" || rec.agent_id.endsWith("-editor")) {
      r = ["scout_terminal", "edit_bay", "#a855f7"];
    } else if (rec.agent_id === "edit-render-worker") {
      r = ["edit_bay", "edit_sub_1", "#a855f7"];
    } else if (rec.agent_id === "edit-qc-worker") {
      r = ["edit_bay", "edit_sub_2", "#c084fc"];
    } else if (rec.role === "publisher" || rec.agent_id.endsWith("-publisher")) {
      r = ["edit_bay", "upload_tower", "#10b981"];
    } else if (rec.agent_id === "pub-api-worker") {
      r = ["upload_tower", "pub_sub_1", "#10b981"];
    } else if (rec.agent_id === "pub-stats-worker") {
      r = ["upload_tower", "pub_sub_2", "#34d399"];
    }
    if (!r) return;
    const s = STATION_COORDS[r[0]];
    const e = STATION_COORDS[r[1]];
    if (!s || !e) return;
    const mesh = new THREE.Mesh(
      new THREE.BoxGeometry(0.3, 0.3, 0.3),
      new THREE.MeshBasicMaterial({ color: r[2] })
    );
    mesh.position.set(s.x, 1.6, s.z);
    this.scene.add(mesh);
    this.packets.push({
      mesh,
      start: new THREE.Vector3(s.x, 1.6, s.z),
      end: new THREE.Vector3(e.x, 1.6, e.z),
      t: 0,
    });
  }

  private handleClick = (ev: PointerEvent): void => {
    const rect = this.renderer.domElement.getBoundingClientRect();
    this.pointer.x = ((ev.clientX - rect.left) / rect.width) * 2 - 1;
    this.pointer.y = -((ev.clientY - rect.top) / rect.height) * 2 + 1;
    this.raycaster.setFromCamera(this.pointer, this.camera);
    const roots = Array.from(this.agents.values()).map((a) => a.rig.root);
    const hits = this.raycaster.intersectObjects(roots, true);
    if (hits.length > 0) {
      const aid = hits[0].object.userData.agentId as string | undefined;
      if (aid) {
        this.selectedId = aid;
        this.onSelect(aid);
      }
    }
  };

  private handleResize = (): void => {
    const w = this.container.clientWidth || window.innerWidth;
    const h = this.container.clientHeight || window.innerHeight;
    const aspect = w / h;
    const frustum = 19.2;
    this.camera.left = -frustum * aspect;
    this.camera.right = frustum * aspect;
    this.camera.top = frustum;
    this.camera.bottom = -frustum;
    this.camera.updateProjectionMatrix();

    if (this.retroPixelMode) {
      this.renderer.setPixelRatio(0.42);
    } else {
      this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    }
    this.renderer.setSize(w, h, false);
    this.renderer.domElement.style.width = `${w}px`;
    this.renderer.domElement.style.height = `${h}px`;
  };

  private countAgentsOnBreak(): number {
    let n = 0;
    this.agents.forEach((ag) => {
      if (ag.currentSpot !== ag.record.home_station && !ag.currentSpot.startsWith("meeting_")) {
        n += 1;
      }
    });
    return n;
  }

  private animate = (): void => {
    this.rafId = requestAnimationFrame(this.animate);
    const dt = Math.min(0.05, this.clock.getDelta());
    const t = this.clock.elapsedTime;

    if (this.camGoalPos && this.camGoalTarget && this.camGoalZoom !== null) {
      this.camera.position.lerp(this.camGoalPos, 0.1);
      this.controls.target.lerp(this.camGoalTarget, 0.1);
      this.camera.zoom = THREE.MathUtils.lerp(this.camera.zoom, this.camGoalZoom, 0.1);
      this.camera.updateProjectionMatrix();
      if (
        this.camera.position.distanceTo(this.camGoalPos) < 0.06 &&
        Math.abs(this.camera.zoom - this.camGoalZoom) < 0.03
      ) {
        this.cancelCameraGlide();
      }
    }

    // Smooth WASD / Arrow free-camera panning + Q/E orbit (speed scales smoothly with zoom!)
    if (this.pressedKeys.size > 0) {
      const moveSpeed = (22 / Math.max(0.7, this.camera.zoom)) * dt;
      const forward = new THREE.Vector3();
      this.camera.getWorldDirection(forward);
      forward.y = 0;
      if (forward.lengthSq() > 1e-5) forward.normalize();
      const right = new THREE.Vector3().crossVectors(forward, new THREE.Vector3(0, 1, 0)).normalize();
      const pan = new THREE.Vector3();

      if (this.pressedKeys.has("w") || this.pressedKeys.has("arrowup")) pan.addScaledVector(forward, moveSpeed);
      if (this.pressedKeys.has("s") || this.pressedKeys.has("arrowdown")) pan.addScaledVector(forward, -moveSpeed);
      if (this.pressedKeys.has("d") || this.pressedKeys.has("arrowright")) pan.addScaledVector(right, moveSpeed);
      if (this.pressedKeys.has("a") || this.pressedKeys.has("arrowleft")) pan.addScaledVector(right, -moveSpeed);

      if (pan.lengthSq() > 0) {
        this.camera.position.add(pan);
        this.controls.target.add(pan);
      }

      const rotStep = 1.65 * dt;
      let rotDir = 0;
      if (this.pressedKeys.has("q")) rotDir += 1;
      if (this.pressedKeys.has("e")) rotDir -= 1;
      if (rotDir !== 0) {
        const offset = this.camera.position.clone().sub(this.controls.target);
        offset.applyAxisAngle(new THREE.Vector3(0, 1, 0), rotDir * rotStep);
        this.camera.position.copy(this.controls.target).add(offset);
      }
    }
    this.controls.update();

    // Check if ANY task is actively running anywhere in the company
    let anyTaskRunning = false;
    this.agents.forEach((ag) => {
      if (ag.record.status === "working") anyTaskRunning = true;
    });

    // Animate External Flow Lab orbs
    const flowActive = this.agents.get("shared-flow-agent")?.record.status === "working";
    const orbSpeed = flowActive ? 3.2 : 0.85;
    this.campusFx.omniOrb.rotation.y += dt * orbSpeed;
    this.campusFx.omniOrb.position.y = 1.58 + Math.sin(t * 2.3) * 0.12;
    this.campusFx.bananaOrb.rotation.y -= dt * orbSpeed * 0.85;
    this.campusFx.bananaOrb.position.y = 1.58 + Math.cos(t * 2.0) * 0.12;

    this.campusFx.flowParticles.forEach((pt, idx) => {
      pt.position.y += dt * (flowActive ? 1.4 : 0.3);
      if (pt.position.y > 2.45) pt.position.y = 0.78;
      pt.rotation.y += dt * 1.8;
      pt.scale.setScalar(flowActive ? 1.2 : 0.72 + Math.sin(t * 3 + idx) * 0.12);
    });

    // Live animated Remotion monitors + server LEDs while Denver is editing!
    let denver: ManagedAgent | undefined;
    let helsinki: ManagedAgent | undefined;
    this.agents.forEach((ag, aid) => {
      if (ag.record.role === "editor" || aid.endsWith("-editor")) denver = ag;
      if (ag.record.role === "publisher" || aid.endsWith("-publisher")) helsinki = ag;
    });
    const editorActive = denver?.record.status === "working";
    this.liveBoards.tick(t, Boolean(editorActive), denver?.record.progress ?? 0);

    this.campusFx.serverLights.forEach((led, idx) => {
      const mat = led.material as THREE.MeshStandardMaterial;
      const pulse = Math.sin(t * (editorActive ? 12 : 2.2) + idx * 1.4) > 0;
      mat.emissiveIntensity = pulse ? (editorActive ? 1.8 : 0.7) : 0.15;
    });

    // Pulse Helsinki's 4 upload beams when publishing
    const pubActive = helsinki?.record.status === "working";
    this.campusFx.signalBeams.forEach((beam, idx) => {
      const mat = beam.material as THREE.MeshBasicMaterial;
      mat.opacity = pubActive ? 0.35 + Math.abs(Math.sin(t * 6 + idx)) * 0.45 : 0.12;
      beam.scale.y = pubActive ? 1.0 + Math.sin(t * 5 + idx) * 0.25 : 0.85;
    });

    // Subtle arcade glow flicker
    this.campusFx.arcadeScreens.forEach((scr, idx) => {
      const flicker = 0.97 + Math.sin(t * 6 + idx * 2.1) * 0.03;
      scr.scale.set(flicker, 1, 1);
    });

    // Animate flying handoff data packets
    for (let i = this.packets.length - 1; i >= 0; i--) {
      const p = this.packets[i];
      p.t += dt * 1.2;
      if (p.t >= 1) {
        this.scene.remove(p.mesh);
        this.packets.splice(i, 1);
      } else {
        p.mesh.position.lerpVectors(p.start, p.end, p.t);
        p.mesh.position.y += Math.sin(p.t * Math.PI) * 1.7;
        p.mesh.rotation.x += dt * 4;
        p.mesh.rotation.y += dt * 4;
      }
    }

    // Animate every articulated voxel character
    const labels: ProjectedLabel[] = [];
    const w = this.container.clientWidth || window.innerWidth;
    const h = this.container.clientHeight || window.innerHeight;
    const tmpVec = new THREE.Vector3();

    this.agents.forEach((ag) => {
      const { rig, record } = ag;
      const isPaused = record.status === "paused_quota";
      const isWorking = record.status === "working";
      const isAlert =
        Boolean(record.needs_human) || record.status === "blocked" || record.status === "error";

      // Advance cleanly along collision-free corridor waypoints
      const nextWp = ag.waypoints[0];
      if (nextWp && !isPaused) {
        const dist = ag.pos.distanceTo(nextWp);
        const speed = this.meetingActive ? 4.8 : isWorking ? 5.6 : 2.8;
        if (dist <= 0.12) {
          ag.pos.copy(nextWp);
          ag.waypoints.shift();
          ag.isMoving = ag.waypoints.length > 0;
        } else {
          ag.isMoving = true;
          const step = Math.min(dist, dt * speed);
          const dir = new THREE.Vector3().subVectors(nextWp, ag.pos).normalize();
          ag.pos.addScaledVector(dir, step);
          rig.root.position.set(ag.pos.x, 0.2 + Math.abs(Math.sin(t * 11)) * 0.07, ag.pos.z);

          const walkYaw = Math.atan2(dir.x, dir.z);
          let diff = walkYaw - rig.root.rotation.y;
          while (diff > Math.PI) diff -= Math.PI * 2;
          while (diff < -Math.PI) diff += Math.PI * 2;
          rig.root.rotation.y += diff * 0.22;

          const swing = Math.sin(t * (isWorking ? 14 : 10)) * 0.6;
          rig.leftLeg.rotation.x = swing;
          rig.rightLeg.rotation.x = -swing;
          rig.leftArm.rotation.x = -swing * 0.65;
          rig.rightArm.rotation.x = swing * 0.65;
          rig.head.rotation.x = 0;
          rig.head.rotation.y = Math.sin(t * 3) * 0.08;
          rig.dataCube.visible = isWorking && !this.meetingActive;
          rig.coffeeCup.visible = false;
        }
      } else {
        ag.isMoving = false;
      }

      if (!ag.isMoving) {
        rig.dataCube.visible = false;
        let diff = ag.targetFacing - rig.root.rotation.y;
        while (diff > Math.PI) diff -= Math.PI * 2;
        while (diff < -Math.PI) diff += Math.PI * 2;
        rig.root.rotation.y += diff * 0.14;
        rig.head.rotation.x = 0;

        // Seated posture on office/conference chairs vs standing posture!
        const seatY = ag.seated ? 0.08 : 0.2;
        const legPitch = ag.seated ? -1.22 : 0;

        if (this.meetingActive && ag.currentSpot.startsWith("meeting_")) {
          rig.coffeeCup.visible = false;
          rig.leftLeg.rotation.x = -1.22;
          rig.rightLeg.rotation.x = -1.22;
          const isSpeaker = this.meetingSpeakerId === record.agent_id;
          const seed = ag.pos.x * 0.7 + ag.pos.z * 0.5;
          if (isSpeaker) {
            rig.root.position.set(ag.pos.x, 0.12 + Math.abs(Math.sin(t * 5.0)) * 0.03, ag.pos.z);
            rig.rightArm.rotation.x = -0.85 + Math.sin(t * 7.2) * 0.32;
            rig.leftArm.rotation.x = -0.6 + Math.cos(t * 6.2) * 0.24;
            rig.head.rotation.y = Math.sin(t * 2.6) * 0.3;
            rig.head.rotation.x = Math.sin(t * 5.2) * 0.1;
          } else {
            rig.root.position.set(ag.pos.x, 0.08, ag.pos.z);
            rig.leftArm.rotation.x = -0.35;
            rig.rightArm.rotation.x = -0.35;
            let lookYaw = Math.sin(t * 1.0 + seed) * 0.15;
            if (this.meetingSpeakerId && this.agents.has(this.meetingSpeakerId)) {
              const sp = this.agents.get(this.meetingSpeakerId)!;
              let rel = Math.atan2(sp.pos.x - ag.pos.x, sp.pos.z - ag.pos.z) - rig.root.rotation.y;
              while (rel > Math.PI) rel -= Math.PI * 2;
              while (rel < -Math.PI) rel += Math.PI * 2;
              lookYaw = THREE.MathUtils.clamp(rel, -0.65, 0.65);
            }
            rig.head.rotation.y = THREE.MathUtils.lerp(rig.head.rotation.y, lookYaw, 0.12);
            rig.head.rotation.x = Math.sin(t * 2.4 + seed) * 0.08;
          }
        } else if (isPaused) {
          rig.coffeeCup.visible = false;
          rig.root.position.set(ag.pos.x, seatY, ag.pos.z);
          rig.leftLeg.rotation.x = legPitch;
          rig.rightLeg.rotation.x = legPitch;
          rig.leftArm.rotation.x = -0.3;
          rig.rightArm.rotation.x = -0.3;
          rig.head.rotation.y = Math.sin(t * 0.6) * 0.08;
        } else if (isWorking) {
          // ACTUALLY SITTING AT THEIR DESK TYPING & EDITING ON THEIR COMPUTER!
          rig.coffeeCup.visible = false;
          rig.root.position.set(ag.pos.x, 0.08, ag.pos.z);
          rig.leftLeg.rotation.x = -1.22;
          rig.rightLeg.rotation.x = -1.22;
          rig.leftArm.rotation.x = -1.05 + Math.sin(t * 15) * 0.14;
          rig.rightArm.rotation.x = -1.05 + Math.cos(t * 15) * 0.14;
          rig.head.rotation.y = Math.sin(t * 2.8) * 0.18;
          rig.head.rotation.x = 0.08;
        } else {
          // RARE, REALISTIC IDLE BREAKS ONLY (Leads only — sub-agents stay stationed in their department!)
          if (!isAlert && !anyTaskRunning && !record.is_subagent) {
            ag.idleTimer -= dt;
            if (ag.idleTimer <= 0) {
              const home = ag.record.home_station || "ceo_desk";
              if (ag.currentSpot !== home) {
                // Break over -> return straight to own desk chair!
                const coord = STATION_COORDS[home] ?? STATION_COORDS.ceo_desk;
                ag.waypoints = buildCollisionFreePath(ag.pos, ag.currentSpot, home);
                ag.currentSpot = home;
                ag.targetFacing = coord.facingY;
                ag.seated = Boolean(coord.seated);
                ag.activity = "work";
                ag.idleTimer = 32.0 + Math.random() * 28.0;
              } else if (this.countAgentsOnBreak() < 1 && Math.random() < 0.45) {
                // Only 1 agent takes a short break at a time (Cafeteria, Gaming Lounge, or Restroom — NEVER Meeting Room!)
                const spot = IDLE_BREAK_SPOTS[Math.floor(Math.random() * IDLE_BREAK_SPOTS.length)];
                const coord = STATION_COORDS[spot];
                if (coord) {
                  ag.waypoints = buildCollisionFreePath(ag.pos, ag.currentSpot, spot);
                  ag.currentSpot = spot;
                  ag.targetFacing = coord.facingY;
                  ag.seated = Boolean(coord.seated);
                  ag.activity = coord.activity ?? "coffee";
                  ag.idleTimer = 12.0 + Math.random() * 6.0;
                }
              } else {
                // Stay calmly at desk and re-check much later
                ag.idleTimer = 24.0 + Math.random() * 20.0;
              }
            }
          }

          const seed = ag.pos.x * 0.7 + ag.pos.z * 0.5;
          rig.root.position.set(ag.pos.x, seatY, ag.pos.z);
          rig.leftLeg.rotation.x = legPitch;
          rig.rightLeg.rotation.x = legPitch;

          if (ag.activity === "coffee") {
            rig.coffeeCup.visible = true;
            const sip = Math.max(0, Math.sin(t * 1.4 + seed));
            rig.leftArm.rotation.x = -0.95 - sip * 0.4;
            rig.rightArm.rotation.x = Math.sin(t * 1.4 + seed) * 0.1;
            rig.head.rotation.y = Math.sin(t * 1.0 + seed) * 0.22;
          } else if (ag.activity === "arcade") {
            rig.coffeeCup.visible = false;
            rig.leftArm.rotation.x = -0.9 + Math.sin(t * 11 + seed) * 0.2;
            rig.rightArm.rotation.x = -0.9 + Math.cos(t * 11 + seed) * 0.2;
            rig.head.rotation.y = Math.sin(t * 4.0 + seed) * 0.15;
          } else if (ag.activity === "couch") {
            rig.coffeeCup.visible = false;
            rig.leftArm.rotation.x = -0.25;
            rig.rightArm.rotation.x = -0.25;
            rig.head.rotation.y = Math.sin(t * 1.1 + seed) * 0.18;
          } else if (ag.activity === "restroom") {
            rig.coffeeCup.visible = false;
            rig.leftArm.rotation.x = -0.78 + Math.sin(t * 6) * 0.08;
            rig.rightArm.rotation.x = -0.78 - Math.sin(t * 6) * 0.08;
            rig.head.rotation.y = Math.sin(t * 1.2) * 0.1;
          } else {
            // Seated calmly at their desk: gentle idle posture + occasional brief mouse/keyboard check or Professor glasses push-up!
            rig.coffeeCup.visible = false;
            const briefType = Math.sin(t * 0.45 + seed) > 0.75;
            if (briefType) {
              rig.leftArm.rotation.x = -0.92 + Math.sin(t * 9) * 0.07;
              rig.rightArm.rotation.x = -0.92 + Math.cos(t * 9) * 0.07;
            } else if (rig.avatarType === "professor" && Math.sin(t * 0.65) > 0.86) {
              rig.leftArm.rotation.x = -0.5;
              rig.rightArm.rotation.x = -1.25;
            } else {
              rig.leftArm.rotation.x = -0.55;
              rig.rightArm.rotation.x = -0.55;
            }
            rig.head.rotation.y = Math.sin(t * 0.8 + seed) * 0.16;
          }
        }
      }

      // Floating status crystal beacon
      const bCol = isAlert ? "#ef4444" : STATUS_COLORS[record.status] ?? record.accent;
      const bMat = rig.beacon.material as THREE.MeshStandardMaterial;
      bMat.color.set(bCol);
      bMat.emissive.set(bCol);
      bMat.emissiveIntensity = isAlert ? 1.5 + Math.sin(t * 12) * 0.8 : isWorking ? 1.2 : 0.35;
      rig.beacon.rotation.y += dt * (isWorking ? 3.5 : 0.9);
      rig.beacon.position.y = 2.3 + Math.sin(t * 2.8 + ag.pos.x) * 0.06;

      if (this.selectedId === record.agent_id) {
        this.selectionRing.visible = true;
        this.selectionRing.position.set(ag.pos.x, 0.24, ag.pos.z);
        this.selectionRing.rotation.z = t * 1.5;
      }

      // Project crisp borderless floating label neatly above character
      const anchorY = ag.seated && !ag.isMoving ? 2.55 : 2.7;
      tmpVec.set(ag.pos.x, anchorY, ag.pos.z).project(this.camera);
      labels.push({
        agent_id: record.agent_id,
        x: (tmpVec.x * 0.5 + 0.5) * w,
        y: (-tmpVec.y * 0.5 + 0.5) * h,
        visible: tmpVec.z < 1,
      });
    });

    if (!this.selectedId) {
      this.selectionRing.visible = false;
    }

    this.onLabelsUpdate(labels);
    this.renderer.render(this.scene, this.camera);
  };

  public dispose(): void {
    cancelAnimationFrame(this.rafId);
    window.removeEventListener("resize", this.handleResize);
    window.removeEventListener("keydown", this.handleKeyDown);
    window.removeEventListener("keyup", this.handleKeyUp);
    window.removeEventListener("blur", this.handleWindowBlur);
    this.renderer.domElement.removeEventListener("pointerdown", this.handleClick);
    this.renderer.domElement.removeEventListener("dblclick", this.handleDoubleClick);
    this.renderer.domElement.removeEventListener("wheel", this.handleWheel);
    this.controls.dispose();
    this.renderer.dispose();
    this.renderer.domElement.remove();
  }
}
