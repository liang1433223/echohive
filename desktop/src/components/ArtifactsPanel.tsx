import React, { useState } from 'react'
import {
  Code2,
  ExternalLink,
  Eye,
  File,
  FileText,
  FolderOpen,
  Globe,
  Image as ImageIcon,
  Package,
  Search,
  Trash2,
  X,
} from 'lucide-react'
import { TaskArtifact } from '../types'

interface Props {
  artifacts: TaskArtifact[]
  onOpen: (path: string) => Promise<unknown>
  onReveal: (path: string) => Promise<unknown>
  onPreview: (path: string) => Promise<{ path: string; truncated: boolean; content: string }>
  onDelete: (id: string) => Promise<unknown>
}

const KIND_FILTERS = [
  { id: 'all', label: '全部产物' },
  { id: 'html', label: '网页 / SVG' },
  { id: 'image', label: '图片' },
  { id: 'code', label: '代码' },
  { id: 'document', label: '文档' },
]

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

function KindIcon({ kind }: { kind: TaskArtifact['kind'] }) {
  if (kind === 'html') return <Globe className="w-4 h-4 text-sky-400" />
  if (kind === 'image') return <ImageIcon className="w-4 h-4 text-pink-400" />
  if (kind === 'code') return <Code2 className="w-4 h-4 text-amber-400" />
  if (kind === 'document') return <FileText className="w-4 h-4 text-emerald-400" />
  return <File className="w-4 h-4 text-slate-400" />
}

