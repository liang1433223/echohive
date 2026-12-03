import React, { useEffect, useState } from 'react'
import { Cpu, Maximize2, Mic, Moon, PhoneCall, Radio, Sparkles, Volume2 } from 'lucide-react'
import { VoiceState, WorkerTask } from '../types'

interface Props {
  state: VoiceState
  callMode: boolean
  audioLevel: number
  activeWorkers: number
  runningTasks: WorkerTask[]
  lastWakePhrase: string
  lastTranscript: string
  liveReply: string
  captionTimestamp: number
  onWake: () => void
  onDismiss: () => void
  onOpenMain: () => void
}

const STATE_META: Record<
  VoiceState,
  { label: string; ring: string; glow: string; bg: string; dot: string }
> = {
  idle: {
    label: '待机中',
    ring: 'border-slate-500/50',
    glow: 'shadow-[0_0_24px_rgba(56,189,248,0.28)]',
    bg: 'from-slate-800 via-sky-900 to-slate-900',
    dot: 'bg-slate-400',
  },
  listening_wake: {
    label: '待机唤醒',
    ring: 'border-sky-400/70',
    glow: 'shadow-[0_0_28px_rgba(56,189,248,0.55)]',
    bg: 'from-sky-500 via-cyan-600 to-blue-800',
    dot: 'bg-sky-400',
  },
  wake_detected: {
    label: '已唤醒',
    ring: 'border-emerald-400',
    glow: 'shadow-[0_0_36px_rgba(52,211,153,0.85)]',
    bg: 'from-emerald-400 via-teal-500 to-cyan-700',
    dot: 'bg-emerald-400',
  },
  recording: {
    label: '正在聆听',
    ring: 'border-rose-400',
    glow: 'shadow-[0_0_38px_rgba(251,113,133,0.85)]',
    bg: 'from-rose-500 via-pink-600 to-fuchsia-800',
    dot: 'bg-rose-400 animate-pulse',
  },
  transcribing: {
    label: '离线识别',
    ring: 'border-amber-400',
    glow: 'shadow-[0_0_30px_rgba(251,191,36,0.75)]',
    bg: 'from-amber-400 via-orange-500 to-amber-700',
    dot: 'bg-amber-400 animate-pulse',
  },
  thinking: {
    label: '主脑思考',
    ring: 'border-indigo-400',
    glow: 'shadow-[0_0_34px_rgba(129,140,248,0.8)]',
    bg: 'from-indigo-400 via-violet-600 to-purple-800',
    dot: 'bg-indigo-400 animate-pulse',
  },
  speaking: {
    label: '语音播报',
    ring: 'border-violet-400',
    glow: 'shadow-[0_0_36px_rgba(167,139,250,0.85)]',
    bg: 'from-violet-400 via-purple-600 to-indigo-800',
    dot: 'bg-violet-400 animate-pulse',
  },
}

const ADAPTER_SHORT: Record<string, string> = {
  claude_code: 'Claude Code',
  codex_cli: 'Codex',
  gemini_cli: 'Gemini',
  custom_cli: 'CLI',
  http_agent: 'HTTP',
}

