import React, { useEffect, useMemo, useRef, useState } from "react";
import { CompanyScene } from "./scene/CompanyScene";
import type {
  AgentRecord,
  CameraPreset,
  DeptMessage,
  DirectChatState,
  FranceRelaySnapshot,
  LiveEvent,
  MeetingState,
  ProjectedLabel,
  PublishHubSnapshot,
  RdStore,
  SchedulerMode,
  SchedulerSnapshot,
  StudioSnapshot,
  VideoAsset,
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
  const [deptMessages, setDeptMessages] = useState<DeptMessage[]>([]);
  const [labels, setLabels] = useState<ProjectedLabel[]>([]);
  const [meeting, setMeeting] = useState<MeetingState | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<"cmd" | "pub" | "meet" | "rd" | "feed" | "videos">("cmd");
  const [camPreset, setCamPreset] = useState<CameraPreset>("overview");
  const [retroPixel, setRetroPixel] = useState(false);
  const [panelOpen, setPanelOpen] = useState(true);
  const [chatOpen, setChatOpen] = useState(true);

  // CEO Dispatch & Meeting Controls (AUTOMATIC untouched + MANUAL mode + Multi-Channel selector!)
  const [activeChannelSlug, setActiveChannelSlug] = useState<string>("");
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
  const [videoChannelFilter, setVideoChannelFilter] = useState<string>("all");
  const [selectedVideoUrl, setSelectedVideoUrl] = useState<string | null>(null);
  const [videoBusyPath, setVideoBusyPath] = useState<string | null>(null);
  const [videoToast, setVideoToast] = useState<string | null>(null);

  // Daily Automation Scheduler state (switchable live between Manual / Semi Daily / Safe Drafts Daily!)
  const [schedSnap, setSchedSnap] = useState<SchedulerSnapshot | null>(null);
  const [schedTime, setSchedTime] = useState("09:00");
  const [schedMeeting, setSchedMeeting] = useState(true);
  const [schedBusy, setSchedBusy] = useState(false);
  const [schedToast, setSchedToast] = useState<string | null>(null);

  // Zero-Chrome Direct Publishing Hub + 2-Way France Relay (`PUB` tab)
  const [pubMode, setPubMode] = useState<"france" | "local">("france");
  const [pubHub, setPubHub] = useState<PublishHubSnapshot | null>(null);
  const [franceRelay, setFranceRelay] = useState<FranceRelaySnapshot | null>(null);
  const [pubShowKeys, setPubShowKeys] = useState(false);
  const [ytClientIdInput, setYtClientIdInput] = useState("");
  const [ytClientSecretInput, setYtClientSecretInput] = useState("");
  const [metaAppIdInput, setMetaAppIdInput] = useState("");
  const [metaAppSecretInput, setMetaAppSecretInput] = useState("");
  const [ttClientKeyInput, setTtClientKeyInput] = useState("");
  const [ttClientSecretInput, setTtClientSecretInput] = useState("");
  const [relayFolderInput, setRelayFolderInput] = useState("");
  const [relayPlatforms, setRelayPlatforms] = useState<string[]>(["youtube", "instagram", "facebook", "tiktok"]);
  const [pubVideoRelPath, setPubVideoRelPath] = useState("");
  const [pubTitle, setPubTitle] = useState("");
  const [pubCaption, setPubCaption] = useState("");
  const [pubPrivacy, setPubPrivacy] = useState<"private" | "unlisted" | "public">("private");
  const [pubScheduleOn, setPubScheduleOn] = useState(false);
  const [pubScheduleAt, setPubScheduleAt] = useState("");
  const [pubBusy, setPubBusy] = useState(false);
  const [pubToast, setPubToast] = useState<string | null>(null);
  const [pubLastUrl, setPubLastUrl] = useState<string | null>(null);

  // Direct Per-Agent Private Chat state (100% isolated per agent!)
  const [chatAgentId, setChatAgentId] = useState<string>("content-advisor");
  const [chatState, setChatState] = useState<DirectChatState | null>(null);
  const [chatInput, setChatInput] = useState("");
  const [chatBusy, setChatBusy] = useState(false);
  const [chatError, setChatError] = useState<string | null>(null);
  const chatEndRef = useRef<HTMLDivElement | null>(null);

  // Palermo (Systems Engineer / Harness² R&D + On-Demand Ecosystem Lookup)
  const [rdStore, setRdStore] = useState<RdStore | null>(null);
  const [rdFocus, setRdFocus] = useState("");
  const [rdCustomTitle, setRdCustomTitle] = useState("");
  const [rdCustomGoal, setRdCustomGoal] = useState("");
  const [rdBusy, setRdBusy] = useState(false);
  const [rdToast, setRdToast] = useState<string | null>(null);
  const [rdSubTab, setRdSubTab] = useState<"pending" | "request" | "history">("pending");
  const [ecoNeed, setEcoNeed] = useState("");
  const [installedSkills, setInstalledSkills] = useState<Array<{ name: string; folder: string; description: string }>>([]);
  const [ecoResult, setEcoResult] = useState<{
    need?: string;
    verdict?: string;
    best_pick?: string;
    skills_sh_scanned?: number;
    github_scanned?: number;
    recommended_skills?: Array<{
      source?: string;
      package: string;
      popularity?: string;
      url?: string;
      install_cmd?: string;
      why_it_fits_our_project: string;
      risks_or_caveats?: string;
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
          if (!aid.endsWith("-worker")) {
            setChatAgentId(aid);
          }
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
      setDeptMessages(data.dept_messages || []);
      if (data.meeting) {
        setMeeting(data.meeting);
      }
      if (data.scheduler) {
        setSchedSnap(data.scheduler);
        setSchedTime(data.scheduler.config.run_time || "09:00");
        setSchedMeeting(Boolean(data.scheduler.config.with_meeting));
      }
      if (data.publish_hub) {
        setPubHub(data.publish_hub);
      }
      if (data.france_relay) {
        setFranceRelay(data.france_relay);
        if (data.france_relay.drive_folder_id) {
          setRelayFolderInput((prev) => prev || data.france_relay!.drive_folder_id);
        }
      }
      const nextVideos = data.videos || [];
      setSelectedVideoUrl((prev) => {
        if (prev && nextVideos.some((v) => v.url === prev)) return prev;
        return nextVideos[0]?.url ?? null;
      });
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
          } else if (data.type === "dept_message" && data.message) {
            const dm = data.message as DeptMessage;
            setDeptMessages((prev) => [dm, ...prev].slice(0, 40));
            sceneRef.current?.launchDeptPacket(dm.from_dept, dm.to_dept);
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

  const leadAgents = useMemo(() => agents.filter((a) => !a.is_subagent), [agents]);

  const subAgentsByDept = useMemo(() => {
    const map = new Map<string, AgentRecord[]>();
    for (const a of agents) {
      if (a.is_subagent && a.department) {
        const list = map.get(a.department) || [];
        list.push(a);
        map.set(a.department, list);
      }
    }
    return map;
  }, [agents]);

  const resolveChatLeadId = (agentId: string): string => {
    if (agentId.startsWith("claude-") || agentId === "scriptwriter-3d") return agentId;
    const target = agents.find((a) => a.agent_id === agentId);
    if (target?.is_subagent && target.department) {
      const lead = leadAgents.find((l) => l.department === target.department);
      if (lead) return lead.agent_id;
    }
    return agentId;
  };

  const selectAndFocus = (agentId: string) => {
    setSelectedId(agentId);
    setChatAgentId(resolveChatLeadId(agentId));
    sceneRef.current?.setSelectedAgent(agentId);
  };

  const openDirectChat = (agentId: string) => {
    const leadId = resolveChatLeadId(agentId);
    setSelectedId(agentId);
    setChatAgentId(leadId);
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

  const channelsList = useMemo(() => snapshot?.channels ?? [], [snapshot?.channels]);
  const primaryChannel = channelsList[0];
  const primarySlug = primaryChannel?.slug || "channel1";
  const selectedChannelSlug = useMemo(
    () =>
      activeChannelSlug && channelsList.some((c) => c.slug === activeChannelSlug)
        ? activeChannelSlug
        : primarySlug,
    [activeChannelSlug, channelsList, primarySlug]
  );
  const selectedChannel = useMemo(
    () => channelsList.find((c) => c.slug === selectedChannelSlug) ?? primaryChannel,
    [channelsList, selectedChannelSlug, primaryChannel]
  );
  const selectChannel = (slug: string) => {
    setActiveChannelSlug(slug);
    setManualChannel(slug);
  };
  const channelNameBySlug = useMemo(() => {
    const map = new Map<string, string>();
    for (const c of channelsList) map.set(c.slug, c.display_name);
    return map;
  }, [channelsList]);
  const filteredVideos = useMemo(() => {
    const all = snapshot?.videos ?? [];
    if (videoChannelFilter === "all") return all;
    return all.filter((v) => {
      const slug = v.channel || (v.rel_path.includes("/") ? v.rel_path.split("/")[0] : primarySlug);
      return slug === videoChannelFilter;
    });
  }, [snapshot?.videos, videoChannelFilter, primarySlug]);

  useEffect(() => {
    if (filteredVideos.length === 0) {
      setSelectedVideoUrl(null);
      return;
    }
    setSelectedVideoUrl((prev) =>
      prev && filteredVideos.some((v) => v.url === prev) ? prev : filteredVideos[0].url
    );
  }, [filteredVideos]);

  const revealVideo = async (v: VideoAsset) => {
    setVideoBusyPath(v.rel_path);
    setVideoToast(null);
    try {
      const res = await fetch(`${API_BASE}/api/videos/reveal`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ rel_path: v.rel_path }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        setVideoToast(data.detail || data.error || "Could not open file location.");
        return;
      }
      if (data.revealed === false) {
        const copyVal = data.folder_path || data.file_path || "";
        if (copyVal && navigator.clipboard) {
          navigator.clipboard.writeText(copyVal).catch(() => {});
        }
        setVideoToast(
          `📋 Folder path copied (${copyVal}). Start HQ via open-3d-company-hq.bat once to pop open Explorer directly!`
        );
      } else {
        setVideoToast(`📁 Opened folder for ${v.name}`);
      }
    } catch (err) {
      setVideoToast(String(err));
    } finally {
      setVideoBusyPath(null);
    }
  };

  const deleteVideo = async (v: VideoAsset) => {
    if (!window.confirm(`Delete "${v.name}"? This will permanently remove the MP4 file.`)) {
      return;
    }
    setVideoBusyPath(v.rel_path);
    try {
      const res = await fetch(`${API_BASE}/api/videos/delete`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ rel_path: v.rel_path }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        window.alert(data.detail || data.error || "Could not delete video.");
        return;
      }
      const nextVideos: VideoAsset[] = Array.isArray(data.videos) ? data.videos : [];
      setSnapshot((prev) => (prev ? { ...prev, videos: nextVideos } : prev));
      setSelectedVideoUrl((prev) => {
        if (prev && prev !== v.url && nextVideos.some((item) => item.url === prev)) {
          return prev;
        }
        return nextVideos[0]?.url ?? null;
      });
    } catch (err) {
      window.alert(String(err));
    } finally {
      setVideoBusyPath(null);
    }
  };

  const triggerMeeting = async (opts: { auto_produce: boolean; dry_run?: boolean }) => {
    setBusyCmd(true);
    setCmdToast(null);
    const chLabel = selectedChannel?.display_name || selectedChannelSlug;
    try {
      const res = await fetch(`${API_BASE}/api/meeting/start`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          channel: selectedChannelSlug,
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
            ? `Crew summoned for ${chLabel} -> Production next!`
            : `All 7 agents heading to the Meeting Room for ${chLabel}...`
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
    const chLabel = selectedChannel?.display_name || selectedChannelSlug;
    try {
      const res = await fetch(`${API_BASE}/api/ceo/run`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          channel: selectedChannelSlug,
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
            ? `Professor dispatched Semi Production for ${chLabel} (render only)!`
            : `Professor dispatched Full Production (Draft) for ${chLabel}!`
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

  const loadRdProposals = async () => {
    try {
      const [pRes, eRes] = await Promise.all([
        fetch(`${API_BASE}/api/rd/proposals`),
        fetch(`${API_BASE}/api/rd/ecosystem`),
      ]);
      if (pRes.ok) {
        const data = await pRes.json();
        if (data.store) setRdStore(data.store);
      }
      if (eRes.ok) {
        const ed = await eRes.json();
        setInstalledSkills(ed.installed || []);
        if (ed.last_lookup) setEcoResult(ed.last_lookup);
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
    setRdToast("Palermo is checking your studio for any problems...");
    applyCamera("rd");
    try {
      const res = await fetch(`${API_BASE}/api/rd/audit`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ focus: rdFocus.trim() || null }),
      });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        setRdToast(data.error || "Check failed — please try again.");
      } else {
        if (data.store) setRdStore(data.store);
        setRdSubTab("pending");
        const count = (data.added || []).length;
        setRdToast(
          data.verdict === "KEEP_BASE" || count === 0
            ? "All good! Palermo found no issues to fix right now."
            : `Palermo found ${count} improvement${count === 1 ? "" : "s"} below.`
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
      setRdToast("Add a short name and describe what you want Palermo to build.");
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
        setRdToast(data.error || "Could not send request.");
      } else {
        if (data.store) setRdStore(data.store);
        setRdCustomTitle("");
        setRdCustomGoal("");
        setRdSubTab("pending");
        setRdToast(`Added '${title}' — click BUILD FIX when you're ready.`);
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
        setRdToast(data.error || "Something went wrong — please try again.");
      } else if (action === "prototype") {
        setRdToast("Tested & ready! Click APPLY FIX to turn it on.");
      } else if (action === "merge") {
        setRdToast("Fix applied cleanly to your studio!");
      } else if (action === "rollback") {
        setRdToast("Fix undone cleanly.");
      } else {
        setRdToast("Skipped and removed.");
      }
    } catch (err) {
      setRdToast(String(err));
    } finally {
      setRdBusy(false);
    }
  };

  const triggerRdEcosystem = async () => {
    const q = ecoNeed.trim();
    if (!q) {
      setRdToast("Type what kind of tool you're looking for.");
      return;
    }
    setRdBusy(true);
    setRdToast("Palermo is searching trusted tools for you...");
    applyCamera("rd");
    try {
      const res = await fetch(`${API_BASE}/api/rd/ecosystem`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ need: q }),
      });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        setRdToast(data.error || "Tool search failed.");
      } else {
        setEcoResult(data);
        setRdToast(data.best_pick && data.best_pick !== "KEEP_BASE" ? "Found a matching tool below!" : "No new tool needed — your current setup covers it.");
      }
    } catch (err) {
      setRdToast(String(err));
    } finally {
      setRdBusy(false);
    }
  };

  const triggerRdSkillInstall = async (pkg: string) => {
    setRdBusy(true);
    setRdToast(`Installing vetted skill ${pkg}...`);
    try {
      const res = await fetch(`${API_BASE}/api/rd/skills/install`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ package: pkg }),
      });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        setRdToast(data.error || "Install failed");
      } else {
        if (data.installed) setInstalledSkills(data.installed);
        setRdToast(`Installed ${pkg}!`);
      }
    } catch (err) {
      setRdToast(String(err));
    } finally {
      setRdBusy(false);
    }
  };

  const updateScheduler = async (patch: {
    mode?: SchedulerMode;
    run_time?: string;
    with_meeting?: boolean;
    channels?: string[];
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

  const toggleSchedulerChannel = (slug: string) => {
    const cur = schedSnap?.config.channels ?? [primarySlug];
    const exists = cur.includes(slug);
    const next = exists ? cur.filter((s) => s !== slug) : [...cur, slug];
    if (next.length === 0) {
      setSchedToast("Keep at least 1 channel selected for Daily Automation.");
      return;
    }
    updateScheduler({ channels: next });
  };

  const refreshPublishHub = async () => {
    try {
      const [pubRes, relRes] = await Promise.all([
        fetch(`${API_BASE}/api/publish/status`),
        fetch(`${API_BASE}/api/relay/status`),
      ]);
      if (pubRes.ok) {
        const data = await pubRes.json();
        if (data.ok) setPubHub(data);
      }
      if (relRes.ok) {
        const rdata = await relRes.json();
        if (rdata.ok) {
          setFranceRelay(rdata);
          if (rdata.drive_folder_id) setRelayFolderInput(rdata.drive_folder_id);
        }
      }
    } catch {
      /* ignore */
    }
  };

  const saveMasterApiKeys = async () => {
    const payload: Record<string, string> = {};
    if (ytClientIdInput.trim()) payload.youtube_client_id = ytClientIdInput.trim();
    if (ytClientSecretInput.trim()) payload.youtube_client_secret = ytClientSecretInput.trim();
    if (metaAppIdInput.trim()) payload.meta_app_id = metaAppIdInput.trim();
    if (metaAppSecretInput.trim()) payload.meta_app_secret = metaAppSecretInput.trim();
    if (ttClientKeyInput.trim()) payload.tiktok_client_key = ttClientKeyInput.trim();
    if (ttClientSecretInput.trim()) payload.tiktok_client_secret = ttClientSecretInput.trim();
    if (Object.keys(payload).length === 0) {
      setPubToast("Enter at least one App ID / Client Key & Secret first.");
      return;
    }
    setPubBusy(true);
    setPubToast(null);
    try {
      const res = await fetch(`${API_BASE}/api/publish/config`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        setPubToast(data.error || "Could not save Master App keys.");
      } else {
        setYtClientIdInput("");
        setYtClientSecretInput("");
        setMetaAppIdInput("");
        setMetaAppSecretInput("");
        setTtClientKeyInput("");
        setTtClientSecretInput("");
        setPubShowKeys(false);
        await refreshPublishHub();
        setPubToast("✅ Saved Master Studio API keys locally in studio/.env!");
      }
    } catch (err) {
      setPubToast(String(err));
    } finally {
      setPubBusy(false);
    }
  };

  const connectRelayDrive = async () => {
    setPubBusy(true);
    setPubToast(null);
    try {
      const res = await fetch(`${API_BASE}/api/relay/oauth/drive/start`, { method: "POST" });
      const data = await res.json();
      if (!res.ok || !data.ok || !data.auth_url) {
        setPubToast(data.error || "Could not start Google Drive connection.");
      } else {
        window.open(data.auth_url, "_blank", "noopener,noreferrer");
        setPubToast("Opened Google Drive sign-in — click Allow to auto-create LaCasa_France_Relay!");
      }
    } catch (err) {
      setPubToast(String(err));
    } finally {
      setPubBusy(false);
    }
  };

  const saveRelayFolder = async () => {
    setPubBusy(true);
    setPubToast(null);
    try {
      const res = await fetch(`${API_BASE}/api/relay/folder`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ folder_id: relayFolderInput.trim() || null }),
      });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        setPubToast(data.error || "Could not configure Drive folder.");
      } else {
        if (data.france_relay) setFranceRelay(data.france_relay);
        if (data.drive_folder_id) setRelayFolderInput(data.drive_folder_id);
        setPubToast("✅ Shared Drive relay folders (queue / results / stats) ready!");
      }
    } catch (err) {
      setPubToast(String(err));
    } finally {
      setPubBusy(false);
    }
  };

  const syncFranceRelay = async () => {
    setPubBusy(true);
    setPubToast("Syncing completed results & live stats from France...");
    try {
      const res = await fetch(`${API_BASE}/api/relay/sync`, { method: "POST" });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        setPubToast(data.error || "Sync failed.");
      } else {
        if (data.france_relay) setFranceRelay(data.france_relay);
        setPubToast(
          `✅ Synced! ${data.new_results || 0} new upload result(s)${data.stats_updated ? " + fresh live stats!" : "."}`
        );
      }
    } catch (err) {
      setPubToast(String(err));
    } finally {
      setPubBusy(false);
    }
  };

  const exportFriendZip = async () => {
    setPubBusy(true);
    setPubToast("Building ready-to-send france-relay-bundle.zip...");
    try {
      const res = await fetch(`${API_BASE}/api/relay/export-zip`, { method: "POST" });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        setPubToast(data.error || "Export failed.");
      } else {
        if (data.france_relay) setFranceRelay(data.france_relay);
        setPubToast(`✅ Built france-relay-bundle.zip (${data.size_kb} KB) — downloading now!`);
        window.open(`${API_BASE}/api/relay/download-zip`, "_blank");
      }
    } catch (err) {
      setPubToast(String(err));
    } finally {
      setPubBusy(false);
    }
  };

  const toggleRelayPlatform = (plat: string) => {
    setRelayPlatforms((prev) => {
      const exists = prev.includes(plat);
      const next = exists ? prev.filter((p) => p !== plat) : [...prev, plat];
      return next.length > 0 ? next : prev;
    });
  };

  const triggerFranceRelayQueue = async () => {
    const chosenRel = pubVideoRelPath || (snapshot?.videos?.[0]?.rel_path ?? "");
    if (!chosenRel) {
      setPubToast("Select a rendered Short first.");
      return;
    }
    const cleanTitle = pubTitle.trim();
    if (!cleanTitle) {
      setPubToast("Enter a video title before queuing for France.");
      return;
    }
    if (pubScheduleOn && !pubScheduleAt.trim()) {
      setPubToast("Pick a future date & time for scheduled publishing.");
      return;
    }
    setPubBusy(true);
    setPubToast(`Sending to France Drive queue (${relayPlatforms.map((p) => p.toUpperCase()).join(" · ")})...`);
    setPubLastUrl(null);
    try {
      const res = await fetch(`${API_BASE}/api/relay/queue`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          channel: selectedChannelSlug,
          rel_path: chosenRel,
          title: cleanTitle,
          caption: pubCaption.trim() || null,
          platforms: relayPlatforms,
          privacy: pubScheduleOn ? "private" : pubPrivacy,
          publish_at: pubScheduleOn ? pubScheduleAt : null,
        }),
      });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        setPubToast(`⚠️ ${data.error || "Could not send to France queue"}`);
      } else {
        if (data.france_relay) setFranceRelay(data.france_relay);
        setPubToast(`🇫🇷 Queued for France Relay! His PC will pick it up & publish automatically within ~20s.`);
      }
    } catch (err) {
      setPubToast(String(err));
    } finally {
      setPubBusy(false);
    }
  };

  useEffect(() => {
    if (activeTab === "pub") {
      refreshPublishHub();
    }
  }, [activeTab]);

  useEffect(() => {
    const onMsg = (ev: MessageEvent) => {
      if (ev.data && ev.data.type === "lacasa_oauth_done") {
        refreshPublishHub();
        setPubToast(ev.data.ok ? "✅ YouTube channel connected via API!" : "⚠️ Connection was not completed.");
      }
    };
    window.addEventListener("message", onMsg);
    return () => window.removeEventListener("message", onMsg);
  }, []);

  const openVideoInPublishHub = (v: VideoAsset) => {
    const slug = v.channel || (v.rel_path.includes("/") ? v.rel_path.split("/")[0] : primarySlug);
    selectChannel(slug);
    setPubVideoRelPath(v.rel_path);
    const cleanName = v.name
      .replace(/\.mp4$/i, "")
      .replace(/^[a-z0-9]+-\d{4}-\d{2}-\d{2}-\d{6}-?/i, "")
      .replace(/[-_]+/g, " ")
      .trim();
    if (cleanName && cleanName.length >= 4) {
      setPubTitle(cleanName);
    }
    const chInfo = pubHub?.channels?.find((c) => c.slug === slug);
    if (chInfo?.hashtags?.length && !pubCaption.trim()) {
      setPubCaption(chInfo.hashtags.join(" "));
    }
    setPubToast(null);
    setPubLastUrl(null);
    setActiveTab("pub");
  };

  const saveYoutubeKeys = async () => {
    const cid = ytClientIdInput.trim();
    const sec = ytClientSecretInput.trim();
    if (!cid || !sec) {
      setPubToast("Paste both your Google Client ID and Client Secret first.");
      return;
    }
    setPubBusy(true);
    setPubToast(null);
    try {
      const res = await fetch(`${API_BASE}/api/publish/config`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ youtube_client_id: cid, youtube_client_secret: sec }),
      });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        setPubToast(data.error || "Could not save keys.");
      } else {
        if (data.publish_hub) setPubHub(data.publish_hub);
        setYtClientIdInput("");
        setYtClientSecretInput("");
        setPubShowKeys(false);
        setPubToast("✅ Saved YouTube Master App keys! Now click CONNECT YOUTUBE on any channel.");
      }
    } catch (err) {
      setPubToast(String(err));
    } finally {
      setPubBusy(false);
    }
  };

  const connectYoutubeChannel = async (slug: string) => {
    setPubBusy(true);
    setPubToast(null);
    try {
      const res = await fetch(`${API_BASE}/api/publish/oauth/youtube/start`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ channel: slug }),
      });
      const data = await res.json();
      if (!res.ok || !data.ok || !data.auth_url) {
        setPubToast(data.error || "Could not start YouTube connection.");
      } else {
        window.open(data.auth_url, "_blank", "noopener,noreferrer");
        setPubToast("Opened Google sign-in tab — pick your channel account and click Allow!");
      }
    } catch (err) {
      setPubToast(String(err));
    } finally {
      setPubBusy(false);
    }
  };

  const disconnectPlatform = async (slug: string, platform: string) => {
    if (!window.confirm(`Disconnect ${platform.toUpperCase()} API for ${channelNameBySlug.get(slug) || slug}?`)) {
      return;
    }
    setPubBusy(true);
    try {
      const res = await fetch(`${API_BASE}/api/publish/disconnect`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ channel: slug, platform }),
      });
      const data = await res.json();
      if (data.publish_hub) setPubHub(data.publish_hub);
      setPubToast(`Disconnected ${platform.toUpperCase()} for ${channelNameBySlug.get(slug) || slug}.`);
    } catch (err) {
      setPubToast(String(err));
    } finally {
      setPubBusy(false);
    }
  };

  const triggerDirectPublish = async () => {
    const chosenRel = pubVideoRelPath || (snapshot?.videos?.[0]?.rel_path ?? "");
    if (!chosenRel) {
      setPubToast("Select a rendered Short first.");
      return;
    }
    const cleanTitle = pubTitle.trim();
    if (!cleanTitle) {
      setPubToast("Enter a video title before uploading.");
      return;
    }
    if (pubScheduleOn && !pubScheduleAt.trim()) {
      setPubToast("Pick a future date & time for scheduled publishing.");
      return;
    }
    if (pubPrivacy === "public" && !pubScheduleOn) {
      const ok = window.confirm(
        `Publish "${cleanTitle}" PUBLICLY right now to ${selectedChannel?.display_name || selectedChannelSlug}?`
      );
      if (!ok) return;
    }
    setPubBusy(true);
    setPubToast("Uploading via Zero-Chrome YouTube API...");
    setPubLastUrl(null);
    try {
      const res = await fetch(`${API_BASE}/api/publish/direct`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          channel: selectedChannelSlug,
          rel_path: chosenRel,
          title: cleanTitle,
          caption: pubCaption.trim() || null,
          platforms: ["youtube"],
          privacy: pubScheduleOn ? "private" : pubPrivacy,
          publish_at: pubScheduleOn ? pubScheduleAt : null,
          api_only: true,
        }),
      });
      const data = await res.json();
      const ytRes = (data.results || []).find((r: { platform?: string }) => r.platform === "youtube");
      if (!res.ok || !data.ok) {
        setPubToast(`⚠️ ${ytRes?.error || data.error || "Upload failed"}`);
      } else {
        const url = ytRes?.post_url || null;
        setPubLastUrl(url);
        setPubToast(
          pubScheduleOn
            ? `✅ Scheduled via YouTube API (0 Chrome)!`
            : pubPrivacy === "private"
            ? `✅ Uploaded Private Draft via YouTube API (0 Chrome)!`
            : `✅ Published (${pubPrivacy}) via YouTube API (0 Chrome)!`
        );
      }
    } catch (err) {
      setPubToast(String(err));
    } finally {
      setPubBusy(false);
    }
  };

  const triggerResume = async () => {
    if (!pausedJob) return;
    setBusyCmd(true);
    const resumeSlug =
      channelsList.find((c) => c.channel_id === pausedJob.channel_id)?.slug || selectedChannelSlug;
    try {
      const res = await fetch(`${API_BASE}/api/ceo/resume`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          job_id: pausedJob.job_id,
          channel: resumeSlug,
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
                <span
                  className="agent-tag-name"
                  style={ag.is_subagent ? { fontSize: 7.5, color: ag.accent, opacity: 0.92 } : undefined}
                >
                  {ag.name}
                </span>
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
              ["professor", "EXEC"],
              ["strategy", "STRAT"],
              ["meeting", "MEET"],
              ["scout", "SCOUT"],
              ["edit", "EDIT"],
              ["publish", "PUBLISH"],
              ["flow", "AI LAB"],
              ["rd", "R&D"],
              ["dept3d", "3D LAB"],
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
                {agents
                  .filter((ag) => !ag.is_subagent || ag.agent_id.startsWith("claude-") || ag.agent_id === "scriptwriter-3d")
                  .map((ag) => (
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
              className={`drawer-tab ${activeTab === "pub" ? "active" : ""}`}
              onClick={() => setActiveTab("pub")}
              style={{ color: activeTab === "pub" ? "#34d399" : undefined }}
              title="Zero-Chrome Direct API Publishing Hub"
            >
              PUB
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
                <div className="section-hdr">DEPARTMENTS &amp; HEADS</div>
                <div className="crew-chips">
                  {leadAgents.map((ag) => {
                    const subs = ag.department ? subAgentsByDept.get(ag.department) || [] : [];
                    return (
                      <button
                        key={ag.agent_id}
                        className={`crew-chip ${selectedId === ag.agent_id ? "selected" : ""}`}
                        onClick={() => selectAndFocus(ag.agent_id)}
                        title={`${ag.name} — ${ag.subtitle}${subs.length ? ` (${subs.map((s) => s.name).join(", ")})` : ""}`}
                      >
                        <span style={{ color: ag.accent }}>
                          {ag.name}
                          {subs.length > 0 ? (
                            <span style={{ color: "#64748b", fontSize: 7, marginLeft: 3 }}>+{subs.length}</span>
                          ) : null}
                        </span>
                        <span className={`status-dot ${ag.status}`} />
                      </button>
                    );
                  })}
                </div>

                {selectedAgent ? (() => {
                  const deptSubs = selectedAgent.department
                    ? subAgentsByDept.get(selectedAgent.department) || []
                    : [];
                  const chatTargetLead = leadAgents.find((l) => l.agent_id === resolveChatLeadId(selectedAgent.agent_id));
                  return (
                    <div className="status-box">
                      <div className="status-box-top">
                        <span className="status-box-name" style={{ color: selectedAgent.accent }}>
                          {selectedAgent.name}
                        </span>
                        <span className={`status-dot ${selectedAgent.status}`} />
                      </div>
                      <div style={{ fontSize: 9.5, color: "#64748b", marginBottom: 3 }}>
                        {selectedAgent.subtitle}
                      </div>
                      <div className="status-box-msg">{selectedAgent.message}</div>
                      {deptSubs.length > 0 ? (
                        <div className="compact-pill-row" style={{ marginTop: 6 }}>
                          {deptSubs.map((sub) => (
                            <button
                              key={sub.agent_id}
                              type="button"
                              className={`compact-pill ${selectedId === sub.agent_id ? "active" : ""}`}
                              onClick={() => selectAndFocus(sub.agent_id)}
                              title={`${sub.name} (${sub.subtitle}): ${sub.message}`}
                            >
                              <span className={`status-dot ${sub.status}`} style={{ marginRight: 4 }} />
                              {sub.name}
                            </button>
                          ))}
                        </div>
                      ) : null}
                      <button
                        type="button"
                        className="px-btn cyan"
                        style={{ marginTop: 6, width: "100%", fontSize: 8.5, padding: "5px 8px" }}
                        onClick={() => openDirectChat(selectedAgent.agent_id)}
                      >
                        🔒 PRIVATE CHAT WITH {(chatTargetLead?.name || selectedAgent.name).toUpperCase()}
                      </button>
                    </div>
                  );
                })() : null}

                <div className="control-box">
                  <div className="section-hdr">DISPATCH</div>
                  {channelsList.length > 1 ? (
                    <div className="channel-switcher">
                      <div className="field-label">Active Channel (Shared Crew)</div>
                      <div className="channel-pill-row">
                        {channelsList.map((c) => {
                          const isSelected = c.slug === selectedChannelSlug;
                          return (
                            <button
                              key={c.slug}
                              type="button"
                              className={`channel-pill ${isSelected ? "active" : ""}`}
                              onClick={() => selectChannel(c.slug)}
                              title={`${c.display_name} (${c.handle}) — ${c.niche}`}
                            >
                              <span className="channel-pill-name">{c.display_name}</span>
                              <span className="channel-pill-sub">{c.handle}</span>
                            </button>
                          );
                        })}
                      </div>
                    </div>
                  ) : null}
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
                        title="Luke runs a real Pre-Production Strategy Meeting to lock in a fresh title, custom TikTok/IG queries, SIMO visual rules, and SYC pacing/label brief."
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
                        value={manualChannel || selectedChannelSlug}
                        onChange={(e) => selectChannel(e.target.value)}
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
                        title="Downloads your exact links -> SYC Vision edits -> Renders -> Stages Safe Drafts on all 4 platforms"
                      >
                        RUN MANUAL FULL (DRAFT)
                      </button>

                      <button
                        className="px-btn amber"
                        disabled={isBusy}
                        onClick={() => triggerManualRun({ skip_publish: true })}
                        title="Downloads your exact links -> SYC Vision edits -> Renders MP4 only (no upload)"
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
                        Include Luke Strategy Meeting
                      </label>
                      {channelsList.length > 1 ? (
                        <div>
                          <div className="field-label" style={{ marginBottom: 4 }}>
                            Channels in Daily Queue (Sequential)
                          </div>
                          <div className="compact-pill-row">
                            {channelsList.map((c) => {
                              const enabled = (schedSnap?.config.channels ?? [primarySlug]).includes(c.slug);
                              return (
                                <button
                                  key={c.slug}
                                  type="button"
                                  disabled={schedBusy}
                                  className={`compact-pill ${enabled ? "sched-on" : ""}`}
                                  onClick={() => toggleSchedulerChannel(c.slug)}
                                  title={
                                    enabled
                                      ? `Included in sequential daily queue (${c.display_name})`
                                      : `Click to add ${c.display_name} to daily queue`
                                  }
                                >
                                  {enabled ? "✓ " : "+ "}
                                  {c.display_name}
                                </button>
                              );
                            })}
                          </div>
                        </div>
                      ) : null}
                    </>
                  ) : null}

                  <div style={{ fontSize: 10, color: "#94a3b8", display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                    <span>
                      {schedSnap?.active_run
                        ? `Running: ${channelNameBySlug.get(schedSnap.active_run.channel) || schedSnap.active_run.channel}`
                        : schedSnap?.next_run_label
                        ? schedSnap.next_run_label
                        : (schedSnap?.config.channels ?? [primarySlug]).every((s) => Boolean(schedSnap?.done_today?.[s]))
                        ? `Today (${schedSnap?.today}): Done ✅`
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

            {activeTab === "pub" ? (() => {
              const ytApp = pubHub?.apps?.youtube;
              const ytConfigured = Boolean(ytApp?.configured);
              const metaConfigured = Boolean(franceRelay?.apps?.meta?.configured);
              const ttConfigured = Boolean(franceRelay?.apps?.tiktok?.configured);
              const redirectUri = ytApp?.redirect_uri || "http://127.0.0.1:8787/api/publish/oauth/youtube/callback";
              const driveRedirectUri = franceRelay?.redirect_uri || "http://127.0.0.1:8787/api/relay/oauth/drive/callback";
              const hubChannels = pubHub?.channels ?? [];
              const activeHubCh = hubChannels.find((c) => c.slug === selectedChannelSlug) ?? hubChannels[0];
              const activeYtConnected = Boolean(activeHubCh?.connections?.youtube?.connected);
              const allVideos = snapshot?.videos ?? [];
              const activeVideoVal = pubVideoRelPath || allVideos[0]?.rel_path || "";
              const driveConnected = Boolean(franceRelay?.drive_connected);
              const statsBySlug = franceRelay?.stats?.channels ?? {};
              const activeChStats = statsBySlug[selectedChannelSlug];

              return (
                <>
                  {/* TOP MODE SWITCHER: 🇫🇷 FRANCE RELAY (ALL 4) | ⚡ LOCAL YT */}
                  <div className="dispatch-tabs">
                    <button
                      type="button"
                      className={`dispatch-tab ${pubMode === "france" ? "active" : ""}`}
                      onClick={() => setPubMode("france")}
                      title="2-Way Google Drive Queue + Auto-Stats Sync (YT / IG / FB / TT uploaded from France!)"
                    >
                      🇫🇷 FRANCE RELAY
                    </button>
                    <button
                      type="button"
                      className={`dispatch-tab ${pubMode === "local" ? "active" : ""}`}
                      onClick={() => setPubMode("local")}
                      title="Upload directly to YouTube from this PC via API"
                    >
                      ⚡ LOCAL YT
                    </button>
                  </div>

                  {pubMode === "france" ? (
                    <>
                      {/* 1. 2-WAY GOOGLE DRIVE BRIDGE & FRIEND ZIP EXPORTER */}
                      <div className="control-box">
                        <div className="status-box-top">
                          <span className="section-hdr" style={{ color: "#34d399" }}>
                            2-WAY FRANCE DRIVE RELAY
                          </span>
                          <span className={`pub-badge ${driveConnected ? "ok" : ""}`}>
                            {driveConnected ? "DRIVE LIVE" : "CONNECT"}
                          </span>
                        </div>
                        <div style={{ fontSize: 10.5, color: "#94a3b8", lineHeight: 1.4 }}>
                          All 4 platforms (<strong>YT · IG · FB · TT</strong>) upload from France &amp; sync live views/stats back here automatically.
                        </div>

                        <div className="btn-row">
                          <button
                            type="button"
                            className="px-btn cyan"
                            style={{ flex: 1, fontSize: 7.5, padding: "6px 6px" }}
                            disabled={pubBusy || !ytConfigured}
                            onClick={connectRelayDrive}
                            title={ytConfigured ? "Connect Google Drive to create the shared relay folder" : "Save your Google Client ID & Secret below first"}
                          >
                            {driveConnected ? "RECONNECT DRIVE" : "CONNECT DRIVE"}
                          </button>
                          <button
                            type="button"
                            className="px-btn"
                            style={{ fontSize: 7.5, padding: "6px 7px", borderColor: "#10b981", color: "#6ee7b7" }}
                            disabled={pubBusy || !driveConnected}
                            onClick={syncFranceRelay}
                            title="Pull upload results & fresh YT/IG/FB/TT stats from France now"
                          >
                            SYNC NOW
                          </button>
                        </div>

                        {driveConnected ? (
                          <>
                            <div style={{ fontSize: 10, color: "#6ee7b7" }}>
                              ✅ {franceRelay?.drive_email || "Google Drive Connected"}
                              {franceRelay?.drive_folder_url ? (
                                <>
                                  {" · "}
                                  <a href={franceRelay.drive_folder_url} target="_blank" rel="noreferrer" style={{ color: "#67e8f9" }}>
                                    Open &amp; Share Folder ↗
                                  </a>
                                </>
                              ) : null}
                            </div>
                            <div className="pub-uri-row">
                              <input
                                type="text"
                                className="px-input"
                                style={{ flex: 1, fontSize: 10 }}
                                value={relayFolderInput}
                                onChange={(e) => setRelayFolderInput(e.target.value)}
                                placeholder="Drive Folder ID (auto-created)"
                              />
                              <button
                                type="button"
                                className="px-btn"
                                style={{ padding: "5px 7px", fontSize: 7.5 }}
                                disabled={pubBusy}
                                onClick={saveRelayFolder}
                              >
                                SET
                              </button>
                            </div>
                          </>
                        ) : null}

                        <button
                          type="button"
                          className="px-btn amber"
                          style={{ fontSize: 8, padding: "7px 8px" }}
                          disabled={pubBusy}
                          onClick={exportFriendZip}
                          title="Generates france-relay-bundle.zip pre-filled with Master App keys & Drive Folder ID (zero Algeria tokens!)"
                        >
                          📦 EXPORT FRIEND ZIP (france-relay-bundle.zip)
                        </button>
                      </div>

                      {/* 2. MASTER APP KEYS (1-TIME FOR ALL 4 PLATFORMS & ALL CHANNELS) */}
                      <div className="control-box">
                        <div className="status-box-top">
                          <span className="section-hdr">MASTER APP KEYS (1-TIME)</span>
                          <button
                            type="button"
                            className="px-btn"
                            style={{ padding: "2px 6px", fontSize: 7.5 }}
                            onClick={() => setPubShowKeys((v) => !v)}
                          >
                            {(!ytConfigured || pubShowKeys) ? "HIDE" : "EDIT"}
                          </button>
                        </div>
                        <div className="compact-pill-row">
                          <span className={`pub-badge ${ytConfigured ? "ok" : ""}`}>GOOGLE {ytConfigured ? "✓" : "○"}</span>
                          <span className={`pub-badge ${metaConfigured ? "ok" : ""}`}>META IG/FB {metaConfigured ? "✓" : "○"}</span>
                          <span className={`pub-badge ${ttConfigured ? "ok" : ""}`}>TIKTOK {ttConfigured ? "✓" : "○"}</span>
                        </div>
                        {(!ytConfigured || pubShowKeys) ? (
                          <>
                            <div className="field-label">Algeria Drive Redirect URI</div>
                            <div className="pub-uri-row">
                              <span className="pub-uri-code" title={driveRedirectUri}>{driveRedirectUri}</span>
                              <button
                                type="button"
                                className="px-btn"
                                style={{ padding: "4px 6px", fontSize: 7.5 }}
                                onClick={() => {
                                  navigator.clipboard?.writeText(driveRedirectUri).catch(() => {});
                                  setPubToast("Copied Drive Redirect URI!");
                                }}
                              >
                                COPY
                              </button>
                            </div>
                            <div className="field-label">Google Cloud (Drive + YouTube)</div>
                            <input
                              type="text"
                              className="px-input"
                              value={ytClientIdInput}
                              onChange={(e) => setYtClientIdInput(e.target.value)}
                              placeholder={ytConfigured ? "Google Client ID (saved — leave blank to keep)" : "Google OAuth Client ID"}
                            />
                            <input
                              type="password"
                              className="px-input"
                              value={ytClientSecretInput}
                              onChange={(e) => setYtClientSecretInput(e.target.value)}
                              placeholder="Google OAuth Client Secret"
                            />
                            <div className="field-label">Meta Developer App (Instagram + Facebook)</div>
                            <input
                              type="text"
                              className="px-input"
                              value={metaAppIdInput}
                              onChange={(e) => setMetaAppIdInput(e.target.value)}
                              placeholder={metaConfigured ? "Meta App ID (saved)" : "Meta App ID"}
                            />
                            <input
                              type="password"
                              className="px-input"
                              value={metaAppSecretInput}
                              onChange={(e) => setMetaAppSecretInput(e.target.value)}
                              placeholder="Meta App Secret"
                            />
                            <div className="field-label">TikTok Developer App (Drafts + Stats)</div>
                            <input
                              type="text"
                              className="px-input"
                              value={ttClientKeyInput}
                              onChange={(e) => setTtClientKeyInput(e.target.value)}
                              placeholder={ttConfigured ? "TikTok Client Key (saved)" : "TikTok Client Key"}
                            />
                            <input
                              type="password"
                              className="px-input"
                              value={ttClientSecretInput}
                              onChange={(e) => setTtClientSecretInput(e.target.value)}
                              placeholder="TikTok Client Secret"
                            />
                            <button
                              type="button"
                              className="px-btn cyan"
                              disabled={pubBusy}
                              onClick={saveMasterApiKeys}
                            >
                              SAVE MASTER APP KEYS
                            </button>
                          </>
                        ) : null}
                      </div>

                      {/* 3. SEND SHORT TO FRANCE QUEUE (ALL 4 PLATFORMS) */}
                      <div className="control-box">
                        <div className="section-hdr" style={{ color: "#67e8f9" }}>
                          SEND TO FRANCE QUEUE
                        </div>

                        {channelsList.length > 1 ? (
                          <div className="compact-pill-row">
                            {channelsList.map((c) => (
                              <button
                                key={c.slug}
                                type="button"
                                className={`compact-pill ${c.slug === selectedChannelSlug ? "active" : ""}`}
                                onClick={() => selectChannel(c.slug)}
                              >
                                {c.display_name}
                              </button>
                            ))}
                          </div>
                        ) : null}

                        <div className="field-label">Target Platforms (Uploaded From France)</div>
                        <div className="compact-pill-row">
                          {(["youtube", "instagram", "facebook", "tiktok"] as const).map((plat) => {
                            const on = relayPlatforms.includes(plat);
                            const lbl = plat === "youtube" ? "YT" : plat === "instagram" ? "IG" : plat === "facebook" ? "FB" : "TT";
                            return (
                              <button
                                key={plat}
                                type="button"
                                className={`compact-pill ${on ? "sched-on" : ""}`}
                                onClick={() => toggleRelayPlatform(plat)}
                              >
                                {on ? "✓ " : "+ "}
                                {lbl}
                              </button>
                            );
                          })}
                        </div>

                        <div className="field-label">Rendered Short (.mp4)</div>
                        <select
                          className="px-select"
                          value={activeVideoVal}
                          onChange={(e) => setPubVideoRelPath(e.target.value)}
                        >
                          {allVideos.length === 0 ? (
                            <option value="">No rendered Shorts yet</option>
                          ) : (
                            allVideos.map((v) => {
                              const slug = v.channel || (v.rel_path.includes("/") ? v.rel_path.split("/")[0] : primarySlug);
                              const chLbl = channelNameBySlug.get(slug) || slug;
                              return (
                                <option key={v.rel_path} value={v.rel_path}>
                                  [{chLbl}] {v.name} ({v.size_mb} MB)
                                </option>
                              );
                            })
                          )}
                        </select>

                        <div className="field-label">Short Title</div>
                        <input
                          type="text"
                          className="px-input"
                          value={pubTitle}
                          onChange={(e) => setPubTitle(e.target.value)}
                          placeholder="Ranking Funniest Animal Fails"
                        />

                        <div className="field-label">Caption &amp; Hashtags (Optional)</div>
                        <textarea
                          className="chat-textarea"
                          style={{ minHeight: 46 }}
                          value={pubCaption}
                          onChange={(e) => setPubCaption(e.target.value)}
                          placeholder="Leave blank to auto-generate with channel hashtags..."
                        />

                        <div className="field-label">Mode</div>
                        <div className="sched-modes">
                          <button
                            type="button"
                            className={`sched-mode-btn ${!pubScheduleOn && pubPrivacy === "private" ? "active-drafts" : ""}`}
                            onClick={() => {
                              setPubScheduleOn(false);
                              setPubPrivacy("private");
                            }}
                          >
                            SAFE
                            <br />
                            DRAFT
                          </button>
                          <button
                            type="button"
                            className={`sched-mode-btn ${pubScheduleOn ? "active-semi" : ""}`}
                            onClick={() => {
                              setPubScheduleOn(true);
                              setPubPrivacy("private");
                            }}
                          >
                            SCHEDULE
                            <br />
                            LATER
                          </button>
                          <button
                            type="button"
                            className={`sched-mode-btn ${!pubScheduleOn && pubPrivacy === "public" ? "active-manual" : ""}`}
                            style={!pubScheduleOn && pubPrivacy === "public" ? { borderColor: "#e11d48", color: "#fda4af" } : undefined}
                            onClick={() => {
                              setPubScheduleOn(false);
                              setPubPrivacy("public");
                            }}
                          >
                            PUBLISH
                            <br />
                            LIVE
                          </button>
                        </div>

                        {pubScheduleOn ? (
                          <input
                            type="datetime-local"
                            className="px-input"
                            value={pubScheduleAt}
                            onChange={(e) => setPubScheduleAt(e.target.value)}
                          />
                        ) : null}

                        <button
                          type="button"
                          className="px-btn primary"
                          disabled={pubBusy || !driveConnected || !activeVideoVal || !pubTitle.trim()}
                          onClick={triggerFranceRelayQueue}
                        >
                          {pubBusy ? "SENDING TO DRIVE…" : "🇫🇷 SEND TO FRANCE QUEUE"}
                        </button>

                        {pubToast ? (
                          <div className="rd-status-pill info" style={{ fontSize: 10, wordBreak: "break-word" }}>
                            {pubToast}
                          </div>
                        ) : null}
                      </div>

                      {/* 4. LIVE MULTI-PLATFORM STATS FROM FRANCE (FEEDS HQ + BERLIN + /report!) */}
                      <div className="control-box">
                        <div className="status-box-top">
                          <span className="section-hdr" style={{ color: "#fbbf24" }}>
                            LIVE STATS FROM FRANCE
                          </span>
                          <span style={{ fontSize: 9, color: "#64748b" }}>
                            {franceRelay?.stats?.updated_at ? franceRelay.stats.updated_at.slice(5, 16).replace("T", " ") : "waiting"}
                          </span>
                        </div>
                        {activeChStats?.summary ? (
                          <>
                            <div className="pub-conn-card">
                              <div className="pub-conn-head">
                                <span className="pub-conn-title">{activeChStats.display_name}</span>
                                <span style={{ fontSize: 10, color: "#6ee7b7" }}>
                                  {activeChStats.summary.total_followers.toLocaleString()} fol · {activeChStats.summary.total_views.toLocaleString()} views
                                </span>
                              </div>
                              <div className="compact-pill-row">
                                {Object.entries(activeChStats.platforms || {}).map(([pn, pd]) =>
                                  pd?.ok ? (
                                    <span key={pn} className="pub-badge ok">
                                      {pn.toUpperCase()}: {(pd.subscribers ?? pd.followers ?? 0).toLocaleString()}
                                    </span>
                                  ) : null
                                )}
                              </div>
                            </div>
                            {(activeChStats.summary.top_videos || []).slice(0, 3).map((tv, idx) => (
                              <div key={`${tv.platform}-${tv.id || idx}`} className="pub-history-item">
                                <div className="pub-conn-head">
                                  <strong style={{ color: "#fde68a" }}>
                                    [{tv.platform.toUpperCase()}] {tv.views.toLocaleString()} views
                                  </strong>
                                  {tv.likes ? <span style={{ color: "#94a3b8" }}>♥ {tv.likes.toLocaleString()}</span> : null}
                                </div>
                                <span style={{ color: "#cbd5e1" }}>{tv.title}</span>
                              </div>
                            ))}
                          </>
                        ) : (
                          <div style={{ fontSize: 10.5, color: "#94a3b8", lineHeight: 1.4 }}>
                            Once your friend runs <code>start-france-relay.bat</code> in France, live views, followers &amp; top videos across YT, IG, FB &amp; TikTok sync right here (and into Luke &amp; <code>/report</code>) automatically!
                          </div>
                        )}
                      </div>

                      {/* 5. FRANCE RELAY QUEUE & RESULTS */}
                      {(franceRelay?.queued_jobs?.length || franceRelay?.results?.length) ? (
                        <div className="control-box">
                          <div className="section-hdr">FRANCE QUEUE &amp; RESULTS</div>
                          {(franceRelay?.results ?? []).slice(0, 5).map((r) => (
                            <div key={r.job_id} className={`pub-history-item ${r.ok ? "" : "err"}`}>
                              <div className="pub-conn-head">
                                <strong style={{ color: "#e2e8f0" }}>{r.display_name}</strong>
                                <span style={{ color: r.ok ? "#6ee7b7" : "#fda4af" }}>{r.ok ? "UPLOADED 🇫🇷" : "PARTIAL"}</span>
                              </div>
                              <div style={{ color: "#cbd5e1" }}>{r.title}</div>
                              <div className="compact-pill-row" style={{ marginTop: 3 }}>
                                {(r.results || []).map((it) => (
                                  <span key={it.platform} className={`pub-badge ${it.ok ? "ok" : ""}`}>
                                    {it.ok ? "✅" : "⚠️"} {it.platform.toUpperCase()}
                                  </span>
                                ))}
                              </div>
                            </div>
                          ))}
                          {(franceRelay?.queued_jobs ?? [])
                            .filter((q) => q.status === "queued_for_france")
                            .slice(0, 4)
                            .map((q) => (
                              <div key={q.job_id} className="pub-history-item" style={{ borderLeftColor: "#38bdf8" }}>
                                <div className="pub-conn-head">
                                  <strong style={{ color: "#e2e8f0" }}>{q.display_name}</strong>
                                  <span style={{ color: "#67e8f9" }}>IN DRIVE QUEUE</span>
                                </div>
                                <div style={{ color: "#cbd5e1" }}>{q.title}</div>
                              </div>
                            ))}
                        </div>
                      ) : null}
                    </>
                  ) : (
                    <>
                      {/* LOCAL DIRECT YOUTUBE MODE */}
                      <div className="control-box">
                        <div className="status-box-top">
                          <span className="section-hdr" style={{ color: "#34d399" }}>
                            LOCAL YOUTUBE API (0 CHROME)
                          </span>
                          <span className={`pub-badge ${ytConfigured ? "ok" : ""}`}>
                            {ytConfigured ? "YT APP OK" : "SETUP"}
                          </span>
                        </div>
                        {hubChannels.map((hc) => {
                          const yt = hc.connections.youtube;
                          return (
                            <div key={hc.slug} className="pub-conn-card">
                              <div className="pub-conn-head">
                                <span className="pub-conn-title">{hc.display_name}</span>
                                <span style={{ fontSize: 9.5, color: "#64748b" }}>{hc.handle}</span>
                              </div>
                              <div className="pub-plat-row">
                                <span style={{ color: yt.connected ? "#6ee7b7" : "#cbd5e1" }}>
                                  {yt.connected ? `✅ YT: ${yt.account_name || hc.display_name}` : "YouTube Data API"}
                                </span>
                                {yt.connected ? (
                                  <button
                                    type="button"
                                    className="px-btn"
                                    style={{ padding: "2px 6px", fontSize: 7.5, borderColor: "#475569", color: "#94a3b8" }}
                                    disabled={pubBusy}
                                    onClick={() => disconnectPlatform(hc.slug, "youtube")}
                                  >
                                    UNLINK
                                  </button>
                                ) : (
                                  <button
                                    type="button"
                                    className="px-btn cyan"
                                    style={{ padding: "3px 7px", fontSize: 7.5 }}
                                    disabled={pubBusy || !ytConfigured}
                                    onClick={() => connectYoutubeChannel(hc.slug)}
                                  >
                                    CONNECT YT
                                  </button>
                                )}
                              </div>
                            </div>
                          );
                        })}
                        <div className="field-label">Local YouTube Redirect URI</div>
                        <div className="pub-uri-row">
                          <span className="pub-uri-code" title={redirectUri}>{redirectUri}</span>
                          <button
                            type="button"
                            className="px-btn"
                            style={{ padding: "4px 6px", fontSize: 7.5 }}
                            onClick={() => {
                              navigator.clipboard?.writeText(redirectUri).catch(() => {});
                              setPubToast("Copied YouTube Redirect URI!");
                            }}
                          >
                            COPY
                          </button>
                        </div>
                      </div>

                      <div className="control-box">
                        <div className="section-hdr" style={{ color: "#67e8f9" }}>
                          DIRECT LOCAL YOUTUBE UPLOAD
                        </div>
                        {channelsList.length > 1 ? (
                          <div className="compact-pill-row">
                            {channelsList.map((c) => (
                              <button
                                key={c.slug}
                                type="button"
                                className={`compact-pill ${c.slug === selectedChannelSlug ? "active" : ""}`}
                                onClick={() => selectChannel(c.slug)}
                              >
                                {c.display_name}
                              </button>
                            ))}
                          </div>
                        ) : null}
                        <select
                          className="px-select"
                          value={activeVideoVal}
                          onChange={(e) => setPubVideoRelPath(e.target.value)}
                        >
                          {allVideos.map((v) => (
                            <option key={v.rel_path} value={v.rel_path}>
                              {v.name} ({v.size_mb} MB)
                            </option>
                          ))}
                        </select>
                        <input
                          type="text"
                          className="px-input"
                          value={pubTitle}
                          onChange={(e) => setPubTitle(e.target.value)}
                          placeholder="Ranking Funniest Animal Fails"
                        />
                        <textarea
                          className="chat-textarea"
                          style={{ minHeight: 46 }}
                          value={pubCaption}
                          onChange={(e) => setPubCaption(e.target.value)}
                          placeholder="Optional caption & hashtags..."
                        />
                        <button
                          type="button"
                          className="px-btn primary"
                          disabled={pubBusy || !activeYtConnected || !activeVideoVal || !pubTitle.trim()}
                          onClick={triggerDirectPublish}
                        >
                          {pubBusy ? "UPLOADING VIA API…" : "UPLOAD TO YOUTUBE (0 CHROME)"}
                        </button>
                        {pubToast ? (
                          <div className="rd-status-pill info" style={{ fontSize: 10, wordBreak: "break-word" }}>
                            {pubToast}
                            {pubLastUrl ? (
                              <div style={{ marginTop: 4 }}>
                                <a href={pubLastUrl} target="_blank" rel="noreferrer" style={{ color: "#6ee7b7" }}>
                                  ▶ Open on YouTube
                                </a>
                              </div>
                            ) : null}
                          </div>
                        ) : null}
                      </div>
                    </>
                  )}
                </>
              );
            })() : null}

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
                  {channelsList.length > 1 ? (
                    <div className="compact-pill-row" style={{ marginTop: 4 }}>
                      {channelsList.map((c) => (
                        <button
                          key={c.slug}
                          type="button"
                          className={`compact-pill ${c.slug === selectedChannelSlug ? "active" : ""}`}
                          onClick={() => selectChannel(c.slug)}
                        >
                          {c.display_name}
                        </button>
                      ))}
                    </div>
                  ) : null}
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
                    Click CALL MEETING to gather The Professor, Luke, Flow, SIMO, SYC &amp; PJ around the conference table.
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

            {activeTab === "rd" ? (() => {
              const allProps = (rdStore?.proposals ?? []).filter((p) => p.status !== "discarded");
              const pendingProps = allProps.filter(
                (p) => p.status !== "merged" && p.status !== "rolled_back"
              );
              const doneProps = allProps.filter(
                (p) => p.status === "merged" || p.status === "rolled_back"
              );

              const toPlain = (raw?: string | null, fallback = "") => {
                const txt = (raw || fallback || "")
                  .replace(/`[^`]+`/g, "")
                  .replace(/studio\/[\w./-]+/gi, "the studio")
                  .replace(/\(lines?\s*\d+[-–\d,\s]*\)/gi, "")
                  .replace(/\s+/g, " ")
                  .trim();
                return txt.length > 180 ? `${txt.slice(0, 177).trim()}…` : txt;
              };

              const friendlyStatus = (st: string) => {
                if (st === "proposed") return "NEW IDEA";
                if (st === "building") return "BUILDING…";
                if (st === "prototype_ready") return "READY";
                if (st === "merged") return "APPLIED";
                if (st === "failed") return "RETRY";
                if (st === "rolled_back") return "UNDONE";
                return st.toUpperCase();
              };

              const friendlyDate = (iso?: string) => {
                if (!iso) return "";
                try {
                  return new Date(iso).toLocaleDateString(undefined, { month: "short", day: "numeric" });
                } catch {
                  return iso.slice(0, 10);
                }
              };

              return (
                <>
                  {/* 1. CLEAN EXECUTIVE HEADER FOR PALERMO */}
                  <div className="rd-hero">
                    <div className="status-box-top">
                      <span className="section-hdr" style={{ color: "#a3e635" }}>
                        PALERMO • ENGINEER
                      </span>
                      <button
                        type="button"
                        className="px-btn"
                        style={{ padding: "3px 7px", fontSize: 7.5, borderColor: "#4d7c0f", color: "#bef264" }}
                        onClick={() => {
                          selectAndFocus("systems-engineer");
                          setChatOpen(true);
                        }}
                        title="Open direct private chat with Palermo"
                      >
                        💬 CHAT
                      </button>
                    </div>
                    <div className="rd-subcopy">
                      Checks your studio for bugs &amp; upgrades, explains them simply, and tests every fix safely before applying.
                    </div>
                    <div className="rd-check-row">
                      <input
                        type="text"
                        className="px-input"
                        value={rdFocus}
                        onChange={(e) => setRdFocus(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter" && !rdBusy) triggerRdAudit();
                        }}
                        placeholder="Optional focus (or leave blank)"
                      />
                      <button
                        type="button"
                        className="px-btn rd-primary-btn"
                        disabled={rdBusy}
                        onClick={triggerRdAudit}
                      >
                        {rdBusy ? "CHECKING…" : "CHECK STUDIO"}
                      </button>
                    </div>

                    {rdToast ? (
                      <div className="rd-status-pill info">{rdToast}</div>
                    ) : rdStore?.last_verdict ? (
                      <div className={`rd-status-pill ${rdStore.last_verdict === "KEEP_BASE" ? "ok" : "info"}`}>
                        <strong>
                          {rdStore.last_verdict === "KEEP_BASE"
                            ? "✅ Studio is healthy"
                            : "💡 Last check:"}
                        </strong>{" "}
                        {rdStore.last_summary ? toPlain(rdStore.last_summary) : "No issues found."}
                      </div>
                    ) : null}
                  </div>

                  {/* 2. CLEAN 3-TAB SWITCHER */}
                  <div className="rd-subtabs">
                    <button
                      type="button"
                      className={`rd-subtab ${rdSubTab === "pending" ? "active" : ""}`}
                      onClick={() => setRdSubTab("pending")}
                    >
                      PENDING ({pendingProps.length})
                    </button>
                    <button
                      type="button"
                      className={`rd-subtab ${rdSubTab === "request" ? "active" : ""}`}
                      onClick={() => setRdSubTab("request")}
                    >
                      + REQUEST
                    </button>
                    <button
                      type="button"
                      className={`rd-subtab ${rdSubTab === "history" ? "active" : ""}`}
                      onClick={() => setRdSubTab("history")}
                    >
                      DONE ({doneProps.length})
                    </button>
                  </div>

                  {/* 3A. PENDING PROPOSALS — PLAIN ENGLISH ONLY */}
                  {rdSubTab === "pending" ? (
                    pendingProps.length === 0 ? (
                      <div className="rd-empty">
                        <div style={{ fontSize: 12, color: "#e2e8f0", fontWeight: 600 }}>
                          ✨ All caught up!
                        </div>
                        <div style={{ fontSize: 11, color: "#94a3b8", lineHeight: 1.45 }}>
                          Nothing waiting for your approval. Click <strong>CHECK STUDIO</strong> above to scan for issues, or open{" "}
                          <strong>+ REQUEST</strong> to ask Palermo for a new feature.
                        </div>
                      </div>
                    ) : (
                      pendingProps.map((p) => {
                        const problem = toPlain(p.plain_problem, p.evidence);
                        const plan = toPlain(p.plain_fix, p.why_it_fits_owner || p.implementation_plan);
                        return (
                          <div key={p.id} className="rd-card">
                            <div className="rd-card-head">
                              <span className="rd-card-title">{p.title}</span>
                              <span className={`rd-badge ${p.status}`}>{friendlyStatus(p.status)}</span>
                            </div>

                            {problem ? (
                              <div className="rd-field">
                                <span className="rd-field-lbl">PROBLEM</span>
                                <span className="rd-field-txt">{problem}</span>
                              </div>
                            ) : null}

                            {plan ? (
                              <div className="rd-field">
                                <span className="rd-field-lbl fix">FIX PLAN</span>
                                <span className="rd-field-txt">{plan}</span>
                              </div>
                            ) : null}

                            {p.status === "prototype_ready" ? (
                              <div className="rd-ready-note">
                                ✅ Tested safely in Palermo&apos;s sandbox — ready to apply.
                              </div>
                            ) : null}

                            {p.status === "failed" ? (
                              <div className="rd-fail-note">
                                ⚠️ Palermo hit a snag testing this fix. Click Retry or Skip.
                              </div>
                            ) : null}

                            <div className="rd-actions">
                              {p.status === "proposed" || p.status === "failed" ? (
                                <button
                                  type="button"
                                  className="px-btn rd-primary-btn"
                                  disabled={rdBusy}
                                  onClick={() =>
                                    runRdProposalAction(p.id, "prototype", `Palermo is safely building '${p.title}'...`)
                                  }
                                >
                                  {p.status === "failed" ? "RETRY FIX" : "BUILD FIX"}
                                </button>
                              ) : null}
                              {p.status === "prototype_ready" ? (
                                <button
                                  type="button"
                                  className="px-btn cyan"
                                  style={{ flex: 1, padding: "6px 8px", fontSize: 8 }}
                                  disabled={rdBusy}
                                  onClick={() =>
                                    runRdProposalAction(p.id, "merge", `Applying '${p.title}' to your studio...`)
                                  }
                                >
                                  APPLY FIX
                                </button>
                              ) : null}
                              <button
                                type="button"
                                className="px-btn rd-skip-btn"
                                disabled={rdBusy}
                                onClick={() => runRdProposalAction(p.id, "discard", "Skipping...")}
                              >
                                SKIP
                              </button>
                            </div>
                          </div>
                        );
                      })
                    )
                  ) : null}

                  {/* 3B. REQUEST A FEATURE OR SEARCH TOOLS */}
                  {rdSubTab === "request" ? (
                    <>
                      <div className="control-box">
                        <div className="section-hdr" style={{ color: "#67e8f9" }}>
                          ASK PALERMO TO BUILD SOMETHING
                        </div>
                        <input
                          type="text"
                          className="px-input"
                          value={rdCustomTitle}
                          onChange={(e) => setRdCustomTitle(e.target.value)}
                          placeholder="Short name (e.g. Louder background music)"
                        />
                        <textarea
                          className="chat-textarea"
                          style={{ minHeight: 58 }}
                          value={rdCustomGoal}
                          onChange={(e) => setRdCustomGoal(e.target.value)}
                          placeholder="Explain in simple English what you want Palermo to fix or add..."
                        />
                        <button
                          type="button"
                          className="px-btn cyan"
                          style={{ padding: "7px 10px" }}
                          disabled={rdBusy || !rdCustomTitle.trim() || !rdCustomGoal.trim()}
                          onClick={submitCustomRdProposal}
                        >
                          SEND TO PALERMO
                        </button>
                      </div>

                      <div className="control-box">
                        <div className="section-hdr">FIND READY-MADE TOOLS</div>
                        <div className="rd-subcopy">
                          Before building custom code, Palermo can check if a trusted skill already exists ({installedSkills.length} active).
                        </div>
                        <input
                          type="text"
                          className="px-input"
                          value={ecoNeed}
                          onChange={(e) => setEcoNeed(e.target.value)}
                          onKeyDown={(e) => {
                            if (e.key === "Enter" && !rdBusy) triggerRdEcosystem();
                          }}
                          placeholder="e.g. YouTube analytics or audio cleanup"
                        />
                        <button
                          type="button"
                          className="px-btn"
                          style={{ borderColor: "#84cc16", color: "#bef264", padding: "6px 10px" }}
                          disabled={rdBusy || !ecoNeed.trim()}
                          onClick={triggerRdEcosystem}
                        >
                          {rdBusy ? "SEARCHING…" : "SEARCH TOOLS"}
                        </button>
                        {ecoResult ? (
                          <div className="rd-status-pill info">
                            <strong>{ecoResult.best_pick && ecoResult.best_pick !== "KEEP_BASE" ? `Recommended: ${ecoResult.best_pick}` : "Your current tools already cover this"}</strong>
                            {ecoResult.verdict ? <div style={{ marginTop: 3 }}>{toPlain(ecoResult.verdict)}</div> : null}
                          </div>
                        ) : null}
                        {(ecoResult?.recommended_skills ?? []).map((sk) => (
                          <div key={`${sk.source}-${sk.package}`} className="rd-done-card">
                            <div className="rd-card-head">
                              <span className="rd-card-title" style={{ wordBreak: "break-word" }}>
                                {sk.package.split("@").pop() || sk.package}
                              </span>
                              <span className="rd-badge">{sk.popularity || sk.source}</span>
                            </div>
                            <div className="rd-field-txt">{toPlain(sk.why_it_fits_our_project)}</div>
                            <div className="rd-actions" style={{ marginTop: 4 }}>
                              {sk.source !== "github" ? (
                                <button
                                  type="button"
                                  className="px-btn cyan"
                                  style={{ flex: 1, padding: "4px 6px", fontSize: 7.5 }}
                                  disabled={rdBusy}
                                  onClick={() => triggerRdSkillInstall(sk.package)}
                                >
                                  ADD TOOL
                                </button>
                              ) : null}
                              {sk.url ? (
                                <a
                                  href={sk.url}
                                  target="_blank"
                                  rel="noreferrer"
                                  className="px-btn"
                                  style={{ textAlign: "center", textDecoration: "none", padding: "4px 8px", fontSize: 7.5 }}
                                >
                                  VIEW
                                </a>
                              ) : null}
                            </div>
                          </div>
                        ))}
                      </div>
                    </>
                  ) : null}

                  {/* 3C. CLEAN HISTORY OF APPLIED FIXES */}
                  {rdSubTab === "history" ? (
                    doneProps.length === 0 ? (
                      <div className="rd-empty">No completed upgrades yet.</div>
                    ) : (
                      doneProps.map((p) => {
                        const summary = toPlain(p.plain_fix, p.why_it_fits_owner || p.evidence);
                        return (
                          <div key={p.id} className="rd-done-card">
                            <div className="rd-card-head">
                              <span className="rd-card-title">{p.title}</span>
                              <span className={`rd-badge ${p.status}`}>{friendlyStatus(p.status)}</span>
                            </div>
                            {summary ? <div className="rd-field-txt">{summary}</div> : null}
                            <div className="rd-done-foot">
                              <span>{friendlyDate(p.updated_at || p.created_at)}</span>
                              {p.status === "merged" && p.merge_commit ? (
                                <button
                                  type="button"
                                  className="px-btn amber"
                                  style={{ padding: "3px 7px", fontSize: 7.5 }}
                                  disabled={rdBusy}
                                  onClick={() =>
                                    runRdProposalAction(p.id, "rollback", `Undoing '${p.title}'...`)
                                  }
                                >
                                  UNDO
                                </button>
                              ) : null}
                            </div>
                          </div>
                        );
                      })
                    )
                  ) : null}
                </>
              );
            })() : null}

            {activeTab === "feed" ? (
              <>
                {deptMessages.length > 0 ? (
                  <>
                    <div className="section-hdr" style={{ color: "#38bdf8" }}>
                      INTER-DEPARTMENT COMMS
                    </div>
                    {deptMessages.slice(0, 12).map((dm, idx) => (
                      <div
                        key={`${dm.id || dm.ts}-${idx}`}
                        className="feed-item"
                        style={{ borderLeftColor: "#38bdf8", background: "#081220" }}
                      >
                        <div className="feed-meta">
                          <strong style={{ color: "#67e8f9" }}>
                            {dm.from_agent} → {dm.to_agent}
                          </strong>
                          <span>{dm.ts?.slice(11, 19)}</span>
                        </div>
                        <div style={{ fontSize: 10.5 }}>{dm.summary}</div>
                      </div>
                    ))}
                  </>
                ) : null}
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
                {channelsList.length > 1 ? (
                  <div className="compact-pill-row">
                    <button
                      type="button"
                      className={`compact-pill ${videoChannelFilter === "all" ? "active" : ""}`}
                      onClick={() => setVideoChannelFilter("all")}
                    >
                      ALL ({(snapshot?.videos ?? []).length})
                    </button>
                    {channelsList.map((c) => {
                      const cnt = (snapshot?.videos ?? []).filter((v) => {
                        const slug = v.channel || (v.rel_path.includes("/") ? v.rel_path.split("/")[0] : primarySlug);
                        return slug === c.slug;
                      }).length;
                      return (
                        <button
                          key={c.slug}
                          type="button"
                          className={`compact-pill ${videoChannelFilter === c.slug ? "active" : ""}`}
                          onClick={() => setVideoChannelFilter(c.slug)}
                        >
                          {c.display_name} ({cnt})
                        </button>
                      );
                    })}
                  </div>
                ) : null}
                {videoToast ? (
                  <div className="rd-status-pill info" style={{ fontSize: 10, wordBreak: "break-word" }}>
                    {videoToast}
                  </div>
                ) : null}
                {selectedVideoUrl ? (
                  <video
                    key={selectedVideoUrl}
                    className="video-player"
                    src={selectedVideoUrl}
                    controls
                    playsInline
                  />
                ) : (
                  <div style={{ fontSize: 11, color: "#94a3b8" }}>
                    {videoChannelFilter === "all"
                      ? "No rendered MP4 files yet."
                      : `No rendered Shorts for ${channelNameBySlug.get(videoChannelFilter) || videoChannelFilter} yet.`}
                  </div>
                )}
                {filteredVideos.map((v) => {
                  const vidSlug = v.channel || (v.rel_path.includes("/") ? v.rel_path.split("/")[0] : primarySlug);
                  const vidChName = channelNameBySlug.get(vidSlug);
                  return (
                    <div
                      key={v.rel_path}
                      className={`video-item ${selectedVideoUrl === v.url ? "selected" : ""}`}
                    >
                      <button
                        type="button"
                        className="video-item-main"
                        onClick={() => setSelectedVideoUrl(v.url)}
                      >
                        <div className="video-item-name" title={v.name}>
                          {v.name}
                        </div>
                        <div className="video-item-meta">
                          {channelsList.length > 1 && vidChName ? `${vidChName} • ` : ""}
                          {v.size_mb} MB • 1080×1920
                        </div>
                      </button>
                      <div className="video-item-actions">
                        <button
                          type="button"
                          className="video-icon-btn"
                          title="Publish via Zero-Chrome API Hub"
                          aria-label={`Publish ${v.name} via API`}
                          disabled={videoBusyPath === v.rel_path}
                          onClick={(e) => {
                            e.stopPropagation();
                            openVideoInPublishHub(v);
                          }}
                        >
                          <svg width="13" height="13" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                            <path d="M8 11V2.5M4.5 6L8 2.5 11.5 6M2.5 11.5v2h11v-2" />
                          </svg>
                        </button>
                        <button
                          type="button"
                          className="video-icon-btn"
                          title="Open file location"
                          aria-label={`Open file location for ${v.name}`}
                          disabled={videoBusyPath === v.rel_path}
                          onClick={(e) => {
                            e.stopPropagation();
                            revealVideo(v);
                          }}
                        >
                          <svg width="13" height="13" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                            <path d="M1.5 3.5h4.5l1.5 1.5h7v7.5a1 1 0 0 1-1 1h-11a1 1 0 0 1-1-1v-9a1 1 0 0 1 1-1z" />
                          </svg>
                        </button>
                        <button
                          type="button"
                          className="video-icon-btn danger"
                          title="Delete video"
                          aria-label={`Delete ${v.name}`}
                          disabled={videoBusyPath === v.rel_path}
                          onClick={(e) => {
                            e.stopPropagation();
                            deleteVideo(v);
                          }}
                        >
                          <svg width="13" height="13" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                            <path d="M2.5 4h11M5.5 4V2.5a1 1 0 0 1 1-1h3a1 1 0 0 1 1 1V4M12.5 4l-.7 9a1 1 0 0 1-1 .9H5.2a1 1 0 0 1-1-.9L3.5 4M6.5 7v4M9.5 7v4" />
                          </svg>
                        </button>
                      </div>
                    </div>
                  );
                })}
              </>
            ) : null}
          </div>
        </aside>
      ) : null}
    </div>
  );
};
