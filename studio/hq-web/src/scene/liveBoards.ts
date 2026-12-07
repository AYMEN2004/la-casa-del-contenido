import * as THREE from "three";
import type { AgentRecord, MeetingState, StudioSnapshot } from "../types";

export interface LiveBoards {
  ceoTex: THREE.CanvasTexture;
  advisorTex: THREE.CanvasTexture;
  meetingTex: THREE.CanvasTexture;
  editorTex: THREE.CanvasTexture;
  updateFromSnapshot: (
    snapshot: StudioSnapshot | null,
    agents: AgentRecord[],
    meeting: MeetingState | null,
    wsOnline: boolean
  ) => void;
  tick: (elapsedSec: number, editorWorking: boolean, editorProgress: number) => void;
}

function makeCanvasTex(w: number, h: number): {
  canvas: HTMLCanvasElement;
  ctx: CanvasRenderingContext2D;
  tex: THREE.CanvasTexture;
} {
  const canvas = document.createElement("canvas");
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext("2d")!;
  ctx.imageSmoothingEnabled = false;
  const tex = new THREE.CanvasTexture(canvas);
  tex.magFilter = THREE.NearestFilter;
  tex.minFilter = THREE.NearestFilter;
  tex.colorSpace = THREE.SRGBColorSpace;
  return { canvas, ctx, tex };
}

function statusDotColor(status: string): string {
  switch (status) {
    case "working":
      return "#22d3ee";
    case "done":
      return "#10b981";
    case "paused_quota":
    case "warning":
      return "#f59e0b";
    case "error":
    case "blocked":
      return "#ef4444";
    default:
      return "#64748b";
  }
}

function trunc(text: string, max: number): string {
  const s = (text || "").replace(/\s+/g, " ").trim();
  return s.length <= max ? s : s.slice(0, max - 1) + "…";
}

