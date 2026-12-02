import React, { useEffect, useRef, useState } from 'react'
import {
  Bot,
  Cpu,
  MessageSquare,
  Mic,
  MicOff,
  Phone,
  PhoneOff,
  Plus,
  Radio,
  Send,
  Square,
  Trash2,
  User,
  Volume2,
} from 'lucide-react'
import { ChatMessage, ConversationSession, VoiceStatusSnapshot } from '../types'

interface Props {
  conversations: ConversationSession[]
  activeConversationId: string
  messages: ChatMessage[]
  streamingReply: string
  voiceStatus: VoiceStatusSnapshot
  audioLevel: number
  sending: boolean
  activeWorkers: number
  onSelectConversation: (id: string) => Promise<void>
  onCreateConversation: () => Promise<unknown>
  onDeleteConversation: (id: string) => Promise<void>
  onSend: (text: string, speakReply?: boolean) => Promise<void>
  onClear: () => Promise<void>
  onWake: () => Promise<unknown>
  onStartCall: () => Promise<unknown>
  onStopCall: () => Promise<unknown>
  onStartPtt: () => Promise<unknown>
  onStopPtt: () => Promise<unknown>
  onSpeak: (text: string) => Promise<unknown>
  onStopSpeak: () => Promise<unknown>
}

const QUICK_PROMPTS = [
  '查看当前后台任务进度',
  '让 Claude Code 帮我分析当前工作区代码结构',
  '记住 我平时开发优先使用 Python 3.12 和 TypeScript',
]

