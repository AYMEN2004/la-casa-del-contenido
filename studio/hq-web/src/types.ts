export type AgentStatus =
  | "idle"
  | "working"
  | "done"
  | "warning"
  | "error"
  | "blocked"
  | "paused_quota";

export type AvatarType =
  | "professor"
  | "berlin"
  | "nairobi"
  | "rio"
  | "denver"
  | "helsinki"
  | "palermo"
  | "claude_3d"
  | "sub_claude"
  | "sub_script3d"
  | "sub_strat"
  | "sub_scout"
  | "sub_edit"
  | "sub_pub";

export interface AgentRecord {
  agent_id: string;
  channel_id: string;
  role: string;
  station: string;
  status: AgentStatus | string;
  progress: number;
  message: string;
  needs_human: number | boolean;
  updated_at: string;
  name: string;
  subtitle: string;
  department?: string;
  is_subagent?: boolean;
  office: string;
  home_station: string;
  accent: string;
  avatar_type: AvatarType | string;
  bio: string;
}

export interface DeptMessage {
  id?: number;
  ts: string;
  job_id?: string;
  from_dept: string;
  from_agent: string;
  to_dept: string;
  to_agent: string;
  kind: string;
  summary: string;
  payload?: Record<string, unknown>;
}

export interface LiveEvent {
  ts: string;
  agent_id: string;
  channel_id: string;
  role: string;
  station: string;
  status: string;
  progress: number;
  message: string;
  needs_human?: boolean;
  name?: string;
  accent?: string;
}

export interface JobRecord {
  job_id: string;
  channel_id: string;
  run_date: string;
  title: string;
  status: string;
  current_stage?: string;
  paused_reason?: string | null;
  resume_after?: string | null;
  output_mp4?: string | null;
  updated_at: string;
}

export interface VideoAsset {
  name: string;
  rel_path: string;
  channel?: string;
  url: string;
  size_mb: number;
  mtime: number;
}

export interface MeetingTurn {
  meeting_id: string;
  turn_index: number;
  total_turns: number;
  speaker_id: string;
  speaker_name: string;
  speaker_accent: string;
  role: string;
  seat: string;
  text: string;
  bubble_text: string;
  ts: string;
}

export interface MeetingState {
  active: boolean;
  meeting_id: string | null;
  channel: string;
  topic: string | null;
  agenda: string | null;
  active_speaker_id: string | null;
  active_bubble: string | null;
  seat_assignments: Record<string, string>;
  turns: MeetingTurn[];
  total_turns: number;
  approved_title: string | null;
  obsidian_minutes: string | null;
}

export type SchedulerMode = "manual_only" | "semi_daily" | "drafts_daily";

export interface SchedulerSnapshot {
  config: {
    mode: SchedulerMode;
    run_time: string;
    start_date?: string | null;
    channels: string[];
    with_meeting: boolean;
    max_retries: number;
    timeout_min: number;
    kill_switch: boolean;
    notify_telegram: boolean;
    updated_at?: string;
  };
  today: string;
  now_time: string;
  next_run_label?: string;
  due_now: string[];
  done_today: Record<string, boolean>;
  locked: boolean;
  active_run: { channel: string; mode: string; started_at: string } | null;
  last_run: {
    channel: string;
    date: string;
    mode: string;
    ok: boolean;
    title?: string | null;
    error?: string | null;
    finished_at?: string;
  } | null;
}

export interface StudioSnapshot {
  ts: string;
  studio_name: string;
  pipeline_running: boolean;
  used_clips_count: number;
  channels: Array<{
    channel_id: string;
    slug: string;
    display_name: string;
    handle: string;
    niche: string;
    format_template?: string;
    departments?: string[];
    topic_presets?: Array<{ keyword1: string; topic: string }>;
  }>;
  agents: AgentRecord[];
  recent_jobs: JobRecord[];
  recent_uploads?: Array<{
    job_id: string;
    channel_id: string;
    platform: string;
    status: string;
    mode: string;
    post_url?: string | null;
    error?: string | null;
    updated_at: string;
  }>;
  recent_events: LiveEvent[];
  dept_messages?: DeptMessage[];
  videos: VideoAsset[];
  meeting?: MeetingState;
  scheduler?: SchedulerSnapshot;
  publish_hub?: PublishHubSnapshot;
  france_relay?: FranceRelaySnapshot;
}

