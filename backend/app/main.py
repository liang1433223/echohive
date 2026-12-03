from __future__ import annotations

import asyncio
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

import httpx
from fastapi import FastAPI, File, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from .agents.adapters.cli_adapters import _resolve_executable
from .agents.orchestrator import OrchestratorAgent
from .agents.worker_manager import WorkerManager
from .config import ConfigManager
from .mcp.client import McpManager
from .memory.store import MemoryStore
from .models import (
    AppConfig,
    ChatRequest,
    CreateMemoryRequest,
    CreatePipelineRequest,
    CreateScheduleRequest,
    CreateTaskRequest,
    FollowUpTaskRequest,
    McpServerConfig,
    ModelArtifactStatus,
    ScheduleItem,
    SpeakRequest,
    VoiceState,
    WorkerStatus,
    WorkerTask,
    WsEvent,
)
from .models_manager import ModelManager
from .scheduler import AutomationScheduler
from .updater import AppUpdater
from .voice.pipeline import VoicePipeline

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("echohive")


class ConnectionHub:
    def __init__(self):
        self._clients: Set[WebSocket] = set()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self._clients.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        self._clients.discard(ws)

    async def broadcast(self, event_type: str, payload: Dict[str, Any]) -> None:
        if not self._clients:
            return
        msg = WsEvent(type=event_type, payload=payload).model_dump_json()
        stale: List[WebSocket] = []
        for ws in list(self._clients):
            try:
                await ws.send_text(msg)
            except Exception:
                stale.append(ws)
        for ws in stale:
            self._clients.discard(ws)


config_manager = ConfigManager()
model_manager = ModelManager()
memory_store = MemoryStore()
mcp_manager = McpManager(config_manager=config_manager)
hub = ConnectionHub()
active_conversation_id: str = memory_store.ensure_conversation()


async def _on_worker_finished(task: WorkerTask) -> None:
    cfg = config_manager.get()
    if task.total_tokens > 0 or task.input_tokens > 0 or task.output_tokens > 0:
        memory_store.record_usage(
            role_type="worker",
            source_name=task.adapter,
            input_tokens=task.input_tokens,
            output_tokens=task.output_tokens,
            total_tokens=task.total_tokens,
            cost_usd=task.cost_usd,
            task_id=task.id,
        )
        await hub.broadcast("usage_updated", memory_store.get_usage_summary())

    if task.artifacts:
        memory_store.add_artifacts(task.artifacts)
        await hub.broadcast("artifacts_updated", {"task_id": task.id, "count": len(task.artifacts)})

    if cfg.memory.enabled and task.status == WorkerStatus.COMPLETED and task.result:
        art_note = f"（产物: {', '.join(a.name for a in task.artifacts[:5])}）" if task.artifacts else ""
        summary = f"后台任务「{task.title}」({task.adapter}) 已完成{art_note}：{task.result[:240]}"
        memory_store.add_memory(content=summary, category="task_summary", tags=[task.adapter], importance=3)

    if task.status == WorkerStatus.COMPLETED:
        voice_pipeline.play_cue("task_done")
        art_hint = f"，共生成/修改 {len(task.artifacts)} 个文件产物（如 {task.artifacts[0].name}），可在「工作产物」中一键打开" if task.artifacts else ""
        notice = f"后台工作智能体（{task.adapter}）已完成任务「{task.title}」{art_hint}。"
    elif task.status == WorkerStatus.FAILED:
        notice = f"后台工作智能体（{task.adapter}）执行任务「{task.title}」时遇到错误：{task.error[:120]}"
    else:
        return

    msg = memory_store.add_message(
        "assistant",
        notice,
        source="worker_event",
        related_task_id=task.id,
        conversation_id=active_conversation_id,
    )
    await hub.broadcast("chat_message", msg.model_dump())
    await hub.broadcast("conversations_updated", {})

    if cfg.orchestrator.auto_announce_worker_events and cfg.tts.auto_speak:
        asyncio.create_task(voice_pipeline.speak_async(notice))


