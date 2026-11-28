import React from 'react'
import { Cpu, Maximize2, Mic, Radio, Sparkles, Volume2 } from 'lucide-react'
import { VoiceState } from '../types'

interface Props {
  state: VoiceState
  audioLevel: number
  activeWorkers: number
  lastWakePhrase: string
  onWake: () => void
  onOpenMain: () => void
}

const STATE_META: Record<
  VoiceState,
  { label: string; ring: string; glow: string; bg: string }
> = {
  idle: {
    label: '待机中',
    ring: 'border-slate-500/50',
    glow: 'shadow-[0_0_24px_rgba(56,189,248,0.28)]',
    bg: 'from-slate-800 via-sky-900 to-slate-900',
  },
  listening_wake: {
    label: '唤醒监听',
    ring: 'border-sky-400/70',
    glow: 'shadow-[0_0_28px_rgba(56,189,248,0.55)]',
    bg: 'from-sky-500 via-cyan-600 to-blue-800',
  },
  wake_detected: {
    label: '已唤醒',
    ring: 'border-emerald-400',
    glow: 'shadow-[0_0_36px_rgba(52,211,153,0.85)]',
    bg: 'from-emerald-400 via-teal-500 to-cyan-700',
  },
  recording: {
    label: '正在聆听',
    ring: 'border-rose-400',
    glow: 'shadow-[0_0_38px_rgba(251,113,133,0.85)]',
    bg: 'from-rose-500 via-pink-600 to-fuchsia-800',
  },
  transcribing: {
    label: '离线识别',
    ring: 'border-amber-400',
    glow: 'shadow-[0_0_30px_rgba(251,191,36,0.75)]',
    bg: 'from-amber-400 via-orange-500 to-amber-700',
  },
  thinking: {
    label: '主脑思考',
    ring: 'border-indigo-400',
    glow: 'shadow-[0_0_34px_rgba(129,140,248,0.8)]',
    bg: 'from-indigo-400 via-violet-600 to-purple-800',
  },
  speaking: {
    label: '语音播报',
    ring: 'border-violet-400',
    glow: 'shadow-[0_0_36px_rgba(167,139,250,0.85)]',
    bg: 'from-violet-400 via-purple-600 to-indigo-800',
  },
}

export const FloatingOrb: React.FC<Props> = ({
  state,
  audioLevel,
  activeWorkers,
  lastWakePhrase,
  onWake,
  onOpenMain,
}) => {
  const meta = STATE_META[state] || STATE_META.idle
  const scale = 1 + Math.min(0.22, audioLevel * 0.25)

  return (
    <div className="orb-drag w-full h-full flex flex-col items-center justify-center select-none bg-transparent">
      <div className="relative flex items-center justify-center">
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
          title="单击唤醒语音 / 双击打开主控台"
          className={`orb-no-drag relative w-20 h-20 rounded-full bg-gradient-to-br ${meta.bg} ${meta.glow} border border-white/25 flex flex-col items-center justify-center text-white transition-all duration-200 hover:scale-105 active:scale-95`}
        >
          {state === 'recording' ? (
            <Mic className="w-7 h-7 animate-pulse" />
          ) : state === 'speaking' ? (
            <Volume2 className="w-7 h-7 animate-pulse" />
          ) : state === 'thinking' ? (
            <Sparkles className="w-7 h-7 animate-spin" />
          ) : (
            <Radio className="w-7 h-7" />
          )}
          <span className="text-[10px] font-medium mt-0.5 tracking-wide opacity-90">
            {meta.label}
          </span>
        </button>

        {/* Active background workers badge */}
        {activeWorkers > 0 && (
          <div
            title={`${activeWorkers} 个工作智能体正在后台运行`}
            className="orb-no-drag absolute -top-1 -right-1 flex items-center gap-0.5 px-1.5 py-0.5 rounded-full bg-amber-500 text-slate-950 text-[10px] font-bold shadow-lg"
          >
            <Cpu className="w-3 h-3 animate-spin" />
            <span>{activeWorkers}</span>
          </div>
        )}

        {/* Open main dashboard button */}
        <button
          type="button"
          onClick={onOpenMain}
          title="打开主控台"
          className="orb-no-drag absolute -bottom-1 -right-1 w-6 h-6 rounded-full bg-slate-900/90 border border-slate-600/80 text-slate-200 hover:bg-sky-600 hover:text-white flex items-center justify-center shadow-md transition-colors"
        >
          <Maximize2 className="w-3 h-3" />
        </button>
      </div>

      {lastWakePhrase && state === 'recording' && (
        <div className="mt-1 px-2 py-0.5 rounded-full bg-slate-950/85 border border-emerald-500/40 text-[10px] text-emerald-300 truncate max-w-[140px]">
          唤醒: {lastWakePhrase}
        </div>
      )}
    </div>
  )
}
