import React, { useRef, useState } from 'react'
import {
  Activity,
  Check,
  CheckCircle2,
  Download,
  FolderInput,
  Loader2,
  Mic,
  Play,
  Plus,
  Trash2,
  Upload,
  Volume2,
  XCircle,
} from 'lucide-react'
import {
  AppConfig,
  AudioDevice,
  MicTestResult,
  ModelArtifactStatus,
  VoiceProfile,
  VoiceStatusSnapshot,
} from '../types'

interface Props {
  config: AppConfig
  voices: VoiceProfile[]
  audioDevices: AudioDevice[]
  audioLevel: number
  models: ModelArtifactStatus[]
  voiceStatus: VoiceStatusSnapshot
  onSaveConfig: (next: AppConfig) => Promise<unknown>
  onSpeak: (text: string, voiceId?: string, speed?: number) => Promise<unknown>
  onTestMic: (durationSec?: number) => Promise<MicTestResult>
  onPlaybackMicTest: () => Promise<unknown>
  onDownloadModel: (modelId: string) => Promise<unknown>
  onImportModelPath: (modelId: string, path: string) => Promise<unknown>
  onImportModelFile: (modelId: string, file: File) => Promise<unknown>
  onDeleteModel: (modelId: string) => Promise<unknown>
}

export const VoicePanel: React.FC<Props> = ({
  config,
  voices,
  audioDevices,
  audioLevel,
  models,
  voiceStatus,
  onSaveConfig,
  onSpeak,
  onTestMic,
  onPlaybackMicTest,
  onDownloadModel,
  onImportModelPath,
  onImportModelFile,
  onDeleteModel,
}) => {
  const [newPhrase, setNewPhrase] = useState('')
  const [previewText, setPreviewText] = useState('你好，我是你的桌面语音主智能体灵犀，后台任务正在稳步推进中。')
  const [saving, setSaving] = useState(false)
  const [testingMic, setTestingMic] = useState(false)
  const [micTestResult, setMicTestResult] = useState<MicTestResult | null>(null)
  const [playingBack, setPlayingBack] = useState(false)
  const [importPaths, setImportPaths] = useState<Record<string, string>>({})
  const [importingId, setImportingId] = useState<string | null>(null)
  const [importFeedback, setImportFeedback] = useState<Record<string, string>>({})
  const fileInputRefs = useRef<Record<string, HTMLInputElement | null>>({})

  const handleRunMicTest = async () => {
    setTestingMic(true)
    setMicTestResult(null)
    try {
      const res = await onTestMic(3)
      setMicTestResult(res)
    } catch (err) {
      setMicTestResult({
        ok: false,
        mic_ok: false,
        peak_level: 0,
        avg_level: 0,
        transcript: '',
        matched_wake_word: '',
        has_playback: false,
        diagnosis: `测试出错：${String(err)}`,
      })
    } finally {
      setTestingMic(false)
    }
  }

  const handlePlayback = async () => {
    setPlayingBack(true)
    try {
      await onPlaybackMicTest()
    } finally {
      setPlayingBack(false)
    }
  }

  const handleImportFile = async (modelId: string, file?: File) => {
    if (!file) return
    setImportingId(modelId)
    setImportFeedback((prev) => ({ ...prev, [modelId]: '正在解压并校验模型文件...' }))
    try {
      await onImportModelFile(modelId, file)
      setImportFeedback((prev) => ({ ...prev, [modelId]: '导入成功并已自动重载语音引擎！' }))
    } catch (err) {
      setImportFeedback((prev) => ({ ...prev, [modelId]: `导入失败: ${String(err)}` }))
    } finally {
      setImportingId(null)
    }
  }

  const handleImportPath = async (modelId: string) => {
    const p = (importPaths[modelId] || '').trim()
    if (!p) return
    setImportingId(modelId)
    setImportFeedback((prev) => ({ ...prev, [modelId]: '正在从本地路径导入模型...' }))
    try {
      await onImportModelPath(modelId, p)
      setImportPaths((prev) => ({ ...prev, [modelId]: '' }))
      setImportFeedback((prev) => ({ ...prev, [modelId]: '导入成功并已自动重载语音引擎！' }))
    } catch (err) {
      setImportFeedback((prev) => ({ ...prev, [modelId]: `导入失败: ${String(err)}` }))
    } finally {
      setImportingId(null)
    }
  }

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

  const updateKeywordParam = async (
    id: string,
    field: 'boosting_score' | 'trigger_threshold',
    value: number
  ) => {
    await onSaveConfig({
      ...config,
      wake: {
        ...config.wake,
        keywords: config.wake.keywords.map((k) => (k.id === id ? { ...k, [field]: value } : k)),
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
      {/* Section 0: Microphone Diagnostics & 3s Voice Recognition Test */}
      <section className="rounded-2xl bg-surface-900/70 border border-slate-800 p-5 space-y-4">
        <div className="flex items-center justify-between gap-3">
          <div>
            <h3 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
              <Activity className="w-4 h-4 text-emerald-400" />
              麦克风与离线语音识别自检
            </h3>
            <p className="text-xs text-slate-400 mt-0.5">
              实时查看麦克风收音电平，或点击下方录制 3 秒验证收音质量、回放人声与离线识别准确度。
            </p>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            {micTestResult?.has_playback && (
              <button
                type="button"
                onClick={handlePlayback}
                disabled={playingBack || testingMic}
                className="px-3 py-1.5 rounded-xl bg-surface-800 hover:bg-surface-700 disabled:opacity-50 text-slate-200 border border-slate-700 text-xs flex items-center gap-1"
              >
                <Play className="w-3.5 h-3.5 text-sky-400" />
                {playingBack ? '回放中...' : '回放录音'}
              </button>
            )}
            <button
              type="button"
              onClick={handleRunMicTest}
              disabled={testingMic}
              className={`px-3.5 py-1.5 rounded-xl text-xs font-medium flex items-center gap-1.5 transition-all ${
                testingMic
                  ? 'bg-rose-500 text-white shadow-[0_0_16px_rgba(244,63,94,0.6)]'
                  : 'bg-emerald-600 hover:bg-emerald-500 text-white'
              }`}
            >
              {testingMic ? (
                <>
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  正在录音 3 秒，请对着麦克风说话...
                </>
              ) : (
                <>
                  <Mic className="w-3.5 h-3.5" />
                  开始 3 秒语音测试
                </>
              )}
            </button>
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4 items-center">
          <label className="text-xs text-slate-300 space-y-1">
            <span>当前麦克风输入设备</span>
            <select
              value={config.wake.mic_device_index ?? ''}
              onChange={(e) => {
                const val = e.target.value === '' ? null : Number(e.target.value)
                onSaveConfig({
                  ...config,
                  wake: { ...config.wake, mic_device_index: val },
                })
              }}
              className="w-full bg-surface-950 border border-slate-700/80 rounded-xl px-3 py-2 text-xs text-slate-100"
            >
              <option value="">系统默认麦克风</option>
              {audioDevices.map((d) => (
                <option key={d.index} value={d.index}>
                  [{d.index}] {d.name}
                </option>
              ))}
            </select>
          </label>

          <div className="space-y-1.5">
            <div className="flex items-center justify-between text-xs">
              <span className="text-slate-300">实时麦克风音量电平</span>
              <span className={voiceStatus.mic_running ? 'text-emerald-400' : 'text-rose-400'}>
                {voiceStatus.mic_running
                  ? `收音中 (${Math.round(audioLevel * 100)}%)`
                  : `未开启: ${voiceStatus.mic_error || '无设备'}`}
              </span>
            </div>
            <div className="h-3 rounded-full bg-surface-950 border border-slate-800 overflow-hidden p-0.5">
              <div
                className={`h-full rounded-full transition-all duration-75 ${
                  audioLevel > 0.65
                    ? 'bg-rose-500'
                    : audioLevel > 0.15
                    ? 'bg-emerald-400'
                    : 'bg-sky-500'
                }`}
                style={{ width: `${Math.min(100, Math.max(2, Math.round(audioLevel * 100)))}%` }}
              />
            </div>
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4 pt-2 border-t border-slate-800/80">
          <div className="space-y-2.5">
            <label className="flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
              <input
                type="checkbox"
                checked={config.wake.auto_gain_control ?? true}
                onChange={(e) =>
                  onSaveConfig({
                    ...config,
                    wake: { ...config.wake, auto_gain_control: e.target.checked },
                  })
                }
                className="accent-sky-500"
              />
              开启远场自动增益 (AGC，解决离麦太远声音小唤醒不了)
            </label>
            <label className="flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
              <input
                type="checkbox"
                checked={config.asr.barge_in_enabled ?? true}
                onChange={(e) =>
                  onSaveConfig({
                    ...config,
                    asr: { ...config.asr, barge_in_enabled: e.target.checked },
                  })
                }
                className="accent-emerald-500"
              />
              通话模式允许开口打断 (Barge-in)
            </label>
            <label className="flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
              <input
                type="checkbox"
                checked={config.tts.sound_effects_enabled ?? true}
                onChange={(e) =>
                  onSaveConfig({
                    ...config,
                    tts: { ...config.tts, sound_effects_enabled: e.target.checked },
                  })
                }
                className="accent-violet-500"
              />
              开启离线提示音效（唤醒“叮咚”、结束收音、退下、任务完成）
            </label>
          </div>

          <div className="space-y-2">
            <label className="block text-xs text-slate-300 space-y-1">
              <span>
                麦克风软件增益 ({(config.wake.mic_gain ?? 1.8).toFixed(1)}x，离得远可调到 2.5x~4.0x)
              </span>
              <input
                type="range"
                min={0.5}
                max={5.0}
                step={0.1}
                value={config.wake.mic_gain ?? 1.8}
                onChange={(e) =>
                  onSaveConfig({
                    ...config,
                    wake: { ...config.wake, mic_gain: parseFloat(e.target.value) },
                  })
                }
                className="w-full accent-sky-500"
              />
            </label>

            <label className="block text-xs text-slate-300 space-y-1">
              <span>
                打断触发阈值 ({(config.asr.barge_in_energy_threshold ?? 0.022).toFixed(3)}，越小越灵敏)
              </span>
              <input
                type="range"
                min={0.01}
                max={0.08}
                step={0.002}
                value={config.asr.barge_in_energy_threshold ?? 0.022}
                onChange={(e) =>
                  onSaveConfig({
                    ...config,
                    asr: { ...config.asr, barge_in_energy_threshold: parseFloat(e.target.value) },
                  })
                }
                className="w-full accent-emerald-500"
              />
            </label>
          </div>
        </div>

        {micTestResult && (
          <div
            className={`p-3.5 rounded-xl border text-xs space-y-1.5 ${
              micTestResult.mic_ok
                ? 'bg-emerald-500/10 border-emerald-500/35 text-emerald-100'
                : 'bg-rose-500/10 border-rose-500/35 text-rose-100'
            }`}
          >
            <div className="flex items-center gap-2 font-semibold">
              {micTestResult.mic_ok ? (
                <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
              ) : (
                <XCircle className="w-4 h-4 text-rose-400 shrink-0" />
              )}
              <span>{micTestResult.diagnosis}</span>
            </div>
            <div className="text-[11px] opacity-85 flex flex-wrap gap-4">
              <span>峰值音量：{Math.round(micTestResult.peak_level * 100)}%</span>
              <span>平均音量：{Math.round(micTestResult.avg_level * 100)}%</span>
              {micTestResult.matched_wake_word && (
                <span className="text-amber-300">命中唤醒词：「{micTestResult.matched_wake_word}」</span>
              )}
            </div>
            {micTestResult.transcript && (
              <div className="mt-1 px-3 py-2 rounded-lg bg-black/30 border border-white/10 text-slate-100">
                离线识别结果：<span className="font-semibold text-sky-300">「{micTestResult.transcript}」</span>
              </div>
            )}
          </div>
        )}
      </section>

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

        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          {config.wake.keywords.map((kw) => (
            <div
              key={kw.id}
              className="p-3.5 rounded-xl bg-surface-950/70 border border-slate-800 space-y-2.5"
            >
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2.5">
                  <input
                    type="checkbox"
                    checked={kw.enabled}
                    onChange={() => toggleKeyword(kw.id)}
                    className="accent-sky-500"
                  />
                  <div className="text-sm font-semibold text-slate-100">{kw.phrase}</div>
                </div>
                <button
                  onClick={() => removeKeyword(kw.id)}
                  className="p-1 text-slate-500 hover:text-rose-400"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </div>

              <div className="grid grid-cols-2 gap-3 pt-1">
                <label className="text-[11px] text-slate-400 space-y-1">
                  <span>增益 ({kw.boosting_score.toFixed(2)}，越大越易唤醒)</span>
                  <input
                    type="range"
                    min={0.5}
                    max={3.5}
                    step={0.1}
                    value={kw.boosting_score}
                    onChange={(e) =>
                      updateKeywordParam(kw.id, 'boosting_score', parseFloat(e.target.value))
                    }
                    className="w-full accent-sky-500"
                  />
                </label>
                <label className="text-[11px] text-slate-400 space-y-1">
                  <span>阈值 ({kw.trigger_threshold.toFixed(2)}，越小越灵敏)</span>
                  <input
                    type="range"
                    min={0.05}
                    max={0.6}
                    step={0.02}
                    value={kw.trigger_threshold}
                    onChange={(e) =>
                      updateKeywordParam(kw.id, 'trigger_threshold', parseFloat(e.target.value))
                    }
                    className="w-full accent-amber-500"
                  />
                </label>
              </div>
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
          离线本地语音模型管理与导入 (Sherpa-ONNX)
        </h3>
        <p className="text-xs text-slate-400">
          支持在线一键下载，或直接导入本地已下载的模型压缩包（.tar.bz2 / .tar.gz / .zip）或已解压文件夹，完全离线运行。
        </p>

        <div className="space-y-3">
          {models.map((m) => (
            <div
              key={m.id}
              className="p-4 rounded-xl bg-surface-950/70 border border-slate-800 space-y-2.5"
            >
              <div className="flex items-center justify-between gap-4">
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <span className="text-xs font-semibold text-slate-100">{m.name}</span>
                    <span className="text-[10px] px-1.5 py-0.5 rounded bg-slate-800 text-slate-400">
                      ~{m.size_mb} MB
                    </span>
                  </div>
                  <p className="text-[11px] text-slate-400 mt-0.5">{m.description}</p>
                  {m.local_path && (
                    <p className="text-[10px] font-mono text-slate-500 mt-0.5 truncate" title={m.local_path}>
                      本地路径: {m.local_path}
                    </p>
                  )}
                  {m.downloading && (
                    <div className="mt-2 h-1.5 rounded-full bg-slate-800 overflow-hidden">
                      <div
                        className="h-full bg-emerald-400 transition-all"
                        style={{ width: `${Math.round(m.progress * 100)}%` }}
                      />
                    </div>
                  )}
                  {m.error && <p className="text-[11px] text-rose-400 mt-1">下载失败: {m.error}</p>}
                  {importFeedback[m.id] && (
                    <p className="text-[11px] text-sky-300 mt-1">{importFeedback[m.id]}</p>
                  )}
                </div>

                <div className="flex items-center gap-2 shrink-0">
                  <input
                    ref={(el) => {
                      fileInputRefs.current[m.id] = el
                    }}
                    type="file"
                    accept=".bz2,.gz,.tgz,.zip,.tar"
                    className="hidden"
                    onChange={(e) => {
                      const f = e.target.files?.[0]
                      e.target.value = ''
                      handleImportFile(m.id, f)
                    }}
                  />
                  <button
                    type="button"
                    onClick={() => fileInputRefs.current[m.id]?.click()}
                    disabled={importingId === m.id || m.downloading}
                    className="px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 disabled:opacity-50 text-slate-200 text-xs flex items-center gap-1"
                  >
                    <Upload className="w-3.5 h-3.5" />
                    导入压缩包
                  </button>

                  {m.installed ? (
                    <>
                      <span className="px-2.5 py-1 rounded-lg bg-emerald-500/15 text-emerald-300 border border-emerald-500/30 text-xs">
                        已就绪
                      </span>
                      <button
                        type="button"
                        onClick={() => onDeleteModel(m.id)}
                        title="删除该模型"
                        className="p-1.5 rounded-lg text-slate-500 hover:text-rose-400 hover:bg-slate-800"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </>
                  ) : (
                    <button
                      onClick={() => onDownloadModel(m.id)}
                      disabled={m.downloading || importingId === m.id}
                      className="px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-white text-xs font-medium"
                    >
                      {m.downloading ? `${Math.round(m.progress * 100)}%` : '在线下载'}
                    </button>
                  )}
                </div>
              </div>

              {/* Local path import bar */}
              <div className="flex items-center gap-2 pt-1">
                <input
                  value={importPaths[m.id] || ''}
                  onChange={(e) =>
                    setImportPaths((prev) => ({ ...prev, [m.id]: e.target.value }))
                  }
                  onKeyDown={(e) => e.key === 'Enter' && handleImportPath(m.id)}
                  placeholder="或粘贴本地模型文件夹 / 压缩包绝对路径，例如 D:\models\vits-icefall-zh-aishell3"
                  className="flex-1 bg-surface-900 border border-slate-800 rounded-lg px-3 py-1.5 text-[11px] text-slate-200 placeholder:text-slate-600 focus:outline-none focus:border-sky-500"
                />
                <button
                  type="button"
                  onClick={() => handleImportPath(m.id)}
                  disabled={importingId === m.id || !(importPaths[m.id] || '').trim()}
                  className="px-2.5 py-1.5 rounded-lg bg-sky-600/20 hover:bg-sky-600/35 disabled:opacity-40 text-sky-300 border border-sky-500/30 text-[11px] flex items-center gap-1 shrink-0"
                >
                  <FolderInput className="w-3.5 h-3.5" />
                  {importingId === m.id ? '导入中...' : '路径导入'}
                </button>
              </div>
            </div>
          ))}
        </div>
      </section>
    </div>
  )
}
