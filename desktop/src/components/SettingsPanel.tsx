import React, { useEffect, useState } from 'react'
import { Save, Settings } from 'lucide-react'
import { AppConfig } from '../types'

interface Props {
  config: AppConfig
  onSaveConfig: (next: AppConfig) => Promise<unknown>
}

export const SettingsPanel: React.FC<Props> = ({ config, onSaveConfig }) => {
  const [draft, setDraft] = useState<AppConfig>(config)
  const [savedNotice, setSavedNotice] = useState(false)

  useEffect(() => {
    setDraft(config)
  }, [config])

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
      <section className="rounded-2xl bg-surface-900/70 border border-slate-800 p-5 space-y-3.5">
        <h3 className="text-xs font-semibold text-sky-300 uppercase tracking-wider">
          上层对话主智能体 (Orchestrator LLM)
        </h3>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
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
                    : 'https://api.openai.com/v1'
                setDraft({
                  ...draft,
                  orchestrator: { ...draft.orchestrator, provider, api_base },
                })
              }}
              className="w-full bg-surface-950 border border-slate-700/80 rounded-lg px-3 py-2 text-xs text-slate-100"
            >
              <option value="openai_compatible">OpenAI 兼容协议 (DeepSeek / OpenAI / Qwen / 代理)</option>
              <option value="anthropic">Anthropic 原生协议 (Claude API)</option>
              <option value="ollama">本地 Ollama (无需 API Key)</option>
            </select>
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
              placeholder="如 deepseek-chat / claude-3-5-sonnet-latest / qwen2.5:7b"
              className="w-full bg-surface-950 border border-slate-700/80 rounded-lg px-3 py-2 text-xs text-slate-100"
            />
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
              className="w-full bg-surface-950 border border-slate-700/80 rounded-lg px-3 py-2 text-xs text-slate-100"
            />
          </label>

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
              placeholder="sk-..."
              className="w-full bg-surface-950 border border-slate-700/80 rounded-lg px-3 py-2 text-xs text-slate-100"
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
            return (
              <label key={key} className="text-xs text-slate-300 space-y-1">
                <span>{key} 可执行命令路径</span>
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
                  className="w-full bg-surface-950 border border-slate-700/80 rounded-lg px-3 py-2 text-xs text-slate-100 font-mono"
                />
              </label>
            )
          })}
        </div>
      </section>
    </div>
  )
}
