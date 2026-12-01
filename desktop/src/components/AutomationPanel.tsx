import React, { useState } from 'react'
import { Clock, Play, Plus, Power, Trash2 } from 'lucide-react'
import { ScheduleItem } from '../types'

interface Props {
  schedules: ScheduleItem[]
  defaultAdapter: string
  defaultWorkspace: string
  onCreate: (payload: {
    name: string
    schedule_type: 'interval' | 'daily'
    interval_minutes: number
    daily_time: string
    action_type: 'dispatch_worker' | 'orchestrator_prompt'
    adapter: string
    workspace: string
    prompt: string
  }) => Promise<unknown>
  onToggle: (id: string) => Promise<unknown>
  onRunNow: (id: string) => Promise<unknown>
  onDelete: (id: string) => Promise<unknown>
}

export const AutomationPanel: React.FC<Props> = ({
  schedules,
  defaultAdapter,
  defaultWorkspace,
  onCreate,
  onToggle,
  onRunNow,
  onDelete,
}) => {
  const [name, setName] = useState('')
  const [scheduleType, setScheduleType] = useState<'daily' | 'interval'>('daily')
  const [dailyTime, setDailyTime] = useState('09:00')
  const [intervalMinutes, setIntervalMinutes] = useState(60)
  const [actionType, setActionType] = useState<'dispatch_worker' | 'orchestrator_prompt'>('dispatch_worker')
  const [adapter, setAdapter] = useState(defaultAdapter || 'claude_code')
  const [workspace, setWorkspace] = useState(defaultWorkspace || '')
  const [prompt, setPrompt] = useState('')

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!prompt.trim()) return
    await onCreate({
      name: name.trim() || '定时巡检任务',
      schedule_type: scheduleType,
      interval_minutes: intervalMinutes,
      daily_time: dailyTime,
      action_type: actionType,
      adapter,
      workspace,
      prompt: prompt.trim(),
    })
    setName('')
    setPrompt('')
  }

  return (
    <div className="h-full flex flex-col overflow-hidden">
      <div className="px-5 py-3.5 border-b border-slate-800/80 bg-surface-900/60 flex items-center justify-between">
        <h2 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
          <Clock className="w-4 h-4 text-sky-400" />
          定时巡检与自动化任务（支持每日定时或周期轮询）
        </h2>
        <span className="text-xs text-slate-400">共 {schedules.length} 条规则</span>
      </div>

      <form
        onSubmit={handleSubmit}
        className="p-4 border-b border-slate-800/80 bg-surface-900/40 grid grid-cols-12 gap-2.5"
      >
        <input
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="任务名称（如：每日代码巡检 / 晨间资讯汇报）"
          className="col-span-4 bg-surface-950 border border-slate-700/80 rounded-lg px-3 py-2 text-xs text-slate-100"
        />
        <select
          value={scheduleType}
          onChange={(e) => setScheduleType(e.target.value as 'daily' | 'interval')}
          className="col-span-2 bg-surface-950 border border-slate-700/80 rounded-lg px-2.5 py-2 text-xs text-slate-100"
        >
          <option value="daily">每日定时</option>
          <option value="interval">每隔 N 分钟</option>
        </select>

        {scheduleType === 'daily' ? (
          <input
            type="time"
            value={dailyTime}
            onChange={(e) => setDailyTime(e.target.value)}
            className="col-span-2 bg-surface-950 border border-slate-700/80 rounded-lg px-2.5 py-2 text-xs text-slate-100"
          />
        ) : (
          <input
            type="number"
            min={1}
            value={intervalMinutes}
            onChange={(e) => setIntervalMinutes(Number(e.target.value) || 30)}
            placeholder="分钟"
            className="col-span-2 bg-surface-950 border border-slate-700/80 rounded-lg px-2.5 py-2 text-xs text-slate-100"
          />
        )}

        <select
          value={actionType}
          onChange={(e) => setActionType(e.target.value as 'dispatch_worker' | 'orchestrator_prompt')}
          className="col-span-2 bg-surface-950 border border-slate-700/80 rounded-lg px-2.5 py-2 text-xs text-slate-100"
        >
          <option value="dispatch_worker">派发工作智能体</option>
          <option value="orchestrator_prompt">主脑对话并播报</option>
        </select>

        <select
          value={adapter}
          onChange={(e) => setAdapter(e.target.value)}
          disabled={actionType !== 'dispatch_worker'}
          className="col-span-2 bg-surface-950 border border-slate-700/80 rounded-lg px-2.5 py-2 text-xs text-slate-100 disabled:opacity-40"
        >
          <option value="claude_code">Claude Code</option>
          <option value="codex_cli">Codex CLI</option>
          <option value="gemini_cli">Gemini CLI</option>
          <option value="custom_cli">自定义命令</option>
          <option value="http_agent">HTTP 智能体</option>
        </select>

        <input
          value={prompt}
          onChange={(e) => setPrompt(e.target.value)}
          placeholder="填写触发时执行的指令，例如：检查工作区 git 状态并总结昨日提交改动..."
          className="col-span-7 bg-surface-950 border border-slate-700/80 rounded-lg px-3 py-2 text-xs text-slate-100"
        />
        <input
          value={workspace}
          onChange={(e) => setWorkspace(e.target.value)}
          placeholder="工作目录（可选）"
          className="col-span-3 bg-surface-950 border border-slate-700/80 rounded-lg px-3 py-2 text-xs text-slate-100"
        />
        <button
          type="submit"
          disabled={!prompt.trim()}
          className="col-span-2 rounded-lg bg-sky-600 hover:bg-sky-500 disabled:opacity-40 text-white text-xs font-medium flex items-center justify-center gap-1"
        >
          <Plus className="w-3.5 h-3.5" />
          添加定时任务
        </button>
      </form>

      <div className="flex-1 overflow-y-auto p-5 space-y-2.5">
        {schedules.length === 0 ? (
          <div className="text-center text-slate-500 text-xs py-16">
            暂无定时巡检规则。你可以添加每日定时任务或周期轮询任务，也可以直接语音让灵犀帮你创建定时任务。
          </div>
        ) : (
          schedules.map((s) => (
            <div
              key={s.id}
              className="p-4 rounded-xl bg-surface-900/60 border border-slate-800 flex items-center justify-between gap-4"
            >
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="text-xs font-semibold text-slate-100">{s.name}</span>
                  <span className="text-[10px] px-2 py-0.5 rounded-full bg-sky-500/15 text-sky-300 border border-sky-500/30">
                    {s.schedule_type === 'daily' ? `每日 ${s.daily_time}` : `每 ${s.interval_minutes} 分钟`}
                  </span>
                  <span className="text-[10px] px-2 py-0.5 rounded bg-slate-800 text-slate-400">
                    {s.action_type === 'dispatch_worker' ? `工作智能体: ${s.adapter}` : '主脑对话汇报'}
                  </span>
                  <span
                    className={`text-[10px] px-2 py-0.5 rounded ${
                      s.enabled ? 'bg-emerald-500/15 text-emerald-300' : 'bg-slate-800 text-slate-500'
                    }`}
                  >
                    {s.enabled ? '已启用' : '已暂停'}
                  </span>
                </div>
                <p className="text-xs text-slate-300 mt-1">{s.prompt}</p>
                <p className="text-[10px] text-slate-500 mt-1">
                  上次触发：{s.last_run_at ? new Date(s.last_run_at).toLocaleString() : '尚未执行'}
                </p>
              </div>

              <div className="flex items-center gap-1.5 shrink-0">
                <button
                  type="button"
                  onClick={() => onRunNow(s.id)}
                  className="px-2.5 py-1.5 rounded-lg bg-amber-500/20 hover:bg-amber-500/30 text-amber-300 border border-amber-500/30 text-xs flex items-center gap-1"
                >
                  <Play className="w-3.5 h-3.5" />
                  立即执行
                </button>
                <button
                  type="button"
                  onClick={() => onToggle(s.id)}
                  className="px-2.5 py-1.5 rounded-lg bg-surface-800 hover:bg-surface-700 text-slate-200 border border-slate-700 text-xs flex items-center gap-1"
                >
                  <Power className="w-3.5 h-3.5" />
                  {s.enabled ? '暂停' : '启用'}
                </button>
                <button
                  type="button"
                  onClick={() => onDelete(s.id)}
                  className="p-1.5 rounded-lg text-slate-500 hover:text-rose-400 hover:bg-slate-800"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>
          ))
        )}
      </div>
    </div>
  )
}