export interface FranceRelayChannelStats {
  slug: string;
  display_name: string;
  handle?: string;
  platforms: Record<
    string,
    {
      ok: boolean;
      account_name?: string;
      subscribers?: number;
      followers?: number;
      total_views?: number;
      video_count?: number;
      error?: string;
    }
  >;
  summary?: {
    total_followers: number;
    total_views: number;
    top_videos: Array<{
      id?: string;
      platform: string;
      title: string;
      views: number;
      likes?: number;
      url?: string;
    }>;
  };
}

export interface FranceRelaySnapshot {
  ok: boolean;
  drive_connected: boolean;
  drive_email?: string;
  drive_folder_id: string;
  drive_folder_url: string;
  redirect_uri: string;
  friend_redirect_uris: {
    google_drive: string;
    youtube: string;
    meta: string;
    tiktok: string;
  };
  apps: {
    google: { configured: boolean; masked: string };
    meta: { configured: boolean; masked: string };
    tiktok: { configured: boolean; masked: string };
  };
  queued_jobs: Array<{
    job_id: string;
    channel: string;
    display_name: string;
    title: string;
    platforms: string[];
    privacy: string;
    status: string;
    queued_at?: string;
    finished_at?: string;
  }>;
  results: Array<{
    job_id: string;
    channel: string;
    display_name: string;
    title: string;
    ok: boolean;
    finished_at?: string;
    results: Array<{
      ok: boolean;
      platform: string;
      mode?: string;
      post_url?: string;
      error?: string;
    }>;
  }>;
  last_sync_at?: string | null;
  last_bundle_path?: string | null;
  stats?: {
    updated_at?: string;
    channels?: Record<string, FranceRelayChannelStats>;
  };
}

export interface PublishChannelConnection {
  connected: boolean;
  account_name?: string | null;
  account_handle?: string | null;
  account_id?: string | null;
  subscribers?: number | null;
  connected_at?: string | null;
  mode?: string;
  stage?: string;
}

export interface PublishHubSnapshot {
  ok: boolean;
  apps: {
    youtube: {
      configured: boolean;
      client_id_masked: string;
      redirect_uri: string;
      stage: string;
    };
    meta: {
      configured: boolean;
      app_id_masked: string;
      redirect_uri: string;
      stage: string;
    };
    tiktok: {
      configured: boolean;
      client_key_masked: string;
      redirect_uri: string;
      stage: string;
    };
  };
  channels: Array<{
    channel_id: string;
    slug: string;
    display_name: string;
    handle: string;
    niche: string;
    hashtags: string[];
    connections: {
      youtube: PublishChannelConnection;
      instagram: PublishChannelConnection;
      facebook: PublishChannelConnection;
      tiktok: PublishChannelConnection;
    };
  }>;
}

export interface ProjectedLabel {
  agent_id: string;
  x: number;
  y: number;
  visible: boolean;
}

export interface DirectChatMessage {
  id: string;
  sender: "owner" | "agent";
  text: string;
  ts: string;
  directive_saved?: string | null;
  action_result?: {
    type: string;
    ok: boolean;
    summary: string;
  } | null;
}

export interface DirectChatState {
  agent_key: string;
  agent_name: string;
  messages: DirectChatMessage[];
  directives_count: number;
  session_active: boolean;
  session_turns: number;
}

export interface RdProposal {
  id: string;
  title: string;
  plain_problem?: string;
  plain_fix?: string;
  source: string;
  category: string;
  impact: string;
  effort: string;
  evidence: string;
  why_it_fits_owner: string;
  target_files: string[];
  implementation_plan: string;
  verification_steps: string[];
  status: "proposed" | "building" | "prototype_ready" | "merged" | "discarded" | "rolled_back" | "failed" | string;
  branch?: string | null;
  diff_stat?: string | null;
  changed_files?: string[];
  verify_report?: {
    ok?: boolean;
    error?: string;
    checks?: Array<{ name: string; ok: boolean; detail?: string }>;
  } | null;
  merge_commit?: string | null;
  created_at: string;
  updated_at: string;
}

export interface RdStore {
  last_audit_at?: string | null;
  last_verdict?: string | null;
  last_summary?: string;
  proposals: RdProposal[];
}

export type CameraPreset =
  | "overview"
  | "professor"
  | "strategy"
  | "meeting"
  | "flow"
  | "channel1"
  | "scout"
  | "edit"
  | "publish"
  | "rd"
  | "dept3d"
  | "lounge";