export const ArtifactsPanel: React.FC<Props> = ({
  artifacts,
  onOpen,
  onReveal,
  onPreview,
  onDelete,
}) => {
  const [search, setSearch] = useState('')
  const [kindFilter, setKindFilter] = useState('all')
  const [previewData, setPreviewData] = useState<{
    name: string
    path: string
    content: string
    truncated: boolean
  } | null>(null)
  const [errorTip, setErrorTip] = useState('')

  const filtered = artifacts.filter((a) => {
    if (kindFilter !== 'all' && a.kind !== kindFilter) return false
    if (!search.trim()) return true
    const q = search.toLowerCase()
    return (
      a.name.toLowerCase().includes(q) ||
      a.path.toLowerCase().includes(q) ||
      a.task_title.toLowerCase().includes(q)
    )
  })

  const handleOpen = async (path: string) => {
    setErrorTip('')
    try {
      await onOpen(path)
    } catch (err) {
      setErrorTip(`打开失败：${String(err)}`)
    }
  }

  const handleReveal = async (path: string) => {
    setErrorTip('')
    try {
      await onReveal(path)
    } catch (err) {
      setErrorTip(`定位目录失败：${String(err)}`)
    }
  }

  const handlePreview = async (a: TaskArtifact) => {
    setErrorTip('')
    try {
      const res = await onPreview(a.path)
      setPreviewData({
        name: a.name,
        path: a.path,
        content: res.content,
        truncated: res.truncated,
      })
    } catch (err) {
      setErrorTip(`预览失败：${String(err)}`)
    }
  }

  return (
    <div className="h-full flex flex-col overflow-hidden">
      <div className="px-5 py-3.5 border-b border-slate-800/80 bg-surface-900/60 flex items-center justify-between">
        <h2 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
          <Package className="w-4 h-4 text-sky-400" />
          工作产物中心（自动归档每次后台任务新建与修改的文件）
        </h2>
        <span className="text-xs text-slate-400">共 {artifacts.length} 个产物记录</span>
      </div>

      {/* Filter & Search Bar */}
      <div className="px-5 py-3 border-b border-slate-800/80 bg-surface-900/30 flex flex-wrap items-center gap-2.5">
        <div className="relative flex-1 min-w-[220px]">
          <Search className="w-3.5 h-3.5 text-slate-500 absolute left-3 top-2.5" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="搜索文件名、任务标题或路径（如 pelican_bike.html）..."
            className="w-full bg-surface-950 border border-slate-800 rounded-lg pl-8 pr-3 py-1.5 text-xs text-slate-200 focus:outline-none focus:border-sky-500"
          />
        </div>

        <div className="flex items-center gap-1.5">
          {KIND_FILTERS.map((f) => (
            <button
              key={f.id}
              type="button"
              onClick={() => setKindFilter(f.id)}
              className={`px-2.5 py-1 rounded-lg text-xs border transition-colors ${
                kindFilter === f.id
                  ? 'bg-sky-500/20 border-sky-500/50 text-sky-200'
                  : 'bg-surface-950 border-slate-800 text-slate-400 hover:text-slate-200'
              }`}
            >
              {f.label}
            </button>
          ))}
        </div>
      </div>

      {errorTip && (
        <div className="mx-5 mt-3 px-3 py-2 rounded-lg bg-rose-500/10 border border-rose-500/30 text-xs text-rose-200">
          {errorTip}
        </div>
      )}

      {/* Main Content + Optional Preview Drawer */}
      <div className="flex-1 flex overflow-hidden">
        <div className="flex-1 overflow-y-auto p-5 space-y-2.5">
          {filtered.length === 0 ? (
            <div className="h-full flex flex-col items-center justify-center text-center text-slate-500 py-16">
              <Package className="w-10 h-10 mb-3 opacity-40" />
              <p className="text-sm text-slate-400">暂无匹配的工作产物</p>
              <p className="text-xs text-slate-500 mt-1">
                当 Claude Code / Codex / Gemini CLI 等下层工作智能体新建或修改文件后，会自动归档到这里，一键打开或定位目录。
              </p>
            </div>
          ) : (
            filtered.map((a) => (
              <div
                key={a.id}
                className="p-3.5 rounded-xl bg-surface-900/60 border border-slate-800 hover:border-slate-700 flex items-center justify-between gap-4 transition-colors"
              >
                <div className="flex items-start gap-3 min-w-0 flex-1">
                  <div className="w-9 h-9 rounded-lg bg-surface-950 border border-slate-800 flex items-center justify-center shrink-0 mt-0.5">
                    <KindIcon kind={a.kind} />
                  </div>
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="text-xs font-semibold text-slate-100 truncate">{a.name}</span>
                      <span
                        className={`text-[10px] px-1.5 py-0.5 rounded ${
                          a.action === 'created'
                            ? 'bg-emerald-500/15 text-emerald-300'
                            : 'bg-amber-500/15 text-amber-300'
                        }`}
                      >
                        {a.action === 'created' ? '新建' : '修改'}
                      </span>
                      <span className="text-[10px] text-slate-500">{formatSize(a.size_bytes)}</span>
                      <span className="text-[10px] px-1.5 py-0.5 rounded bg-slate-800 text-slate-400">
                        {a.adapter}
                      </span>
                    </div>
                    <div className="text-[11px] text-slate-400 mt-0.5 truncate">
                      所属任务: <span className="text-slate-300">{a.task_title || a.task_id}</span>
                    </div>
                    <div className="text-[10px] font-mono text-slate-500 truncate mt-0.5" title={a.path}>
                      {a.path}
                    </div>
                  </div>
                </div>

                <div className="flex items-center gap-1.5 shrink-0">
                  <button
                    type="button"
                    onClick={() => handleOpen(a.path)}
                    className="px-2.5 py-1.5 rounded-lg bg-sky-600 hover:bg-sky-500 text-white text-xs flex items-center gap-1"
                  >
                    <ExternalLink className="w-3.5 h-3.5" />
                    打开
                  </button>
                  <button
                    type="button"
                    onClick={() => handleReveal(a.path)}
                    title="在资源管理器 / Finder 中定位"
                    className="px-2.5 py-1.5 rounded-lg bg-surface-800 hover:bg-surface-700 text-slate-200 border border-slate-700 text-xs flex items-center gap-1"
                  >
                    <FolderOpen className="w-3.5 h-3.5" />
                    定位
                  </button>
                  {a.kind !== 'image' && (
                    <button
                      type="button"
                      onClick={() => handlePreview(a)}
                      title="快速预览文本内容"
                      className="px-2.5 py-1.5 rounded-lg bg-surface-800 hover:bg-surface-700 text-slate-300 border border-slate-700 text-xs flex items-center gap-1"
                    >
                      <Eye className="w-3.5 h-3.5" />
                      预览
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => onDelete(a.id)}
                    title="移除该记录（不删磁盘文件）"
                    className="p-1.5 rounded-lg text-slate-500 hover:text-rose-400 hover:bg-slate-800"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            ))
          )}
        </div>

        {/* Inline Code/Text Preview Drawer */}
        {previewData && (
          <div className="w-[460px] border-l border-slate-800 bg-surface-950 flex flex-col overflow-hidden">
            <div className="px-4 py-2.5 border-b border-slate-800 flex items-center justify-between gap-2">
              <div className="min-w-0">
                <div className="text-xs font-semibold text-slate-100 truncate">{previewData.name}</div>
                <div className="text-[10px] font-mono text-slate-500 truncate">{previewData.path}</div>
              </div>
              <button
                type="button"
                onClick={() => setPreviewData(null)}
                className="p-1 text-slate-400 hover:text-slate-100"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <pre className="flex-1 overflow-auto p-4 text-[11px] font-mono text-slate-300 whitespace-pre-wrap break-all">
              {previewData.content}
            </pre>
          </div>
        )}
      </div>
    </div>
  )
}