export function createLiveBoards(): LiveBoards {
  const ceo = makeCanvasTex(512, 256);
  const advisor = makeCanvasTex(512, 256);
  const meeting = makeCanvasTex(512, 256);
  const editor = makeCanvasTex(256, 144);

  let lastEditorJob = "Standby — Remotion Ready";
  let lastEditorTick = -1;

  // --- 1. THE PROFESSOR'S LIVE COMMAND BOARD (Every agent's online/working status & live task) ---
  const drawCeoBoard = (
    snapshot: StudioSnapshot | null,
    agents: AgentRecord[],
    meetingState: MeetingState | null,
    wsOnline: boolean
  ) => {
    const { ctx, canvas, tex } = ceo;
    ctx.fillStyle = "#0a101d";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    // Outer frame
    ctx.strokeStyle = "#e11d48";
    ctx.lineWidth = 4;
    ctx.strokeRect(3, 3, canvas.width - 6, canvas.height - 6);

    // Header bar
    ctx.fillStyle = "#141d31";
    ctx.fillRect(6, 6, canvas.width - 12, 34);
    ctx.fillStyle = "#f8fafc";
    ctx.font = "bold 15px monospace";
    ctx.fillText("CEO COMMAND BOARD — LIVE AGENT MONITOR", 16, 28);

    // Connection / company state pill
    const pillCol = meetingState?.active
      ? "#06b6d4"
      : wsOnline
      ? "#10b981"
      : "#ef4444";
    const pillTxt = meetingState?.active
      ? "MEETING"
      : snapshot?.pipeline_running
      ? "RUNNING"
      : wsOnline
      ? "ONLINE"
      : "OFFLINE";
    ctx.fillStyle = pillCol;
    ctx.fillRect(canvas.width - 104, 12, 88, 22);
    ctx.fillStyle = "#04070f";
    ctx.font = "bold 12px monospace";
    ctx.fillText(pillTxt, canvas.width - 92, 27);

    // Column headers
    ctx.fillStyle = "#94a3b8";
    ctx.font = "bold 11px monospace";
    ctx.fillText("AGENT", 16, 56);
    ctx.fillText("STATE", 136, 56);
    ctx.fillText("LIVE ACTIVITY", 222, 56);

    ctx.fillStyle = "#1e293b";
    ctx.fillRect(12, 62, canvas.width - 24, 2);

    const list = agents.length > 0 ? agents : [];
    list.slice(0, 7).forEach((ag, idx) => {
      const y = 80 + idx * 23;
      ctx.fillStyle = idx % 2 === 0 ? "#0f172a" : "#111b2e";
      ctx.fillRect(12, y - 14, canvas.width - 24, 20);

      // Online / status dot
      const dotCol = wsOnline ? statusDotColor(ag.status) : "#475569";
      ctx.fillStyle = dotCol;
      ctx.fillRect(18, y - 8, 8, 8);

      // Name
      ctx.fillStyle = ag.accent || "#f8fafc";
      ctx.font = "bold 11px monospace";
      ctx.fillText(trunc(ag.name.toUpperCase(), 13), 32, y);

      // Status text
      ctx.fillStyle = dotCol;
      ctx.font = "bold 10px monospace";
      const stLabel = ag.status === "working" ? "WORKING" : ag.status.toUpperCase();
      ctx.fillText(trunc(stLabel, 10), 136, y);

      // Current task / message
      ctx.fillStyle = "#e2e8f0";
      ctx.font = "10px monospace";
      ctx.fillText(trunc(ag.message || "Standing by", 38), 220, y);

      // Mini progress bar if working
      if (ag.status === "working") {
        ctx.fillStyle = "#1e293b";
        ctx.fillRect(466, y - 8, 30, 7);
        ctx.fillStyle = "#22d3ee";
        ctx.fillRect(466, y - 8, Math.max(4, Math.round(30 * (ag.progress || 0.2))), 7);
      }
    });

    // Footer summary
    const workingCnt = list.filter((a) => a.status === "working").length;
    ctx.fillStyle = "#94a3b8";
    ctx.font = "11px monospace";
    ctx.fillText(
      `ONLINE: ${wsOnline ? list.length : 0}/${list.length}  |  ACTIVE NOW: ${workingCnt}  |  JOBS: ${snapshot?.recent_jobs?.length ?? 0}`,
      16,
      canvas.height - 10
    );

    tex.needsUpdate = true;
  };

  // --- 2. BERLIN'S LIVE ANALYTICS & STATS SCREEN (Actual Studio SQLite metrics!) ---
  const drawAdvisorBoard = (snapshot: StudioSnapshot | null, agents: AgentRecord[]) => {
    const { ctx, canvas, tex } = advisor;
    ctx.fillStyle = "#0e1320";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.strokeStyle = "#f59e0b";
    ctx.lineWidth = 4;
    ctx.strokeRect(3, 3, canvas.width - 6, canvas.height - 6);

    ctx.fillStyle = "#1a1f2e";
    ctx.fillRect(6, 6, canvas.width - 12, 34);
    ctx.fillStyle = "#fbbf24";
    ctx.font = "bold 15px monospace";
    ctx.fillText("BERLIN STRATEGY — LIVE CHANNEL STATS", 16, 28);

    const videosCnt = snapshot?.videos?.length ?? 0;
    const clipsCnt = snapshot?.used_clips_count ?? 0;
    const jobs = snapshot?.recent_jobs ?? [];
    const doneJobs = jobs.filter((j) => j.status === "completed").length;
    const uploads = snapshot?.recent_uploads ?? [];
    const okUploads = uploads.filter((u) => u.status === "ok").length;

    // 4 Real KPI Boxes
    const kpis = [
      { lbl: "SHORTS RENDERED", val: String(videosCnt), col: "#38bdf8" },
      { lbl: "CLIPS TRACKED", val: String(clipsCnt), col: "#10b981" },
      { lbl: "JOBS COMPLETED", val: `${doneJobs}/${jobs.length}`, col: "#f59e0b" },
      { lbl: "DRAFTS STAGED", val: String(okUploads), col: "#a855f7" },
    ];
    kpis.forEach((k, i) => {
      const bx = 14 + i * 122;
      ctx.fillStyle = "#151d30";
      ctx.fillRect(bx, 48, 114, 52);
      ctx.strokeStyle = "#293548";
      ctx.lineWidth = 2;
      ctx.strokeRect(bx, 48, 114, 52);
      ctx.fillStyle = k.col;
      ctx.font = "bold 22px monospace";
      ctx.fillText(k.val, bx + 10, 76);
      ctx.fillStyle = "#94a3b8";
      ctx.font = "bold 9px monospace";
      ctx.fillText(k.lbl, bx + 10, 93);
    });

    // Platform Upload Breakdown Bars (Real data from uploads table!)
    const plats = ["youtube", "tiktok", "instagram", "facebook"];
    const platColors = ["#ef4444", "#06b6d4", "#ec4899", "#3b82f6"];
    const counts = plats.map((p) => uploads.filter((u) => u.platform === p && u.status === "ok").length);
    const maxC = Math.max(1, ...counts);

    ctx.fillStyle = "#94a3b8";
    ctx.font = "bold 11px monospace";
    ctx.fillText("PLATFORM STAGED / PUBLISHED (REAL)", 16, 120);

    plats.forEach((p, i) => {
      const y = 132 + i * 24;
      ctx.fillStyle = "#cbd5e1";
      ctx.font = "bold 11px monospace";
      ctx.fillText(p.toUpperCase().slice(0, 8), 16, y + 11);

      ctx.fillStyle = "#1e293b";
      ctx.fillRect(92, y, 165, 14);
      const fillW = counts[i] > 0 ? Math.max(16, Math.round((counts[i] / maxC) * 165)) : 4;
      ctx.fillStyle = platColors[i];
      ctx.fillRect(92, y, fillW, 14);

      ctx.fillStyle = "#f8fafc";
      ctx.font = "bold 11px monospace";
      ctx.fillText(String(counts[i]), 265, y + 11);
    });

    // Right side: Latest Active / Approved Short & Berlin Status
    ctx.fillStyle = "#151d30";
    ctx.fillRect(294, 114, 204, 126);
    ctx.strokeStyle = "#334155";
    ctx.strokeRect(294, 114, 204, 126);

    ctx.fillStyle = "#fbbf24";
    ctx.font = "bold 11px monospace";
    ctx.fillText("LATEST SHORT", 304, 132);
    const latestJob = jobs[0];
    ctx.fillStyle = "#f8fafc";
    ctx.font = "bold 11px monospace";
    const t1 = latestJob ? latestJob.title : "Ready for next brief";
    ctx.fillText(trunc(t1, 24), 304, 152);
    if (t1.length > 24) {
      ctx.fillText(trunc(t1.slice(24), 24), 304, 168);
    }

    const berlin = agents.find((a) => a.agent_id === "content-advisor");
    ctx.fillStyle = "#94a3b8";
    ctx.font = "10px monospace";
    ctx.fillText(`STATUS: ${(berlin?.status || "idle").toUpperCase()}`, 304, 194);
    ctx.fillStyle = "#67e8f9";
    ctx.fillText(trunc(berlin?.message || "Awaiting orders", 26), 304, 212);
    const primaryCh = snapshot?.channels?.[0];
    ctx.fillStyle = "#94a3b8";
    ctx.fillText(`CHANNEL: ${primaryCh?.handle || "@YourChannel"}`, 304, 230);

    tex.needsUpdate = true;
  };

  // --- 3. MEETING ROOM LIVE CONFERENCE DISPLAY (Live agenda, speaker & real transcript!) ---
  const drawMeetingBoard = (
    snapshot: StudioSnapshot | null,
    meetingState: MeetingState | null
  ) => {
    const { ctx, canvas, tex } = meeting;
    ctx.fillStyle = "#09111f";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    const active = Boolean(meetingState?.active);
    ctx.strokeStyle = active ? "#22d3ee" : "#334155";
    ctx.lineWidth = 4;
    ctx.strokeRect(3, 3, canvas.width - 6, canvas.height - 6);

    ctx.fillStyle = active ? "#0e2942" : "#121c2e";
    ctx.fillRect(6, 6, canvas.width - 12, 34);
    ctx.fillStyle = active ? "#67e8f9" : "#94a3b8";
    ctx.font = "bold 15px monospace";
    ctx.fillText(
      active ? "LIVE MEETING ROOM — IN SESSION" : "CONFERENCE ROOM — STANDBY",
      16,
      28
    );

    if (!active) {
      const lastTopic = meetingState?.approved_title || meetingState?.topic;
      ctx.fillStyle = "#f8fafc";
      ctx.font = "bold 18px monospace";
      ctx.fillText("LA CASA DEL CONTENIDO HQ", 16, 86);
      ctx.fillStyle = "#94a3b8";
      ctx.font = "13px monospace";
      ctx.fillText("Room reserved for CEO / Orchestrator briefings.", 16, 114);
      ctx.fillText("No meeting currently active.", 16, 136);

      if (lastTopic) {
        ctx.fillStyle = "#152238";
        ctx.fillRect(16, 162, canvas.width - 32, 68);
        ctx.fillStyle = "#38bdf8";
        ctx.font = "bold 11px monospace";
        ctx.fillText("LAST APPROVED BRIEF:", 26, 184);
        ctx.fillStyle = "#f8fafc";
        ctx.font = "bold 14px monospace";
        ctx.fillText(trunc(lastTopic, 44), 26, 208);
      } else {
        const primaryCh = snapshot?.channels?.[0];
        ctx.fillStyle = "#64748b";
        ctx.font = "12px monospace";
        ctx.fillText(
          `Active Channel: ${primaryCh?.display_name || "Channel 01"} (${primaryCh?.handle || "@YourChannel"}) • ${snapshot?.videos?.length ?? 0} Shorts rendered`,
          16,
          196
        );
      }
      tex.needsUpdate = true;
      return;
    }

    // Active meeting: show Topic + Live Speaker + Last 4 Transcript Lines!
    ctx.fillStyle = "#fde047";
    ctx.font = "bold 13px monospace";
    ctx.fillText(`TOPIC: ${trunc(meetingState?.topic || "Strategy Sync", 48)}`, 16, 58);

    ctx.fillStyle = "#1e293b";
    ctx.fillRect(14, 66, canvas.width - 28, 2);

    const turns = (meetingState?.turns ?? []).slice(-4);
    if (turns.length === 0) {
      ctx.fillStyle = "#94a3b8";
      ctx.font = "13px monospace";
      ctx.fillText("Crew assembling around the conference table...", 16, 110);
    } else {
      turns.forEach((tr, i) => {
        const y = 90 + i * 40;
        const isLast = i === turns.length - 1;
        ctx.fillStyle = isLast ? "#142640" : "#0e1726";
        ctx.fillRect(14, y - 16, canvas.width - 28, 34);
        ctx.fillStyle = tr.speaker_accent || "#38bdf8";
        ctx.fillRect(14, y - 16, 4, 34);

        ctx.font = "bold 11px monospace";
        ctx.fillText(tr.speaker_name.toUpperCase(), 24, y - 3);
        ctx.fillStyle = isLast ? "#ffffff" : "#cbd5e1";
        ctx.font = "11px monospace";
        ctx.fillText(trunc(tr.text, 56), 24, y + 12);
      });
    }

    tex.needsUpdate = true;
  };

  // --- 4. DENVER'S LIVE REMOTION EDITING MONITOR (Animated playhead & live render bar!) ---
  const drawEditorScreen = (elapsedSec: number, working: boolean, progress: number) => {
    const { ctx, canvas, tex } = editor;
    ctx.fillStyle = "#0c0a1d";
    ctx.fillRect(0, 0, canvas.width, canvas.height);

    // Top bar
    ctx.fillStyle = "#1e1b4b";
    ctx.fillRect(0, 0, canvas.width, 20);
    ctx.fillStyle = working ? "#22d3ee" : "#a855f7";
    ctx.font = "bold 10px monospace";
    ctx.fillText(working ? "REMOTION • EDITING LIVE" : "REMOTION • STANDBY", 8, 13);

    // Left 9:16 preview pane
    ctx.fillStyle = "#000000";
    ctx.fillRect(8, 26, 48, 72);
    ctx.strokeStyle = working ? "#22d3ee" : "#4c1d95";
    ctx.lineWidth = 2;
    ctx.strokeRect(8, 26, 48, 72);
    // Tiny solid black header + video frame indicator inside preview
    ctx.fillStyle = working ? "#f43f5e" : "#334155";
    ctx.fillRect(12, 31, 40, 5);
    ctx.fillStyle = working ? "#38bdf8" : "#1e293b";
    ctx.fillRect(10, 42, 44, 52);

    // Right 5-clip timeline tracks
    const trackCols = ["#f59e0b", "#38bdf8", "#a855f7", "#10b981", "#e11d48"];
    for (let i = 0; i < 5; i++) {
      const tx = 66 + i * 35;
      ctx.fillStyle = trackCols[i];
      ctx.fillRect(tx, 34, 31, 18);
      ctx.fillStyle = "#22c55e";
      ctx.fillRect(tx, 58, 31, 12);
      ctx.fillStyle = "#38bdf8";
      ctx.fillRect(tx, 76, 31, 10);
    }

    // Animated scrubbing playhead when Denver is editing!
    const playPct = working ? (elapsedSec * 0.45) % 1.0 : 0.2;
    const playX = 66 + Math.round(playPct * 172);
    ctx.fillStyle = "#facc15";
    ctx.fillRect(playX, 28, 3, 66);

    // Bottom status + progress bar
    ctx.fillStyle = "#94a3b8";
    ctx.font = "9px monospace";
    ctx.fillText(trunc(lastEditorJob, 30), 8, 114);
    ctx.fillStyle = "#1e293b";
    ctx.fillRect(8, 122, 240, 12);
    ctx.fillStyle = working ? "#22d3ee" : "#a855f7";
    const pct = working ? Math.max(0.12, progress || ((elapsedSec * 0.2) % 1)) : 1.0;
    ctx.fillRect(8, 122, Math.round(240 * pct), 12);

    tex.needsUpdate = true;
  };

  // Draw clean initial frames immediately
  drawCeoBoard(null, [], null, true);
  drawAdvisorBoard(null, []);
  drawMeetingBoard(null, null);
  drawEditorScreen(0, false, 0);

  return {
    ceoTex: ceo.tex,
    advisorTex: advisor.tex,
    meetingTex: meeting.tex,
    editorTex: editor.tex,
    updateFromSnapshot(snapshot, agents, meetingState, wsOnline) {
      const denver = agents.find((a) => a.role === "editor" || a.agent_id.endsWith("-editor"));
      if (denver?.message) lastEditorJob = denver.message;
      drawCeoBoard(snapshot, agents, meetingState, wsOnline);
      drawAdvisorBoard(snapshot, agents);
      drawMeetingBoard(snapshot, meetingState);
      drawEditorScreen(0, denver?.status === "working", denver?.progress ?? 0);
    },
    tick(elapsedSec, editorWorking, editorProgress) {
      if (!editorWorking) return;
      // Redraw Denver's animated editing timeline ~8 fps only while actively editing (super lightweight!)
      if (elapsedSec - lastEditorTick >= 0.12) {
        lastEditorTick = elapsedSec;
        drawEditorScreen(elapsedSec, true, editorProgress);
      }
    },
  };
}
