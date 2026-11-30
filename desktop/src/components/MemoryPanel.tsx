import React, { useEffect, useState } from 'react'
import { Brain, Clock, Plus, Save, Search, Tag, Trash2 } from 'lucide-react'
import { AppConfig, MemoryItem } from '../types'

interface Props {
  config: AppConfig
  memories: MemoryItem[]
  onSaveConfig: (next: AppConfig) => Promise<unknown>
  onAddMemory: (content: string, category: string, tags: string[], importance: number) => Promise<unknown>
  onUpdateMemory: (
    id: string,
    content: string,
    category: string,
    tags: string[],
    importance: number
  ) => Promise<unknown>
  onDeleteMemory: (id: string) => Promise<unknown>
}

const CATEGORY_LABELS: Record<string, string> = {
  preference: '用户偏好',
  project: '项目信息',
  fact: '关键事实',
  task_summary: '任务摘要',
  note: '备忘笔记',
}

const CATEGORY_FILTERS = [
  { id: 'all', label: '全部' },
  { id: 'preference', label: '用户偏好' },
  { id: 'project', label: '项目信息' },
  { id: 'fact', label: '关键事实' },
  { id: 'task_summary', label: '任务摘要' },
  { id: 'note', label: '备忘笔记' },
]

export const MemoryPanel: React.FC<Props> = ({
  config,
  memories,
  onSaveConfig,
  onAddMemory,
  onUpdateMemory,
  onDeleteMemory,
}) => {
  const [search, setSearch] = useState('')
  const [catFilter, setCatFilter] = useState('all')
  const [content, setContent] = useState('')
  const [category, setCategory] = useState('preference')
  const [importance, setImportance] = useState(4)
  const [selectedId, setSelectedId] = useState<string | null>(null)

  // Detail editor state
  const [editContent, setEditContent] = useState('')
  const [editCategory, setEditCategory] = useState('fact')
  const [editTags, setEditTags] = useState('')
  const [editImportance, setEditImportance] = useState(3)
  const [savingEdit, setSavingEdit] = useState(false)
  const [savedNotice, setSavedNotice] = useState(false)

  const filtered = memories.filter((m) => {
    if (catFilter !== 'all' && m.category !== catFilter) return false
    if (!search.trim()) return true
    const q = search.toLowerCase()
    return (
      m.content.toLowerCase().includes(q) ||
      m.category.toLowerCase().includes(q) ||
      m.tags.some((t) => t.toLowerCase().includes(q))
    )
  })

  const selected = filtered.find((m) => m.id === selectedId) || filtered[0] || null

  useEffect(() => {
    if (selected) {
      setEditContent(selected.content)
      setEditCategory(selected.category)
      setEditTags((selected.tags || []).join(', '))
      setEditImportance(selected.importance)
      setSavedNotice(false)
    }
  }, [selected?.id, selected?.updated_at])

  const handleAdd = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!content.trim()) return
    const created = (await onAddMemory(content.trim(), category, [], importance)) as MemoryItem
    setContent('')
    if (created?.id) setSelectedId(created.id)
  }

  const handleSaveEdit = async () => {
    if (!selected || !editContent.trim()) return
    setSavingEdit(true)
    try {
      const tagsArr = editTags
        .split(/[,，]/)
        .map((s) => s.trim())
        .filter(Boolean)
      await onUpdateMemory(selected.id, editContent.trim(), editCategory, tagsArr, editImportance)
      setSavedNotice(true)
      setTimeout(() => setSavedNotice(false), 1800)
    } finally {
      setSavingEdit(false)
    }
  }

  return (
    <div className="h-full flex flex-col overflow-hidden">
      <div className="px-5 py-3.5 border-b border-slate-800/80 bg-surface-900/60 flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Brain className="w-4 h-4 text-emerald-400" />
          <h2 className="text-sm font-semibold text-slate-100">长期记忆库（点击任意条目可查看详情与编辑）</h2>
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

      {/* Quick Add Bar */}
      <form onSubmit={handleAdd} className="p-4 border-b border-slate-800/80 flex gap-2 bg-surface-900/30">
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
          className="flex-1 bg-surface-950 border border-slate-700/80 rounded-lg px-3 py-2 text-xs text-slate-100 focus:outline-none focus:border-emerald-500"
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

      {/* Search + Category Filter */}
      <div className="px-4 py-2.5 border-b border-slate-800/80 flex flex-wrap items-center gap-2">
        <div className="relative flex-1 min-w-[200px]">
          <Search className="w-3.5 h-3.5 text-slate-500 absolute left-3 top-2" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="搜索长期记忆或标签..."
            className="w-full bg-surface-950 border border-slate-800 rounded-lg pl-8 pr-3 py-1.5 text-xs text-slate-200 focus:outline-none focus:border-emerald-500"
          />
        </div>
        <div className="flex items-center gap-1 flex-wrap">
          {CATEGORY_FILTERS.map((f) => (
            <button
              key={f.id}
              type="button"
              onClick={() => setCatFilter(f.id)}
              className={`px-2.5 py-1 rounded-lg text-[11px] border transition-colors ${
                catFilter === f.id
                  ? 'bg-emerald-500/20 border-emerald-500/50 text-emerald-200'
                  : 'bg-surface-950 border-slate-800 text-slate-400 hover:text-slate-200'
              }`}
            >
              {f.label}
            </button>
          ))}
        </div>
      </div>

      {/* Split View: List + Interactive Detail/Editor */}
      <div className="flex-1 flex overflow-hidden">
        <div className="w-80 border-r border-slate-800/80 overflow-y-auto p-3 space-y-2">
          {filtered.length === 0 ? (
            <div className="text-xs text-slate-500 text-center py-12">暂无匹配的记忆条目</div>
          ) : (
            filtered.map((m) => {
              const active = selected?.id === m.id
              return (
                <div
                  key={m.id}
                  onClick={() => setSelectedId(m.id)}
                  className={`p-3 rounded-xl border cursor-pointer transition-all ${
                    active
                      ? 'bg-surface-800 border-emerald-500/60'
                      : 'bg-surface-900/60 border-slate-800 hover:border-slate-700'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2 mb-1">
                    <span className="text-[10px] px-2 py-0.5 rounded-full bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
                      {CATEGORY_LABELS[m.category] || m.category}
                    </span>
                    <span className="text-[10px] text-slate-500">重要度 {m.importance}/5</span>
                  </div>
                  <p className="text-xs text-slate-200 line-clamp-2 leading-relaxed">{m.content}</p>
                  {m.tags.length > 0 && (
                    <div className="flex flex-wrap gap-1 mt-1.5">
                      {m.tags.slice(0, 4).map((t) => (
                        <span
                          key={t}
                          className="text-[10px] px-1.5 py-0.5 rounded bg-slate-800 text-slate-400"
                        >
                          #{t}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              )
            })
          )}
        </div>

        {/* Right Detail & Editor Pane */}
        <div className="flex-1 overflow-y-auto p-5 bg-surface-950/60">
          {selected ? (
            <div className="max-w-2xl space-y-4">
              <div className="flex items-center justify-between gap-3 pb-3 border-b border-slate-800">
                <div>
                  <div className="text-xs font-semibold text-slate-100">记忆详情与编辑</div>
                  <div className="text-[11px] text-slate-500 flex items-center gap-3 mt-1">
                    <span className="font-mono">{selected.id}</span>
                    <span className="flex items-center gap-1">
                      <Clock className="w-3 h-3" />
                      更新于 {new Date(selected.updated_at).toLocaleString()}
                    </span>
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={handleSaveEdit}
                    disabled={savingEdit || !editContent.trim()}
                    className="px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-40 text-white text-xs font-medium flex items-center gap-1"
                  >
                    <Save className="w-3.5 h-3.5" />
                    {savedNotice ? '已保存' : '保存修改'}
                  </button>
                  <button
                    type="button"
                    onClick={() => onDeleteMemory(selected.id)}
                    className="px-2.5 py-1.5 rounded-lg bg-rose-500/15 hover:bg-rose-500/25 text-rose-300 border border-rose-500/30 text-xs flex items-center gap-1"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                    删除
                  </button>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <label className="text-xs text-slate-300 space-y-1">
                  <span>分类</span>
                  <select
                    value={editCategory}
                    onChange={(e) => setEditCategory(e.target.value)}
                    className="w-full bg-surface-900 border border-slate-700/80 rounded-lg px-3 py-2 text-xs text-slate-100"
                  >
                    <option value="preference">用户偏好</option>
                    <option value="project">项目信息</option>
                    <option value="fact">关键事实</option>
                    <option value="task_summary">任务摘要</option>
                    <option value="note">备忘笔记</option>
                  </select>
                </label>

                <label className="text-xs text-slate-300 space-y-1">
                  <span>重要度（影响记忆召回权重）</span>
                  <select
                    value={editImportance}
                    onChange={(e) => setEditImportance(Number(e.target.value))}
                    className="w-full bg-surface-900 border border-slate-700/80 rounded-lg px-3 py-2 text-xs text-slate-100"
                  >
                    <option value={5}>5 - 最高（核心偏好/关键信息）</option>
                    <option value={4}>4 - 高</option>
                    <option value={3}>3 - 普通</option>
                    <option value={2}>2 - 低</option>
                    <option value={1}>1 - 仅归档</option>
                  </select>
                </label>
              </div>

              <label className="block text-xs text-slate-300 space-y-1">
                <span className="flex items-center gap-1">
                  <Tag className="w-3.5 h-3.5 text-slate-400" />
                  标签（多个用逗号分隔）
                </span>
                <input
                  value={editTags}
                  onChange={(e) => setEditTags(e.target.value)}
                  placeholder="例如：claude_code, 前端, 个人习惯"
                  className="w-full bg-surface-900 border border-slate-700/80 rounded-lg px-3 py-2 text-xs text-slate-100"
                />
              </label>

              <label className="block text-xs text-slate-300 space-y-1">
                <span>完整记忆内容</span>
                <textarea
                  rows={10}
                  value={editContent}
                  onChange={(e) => setEditContent(e.target.value)}
                  className="w-full bg-surface-900 border border-slate-700/80 rounded-xl px-3.5 py-2.5 text-xs text-slate-100 leading-relaxed focus:outline-none focus:border-emerald-500"
                />
              </label>
            </div>
          ) : (
            <div className="h-full flex items-center justify-center text-xs text-slate-500">
              点击左侧任意一条记忆即可查看完整内容并进行编辑
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
