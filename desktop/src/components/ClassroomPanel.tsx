import React, { useMemo, useState } from 'react'
import {
  BookOpen,
  Check,
  Mic,
  Play,
  Send,
  ShieldAlert,
  Sparkles,
  Volume2,
  X,
} from 'lucide-react'
import { ChatMessage, VoiceStatusSnapshot, WorkerTask } from '../types'

interface Props {
  voiceStatus: VoiceStatusSnapshot
  tasks: WorkerTask[]
  messages: ChatMessage[]
  totalTokens: number
  defaultWorkspace: string
  onWake: () => Promise<unknown>
  onCreateTask: (title: string, instruction: string, adapter?: string, workspace?: string) => Promise<unknown>
  onApproveTask: (taskId: string) => Promise<unknown>
  onRejectTask: (taskId: string) => Promise<unknown>
  onJumpToTab: (tab: 'chat' | 'workers' | 'artifacts') => void
}

interface StudentSeat {
  id: string
  name: string
  roleLabel: string
  adapter: string
  matchAdapters: string[]
  leftPct: number
  topPct: number
  accentColor: string
  spriteFilter: string
}

const STUDENT_SEATS: StudentSeat[] = [
  {
    id: 'seat-claude',
    name: '小克',
    roleLabel: 'Claude Code',
    adapter: 'claude_code',
    matchAdapters: ['claude_code'],
    leftPct: 37.5,
    topPct: 61.5,
    accentColor: 'text-sky-300 border-sky-400/50 bg-sky-500/20',
    spriteFilter: 'drop-shadow(0 8px 10px rgba(0,0,0,0.45))',
  },
  {
    id: 'seat-codex',
    name: '小科',
    roleLabel: 'Codex CLI',
    adapter: 'codex_cli',
    matchAdapters: ['codex_cli'],
    leftPct: 48.5,
    topPct: 69.5,
    accentColor: 'text-emerald-300 border-emerald-400/50 bg-emerald-500/20',
    spriteFilter: 'drop-shadow(0 8px 10px rgba(0,0,0,0.45))',
  },
  {
    id: 'seat-gemini',
    name: '小杰',
    roleLabel: 'Gemini / 其他',
    adapter: 'gemini_cli',
    matchAdapters: ['gemini_cli', 'custom_cli', 'http_agent'],
    leftPct: 60.0,
    topPct: 77.5,
    accentColor: 'text-violet-300 border-violet-400/50 bg-violet-500/20',
    spriteFilter: 'drop-shadow(0 8px 10px rgba(0,0,0,0.45))',
  },
]

type DemoSeatState = 'auto' | 'working' | 'sleeping'

