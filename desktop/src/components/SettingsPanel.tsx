import React, { useEffect, useState } from 'react'
import { CheckCircle2, Loader2, Monitor, PlugZap, Plus, RefreshCw, Save, Settings, Sparkles, Trash2, XCircle } from 'lucide-react'
import { AppConfig, McpServerStatus, StartupSettings } from '../types'

interface TestResult {
  ok: boolean
  latency_ms: number
  reply_preview?: string
  detail?: string
  error?: string
}

interface Props {
  config: AppConfig
  mcpServers: McpServerStatus[]
  onSaveConfig: (next: AppConfig) => Promise<unknown>
  onTestOrchestrator: (payload: {
    provider: string
    api_base: string
    api_key: string
    model: string
  }) => Promise<TestResult>
  onTestWorker: (payload: {
    adapter: string
    command?: string
    endpoint?: string
    api_key?: string
    model?: string
  }) => Promise<TestResult>
  onAddMcpServer: (payload: {
    id: string
    name: string
    transport: 'stdio' | 'http'
    command?: string
    args?: string[]
    url?: string
  }) => Promise<unknown>
  onRefreshMcpServer: (id: string) => Promise<unknown>
  onDeleteMcpServer: (id: string) => Promise<unknown>
}

interface ProviderPreset {
  id: string
  name: string
  badge: string
  provider: 'openai_compatible' | 'anthropic' | 'ollama'
  api_base: string
  default_model: string
  models: string[]
  hint?: string
}

const PROVIDER_PRESETS: ProviderPreset[] = [
  {
    id: 'deepseek',
    name: 'DeepSeek',
    badge: '深度求索',
    provider: 'openai_compatible',
    api_base: 'https://api.deepseek.com/v1',
    default_model: 'deepseek-chat',
    models: ['deepseek-chat', 'deepseek-reasoner'],
    hint: '填入 DeepSeek API Key 即可直接使用（支持工具调度）',
  },
  {
    id: 'qwen',
    name: '通义千问',
    badge: '阿里云百炼',
    provider: 'openai_compatible',
    api_base: 'https://dashscope.aliyuncs.com/compatible-mode/v1',
    default_model: 'qwen-plus',
    models: ['qwen-plus', 'qwen-max', 'qwen-turbo', 'qwen2.5-72b-instruct'],
    hint: '填入阿里云百炼 DashScope API Key 即可',
  },
  {
    id: 'zhipu',
    name: '智谱 GLM',
    badge: 'BigModel',
    provider: 'openai_compatible',
    api_base: 'https://open.bigmodel.cn/api/paas/v4',
    default_model: 'glm-4-plus',
    models: ['glm-4-plus', 'glm-4-air', 'glm-4-flash'],
    hint: 'glm-4-flash 免费高速，glm-4-plus 调度能力最强',
  },
  {
    id: 'kimi',
    name: 'Kimi',
    badge: '月之暗面',
    provider: 'openai_compatible',
    api_base: 'https://api.moonshot.cn/v1',
    default_model: 'moonshot-v1-8k',
    models: ['moonshot-v1-8k', 'moonshot-v1-32k', 'kimi-k2-0711-preview'],
    hint: '填入 Moonshot API Key 即可',
  },
  {
    id: 'doubao',
    name: '豆包 Ark',
    badge: '火山引擎',
    provider: 'openai_compatible',
    api_base: 'https://ark.cn-beijing.volces.com/api/v3',
    default_model: 'doubao-1-5-pro-32k-250115',
    models: ['doubao-1-5-pro-32k-250115', 'doubao-1-5-lite-32k-250115'],
    hint: '模型名可直接填模型 ID 或火山方舟推理接入点 ID (ep-...)',
  },
  {
    id: 'siliconflow',
    name: '硅基流动',
    badge: 'SiliconFlow',
    provider: 'openai_compatible',
    api_base: 'https://api.siliconflow.cn/v1',
    default_model: 'deepseek-ai/DeepSeek-V3',
    models: ['deepseek-ai/DeepSeek-V3', 'Qwen/Qwen2.5-72B-Instruct', 'Qwen/Qwen2.5-7B-Instruct'],
    hint: '一站式聚合 DeepSeek / Qwen 等开源模型',
  },
  {
    id: 'minimax',
    name: 'MiniMax',
    badge: '海螺开放平台',
    provider: 'openai_compatible',
    api_base: 'https://api.minimax.chat/v1',
    default_model: 'MiniMax-Text-01',
    models: ['MiniMax-Text-01', 'abab6.5s-chat'],
  },
  {
    id: 'stepfun',
    name: '阶跃星辰',
    badge: 'StepFun',
    provider: 'openai_compatible',
    api_base: 'https://api.stepfun.com/v1',
    default_model: 'step-2-mini',
    models: ['step-2-mini', 'step-1-8k'],
  },
  {
    id: 'ollama',
    name: '本地 Ollama',
    badge: '免 Key 离线',
    provider: 'ollama',
    api_base: 'http://127.0.0.1:11434/v1',
    default_model: 'qwen2.5:7b',
    models: ['qwen2.5:7b', 'qwen2.5:14b', 'deepseek-r1:8b'],
    hint: '完全本地离线运行，无需 API Key',
  },
  {
    id: 'anthropic',
    name: 'Claude',
    badge: 'Anthropic',
    provider: 'anthropic',
    api_base: 'https://api.anthropic.com',
    default_model: 'claude-sonnet-4-20250514',
    models: ['claude-sonnet-4-20250514', 'claude-3-5-sonnet-latest'],
  },
  {
    id: 'openai',
    name: 'OpenAI',
    badge: 'GPT',
    provider: 'openai_compatible',
    api_base: 'https://api.openai.com/v1',
    default_model: 'gpt-4o-mini',
    models: ['gpt-4o-mini', 'gpt-4o'],
  },
]

