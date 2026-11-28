import React, { useState } from 'react'
import { Brain, Plus, Search, Trash2 } from 'lucide-react'
import { AppConfig, MemoryItem } from '../types'

interface Props {
  config: AppConfig
  memories: MemoryItem[]
  onSaveConfig: (next: AppConfig) => Promise<unknown>
  onAddMemory: (content: string, category: string, tags: string[], importance: number) => Promise<unknown>
  onDeleteMemory: (id: string) => Promise<unknown>
}

export const MemoryPanel: React.FC<Props> = ({
  config,
  memories,
  onSaveConfig,
  onAddMemory,
  onDeleteMemory,
}) => {
  const [search, setSearch] = useState('')
  const [content, setContent] = useState('')
  const [category, setCategory] = useState('preference')
  const [importance, setImportance] = useState(4)

  const filtered = memories.filter(
    (m) =>
      !search.trim() ||
      m.content.toLowerCase().includes(search.toLowerCase()) ||
      m.category.toLowerCase().includes(search.toLowerCase())
  )

  const handleAdd = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!content.trim()) return
    await onAddMemory(content.trim(), category, [], importance)
    setContent('')
  }

  return (
    <div className="h-full flex flex-col overflow-hidden">
      <div className="px-5 py-3.5 border-b border-slate-800/80 bg-surface-900/60 flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Brain className="w-4 h-4 text-emerald-400" />
          <h2 className="text-sm font-semibold text-slate-100">长期记忆库（记忆模式）</h2>
        </div>
        <label className="flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
          <input
            type="checkbox"
            checked={config.memory.enabled}
            onChange={(e) =>
              onSaveConfig({
                ...config,
                memory: { ...config.memory, enabled: e.target.checked },
              })
            }
            className="accent-emerald-500"
          />
          开启记忆召回与任务总结自动归档
        </label>
      </div>

      <form onSubmit={handleAdd} className="p-4 border-b border-slate-800/80 flex gap-2">
        <select
          value={category}
          onChange={(e) => setCategory(e.target.value)}
          className="bg-surface-950 border border-slate-700/80 rounded-lg px-2.5 py-2 text-xs text-slate-200"
        >
          <option value="preference">用户偏好</option>
          <option value="project">项目信息</option>
          <option value="fact">关键事实</option>
          <option value="note">备忘笔记</option>
        </select>
        <input
          value={content}
          onChange={(e) => setContent(e.target.value)}
          placeholder="手动添加一条长期记忆，例如：我的主代码目录在 F:\ll，偏爱简洁回复..."
          className="flex-1 bg-surface-950 border border-slate-700/80 rounded-lg px-3 py-2 text-xs text-slate-100"
        />
        <select
          value={importance}
          onChange={(e) => setImportance(Number(e.target.value))}
          className="bg-surface-950 border border-slate-700/80 rounded-lg px-2.5 py-2 text-xs text-slate-200"
        >
          <option value={5}>重要度 5</option>
          <option value={4}>重要度 4</option>
          <option value={3}>重要度 3</option>
          <option value={2}>重要度 2</option>
        </select>
        <button
          type="submit"
          disabled={!content.trim()}
          className="px-3.5 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-40 text-white text-xs font-medium flex items-center gap-1"
        >
          <Plus className="w-3.5 h-3.5" />
          写入记忆
        </button>
      </form>

      <div className="px-4 pt-3">
        <div className="relative">
          <Search className="w-3.5 h-3.5 text-slate-500 absolute left-3 top-2.5" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="搜索长期记忆..."
            className="w-full bg-surface-900 border border-slate-800 rounded-lg pl-8 pr-3 py-1.5 text-xs text-slate-200"
          />
        </div>
      </div>

      <div className="flex-1 overflow-y-auto p-4 space-y-2.5">
        {filtered.length === 0 ? (
          <div className="text-xs text-slate-500 text-center py-12">暂无记忆条目</div>
        ) : (
          filtered.map((m) => (
            <div
              key={m.id}
              className="p-3.5 rounded-xl bg-surface-900/60 border border-slate-800 flex items-start justify-between gap-3"
            >
              <div>
                <div className="flex items-center gap-2 mb-1">
                  <span className="text-[10px] px-2 py-0.5 rounded-full bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
                    {m.category}
                  </span>
                  <span className="text-[10px] text-slate-500">重要度 {m.importance}/5</span>
                </div>
                <p className="text-xs text-slate-200 leading-relaxed">{m.content}</p>
              </div>
              <button
                onClick={() => onDeleteMemory(m.id)}
                className="p-1 text-slate-500 hover:text-rose-400"
              >
                <Trash2 className="w-3.5 h-3.5" />
              </button>
            </div>
          ))
        )}
      </div>
    </div>
  )
}
