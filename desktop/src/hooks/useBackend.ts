import { useCallback, useEffect, useRef, useState } from 'react'
import {
  AppConfig,
  AudioDevice,
  ChatMessage,
  ConversationSession,
  McpServerStatus,
  MemoryItem,
  MicTestResult,
  ModelArtifactStatus,
  PipelineStepSpec,
  ScheduleItem,
  TaskArtifact,
  TaskPipeline,
  UpdateCheckResult,
  UpdateProgressEvent,
  UsageSummary,
  VoiceProfile,
  VoiceState,
  VoiceStatusSnapshot,
  WorkerTask,
} from '../types'

const DEFAULT_API_BASE = 'http://127.0.0.1:18765'

export function useBackend() {
  const [apiBase, setApiBase] = useState(DEFAULT_API_BASE)
  const [connected, setConnected] = useState(false)
  const [config, setConfig] = useState<AppConfig | null>(null)
  const [conversations, setConversations] = useState<ConversationSession[]>([])
  const [activeConversationId, setActiveConversationId] = useState<string>('default')
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [tasks, setTasks] = useState<WorkerTask[]>([])
  const [memories, setMemories] = useState<MemoryItem[]>([])
  const [voices, setVoices] = useState<VoiceProfile[]>([])
  const [audioDevices, setAudioDevices] = useState<AudioDevice[]>([])
  const [models, setModels] = useState<ModelArtifactStatus[]>([])
  const [artifacts, setArtifacts] = useState<TaskArtifact[]>([])
  const [pipelines, setPipelines] = useState<TaskPipeline[]>([])
  const [mcpServers, setMcpServers] = useState<McpServerStatus[]>([])
  const [schedules, setSchedules] = useState<ScheduleItem[]>([])
  const [updateInfo, setUpdateInfo] = useState<UpdateCheckResult | null>(null)
  const [updateProgress, setUpdateProgress] = useState<UpdateProgressEvent | null>(null)
  const [checkingUpdate, setCheckingUpdate] = useState(false)
  const [usage, setUsage] = useState<UsageSummary>({
    orchestrator: { calls: 0, input_tokens: 0, output_tokens: 0, total_tokens: 0, cost_usd: 0 },
    worker: { calls: 0, input_tokens: 0, output_tokens: 0, total_tokens: 0, cost_usd: 0 },
    grand_total_tokens: 0,
    recent: [],
  })
  const [voiceStatus, setVoiceStatus] = useState<VoiceStatusSnapshot>({
    state: 'idle',
    wake_ready: false,
    wake_status: '连接后端服务中...',
    asr_ready: false,
    asr_status: '',
    tts_sherpa_ready: false,
    mic_running: false,
    mic_error: '',
  })
  const [audioLevel, setAudioLevel] = useState(0)
  const [lastWakePhrase, setLastWakePhrase] = useState('')
  const [lastTranscript, setLastTranscript] = useState('')
  const [lastAssistantCaption, setLastAssistantCaption] = useState('')
  const [captionTimestamp, setCaptionTimestamp] = useState(0)
  const [sendingChat, setSendingChat] = useState(false)
  const [streamingReply, setStreamingReply] = useState('')

  const wsRef = useRef<WebSocket | null>(null)
  const activeConvRef = useRef<string>('default')
  useEffect(() => {
    activeConvRef.current = activeConversationId
  }, [activeConversationId])

  useEffect(() => {
    window.echohive?.getBackendUrl?.().then((u) => {
      if (u) setApiBase(u)
    })
  }, [])

  const apiFetch = useCallback(
    async <T,>(path: string, init?: RequestInit): Promise<T> => {
      const resp = await fetch(`${apiBase}${path}`, {
        headers: { 'Content-Type': 'application/json', ...(init?.headers || {}) },
        ...init,
      })
      if (!resp.ok) {
        const text = await resp.text()
        throw new Error(text || `HTTP ${resp.status}`)
      }
      return resp.json()
    },
    [apiBase]
  )

  const refreshAll = useCallback(async () => {
    try {
      const [cfg, convData, tks, mems, vcs, devs, mds, vst, usg, arts, pipes, mcps, schs] = await Promise.all([
        apiFetch<AppConfig>('/api/config'),
        apiFetch<{ active_id: string; items: ConversationSession[] }>('/api/conversations'),
        apiFetch<WorkerTask[]>('/api/tasks'),
        apiFetch<MemoryItem[]>('/api/memories'),
        apiFetch<VoiceProfile[]>('/api/voice/voices'),
        apiFetch<AudioDevice[]>('/api/voice/devices'),
        apiFetch<ModelArtifactStatus[]>('/api/models'),
        apiFetch<VoiceStatusSnapshot>('/api/voice/status'),
        apiFetch<UsageSummary>('/api/usage'),
        apiFetch<TaskArtifact[]>('/api/artifacts'),
        apiFetch<TaskPipeline[]>('/api/pipelines'),
        apiFetch<McpServerStatus[]>('/api/mcp/servers'),
        apiFetch<ScheduleItem[]>('/api/schedules'),
      ])
      const targetConvId = convData.active_id || convData.items[0]?.id || 'default'
      const hist = await apiFetch<ChatMessage[]>(
        `/api/chat/history?conversation_id=${encodeURIComponent(targetConvId)}`
      )
      setConfig(cfg)
      setConversations(convData.items)
      setActiveConversationId(targetConvId)
      setMessages(hist)
      setTasks(tks)
      setMemories(mems)
      setVoices(vcs)
      setAudioDevices(devs)
      setModels(mds)
      setVoiceStatus(vst)
      setUsage(usg)
      setArtifacts(arts)
      setPipelines(pipes)
      setMcpServers(mcps)
      setSchedules(schs)
      setConnected(true)
    } catch {
      setConnected(false)
    }
  }, [apiFetch])

  useEffect(() => {
    refreshAll()
    let retryTimer: ReturnType<typeof setTimeout> | null = null
    let disposed = false

    const connectWs = () => {
      if (disposed) return
      const wsUrl = apiBase.replace(/^http/, 'ws') + '/ws'
      const ws = new WebSocket(wsUrl)
      wsRef.current = ws

      ws.onopen = () => {
        setConnected(true)
        refreshAll()
      }

      ws.onmessage = (ev) => {
        try {
          const evt = JSON.parse(ev.data) as { type: string; payload: Record<string, unknown> }
          const p = evt.payload

          if (evt.type === 'init_snapshot' && p.voice) {
            setVoiceStatus(p.voice as VoiceStatusSnapshot)
          } else if (evt.type === 'voice_state') {
            setVoiceStatus((prev) => ({
              ...prev,
              state: p.state as VoiceState,
              call_mode: typeof p.call_mode === 'boolean' ? p.call_mode : prev.call_mode,
            }))
            if (typeof p.transcript === 'string' && p.transcript.trim()) {
              setLastTranscript(p.transcript.trim())
              setCaptionTimestamp(Date.now())
            }
            if (typeof p.text === 'string' && p.text.trim()) {
              setLastAssistantCaption(p.text.trim())
              setCaptionTimestamp(Date.now())
            }
          } else if (evt.type === 'chat_stream_delta') {
            if (!p.conversation_id || p.conversation_id === activeConvRef.current) {
              setStreamingReply((prev) => prev + String(p.delta || ''))
              setCaptionTimestamp(Date.now())
            }
          } else if (evt.type === 'chat_stream_done') {
            setStreamingReply('')
          } else if (evt.type === 'voice_reloaded') {
            setVoiceStatus(p as unknown as VoiceStatusSnapshot)
            apiFetch<VoiceProfile[]>('/api/voice/voices').then(setVoices).catch(() => {})
          } else if (evt.type === 'audio_level') {
            setAudioLevel(Number(p.level || 0))
          } else if (evt.type === 'wake_detected') {
            setLastWakePhrase(String(p.phrase || ''))
            setCaptionTimestamp(Date.now())
          } else if (evt.type === 'chat_message') {
            const msg = p as unknown as ChatMessage
            if (!msg.conversation_id || msg.conversation_id === activeConvRef.current) {
              setMessages((prev) => (prev.some((m) => m.id === msg.id) ? prev : [...prev, msg]))
            }
            if (msg.role === 'user' && msg.content) {
              setLastTranscript(msg.content)
              setCaptionTimestamp(Date.now())
            } else if (msg.role === 'assistant' && msg.content) {
              setLastAssistantCaption(msg.content)
              setCaptionTimestamp(Date.now())
            }
          } else if (evt.type === 'conversations_updated') {
            apiFetch<{ active_id: string; items: ConversationSession[] }>('/api/conversations')
              .then((d) => setConversations(d.items))
              .catch(() => {})
          } else if (evt.type === 'worker_created' || evt.type === 'worker_updated') {
            const task = p as unknown as WorkerTask
            setTasks((prev) => {
              const exists = prev.some((t) => t.id === task.id)
              return exists ? prev.map((t) => (t.id === task.id ? task : t)) : [task, ...prev]
            })
          } else if (evt.type === 'worker_log') {
            const tid = String(p.task_id)
            const line = String(p.line)
            setTasks((prev) =>
              prev.map((t) => (t.id === tid ? { ...t, logs: [...t.logs.slice(-300), line] } : t))
            )
          } else if (evt.type === 'model_progress') {
            const st = p as unknown as ModelArtifactStatus
            setModels((prev) => prev.map((m) => (m.id === st.id ? st : m)))
          } else if (evt.type === 'config_updated') {
            setConfig(p as unknown as AppConfig)
          } else if (evt.type === 'usage_updated') {
            setUsage(p as unknown as UsageSummary)
          } else if (evt.type === 'artifacts_updated') {
            apiFetch<TaskArtifact[]>('/api/artifacts').then(setArtifacts).catch(() => {})
          } else if (evt.type === 'pipeline_updated') {
            const pipe = p as unknown as TaskPipeline
            setPipelines((prev) =>
              prev.some((x) => x.id === pipe.id) ? prev.map((x) => (x.id === pipe.id ? pipe : x)) : [pipe, ...prev]
            )
          } else if (evt.type === 'schedules_updated') {
            apiFetch<ScheduleItem[]>('/api/schedules').then(setSchedules).catch(() => {})
          } else if (evt.type === 'update_progress') {
            setUpdateProgress(p as unknown as UpdateProgressEvent)
          }
        } catch {
          // ignore malformed ws frame
        }
      }

      ws.onclose = () => {
        setConnected(false)
        if (!disposed) {
          retryTimer = setTimeout(connectWs, 2500)
        }
      }
      ws.onerror = () => ws.close()
    }

    connectWs()
    return () => {
      disposed = true
      if (retryTimer) clearTimeout(retryTimer)
      wsRef.current?.close()
    }
  }, [apiBase, apiFetch, refreshAll])

  const selectConversation = useCallback(
    async (convId: string) => {
      setActiveConversationId(convId)
      await apiFetch(`/api/conversations/${convId}/activate`, { method: 'POST' })
      const hist = await apiFetch<ChatMessage[]>(
        `/api/chat/history?conversation_id=${encodeURIComponent(convId)}`
      )
      setMessages(hist)
    },
    [apiFetch]
  )

  const createConversation = useCallback(
    async (title = '新对话') => {
      const created = await apiFetch<ConversationSession>('/api/conversations', {
        method: 'POST',
        body: JSON.stringify({ title }),
      })
      setConversations((prev) => [created, ...prev])
      setActiveConversationId(created.id)
      setMessages([])
      return created
    },
    [apiFetch]
  )

  const renameConversation = useCallback(
    async (convId: string, title: string) => {
      const updated = await apiFetch<ConversationSession>(`/api/conversations/${convId}`, {
        method: 'PUT',
        body: JSON.stringify({ title }),
      })
      setConversations((prev) => prev.map((c) => (c.id === convId ? updated : c)))
      return updated
    },
    [apiFetch]
  )

  const deleteConversation = useCallback(
    async (convId: string) => {
      const res = await apiFetch<{ ok: boolean; active_id: string }>(`/api/conversations/${convId}`, {
        method: 'DELETE',
      })
      const convData = await apiFetch<{ active_id: string; items: ConversationSession[] }>('/api/conversations')
      const nextId = res.active_id || convData.items[0]?.id || 'default'
      setConversations(convData.items)
      setActiveConversationId(nextId)
      const hist = await apiFetch<ChatMessage[]>(
        `/api/chat/history?conversation_id=${encodeURIComponent(nextId)}`
      )
      setMessages(hist)
    },
    [apiFetch]
  )

  const sendChat = useCallback(
    async (text: string, speakReply?: boolean) => {
      setSendingChat(true)
      try {
        await apiFetch('/api/chat', {
          method: 'POST',
          body: JSON.stringify({
            text,
            source: 'text',
            speak_reply: speakReply,
            conversation_id: activeConvRef.current,
          }),
        })
      } finally {
        setSendingChat(false)
      }
    },
    [apiFetch]
  )

  const clearHistory = useCallback(async () => {
    await apiFetch(
      `/api/chat/history?conversation_id=${encodeURIComponent(activeConvRef.current)}`,
      { method: 'DELETE' }
    )
    setMessages([])
  }, [apiFetch])

  const saveConfig = useCallback(
    async (next: AppConfig) => {
      const saved = await apiFetch<AppConfig>('/api/config', {
        method: 'PUT',
        body: JSON.stringify(next),
      })
      setConfig(saved)
      const vst = await apiFetch<VoiceStatusSnapshot>('/api/voice/status')
      setVoiceStatus(vst)
      return saved
    },
    [apiFetch]
  )

  const createTask = useCallback(
    async (title: string, instruction: string, adapter?: string, workspace?: string) => {
      return apiFetch<WorkerTask>('/api/tasks', {
        method: 'POST',
        body: JSON.stringify({ title, instruction, adapter, workspace }),
      })
    },
    [apiFetch]
  )

  const cancelTask = useCallback(
    async (taskId: string) => {
      return apiFetch<WorkerTask>(`/api/tasks/${taskId}/cancel`, { method: 'POST' })
    },
    [apiFetch]
  )

  const deleteTask = useCallback(
    async (taskId: string) => {
      await apiFetch(`/api/tasks/${taskId}`, { method: 'DELETE' })
      setTasks((prev) => prev.filter((t) => t.id !== taskId))
    },
    [apiFetch]
  )

  const addMemory = useCallback(
    async (content: string, category: string, tags: string[], importance: number) => {
      const item = await apiFetch<MemoryItem>('/api/memories', {
        method: 'POST',
        body: JSON.stringify({ content, category, tags, importance }),
      })
      setMemories((prev) => [item, ...prev])
      return item
    },
    [apiFetch]
  )

  const updateMemory = useCallback(
    async (id: string, content: string, category: string, tags: string[], importance: number) => {
      const item = await apiFetch<MemoryItem>(`/api/memories/${id}`, {
        method: 'PUT',
        body: JSON.stringify({ content, category, tags, importance }),
      })
      setMemories((prev) => prev.map((m) => (m.id === id ? item : m)))
      return item
    },
    [apiFetch]
  )

  const deleteMemory = useCallback(
    async (id: string) => {
      await apiFetch(`/api/memories/${id}`, { method: 'DELETE' })
      setMemories((prev) => prev.filter((m) => m.id !== id))
    },
    [apiFetch]
  )

  const triggerWake = useCallback(() => apiFetch('/api/voice/wake', { method: 'POST' }), [apiFetch])
  const startPtt = useCallback(() => apiFetch('/api/voice/ptt/start', { method: 'POST' }), [apiFetch])
  const stopPtt = useCallback(() => apiFetch('/api/voice/ptt/stop', { method: 'POST' }), [apiFetch])
  const speakText = useCallback(
    (text: string, voiceId?: string, speed?: number) =>
      apiFetch('/api/voice/speak', {
        method: 'POST',
        body: JSON.stringify({ text, voice_id: voiceId, speed }),
      }),
    [apiFetch]
  )
  const stopSpeaking = useCallback(() => apiFetch('/api/voice/stop', { method: 'POST' }), [apiFetch])
  const startCallMode = useCallback(async () => {
    const vst = await apiFetch<VoiceStatusSnapshot>('/api/voice/call/start', { method: 'POST' })
    setVoiceStatus(vst)
    return vst
  }, [apiFetch])
  const stopCallMode = useCallback(async () => {
    const vst = await apiFetch<VoiceStatusSnapshot>('/api/voice/call/stop', { method: 'POST' })
    setVoiceStatus(vst)
    return vst
  }, [apiFetch])
  const dismissVoice = useCallback(async () => {
    const vst = await apiFetch<VoiceStatusSnapshot>('/api/voice/dismiss', { method: 'POST' })
    setVoiceStatus(vst)
    return vst
  }, [apiFetch])
  const testMic = useCallback(
    (durationSec = 3) =>
      apiFetch<MicTestResult>('/api/voice/test-mic', {
        method: 'POST',
        body: JSON.stringify({ duration_sec: durationSec }),
      }),
    [apiFetch]
  )
  const playbackMicTest = useCallback(
    () => apiFetch('/api/voice/test-mic/playback', { method: 'POST' }),
    [apiFetch]
  )
  const downloadModel = useCallback(
    (modelId: string) => apiFetch(`/api/models/${modelId}/download`, { method: 'POST' }),
    [apiFetch]
  )
  const importModelPath = useCallback(
    async (modelId: string, path: string) => {
      const st = await apiFetch<ModelArtifactStatus>(`/api/models/${modelId}/import-path`, {
        method: 'POST',
        body: JSON.stringify({ path }),
      })
      setModels((prev) => prev.map((m) => (m.id === st.id ? st : m)))
      return st
    },
    [apiFetch]
  )
  const importModelFile = useCallback(
    async (modelId: string, file: File) => {
      const form = new FormData()
      form.append('file', file)
      const resp = await fetch(`${apiBase}/api/models/${modelId}/import-file`, {
        method: 'POST',
        body: form,
      })
      if (!resp.ok) {
        const text = await resp.text()
        throw new Error(text || `HTTP ${resp.status}`)
      }
      const st = (await resp.json()) as ModelArtifactStatus
      setModels((prev) => prev.map((m) => (m.id === st.id ? st : m)))
      return st
    },
    [apiBase]
  )
  const deleteModel = useCallback(
    async (modelId: string) => {
      await apiFetch(`/api/models/${modelId}`, { method: 'DELETE' })
      await refreshAll()
    },
    [apiFetch, refreshAll]
  )

  const testOrchestrator = useCallback(
    (payload: { provider: string; api_base: string; api_key: string; model: string }) =>
      apiFetch<{ ok: boolean; latency_ms: number; reply_preview?: string; error?: string }>(
        '/api/orchestrator/test',
        {
          method: 'POST',
          body: JSON.stringify(payload),
        }
      ),
    [apiFetch]
  )

  const testWorker = useCallback(
    (payload: { adapter: string; command?: string; endpoint?: string; api_key?: string; model?: string }) =>
      apiFetch<{ ok: boolean; latency_ms: number; detail?: string; error?: string }>(
        '/api/workers/test',
        {
          method: 'POST',
          body: JSON.stringify(payload),
        }
      ),
    [apiFetch]
  )

  const clearUsage = useCallback(async () => {
    const res = await apiFetch<UsageSummary>('/api/usage', { method: 'DELETE' })
    setUsage(res)
  }, [apiFetch])

  const openArtifact = useCallback(
    (path: string) =>
      apiFetch('/api/artifacts/open', {
        method: 'POST',
        body: JSON.stringify({ path }),
      }),
    [apiFetch]
  )

  const revealArtifact = useCallback(
    (path: string) =>
      apiFetch('/api/artifacts/reveal', {
        method: 'POST',
        body: JSON.stringify({ path }),
      }),
    [apiFetch]
  )

  const previewArtifact = useCallback(
    (path: string) =>
      apiFetch<{ path: string; truncated: boolean; content: string }>(
        `/api/artifacts/preview?path=${encodeURIComponent(path)}`
      ),
    [apiFetch]
  )

  const deleteArtifact = useCallback(
    async (id: string) => {
      await apiFetch(`/api/artifacts/${id}`, { method: 'DELETE' })
      setArtifacts((prev) => prev.filter((a) => a.id !== id))
    },
    [apiFetch]
  )

  const approveTask = useCallback(
    (taskId: string) => apiFetch<WorkerTask>(`/api/tasks/${taskId}/approve`, { method: 'POST' }),
    [apiFetch]
  )
  const rejectTask = useCallback(
    (taskId: string) => apiFetch<WorkerTask>(`/api/tasks/${taskId}/reject`, { method: 'POST' }),
    [apiFetch]
  )
  const followupTask = useCallback(
    (taskId: string, instruction: string) =>
      apiFetch<WorkerTask>(`/api/tasks/${taskId}/followup`, {
        method: 'POST',
        body: JSON.stringify({ instruction }),
      }),
    [apiFetch]
  )
  const createPipeline = useCallback(
    (name: string, steps: PipelineStepSpec[], workspace?: string) =>
      apiFetch<TaskPipeline>('/api/pipelines', {
        method: 'POST',
        body: JSON.stringify({ name, steps, workspace }),
      }),
    [apiFetch]
  )
  const addMcpServer = useCallback(
    async (payload: {
      id: string
      name: string
      transport: 'stdio' | 'http'
      command?: string
      args?: string[]
      url?: string
    }) => {
      const st = await apiFetch<McpServerStatus>('/api/mcp/servers', {
        method: 'POST',
        body: JSON.stringify({
          id: payload.id,
          name: payload.name,
          transport: payload.transport,
          command: payload.command || '',
          args: payload.args || [],
          url: payload.url || '',
          enabled: true,
        }),
      })
      setMcpServers((prev) => [...prev.filter((s) => s.id !== st.id), st])
      return st
    },
    [apiFetch]
  )
  const refreshMcpServer = useCallback(
    async (id: string) => {
      const st = await apiFetch<McpServerStatus>(`/api/mcp/servers/${id}/refresh`, { method: 'POST' })
      setMcpServers((prev) => prev.map((s) => (s.id === id ? st : s)))
      return st
    },
    [apiFetch]
  )
  const deleteMcpServer = useCallback(
    async (id: string) => {
      await apiFetch(`/api/mcp/servers/${id}`, { method: 'DELETE' })
      setMcpServers((prev) => prev.filter((s) => s.id !== id))
    },
    [apiFetch]
  )
  const createSchedule = useCallback(
    async (payload: {
      name: string
      schedule_type: 'interval' | 'daily'
      interval_minutes: number
      daily_time: string
      action_type: 'dispatch_worker' | 'orchestrator_prompt'
      adapter: string
      workspace: string
      prompt: string
    }) => {
      const item = await apiFetch<ScheduleItem>('/api/schedules', {
        method: 'POST',
        body: JSON.stringify({ ...payload, enabled: true }),
      })
      setSchedules((prev) => [item, ...prev])
      return item
    },
    [apiFetch]
  )
  const toggleSchedule = useCallback(
    async (id: string) => {
      const item = await apiFetch<ScheduleItem>(`/api/schedules/${id}/toggle`, { method: 'POST' })
      setSchedules((prev) => prev.map((s) => (s.id === id ? item : s)))
    },
    [apiFetch]
  )
  const runScheduleNow = useCallback(
    (id: string) => apiFetch(`/api/schedules/${id}/run-now`, { method: 'POST' }),
    [apiFetch]
  )
  const deleteSchedule = useCallback(
    async (id: string) => {
      await apiFetch(`/api/schedules/${id}`, { method: 'DELETE' })
      setSchedules((prev) => prev.filter((s) => s.id !== id))
    },
    [apiFetch]
  )

  const checkUpdate = useCallback(async () => {
    setCheckingUpdate(true)
    setUpdateProgress(null)
    try {
      const res = await apiFetch<UpdateCheckResult>('/api/update/check')
      setUpdateInfo(res)
      return res
    } catch (err) {
      const fallback: UpdateCheckResult = {
        ok: false,
        current_version: '1.3.0',
        latest_version: '1.3.0',
        has_update: false,
        mode: 'release',
        error: `检查更新请求失败：${String(err)}`,
      }
      setUpdateInfo(fallback)
      return fallback
    } finally {
      setCheckingUpdate(false)
    }
  }, [apiFetch])

  const applyUpdate = useCallback(async () => {
    setUpdateProgress({ status: 'starting', message: '正在连接 GitHub 开始更新...', progress: 0.05, done: false, error: '' })
    try {
      return await apiFetch('/api/update/apply', { method: 'POST' })
    } catch (err) {
      setUpdateProgress({
        status: 'error',
        message: `启动更新失败：${String(err)}`,
        progress: 0,
        done: true,
        error: String(err),
      })
    }
  }, [apiFetch])

  const activeWorkerCount = tasks.filter(
    (t) => t.status === 'running' || t.status === 'queued' || t.status === 'waiting_approval'
  ).length

  return {
    connected,
    config,
    conversations,
    activeConversationId,
    messages,
    tasks,
    memories,
    voices,
    audioDevices,
    models,
    artifacts,
    pipelines,
    mcpServers,
    schedules,
    updateInfo,
    updateProgress,
    checkingUpdate,
    usage,
    voiceStatus,
    audioLevel,
    lastWakePhrase,
    lastTranscript,
    lastAssistantCaption,
    captionTimestamp,
    sendingChat,
    streamingReply,
    activeWorkerCount,
    refreshAll,
    selectConversation,
    createConversation,
    renameConversation,
    deleteConversation,
    sendChat,
    clearHistory,
    saveConfig,
    createTask,
    cancelTask,
    deleteTask,
    addMemory,
    updateMemory,
    deleteMemory,
    triggerWake,
    startPtt,
    stopPtt,
    speakText,
    stopSpeaking,
    startCallMode,
    stopCallMode,
    dismissVoice,
    testMic,
    playbackMicTest,
    downloadModel,
    importModelPath,
    importModelFile,
    deleteModel,
    testOrchestrator,
    testWorker,
    clearUsage,
    openArtifact,
    revealArtifact,
    previewArtifact,
    deleteArtifact,
    approveTask,
    rejectTask,
    followupTask,
    createPipeline,
    addMcpServer,
    refreshMcpServer,
    deleteMcpServer,
    createSchedule,
    toggleSchedule,
    runScheduleNow,
    deleteSchedule,
    checkUpdate,
    applyUpdate,
  }
}
