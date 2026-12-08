import React, { useEffect, useMemo, useRef, useState } from "react";
import { CompanyScene } from "./scene/CompanyScene";
import type {
  AgentRecord,
  CameraPreset,
  DirectChatState,
  LiveEvent,
  MeetingState,
  ProjectedLabel,
  RdStore,
  SchedulerMode,
  SchedulerSnapshot,
  StudioSnapshot,
} from "./types";

const API_BASE = "";

export const App: React.FC = () => {
  const mountRef = useRef<HTMLDivElement | null>(null);
  const sceneRef = useRef<CompanyScene | null>(null);
  const transcriptEndRef = useRef<HTMLDivElement | null>(null);

  const [wsState, setWsState] = useState<"connecting" | "live" | "offline">("connecting");
  const [snapshot, setSnapshot] = useState<StudioSnapshot | null>(null);
  const [agents, setAgents] = useState<AgentRecord[]>([]);
  const [events, setEvents] = useState<LiveEvent[]>([]);
  const [labels, setLabels] = useState<ProjectedLabel[]>([]);
  const [meeting, setMeeting] = useState<MeetingState | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<"cmd" | "meet" | "rd" | "skills" | "feed" | "videos">("cmd");
  const [camPreset, setCamPreset] = useState<CameraPreset>("overview");
  const [retroPixel, setRetroPixel] = useState(false);
  const [panelOpen, setPanelOpen] = useState(true);
  const [chatOpen, setChatOpen] = useState(true);

  // CEO Dispatch & Meeting Controls (AUTOMATIC untouched + MANUAL mode added!)
  const [dispatchMode, setDispatchMode] = useState<"auto" | "manual">("auto");
  const [customDirection, setCustomDirection] = useState("");
  const [customHookPath, setCustomHookPath] = useState("");
  const [withMeeting, setWithMeeting] = useState(false);

  // Manual Production State (Channel, Title, Hook, 5 Clip Links, Look/Style)
  const [manualChannel, setManualChannel] = useState("");
  const [manualTitle, setManualTitle] = useState("");
  const [manualHook, setManualHook] = useState("");
  const [manualClips, setManualClips] = useState<string[]>(["", "", "", "", ""]);
  const [manualColor, setManualColor] = useState("#00E5FF");
  const [manualStyle, setManualStyle] = useState("");
  const [manualEngBait, setManualEngBait] = useState(true);

  const [busyCmd, setBusyCmd] = useState(false);
  const [cmdToast, setCmdToast] = useState<string | null>(null);
  const [selectedVideoUrl, setSelectedVideoUrl] = useState<string | null>(null);

  // Daily Automation Scheduler state (switchable live between Manual / Semi Daily / Safe Drafts Daily!)
  const [schedSnap, setSchedSnap] = useState<SchedulerSnapshot | null>(null);
  const [schedTime, setSchedTime] = useState("09:00");
  const [schedMeeting, setSchedMeeting] = useState(true);
  const [schedBusy, setSchedBusy] = useState(false);
  const [schedToast, setSchedToast] = useState<string | null>(null);

  // Direct Per-Agent Private Chat state (100% isolated per agent!)
  const [chatAgentId, setChatAgentId] = useState<string>("content-advisor");
  const [chatState, setChatState] = useState<DirectChatState | null>(null);
  const [chatInput, setChatInput] = useState("");
  const [chatBusy, setChatBusy] = useState(false);
  const [chatError, setChatError] = useState<string | null>(null);
  const chatEndRef = useRef<HTMLDivElement | null>(null);

  // Palermo (Systems Engineer / Harness² R&D) interactive state
  const [rdStore, setRdStore] = useState<RdStore | null>(null);
  const [rdFocus, setRdFocus] = useState("");
  const [rdCustomTitle, setRdCustomTitle] = useState("");
  const [rdCustomGoal, setRdCustomGoal] = useState("");
  const [rdBusy, setRdBusy] = useState(false);
  const [rdToast, setRdToast] = useState<string | null>(null);

  // Tokyo (Skill Scout) interactive panel state
  const [tokyoNeed, setTokyoNeed] = useState("");
  const [tokyoBusy, setTokyoBusy] = useState(false);
  const [tokyoToast, setTokyoToast] = useState<string | null>(null);
  const [installedSkills, setInstalledSkills] = useState<Array<{ name: string; folder: string; description: string }>>([]);
  const [tokyoResult, setTokyoResult] = useState<{
    need?: string;
    verdict?: string;
    best_pick?: string;
    candidates_scanned?: number;
    already_installed_matches?: Array<{ name: string; why: string }>;
    recommended_skills?: Array<{
      package: string;
      installs: string;
      url: string;
      install_cmd: string;
      why_it_fits_our_project: string;
      risks_or_caveats: string;
    }>;
  } | null>(null);

  // Mount Three.js 3D Pixel-Art Campus
  useEffect(() => {
    if (!mountRef.current) return;
    const world = new CompanyScene(
      mountRef.current,
      (aid) => {
        setSelectedId(aid);
        if (aid) {
          setChatAgentId(aid);
          setPanelOpen(true);
        }
      },
      (proj) => setLabels(proj)
    );
    sceneRef.current = world;
    return () => {
      world.dispose();
      sceneRef.current = null;
    };
  }, []);

  // Push live agent state updates to the 3D scene
  useEffect(() => {
    if (sceneRef.current && agents.length > 0) {
      sceneRef.current.syncAgents(agents);
    }
  }, [agents]);

  // Push live Meeting Room choreography to the 3D scene
  useEffect(() => {
    if (!sceneRef.current || !meeting) return;
    sceneRef.current.setMeetingState(
      Boolean(meeting.active),
      meeting.active_speaker_id ?? null,
      meeting.seat_assignments
    );
  }, [meeting]);

  // Redraw ALL 4 live 3D displays (Professor Command Board, Berlin Live Stats, Meeting Screen, Denver Remotion)
  useEffect(() => {
    if (!sceneRef.current) return;
    sceneRef.current.updateLiveBoards(snapshot, agents, meeting, wsState === "live");
  }, [snapshot, agents, meeting, wsState]);

  useEffect(() => {
    sceneRef.current?.setRetroPixelMode(retroPixel);
  }, [retroPixel]);

  // Auto-scroll live meeting transcript as new turns arrive
  useEffect(() => {
    if (activeTab === "meet" && transcriptEndRef.current) {
      transcriptEndRef.current.scrollIntoView({ behavior: "smooth" });
    }
  }, [meeting?.turns?.length, activeTab]);

  // Connect live WebSocket + initial REST snapshot
  useEffect(() => {
    let ws: WebSocket | null = null;
    let reconnectTimer: number | null = null;
    let closed = false;

    const applySnapshot = (data: StudioSnapshot) => {
      setSnapshot(data);
      setAgents(data.agents || []);
      setEvents([...(data.recent_events || [])].reverse());
      if (data.meeting) {
        setMeeting(data.meeting);
      }
      if (data.scheduler) {
        setSchedSnap(data.scheduler);
        setSchedTime(data.scheduler.config.run_time || "09:00");
        setSchedMeeting(Boolean(data.scheduler.config.with_meeting));
      }
      if (data.videos && data.videos.length > 0) {
        setSelectedVideoUrl((prev) => prev ?? data.videos[0].url);
      }
    };

    const loadInitial = async () => {
      try {
        const res = await fetch(`${API_BASE}/api/snapshot`);
        if (res.ok) applySnapshot(await res.json());
      } catch {
        // WebSocket reconnect will handle retry
      }
    };

    const connectWs = () => {
      if (closed) return;
      const proto = window.location.protocol === "https:" ? "wss" : "ws";
      const wsUrl = `${proto}://${window.location.host}/ws`;
      ws = new WebSocket(wsUrl);

      ws.onopen = () => setWsState("live");
      ws.onmessage = (msg) => {
        try {
          const data = JSON.parse(msg.data);
          if (data.type === "snapshot") {
            applySnapshot(data as StudioSnapshot);
          } else if (data.type === "meeting" && data.meeting) {
            const mtg = data.meeting as MeetingState;
            setMeeting(mtg);
            if (data.event_type === "meeting_started") {
              setCamPreset("meeting");
              setSelectedId(null);
              sceneRef.current?.setSelectedAgent(null);
              sceneRef.current?.setCameraPreset("meeting");
              setActiveTab("meet");
            } else if (data.event_type === "meeting_ended" && data.payload?.auto_produce) {
              setCamPreset("overview");
              sceneRef.current?.setCameraPreset("overview");
            }
          } else if (data.type === "event" && data.event) {
            const ev = data.event as LiveEvent;
            setEvents((prev) => [ev, ...prev].slice(0, 80));
            setAgents((prev) =>
              prev.map((a) =>
                a.agent_id === ev.agent_id
                  ? {
                      ...a,
                      station: ev.station || a.station,
                      status: ev.status || a.status,
                      progress: typeof ev.progress === "number" ? ev.progress : a.progress,
                      message: ev.message || a.message,
                      needs_human: Boolean(ev.needs_human),
                      updated_at: ev.ts || a.updated_at,
                    }
                  : a
              )
            );
          } else if (data.type === "pipeline_started") {
            setSnapshot((prev) => (prev ? { ...prev, pipeline_running: true } : prev));
          }
        } catch {
          // ignore malformed frame
        }
      };
      ws.onclose = () => {
        setWsState("offline");
        if (!closed) {
          reconnectTimer = window.setTimeout(connectWs, 2500);
        }
      };
      ws.onerror = () => ws?.close();
    };

    loadInitial();
    connectWs();

    return () => {
      closed = true;
      if (reconnectTimer) clearTimeout(reconnectTimer);
      ws?.close();
    };
  }, []);

  const selectedAgent = useMemo(
    () => agents.find((a) => a.agent_id === selectedId) ?? agents[0] ?? null,
    [agents, selectedId]
  );

  const pausedJob = useMemo(
    () => snapshot?.recent_jobs?.find((j) => j.status === "paused_quota") ?? null,
    [snapshot]
  );

  const humanAlertAgent = useMemo(
    () => agents.find((a) => Boolean(a.needs_human) || a.status === "blocked") ?? null,
    [agents]
  );

  const anyQuotaPaused = useMemo(
    () => Boolean(pausedJob) || agents.some((a) => a.status === "paused_quota"),
    [pausedJob, agents]
  );

  const labelMap = useMemo(() => {
    const m = new Map<string, ProjectedLabel>();
    labels.forEach((l) => m.set(l.agent_id, l));
    return m;
  }, [labels]);

  const selectAndFocus = (agentId: string) => {
    setSelectedId(agentId);
    setChatAgentId(agentId);
    sceneRef.current?.setSelectedAgent(agentId);
  };

  const openDirectChat = (agentId: string) => {
    setSelectedId(agentId);
    setChatAgentId(agentId);
    setChatOpen(true);
    sceneRef.current?.setSelectedAgent(agentId);
  };

  const loadPrivateChat = async (agentId: string) => {
    if (!agentId) return;
    setChatError(null);
    try {
      const res = await fetch(`${API_BASE}/api/agents/${encodeURIComponent(agentId)}/chat`);
      const data = await res.json();
      if (res.ok && data.ok) {
        setChatState(data);
      } else {
        setChatError(data.error || "Could not load private chat");
      }
    } catch (err) {
      setChatError(String(err));
    }
  };

  useEffect(() => {
    if (chatOpen && chatAgentId) {
      loadPrivateChat(chatAgentId);
    }
  }, [chatOpen, chatAgentId]);

  useEffect(() => {
    if (chatOpen) {
      chatEndRef.current?.scrollIntoView({ behavior: "smooth" });
    }
  }, [chatOpen, chatState?.messages?.length, chatBusy]);

  const sendDirectChatMessage = async () => {
    const clean = chatInput.trim();
    if (!clean || chatBusy || !chatAgentId) return;
    setChatBusy(true);
    setChatError(null);
    const optimisticMsg = {
      id: `opt-${Date.now()}`,
      sender: "owner" as const,
      text: clean,
      ts: new Date().toISOString(),
    };
    setChatInput("");
    setChatState((prev) =>
      prev
        ? { ...prev, messages: [...prev.messages, optimisticMsg] }
        : {
            agent_key: chatAgentId,
            agent_name: agents.find((a) => a.agent_id === chatAgentId)?.name || chatAgentId,
            messages: [optimisticMsg],
            directives_count: 0,
            session_active: true,
            session_turns: 0,
          }
    );
    try {
      const res = await fetch(`${API_BASE}/api/agents/${encodeURIComponent(chatAgentId)}/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: clean }),
      });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        setChatError(data.error || "Agent did not reply");
        await loadPrivateChat(chatAgentId);
      } else {
        setChatState(data);
      }
    } catch (err) {
      setChatError(String(err));
    } finally {
      setChatBusy(false);
    }
  };

  const clearDirectChat = async (clearDirectives = false) => {
    if (!chatAgentId || chatBusy) return;
    setChatError(null);
    try {
      const res = await fetch(`${API_BASE}/api/agents/${encodeURIComponent(chatAgentId)}/chat/clear`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ clear_directives: clearDirectives }),
      });
      const data = await res.json();
      if (res.ok && data.ok) {
        setChatState(data);
      }
    } catch (err) {
      setChatError(String(err));
    }
  };

  const activeChatAgent = useMemo(
    () => agents.find((a) => a.agent_id === chatAgentId) ?? agents[0] ?? null,
    [agents, chatAgentId]
  );

  const applyCamera = (preset: CameraPreset) => {
    setCamPreset(preset);
    setSelectedId(null);
    sceneRef.current?.setSelectedAgent(null);
    sceneRef.current?.setCameraPreset(preset);
  };

  const primaryChannel = snapshot?.channels?.[0];
  const primarySlug = primaryChannel?.slug || "channel1";

  const triggerMeeting = async (opts: { auto_produce: boolean; dry_run?: boolean }) => {
    setBusyCmd(true);
    setCmdToast(null);
    try {
      const res = await fetch(`${API_BASE}/api/meeting/start`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          channel: primarySlug,
          agenda: customDirection.trim() || null,
          use_flow: false,
          auto_produce: opts.auto_produce,
          dry_run: Boolean(opts.dry_run),
          pace_sec: 3.2,
        }),
      });
      const json = await res.json();
      if (!res.ok) {
        setCmdToast(json.error || "Failed to call meeting");
      } else {
        setActiveTab("meet");
        applyCamera("meeting");
        setCmdToast(
          opts.auto_produce
            ? "Crew summoned to Meeting Room -> Production next!"
            : "All 7 agents heading to the Meeting Room..."
        );
      }
    } catch (err) {
      setCmdToast(String(err));
    } finally {
      setBusyCmd(false);
    }
  };

  const triggerCeoRun = async (opts: { skip_publish?: boolean }) => {
    setBusyCmd(true);
    setCmdToast(null);
    try {
      const res = await fetch(`${API_BASE}/api/ceo/run`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          channel: primarySlug,
          direction: customDirection.trim() || null,
          custom_hook_path: customHookPath.trim() || null,
          dry_run: false,
          skip_publish: Boolean(opts.skip_publish),
          use_flow: false,
          live: false,
          with_meeting: withMeeting,
          simulate_quota_at: null,
        }),
      });
      const json = await res.json();
      if (!res.ok) {
        setCmdToast(json.error || "Failed to dispatch");
      } else {
        setCmdToast(
          opts.skip_publish
            ? "Professor dispatched Semi Production (render only — no upload)!"
            : "Professor dispatched Full Production (Draft)!"
        );
      }
    } catch (err) {
      setCmdToast(String(err));
    } finally {
      setBusyCmd(false);
    }
  };

  const triggerManualRun = async (opts: { skip_publish: boolean }) => {
    const cleanTitle = manualTitle.trim();
    const cleanHook = manualHook.trim() || null;
    const cleanLinks = manualClips.map((u) => u.trim()).filter(Boolean);
    const needed = cleanHook ? 4 : 5;

    if (!cleanTitle) {
      setCmdToast("Enter a video title first (e.g. Ranking Funniest Cat Fails).");
      return;
    }
    if (cleanLinks.length < needed) {
      setCmdToast(
        cleanHook
          ? `Add ${needed} clip links to go with your Hook (${cleanLinks.length}/${needed}).`
          : `Add ${needed} clip links — or add a Hook + 4 clip links (${cleanLinks.length}/${needed}).`
      );
      return;
    }

    setBusyCmd(true);
    setCmdToast(null);
    try {
      const res = await fetch(`${API_BASE}/api/manual/run`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          channel: manualChannel || primarySlug,
          title: cleanTitle,
          clip_urls: cleanLinks.slice(0, needed),
          hook_source: cleanHook,
          topic_color: manualColor,
          style_notes: manualStyle.trim() || null,
          engagement_bait: manualEngBait,
          skip_publish: opts.skip_publish,
          live: false,
        }),
      });
      const json = await res.json();
      if (!res.ok) {
        setCmdToast(json.error || "Failed to dispatch Manual run");
      } else {
        setCmdToast(
          opts.skip_publish
            ? `Manual Semi started for '${cleanTitle}' (render only)!`
            : `Manual Full Draft started for '${cleanTitle}'!`
        );
      }
    } catch (err) {
      setCmdToast(String(err));
    } finally {
      setBusyCmd(false);
    }
  };

  const loadTokyoSkills = async () => {
    try {
      const res = await fetch(`${API_BASE}/api/tokyo/skills`);
      if (res.ok) {
        const data = await res.json();
        setInstalledSkills(data.installed || []);
        if (data.last_scout) setTokyoResult(data.last_scout);
      }
    } catch {
      // ignore offline
    }
  };

  useEffect(() => {
    if (activeTab === "skills") {
      loadTokyoSkills();
    }
  }, [activeTab]);

  const loadRdProposals = async () => {
    try {
      const res = await fetch(`${API_BASE}/api/rd/proposals`);
      if (res.ok) {
        const data = await res.json();
        if (data.store) setRdStore(data.store);
      }
    } catch {
      /* ignore */
    }
  };

  useEffect(() => {
    if (activeTab === "rd") {
      loadRdProposals();
    }
  }, [activeTab]);

  const triggerRdAudit = async () => {
    setRdBusy(true);
    setRdToast("Palermo is auditing logs & telemetry (Harness² evidence check)...");
    applyCamera("rd");
    try {
      const res = await fetch(`${API_BASE}/api/rd/audit`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ focus: rdFocus.trim() || null }),
      });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        setRdToast(data.error || "R&D audit failed");
      } else {
        if (data.store) setRdStore(data.store);
        setRdToast(
          data.verdict === "KEEP_BASE"
            ? "Verdict: KEEP_BASE — studio healthy, 0 changes recommended."
            : `Verdict: PROPOSE — ${(data.added || []).length} new upgrade proposal(s) ready for approval.`
        );
      }
    } catch (err) {
      setRdToast(String(err));
    } finally {
      setRdBusy(false);
    }
  };

  const submitCustomRdProposal = async () => {
    const title = rdCustomTitle.trim();
    const goal = rdCustomGoal.trim();
    if (!title || !goal) {
      setRdToast("Enter both a short title and what you want Palermo to build.");
      return;
    }
    setRdBusy(true);
    setRdToast(null);
    try {
      const res = await fetch(`${API_BASE}/api/rd/propose`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ title, goal, category: "workflow" }),
      });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        setRdToast(data.error || "Failed to queue proposal");
      } else {
        if (data.store) setRdStore(data.store);
        setRdCustomTitle("");
        setRdCustomGoal("");
        setRdToast(`Queued '${title}' — click APPROVE & PROTOTYPE to build in Git sandbox.`);
      }
    } catch (err) {
      setRdToast(String(err));
    } finally {
      setRdBusy(false);
    }
  };

  const runRdProposalAction = async (
    proposalId: string,
    action: "prototype" | "merge" | "rollback" | "discard",
    busyLabel: string
  ) => {
    setRdBusy(true);
    setRdToast(busyLabel);
    if (action === "prototype") applyCamera("rd");
    try {
      const res = await fetch(`${API_BASE}/api/rd/proposals/${encodeURIComponent(proposalId)}/${action}`, {
        method: "POST",
      });
      const data = await res.json();
      if (data.store) setRdStore(data.store);
      if (!res.ok || !data.ok) {
        setRdToast(data.error || `Action '${action}' failed`);
      } else if (action === "prototype") {
        setRdToast("Sandbox prototype verified! Inspect diff below and click MERGE TO MAIN if you approve.");
      } else if (action === "merge") {
        setRdToast(`Merged (${data.merge_commit}) to main! Refresh HQ if UI changed.`);
      } else if (action === "rollback") {
        setRdToast(`Rolled back commit ${data.reverted} cleanly.`);
      } else {
        setRdToast("Proposal discarded & sandbox cleaned up.");
      }
    } catch (err) {
      setRdToast(String(err));
    } finally {
      setRdBusy(false);
    }
  };

  const triggerTokyoScout = async () => {
    const q = tokyoNeed.trim();
    if (!q) {
      setTokyoToast("Tell Tokyo what skill or capability you need.");
      return;
    }
    setTokyoBusy(true);
    setTokyoToast("Tokyo is searching skills.sh & vetting via Obsidian...");
    applyCamera("tokyo");
    try {
      const res = await fetch(`${API_BASE}/api/tokyo/scout`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ need: q }),
      });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        setTokyoToast(data.error || "Tokyo scout failed");
      } else {
        setTokyoResult(data);
        setTokyoToast(`Tokyo scanned ${data.candidates_scanned ?? 0} skills -> Best pick: ${data.best_pick || "none"}`);
      }
    } catch (err) {
      setTokyoToast(String(err));
    } finally {
      setTokyoBusy(false);
    }
  };

  const triggerTokyoInstall = async (pkg: string) => {
    setTokyoBusy(true);
    setTokyoToast(`Installing approved skill ${pkg}...`);
    try {
      const res = await fetch(`${API_BASE}/api/tokyo/install`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ package: pkg }),
      });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        setTokyoToast(data.error || "Install failed");
      } else {
        setTokyoToast(`Installed ${pkg}!`);
        await loadTokyoSkills();
      }
    } catch (err) {
      setTokyoToast(String(err));
    } finally {
      setTokyoBusy(false);
    }
  };

  const updateScheduler = async (patch: {
    mode?: SchedulerMode;
    run_time?: string;
    with_meeting?: boolean;
    kill_switch?: boolean;
  }) => {
    setSchedBusy(true);
    setSchedToast(null);
    try {
      const res = await fetch(`${API_BASE}/api/scheduler`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(patch),
      });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        setSchedToast(data.error || "Failed to update schedule");
      } else {
        setSchedSnap(data.scheduler);
        const cfg = data.scheduler.config;
        setSchedTime(cfg.run_time);
        setSchedMeeting(Boolean(cfg.with_meeting));
        const nextLbl = data.scheduler.next_run_label || "";
        const lbl =
          cfg.mode === "drafts_daily"
            ? `Safe Drafts Daily (${nextLbl})`
            : cfg.mode === "semi_daily"
            ? `Semi Daily (${nextLbl})`
            : "Manual / On-Demand Only";
        setSchedToast(`Scheduled: ${lbl}`);
      }
    } catch (err) {
      setSchedToast(String(err));
    } finally {
      setSchedBusy(false);
    }
  };

  const triggerEmergencyStop = async () => {
    setSchedBusy(true);
    try {
      const res = await fetch(`${API_BASE}/api/scheduler/stop`, { method: "POST" });
      const data = await res.json();
      if (data.scheduler) setSchedSnap(data.scheduler);
      setSchedToast(
        data.killed_pid
          ? `STOPPED pipeline (PID ${data.killed_pid}) & disabled scheduler.`
          : "Kill switch activated — daily automation paused."
      );
    } catch (err) {
      setSchedToast(String(err));
    } finally {
      setSchedBusy(false);
    }
  };

  const triggerResume = async () => {
    if (!pausedJob) return;
    setBusyCmd(true);
    try {
      const res = await fetch(`${API_BASE}/api/ceo/resume`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          job_id: pausedJob.job_id,
          channel: primarySlug,
          dry_run: pausedJob.job_id.includes("-dry"),
          live: false,
        }),
      });
      const json = await res.json();
      setCmdToast(res.ok ? `Resuming ${pausedJob.job_id}...` : json.error);
    } finally {
      setBusyCmd(false);
    }
  };

  const isBusy = busyCmd || Boolean(snapshot?.pipeline_running) || Boolean(meeting?.active);

  return (
    <div className="hq-shell">
      {/* 1. LIVE 3D PIXEL-ART COMPANY CAMPUS */}
      <div className="canvas-host" ref={mountRef} />

      {/* 2. TINY BORDERLESS NAME + GLOWING DOT + SINGLE-SPEAKER MEETING SPEECH BUBBLE */}
      <div className="label-layer">
        {agents.map((ag) => {
          const pos = labelMap.get(ag.agent_id);
          if (!pos || !pos.visible) return null;
          const isSpeakingNow =
            Boolean(meeting?.active) &&
            meeting?.active_speaker_id === ag.agent_id &&
            Boolean(meeting?.active_bubble);

          return (
            <div
              key={ag.agent_id}
              className={`agent-tag ${selectedId === ag.agent_id ? "selected" : ""}`}
              style={{
                left: `${pos.x}px`,
                top: `${pos.y}px`,
                zIndex: isSpeakingNow ? 20 : 10,
              }}
              title={`${ag.name} (${ag.status}): ${ag.message}`}
              onClick={() => {
                selectAndFocus(ag.agent_id);
                setPanelOpen(true);
              }}
            >
              {isSpeakingNow ? (
                <div
                  className="speech-bubble"
                  style={{ "--bubble-accent": ag.accent } as React.CSSProperties}
                >
                  {meeting?.active_bubble}
                </div>
              ) : null}
              <div className="agent-tag-row">
                <span className={`status-dot ${ag.status}`} />
                <span className="agent-tag-name">{ag.name}</span>
              </div>
              {ag.status === "working" && !meeting?.active ? (
                <div className="agent-tag-bar">
                  <div
                    className="agent-tag-bar-fill"
                    style={{ width: `${Math.max(10, Math.round((ag.progress || 0) * 100))}%` }}
                  />
                </div>
              ) : null}
            </div>
          );
        })}
      </div>

      {/* 3. SLIM TOP COMMAND BAR */}
      <header className="top-bar">
        <div className="brand-group">
          <div className="brand-crest">P</div>
          <div className="brand-title">LA CASA DEL CONTENIDO</div>
          <span
            className={`live-badge ${
              meeting?.active
                ? "meeting"
                : anyQuotaPaused
                ? "paused"
                : wsState === "live"
                ? "live"
                : "offline"
            }`}
          >
            <span
              className={`status-dot ${
                meeting?.active
                  ? "working"
                  : anyQuotaPaused
                  ? "paused_quota"
                  : wsState === "live"
                  ? "done"
                  : "error"
              }`}
            />
            {meeting?.active
              ? "MEETING LIVE"
              : anyQuotaPaused
              ? "PAUSED"
              : wsState === "live"
              ? "LIVE"
              : "OFFLINE"}
          </span>
        </div>

        <div className="cam-bar">
          {(
            [
              ["overview", "CAMPUS"],
              ["professor", "PROFESSOR"],
              ["meeting", "MEETING"],
              ["channel1", "LONA"],
              ["flow", "AI LAB"],
              ["rd", "R&D"],
              ["tokyo", "TOKYO"],
              ["lounge", "LOUNGE"],
            ] as [CameraPreset, string][]
          ).map(([id, label]) => (
            <button
              key={id}
              className={`px-btn ${camPreset === id ? "active" : ""}`}
              onClick={() => applyCamera(id)}
            >
              {label}
            </button>
          ))}
          <button
            className={`px-btn ${chatOpen ? "active" : ""}`}
            style={{ borderColor: chatOpen ? "#10b981" : undefined, color: chatOpen ? "#6ee7b7" : undefined }}
            onClick={() => setChatOpen((v) => !v)}
            title="Show or hide the private 1-on-1 agent chat panel on the left"
          >
            {chatOpen ? "HIDE CHAT" : "🔒 CHAT"}
          </button>
          <button
            className={`px-btn ${retroPixel ? "active" : ""}`}
            onClick={() => setRetroPixel((v) => !v)}
            title="Toggle retro pixel resolution"
          >
            {retroPixel ? "2X ON" : "2X"}
          </button>
          <button
            className={`px-btn ${panelOpen ? "active" : ""}`}
            onClick={() => setPanelOpen((v) => !v)}
          >
            {panelOpen ? "HIDE UI" : "MENU"}
          </button>
        </div>
      </header>

      {/* 4. QUOTA PAUSE / HUMAN ALERT BANNER */}
      {humanAlertAgent ? (
        <div className="alert-banner danger">
          <div>
            <div style={{ fontFamily: "var(--font-pixel)", fontSize: 10, color: "#fda4af" }}>
              HUMAN CHECK — {humanAlertAgent.name}
            </div>
            <div style={{ fontSize: 11, marginTop: 2 }}>{humanAlertAgent.message}</div>
          </div>
        </div>
      ) : anyQuotaPaused ? (
        <div className="alert-banner">
          <div>
            <div style={{ fontFamily: "var(--font-pixel)", fontSize: 10, color: "#fcd34d" }}>
              PAUSED — QUOTA LIMIT HIT
            </div>
            <div style={{ fontSize: 11, marginTop: 2 }}>
              {pausedJob?.paused_reason || "Waiting for refill before resuming."}
            </div>
          </div>
          {pausedJob ? (
            <button className="px-btn amber" disabled={busyCmd} onClick={triggerResume}>
              RESUME
            </button>
          ) : null}
        </div>
      ) : null}

      {/* 4B. DEDICATED COLLAPSIBLE LEFT PRIVATE AGENT CHAT PANEL */}
      {chatOpen ? (
        <aside className="left-chat-drawer">
          <div className="left-chat-header">
            <span className="left-chat-title">🔒 DIRECT AGENT CHAT</span>
            <button
              type="button"
              className="px-btn"
              style={{ padding: "3px 7px", fontSize: 8 }}
              onClick={() => setChatOpen(false)}
              title="Hide left chat panel"
            >
              HIDE
            </button>
          </div>
          <div className="left-chat-body">
            <div className="chat-shell">
              <div className="crew-chips">
                {agents.map((ag) => (
                  <button
                    key={ag.agent_id}
                    type="button"
                    className={`crew-chip ${chatAgentId === ag.agent_id ? "selected" : ""}`}
                    onClick={() => selectAndFocus(ag.agent_id)}
                  >
                    <span style={{ color: ag.accent }}>{ag.name}</span>
                    <span className={`status-dot ${ag.status}`} />
                  </button>
                ))}
              </div>

              <div className="chat-privacy-banner">
                <div className="chat-privacy-top">
                  <span>
                    🔒 PRIVATE TO {(activeChatAgent?.name || chatState?.agent_name || "AGENT").toUpperCase()} ONLY
                  </span>
                  <button
                    type="button"
                    className="px-btn"
                    style={{ padding: "2px 6px", fontSize: 7.5 }}
                    disabled={chatBusy}
                    onClick={() => clearDirectChat(false)}
                    title="Clear visible chat messages (keeps remembered private rules)"
                  >
                    CLEAR
                  </button>
                </div>
                <div>
                  {activeChatAgent?.subtitle || "Studio Specialist"} •{" "}
                  {chatState?.directives_count ?? 0} private rule
                  {(chatState?.directives_count ?? 0) === 1 ? "" : "s"} saved
                  {(chatState?.directives_count ?? 0) > 0 ? (
                    <>
                      {" "}
                      ·{" "}
                      <button
                        type="button"
                        onClick={() => clearDirectChat(true)}
                        style={{
                          background: "none",
                          border: "none",
                          color: "#fda4af",
                          cursor: "pointer",
                          fontSize: 9.5,
                          textDecoration: "underline",
                          padding: 0,
                        }}
                      >
                        reset rules
                      </button>
                    </>
                  ) : null}
                </div>
              </div>

              <div className="chat-thread">
                {!chatState || chatState.messages.length === 0 ? (
                  <div style={{ fontSize: 11, color: "#64748b", padding: 6 }}>
                    Direct private channel with{" "}
                    <strong style={{ color: activeChatAgent?.accent || "#e2e8f0" }}>
                      {activeChatAgent?.name || "this agent"}
                    </strong>
                    . Only {activeChatAgent?.name || "this agent"} reads messages sent here — give standing
                    instructions, ask questions, or issue role commands directly.
                  </div>
                ) : (
                  chatState.messages.map((m) => (
                    <div
                      key={m.id}
                      className={`chat-bubble ${m.sender}`}
                      style={
                        m.sender === "agent"
                          ? { borderLeftColor: activeChatAgent?.accent || "#06b6d4" }
                          : undefined
                      }
                    >
                      <div className="chat-bubble-meta">
                        <strong
                          style={{
                            color:
                              m.sender === "owner"
                                ? "#93c5fd"
                                : activeChatAgent?.accent || "#67e8f9",
                          }}
                        >
                          {m.sender === "owner" ? "YOU" : (activeChatAgent?.name || "AGENT").toUpperCase()}
                        </strong>
                        <span>{m.ts?.slice(11, 19)}</span>
                      </div>
                      <div>{m.text}</div>
                      {m.directive_saved ? (
                        <div className="chat-pill directive">
                          📌 Saved private rule: {m.directive_saved}
                        </div>
                      ) : null}
                      {m.action_result ? (
                        <div className="chat-pill action">
                          ⚡ {m.action_result.type}: {m.action_result.summary}
                        </div>
                      ) : null}
                    </div>
                  ))
                )}
                {chatBusy ? (
                  <div style={{ fontSize: 10.5, color: activeChatAgent?.accent || "#67e8f9", padding: "2px 4px" }}>
                    ⏳ {activeChatAgent?.name || "Agent"} is reading your private message...
                  </div>
                ) : null}
                <div ref={chatEndRef} />
              </div>

              {chatError ? (
                <div style={{ fontSize: 10, color: "#fda4af" }}>{chatError}</div>
              ) : null}

              <div className="chat-compose">
                <textarea
                  className="chat-textarea"
                  value={chatInput}
                  disabled={chatBusy}
                  onChange={(e) => setChatInput(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && !e.shiftKey) {
                      e.preventDefault();
                      sendDirectChatMessage();
                    }
                  }}
                  placeholder={`Message ${activeChatAgent?.name || "agent"} privately... (Enter to send)`}
                />
                <button
                  type="button"
                  className="px-btn cyan"
                  disabled={chatBusy || !chatInput.trim()}
                  onClick={sendDirectChatMessage}
                >
                  {chatBusy
                    ? `WAITING FOR ${(activeChatAgent?.name || "AGENT").toUpperCase()}...`
                    : `SEND TO ${(activeChatAgent?.name || "AGENT").toUpperCase()}`}
                </button>
              </div>
            </div>
          </div>
        </aside>
      ) : null}

      {/* 4C. COMPACT FREE-CAMERA ZOOM & NAVIGATION CONTROLS */}
      <div className="cam-controls-pill">
        <button
          type="button"
          className="px-btn"
          style={{ padding: "3px 8px", fontSize: 11 }}
          onClick={() => sceneRef.current?.zoomBy(1.35)}
          title="Zoom in closer (or press + / scroll wheel / double-click any dashboard)"
        >
          +
        </button>
        <button
          type="button"
          className="px-btn"
          style={{ padding: "3px 8px", fontSize: 11 }}
          onClick={() => sceneRef.current?.zoomBy(0.74)}
          title="Zoom out (or press - / scroll wheel)"
        >
          −
        </button>
        <button
          type="button"
          className="px-btn"
          style={{ padding: "4px 7px", fontSize: 8 }}
          onClick={() => applyCamera("overview")}
          title="Reset camera to full campus overview"
        >
          RESET
        </button>
        <span className="cam-controls-hint">
          Drag: Orbit · Right-Drag / WASD: Pan · Q/E: Spin · Scroll / Dbl-Click: Deep Zoom
        </span>
      </div>

      {/* 5. SLEEK COLLAPSIBLE RIGHT PANEL */}
      {panelOpen ? (
        <aside className="right-drawer">
          <div className="drawer-tabs">
            <button
              className={`drawer-tab ${activeTab === "cmd" ? "active" : ""}`}
              onClick={() => setActiveTab("cmd")}
            >
              CMD
            </button>
            <button
              className={`drawer-tab ${activeTab === "meet" ? "active" : ""}`}
              onClick={() => setActiveTab("meet")}
            >
              {meeting?.active ? "● MEET" : "MEET"}
            </button>
            <button
              className={`drawer-tab ${activeTab === "rd" ? "active" : ""}`}
              onClick={() => setActiveTab("rd")}
              style={{ color: activeTab === "rd" ? "#a3e635" : undefined }}
            >
              R&D
            </button>
            <button
              className={`drawer-tab ${activeTab === "skills" ? "active" : ""}`}
              onClick={() => setActiveTab("skills")}
              style={{ color: activeTab === "skills" ? "#f472b6" : undefined }}
            >
              SKILLS
            </button>
            <button
              className={`drawer-tab ${activeTab === "feed" ? "active" : ""}`}
              onClick={() => setActiveTab("feed")}
            >
              FEED
            </button>
            <button
              className={`drawer-tab ${activeTab === "videos" ? "active" : ""}`}
              onClick={() => setActiveTab("videos")}
            >
              SHORTS
            </button>
          </div>

          <div className="drawer-body">
            {activeTab === "cmd" ? (
              <>
                <div className="section-hdr">CREW FOCUS</div>
                <div className="crew-chips">
                  {agents.map((ag) => (
                    <button
                      key={ag.agent_id}
                      className={`crew-chip ${selectedId === ag.agent_id ? "selected" : ""}`}
                      onClick={() => selectAndFocus(ag.agent_id)}
                    >
                      <span style={{ color: ag.accent }}>{ag.name}</span>
                      <span className={`status-dot ${ag.status}`} />
                    </button>
                  ))}
                </div>

                {selectedAgent ? (
                  <div className="status-box">
                    <div className="status-box-top">
                      <span className="status-box-name" style={{ color: selectedAgent.accent }}>
                        {selectedAgent.name}
                      </span>
                      <span className={`status-dot ${selectedAgent.status}`} />
                    </div>
                    <div className="status-box-msg">{selectedAgent.message}</div>
                    <button
                      type="button"
                      className="px-btn cyan"
                      style={{ marginTop: 6, width: "100%", fontSize: 8.5, padding: "5px 8px" }}
                      onClick={() => openDirectChat(selectedAgent.agent_id)}
                    >
                      🔒 PRIVATE CHAT WITH {selectedAgent.name.toUpperCase()}
                    </button>
                  </div>
                ) : null}

                <div className="control-box">
                  <div className="section-hdr">DISPATCH</div>
                  <div className="dispatch-tabs">
                    <button
                      type="button"
                      className={`dispatch-tab ${dispatchMode === "auto" ? "active" : ""}`}
                      onClick={() => setDispatchMode("auto")}
                    >
                      AUTOMATIC
                    </button>
                    <button
                      type="button"
                      className={`dispatch-tab ${dispatchMode === "manual" ? "active" : ""}`}
                      onClick={() => setDispatchMode("manual")}
                    >
                      MANUAL
                    </button>
                  </div>

                  {dispatchMode === "auto" ? (
                    <>
                      <input
                        type="text"
                        className="px-input"
                        value={customDirection}
                        onChange={(e) => setCustomDirection(e.target.value)}
                        placeholder="Optional idea (blank = auto)"
                      />

                      <input
                        type="text"
                        className="px-input"
                        value={customHookPath}
                        onChange={(e) => setCustomHookPath(e.target.value)}
                        placeholder="Optional hook .mp4 (blank = 5 real clips)"
                        title="Leave blank for 5 real Vision-verified clips (AI hook OFF). Paste an .mp4 path only when supplying your own Clip #1 hook."
                      />

                      <label
                        className="toggle-row"
                        title="Berlin runs a real Pre-Production Strategy Meeting to lock in a fresh title, custom TikTok/IG queries, Rio visual rules, and Denver pacing/label brief."
                      >
                        <input
                          type="checkbox"
                          checked={withMeeting}
                          onChange={(e) => setWithMeeting(e.target.checked)}
                        />
                        Pre-Production Strategy Meeting
                      </label>

                      <button
                        className="px-btn cyan"
                        disabled={isBusy}
                        onClick={() => triggerMeeting({ auto_produce: false })}
                      >
                        CALL CREW MEETING
                      </button>

                      <button
                        className="px-btn primary"
                        disabled={isBusy}
                        onClick={() => triggerCeoRun({ skip_publish: false })}
                        title="Full pipeline: Scout -> Vision Review -> Vision Edit -> Render -> Stage Safe Drafts on all 4 platforms"
                      >
                        RUN FULL PRODUCTION (DRAFT)
                      </button>

                      <button
                        className="px-btn amber"
                        disabled={isBusy}
                        onClick={() => triggerCeoRun({ skip_publish: true })}
                        title="Everything EXCEPT uploading: Scout -> Vision Review -> Vision Edit -> Render MP4 for you to inspect in SHORTS"
                      >
                        RUN SEMI PRODUCTION
                      </button>
                    </>
                  ) : (
                    <>
                      <div className="field-label">Channel</div>
                      <select
                        className="px-select"
                        value={manualChannel || primarySlug}
                        onChange={(e) => setManualChannel(e.target.value)}
                      >
                        {(snapshot?.channels && snapshot.channels.length > 0
                          ? snapshot.channels
                          : [{ slug: "channel1", display_name: "Channel 01", handle: "@YourChannel" }]
                        ).map((c) => (
                          <option key={c.slug} value={c.slug}>
                            {c.display_name} ({c.handle})
                          </option>
                        ))}
                      </select>

                      <div className="field-label">Video Title</div>
                      <input
                        type="text"
                        className="px-input"
                        value={manualTitle}
                        onChange={(e) => setManualTitle(e.target.value)}
                        placeholder="Ranking Funniest Orange Cat Moments"
                      />

                      <div className="field-label">Topic Color & Numbering</div>
                      <div className="color-swatches">
                        {["#00E5FF", "#FF9F1C", "#FFE600", "#A855F7", "#10B981", "#F43F5E"].map((hex) => (
                          <button
                            key={hex}
                            type="button"
                            className={`swatch-btn ${manualColor === hex ? "active" : ""}`}
                            style={{ backgroundColor: hex }}
                            onClick={() => setManualColor(hex)}
                            title={hex}
                          />
                        ))}
                      </div>
                      <label className="toggle-row">
                        <input
                          type="checkbox"
                          checked={manualEngBait}
                          onChange={(e) => setManualEngBait(e.target.checked)}
                        />
                        Engagement-bait ranks (1·2·3·6·4)
                      </label>

                      <div className="field-label">AI / Custom Hook (Optional URL or .mp4)</div>
                      <input
                        type="text"
                        className="px-input"
                        value={manualHook}
                        onChange={(e) => setManualHook(e.target.value)}
                        placeholder="Optional Hook link or .mp4 path"
                      />

                      <div className="field-label">
                        Your Clip Links ({manualHook.trim() ? "4 needed + Hook" : "5 needed"})
                      </div>
                      {manualClips.map((val, idx) => (
                        <input
                          key={idx}
                          type="text"
                          className="px-input"
                          value={val}
                          onChange={(e) => {
                            const next = [...manualClips];
                            next[idx] = e.target.value;
                            setManualClips(next);
                          }}
                          placeholder={
                            idx === 4 && manualHook.trim()
                              ? "Clip #5 (optional — Hook takes slot #1)"
                              : `Clip #${idx + 1} URL (TikTok / IG / .mp4)`
                          }
                        />
                      ))}

                      <div className="field-label">Style / Editing Notes (Optional)</div>
                      <input
                        type="text"
                        className="px-input"
                        value={manualStyle}
                        onChange={(e) => setManualStyle(e.target.value)}
                        placeholder="e.g. keep build-ups, heist labels"
                      />

                      <button
                        className="px-btn primary"
                        disabled={isBusy}
                        onClick={() => triggerManualRun({ skip_publish: false })}
                        title="Downloads your exact links -> Denver Vision edits -> Renders -> Stages Safe Drafts on all 4 platforms"
                      >
                        RUN MANUAL FULL (DRAFT)
                      </button>

                      <button
                        className="px-btn amber"
                        disabled={isBusy}
                        onClick={() => triggerManualRun({ skip_publish: true })}
                        title="Downloads your exact links -> Denver Vision edits -> Renders MP4 only (no upload)"
                      >
                        RUN MANUAL SEMI
                      </button>
                    </>
                  )}

                  {cmdToast ? (
                    <div style={{ fontSize: 10.5, color: "#67e8f9" }}>{cmdToast}</div>
                  ) : null}
                </div>

                {/* DAILY AUTOMATION MODE SWITCHER (Manual Only | Semi Daily | Safe Drafts Daily) */}
                <div className="control-box">
                  <div className="status-box-top">
                    <span className="section-hdr">DAILY AUTOMATION</span>
                    <span
                      style={{
                        fontFamily: "var(--font-pixel)",
                        fontSize: 7.5,
                        color: schedSnap?.config.kill_switch
                          ? "#fda4af"
                          : schedSnap?.config.mode === "drafts_daily"
                          ? "#6ee7b7"
                          : schedSnap?.config.mode === "semi_daily"
                          ? "#fde68a"
                          : "#94a3b8",
                      }}
                    >
                      {schedSnap?.config.kill_switch
                        ? "STOPPED"
                        : schedSnap?.config.mode === "drafts_daily"
                        ? `DRAFTS @ ${schedSnap.config.run_time}`
                        : schedSnap?.config.mode === "semi_daily"
                        ? `SEMI @ ${schedSnap.config.run_time}`
                        : "MANUAL ONLY"}
                    </span>
                  </div>

                  <div className="sched-modes">
                    <button
                      type="button"
                      disabled={schedBusy}
                      className={`sched-mode-btn ${
                        (schedSnap?.config.mode ?? "manual_only") === "manual_only" ? "active-manual" : ""
                      }`}
                      onClick={() => updateScheduler({ mode: "manual_only", kill_switch: false })}
                      title="Manual / On-Demand only — zero scheduled runs"
                    >
                      MANUAL
                      <br />
                      ON-DEMAND
                    </button>
                    <button
                      type="button"
                      disabled={schedBusy}
                      className={`sched-mode-btn ${
                        schedSnap?.config.mode === "semi_daily" && !schedSnap?.config.kill_switch ? "active-semi" : ""
                      }`}
                      onClick={() =>
                        updateScheduler({
                          mode: "semi_daily",
                          run_time: schedTime,
                          with_meeting: schedMeeting,
                          kill_switch: false,
                        })
                      }
                      title="Render 1 daily Short automatically (NO upload — preview in SHORTS / Telegram)"
                    >
                      SEMI
                      <br />
                      DAILY
                    </button>
                    <button
                      type="button"
                      disabled={schedBusy}
                      className={`sched-mode-btn ${
                        schedSnap?.config.mode === "drafts_daily" && !schedSnap?.config.kill_switch
                          ? "active-drafts"
                          : ""
                      }`}
                      onClick={() =>
                        updateScheduler({
                          mode: "drafts_daily",
                          run_time: schedTime,
                          with_meeting: schedMeeting,
                          kill_switch: false,
                        })
                      }
                      title="Render & stage 1 daily Short as SAFE DRAFTS across YT / TT / IG / FB (never posts live automatically)"
                    >
                      SAFE DRAFTS
                      <br />
                      DAILY
                    </button>
                  </div>

                  {(schedSnap?.config.mode ?? "manual_only") !== "manual_only" ? (
                    <>
                      <div className="field-label">Daily Local Run Time (Same-Day Catch-Up)</div>
                      <div className="sched-time-row">
                        <input
                          type="time"
                          className="px-input"
                          value={schedTime}
                          onChange={(e) => setSchedTime(e.target.value)}
                        />
                        <button
                          type="button"
                          className="px-btn cyan"
                          disabled={schedBusy}
                          onClick={() =>
                            updateScheduler({
                              run_time: schedTime,
                              with_meeting: schedMeeting,
                              kill_switch: false,
                            })
                          }
                        >
                          SAVE
                        </button>
                      </div>
                      <label className="toggle-row">
                        <input
                          type="checkbox"
                          checked={schedMeeting}
                          onChange={(e) => {
                            setSchedMeeting(e.target.checked);
                            updateScheduler({ with_meeting: e.target.checked });
                          }}
                        />
                        Include Berlin Strategy Meeting
                      </label>
                    </>
                  ) : null}

                  <div style={{ fontSize: 10, color: "#94a3b8", display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                    <span>
                      {schedSnap?.active_run
                        ? `Running: ${schedSnap.active_run.channel}`
                        : schedSnap?.next_run_label
                        ? schedSnap.next_run_label
                        : schedSnap?.done_today?.[primarySlug]
                        ? `Today (${schedSnap.today}): Done ✅`
                        : schedSnap?.config.mode === "manual_only"
                        ? "Auto-schedule paused"
                        : `Today: Waiting for ${schedSnap?.config.run_time}`}
                    </span>
                    <button
                      type="button"
                      className="px-btn"
                      style={{ borderColor: "#be123c", color: "#fda4af", padding: "3px 6px", fontSize: 7.5 }}
                      disabled={schedBusy}
                      onClick={triggerEmergencyStop}
                      title="Kill Switch: immediately pause automation and stop any running job"
                    >
                      STOP ALL
                    </button>
                  </div>

                  {schedToast ? (
                    <div style={{ fontSize: 10, color: "#6ee7b7" }}>{schedToast}</div>
                  ) : null}
                </div>
              </>
            ) : null}

            {activeTab === "meet" ? (
              <>
                <div className="meeting-banner">
                  <div className="status-box-top">
                    <span className="section-hdr" style={{ color: meeting?.active ? "#22d3ee" : "#94a3b8" }}>
                      {meeting?.active ? "LIVE BRIEFING IN PROGRESS" : "MEETING ROOM"}
                    </span>
                    <span className={`status-dot ${meeting?.active ? "working" : "done"}`} />
                  </div>
                  <div style={{ fontSize: 11, color: "#f8fafc", fontWeight: 600 }}>
                    {meeting?.topic || meeting?.approved_title || "No meeting held yet"}
                  </div>
                  <div className="btn-row" style={{ marginTop: 4 }}>
                    <button
                      className="px-btn cyan"
                      style={{ padding: "5px 6px" }}
                      disabled={isBusy}
                      onClick={() => triggerMeeting({ auto_produce: false })}
                    >
                      CALL MEETING
                    </button>
                    <button
                      className="px-btn primary"
                      style={{ padding: "5px 6px" }}
                      disabled={isBusy}
                      onClick={() => triggerMeeting({ auto_produce: true, dry_run: false })}
                    >
                      MEET + DRAFT
                    </button>
                  </div>
                </div>

                <div className="section-hdr">LIVE TRANSCRIPT</div>
                {!meeting?.turns || meeting.turns.length === 0 ? (
                  <div style={{ fontSize: 11, color: "#94a3b8" }}>
                    Click CALL MEETING to gather The Professor, Berlin, Nairobi, Rio, Denver &amp; Helsinki around the conference table.
                  </div>
                ) : (
                  meeting.turns.map((turn, i) => {
                    const isCurrent =
                      Boolean(meeting.active) &&
                      i === meeting.turns.length - 1 &&
                      meeting.active_speaker_id === turn.speaker_id;
                    return (
                      <div
                        key={`${turn.meeting_id}-${turn.turn_index}-${i}`}
                        className={`meeting-turn ${isCurrent ? "active" : ""}`}
                        style={{ borderLeftColor: turn.speaker_accent || "#38bdf8" }}
                      >
                        <div className="feed-meta">
                          <strong style={{ color: turn.speaker_accent || "#fff" }}>
                            {turn.speaker_name}
                          </strong>
                          <span>{turn.ts?.slice(11, 19)}</span>
                        </div>
                        <div>{turn.text}</div>
                      </div>
                    );
                  })
                )}
                <div ref={transcriptEndRef} />
              </>
            ) : null}

            {activeTab === "rd" ? (
              <>
                <div className="control-box" style={{ borderColor: "#4d7c0f" }}>
                  <div className="status-box-top">
                    <span className="section-hdr" style={{ color: "#a3e635" }}>
                      PALERMO • HARNESS² R&D LAB
                    </span>
                    <span className="status-dot done" />
                  </div>
                  <div style={{ fontSize: 10.5, color: "#cbd5e1", lineHeight: 1.4 }}>
                    Evidence-only upgrades (defaults to <strong>KEEP_BASE</strong> when healthy). Approved builds run in
                    an isolated <strong>Git worktree</strong> — live studio is never touched until you click{" "}
                    <strong>MERGE</strong>.
                  </div>
                  <input
                    type="text"
                    className="px-input"
                    value={rdFocus}
                    onChange={(e) => setRdFocus(e.target.value)}
                    placeholder="Optional focus (blank = auto telemetry audit)"
                  />
                  <button
                    type="button"
                    className="px-btn"
                    style={{
                      background: "#365314",
                      borderColor: "#84cc16",
                      color: "#ecfccb",
                      padding: "7px 10px",
                    }}
                    disabled={rdBusy}
                    onClick={triggerRdAudit}
                  >
                    {rdBusy ? "PALERMO WORKING..." : "RUN R&D AUDIT (HARNESS²)"}
                  </button>
                  {rdStore?.last_verdict ? (
                    <div
                      style={{
                        fontSize: 10,
                        padding: "5px 7px",
                        background: "#0b140d",
                        border: "1px solid #365314",
                        color: rdStore.last_verdict === "KEEP_BASE" ? "#a3e635" : "#67e8f9",
                      }}
                    >
                      <strong>Last Audit: {rdStore.last_verdict}</strong>
                      {rdStore.last_summary ? ` — ${rdStore.last_summary}` : ""}
                    </div>
                  ) : null}
                  {rdToast ? (
                    <div style={{ fontSize: 10, color: "#bef264" }}>{rdToast}</div>
                  ) : null}
                </div>

                <div className="control-box">
                  <div className="section-hdr">QUEUE FEATURE FOR PALERMO</div>
                  <input
                    type="text"
                    className="px-input"
                    value={rdCustomTitle}
                    onChange={(e) => setRdCustomTitle(e.target.value)}
                    placeholder="Short title (e.g. Auto Audio Ducking)"
                  />
                  <textarea
                    className="chat-textarea"
                    style={{ minHeight: 46 }}
                    value={rdCustomGoal}
                    onChange={(e) => setRdCustomGoal(e.target.value)}
                    placeholder="Describe what you want Palermo to prototype in his Git sandbox..."
                  />
                  <button
                    type="button"
                    className="px-btn cyan"
                    disabled={rdBusy || !rdCustomTitle.trim() || !rdCustomGoal.trim()}
                    onClick={submitCustomRdProposal}
                  >
                    QUEUE PROPOSAL
                  </button>
                </div>

                <div className="section-hdr">
                  PROPOSALS ({(rdStore?.proposals ?? []).filter((p) => p.status !== "discarded").length})
                </div>

                {(rdStore?.proposals ?? []).filter((p) => p.status !== "discarded").length === 0 ? (
                  <div style={{ fontSize: 11, color: "#64748b" }}>
                    No active proposals yet. Run a Harness² R&D audit or queue a feature above.
                  </div>
                ) : (
                  (rdStore?.proposals ?? [])
                    .filter((p) => p.status !== "discarded")
                    .map((p) => (
                      <div key={p.id} className="rd-card">
                        <div className="status-box-top">
                          <span style={{ fontWeight: 700, fontSize: 11, color: "#ecfccb" }}>{p.title}</span>
                          <span className={`rd-badge ${p.status}`}>{p.status.replace("_", " ").toUpperCase()}</span>
                        </div>
                        <div style={{ fontSize: 9.5, color: "#94a3b8" }}>
                          {p.category.toUpperCase()} • impact: {p.impact} • effort: {p.effort}
                        </div>
                        {p.evidence ? (
                          <div style={{ fontSize: 10, color: "#cbd5e1" }}>
                            <strong>Evidence:</strong> {p.evidence}
                          </div>
                        ) : null}
                        {p.implementation_plan ? (
                          <div style={{ fontSize: 10, color: "#94a3b8" }}>{p.implementation_plan.slice(0, 220)}</div>
                        ) : null}
                        {p.branch ? (
                          <div style={{ fontSize: 9.5, color: "#67e8f9" }}>
                            Branch: <code>{p.branch}</code> ({(p.changed_files ?? []).length} file(s))
                          </div>
                        ) : null}
                        {p.diff_stat ? (
                          <pre className="rd-diff">{p.diff_stat.slice(0, 260)}</pre>
                        ) : null}
                        {p.verify_report?.error ? (
                          <div style={{ fontSize: 9.5, color: "#fda4af" }}>{p.verify_report.error}</div>
                        ) : null}
                        {p.verify_report?.checks && p.verify_report.checks.length > 0 ? (
                          <div style={{ fontSize: 9.5, color: "#6ee7b7" }}>
                            {p.verify_report.checks.map((c) => `${c.ok ? "✅" : "❌"} ${c.name}`).join(" • ")}
                          </div>
                        ) : null}

                        <div className="btn-row" style={{ marginTop: 4 }}>
                          {p.status === "proposed" || p.status === "failed" ? (
                            <button
                              type="button"
                              className="px-btn"
                              style={{ background: "#365314", borderColor: "#84cc16", color: "#ecfccb", fontSize: 7.5 }}
                              disabled={rdBusy}
                              onClick={() =>
                                runRdProposalAction(p.id, "prototype", `Palermo is prototyping '${p.title}' in isolated Git worktree...`)
                              }
                            >
                              APPROVE & PROTOTYPE
                            </button>
                          ) : null}
                          {p.status === "prototype_ready" ? (
                            <button
                              type="button"
                              className="px-btn cyan"
                              style={{ fontSize: 7.5, padding: "5px 6px" }}
                              disabled={rdBusy}
                              onClick={() =>
                                runRdProposalAction(p.id, "merge", `Merging verified prototype '${p.title}' to main...`)
                              }
                            >
                              MERGE TO MAIN
                            </button>
                          ) : null}
                          {p.status === "merged" && p.merge_commit ? (
                            <button
                              type="button"
                              className="px-btn amber"
                              style={{ fontSize: 7.5, padding: "5px 6px" }}
                              disabled={rdBusy}
                              onClick={() =>
                                runRdProposalAction(p.id, "rollback", `Rolling back commit ${p.merge_commit}...`)
                              }
                            >
                              ROLLBACK ({p.merge_commit})
                            </button>
                          ) : null}
                          {p.status !== "merged" && p.status !== "rolled_back" ? (
                            <button
                              type="button"
                              className="px-btn"
                              style={{ borderColor: "#be123c", color: "#fda4af", fontSize: 7.5 }}
                              disabled={rdBusy}
                              onClick={() => runRdProposalAction(p.id, "discard", "Discarding proposal & cleaning sandbox...")}
                            >
                              DISCARD
                            </button>
                          ) : null}
                        </div>
                      </div>
                    ))
                )}
              </>
            ) : null}

            {activeTab === "skills" ? (
              <>
                <div className="section-hdr" style={{ color: "#f472b6" }}>
                  TOKYO — SKILL SCOUT LAB
                </div>
                <div className="control-box">
                  <div className="field-label">Ask Tokyo to find a matching skill</div>
                  <input
                    type="text"
                    className="px-input"
                    value={tokyoNeed}
                    onChange={(e) => setTokyoNeed(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" && !tokyoBusy) triggerTokyoScout();
                    }}
                    placeholder="e.g. Remotion animated captions"
                  />
                  <button
                    className="px-btn primary"
                    style={{ background: "#be185d", borderColor: "#f472b6" }}
                    disabled={tokyoBusy}
                    onClick={triggerTokyoScout}
                  >
                    {tokyoBusy ? "TOKYO SCOUTING..." : "ASK TOKYO TO SCOUT"}
                  </button>
                  {tokyoToast ? (
                    <div style={{ fontSize: 10.5, color: "#f9a8d4" }}>{tokyoToast}</div>
                  ) : null}
                </div>

                {tokyoResult ? (
                  <div className="status-box" style={{ borderColor: "#be185d" }}>
                    <div className="status-box-top">
                      <span className="status-box-name" style={{ color: "#f472b6" }}>
                        BEST PICK
                      </span>
                      <span style={{ fontSize: 9.5, color: "#94a3b8" }}>
                        {tokyoResult.candidates_scanned ?? 0} scanned
                      </span>
                    </div>
                    <div style={{ fontSize: 11, fontWeight: 700, color: "#f8fafc", marginBottom: 4 }}>
                      {tokyoResult.best_pick || "None"}
                    </div>
                    <div style={{ fontSize: 10.5, color: "#cbd5e1", lineHeight: 1.4 }}>
                      {tokyoResult.verdict}
                    </div>
                  </div>
                ) : null}

                {(tokyoResult?.recommended_skills ?? []).map((sk) => (
                  <div key={sk.package} className="feed-item" style={{ borderLeftColor: "#ec4899" }}>
                    <div className="feed-meta">
                      <strong style={{ color: "#f472b6", wordBreak: "break-all" }}>{sk.package}</strong>
                      <span>{sk.installs}</span>
                    </div>
                    <div style={{ fontSize: 10.5, color: "#e2e8f0", marginTop: 3 }}>
                      {sk.why_it_fits_our_project}
                    </div>
                    {sk.risks_or_caveats ? (
                      <div style={{ fontSize: 9.5, color: "#fbbf24", marginTop: 3 }}>
                        Note: {sk.risks_or_caveats}
                      </div>
                    ) : null}
                    <div className="btn-row" style={{ marginTop: 6 }}>
                      <button
                        className="px-btn cyan"
                        style={{ padding: "4px 6px" }}
                        disabled={tokyoBusy}
                        onClick={() => triggerTokyoInstall(sk.package)}
                      >
                        INSTALL
                      </button>
                      {sk.url ? (
                        <a
                          href={sk.url}
                          target="_blank"
                          rel="noreferrer"
                          className="px-btn"
                          style={{ textAlign: "center", textDecoration: "none", padding: "4px 6px" }}
                        >
                          SKILLS.SH
                        </a>
                      ) : null}
                    </div>
                  </div>
                ))}

                <div className="section-hdr" style={{ marginTop: 4 }}>
                  INSTALLED SKILLS ({installedSkills.length})
                </div>
                <div style={{ display: "flex", flexWrap: "wrap", gap: 4 }}>
                  {installedSkills.map((s) => (
                    <span
                      key={s.folder}
                      title={s.description}
                      style={{
                        fontSize: 9.5,
                        padding: "2px 6px",
                        background: "#111827",
                        border: "1px solid #334155",
                        color: "#cbd5e1",
                      }}
                    >
                      {s.name}
                    </span>
                  ))}
                </div>
              </>
            ) : null}

            {activeTab === "feed" ? (
              <>
                <div className="section-hdr">LIVE ACTIVITY</div>
                {events.length === 0 ? (
                  <div style={{ fontSize: 11, color: "#94a3b8" }}>Waiting for live events...</div>
                ) : (
                  events.map((ev, i) => (
                    <div
                      key={`${ev.ts}-${i}`}
                      className="feed-item"
                      style={{ borderLeftColor: ev.accent || "#06b6d4" }}
                    >
                      <div className="feed-meta">
                        <strong style={{ color: ev.accent || "#fff" }}>
                          {ev.name || ev.agent_id}
                        </strong>
                        <span>{ev.ts?.slice(11, 19)}</span>
                      </div>
                      <div>{ev.message}</div>
                    </div>
                  ))
                )}
              </>
            ) : null}

            {activeTab === "videos" ? (
              <>
                <div className="section-hdr">RENDERED SHORTS</div>
                {selectedVideoUrl ? (
                  <video
                    key={selectedVideoUrl}
                    className="video-player"
                    src={selectedVideoUrl}
                    controls
                    playsInline
                  />
                ) : (
                  <div style={{ fontSize: 11, color: "#94a3b8" }}>No rendered MP4 files yet.</div>
                )}
                {(snapshot?.videos ?? []).map((v) => (
                  <button
                    key={v.rel_path}
                    className={`video-item ${selectedVideoUrl === v.url ? "selected" : ""}`}
                    onClick={() => setSelectedVideoUrl(v.url)}
                  >
                    <div style={{ fontFamily: "var(--font-pixel)", fontSize: 9 }}>{v.name}</div>
                    <div style={{ fontSize: 10, color: "#94a3b8", marginTop: 2 }}>
                      {v.size_mb} MB • 1080×1920
                    </div>
                  </button>
                ))}
              </>
            ) : null}
          </div>
        </aside>
      ) : null}
    </div>
  );
};