export const ChatPanel: React.FC<Props> = ({
  conversations,
  activeConversationId,
  messages,
  streamingReply,
  voiceStatus,
  audioLevel,
  sending,
  activeWorkers,
  onSelectConversation,
  onCreateConversation,
  onDeleteConversation,
  onSend,
  onClear,
  onWake,
  onStartCall,
  onStopCall,
  onStartPtt,
  onStopPtt,
  onSpeak,
  onStopSpeak,
}) => {
  const [input, setInput] = useState('')
  const [speakNext, setSpeakNext] = useState(true)
  const [holdingPtt, setHoldingPtt] = useState(false)
  const bottomRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages.length, streamingReply, activeConversationId])

  const handleSubmit = async (e?: React.FormEvent) => {
    e?.preventDefault()
    const text = input.trim()
    if (!text || sending) return
    setInput('')
    await onSend(text, speakNext)
  }

  return (
    <div className="flex h-full overflow-hidden">
      {/* Left Conversation Sessions List */}
      <div className="w-56 border-r border-slate-800/80 bg-surface-900/40 flex flex-col overflow-hidden shrink-0">
        <div className="p-3 border-b border-slate-800/80">
          <button
            type="button"
            onClick={() => onCreateConversation()}
            className="w-full py-2 px-3 rounded-xl bg-sky-600/20 hover:bg-sky-600/35 text-sky-200 border border-sky-500/35 text-xs font-medium flex items-center justify-center gap-1.5 transition-colors"
          >
            <Plus className="w-3.5 h-3.5" />
            新建对话
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-2 space-y-1">
          {conversations.map((c) => {
            const active = c.id === activeConversationId
            return (
              <div
                key={c.id}
                onClick={() => onSelectConversation(c.id)}
                className={`group px-2.5 py-2 rounded-xl border cursor-pointer transition-all flex items-start justify-between gap-1.5 ${
                  active
                    ? 'bg-surface-800 border-sky-500/50 text-slate-100'
                    : 'bg-transparent border-transparent hover:bg-surface-800/50 text-slate-300'
                }`}
              >
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-1.5">
                    <MessageSquare className="w-3 h-3 text-sky-400 shrink-0" />
                    <span className="text-xs font-medium truncate">{c.title}</span>
                  </div>
                  <div className="text-[10px] text-slate-500 truncate mt-0.5">
                    {c.last_preview || `${c.message_count} 条消息`}
                  </div>
                </div>
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation()
                    onDeleteConversation(c.id)
                  }}
                  title="删除对话"
                  className="opacity-0 group-hover:opacity-100 p-1 text-slate-500 hover:text-rose-400 transition-opacity shrink-0"
                >
                  <Trash2 className="w-3 h-3" />
                </button>
              </div>
            )
          })}
        </div>
      </div>

      {/* Right Active Chat Column */}
      <div className="flex-1 flex flex-col h-full overflow-hidden">
      {/* Top Status Banner */}
      <div className="flex items-center justify-between px-5 py-3 border-b border-slate-800/80 bg-surface-900/60">
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-2 text-sm font-medium text-slate-100">
            <Bot className="w-4 h-4 text-sky-400" />
            <span>上层对话主智能体 · 灵犀</span>
          </div>
          <span className="text-xs px-2 py-0.5 rounded-full bg-slate-800 text-slate-300 border border-slate-700/70">
            语音状态: {voiceStatus.state}
          </span>
          {activeWorkers > 0 && (
            <span className="text-xs px-2 py-0.5 rounded-full bg-amber-500/15 text-amber-300 border border-amber-500/30 flex items-center gap-1">
              <Cpu className="w-3 h-3 animate-spin" />
              {activeWorkers} 个下层智能体后台运行中（对话不打断）
            </span>
          )}
        </div>

        <div className="flex items-center gap-2">
          {voiceStatus.call_mode ? (
            <button
              type="button"
              onClick={() => onStopCall()}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-rose-600 hover:bg-rose-500 text-white text-xs font-medium shadow-[0_0_14px_rgba(225,29,72,0.5)] transition-colors"
            >
              <PhoneOff className="w-3.5 h-3.5" />
              挂断通话
            </button>
          ) : (
            <button
              type="button"
              onClick={() => onStartCall()}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-medium transition-colors"
            >
              <Phone className="w-3.5 h-3.5" />
              实时语音通话
            </button>
          )}
          <button
            onClick={() => onWake()}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-sky-500/15 hover:bg-sky-500/25 text-sky-300 border border-sky-500/30 text-xs font-medium transition-colors"
          >
            <Radio className="w-3.5 h-3.5" />
            手动唤醒
          </button>
          {voiceStatus.state === 'speaking' && (
            <button
              onClick={() => onStopSpeak()}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-rose-500/15 hover:bg-rose-500/25 text-rose-300 border border-rose-500/30 text-xs font-medium"
            >
              <Square className="w-3 h-3" />
              打断播报
            </button>
          )}
          <button
            onClick={onClear}
            title="清空当前对话记录"
            className="p-1.5 rounded-lg text-slate-400 hover:text-rose-400 hover:bg-slate-800 transition-colors"
          >
            <Trash2 className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* Full-Duplex Call Mode Live Banner */}
      {voiceStatus.call_mode && (
        <div className="px-5 py-2 bg-gradient-to-r from-emerald-950/90 via-sky-950/90 to-indigo-950/90 border-b border-emerald-500/30 flex items-center justify-between text-xs">
          <div className="flex items-center gap-2.5 text-emerald-200">
            <span className="w-2.5 h-2.5 rounded-full bg-emerald-400 animate-ping" />
            <span className="font-medium">全双工实时通话中</span>
            <span className="text-[11px] text-slate-300">
              · 无需重复喊唤醒词 · 播报时直接开口即可打断（绝不打断后台工作智能体）
            </span>
          </div>
          <span className="text-[11px] font-mono text-sky-300">{voiceStatus.state}</span>
        </div>
      )}

      {/* Audio Level Bar */}
      <div className="h-1 bg-slate-900 overflow-hidden">
        <div
          className="h-full bg-gradient-to-r from-sky-500 via-cyan-400 to-violet-500 transition-all duration-75"
          style={{ width: `${Math.min(100, Math.round(audioLevel * 100))}%` }}
        />
      </div>

      {/* Messages List */}
      <div className="flex-1 overflow-y-auto px-5 py-4 space-y-4">
        {messages.length === 0 ? (
          <div className="h-full flex flex-col items-center justify-center text-center max-w-lg mx-auto">
            <div className="w-16 h-16 rounded-2xl bg-gradient-to-br from-sky-500/20 to-violet-500/20 border border-sky-500/30 flex items-center justify-center mb-4">
              <Bot className="w-8 h-8 text-sky-400" />
            </div>
            <h2 className="text-lg font-semibold text-slate-100 mb-1">
              灵犀已就绪，随时听候差遣
            </h2>
            <p className="text-sm text-slate-400 mb-5 leading-relaxed">
              你可以直接说出自定义唤醒词（如「小灵小灵」）、按住下方麦克风说话，或直接打字。
              耗时任务会自动委派给下层 Claude Code 等工作智能体在后台运行，不会打断我们的日常对话。
            </p>
            <div className="flex flex-wrap justify-center gap-2">
              {QUICK_PROMPTS.map((q) => (
                <button
                  key={q}
                  onClick={() => onSend(q, speakNext)}
                  className="text-xs px-3 py-1.5 rounded-full bg-surface-800 hover:bg-surface-700 text-slate-300 border border-slate-700/80 transition-colors"
                >
                  {q}
                </button>
              ))}
            </div>
          </div>
        ) : (
          messages.map((m) => {
            const isUser = m.role === 'user'
            return (
              <div key={m.id} className={`flex gap-3 ${isUser ? 'justify-end' : 'justify-start'}`}>
                {!isUser && (
                  <div className="w-8 h-8 rounded-xl bg-sky-500/15 border border-sky-500/30 flex items-center justify-center shrink-0 mt-0.5">
                    {m.source === 'worker_event' ? (
                      <Cpu className="w-4 h-4 text-amber-400" />
                    ) : (
                      <Bot className="w-4 h-4 text-sky-400" />
                    )}
                  </div>
                )}
                <div
                  className={`max-w-[78%] rounded-2xl px-4 py-2.5 text-sm leading-relaxed whitespace-pre-wrap ${
                    isUser
                      ? 'bg-sky-600 text-white rounded-tr-sm'
                      : m.source === 'worker_event'
                      ? 'bg-amber-500/10 border border-amber-500/30 text-amber-100 rounded-tl-sm'
                      : 'bg-surface-800 border border-slate-700/70 text-slate-100 rounded-tl-sm'
                  }`}
                >
                  <div className="flex items-center justify-between gap-4 mb-1 text-[11px] opacity-70">
                    <span>
                      {isUser
                        ? m.source === 'voice'
                          ? '语音输入'
                          : '你'
                        : m.source === 'worker_event'
                        ? '后台工作汇报'
                        : '灵犀'}
                    </span>
                    {!isUser && (
                      <button
                        onClick={() => onSpeak(m.content)}
                        title="用当前离线音色朗读"
                        className="hover:text-sky-300 flex items-center gap-0.5"
                      >
                        <Volume2 className="w-3 h-3" />
                        <span>朗读</span>
                      </button>
                    )}
                  </div>
                  <div>{m.content}</div>
                </div>
                {isUser && (
                  <div className="w-8 h-8 rounded-xl bg-slate-700 flex items-center justify-center shrink-0 mt-0.5">
                    <User className="w-4 h-4 text-slate-200" />
                  </div>
                )}
              </div>
            )
          })
        )}

        {/* Live streaming assistant reply bubble */}
        {streamingReply && (
          <div className="flex gap-3 justify-start">
            <div className="w-8 h-8 rounded-xl bg-sky-500/20 border border-sky-400/50 flex items-center justify-center shrink-0 mt-0.5">
              <Bot className="w-4 h-4 text-sky-300 animate-pulse" />
            </div>
            <div className="max-w-[78%] rounded-2xl rounded-tl-sm px-4 py-2.5 text-sm leading-relaxed whitespace-pre-wrap bg-surface-800 border border-sky-500/40 text-slate-100">
              <div className="text-[11px] text-sky-300 mb-1">灵犀（边思考边流式播报中...）</div>
              <div>
                {streamingReply}
                <span className="inline-block w-1.5 h-4 ml-1 bg-sky-400 animate-pulse align-middle" />
              </div>
            </div>
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      {/* Input Composer */}
      <form
        onSubmit={handleSubmit}
        className="px-5 py-3.5 border-t border-slate-800/80 bg-surface-900/80 flex items-center gap-2.5"
      >
        <button
          type="button"
          onMouseDown={() => {
            setHoldingPtt(true)
            onStartPtt()
          }}
          onMouseUp={() => {
            setHoldingPtt(false)
            onStopPtt()
          }}
          onMouseLeave={() => {
            if (holdingPtt) {
              setHoldingPtt(false)
              onStopPtt()
            }
          }}
          title="按住说话（离线语音识别）"
          className={`flex items-center gap-1.5 px-3.5 py-2.5 rounded-xl text-xs font-medium transition-all select-none ${
            holdingPtt || voiceStatus.state === 'recording'
              ? 'bg-rose-500 text-white shadow-[0_0_16px_rgba(244,63,94,0.6)]'
              : 'bg-surface-800 hover:bg-surface-700 text-slate-200 border border-slate-700'
          }`}
        >
          {holdingPtt ? <Mic className="w-4 h-4 animate-pulse" /> : <MicOff className="w-4 h-4" />}
          <span>{holdingPtt ? '松开发送' : '按住说话'}</span>
        </button>

        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="输入消息，或直接要求“让 Claude Code 帮我...” / “查一下任务进度”"
          className="flex-1 bg-surface-950 border border-slate-700/80 rounded-xl px-4 py-2.5 text-sm text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-sky-500"
        />

        <label className="flex items-center gap-1.5 text-xs text-slate-400 cursor-pointer select-none px-1">
          <input
            type="checkbox"
            checked={speakNext}
            onChange={(e) => setSpeakNext(e.target.checked)}
            className="accent-sky-500"
          />
          朗读回复
        </label>

        <button
          type="submit"
          disabled={sending || !input.trim()}
          className="px-4 py-2.5 rounded-xl bg-sky-600 hover:bg-sky-500 disabled:opacity-40 text-white text-sm font-medium flex items-center gap-1.5 transition-colors"
        >
          <Send className="w-4 h-4" />
          发送
        </button>
      </form>
      </div>
    </div>
  )
}