async def _on_schedule_trigger(item: ScheduleItem) -> None:
    if item.action_type == "orchestrator_prompt":
        user_msg, assistant_msg = await orchestrator.handle_user_message(
            f"[定时巡检: {item.name}] {item.prompt}",
            source="worker_event",
            conversation_id=active_conversation_id,
        )
        await hub.broadcast("chat_message", user_msg.model_dump())
        await hub.broadcast("chat_message", assistant_msg.model_dump())
        await hub.broadcast("conversations_updated", {"active_id": active_conversation_id})
        cfg = config_manager.get()
        if cfg.orchestrator.auto_announce_worker_events and cfg.tts.auto_speak:
            asyncio.create_task(voice_pipeline.speak_async(assistant_msg.content))
    else:
        await worker_manager.dispatch_task(
            title=f"[定时] {item.name}",
            instruction=item.prompt,
            adapter=item.adapter,
            workspace=item.workspace or None,
        )
    await hub.broadcast("schedules_updated", {})


scheduler = AutomationScheduler(memory_store=memory_store, on_trigger=_on_schedule_trigger)


async def _on_update_progress(payload: Dict[str, Any]) -> None:
    await hub.broadcast("update_progress", payload)


app_updater = AppUpdater(on_progress=_on_update_progress)

worker_manager = WorkerManager(
    config_manager=config_manager,
    on_event=hub.broadcast,
    on_task_finished=_on_worker_finished,
    memory_store=memory_store,
)
orchestrator = OrchestratorAgent(
    config_manager=config_manager,
    memory_store=memory_store,
    worker_manager=worker_manager,
    mcp_manager=mcp_manager,
    scheduler=scheduler,
)


async def _on_voice_state(state: VoiceState, extra: Dict[str, Any]) -> None:
    await hub.broadcast("voice_state", {"state": state.value, **extra})


async def _on_audio_level(level: float) -> None:
    await hub.broadcast("audio_level", {"level": round(level, 3)})


async def _on_wake_detected(phrase: str) -> None:
    await hub.broadcast("wake_detected", {"phrase": phrase})


START_CALL_PHRASES = ("打电话", "开始通话", "接通电话", "语音通话", "开启通话", "打个电话", "连麦")
STOP_CALL_PHRASES = ("挂电话", "挂断电话", "挂断", "结束通话", "挂掉电话", "关闭通话", "退出通话")
SILENT_DISMISS_PHRASES = ("闭嘴", "安静", "别说了", "不要说了", "停止播报", "静音", "停一下", "别吵")
POLITE_DISMISS_PHRASES = (
    "退下吧",
    "退下",
    "先退下",
    "你退下吧",
    "你可以退下了",
    "没事了",
    "没什么事了",
    "好了没事了",
    "不用听了",
    "别听了",
    "不要听了",
    "先休息吧",
    "休息吧",
    "你休息吧",
    "待机吧",
    "去待机",
    "休眠吧",
    "进入休眠",
    "拜拜",
    "再见",
    "先这样吧",
    "好了可以了",
)


def _match_short_voice_command(text: str, phrases: tuple[str, ...], max_len: int = 14) -> bool:
    norm = re.sub(r"[，。！？、,.!?\s~～]+", "", text.strip())
    if not norm or len(norm) > max_len:
        return False
    return any(p in norm for p in phrases)


