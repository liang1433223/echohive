from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class VoiceState(str, Enum):
    IDLE = "idle"
    LISTENING_WAKE = "listening_wake"
    WAKE_DETECTED = "wake_detected"
    RECORDING = "recording"
    TRANSCRIBING = "transcribing"
    THINKING = "thinking"
    SPEAKING = "speaking"


class WorkerStatus(str, Enum):
    QUEUED = "queued"
    WAITING_APPROVAL = "waiting_approval"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class WakeWordEntry(BaseModel):
    id: str
    phrase: str
    tokens: str = ""  # Optional explicit Sherpa-ONNX KWS token string
    boosting_score: float = 1.5
    trigger_threshold: float = 0.25
    enabled: bool = True


class WakeConfig(BaseModel):
    enabled: bool = True
    engine: str = "sherpa_kws"  # sherpa_kws | energy_asr
    cooldown_sec: float = 2.0
    mic_device_index: Optional[int] = None
    mic_gain: float = 1.8
    auto_gain_control: bool = True
    hotkey: str = "CommandOrControl+Shift+Space"
    keywords: List[WakeWordEntry] = Field(
        default_factory=lambda: [
            WakeWordEntry(id="kw-1", phrase="小灵小灵", boosting_score=1.8, trigger_threshold=0.25),
            WakeWordEntry(id="kw-2", phrase="你好灵犀", boosting_score=1.6, trigger_threshold=0.25),
            WakeWordEntry(id="kw-3", phrase="灵犀助手", boosting_score=1.5, trigger_threshold=0.25),
        ]
    )


class AsrConfig(BaseModel):
    engine: str = "sherpa_sensevoice"  # sherpa_sensevoice | faster_whisper
    language: str = "auto"  # auto | zh | en
    vad_energy_threshold: float = 0.015
    silence_duration_sec: float = 1.2
    max_record_sec: float = 20.0
    barge_in_enabled: bool = True
    barge_in_energy_threshold: float = 0.022


class TtsConfig(BaseModel):
    engine: str = "auto"  # auto | sherpa_tts | windows_sapi
    voice_id: str = "sapi:default"
    speed: float = 1.0
    volume: float = 0.9
    auto_speak: bool = True
    sound_effects_enabled: bool = True


class OrchestratorConfig(BaseModel):
    provider: str = "openai_compatible"  # openai_compatible | anthropic | ollama
    api_base: str = "https://api.openai.com/v1"
    api_key: str = ""
    model: str = "gpt-4o-mini"
    temperature: float = 0.6
    max_history_turns: int = 16
    auto_announce_worker_events: bool = True
    require_dispatch_confirm: bool = True
    system_prompt: str = (
        "你是「灵犀」，运行在用户桌面上的顶层语音对话主智能体。\n"
        "你的职责：\n"
        "1. 以自然、简洁、口语化的中文（适合语音播报）与用户交流，先理解需求、讨论方案、解答疑问。\n"
        "2. 严禁在用户刚提出想法或需求时就贸然派发后台任务！必须先梳理清楚需求细节和简要方案，征得用户明确同意后（或用户明确说“直接/立刻派给xxx执行”时），再委派给下层工作智能体。\n"
        "3. 绝不随意打断正在后台运行的工作智能体，除非用户明确要求取消或变更任务。\n"
        "4. 当用户询问进度时，查询当前工作智能体的实时状态与日志，用简明扼要的话向用户汇报。\n"
        "5. 善用长期记忆记住用户偏好、常用项目目录和历史上下文。"
    )


class WorkerAdapterConfig(BaseModel):
    enabled: bool = True
    command: str = ""
    extra_args: List[str] = Field(default_factory=list)
    endpoint: str = ""
    api_key: str = ""
    model: str = ""
    auto_approve: bool = True


class WorkersConfig(BaseModel):
    default_adapter: str = "claude_code"
    default_workspace: str = ""
    max_concurrent: int = 3
    require_high_risk_approval: bool = True
    adapters: Dict[str, WorkerAdapterConfig] = Field(
        default_factory=lambda: {
            "claude_code": WorkerAdapterConfig(
                enabled=True,
                command="claude",
                extra_args=["--output-format", "stream-json", "--verbose"],
            ),
            "codex_cli": WorkerAdapterConfig(
                enabled=True,
                command="codex",
                extra_args=["exec"],
            ),
            "gemini_cli": WorkerAdapterConfig(
                enabled=True,
                command="gemini",
                extra_args=[],
            ),
            "custom_cli": WorkerAdapterConfig(
                enabled=True,
                command="powershell",
                extra_args=["-NoProfile", "-Command"],
            ),
            "http_agent": WorkerAdapterConfig(
                enabled=True,
                endpoint="http://127.0.0.1:11434/v1/chat/completions",
                model="qwen2.5-coder:7b",
            ),
        }
    )


class MemoryConfig(BaseModel):
    enabled: bool = True
    auto_extract: bool = True
    max_recall_items: int = 6


class McpServerConfig(BaseModel):
    id: str
    name: str
    transport: str = "stdio"  # stdio | http
    command: str = ""
    args: List[str] = Field(default_factory=list)
    env: Dict[str, str] = Field(default_factory=dict)
    url: str = ""
    headers: Dict[str, str] = Field(default_factory=dict)
    enabled: bool = True