export const ClassroomPanel: React.FC<Props> = ({
  voiceStatus,
  tasks,
  messages,
  totalTokens,
  defaultWorkspace,
  onWake,
  onCreateTask,
  onApproveTask,
  onRejectTask,
  onJumpToTab,
}) => {
  const [selectedSeatId, setSelectedSeatId] = useState<string>('seat-claude')
  const [homeworkInput, setHomeworkInput] = useState('')
  const [assigning, setAssigning] = useState(false)
  const [demoMode, setDemoMode] = useState(false)
  const [demoStates, setDemoStates] = useState<Record<string, DemoSeatState>>({
    'seat-claude': 'working',
    'seat-codex': 'sleeping',
    'seat-gemini': 'working',
  })

  const seatData = useMemo(() => {
    return STUDENT_SEATS.map((seat) => {
      const activeTask =
        tasks.find(
          (t) =>
            seat.matchAdapters.includes(t.adapter) &&
            (t.status === 'running' || t.status === 'queued' || t.status === 'waiting_approval')
        ) || null
      const latestTask =
        activeTask || tasks.find((t) => seat.matchAdapters.includes(t.adapter)) || null

      let visualState: 'working' | 'sleeping' | 'approval' = 'sleeping'
      if (demoMode) {
        visualState = demoStates[seat.id] === 'working' ? 'working' : 'sleeping'
      } else if (activeTask) {
        visualState = activeTask.status === 'waiting_approval' ? 'approval' : 'working'
      }

      return { seat, activeTask, latestTask, visualState }
    })
  }, [tasks, demoMode, demoStates])

  const selectedEntry = seatData.find((d) => d.seat.id === selectedSeatId) || seatData[0]
  const workingCount = seatData.filter((d) => d.visualState === 'working' || d.visualState === 'approval').length
  const sleepingCount = 3 - workingCount

  const teacherActive =
    voiceStatus.state === 'recording' ||
    voiceStatus.state === 'speaking' ||
    voiceStatus.state === 'thinking' ||
    voiceStatus.state === 'wake_detected'

  const latestAssistantMsg = [...messages].reverse().find((m) => m.role === 'assistant')?.content || ''
  const teacherBubble =
    voiceStatus.state === 'recording' || voiceStatus.state === 'wake_detected'
      ? '我在听，请讲！'
      : voiceStatus.state === 'thinking'
      ? '正在梳理思路与方案...'
      : voiceStatus.state === 'speaking'
      ? latestAssistantMsg.slice(0, 26) + (latestAssistantMsg.length > 26 ? '...' : '')
      : workingCount > 0
      ? `有 ${workingCount} 位同学在认真写作业`
      : '同学们都在午休，有事叫我~'

  const handleAssignHomework = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!homeworkInput.trim() || assigning) return
    setAssigning(true)
    try {
      setDemoMode(false)
      await onCreateTask(
        homeworkInput.trim().slice(0, 24),
        homeworkInput.trim(),
        selectedEntry.seat.adapter,
        defaultWorkspace || undefined
      )
      setHomeworkInput('')
    } finally {
      setAssigning(false)
    }
  }

  const toggleDemoSeat = (seatId: string) => {
    setDemoStates((prev) => ({
      ...prev,
      [seatId]: prev[seatId] === 'working' ? 'sleeping' : 'working',
    }))
  }

  return (
    <div className="h-full flex flex-col overflow-hidden bg-surface-950">
      {/* Top Bar */}
      <div className="px-5 py-3 border-b border-slate-800/80 bg-surface-900/70 flex items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <h2 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
            <BookOpen className="w-4 h-4 text-amber-400" />
            3D 像素教室 · 多智能体实时状态
          </h2>
          <span className="text-[11px] px-2.5 py-0.5 rounded-full bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
            写作业中: {workingCount}
          </span>
          <span className="text-[11px] px-2.5 py-0.5 rounded-full bg-slate-800 text-slate-300 border border-slate-700">
            睡觉摸鱼: {sleepingCount}
          </span>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setDemoMode((v) => !v)}
            className={`px-3 py-1.5 rounded-lg text-xs font-medium border flex items-center gap-1.5 transition-colors ${
              demoMode
                ? 'bg-amber-500/20 border-amber-400/60 text-amber-200'
                : 'bg-surface-800 hover:bg-surface-700 border-slate-700 text-slate-300'
            }`}
          >
            <Sparkles className="w-3.5 h-3.5" />
            {demoMode ? '退出演示（切回实时）' : '演示动效'}
          </button>
          <button
            type="button"
            onClick={() => onWake()}
            className="px-3 py-1.5 rounded-lg bg-sky-600 hover:bg-sky-500 text-white text-xs font-medium flex items-center gap-1.5"
          >
            <Mic className="w-3.5 h-3.5" />
            唤醒灵犀老师
          </button>
        </div>
      </div>

      {/* Main 3D Pixel Classroom Stage */}
      <div className="flex-1 flex items-center justify-center p-4 overflow-hidden bg-gradient-to-b from-[#1a1512] via-[#121016] to-[#0b0e14]">
        <div
          className="relative w-full max-w-[1080px] aspect-video rounded-2xl overflow-hidden border border-amber-900/40 shadow-[0_24px_60px_rgba(0,0,0,0.65)] select-none"
          style={{ imageRendering: 'auto' }}
        >
          {/* Isometric 3D Voxel Classroom Background */}
          <img
            src="./classroom/classroom-bg.jpg"
            alt="3D Pixel Classroom"
            className="w-full h-full object-cover pointer-events-none"
            draggable={false}
          />

          {/* Chalkboard Live Overlay (subtle chalk text aligned to right side of green board) */}
          <div
            className="absolute pointer-events-none flex flex-col justify-center px-2 py-1 text-emerald-100/85 font-mono"
            style={{
              left: '69.5%',
              top: '29%',
              width: '14.5%',
              height: '18%',
              transform: 'skewY(21deg) rotate(-1deg)',
            }}
          >
            <div className="text-[10px] font-bold tracking-wider text-amber-200/90 drop-shadow">
              灵犀课堂
            </div>
            <div className="text-[8.5px] mt-0.5 opacity-90">
              写作业 {workingCount}/3 · 午休 {sleepingCount}/3
            </div>
            <div className="text-[8.5px] opacity-80">
              Token: {totalTokens.toLocaleString()}
            </div>
          </div>

          {/* TEACHER (Top-level Orchestrator · 灵犀) at the podium */}
          <div
            onClick={() => onJumpToTab('chat')}
            title="点击灵犀老师进入主脑对话"
            className="absolute cursor-pointer group z-20"
            style={{
              left: '63.5%',
              top: '44%',
              width: '11.8%',
              transform: 'translate(-50%, -50%)',
            }}
          >
            {/* Teacher Speech Bubble */}
            <div className="absolute -top-11 left-1/2 -translate-x-1/2 whitespace-nowrap px-2.5 py-1 rounded-xl bg-slate-950/90 border border-sky-400/60 text-[11px] text-sky-100 shadow-lg flex items-center gap-1.5 backdrop-blur-sm">
              {voiceStatus.state === 'speaking' ? (
                <Volume2 className="w-3 h-3 text-violet-400 animate-pulse shrink-0" />
              ) : (
                <Sparkles className="w-3 h-3 text-sky-400 shrink-0" />
              )}
              <span>{teacherBubble}</span>
            </div>

            {/* Active aura when listening/speaking/thinking */}
            {teacherActive && (
              <div className="absolute inset-0 rounded-full bg-sky-400/25 blur-xl animate-pulse pointer-events-none" />
            )}

            <div className={teacherActive ? 'anim-teacher-active' : 'anim-teacher-idle'}>
              <img
                src="./classroom/teacher.png"
                alt="灵犀老师"
                className="w-full h-auto object-contain transition-transform group-hover:scale-105"
                style={{
                  transform: 'scaleX(-1)',
                  filter: 'drop-shadow(0 10px 12px rgba(0,0,0,0.45))',
                }}
                draggable={false}
              />
            </div>

            {/* Nameplate */}
            <div className="mt-0.5 text-center">
              <span className="inline-block px-2 py-0.5 rounded-full bg-sky-600/90 text-white text-[10px] font-bold shadow">
                灵犀老师 · 主脑
              </span>
            </div>
          </div>

          {/* 3 STUDENTS (Worker Agents) */}
          {seatData.map(({ seat, activeTask, visualState }, idx) => {
            const isWorking = visualState === 'working' || visualState === 'approval'
            const isSelected = seat.id === selectedSeatId

            return (
              <div
                key={seat.id}
                onClick={() => {
                  setSelectedSeatId(seat.id)
                  if (demoMode) toggleDemoSeat(seat.id)
                }}
                title={
                  demoMode
                    ? `点击切换 ${seat.name} 的写作业/睡觉状态`
                    : `点击选中 ${seat.name} (${seat.roleLabel})`
                }
                className="absolute cursor-pointer group"
                style={{
                  left: `${seat.leftPct}%`,
                  top: `${seat.topPct}%`,
                  width: '13.4%',
                  transform: 'translate(-50%, -50%)',
                  zIndex: 25 + idx,
                }}
              >
                {/* Floating Zzz Animation when Sleeping */}
                {!isWorking && (
                  <div className="absolute -top-6 right-2 pointer-events-none font-mono font-extrabold text-sky-200 drop-shadow-[0_2px_4px_rgba(0,0,0,0.8)]">
                    <span className="anim-zzz-1 absolute text-sm">Z</span>
                    <span className="anim-zzz-2 absolute text-xs left-3 -top-2 text-indigo-200">z</span>
                    <span className="anim-zzz-3 absolute text-[10px] left-5 -top-4 text-sky-100">z</span>
                  </div>
                )}

                {/* Floating Code Sparks when Working */}
                {visualState === 'working' && (
                  <div className="absolute -top-5 right-3 pointer-events-none font-mono font-bold text-amber-300 drop-shadow-[0_2px_6px_rgba(251,191,36,0.9)]">
                    <span className="anim-spark-1 absolute text-xs">✦</span>
                    <span className="anim-spark-2 absolute text-[10px] left-4 -top-1 text-sky-300">&lt;/&gt;</span>
                  </div>
                )}

                {/* Status / Task Bubble above student */}
                {visualState === 'approval' && activeTask ? (
                  <div
                    onClick={(e) => e.stopPropagation()}
                    className="absolute -top-16 left-1/2 -translate-x-1/2 whitespace-nowrap px-2.5 py-1.5 rounded-xl bg-amber-950/95 border border-amber-400 text-[10px] text-amber-100 shadow-xl flex items-center gap-1.5 z-40"
                  >
                    <ShieldAlert className="w-3.5 h-3.5 text-amber-400 animate-bounce shrink-0" />
                    <span>老师！高危操作请审批</span>
                    <button
                      type="button"
                      onClick={() => onApproveTask(activeTask.id)}
                      className="p-0.5 rounded bg-emerald-600 hover:bg-emerald-500 text-white"
                      title="批准"
                    >
                      <Check className="w-3 h-3" />
                    </button>
                    <button
                      type="button"
                      onClick={() => onRejectTask(activeTask.id)}
                      className="p-0.5 rounded bg-rose-600 hover:bg-rose-500 text-white"
                      title="拒绝"
                    >
                      <X className="w-3 h-3" />
                    </button>
                  </div>
                ) : isWorking ? (
                  <div className="absolute -top-9 left-1/2 -translate-x-1/2 max-w-[170px] truncate px-2 py-0.5 rounded-lg bg-emerald-950/90 border border-emerald-400/60 text-[10px] text-emerald-200 shadow-lg">
                    ✍️ {activeTask ? activeTask.title : '认真写作业中...'}
                  </div>
                ) : (
                  <div className="absolute -top-7 left-1/2 -translate-x-1/2 whitespace-nowrap px-2 py-0.5 rounded-lg bg-slate-950/75 border border-slate-700/70 text-[10px] text-slate-300 opacity-80 group-hover:opacity-100">
                    💤 呼呼大睡中
                  </div>
                )}

                {/* Selection ring underneath desk */}
                {isSelected && (
                  <div className="absolute inset-x-2 bottom-0 h-5 rounded-full bg-sky-400/35 blur-md pointer-events-none" />
                )}

                {/* Warm desk glow when working */}
                {isWorking && (
                  <div className="absolute inset-2 rounded-full bg-amber-300/20 blur-lg pointer-events-none" />
                )}

                {/* 3D Voxel Student Sprite */}
                <div className={isWorking ? 'anim-student-work' : 'anim-student-sleep'}>
                  <img
                    src={isWorking ? './classroom/student-working.png' : './classroom/student-sleeping.png'}
                    alt={`${seat.name} - ${isWorking ? '写作业' : '睡觉'}`}
                    className="w-full h-auto object-contain transition-transform group-hover:scale-105"
                    style={{ filter: seat.spriteFilter }}
                    draggable={false}
                  />
                </div>

                {/* Student Nameplate */}
                <div className="-mt-1 text-center">
                  <span
                    className={`inline-block px-2 py-0.5 rounded-full text-[10px] font-semibold border backdrop-blur-sm shadow ${
                      isSelected
                        ? 'bg-sky-600 text-white border-sky-300'
                        : 'bg-slate-950/85 text-slate-200 border-slate-700'
                    }`}
                  >
                    {seat.name} · {seat.roleLabel}
                  </span>
                </div>
              </div>
            )
          })}
        </div>
      </div>

      {/* Bottom Interactive Homework Assignment Bar */}
      <div className="px-5 py-3 border-t border-slate-800/80 bg-surface-900/80 flex flex-wrap items-center gap-3">
        <div className="flex items-center gap-2 shrink-0">
          {seatData.map(({ seat, visualState }) => (
            <button
              key={seat.id}
              type="button"
              onClick={() => setSelectedSeatId(seat.id)}
              className={`px-2.5 py-1.5 rounded-lg text-xs border flex items-center gap-1.5 transition-colors ${
                selectedSeatId === seat.id
                  ? 'bg-sky-500/20 border-sky-400/60 text-sky-100'
                  : 'bg-surface-950 border-slate-800 text-slate-400 hover:text-slate-200'
              }`}
            >
              <span>{visualState === 'sleeping' ? '💤' : '✍️'}</span>
              <span>{seat.name}</span>
              <span className="text-[10px] opacity-70">({seat.roleLabel})</span>
            </button>
          ))}
        </div>

        <form onSubmit={handleAssignHomework} className="flex-1 flex items-center gap-2 min-w-[260px]">
          <input
            value={homeworkInput}
            onChange={(e) => setHomeworkInput(e.target.value)}
            placeholder={`给「${selectedEntry.seat.name} (${selectedEntry.seat.roleLabel})」布置作业，派发后他会立刻醒来写作业...`}
            className="flex-1 bg-surface-950 border border-slate-700/80 rounded-xl px-3.5 py-2 text-xs text-slate-100 focus:outline-none focus:border-sky-500"
          />
          <button
            type="submit"
            disabled={assigning || !homeworkInput.trim()}
            className="px-3.5 py-2 rounded-xl bg-amber-500 hover:bg-amber-400 disabled:opacity-40 text-slate-950 font-semibold text-xs flex items-center gap-1.5 shrink-0"
          >
            {assigning ? <Play className="w-3.5 h-3.5 animate-pulse" /> : <Send className="w-3.5 h-3.5" />}
            布置作业
          </button>
        </form>

        <button
          type="button"
          onClick={() => onJumpToTab('workers')}
          className="px-3 py-2 rounded-xl bg-surface-800 hover:bg-surface-700 text-slate-200 border border-slate-700 text-xs shrink-0"
        >
          查看日志
        </button>
      </div>
    </div>
  )
}
