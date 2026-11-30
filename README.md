# 灵犀智唤 (EchoHive)

跨平台（Windows / macOS）纯离线语音唤醒与分层多智能体协作桌面应用（Electron + React + Python FastAPI + Sherpa-ONNX）。

> **核心理念**：上层「对话主智能体」负责自然语音交流、记忆管理与任务协调；下层「工作智能体（Claude Code / Codex / Gemini CLI / HTTP Agent）」在后台异步执行耗时任务——**日常聊天绝不打断正在干活的智能体，随时可语音询问进度，完成后自动汇报。**

## 界面预览

### 1. 主脑对话与实时语音唤醒
支持自定义中文唤醒词实时监听（`listening_wake`）、按住说话、手动唤醒、全局快捷键 `Ctrl+Shift+Space`、透明置顶悬浮唤醒球，以及左下角实时 **Token 用量统计**（分别统计对话主脑与工作智能体消耗）。

![主脑对话界面](docs/screenshots/01-chat.png)

### 2. 下层工作智能体协作中心
支持并行派发任务给本地 **Claude Code CLI**、**Codex CLI**、**Gemini CLI**、自定义命令行或 HTTP/Ollama 智能体；实时展示清晰可读的执行日志、进度摘要、单任务 Token 消耗与最终结果。

![下层工作智能体协作中心](docs/screenshots/02-workers.png)

### 3. 纯离线多音色 TTS 与离线模型管理
内置 7 种精选 Sherpa-ONNX `AISHELL3` 离线神经网络男女音色 + 系统本地离线音色（即选即试听）；支持在线下载或直接导入本地离线模型压缩包/文件夹（唤醒词 `kws-zh`、语音识别 `asr-sensevoice`、多音色合成 `tts-aishell3`）。

![离线多音色与模型管理](docs/screenshots/03-voice.png)

### 4. 国内主流大模型一键模板与连通性检测
内置 **DeepSeek、通义千问、智谱 GLM、Kimi、豆包 Ark、硅基流动、MiniMax、阶跃星辰、本地 Ollama、Claude、OpenAI** 一键配置模板，点选厂商后填入 API Key 并点击 **「检测连接」** 即可验证连通性与延迟。

![系统设置与厂商模板](docs/screenshots/04-settings.png)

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

> 详细图文步骤与实战案例（如「语音唤醒让后台 Claude Code 画一个鹈鹕骑单车」），请查看 **[完整使用教程 GUIDE.md](GUIDE.md)**。

### 方式一：直接下载桌面成品安装包（推荐）

前往 [GitHub Releases](https://github.com/liang1433223/echohive/releases) 下载对应平台版本（均已内置独立 Python 语音与多智能体后端，无需手动安装 Python 或 Node.js）：
- **Windows**：
  - `EchoHive Setup x.x.x.exe`（Windows 安装版）
  - `EchoHive-x.x.x-Windows-Portable.exe`（Windows 绿色便携版）
- **macOS (Apple Silicon arm64)**：
  - `EchoHive-x.x.x-macOS-arm64.dmg`（拖入 Applications 即可）
  - `EchoHive-x.x.x-macOS-arm64.zip`
  - 首次打开未签名包如提示“无法验证开发者”，可执行：`xattr -cr /Applications/EchoHive.app`

### 方式二：源码运行或本地自行打包

```powershell
# Windows 一键源码启动 / 本地打包 EXE
.\start.ps1
.\build-exe.ps1
```

```bash
# macOS 一键源码启动 / 本地打包 DMG
chmod +x start.sh build-mac.sh backend/build_backend.sh
./start.sh
./build-mac.sh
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

## 开源协议与商业授权

本项目采用 **GNU Affero General Public License v3.0 (AGPL-3.0)** 与 **商业许可** 双重授权模式：

- **个人学习与开源使用**：可免费使用、修改和分发本项目，但需严格遵守 [AGPL-3.0](LICENSE) 协议条款（任何基于本项目的修改、衍生作品或网络服务部署均须以 AGPL-3.0 协议完整开源并保留原作者版权声明）。
- **商业闭源授权**：如需将本项目用于商业产品、闭源集成、去除版权标识或提供商业化服务而不受 AGPL-3.0 开源义务约束，请通过 GitHub Issues 或邮件联系作者获取正式商业授权许可。