export const FloatingOrb: React.FC<Props> = ({
  state,
  callMode,
  audioLevel,
  activeWorkers,
  runningTasks,
  lastWakePhrase,
  lastTranscript,
  liveReply,
  captionTimestamp,
  onWake,
  onDismiss,
  onOpenMain,
}) => {
  const meta = STATE_META[state] || STATE_META.idle
  const scale = 1 + Math.min(0.22, audioLevel * 0.25)
  const isActiveVoice =
    callMode ||
    state === 'wake_detected' ||
    state === 'recording' ||
    state === 'transcribing' ||
    state === 'thinking' ||
    state === 'speaking'

  const [recentCaption, setRecentCaption] = useState(false)

  useEffect(() => {
    if (!captionTimestamp) return
    setRecentCaption(true)
    const timer = setTimeout(() => setRecentCaption(false), 6500)
    return () => clearTimeout(timer)
  }, [captionTimestamp, liveReply, lastTranscript])

  const enterInteractive = () => window.echohive?.setOrbMouseIgnore?.(false)
  const leaveInteractive = () => window.echohive?.setOrbMouseIgnore?.(true)

  const showCaptionBubble = isActiveVoice || (recentCaption && Boolean(lastTranscript || liveReply))
  const primaryTask = runningTasks[0]

  return (
    <div className="w-full h-full flex flex-col items-end justify-end p-3 gap-2 select-none bg-transparent">
      {/* Live Caption Bubble */}
      {showCaptionBubble && (
        <div
          onMouseEnter={enterInteractive}
          onMouseLeave={leaveInteractive}
          className="orb-no-drag w-[308px] rounded-2xl bg-slate-950/90 backdrop-blur-md border border-slate-700/80 shadow-[0_10px_30px_rgba(0,0,0,0.55)] px-3 py-2 text-xs text-slate-100 transition-all duration-200"
        >
          <div className="flex items-center justify-between gap-2 mb-1">
            <div className="flex items-center gap-1.5 min-w-0">
              <span className={`w-2 h-2 rounded-full shrink-0 ${meta.dot}`} />
              <span className="text-[11px] font-semibold text-sky-300 truncate">
                {callMode ? `语音通话 · ${meta.label}` : meta.label}
                {state === 'recording' && lastWakePhrase ? ` (${lastWakePhrase})` : ''}
              </span>
            </div>
            {isActiveVoice && (
              <button
                type="button"
                onClick={onDismiss}
                title="退下休眠（立即回到待机）"
                className="px-1.5 py-0.5 rounded-md bg-slate-800 hover:bg-rose-600/80 text-slate-300 hover:text-white text-[10px] flex items-center gap-1 shrink-0 transition-colors"
              >
                <Moon className="w-2.5 h-2.5" />
                退下
              </button>
            )}
          </div>

          {lastTranscript && (
            <div className="text-[11px] text-slate-300 truncate">
              <span className="text-slate-500 mr-1">你:</span>
              {lastTranscript}
            </div>
          )}

          {liveReply ? (
            <div className="text-[11px] text-emerald-200 line-clamp-2 mt-0.5 leading-relaxed">
              <span className="text-emerald-400 mr-1">灵犀:</span>
              {liveReply}
            </div>
          ) : state === 'recording' ? (
            <div className="text-[11px] text-rose-300/90 mt-0.5">
              请说话… 说“退下吧”可随时回到待机
            </div>
          ) : null}
        </div>
      )}

      {/* Bottom row: Mini Worker Progress Card + Core Floating Orb */}
      <div className="flex items-end gap-2.5">
        {primaryTask && (
          <button
            type="button"
            onClick={onOpenMain}
            onMouseEnter={enterInteractive}
            onMouseLeave={leaveInteractive}
            title="点击打开主控台查看后台作业详情"
            className="orb-no-drag w-[206px] text-left rounded-xl bg-slate-950/90 backdrop-blur-md border border-amber-500/40 hover:border-amber-400/80 shadow-[0_8px_24px_rgba(0,0,0,0.5)] px-2.5 py-2 transition-colors"
          >
            <div className="flex items-center justify-between gap-1.5">
              <span className="flex items-center gap-1 text-[10px] font-semibold text-amber-300 truncate">
                <Cpu className="w-3 h-3 animate-spin shrink-0" />
                {ADAPTER_SHORT[primaryTask.adapter] || primaryTask.adapter}
              </span>
              {runningTasks.length > 1 && (
                <span className="text-[9px] px-1.5 py-0.2 rounded-full bg-amber-500/20 text-amber-300 font-semibold shrink-0">
                  +{runningTasks.length - 1}
                </span>
              )}
            </div>
            <div className="text-[11px] text-slate-100 font-medium truncate mt-0.5">
              {primaryTask.title}
            </div>
            <div className="text-[10px] text-slate-400 truncate mt-0.5">
              {primaryTask.progress_summary || '正在后台执行中...'}
            </div>
            <div className="w-full h-1 rounded-full bg-slate-800 overflow-hidden mt-1.5">
              <div className="h-full w-2/3 rounded-full bg-gradient-to-r from-amber-400 via-sky-400 to-emerald-400 animate-pulse" />
            </div>
          </button>
        )}

        {/* Core Orb Cluster */}
        <div
          onMouseEnter={enterInteractive}
          onMouseLeave={leaveInteractive}
          className="orb-drag relative flex items-center justify-center p-2"
        >
          {/* Outer reactive pulse ring */}
          <div
            className={`absolute w-24 h-24 rounded-full border-2 ${meta.ring} transition-transform duration-100 pointer-events-none opacity-60`}
            style={{ transform: `scale(${scale})` }}
          />

          {/* Core Orb */}
          <button
            type="button"
            onClick={onWake}
            onDoubleClick={onOpenMain}
            title="单击唤醒语音 / 双击打开主控台（拖动外圈移动位置）"
            className={`orb-no-drag relative w-20 h-20 rounded-full bg-gradient-to-br ${meta.bg} ${meta.glow} border border-white/25 flex flex-col items-center justify-center text-white transition-all duration-200 hover:scale-105 active:scale-95`}
          >
            {callMode ? (
              <PhoneCall className="w-7 h-7 animate-pulse" />
            ) : state === 'recording' ? (
              <Mic className="w-7 h-7 animate-pulse" />
            ) : state === 'speaking' ? (
              <Volume2 className="w-7 h-7 animate-pulse" />
            ) : state === 'thinking' ? (
              <Sparkles className="w-7 h-7 animate-spin" />
            ) : (
              <Radio className="w-7 h-7" />
            )}
            <span className="text-[10px] font-medium mt-0.5 tracking-wide opacity-95">
              {callMode ? '通话中' : meta.label}
            </span>
          </button>

          {/* Active background workers badge */}
          {activeWorkers > 0 && (
            <div
              title={`${activeWorkers} 个工作智能体正在后台运行`}
              className="orb-no-drag absolute top-1 right-1 flex items-center gap-0.5 px-1.5 py-0.5 rounded-full bg-amber-500 text-slate-950 text-[10px] font-bold shadow-lg"
            >
              <Cpu className="w-3 h-3 animate-spin" />
              <span>{activeWorkers}</span>
            </div>
          )}

          {/* Quick Dismiss / Standby button when active */}
          {isActiveVoice && (
            <button
              type="button"
              onClick={onDismiss}
              title="退下休眠（回到待机状态）"
              className="orb-no-drag absolute bottom-1 left-1 w-6 h-6 rounded-full bg-slate-900/95 border border-rose-500/60 text-rose-300 hover:bg-rose-600 hover:text-white flex items-center justify-center shadow-md transition-colors"
            >
              <Moon className="w-3 h-3" />
            </button>
          )}

          {/* Open main dashboard button */}
          <button
            type="button"
            onClick={onOpenMain}
            title="打开主控台"
            className="orb-no-drag absolute bottom-1 right-1 w-6 h-6 rounded-full bg-slate-900/95 border border-slate-600/80 text-slate-200 hover:bg-sky-600 hover:text-white flex items-center justify-center shadow-md transition-colors"
          >
            <Maximize2 className="w-3 h-3" />
          </button>
        </div>
      </div>
    </div>
  )
}
