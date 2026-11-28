import React, { useState } from 'react'
import { Check, Download, Mic, Plus, Trash2, Volume2 } from 'lucide-react'
import { AppConfig, ModelArtifactStatus, VoiceProfile, VoiceStatusSnapshot } from '../types'

interface Props {
  config: AppConfig
  voices: VoiceProfile[]
  models: ModelArtifactStatus[]
  voiceStatus: VoiceStatusSnapshot
  onSaveConfig: (next: AppConfig) => Promise<unknown>
  onSpeak: (text: string, voiceId?: string, speed?: number) => Promise<unknown>
  onDownloadModel: (modelId: string) => Promise<unknown>
}

export const VoicePanel: React.FC<Props> = ({
  config,
  voices,
  models,
  voiceStatus,
  onSaveConfig,
  onSpeak,
  onDownloadModel,
}) => {
  const [newPhrase, setNewPhrase] = useState('')
  const [previewText, setPreviewText] = useState('你好，我是你的桌面语音主智能体灵犀，后台任务正在稳步推进中。')
  const [saving, setSaving] = useState(false)

  const addKeyword = async () => {
    const phrase = newPhrase.trim()
    if (!phrase) return
    const next: AppConfig = {
      ...config,
      wake: {
        ...config.wake,
        keywords: [
          ...config.wake.keywords,
          {
            id: `kw-${Date.now()}`,
            phrase,
            tokens: '',
            boosting_score: 1.6,
            trigger_threshold: 0.25,
            enabled: true,
          },
        ],
      },
    }
    setNewPhrase('')
    setSaving(true)
    try {
      await onSaveConfig(next)
    } finally {
      setSaving(false)
    }
  }

  const removeKeyword = async (id: string) => {
    await onSaveConfig({
      ...config,
      wake: {
        ...config.wake,
        keywords: config.wake.keywords.filter((k) => k.id !== id),
      },
    })
  }

  const toggleKeyword = async (id: string) => {
    await onSaveConfig({
      ...config,
      wake: {
        ...config.wake,
        keywords: config.wake.keywords.map((k) => (k.id === id ? { ...k, enabled: !k.enabled } : k)),
      },
    })
  }

  const selectVoice = async (voiceId: string) => {
    await onSaveConfig({
      ...config,
      tts: { ...config.tts, voice_id: voiceId },
    })
  }

  return (
    <div className="h-full overflow-y-auto p-5 space-y-6">
      {/* Section 1: Custom Wake Words */}
      <section className="rounded-2xl bg-surface-900/70 border border-slate-800 p-5 space-y-4">
        <div className="flex items-center justify-between">
          <div>
            <h3 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
              <Mic className="w-4 h-4 text-sky-400" />
              纯离线自定义唤醒词
            </h3>
            <p className="text-xs text-slate-400 mt-0.5">{voiceStatus.wake_status}</p>
          </div>
          <label className="flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
            <input
              type="checkbox"
              checked={config.wake.enabled}
              onChange={(e) =>
                onSaveConfig({
                  ...config,
                  wake: { ...config.wake, enabled: e.target.checked },
                })
              }
              className="accent-sky-500"
            />
            启用语音唤醒监听
          </label>
        </div>

        <div className="flex gap-2">
          <input
            value={newPhrase}
            onChange={(e) => setNewPhrase(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && addKeyword()}
            placeholder="输入任意中文唤醒词，例如：小灵同学、唤醒助手、你好管家..."
            className="flex-1 bg-surface-950 border border-slate-700/80 rounded-xl px-3.5 py-2 text-xs text-slate-100 focus:outline-none focus:border-sky-500"
          />
          <button
            onClick={addKeyword}
            disabled={saving || !newPhrase.trim()}
            className="px-4 py-2 rounded-xl bg-sky-600 hover:bg-sky-500 disabled:opacity-40 text-white text-xs font-medium flex items-center gap-1"
          >
            <Plus className="w-3.5 h-3.5" />
            添加唤醒词
          </button>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
          {config.wake.keywords.map((kw) => (
            <div
              key={kw.id}
              className="flex items-center justify-between px-3.5 py-2.5 rounded-xl bg-surface-950/70 border border-slate-800"
            >
              <div className="flex items-center gap-2.5">
                <input
                  type="checkbox"
                  checked={kw.enabled}
                  onChange={() => toggleKeyword(kw.id)}
                  className="accent-sky-500"
                />
                <div>
                  <div className="text-sm font-medium text-slate-100">{kw.phrase}</div>
                  <div className="text-[11px] text-slate-500">
                    增益 {kw.boosting_score} · 阈值 {kw.trigger_threshold}
                  </div>
                </div>
              </div>
              <button
                onClick={() => removeKeyword(kw.id)}
                className="p-1.5 text-slate-500 hover:text-rose-400"
              >
                <Trash2 className="w-3.5 h-3.5" />
              </button>
            </div>
          ))}
        </div>
      </section>

      {/* Section 2: Multi-Voice Offline TTS */}
      <section className="rounded-2xl bg-surface-900/70 border border-slate-800 p-5 space-y-4">
        <div className="flex items-center justify-between">
          <div>
            <h3 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
              <Volume2 className="w-4 h-4 text-violet-400" />
              离线多音色语音合成 (TTS)
            </h3>
            <p className="text-xs text-slate-400 mt-0.5">
              支持 Windows 本地 SAPI5 音色即开即用，下载 AISHELL3 离线模型后自动解锁 174 种神经网络音色。
            </p>
          </div>
          <label className="flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
            <input
              type="checkbox"
              checked={config.tts.auto_speak}
              onChange={(e) =>
                onSaveConfig({
                  ...config,
                  tts: { ...config.tts, auto_speak: e.target.checked },
                })
              }
              className="accent-violet-500"
            />
            自动语音播报回复
          </label>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <label className="text-xs text-slate-300 space-y-1">
            <span>语速 ({config.tts.speed.toFixed(2)}x)</span>
            <input
              type="range"
              min={0.6}
              max={1.6}
              step={0.05}
              value={config.tts.speed}
              onChange={(e) =>
                onSaveConfig({
                  ...config,
                  tts: { ...config.tts, speed: parseFloat(e.target.value) },
                })
              }
              className="w-full accent-violet-500"
            />
          </label>
          <label className="text-xs text-slate-300 space-y-1">
            <span>音量 ({Math.round(config.tts.volume * 100)}%)</span>
            <input
              type="range"
              min={0.1}
              max={1.0}
              step={0.05}
              value={config.tts.volume}
              onChange={(e) =>
                onSaveConfig({
                  ...config,
                  tts: { ...config.tts, volume: parseFloat(e.target.value) },
                })
              }
              className="w-full accent-violet-500"
            />
          </label>
        </div>

        <input
          value={previewText}
          onChange={(e) => setPreviewText(e.target.value)}
          className="w-full bg-surface-950 border border-slate-700/80 rounded-xl px-3.5 py-2 text-xs text-slate-200"
          placeholder="输入试听文本..."
        />

        <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
          {voices.map((v) => {
            const selected = config.tts.voice_id === v.id
            return (
              <div
                key={v.id}
                onClick={() => selectVoice(v.id)}
                className={`p-3 rounded-xl border cursor-pointer flex items-center justify-between gap-2 transition-all ${
                  selected
                    ? 'bg-violet-500/15 border-violet-500/60'
                    : 'bg-surface-950/60 border-slate-800 hover:border-slate-700'
                }`}
              >
                <div className="min-w-0">
                  <div className="text-xs font-semibold text-slate-100 flex items-center gap-1.5 truncate">
                    {selected && <Check className="w-3.5 h-3.5 text-violet-400 shrink-0" />}
                    <span className="truncate">{v.name}</span>
                  </div>
                  <div className="text-[11px] text-slate-400 truncate mt-0.5">{v.description}</div>
                </div>
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation()
                    onSpeak(previewText, v.id, config.tts.speed)
                  }}
                  className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-violet-600 text-slate-200 text-[11px] shrink-0 transition-colors"
                >
                  试听
                </button>
              </div>
            )
          })}
        </div>
      </section>

      {/* Section 3: Offline Local Models Manager */}
      <section className="rounded-2xl bg-surface-900/70 border border-slate-800 p-5 space-y-3">
        <h3 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
          <Download className="w-4 h-4 text-emerald-400" />
          离线本地语音模型管理 (Sherpa-ONNX)
        </h3>
        <p className="text-xs text-slate-400">
          下载完成后完全本地离线运行，无需联网或任何语音 API 费用。
        </p>

        <div className="space-y-2.5">
          {models.map((m) => (
            <div
              key={m.id}
              className="p-3.5 rounded-xl bg-surface-950/70 border border-slate-800 flex items-center justify-between gap-4"
            >
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-2">
                  <span className="text-xs font-semibold text-slate-100">{m.name}</span>
                  <span className="text-[10px] px-1.5 py-0.5 rounded bg-slate-800 text-slate-400">
                    ~{m.size_mb} MB
                  </span>
                </div>
                <p className="text-[11px] text-slate-400 mt-0.5">{m.description}</p>
                {m.downloading && (
                  <div className="mt-2 h-1.5 rounded-full bg-slate-800 overflow-hidden">
                    <div
                      className="h-full bg-emerald-400 transition-all"
                      style={{ width: `${Math.round(m.progress * 100)}%` }}
                    />
                  </div>
                )}
                {m.error && <p className="text-[11px] text-rose-400 mt-1">下载失败: {m.error}</p>}
              </div>

              {m.installed ? (
                <span className="px-3 py-1 rounded-lg bg-emerald-500/15 text-emerald-300 border border-emerald-500/30 text-xs shrink-0">
                  已就绪
                </span>
              ) : (
                <button
                  onClick={() => onDownloadModel(m.id)}
                  disabled={m.downloading}
                  className="px-3.5 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-white text-xs font-medium shrink-0"
                >
                  {m.downloading ? `${Math.round(m.progress * 100)}%` : '一键下载'}
                </button>
              )}
            </div>
          ))}
        </div>
      </section>
    </div>
  )
}
