# 灵犀智唤 (EchoHive)

Windows 纯离线语音唤醒与分层多智能体协作桌面应用（Electron + React + Python FastAPI + Sherpa-ONNX）。

## 核心架构

- **上层：对话主智能体 (Orchestrator)**
  - 支持 OpenAI 兼容协议（DeepSeek / OpenAI / Qwen / 代理）、Anthropic 原生协议、本地 Ollama。
  - 负责自然语音/文字对话、转达指令、任务协调与进度汇报。
  - **绝不随意打断后台工作智能体**：日常聊天与后台任务完全解耦，只有当你明确要求停止/取消时才会终止下层任务。
- **下层：工作智能体协作层 (Worker Agents)**
  - 内置适配器：`Claude Code CLI`、`Codex CLI`、`Gemini CLI`、`自定义 PowerShell 命令`、`HTTP/Ollama 智能体`。
  - 异步并发执行、实时终端日志流式推送、完成后自动写入长期记忆并可语音播报汇报。
- **纯离线语音引擎**
  - **自定义唤醒词**：基于 `Sherpa-ONNX KWS` + `pypinyin`，任意输入中文唤醒词即时生效，无需重新训练。
  - **离线语音识别 (ASR)**：基于 `Sherpa-ONNX SenseVoice`，支持中英多语种高速本地 CPU 识别。
  - **离线多音色合成 (TTS)**：内置 Windows SAPI5 离线音色即开即用，一键下载 `AISHELL3` 后解锁 174 种离线神经网络音色。
- **记忆模式**
  - SQLite 本地持久化对话历史与长期记忆，支持中英文关键词召回、手动增删与后台任务摘要自动归档。
- **Windows 桌面形态**
  - 系统托盘常驻 + 置顶透明**悬浮唤醒球**（实时音频波形 + 后台运行任务角标）+ 全局唤醒快捷键 `Ctrl+Shift+Space`。

## 快速启动

```powershell
.\start.ps1
```

或在开发模式分别运行：

```powershell
# 1. 启动 Python 核心服务
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 18765

# 2. 启动 Electron 桌面端
cd desktop
npm run start
```

## 开源协议

本项目基于 [MIT License](LICENSE) 开源。