async def _on_voice_transcript(text: str) -> None:
    clean = text.strip()
    cfg = config_manager.get()

    # 1) Silent dismiss ("闭嘴 / 安静 / 别说了"): immediately go quiet & return strictly to standby
    if _match_short_voice_command(clean, SILENT_DISMISS_PHRASES):
        voice_pipeline.dismiss_to_standby(play_sound=True)
        user_msg = memory_store.add_message("user", clean, source="voice", conversation_id=active_conversation_id)
        reply = memory_store.add_message(
            "assistant",
            "（已静音退回待机，有事再喊唤醒词）",
            source="voice",
            conversation_id=active_conversation_id,
        )
        await hub.broadcast("chat_message", user_msg.model_dump())
        await hub.broadcast("chat_message", reply.model_dump())
        await hub.broadcast("conversations_updated", {})
        return

    # 2) Polite assistant dismiss ("退下吧 / 没事了 / 别听了 / 休息吧 / 再见"):
    #    exit listening & call mode immediately, give a brief polite goodbye, and return strictly to standby.
    if _match_short_voice_command(clean, POLITE_DISMISS_PHRASES):
        voice_pipeline.dismiss_to_standby(play_sound=True)
        user_msg = memory_store.add_message("user", clean, source="voice", conversation_id=active_conversation_id)
        reply = memory_store.add_message(
            "assistant",
            "好的，我先退下了，有事再叫我。",
            source="voice",
            conversation_id=active_conversation_id,
        )
        await hub.broadcast("chat_message", user_msg.model_dump())
        await hub.broadcast("chat_message", reply.model_dump())
        await hub.broadcast("conversations_updated", {})
        if cfg.tts.auto_speak:
            await voice_pipeline.speak_async(reply.content)
        return

    # 3) Hands-free voice command: Hang up call mode
    if _match_short_voice_command(clean, STOP_CALL_PHRASES, max_len=16):
        voice_pipeline.stop_call_mode()
        user_msg = memory_store.add_message("user", clean, source="voice", conversation_id=active_conversation_id)
        reply = memory_store.add_message(
            "assistant",
            "好的，通话已挂断，有事再喊我。",
            source="voice",
            conversation_id=active_conversation_id,
        )
        await hub.broadcast("chat_message", user_msg.model_dump())
        await hub.broadcast("chat_message", reply.model_dump())
        await hub.broadcast("conversations_updated", {})
        if cfg.tts.auto_speak:
            await voice_pipeline.speak_async(reply.content)
        return

    # 4) Hands-free voice command: Start continuous full-duplex call mode
    if _match_short_voice_command(clean, START_CALL_PHRASES, max_len=16):
        voice_pipeline.start_call_mode()
        user_msg = memory_store.add_message("user", clean, source="voice", conversation_id=active_conversation_id)
        reply = memory_store.add_message(
            "assistant",
            "实时语音通话已接通！接下来不用再喊唤醒词，直接说就行，说完喊退下吧或挂电话。",
            source="voice",
            conversation_id=active_conversation_id,
        )
        await hub.broadcast("chat_message", user_msg.model_dump())
        await hub.broadcast("chat_message", reply.model_dump())
        await hub.broadcast("conversations_updated", {})
        if cfg.tts.auto_speak:
            await voice_pipeline.speak_async(reply.content)
        return

    should_speak = cfg.tts.auto_speak
    speech_gen = voice_pipeline.current_speech_generation()
    stream_id = f"stream-{int(time.time() * 1000)}"

    async def on_token(delta: str) -> None:
        await hub.broadcast(
            "chat_stream_delta",
            {"stream_id": stream_id, "conversation_id": active_conversation_id, "delta": delta},
        )

    async def on_sentence(sentence: str) -> None:
        if should_speak:
            await voice_pipeline.enqueue_speech_sentence(sentence, gen=speech_gen)

    user_msg, assistant_msg = await orchestrator.handle_user_message_streaming(
        text,
        source="voice",
        conversation_id=active_conversation_id,
        on_token=on_token,
        on_sentence=on_sentence if should_speak else None,
    )
    await hub.broadcast("chat_stream_done", {"stream_id": stream_id})
    await hub.broadcast("chat_message", user_msg.model_dump())
    await hub.broadcast("chat_message", assistant_msg.model_dump())
    await hub.broadcast("conversations_updated", {})
    await hub.broadcast("usage_updated", memory_store.get_usage_summary())

    if should_speak:
        await voice_pipeline.finish_streaming_speech(speech_gen)
    else:
        voice_pipeline.reload_engines()


