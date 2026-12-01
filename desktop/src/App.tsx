import React, { useState } from 'react'
import {
  Brain,
  Clock,
  Cpu,
  MessageSquare,
  Mic,
  Package,
  Radio,
  Settings,
  Sparkles,
} from 'lucide-react'
import { useBackend } from './hooks/useBackend'
import { FloatingOrb } from './components/FloatingOrb'
import { ChatPanel } from './components/ChatPanel'
import { WorkersPanel } from './components/WorkersPanel'
import { ArtifactsPanel } from './components/ArtifactsPanel'
import { AutomationPanel } from './components/AutomationPanel'
import { VoicePanel } from './components/VoicePanel'
import { MemoryPanel } from './components/MemoryPanel'
import { SettingsPanel } from './components/SettingsPanel'

type Tab = 'chat' | 'workers' | 'artifacts' | 'automation' | 'voice' | 'memory' | 'settings'

export const App: React.FC = () => {
  const isOrbRoute = window.location.hash === '#orb'
  const [tab, setTab] = useState<Tab>('chat')
  const backend = useBackend()

  if (isOrbRoute) {
    return (
      <FloatingOrb
        state={backend.voiceStatus.state}
        audioLevel={backend.audioLevel}
        activeWorkers={backend.activeWorkerCount}
        lastWakePhrase={backend.lastWakePhrase}
        onWake={() => {
          backend.triggerWake()
        }}
        onOpenMain={() => {
          window.echohive?.openMain()
        }}
      />
    )
  }

  const navItems: { id: Tab; label: string; icon: React.ReactNode; badge?: number }[] = [
    { id: 'chat', label: '主脑对话', icon: <MessageSquare className="w-4 h-4" /> },
    {
      id: 'workers',
      label: '工作智能体',
      icon: <Cpu className="w-4 h-4" />,
      badge: backend.activeWorkerCount,
    },
    {
      id: 'artifacts',
      label: '工作产物',
      icon: <Package className="w-4 h-4" />,
      badge: backend.artifacts.length,
    },
    {
      id: 'automation',
      label: '定时自动化',
      icon: <Clock className="w-4 h-4" />,
      badge: backend.schedules.length,
    },
    { id: 'voice', label: '唤醒与音色', icon: <Mic className="w-4 h-4" /> },
    {
      id: 'memory',
      label: '记忆模式',
      icon: <Brain className="w-4 h-4" />,
      badge: backend.memories.length,
    },
    { id: 'settings', label: '系统设置', icon: <Settings className="w-4 h-4" /> },
  ]

  return (
    <div className="h-screen w-screen flex bg-surface-950 text-slate-100 overflow-hidden">
      {/* Left Sidebar */}
      <aside className="w-56 bg-surface-900 border-r border-slate-800/80 flex flex-col justify-between p-3.5">
        <div>
          <div className="flex items-center gap-2.5 px-2 py-2 mb-4">
            <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-sky-500 to-violet-600 flex items-center justify-center shadow-lg">
              <Sparkles className="w-5 h-5 text-white" />
            </div>
            <div>
              <div className="text-sm font-bold tracking-wide text-slate-100">灵犀智唤</div>
              <div className="text-[10px] text-slate-400">EchoHive Multi-Agent</div>
            </div>
          </div>

          <nav className="space-y-1">
            {navItems.map((item) => {
              const active = tab === item.id
              return (
                <button
                  key={item.id}
                  onClick={() => setTab(item.id)}
                  className={`w-full flex items-center justify-between px-3 py-2.5 rounded-xl text-xs font-medium transition-colors ${
                    active
                      ? 'bg-sky-500/15 text-sky-300 border border-sky-500/30'
                      : 'text-slate-400 hover:bg-surface-800 hover:text-slate-200 border border-transparent'
                  }`}
                >
                  <span className="flex items-center gap-2.5">
                    {item.icon}
                    {item.label}
                  </span>
                  {item.badge !== undefined && item.badge > 0 && (
                    <span className="px-1.5 py-0.5 rounded-full bg-slate-800 text-slate-300 text-[10px]">
                      {item.badge}
                    </span>
                  )}
                </button>
              )
            })}
          </nav>
        </div>

        {/* Bottom Status Card */}
        <div className="space-y-2">
          <button
            onClick={() => window.echohive?.toggleOrb()}
            className="w-full py-2 px-3 rounded-xl bg-surface-800 hover:bg-surface-700 border border-slate-700/70 text-xs text-slate-200 flex items-center justify-center gap-1.5 transition-colors"
          >
            <Radio className="w-3.5 h-3.5 text-sky-400" />
            切换悬浮唤醒球
          </button>

          <div className="p-2.5 rounded-xl bg-surface-950/80 border border-slate-800 text-[11px] space-y-1">
            <div className="flex items-center justify-between text-slate-300 font-medium">
              <span>Token 用量统计</span>
              <button
                type="button"
                onClick={() => backend.clearUsage()}
                title="清零统计"
                className="text-[10px] text-slate-500 hover:text-rose-400"
              >
                清零
              </button>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-slate-400">对话主脑</span>
              <span className="font-mono text-sky-300">
                {backend.usage.orchestrator.total_tokens.toLocaleString()}
              </span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-slate-400">工作智能体</span>
              <span className="font-mono text-amber-300">
                {backend.usage.worker.total_tokens.toLocaleString()}
              </span>
            </div>
            <div className="flex items-center justify-between pt-1 border-t border-slate-800/80">
              <span className="text-slate-400">合计 Tokens</span>
              <span className="font-mono text-emerald-300 font-semibold">
                {backend.usage.grand_total_tokens.toLocaleString()}
              </span>
            </div>
          </div>

          <div className="p-2.5 rounded-xl bg-surface-950/80 border border-slate-800 text-[11px] space-y-1">
            <div className="flex items-center justify-between">
              <span className="text-slate-400">本地服务</span>
              <span className={backend.connected ? 'text-emerald-400' : 'text-rose-400'}>
                {backend.connected ? '● 已连接' : '● 未连接'}
              </span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-slate-400">快捷键唤醒</span>
              <span className="font-mono text-slate-300">Ctrl+Shift+Space</span>
            </div>
          </div>
        </div>
      </aside>

      {/* Main Content */}
      <main className="flex-1 overflow-hidden">
        {tab === 'chat' && (
          <ChatPanel
            conversations={backend.conversations}
            activeConversationId={backend.activeConversationId}
            messages={backend.messages}
            voiceStatus={backend.voiceStatus}
            audioLevel={backend.audioLevel}
            sending={backend.sendingChat}
            activeWorkers={backend.activeWorkerCount}
            onSelectConversation={backend.selectConversation}
            onCreateConversation={backend.createConversation}
            onDeleteConversation={backend.deleteConversation}
            onSend={backend.sendChat}
            onClear={backend.clearHistory}
            onWake={backend.triggerWake}
            onStartPtt={backend.startPtt}
            onStopPtt={backend.stopPtt}
            onSpeak={(t) => backend.speakText(t)}
            onStopSpeak={backend.stopSpeaking}
          />
        )}

        {tab === 'workers' && (
          <WorkersPanel
            tasks={backend.tasks}
            pipelines={backend.pipelines}
            defaultAdapter={backend.config?.workers.default_adapter || 'claude_code'}
            defaultWorkspace={backend.config?.workers.default_workspace || ''}
            onCreateTask={backend.createTask}
            onCancelTask={backend.cancelTask}
            onDeleteTask={backend.deleteTask}
            onApproveTask={backend.approveTask}
            onRejectTask={backend.rejectTask}
            onFollowupTask={backend.followupTask}
            onCreatePipeline={backend.createPipeline}
            onOpenArtifact={backend.openArtifact}
            onRevealArtifact={backend.revealArtifact}
          />
        )}

        {tab === 'artifacts' && (
          <ArtifactsPanel
            artifacts={backend.artifacts}
            onOpen={backend.openArtifact}
            onReveal={backend.revealArtifact}
            onPreview={backend.previewArtifact}
            onDelete={backend.deleteArtifact}
          />
        )}

        {tab === 'automation' && (
          <AutomationPanel
            schedules={backend.schedules}
            defaultAdapter={backend.config?.workers.default_adapter || 'claude_code'}
            defaultWorkspace={backend.config?.workers.default_workspace || ''}
            onCreate={backend.createSchedule}
            onToggle={backend.toggleSchedule}
            onRunNow={backend.runScheduleNow}
            onDelete={backend.deleteSchedule}
          />
        )}

        {tab === 'voice' && backend.config && (
          <VoicePanel
            config={backend.config}
            voices={backend.voices}
            audioDevices={backend.audioDevices}
            audioLevel={backend.audioLevel}
            models={backend.models}
            voiceStatus={backend.voiceStatus}
            onSaveConfig={backend.saveConfig}
            onSpeak={backend.speakText}
            onTestMic={backend.testMic}
            onPlaybackMicTest={backend.playbackMicTest}
            onDownloadModel={backend.downloadModel}
            onImportModelPath={backend.importModelPath}
            onImportModelFile={backend.importModelFile}
            onDeleteModel={backend.deleteModel}
          />
        )}

        {tab === 'memory' && backend.config && (
          <MemoryPanel
            config={backend.config}
            memories={backend.memories}
            onSaveConfig={backend.saveConfig}
            onAddMemory={backend.addMemory}
            onUpdateMemory={backend.updateMemory}
            onDeleteMemory={backend.deleteMemory}
          />
        )}

        {tab === 'settings' && backend.config && (
          <SettingsPanel
            config={backend.config}
            mcpServers={backend.mcpServers}
            onSaveConfig={backend.saveConfig}
            onTestOrchestrator={backend.testOrchestrator}
            onTestWorker={backend.testWorker}
            onAddMcpServer={backend.addMcpServer}
            onRefreshMcpServer={backend.refreshMcpServer}
            onDeleteMcpServer={backend.deleteMcpServer}
          />
        )}
      </main>
    </div>
  )
}

export default App
