export type VoiceState =
  | 'idle'
  | 'listening_wake'
  | 'wake_detected'
  | 'recording'
  | 'transcribing'
  | 'thinking'
  | 'speaking'

export type WorkerStatus =
  | 'queued'
  | 'waiting_approval'
  | 'running'
  | 'completed'
  | 'failed'
  | 'cancelled'

export interface WakeWordEntry {
  id: string
  phrase: string
  tokens: string
  boosting_score: number
  trigger_threshold: number
  enabled: boolean
}

export interface AppConfig {
  wake: {
    enabled: boolean
    engine: string
    cooldown_sec: number
    mic_device_index: number | null
    mic_gain?: number
    auto_gain_control?: boolean
    hotkey: string
    keywords: WakeWordEntry[]
  }
  asr: {
    engine: string
    language: string
    vad_energy_threshold: number
    silence_duration_sec: number
    max_record_sec: number
    barge_in_enabled?: boolean
    barge_in_energy_threshold?: number
  }
  tts: {
    engine: string
    voice_id: string
    speed: number
    volume: number
    auto_speak: boolean
    sound_effects_enabled?: boolean
  }
  orchestrator: {
    provider: string
    api_base: string
    api_key: string
    model: string
    temperature: number
    max_history_turns: number
    auto_announce_worker_events: boolean
    require_dispatch_confirm?: boolean
    system_prompt: string
  }
  workers: {
    default_adapter: string
    default_workspace: string
    max_concurrent: number
    require_high_risk_approval?: boolean
    adapters: Record<
      string,
      {
        enabled: boolean
        command: string
        extra_args: string[]
        endpoint: string
        api_key: string
        model: string
        auto_approve?: boolean
      }
    >
  }
  memory: {
    enabled: boolean
    auto_extract: boolean
    max_recall_items: number
  }
}

export interface ConversationSession {
  id: string
  title: string
  created_at: string
  updated_at: string
  message_count: number
  last_preview: string
}

export interface ChatMessage {
  id: string
  conversation_id?: string
  role: 'user' | 'assistant' | 'system'
  content: string
  timestamp: string
  source: 'text' | 'voice' | 'worker_event'
  related_task_id?: string | null
}

export interface TaskArtifact {
  id: string
  task_id: string
  task_title: string
  adapter: string
  name: string
  path: string
  rel_path: string
  kind: 'html' | 'image' | 'code' | 'document' | 'other'
  action: 'created' | 'modified'
  size_bytes: number
  created_at: string
}

export interface WorkerTask {
  id: string
  title: string
  instruction: string
  adapter: string
  workspace: string
  status: WorkerStatus
  created_at: string
  started_at?: string | null
  finished_at?: string | null
  progress_summary: string
  result: string
  error: string
  logs: string[]
  input_tokens?: number
  output_tokens?: number
  total_tokens?: number
  cost_usd?: number
  artifacts?: TaskArtifact[]
  parent_task_id?: string | null
  pipeline_id?: string | null
  approval_reason?: string
}

export interface PipelineStepSpec {
  title: string
  instruction: string
  adapter?: string
  workspace?: string
}

export interface TaskPipeline {
  id: string
  name: string
  status: string
  current_step_index: number
  total_steps: number
  steps: PipelineStepSpec[]
  task_ids: string[]
  created_at: string
  finished_at?: string | null
}

export interface McpServerStatus {
  id: string
  name: string
  transport: 'stdio' | 'http'
  command: string
  args: string[]
  url: string
  enabled: boolean
  tool_count: number
  tools: Array<{ name: string; description: string }>
  error: string
}

export interface ScheduleItem {
  id: string
  name: string
  schedule_type: 'interval' | 'daily'
  interval_minutes: number
  daily_time: string
  action_type: 'dispatch_worker' | 'orchestrator_prompt'
  adapter: string
  workspace: string
  prompt: string
  enabled: boolean
  last_run_at?: string | null
  created_at: string
}

export interface RoleUsageBucket {
  calls: number
  input_tokens: number
  output_tokens: number
  total_tokens: number
  cost_usd: number
}

export interface UsageSummary {
  orchestrator: RoleUsageBucket
  worker: RoleUsageBucket
  grand_total_tokens: number
  recent: Array<{
    id: string
    role_type: 'orchestrator' | 'worker'
    source_name: string
    input_tokens: number
    output_tokens: number
    total_tokens: number
    cost_usd: number
    task_id?: string | null
    timestamp: string
  }>
}

export interface MemoryItem {
  id: string
  category: string
  content: string
  tags: string[]
  importance: number
  created_at: string
  updated_at: string
}

export interface VoiceProfile {
  id: string
  name: string
  engine: string
  language: string
  gender: string
  speaker_id?: number | null
  description: string
}

export interface ModelArtifactStatus {
  id: string
  name: string
  category: 'kws' | 'asr' | 'tts'
  installed: boolean
  downloading: boolean
  progress: number
  size_mb: number
  description: string
  local_path: string
  error: string
}

export interface AudioDevice {
  index: number
  name: string
  channels: number
  sample_rate: number
}

export interface MicTestResult {
  ok: boolean
  mic_ok: boolean
  peak_level: number
  avg_level: number
  peak_rms?: number
  vad_threshold?: number
  transcript: string
  matched_wake_word: string
  has_playback: boolean
  diagnosis: string
}

export interface UpdateCheckResult {
  ok: boolean
  current_version: string
  latest_version: string
  has_update: boolean
  mode: 'git' | 'release'
  commits_behind?: number
  release_notes?: string
  release_url?: string
  asset_name?: string
  asset_url?: string
  asset_size_mb?: number
  error?: string
}

export interface UpdateProgressEvent {
  status: string
  message: string
  progress: number
  done: boolean
  error: string
}

export interface VoiceStatusSnapshot {
  state: VoiceState
  wake_ready: boolean
  wake_status: string
  asr_ready: boolean
  asr_status: string
  tts_sherpa_ready: boolean
  mic_running: boolean
  mic_error: string
  call_mode?: boolean
}

export interface StartupSettings {
  autoLaunch: boolean
  startMinimized: boolean
  isPackaged?: boolean
}

declare global {
  interface Window {
    echohive?: {
      openMain: () => Promise<void>
      toggleOrb: () => Promise<boolean>
      getBackendUrl: () => Promise<string>
      setOrbMouseIgnore?: (ignore: boolean) => void
      getStartupSettings?: () => Promise<StartupSettings>
      setStartupSettings?: (patch: Partial<StartupSettings>) => Promise<StartupSettings>
    }
  }
}