voice_pipeline = VoicePipeline(
    config_manager=config_manager,
    model_manager=model_manager,
    on_state_change=_on_voice_state,
    on_audio_level=_on_audio_level,
    on_transcript=_on_voice_transcript,
    on_wake_detected=_on_wake_detected,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    loop = asyncio.get_running_loop()
    voice_pipeline.start(loop)
    scheduler.start()
    asyncio.create_task(mcp_manager.refresh_all())
    yield
    scheduler.stop()
    voice_pipeline.stop()


app = FastAPI(title="EchoHive 灵犀智唤 Core Service", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await hub.connect(ws)
    try:
        # Push initial snapshot upon connect
        await ws.send_text(
            WsEvent(
                type="init_snapshot",
                payload={
                    "voice": voice_pipeline.status_snapshot(),
                    "active_workers": worker_manager.active_count(),
                },
            ).model_dump_json()
        )
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        hub.disconnect(ws)
    except Exception:
        hub.disconnect(ws)


@app.get("/api/health")
async def health():
    return {"ok": True, "service": "echohive-backend"}


@app.get("/api/status")
async def status():
    return {
        "voice": voice_pipeline.status_snapshot(),
        "active_workers": worker_manager.active_count(),
        "total_workers": len(worker_manager.list_tasks()),
        "memory_count": len(memory_store.list_memories(limit=500)),
    }


# --- Config ---
@app.get("/api/config")
async def get_config():
    return config_manager.get()


@app.put("/api/config")
async def put_config(cfg: AppConfig):
    saved = config_manager.update(cfg)
    voice_pipeline.reload_engines()
    await hub.broadcast("config_updated", saved.model_dump())
    return saved


@app.patch("/api/config")
async def patch_config(partial: Dict[str, Any]):
    saved = config_manager.patch(partial)
    voice_pipeline.reload_engines()
    await hub.broadcast("config_updated", saved.model_dump())
    return saved


class TestOrchestratorRequest(BaseModel):
    provider: str
    api_base: str
    api_key: str = ""
    model: str


@app.post("/api/orchestrator/test")
async def test_orchestrator_connection(req: TestOrchestratorRequest):
    """Test whether the top-level Orchestrator LLM endpoint & key are reachable."""
    t0 = time.monotonic()
    provider = req.provider.strip()
    api_base = req.api_base.strip().rstrip("/")
    api_key = req.api_key.strip()
    model = req.model.strip()

    if not api_base:
        return {"ok": False, "latency_ms": 0, "error": "API Base URL 不能为空"}
    if provider != "ollama" and not api_key:
        return {"ok": False, "latency_ms": 0, "error": "请先填写 API Key"}
    if not model:
        return {"ok": False, "latency_ms": 0, "error": "请填写模型名称"}

    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            if provider == "anthropic":
                url = f"{api_base}/v1/messages" if not api_base.endswith("/messages") else api_base
                headers = {
                    "Content-Type": "application/json",
                    "x-api-key": api_key,
                    "anthropic-version": "2023-06-01",
                }
                payload = {
                    "model": model,
                    "max_tokens": 16,
                    "messages": [{"role": "user", "content": "hi"}],
                }
                resp = await client.post(url, headers=headers, json=payload)
                resp.raise_for_status()
                data = resp.json()
                blocks = data.get("content", [])
                preview = next((b.get("text", "") for b in blocks if b.get("type") == "text"), "OK")
            else:
                url = f"{api_base}/chat/completions" if not api_base.endswith("/chat/completions") else api_base
                headers = {"Content-Type": "application/json"}
                if api_key:
                    headers["Authorization"] = f"Bearer {api_key}"
                payload = {
                    "model": model,
                    "max_tokens": 16,
                    "messages": [{"role": "user", "content": "hi"}],
                }
                resp = await client.post(url, headers=headers, json=payload)
                resp.raise_for_status()
                data = resp.json()
                preview = (
                    data.get("choices", [{}])[0]
                    .get("message", {})
                    .get("content", "OK")
                )

        latency_ms = int((time.monotonic() - t0) * 1000)
        return {"ok": True, "latency_ms": latency_ms, "reply_preview": str(preview).strip()[:60]}
    except httpx.HTTPStatusError as exc:
        latency_ms = int((time.monotonic() - t0) * 1000)
        body = exc.response.text[:180] if exc.response is not None else str(exc)
        return {
            "ok": False,
            "latency_ms": latency_ms,
            "error": f"HTTP {exc.response.status_code}: {body}",
        }
    except Exception as exc:
        latency_ms = int((time.monotonic() - t0) * 1000)
        return {"ok": False, "latency_ms": latency_ms, "error": str(exc)}


class TestWorkerRequest(BaseModel):
    adapter: str
    command: str = ""
    endpoint: str = ""
    api_key: str = ""
    model: str = ""


@app.post("/api/workers/test")
async def test_worker_connection(req: TestWorkerRequest):
    """Verify whether a worker adapter CLI exists & runs, or an HTTP agent endpoint is reachable."""
    t0 = time.monotonic()
    if req.adapter == "http_agent":
        endpoint = req.endpoint.strip()
        if not endpoint:
            return {"ok": False, "latency_ms": 0, "error": "未填写 HTTP Endpoint"}
        try:
            headers = {"Content-Type": "application/json"}
            if req.api_key:
                headers["Authorization"] = f"Bearer {req.api_key}"
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(
                    endpoint,
                    headers=headers,
                    json={
                        "model": req.model or "gpt-4o-mini",
                        "max_tokens": 12,
                        "messages": [{"role": "user", "content": "hi"}],
                    },
                )
                resp.raise_for_status()
            return {
                "ok": True,
                "latency_ms": int((time.monotonic() - t0) * 1000),
                "detail": f"HTTP 智能体连通 ({endpoint})",
            }
        except Exception as exc:
            return {"ok": False, "latency_ms": int((time.monotonic() - t0) * 1000), "error": str(exc)}

    cmd = req.command.strip() or {
        "claude_code": "claude",
        "codex_cli": "codex",
        "gemini_cli": "gemini",
    }.get(req.adapter, "")
    if not cmd:
        return {"ok": False, "latency_ms": 0, "error": "未填写可执行命令"}

    resolved = _resolve_executable(cmd)
    if not (shutil.which(resolved) or Path(resolved).exists()):
        return {
            "ok": False,
            "latency_ms": int((time.monotonic() - t0) * 1000),
            "error": f"未找到可执行文件: {cmd}（请确认已安装并加入 PATH）",
        }

    try:
        proc = await asyncio.create_subprocess_exec(
            resolved,
            "--version",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=8.0)
        version_text = out.decode("utf-8", errors="replace").strip().splitlines()
        first_line = version_text[0][:80] if version_text else "可用"
        return {
            "ok": True,
            "latency_ms": int((time.monotonic() - t0) * 1000),
            "detail": f"{resolved} ({first_line})",
        }
    except Exception as exc:
        return {
            "ok": False,
            "latency_ms": int((time.monotonic() - t0) * 1000),
            "error": f"找到路径 {resolved}，但检测执行失败: {exc}",
        }


# --- Conversations & Chat (Top-level Orchestrator) ---
class ConversationTitleRequest(BaseModel):
    title: str = "新对话"


@app.get("/api/conversations")
async def list_conversations():
    return {
        "active_id": active_conversation_id,
        "items": [c.model_dump() for c in memory_store.list_conversations(limit=80)],
    }


@app.post("/api/conversations")
async def create_conversation(req: ConversationTitleRequest):
    global active_conversation_id
    conv = memory_store.create_conversation(req.title)
    active_conversation_id = conv.id
    await hub.broadcast("conversations_updated", {"active_id": active_conversation_id})
    return conv.model_dump()


@app.post("/api/conversations/{conv_id}/activate")
async def activate_conversation(conv_id: str):
    global active_conversation_id
    active_conversation_id = memory_store.ensure_conversation(conv_id)
    return {"active_id": active_conversation_id}


@app.put("/api/conversations/{conv_id}")
async def rename_conversation(conv_id: str, req: ConversationTitleRequest):
    conv = memory_store.rename_conversation(conv_id, req.title)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    await hub.broadcast("conversations_updated", {"active_id": active_conversation_id})
    return conv.model_dump()


@app.delete("/api/conversations/{conv_id}")
async def delete_conversation(conv_id: str):
    global active_conversation_id
    ok = memory_store.delete_conversation(conv_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Conversation not found")
    active_conversation_id = memory_store.ensure_conversation()
    await hub.broadcast("conversations_updated", {"active_id": active_conversation_id})
    return {"ok": True, "active_id": active_conversation_id}


@app.get("/api/chat/history")
async def get_chat_history(limit: int = 80, conversation_id: Optional[str] = None):
    cid = conversation_id or active_conversation_id
    return [m.model_dump() for m in memory_store.list_messages(limit=limit, conversation_id=cid)]


@app.delete("/api/chat/history")
async def clear_chat_history(conversation_id: Optional[str] = None):
    cid = conversation_id or active_conversation_id
    memory_store.clear_messages(conversation_id=cid)
    await hub.broadcast("conversations_updated", {"active_id": active_conversation_id})
    return {"ok": True}


@app.post("/api/chat")
async def post_chat(req: ChatRequest):
    global active_conversation_id
    if not req.text.strip():
        raise HTTPException(status_code=400, detail="消息不能为空")
    cid = memory_store.ensure_conversation(req.conversation_id or active_conversation_id)
    active_conversation_id = cid

    cfg = config_manager.get()
    should_speak = req.speak_reply if req.speak_reply is not None else (cfg.tts.auto_speak and req.source == "voice")
    speech_gen = voice_pipeline.interrupt_speaking() if should_speak else voice_pipeline.current_speech_generation()
    stream_id = f"stream-{int(time.time() * 1000)}"

    async def on_token(delta: str) -> None:
        await hub.broadcast("chat_stream_delta", {"stream_id": stream_id, "conversation_id": cid, "delta": delta})

    async def on_sentence(sentence: str) -> None:
        if should_speak:
            await voice_pipeline.enqueue_speech_sentence(sentence, gen=speech_gen)

    user_msg, assistant_msg = await orchestrator.handle_user_message_streaming(
        req.text,
        source=req.source,
        conversation_id=cid,
        on_token=on_token,
        on_sentence=on_sentence if should_speak else None,
    )
    await hub.broadcast("chat_stream_done", {"stream_id": stream_id})
    await hub.broadcast("chat_message", user_msg.model_dump())
    await hub.broadcast("chat_message", assistant_msg.model_dump())
    await hub.broadcast("conversations_updated", {"active_id": active_conversation_id})
    await hub.broadcast("usage_updated", memory_store.get_usage_summary())

    if should_speak:
        await voice_pipeline.finish_streaming_speech(speech_gen)

    return {"user": user_msg.model_dump(), "assistant": assistant_msg.model_dump()}


# --- Workers (Bottom-layer Execution Agents) ---
@app.get("/api/tasks")
async def list_tasks():
    return [t.model_dump() for t in worker_manager.list_tasks()]


@app.post("/api/tasks")
async def create_task(req: CreateTaskRequest):
    try:
        task = await worker_manager.dispatch_task(
            title=req.title,
            instruction=req.instruction,
            adapter=req.adapter,
            workspace=req.workspace,
        )
        return task.model_dump()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/tasks/{task_id}")
async def get_task(task_id: str):
    task = worker_manager.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    return task.model_dump()


@app.post("/api/tasks/{task_id}/cancel")
async def cancel_task(task_id: str):
    task = await worker_manager.cancel_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    return task.model_dump()


@app.delete("/api/tasks/{task_id}")
async def delete_task(task_id: str):
    ok = worker_manager.delete_task(task_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Task not found")
    return {"ok": True}


@app.post("/api/tasks/{task_id}/approve")
async def approve_task(task_id: str):
    task = await worker_manager.approve_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    return task.model_dump()


@app.post("/api/tasks/{task_id}/reject")
async def reject_task(task_id: str):
    task = await worker_manager.reject_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    return task.model_dump()


@app.post("/api/tasks/{task_id}/followup")
async def followup_task(task_id: str, req: FollowUpTaskRequest):
    if not req.instruction.strip():
        raise HTTPException(status_code=400, detail="追加指令不能为空")
    try:
        task = await worker_manager.followup_task(task_id, req.instruction)
        return task.model_dump()
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


# --- Pipelines (多步骤接力流水线) ---
@app.get("/api/pipelines")
async def list_pipelines():
    return [p.model_dump() for p in worker_manager.list_pipelines()]


@app.post("/api/pipelines")
async def create_pipeline(req: CreatePipelineRequest):
    try:
        pipe = await worker_manager.dispatch_pipeline(
            name=req.name,
            steps=req.steps,
            workspace=req.workspace,
        )
        return pipe.model_dump()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


# --- MCP Tools ---
@app.get("/api/mcp/servers")
async def list_mcp_servers():
    return mcp_manager.get_server_status()


@app.post("/api/mcp/servers")
async def add_mcp_server(srv: McpServerConfig):
    cfg = config_manager.get()
    cfg.mcp.servers = [s for s in cfg.mcp.servers if s.id != srv.id] + [srv]
    config_manager.update(cfg)
    status = await mcp_manager.refresh_server(srv.id)
    return status


@app.post("/api/mcp/servers/{server_id}/refresh")
async def refresh_mcp_server(server_id: str):
    try:
        return await mcp_manager.refresh_server(server_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.delete("/api/mcp/servers/{server_id}")
async def delete_mcp_server(server_id: str):
    cfg = config_manager.get()
    cfg.mcp.servers = [s for s in cfg.mcp.servers if s.id != server_id]
    config_manager.update(cfg)
    return {"ok": True}


# --- Schedules (定时巡检自动化) ---
@app.get("/api/schedules")
async def list_schedules():
    return [s.model_dump() for s in memory_store.list_schedules()]


@app.post("/api/schedules")
async def create_schedule(req: CreateScheduleRequest):
    if not req.prompt.strip():
        raise HTTPException(status_code=400, detail="定时任务指令不能为空")
    item = scheduler.create(req)
    await hub.broadcast("schedules_updated", {})
    return item.model_dump()


@app.post("/api/schedules/{schedule_id}/toggle")
async def toggle_schedule(schedule_id: str):
    item = scheduler.toggle(schedule_id)
    if not item:
        raise HTTPException(status_code=404, detail="Schedule not found")
    await hub.broadcast("schedules_updated", {})
    return item.model_dump()


@app.post("/api/schedules/{schedule_id}/run-now")
async def run_schedule_now(schedule_id: str):
    item = await scheduler.run_now(schedule_id)
    if not item:
        raise HTTPException(status_code=404, detail="Schedule not found")
    await hub.broadcast("schedules_updated", {})
    return item.model_dump()


@app.delete("/api/schedules/{schedule_id}")
async def delete_schedule(schedule_id: str):
    ok = memory_store.delete_schedule(schedule_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Schedule not found")
    await hub.broadcast("schedules_updated", {})
    return {"ok": True}


# --- Memory ---
@app.get("/api/memories")
async def list_memories(q: str = "", limit: int = 100):
    items = memory_store.recall(q, limit=limit) if q.strip() else memory_store.list_memories(limit=limit)
    return [m.model_dump() for m in items]


@app.post("/api/memories")
async def create_memory(req: CreateMemoryRequest):
    item = memory_store.add_memory(
        content=req.content,
        category=req.category,
        tags=req.tags,
        importance=req.importance,
    )
    return item.model_dump()


@app.put("/api/memories/{memory_id}")
async def update_memory(memory_id: str, req: CreateMemoryRequest):
    item = memory_store.update_memory(
        memory_id=memory_id,
        content=req.content,
        category=req.category,
        tags=req.tags,
        importance=req.importance,
    )
    if not item:
        raise HTTPException(status_code=404, detail="Memory not found")
    return item.model_dump()


@app.delete("/api/memories/{memory_id}")
async def delete_memory(memory_id: str):
    ok = memory_store.delete_memory(memory_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Memory not found")
    return {"ok": True}


# --- Token Usage ---
@app.get("/api/usage")
async def get_usage():
    return memory_store.get_usage_summary()


@app.delete("/api/usage")
async def clear_usage():
    memory_store.clear_usage()
    summary = memory_store.get_usage_summary()
    await hub.broadcast("usage_updated", summary)
    return summary


# --- Task Artifacts (工作产物) ---
@app.get("/api/artifacts")
async def list_artifacts(task_id: str = "", q: str = "", limit: int = 120):
    return [a.model_dump() for a in memory_store.list_artifacts(task_id=task_id, query=q, limit=limit)]


@app.delete("/api/artifacts/{artifact_id}")
async def delete_artifact_record(artifact_id: str):
    ok = memory_store.delete_artifact(artifact_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Artifact not found")
    return {"ok": True}


class ArtifactPathRequest(BaseModel):
    path: str


@app.post("/api/artifacts/open")
async def open_artifact(req: ArtifactPathRequest):
    p = Path(req.path).expanduser()
    if not p.exists():
        raise HTTPException(status_code=404, detail=f"文件不存在: {p}")
    try:
        if sys.platform == "win32":
            os.startfile(str(p))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(p)])
        else:
            subprocess.Popen(["xdg-open", str(p)])
        return {"ok": True}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"打开失败: {exc}")


@app.post("/api/artifacts/reveal")
async def reveal_artifact(req: ArtifactPathRequest):
    p = Path(req.path).expanduser()
    if not p.exists():
        raise HTTPException(status_code=404, detail=f"文件不存在: {p}")
    try:
        if sys.platform == "win32":
            subprocess.Popen(["explorer", f"/select,{str(p)}"])
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", str(p)])
        else:
            subprocess.Popen(["xdg-open", str(p.parent)])
        return {"ok": True}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"定位目录失败: {exc}")


@app.get("/api/artifacts/preview")
async def preview_artifact(path: str):
    p = Path(path).expanduser()
    if not p.is_file():
        raise HTTPException(status_code=404, detail="文件不存在")
    if p.stat().st_size > 2 * 1024 * 1024:
        return {"path": str(p), "truncated": True, "content": "(文件超过 2MB，请点击「打开」用系统应用查看)"}
    try:
        text = p.read_text(encoding="utf-8", errors="replace")
        truncated = len(text) > 30000
        return {"path": str(p), "truncated": truncated, "content": text[:30000]}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"读取预览失败: {exc}")


# --- Voice & Offline Models ---
@app.get("/api/voice/status")
async def voice_status():
    return voice_pipeline.status_snapshot()


@app.get("/api/voice/devices")
async def voice_devices():
    return voice_pipeline.list_input_devices()


@app.get("/api/voice/voices")
async def voice_list():
    return [v.model_dump() for v in voice_pipeline.tts_engine.list_voices()]


@app.post("/api/voice/speak")
async def voice_speak(req: SpeakRequest):
    asyncio.create_task(voice_pipeline.speak_async(req.text, req.voice_id, req.speed))
    return {"ok": True}


@app.post("/api/voice/stop")
async def voice_stop():
    voice_pipeline.interrupt_speaking()
    return {"ok": True}


@app.post("/api/voice/call/start")
async def voice_call_start():
    return voice_pipeline.start_call_mode()


@app.post("/api/voice/call/stop")
async def voice_call_stop():
    return voice_pipeline.stop_call_mode()


@app.post("/api/voice/dismiss")
async def voice_dismiss():
    return voice_pipeline.dismiss_to_standby(play_sound=True)


@app.post("/api/voice/interrupt")
async def voice_interrupt():
    voice_pipeline.interrupt_speaking()
    return {"ok": True}


@app.post("/api/voice/wake")
async def voice_wake():
    voice_pipeline.trigger_wake("手动/快捷键唤醒")
    return {"ok": True}


@app.post("/api/voice/ptt/start")
async def voice_ptt_start():
    voice_pipeline.start_push_to_talk()
    return {"ok": True}


@app.post("/api/voice/ptt/stop")
async def voice_ptt_stop():
    voice_pipeline.stop_push_to_talk()
    return {"ok": True}


@app.post("/api/voice/reload")
async def voice_reload():
    return voice_pipeline.reload_engines()


class MicTestRequest(BaseModel):
    duration_sec: float = 3.0


@app.post("/api/voice/test-mic")
async def voice_test_mic(req: MicTestRequest):
    return await voice_pipeline.run_mic_test(duration_sec=req.duration_sec)


@app.post("/api/voice/test-mic/playback")
async def voice_test_mic_playback():
    ok = await voice_pipeline.playback_last_test_audio()
    if not ok:
        raise HTTPException(status_code=404, detail="暂无可回放的测试录音，请先点击开始测试")
    return {"ok": True}


@app.get("/api/models")
async def list_models():
    return [m.model_dump() for m in model_manager.list_status()]


@app.get("/api/models/info")
async def models_info():
    return {"models_dir": str(model_manager.models_dir)}


class ImportModelPathRequest(BaseModel):
    path: str


@app.post("/api/models/{model_id}/import-path")
async def import_model_path(model_id: str, req: ImportModelPathRequest):
    if not req.path.strip():
        raise HTTPException(status_code=400, detail="请提供本地压缩包或模型文件夹路径")
    try:
        st = await asyncio.to_thread(model_manager.import_from_path, model_id, Path(req.path.strip()))
        snap = voice_pipeline.reload_engines()
        await hub.broadcast("model_progress", st.model_dump())
        await hub.broadcast("voice_reloaded", snap)
        return st.model_dump()
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"导入失败: {exc}")


@app.post("/api/models/{model_id}/import-file")
async def import_model_file(model_id: str, file: UploadFile = File(...)):
    suffix = "".join(Path(file.filename or "model.tar.bz2").suffixes) or ".tar.bz2"
    tmp_dir = Path(tempfile.mkdtemp(prefix="echohive_upload_"))
    tmp_path = tmp_dir / f"upload{suffix}"
    try:
        with tmp_path.open("wb") as f:
            shutil.copyfileobj(file.file, f)
        st = await asyncio.to_thread(model_manager.import_from_path, model_id, tmp_path)
        snap = voice_pipeline.reload_engines()
        await hub.broadcast("model_progress", st.model_dump())
        await hub.broadcast("voice_reloaded", snap)
        return st.model_dump()
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"导入失败: {exc}")
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


@app.post("/api/models/{model_id}/download")
async def download_model(model_id: str):
    loop = asyncio.get_running_loop()

    def on_progress(st: ModelArtifactStatus):
        asyncio.run_coroutine_threadsafe(hub.broadcast("model_progress", st.model_dump()), loop)

    def on_complete(_mid: str):
        snap = voice_pipeline.reload_engines()
        asyncio.run_coroutine_threadsafe(hub.broadcast("voice_reloaded", snap), loop)

    try:
        st = await model_manager.start_download(model_id, on_progress=on_progress, on_complete=on_complete)
        return st.model_dump()
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.delete("/api/models/{model_id}")
async def delete_model(model_id: str):
    ok = model_manager.delete_model(model_id)
    voice_pipeline.reload_engines()
    return {"ok": ok}


# --- GitHub In-App Updater ---
@app.get("/api/update/check")
async def check_update():
    return await app_updater.check_for_updates()


@app.post("/api/update/apply")
async def apply_update():
    asyncio.create_task(app_updater.apply_update())
    return {"ok": True, "message": "已开始更新，请查看进度提示"}