class McpConfig(BaseModel):
    servers: List[McpServerConfig] = Field(default_factory=list)


class AppConfig(BaseModel):
    wake: WakeConfig = Field(default_factory=WakeConfig)
    asr: AsrConfig = Field(default_factory=AsrConfig)
    tts: TtsConfig = Field(default_factory=TtsConfig)
    orchestrator: OrchestratorConfig = Field(default_factory=OrchestratorConfig)
    workers: WorkersConfig = Field(default_factory=WorkersConfig)
    memory: MemoryConfig = Field(default_factory=MemoryConfig)
    mcp: McpConfig = Field(default_factory=McpConfig)


class TaskArtifact(BaseModel):
    id: str
    task_id: str
    task_title: str = ""
    adapter: str = ""
    name: str
    path: str
    rel_path: str = ""
    kind: str = "other"  # html | image | code | document | other
    action: str = "created"  # created | modified
    size_bytes: int = 0
    created_at: str = Field(default_factory=utc_now_iso)


class WorkerTask(BaseModel):
    id: str
    title: str
    instruction: str
    adapter: str
    workspace: str = ""
    status: WorkerStatus = WorkerStatus.QUEUED
    created_at: str = Field(default_factory=utc_now_iso)
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    progress_summary: str = "等待调度..."
    result: str = ""
    error: str = ""
    logs: List[str] = Field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    cost_usd: float = 0.0
    artifacts: List[TaskArtifact] = Field(default_factory=list)
    parent_task_id: Optional[str] = None
    pipeline_id: Optional[str] = None
    approval_reason: str = ""


class CreateTaskRequest(BaseModel):
    title: str
    instruction: str
    adapter: Optional[str] = None
    workspace: Optional[str] = None
    parent_task_id: Optional[str] = None


class FollowUpTaskRequest(BaseModel):
    instruction: str


class PipelineStepSpec(BaseModel):
    title: str
    instruction: str
    adapter: Optional[str] = None
    workspace: Optional[str] = None


class CreatePipelineRequest(BaseModel):
    name: str
    steps: List[PipelineStepSpec]
    workspace: Optional[str] = None


class TaskPipeline(BaseModel):
    id: str
    name: str
    status: str = "running"  # running | completed | failed | cancelled
    current_step_index: int = 0
    total_steps: int = 0
    steps: List[PipelineStepSpec] = Field(default_factory=list)
    task_ids: List[str] = Field(default_factory=list)
    created_at: str = Field(default_factory=utc_now_iso)
    finished_at: Optional[str] = None


class ScheduleItem(BaseModel):
    id: str
    name: str
    schedule_type: str = "interval"  # interval | daily
    interval_minutes: int = 60
    daily_time: str = "09:00"  # HH:MM
    action_type: str = "dispatch_worker"  # dispatch_worker | orchestrator_prompt
    adapter: str = "claude_code"
    workspace: str = ""
    prompt: str
    enabled: bool = True
    last_run_at: Optional[str] = None
    created_at: str = Field(default_factory=utc_now_iso)


class CreateScheduleRequest(BaseModel):
    name: str
    schedule_type: str = "interval"
    interval_minutes: int = 60
    daily_time: str = "09:00"
    action_type: str = "dispatch_worker"
    adapter: str = "claude_code"
    workspace: str = ""
    prompt: str
    enabled: bool = True


class ConversationSession(BaseModel):
    id: str
    title: str = "新对话"
    created_at: str = Field(default_factory=utc_now_iso)
    updated_at: str = Field(default_factory=utc_now_iso)
    message_count: int = 0
    last_preview: str = ""


class ChatMessage(BaseModel):
    id: str
    conversation_id: str = "default"
    role: str  # user | assistant | system
    content: str
    timestamp: str = Field(default_factory=utc_now_iso)
    source: str = "text"  # text | voice | worker_event
    related_task_id: Optional[str] = None


class ChatRequest(BaseModel):
    text: str
    source: str = "text"
    speak_reply: Optional[bool] = None
    conversation_id: Optional[str] = None


class MemoryItem(BaseModel):
    id: str
    category: str = "fact"  # preference | fact | project | task_summary | note
    content: str
    tags: List[str] = Field(default_factory=list)
    importance: int = 3
    created_at: str = Field(default_factory=utc_now_iso)
    updated_at: str = Field(default_factory=utc_now_iso)


class CreateMemoryRequest(BaseModel):
    category: str = "fact"
    content: str
    tags: List[str] = Field(default_factory=list)
    importance: int = 3


class VoiceProfile(BaseModel):
    id: str
    name: str
    engine: str  # sherpa_tts | windows_sapi
    language: str = "zh-CN"
    gender: str = "unknown"
    speaker_id: Optional[int] = None
    description: str = ""


class SpeakRequest(BaseModel):
    text: str
    voice_id: Optional[str] = None
    speed: Optional[float] = None


class ModelArtifactStatus(BaseModel):
    id: str
    name: str
    category: str  # kws | asr | tts
    installed: bool
    downloading: bool = False
    progress: float = 0.0
    size_mb: int = 0
    description: str = ""
    local_path: str = ""
    error: str = ""


class WsEvent(BaseModel):
    type: str
    payload: Dict[str, Any] = Field(default_factory=dict)
    timestamp: str = Field(default_factory=utc_now_iso)