export const SettingsPanel: React.FC<Props> = ({
  config,
  mcpServers,
  onSaveConfig,
  onTestOrchestrator,
  onTestWorker,
  onAddMcpServer,
  onRefreshMcpServer,
  onDeleteMcpServer,
}) => {
  const [draft, setDraft] = useState<AppConfig>(config)
  const [savedNotice, setSavedNotice] = useState(false)
  const [testingOrch, setTestingOrch] = useState(false)
  const [orchResult, setOrchResult] = useState<TestResult | null>(null)
  const [testingWorker, setTestingWorker] = useState<Record<string, boolean>>({})
  const [workerResults, setWorkerResults] = useState<Record<string, TestResult>>({})
  const [mcpName, setMcpName] = useState('')
  const [mcpTransport, setMcpTransport] = useState<'stdio' | 'http'>('stdio')
  const [mcpCommand, setMcpCommand] = useState('')
  const [mcpArgs, setMcpArgs] = useState('')
  const [mcpUrl, setMcpUrl] = useState('')
  const [addingMcp, setAddingMcp] = useState(false)

  const handleAddMcp = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!mcpName.trim()) return
    setAddingMcp(true)
    try {
      const id = mcpName.trim().toLowerCase().replace(/[^a-z0-9_-]+/g, '-') || `mcp-${Date.now()}`
      await onAddMcpServer({
        id,
        name: mcpName.trim(),
        transport: mcpTransport,
        command: mcpCommand.trim(),
        args: mcpArgs.trim() ? mcpArgs.trim().split(/\s+/) : [],
        url: mcpUrl.trim(),
      })
      setMcpName('')
      setMcpCommand('')
      setMcpArgs('')
      setMcpUrl('')
    } finally {
      setAddingMcp(false)
    }
  }

  const [startupPrefs, setStartupPrefs] = useState<StartupSettings>({
    autoLaunch: false,
    startMinimized: false,
  })
  const [startupSaved, setStartupSaved] = useState(false)

  useEffect(() => {
    setDraft(config)
  }, [config])

  useEffect(() => {
    window.echohive?.getStartupSettings?.().then((res) => {
      if (res) setStartupPrefs(res)
    }).catch(() => {})
  }, [])

  const updateStartupPref = async (patch: Partial<StartupSettings>) => {
    const optimistic = { ...startupPrefs, ...patch }
    setStartupPrefs(optimistic)
    if (window.echohive?.setStartupSettings) {
      const updated = await window.echohive.setStartupSettings(patch)
      setStartupPrefs(updated)
      setStartupSaved(true)
      setTimeout(() => setStartupSaved(false), 1800)
    }
  }

  const handleTestOrchestrator = async () => {
    setTestingOrch(true)
    setOrchResult(null)
    try {
      const res = await onTestOrchestrator({
        provider: draft.orchestrator.provider,
        api_base: draft.orchestrator.api_base,
        api_key: draft.orchestrator.api_key,
        model: draft.orchestrator.model,
      })
      setOrchResult(res)
    } catch (err) {
      setOrchResult({ ok: false, latency_ms: 0, error: String(err) })
    } finally {
      setTestingOrch(false)
    }
  }

  const handleTestWorker = async (key: string) => {
    const ad = draft.workers.adapters[key]
    if (!ad) return
    setTestingWorker((prev) => ({ ...prev, [key]: true }))
    try {
      const res = await onTestWorker({
        adapter: key,
        command: ad.command,
        endpoint: ad.endpoint,
        api_key: ad.api_key,
        model: ad.model,
      })
      setWorkerResults((prev) => ({ ...prev, [key]: res }))
    } catch (err) {
      setWorkerResults((prev) => ({ ...prev, [key]: { ok: false, latency_ms: 0, error: String(err) } }))
    } finally {
      setTestingWorker((prev) => ({ ...prev, [key]: false }))
    }
  }

  const activePreset = PROVIDER_PRESETS.find(
    (p) =>
      p.provider === draft.orchestrator.provider &&
      draft.orchestrator.api_base.replace(/\/+$/, '') === p.api_base.replace(/\/+$/, '')
  )

  const applyPreset = (preset: ProviderPreset) => {
    setDraft({
      ...draft,
      orchestrator: {
        ...draft.orchestrator,
        provider: preset.provider,
        api_base: preset.api_base,
        model: preset.default_model,
      },
    })
  }

  const handleSave = async () => {
    await onSaveConfig(draft)
    setSavedNotice(true)
    setTimeout(() => setSavedNotice(false), 2000)
  }

  return (
    <div className="h-full overflow-y-auto p-5 space-y-6">
      <div className="flex items-center justify-between">
        <h2 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
          <Settings className="w-4 h-4 text-sky-400" />
          智能体后端与协作配置
        </h2>
        <button
          onClick={handleSave}
          className="px-4 py-1.5 rounded-lg bg-sky-600 hover:bg-sky-500 text-white text-xs font-medium flex items-center gap-1.5"
        >
          <Save className="w-3.5 h-3.5" />
          {savedNotice ? '已保存生效' : '保存配置'}
        </button>
      </div>

      {/* Orchestrator LLM */}
      <section className="rounded-2xl bg-surface-900/70 border border-slate-800 p-5 space-y-4">
        <div className="flex items-center justify-between gap-2">
          <h3 className="text-xs font-semibold text-sky-300 uppercase tracking-wider">
            上层对话主智能体 (Orchestrator LLM)
          </h3>
          <div className="flex items-center gap-3">
            <span className="text-[11px] text-slate-400 hidden sm:flex items-center gap-1">
              <Sparkles className="w-3 h-3 text-sky-400" />
              点选厂商模板后填 Key 即可
            </span>
            <button
              type="button"
              onClick={handleTestOrchestrator}
              disabled={testingOrch}
              className="px-3 py-1 rounded-lg bg-emerald-600/20 hover:bg-emerald-600/35 disabled:opacity-50 text-emerald-300 border border-emerald-500/35 text-xs font-medium flex items-center gap-1.5 transition-colors"
            >
              {testingOrch ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
              ) : (
                <PlugZap className="w-3.5 h-3.5" />
              )}
              {testingOrch ? '检测中...' : '检测连接'}
            </button>
          </div>
        </div>

        {orchResult && (
          <div
            className={`text-xs rounded-xl px-3.5 py-2 border flex items-center gap-2 ${
              orchResult.ok
                ? 'bg-emerald-500/10 border-emerald-500/35 text-emerald-200'
                : 'bg-rose-500/10 border-rose-500/35 text-rose-200'
            }`}
          >
            {orchResult.ok ? (
              <>
                <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
                <span>
                  连接成功！延迟 {orchResult.latency_ms} ms
                  {orchResult.reply_preview ? ` · 模型回复: "${orchResult.reply_preview}"` : ''}
                </span>
              </>
            ) : (
              <>
                <XCircle className="w-4 h-4 text-rose-400 shrink-0" />
                <span className="break-all">连接失败：{orchResult.error}</span>
              </>
            )}
          </div>
        )}

        {/* One-Click Provider Presets */}
        <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 gap-2">
          {PROVIDER_PRESETS.map((preset) => {
            const isSelected = activePreset?.id === preset.id
            return (
              <button
                key={preset.id}
                type="button"
                onClick={() => applyPreset(preset)}
                className={`text-left px-3 py-2 rounded-xl border transition-all ${
                  isSelected
                    ? 'bg-sky-500/15 border-sky-400/70 text-sky-100'
                    : 'bg-surface-950/60 border-slate-800 hover:border-slate-600 text-slate-300'
                }`}
              >
                <div className="text-xs font-semibold truncate">{preset.name}</div>
                <div className="text-[10px] text-slate-400 truncate">{preset.badge}</div>
              </button>
            )
          })}
        </div>

        {activePreset?.hint && (
          <div className="text-[11px] text-sky-300/90 bg-sky-500/10 border border-sky-500/25 rounded-lg px-3 py-1.5">
            {activePreset.hint}
          </div>
        )}

        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          <label className="text-xs text-slate-300 space-y-1">
            <span>API Key（本地 Ollama 可留空）</span>
            <input
              type="password"
              value={draft.orchestrator.api_key}
              onChange={(e) =>
                setDraft({
                  ...draft,
                  orchestrator: { ...draft.orchestrator, api_key: e.target.value },
                })
              }
              placeholder="粘贴对应厂商的 API Key (sk-...)"
              className="w-full bg-surface-950 border border-sky-500/40 rounded-lg px-3 py-2 text-xs text-slate-100 focus:outline-none focus:border-sky-400"
            />
          </label>

          <label className="text-xs text-slate-300 space-y-1">
            <span>模型名称</span>
            <input
              value={draft.orchestrator.model}
              onChange={(e) =>
                setDraft({
                  ...draft,
                  orchestrator: { ...draft.orchestrator, model: e.target.value },
                })
              }
              placeholder="如 deepseek-chat / qwen-plus / glm-4-plus"
              className="w-full bg-surface-950 border border-slate-700/80 rounded-lg px-3 py-2 text-xs text-slate-100"
            />
          </label>

          {activePreset && activePreset.models.length > 0 && (
            <div className="md:col-span-2 flex flex-wrap items-center gap-1.5">
              <span className="text-[11px] text-slate-400 mr-1">快捷切换模型:</span>
              {activePreset.models.map((m) => (
                <button
                  key={m}
                  type="button"
                  onClick={() =>
                    setDraft({
                      ...draft,
                      orchestrator: { ...draft.orchestrator, model: m },
                    })
                  }
                  className={`px-2 py-0.5 rounded-md text-[11px] border transition-colors ${
                    draft.orchestrator.model === m
                      ? 'bg-sky-500/20 border-sky-400/60 text-sky-200'
                      : 'bg-surface-950 border-slate-800 text-slate-400 hover:text-slate-200'
                  }`}
                >
                  {m}
                </button>
              ))}
            </div>
          )}

          <label className="text-xs text-slate-300 space-y-1">
            <span>协议类型</span>
            <select
              value={draft.orchestrator.provider}
              onChange={(e) => {
                const provider = e.target.value
                const api_base =
                  provider === 'anthropic'
                    ? 'https://api.anthropic.com'
                    : provider === 'ollama'
                    ? 'http://127.0.0.1:11434/v1'
                    : draft.orchestrator.api_base || 'https://api.openai.com/v1'
                setDraft({
                  ...draft,
                  orchestrator: { ...draft.orchestrator, provider, api_base },
                })
              }}
              className="w-full bg-surface-950 border border-slate-700/80 rounded-lg px-3 py-2 text-xs text-slate-100"
            >
              <option value="openai_compatible">OpenAI 兼容协议 (DeepSeek / 通义 / 智谱 / Kimi / 豆包等)</option>
              <option value="anthropic">Anthropic 原生协议 (Claude API)</option>
              <option value="ollama">本地 Ollama (无需 API Key)</option>
            </select>
          </label>

          <label className="text-xs text-slate-300 space-y-1">
            <span>API Base URL</span>
            <input
              value={draft.orchestrator.api_base}
              onChange={(e) =>
                setDraft({
                  ...draft,
                  orchestrator: { ...draft.orchestrator, api_base: e.target.value },
                })
              }
              className="w-full bg-surface-950 border border-slate-700/80 rounded-lg px-3 py-2 text-xs text-slate-100 font-mono"
            />
          </label>
        </div>

        <label className="block text-xs text-slate-300 space-y-1">
          <span>主智能体系统人设 (System Prompt)</span>
          <textarea
            rows={4}
            value={draft.orchestrator.system_prompt}
            onChange={(e) =>
              setDraft({
                ...draft,
                orchestrator: { ...draft.orchestrator, system_prompt: e.target.value },
              })
            }
            className="w-full bg-surface-950 border border-slate-700/80 rounded-lg px-3 py-2 text-xs text-slate-100 leading-relaxed"
          />
        </label>

        <div className="flex flex-wrap items-center gap-6">
          <label className="flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
            <input
              type="checkbox"
              checked={draft.orchestrator.require_dispatch_confirm ?? true}
              onChange={(e) =>
                setDraft({
                  ...draft,
                  orchestrator: {
                    ...draft.orchestrator,
                    require_dispatch_confirm: e.target.checked,
                  },
                })
              }
              className="accent-sky-500"
            />
            派发后台任务前先与我确认方案（推荐，防止一提需求就乱派单）
          </label>

          <label className="flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
            <input
              type="checkbox"
              checked={draft.orchestrator.auto_announce_worker_events}
              onChange={(e) =>
                setDraft({
                  ...draft,
                  orchestrator: {
                    ...draft.orchestrator,
                    auto_announce_worker_events: e.target.checked,
                  },
                })
              }
              className="accent-sky-500"
            />
            下层工作智能体完成任务时自动语音汇报
          </label>
        </div>
      </section>

      {/* Workers Config */}
      <section className="rounded-2xl bg-surface-900/70 border border-slate-800 p-5 space-y-3.5">
        <h3 className="text-xs font-semibold text-amber-300 uppercase tracking-wider">
          下层工作智能体配置 (Claude Code / Codex / Gemini / Custom)
        </h3>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          <label className="text-xs text-slate-300 space-y-1">
            <span>默认工作智能体</span>
            <select
              value={draft.workers.default_adapter}
              onChange={(e) =>
                setDraft({
                  ...draft,
                  workers: { ...draft.workers, default_adapter: e.target.value },
                })
              }
              className="w-full bg-surface-950 border border-slate-700/80 rounded-lg px-3 py-2 text-xs text-slate-100"
            >
              <option value="claude_code">Claude Code CLI</option>
              <option value="codex_cli">Codex CLI</option>
              <option value="gemini_cli">Gemini CLI</option>
              <option value="custom_cli">自定义命令</option>
              <option value="http_agent">HTTP / Ollama 智能体</option>
            </select>
          </label>

          <label className="text-xs text-slate-300 space-y-1">
            <span>最大并行工作智能体数</span>
            <input
              type="number"
              min={1}
              max={10}
              value={draft.workers.max_concurrent}
              onChange={(e) =>
                setDraft({
                  ...draft,
                  workers: { ...draft.workers, max_concurrent: Number(e.target.value) || 3 },
                })
              }
              className="w-full bg-surface-950 border border-slate-700/80 rounded-lg px-3 py-2 text-xs text-slate-100"
            />
          </label>

          <label className="text-xs text-slate-300 space-y-1">
            <span>默认工作目录</span>
            <input
              value={draft.workers.default_workspace}
              onChange={(e) =>
                setDraft({
                  ...draft,
                  workers: { ...draft.workers, default_workspace: e.target.value },
                })
              }
              className="w-full bg-surface-950 border border-slate-700/80 rounded-lg px-3 py-2 text-xs text-slate-100"
            />
          </label>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-3 pt-1">
          {(['claude_code', 'codex_cli', 'gemini_cli'] as const).map((key) => {
            const ad = draft.workers.adapters[key]
            if (!ad) return null
            const res = workerResults[key]
            return (
              <div key={key} className="space-y-1.5">
                <span className="text-xs text-slate-300 block">{key} 可执行命令路径</span>
                <div className="flex gap-1.5">
                  <input
                    value={ad.command}
                    onChange={(e) =>
                      setDraft({
                        ...draft,
                        workers: {
                          ...draft.workers,
                          adapters: {
                            ...draft.workers.adapters,
                            [key]: { ...ad, command: e.target.value },
                          },
                        },
                      })
                    }
                    className="flex-1 bg-surface-950 border border-slate-700/80 rounded-lg px-3 py-2 text-xs text-slate-100 font-mono"
                  />
                  <button
                    type="button"
                    onClick={() => handleTestWorker(key)}
                    disabled={testingWorker[key]}
                    className="px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 disabled:opacity-50 text-slate-200 text-xs flex items-center gap-1 shrink-0"
                  >
                    {testingWorker[key] ? (
                      <Loader2 className="w-3.5 h-3.5 animate-spin" />
                    ) : (
                      <PlugZap className="w-3.5 h-3.5 text-amber-400" />
                    )}
                    检测
                  </button>
                </div>
                <label className="flex items-center gap-1.5 text-[11px] text-slate-400 cursor-pointer pt-0.5">
                  <input
                    type="checkbox"
                    checked={ad.auto_approve ?? true}
                    onChange={(e) =>
                      setDraft({
                        ...draft,
                        workers: {
                          ...draft.workers,
                          adapters: {
                            ...draft.workers.adapters,
                            [key]: { ...ad, auto_approve: e.target.checked },
                          },
                        },
                      })
                    }
                    className="accent-amber-500"
                  />
                  非交互自动授权文件读写与命令（避免后台权限拦截）
                </label>
                {res && (
                  <div
                    className={`text-[11px] flex items-center gap-1 ${
                      res.ok ? 'text-emerald-300' : 'text-rose-300'
                    }`}
                  >
                    {res.ok ? (
                      <CheckCircle2 className="w-3.5 h-3.5 shrink-0" />
                    ) : (
                      <XCircle className="w-3.5 h-3.5 shrink-0" />
                    )}
                    <span className="truncate" title={res.ok ? res.detail : res.error}>
                      {res.ok ? `已连通 (${res.latency_ms}ms) ${res.detail}` : res.error}
                    </span>
                  </div>
                )}
              </div>
            )
          })}
        </div>

        <label className="flex items-center gap-2 text-xs text-slate-300 cursor-pointer pt-2">
          <input
            type="checkbox"
            checked={draft.workers.require_high_risk_approval ?? true}
            onChange={(e) =>
              setDraft({
                ...draft,
                workers: {
                  ...draft.workers,
                  require_high_risk_approval: e.target.checked,
                },
              })
            }
            className="accent-amber-500"
          />
          高风险操作人工审批保护（检测到删文件/强推等指令时自动暂停等待批准）
        </label>
      </section>

      {/* MCP Servers Section */}
      <section className="rounded-2xl bg-surface-900/70 border border-slate-800 p-5 space-y-3.5">
        <div className="flex items-center justify-between">
          <h3 className="text-xs font-semibold text-violet-300 uppercase tracking-wider">
            MCP (Model Context Protocol) 工具扩展
          </h3>
          <span className="text-[11px] text-slate-400">
            挂载后主智能体自动获得外部 MCP 工具能力（共 {mcpServers.length} 个服务）
          </span>
        </div>

        <form onSubmit={handleAddMcp} className="grid grid-cols-12 gap-2">
          <input
            value={mcpName}
            onChange={(e) => setMcpName(e.target.value)}
            placeholder="服务名称 (如 filesystem)"
            className="col-span-3 bg-surface-950 border border-slate-700/80 rounded-lg px-3 py-2 text-xs text-slate-100"
          />
          <select
            value={mcpTransport}
            onChange={(e) => setMcpTransport(e.target.value as 'stdio' | 'http')}
            className="col-span-2 bg-surface-950 border border-slate-700/80 rounded-lg px-2 py-2 text-xs text-slate-100"
          >
            <option value="stdio">stdio 命令</option>
            <option value="http">HTTP JSON-RPC</option>
          </select>
          {mcpTransport === 'stdio' ? (
            <>
              <input
                value={mcpCommand}
                onChange={(e) => setMcpCommand(e.target.value)}
                placeholder="启动命令 (如 npx)"
                className="col-span-2 bg-surface-950 border border-slate-700/80 rounded-lg px-3 py-2 text-xs text-slate-100 font-mono"
              />
              <input
                value={mcpArgs}
                onChange={(e) => setMcpArgs(e.target.value)}
                placeholder="参数 (空格分隔，如 -y @modelcontextprotocol/server-filesystem .)"
                className="col-span-3 bg-surface-950 border border-slate-700/80 rounded-lg px-3 py-2 text-xs text-slate-100 font-mono"
              />
            </>
          ) : (
            <input
              value={mcpUrl}
              onChange={(e) => setMcpUrl(e.target.value)}
              placeholder="HTTP MCP Endpoint URL (如 http://127.0.0.1:8000/mcp)"
              className="col-span-5 bg-surface-950 border border-slate-700/80 rounded-lg px-3 py-2 text-xs text-slate-100 font-mono"
            />
          )}
          <button
            type="submit"
            disabled={addingMcp || !mcpName.trim()}
            className="col-span-2 rounded-lg bg-violet-600 hover:bg-violet-500 disabled:opacity-40 text-white text-xs font-medium flex items-center justify-center gap-1"
          >
            <Plus className="w-3.5 h-3.5" />
            添加 MCP
          </button>
        </form>

        {mcpServers.length > 0 && (
          <div className="space-y-2">
            {mcpServers.map((s) => (
              <div
                key={s.id}
                className="p-3 rounded-xl bg-surface-950/70 border border-slate-800 flex items-center justify-between gap-3"
              >
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <span className="text-xs font-semibold text-slate-100">{s.name}</span>
                    <span className="text-[10px] px-1.5 py-0.5 rounded bg-slate-800 text-slate-400">
                      {s.transport}
                    </span>
                    <span className="text-[10px] px-1.5 py-0.5 rounded bg-violet-500/15 text-violet-300">
                      {s.tool_count} 个工具
                    </span>
                  </div>
                  {s.error && <p className="text-[11px] text-rose-400 mt-0.5 truncate">{s.error}</p>}
                  {s.tools.length > 0 && (
                    <p className="text-[10px] text-slate-400 mt-0.5 truncate">
                      已加载工具: {s.tools.map((t) => t.name).join(', ')}
                    </p>
                  )}
                </div>
                <div className="flex items-center gap-1.5 shrink-0">
                  <button
                    type="button"
                    onClick={() => onRefreshMcpServer(s.id)}
                    className="p-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300"
                    title="刷新工具列表"
                  >
                    <RefreshCw className="w-3.5 h-3.5" />
                  </button>
                  <button
                    type="button"
                    onClick={() => onDeleteMcpServer(s.id)}
                    className="p-1.5 rounded-lg text-slate-500 hover:text-rose-400 hover:bg-slate-800"
                    title="删除"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* Desktop Auto-Launch & Silent Tray Residency */}
      <section className="rounded-2xl bg-surface-900/70 border border-slate-800 p-5 space-y-3">
        <div className="flex items-center justify-between gap-2">
          <h3 className="text-xs font-semibold text-emerald-300 uppercase tracking-wider flex items-center gap-1.5">
            <Monitor className="w-3.5 h-3.5" />
            桌面驻留与开机自启动
          </h3>
          {startupSaved && <span className="text-[11px] text-emerald-400">已即时生效</span>}
        </div>
        <p className="text-[11px] text-slate-400">
          开启后，灵犀智唤可像系统语音助手一样随开机自动启动并静默驻留托盘，仅在桌面保留悬浮球，随叫随到。
        </p>
        <div className="space-y-2.5 pt-1">
          <label className="flex items-center gap-2 text-xs text-slate-200 cursor-pointer">
            <input
              type="checkbox"
              checked={startupPrefs.autoLaunch}
              onChange={(e) => updateStartupPref({ autoLaunch: e.target.checked })}
              className="accent-emerald-500"
            />
            开机自动启动灵犀智唤（支持 Windows 与 macOS 登录项）
          </label>
          <label className="flex items-center gap-2 text-xs text-slate-200 cursor-pointer">
            <input
              type="checkbox"
              checked={startupPrefs.startMinimized}
              onChange={(e) => updateStartupPref({ startMinimized: e.target.checked })}
              className="accent-emerald-500"
            />
            启动时静默驻留系统托盘（不弹出主窗口，仅显示桌面悬浮唤醒球）
          </label>
        </div>
      </section>
    </div>
  )
}
