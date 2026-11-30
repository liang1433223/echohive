import React, { useState } from 'react'
import { CheckCircle2, Cpu, ExternalLink, FolderOpen, Loader2, Package, Play, Square, Terminal, Trash2, XCircle } from 'lucide-react'
import { WorkerTask } from '../types'

interface Props {
  tasks: WorkerTask[]
  defaultAdapter: string
  defaultWorkspace: string
  onCreateTask: (title: string, instruction: string, adapter?: string, workspace?: string) => Promise<unknown>
  onCancelTask: (taskId: string) => Promise<unknown>
  onDeleteTask: (taskId: string) => Promise<unknown>
  onOpenArtifact: (path: string) => Promise<unknown>
  onRevealArtifact: (path: string) => Promise<unknown>
}

const ADAPTER_OPTIONS = [
  { id: 'claude_code', label: 'Claude Code CLI' },
  { id: 'codex_cli', label: 'Codex CLI' },
  { id: 'gemini_cli', label: 'Gemini CLI' },
  { id: 'custom_cli', label: '自定义命令 (PowerShell)' },
  { id: 'http_agent', label: 'HTTP / Ollama 智能体' },
]

export const WorkersPanel: React.FC<Props> = ({
  tasks,
  defaultAdapter,
  defaultWorkspace,
  onCreateTask,
  onCancelTask,
  onDeleteTask,
  onOpenArtifact,
  onRevealArtifact,
}) => {
  const [title, setTitle] = useState('')
  const [instruction, setInstruction] = useState('')
  const [adapter, setAdapter] = useState(defaultAdapter || 'claude_code')
  const [workspace, setWorkspace] = useState(defaultWorkspace || '')
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  const selectedTask = tasks.find((t) => t.id === selectedId) || tasks[0] || null

  const handleDispatch = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!instruction.trim()) return
    setSubmitting(true)
    try {
      const created = (await onCreateTask(
        title.trim() || instruction.trim().slice(0, 24),
        instruction.trim(),
        adapter,
        workspace.trim() || undefined
      )) as WorkerTask
      setSelectedId(created.id)
      setTitle('')
      setInstruction('')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="flex flex-col h-full overflow-hidden">
      <div className="px-5 py-3.5 border-b border-slate-800/80 bg-surface-900/60">
        <h2 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
          <Cpu className="w-4 h-4 text-amber-400" />
          下层工作智能体协作中心（后台异步执行，不阻塞上层语音对话）
        </h2>
      </div>

      {/* Quick Dispatch Bar */}
      <form
        onSubmit={handleDispatch}
        className="p-4 border-b border-slate-800/80 bg-surface-900/40 grid grid-cols-12 gap-2.5"
      >
        <input
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          placeholder="任务标题（可选）"
          className="col-span-3 bg-surface-950 border border-slate-700/80 rounded-lg px-3 py-2 text-xs text-slate-100 focus:outline-none focus:border-sky-500"
        />
        <select
          value={adapter}
          onChange={(e) => setAdapter(e.target.value)}
          className="col-span-3 bg-surface-950 border border-slate-700/80 rounded-lg px-3 py-2 text-xs text-slate-100 focus:outline-none focus:border-sky-500"
        >
          {ADAPTER_OPTIONS.map((a) => (
            <option key={a.id} value={a.id}>
              {a.label}
            </option>
          ))}
        </select>
        <input
          value={workspace}
          onChange={(e) => setWorkspace(e.target.value)}
          placeholder="工作目录（留空使用默认工作区）"
          className="col-span-6 bg-surface-950 border border-slate-700/80 rounded-lg px-3 py-2 text-xs text-slate-100 focus:outline-none focus:border-sky-500"
        />
        <input
          value={instruction}
          onChange={(e) => setInstruction(e.target.value)}
          placeholder="输入交给下层工作智能体执行的详细指令..."
          className="col-span-10 bg-surface-950 border border-slate-700/80 rounded-lg px-3 py-2 text-xs text-slate-100 focus:outline-none focus:border-sky-500"
        />
        <button
          type="submit"
          disabled={submitting || !instruction.trim()}
          className="col-span-2 rounded-lg bg-amber-500 hover:bg-amber-400 disabled:opacity-40 text-slate-950 font-semibold text-xs flex items-center justify-center gap-1 transition-colors"
        >
          <Play className="w-3.5 h-3.5" />
          派发任务
        </button>
      </form>

      {/* Split View: Task List + Live Logs/Result */}
      <div className="flex-1 flex overflow-hidden">
        <div className="w-80 border-r border-slate-800/80 overflow-y-auto p-3 space-y-2">
          {tasks.length === 0 ? (
            <div className="text-xs text-slate-500 text-center py-12">
              暂无后台工作任务。可通过上方表单派发，或直接语音让主智能体委派给 Claude Code。
            </div>
          ) : (
            tasks.map((t) => {
              const active = selectedTask?.id === t.id
              return (
                <div
                  key={t.id}
                  onClick={() => setSelectedId(t.id)}
                  className={`p-3 rounded-xl border cursor-pointer transition-all ${
                    active
                      ? 'bg-surface-800 border-sky-500/60'
                      : 'bg-surface-900/50 border-slate-800 hover:border-slate-700'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2 mb-1">
                    <span className="text-xs font-semibold text-slate-100 truncate">{t.title}</span>
                    <StatusBadge status={t.status} />
                  </div>
                  <div className="text-[11px] text-slate-400 flex items-center justify-between mb-1">
                    <span>{t.adapter}</span>
                    <span className="font-mono opacity-75">
                      {t.total_tokens ? `${t.total_tokens.toLocaleString()} tok` : t.id}
                    </span>
                  </div>
                  <p className="text-[11px] text-slate-300 line-clamp-2">{t.progress_summary}</p>
                </div>
              )
            })
          )}
        </div>

        <div className="flex-1 flex flex-col overflow-hidden bg-surface-950/60 p-4">
          {selectedTask ? (
            <>
              <div className="flex items-start justify-between gap-4 pb-3 border-b border-slate-800">
                <div>
                  <div className="flex items-center gap-2">
                    <h3 className="text-sm font-semibold text-slate-100">{selectedTask.title}</h3>
                    <StatusBadge status={selectedTask.status} />
                  </div>
                  <p className="text-xs text-slate-400 mt-1">
                    适配器: <span className="text-sky-300">{selectedTask.adapter}</span> · 工作目录:{' '}
                    <span className="font-mono text-slate-300">{selectedTask.workspace || '(默认)'}</span>
                    {(selectedTask.total_tokens || 0) > 0 && (
                      <>
                        {' '}· Token:{' '}
                        <span className="font-mono text-amber-300">
                          输入 {(selectedTask.input_tokens || 0).toLocaleString()} / 输出{' '}
                          {(selectedTask.output_tokens || 0).toLocaleString()} / 合计{' '}
                          {(selectedTask.total_tokens || 0).toLocaleString()}
                        </span>
                      </>
                    )}
                  </p>
                  <p className="text-xs text-slate-300 mt-1.5 bg-surface-900 px-3 py-1.5 rounded-lg border border-slate-800">
                    指令: {selectedTask.instruction}
                  </p>
                </div>
                {(selectedTask.status === 'running' || selectedTask.status === 'queued') ? (
                  <button
                    onClick={() => onCancelTask(selectedTask.id)}
                    className="px-3 py-1.5 rounded-lg bg-rose-500/15 hover:bg-rose-500/25 text-rose-300 border border-rose-500/30 text-xs flex items-center gap-1 shrink-0"
                  >
                    <Square className="w-3 h-3" />
                    终止任务
                  </button>
                ) : (
                  <button
                    onClick={() => onDeleteTask(selectedTask.id)}
                    title="删除该历史任务记录"
                    className="px-2.5 py-1.5 rounded-lg bg-surface-800 hover:bg-rose-500/20 text-slate-400 hover:text-rose-300 border border-slate-700 text-xs flex items-center gap-1 shrink-0"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                    删除记录
                  </button>
                )}
              </div>

              {selectedTask.artifacts && selectedTask.artifacts.length > 0 && (
                <div className="mt-3 p-3 rounded-xl bg-sky-500/10 border border-sky-500/30 space-y-2">
                  <div className="text-xs font-semibold text-sky-300 flex items-center gap-1.5">
                    <Package className="w-3.5 h-3.5" />
                    本次任务产物 ({selectedTask.artifacts.length})
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {selectedTask.artifacts.map((a) => (
                      <div
                        key={a.id}
                        className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-surface-950/90 border border-slate-700/80 text-[11px]"
                      >
                        <span className="text-slate-100 font-medium">{a.name}</span>
                        <span className="text-[10px] text-slate-500">
                          ({a.action === 'created' ? '新建' : '修改'})
                        </span>
                        <button
                          type="button"
                          onClick={() => onOpenArtifact(a.path)}
                          className="text-sky-400 hover:text-sky-300 flex items-center gap-0.5 ml-1"
                        >
                          <ExternalLink className="w-3 h-3" />
                          打开
                        </button>
                        <button
                          type="button"
                          onClick={() => onRevealArtifact(a.path)}
                          className="text-slate-400 hover:text-slate-200 flex items-center gap-0.5"
                        >
                          <FolderOpen className="w-3 h-3" />
                          定位
                        </button>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {selectedTask.result && (
                <div className="mt-3 p-3 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-100 whitespace-pre-wrap max-h-48 overflow-y-auto">
                  <div className="font-semibold text-emerald-300 mb-1">最终结果</div>
                  {selectedTask.result}
                </div>
              )}

              {selectedTask.error && (
                <div className="mt-3 p-3 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-200 whitespace-pre-wrap">
                  <div className="font-semibold text-rose-300 mb-1">错误信息</div>
                  {selectedTask.error}
                </div>
              )}

              <div className="mt-3 flex-1 flex flex-col overflow-hidden rounded-xl bg-black/50 border border-slate-800">
                <div className="px-3 py-1.5 border-b border-slate-800 text-[11px] text-slate-400 flex items-center gap-1.5">
                  <Terminal className="w-3.5 h-3.5" />
                  实时执行日志 ({selectedTask.logs.length} 行)
                </div>
                <div className="flex-1 overflow-y-auto p-3 font-mono text-[11px] text-slate-300 space-y-1">
                  {selectedTask.logs.length === 0 ? (
                    <span className="text-slate-600">等待日志输出...</span>
                  ) : (
                    selectedTask.logs.map((line, i) => (
                      <div key={i} className="break-all">
                        {line}
                      </div>
                    ))
                  )}
                </div>
              </div>
            </>
          ) : (
            <div className="flex-1 flex items-center justify-center text-xs text-slate-500">
              选择左侧任务查看实时日志与输出
            </div>
          )}
        </div>
      </div>
    </div>
  )
}

const StatusBadge: React.FC<{ status: WorkerTask['status'] }> = ({ status }) => {
  if (status === 'running') {
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] bg-amber-500/20 text-amber-300">
        <Loader2 className="w-2.5 h-2.5 animate-spin" /> 运行中
      </span>
    )
  }
  if (status === 'completed') {
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] bg-emerald-500/20 text-emerald-300">
        <CheckCircle2 className="w-2.5 h-2.5" /> 已完成
      </span>
    )
  }
  if (status === 'failed') {
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] bg-rose-500/20 text-rose-300">
        <XCircle className="w-2.5 h-2.5" /> 失败
      </span>
    )
  }
  if (status === 'cancelled') {
    return (
      <span className="px-2 py-0.5 rounded-full text-[10px] bg-slate-700 text-slate-300">已取消</span>
    )
  }
  return (
    <span className="px-2 py-0.5 rounded-full text-[10px] bg-sky-500/20 text-sky-300">排队中</span>
  )
}
