from __future__ import annotations

import json
import logging
import re
from typing import Any, Callable, Coroutine, Dict, List, Optional, Tuple

import httpx

from ..config import ConfigManager
from ..memory.store import MemoryStore
from ..models import ChatMessage, CreateScheduleRequest, PipelineStepSpec
from ..voice.tts import split_sentences_for_streaming
from .worker_manager import WorkerManager

TokenCb = Callable[[str], Coroutine[Any, Any, None]]
SentenceCb = Callable[[str], Coroutine[Any, Any, None]]

logger = logging.getLogger(__name__)

OPENAI_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "dispatch_worker_task",
            "description": (
                "【谨慎调用】将编码、文件修改、调研或系统任务委派给后台工作智能体（Claude Code / Codex / Gemini CLI / HTTP Agent）。"
                "重要规则：当用户只是聊天、咨询、提出初步想法或首次描述需求时，严禁直接调用本工具！必须先与用户讨论并简述计划、询问是否派发；"
                "仅当用户已明确确认（如“好/可以/开始/执行吧”）或明确要求“直接/立刻派发执行”时才可调用。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "简短的任务标题"},
                    "instruction": {"type": "string", "description": "发给工作智能体的详细明确指令"},
                    "adapter": {
                        "type": "string",
                        "enum": ["claude_code", "codex_cli", "gemini_cli", "custom_cli", "http_agent"],
                        "description": "可选，指定使用的工作智能体，默认使用系统配置",
                    },
                    "workspace": {"type": "string", "description": "可选，工作目录绝对路径"},
                },
                "required": ["title", "instruction"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_worker_tasks",
            "description": "查看当前所有后台工作智能体任务的状态与进度。",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_worker_task_detail",
            "description": "查询指定后台工作任务的详细输出日志和最终结果。",
            "parameters": {
                "type": "object",
                "properties": {
                    "task_id": {"type": "string", "description": "任务 ID，如 task-xxxx"}
                },
                "required": ["task_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "cancel_worker_task",
            "description": "仅在用户明确要求停止或取消某个后台任务时调用，用于终止该工作智能体。",
            "parameters": {
                "type": "object",
                "properties": {
                    "task_id": {"type": "string", "description": "要取消的任务 ID"}
                },
                "required": ["task_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "save_memory",
            "description": "将用户的偏好、常用目录、关键事实或长期约定保存到长期记忆库中。",
            "parameters": {
                "type": "object",
                "properties": {
                    "content": {"type": "string", "description": "要记住的内容"},
                    "category": {
                        "type": "string",
                        "enum": ["preference", "fact", "project", "note"],
                        "description": "记忆分类",
                    },
                    "tags": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "关键词标签",
                    },
                    "importance": {"type": "integer", "minimum": 1, "maximum": 5},
                },
                "required": ["content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "dispatch_pipeline",
            "description": "【谨慎调用】创建多步骤智能体接力流水线（如先由 Claude Code 编写，再自动由 Codex/Gemini 审查与测试）。同样必须先征得用户确认。",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "流水线名称"},
                    "workspace": {"type": "string", "description": "可选工作目录"},
                    "steps": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "title": {"type": "string"},
                                "instruction": {"type": "string"},
                                "adapter": {
                                    "type": "string",
                                    "enum": ["claude_code", "codex_cli", "gemini_cli", "custom_cli", "http_agent"],
                                },
                            },
                            "required": ["title", "instruction"],
                        },
                    },
                },
                "required": ["name", "steps"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "approve_or_reject_task",
            "description": "当有高风险后台任务处于等待人工审批状态，且用户明确说出批准或拒绝时调用。",
            "parameters": {
                "type": "object",
                "properties": {
                    "task_id": {"type": "string"},
                    "approve": {"type": "boolean", "description": "true 批准执行，false 拒绝取消"},
                },
                "required": ["task_id", "approve"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_schedule",
            "description": "创建定时巡检或周期自动化任务（如每天 09:00 或每隔 60 分钟自动执行）。",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "schedule_type": {"type": "string", "enum": ["daily", "interval"]},
                    "daily_time": {"type": "string", "description": "HH:MM 格式，如 09:00"},
                    "interval_minutes": {"type": "integer", "minimum": 1},
                    "adapter": {"type": "string"},
                    "prompt": {"type": "string", "description": "定时触发时执行的任务指令"},
                },
                "required": ["name", "schedule_type", "prompt"],
            },
        },
    },
]

ANTHROPIC_TOOLS = [
    {
        "name": t["function"]["name"],
        "description": t["function"]["description"],
        "input_schema": t["function"]["parameters"],
    }
    for t in OPENAI_TOOLS
]


class OrchestratorAgent:
    """Top-level conversational agent that coordinates background workers without interrupting them."""

    def __init__(
        self,
        config_manager: ConfigManager,
        memory_store: MemoryStore,
        worker_manager: WorkerManager,
        mcp_manager: Optional[Any] = None,
        scheduler: Optional[Any] = None,
    ):
        self.config_manager = config_manager
        self.memory_store = memory_store
        self.worker_manager = worker_manager
        self.mcp_manager = mcp_manager
        self.scheduler = scheduler

    def _all_openai_tools(self) -> List[Dict[str, Any]]:
        tools = list(OPENAI_TOOLS)
        if self.mcp_manager:
            tools.extend(self.mcp_manager.openai_tool_schemas())
        return tools

    def _all_anthropic_tools(self) -> List[Dict[str, Any]]:
        return [
            {
                "name": t["function"]["name"],
                "description": t["function"]["description"],
                "input_schema": t["function"]["parameters"],
            }
            for t in self._all_openai_tools()
        ]

    def _auto_extract_memories(self, user_text: str) -> None:
        cfg = self.config_manager.get()
        if not (cfg.memory.enabled and cfg.memory.auto_extract):
            return
        text = user_text.strip()
        if len(text) < 6 or len(text) > 220:
            return
        patterns = [
            (r"(?:我平时|我习惯|我喜欢|我偏好|以后都|默认用).{3,}", "preference", 4),
            (r"(?:我的项目在|代码目录在|工作区在|仓库在).{3,}", "project", 4),
        ]
        existing = {m.content for m in self.memory_store.list_memories(limit=60)}
        for pat, cat, imp in patterns:
            if re.search(pat, text) and text not in existing:
                self.memory_store.add_memory(content=text, category=cat, tags=["auto"], importance=imp)
                break

    async def handle_user_message(
        self,
        user_text: str,
        source: str = "text",
        conversation_id: Optional[str] = None,
    ) -> Tuple[ChatMessage, ChatMessage]:
        cid = self.memory_store.ensure_conversation(conversation_id)
        user_msg = self.memory_store.add_message("user", user_text, source=source, conversation_id=cid)
        cfg = self.config_manager.get()

        # Build dynamic system prompt with live worker snapshot and recalled long-term memories
        system_prompt = self._build_system_prompt(user_text)

        # If no API key is configured for cloud providers (except ollama), run built-in local coordinator
        provider = cfg.orchestrator.provider
        if provider != "ollama" and not cfg.orchestrator.api_key.strip():
            reply_text = await self._handle_local_fallback(user_text)
        else:
            try:
                if provider == "anthropic":
                    reply_text = await self._call_anthropic(system_prompt, conversation_id=cid)
                else:
                    reply_text = await self._call_openai_compatible(system_prompt, conversation_id=cid)
            except Exception as exc:
                logger.exception("Orchestrator LLM call failed")
                reply_text = f"主对话模型请求失败（{exc}）。你可以在设置中检查 API 配置，或者直接使用本地指令如“让 claude code 帮我...”或“查看任务进度”。"

        assistant_msg = self.memory_store.add_message("assistant", reply_text, source=source, conversation_id=cid)
        try:
            self._auto_extract_memories(user_text)
        except Exception:
            pass
        return user_msg, assistant_msg

    async def handle_user_message_streaming(
        self,
        user_text: str,
        source: str = "text",
        conversation_id: Optional[str] = None,
        on_token: Optional[TokenCb] = None,
        on_sentence: Optional[SentenceCb] = None,
    ) -> Tuple[ChatMessage, ChatMessage]:
        """Stream LLM tokens live and emit sentence chunks immediately for ultra-low-latency TTS."""
        cid = self.memory_store.ensure_conversation(conversation_id)
        user_msg = self.memory_store.add_message("user", user_text, source=source, conversation_id=cid)
        cfg = self.config_manager.get()
        system_prompt = self._build_system_prompt(user_text)
        provider = cfg.orchestrator.provider

        if provider != "ollama" and not cfg.orchestrator.api_key.strip():
            reply_text = await self._handle_local_fallback(user_text)
            if on_token:
                await on_token(reply_text)
            if on_sentence:
                for sent in split_sentences_for_streaming(reply_text):
                    await on_sentence(sent)
        elif provider == "anthropic":
            try:
                reply_text = await self._call_anthropic(system_prompt, conversation_id=cid)
            except Exception as exc:
                logger.exception("Anthropic call failed")
                reply_text = f"主对话模型请求失败（{exc}）。"
            if on_token:
                await on_token(reply_text)
            if on_sentence:
                for sent in split_sentences_for_streaming(reply_text):
                    await on_sentence(sent)
        else:
            try:
                reply_text = await self._call_openai_compatible_stream(
                    system_prompt,
                    conversation_id=cid,
                    on_token=on_token,
                    on_sentence=on_sentence,
                )
            except Exception as exc:
                logger.exception("Orchestrator streaming LLM call failed")
                reply_text = f"主对话模型请求失败（{exc}）。"
                if on_sentence:
                    await on_sentence(reply_text)

        assistant_msg = self.memory_store.add_message("assistant", reply_text, source=source, conversation_id=cid)
        try:
            self._auto_extract_memories(user_text)
        except Exception:
            pass
        return user_msg, assistant_msg

    async def _call_openai_compatible_stream(
        self,
        system_prompt: str,
        conversation_id: Optional[str] = None,
        on_token: Optional[TokenCb] = None,
        on_sentence: Optional[SentenceCb] = None,
    ) -> str:
        cfg = self.config_manager.get().orchestrator
        history = self.memory_store.list_messages(limit=cfg.max_history_turns, conversation_id=conversation_id)

        messages: List[Dict[str, Any]] = [{"role": "system", "content": system_prompt}]
        for m in history:
            if m.role in ("user", "assistant"):
                messages.append({"role": m.role, "content": m.content})

        base = cfg.api_base.rstrip("/")
        url = f"{base}/chat/completions" if not base.endswith("/chat/completions") else base
        headers = {"Content-Type": "application/json"}
        if cfg.api_key:
            headers["Authorization"] = f"Bearer {cfg.api_key}"

        sentence_punct = set("。！？；!?\n")

        async with httpx.AsyncClient(timeout=90.0) as client:
            for _ in range(4):
                payload: Dict[str, Any] = {
                    "model": cfg.model,
                    "messages": messages,
                    "temperature": cfg.temperature,
                    "tools": self._all_openai_tools(),
                    "tool_choice": "auto",
                    "stream": True,
                }
                full_content = ""
                sent_buf = ""
                tool_calls_map: Dict[int, Dict[str, Any]] = {}

                async with client.stream("POST", url, headers=headers, json=payload) as resp:
                    resp.raise_for_status()
                    async for raw_line in resp.aiter_lines():
                        line = raw_line.strip()
                        if not line or not line.startswith("data:"):
                            continue
                        data_str = line[5:].strip()
                        if data_str == "[DONE]":
                            break
                        try:
                            chunk = json.loads(data_str)
                        except json.JSONDecodeError:
                            continue

                        usage = chunk.get("usage")
                        if usage:
                            self.memory_store.record_usage(
                                role_type="orchestrator",
                                source_name=cfg.model or cfg.provider,
                                input_tokens=int(usage.get("prompt_tokens") or usage.get("input_tokens") or 0),
                                output_tokens=int(usage.get("completion_tokens") or usage.get("output_tokens") or 0),
                                total_tokens=int(usage.get("total_tokens") or 0),
                            )

                        choices = chunk.get("choices") or []
                        if not choices:
                            continue
                        delta = choices[0].get("delta") or {}

                        # Streamed content tokens
                        token = delta.get("content")
                        if token:
                            full_content += token
                            sent_buf += token
                            if on_token:
                                await on_token(token)
                            # Flush sentence immediately on punctuation for snappy TTS
                            if on_sentence and len(sent_buf) >= 6 and any(ch in sentence_punct for ch in token):
                                parts = re.split(r"(?<=[。！？；!?\n])", sent_buf)
                                if len(parts) > 1:
                                    for p in parts[:-1]:
                                        if p.strip():
                                            await on_sentence(p.strip())
                                    sent_buf = parts[-1]

                        # Streamed tool_calls deltas
                        for tc in delta.get("tool_calls") or []:
                            idx = int(tc.get("index", 0))
                            entry = tool_calls_map.setdefault(
                                idx,
                                {"id": tc.get("id") or f"call_{idx}", "type": "function", "function": {"name": "", "arguments": ""}},
                            )
                            if tc.get("id"):
                                entry["id"] = tc["id"]
                            fn = tc.get("function") or {}
                            if fn.get("name"):
                                entry["function"]["name"] += fn["name"]
                            if fn.get("arguments"):
                                entry["function"]["arguments"] += fn["arguments"]

                if not tool_calls_map:
                    if on_sentence and sent_buf.strip():
                        await on_sentence(sent_buf.strip())
                    return full_content.strip() or "好的，我收到了。"

                # Execute streamed tool calls and continue loop
                ordered_calls = [tool_calls_map[k] for k in sorted(tool_calls_map.keys())]
                messages.append(
                    {
                        "role": "assistant",
                        "content": full_content or None,
                        "tool_calls": ordered_calls,
                    }
                )
                for tc in ordered_calls:
                    fn = tc.get("function", {})
                    fn_name = fn.get("name", "")
                    try:
                        fn_args = json.loads(fn.get("arguments") or "{}")
                    except json.JSONDecodeError:
                        fn_args = {}
                    result_str = await self._execute_tool(fn_name, fn_args)
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc.get("id", "call_1"),
                            "content": result_str,
                        }
                    )
        return "已完成调度处理。"

    def _build_system_prompt(self, current_query: str) -> str:
        cfg = self.config_manager.get()
        sections = [cfg.orchestrator.system_prompt.strip()]

        if cfg.orchestrator.require_dispatch_confirm:
            sections.append(
                "## 任务派发铁律（必须严格遵守）\n"
                "1. 你首先是用户的「对话伙伴与需求顾问」，不是见话就下单的转发器。\n"
                "2. 普通问答、闲聊、头脑风暴、概念解释直接由你回答，绝不派发给后台工作智能体。\n"
                "3. 当用户首次提出一个需要写代码/改文件/执行命令的需求时，**先不要调用 dispatch_worker_task**：\n"
                "   - 先简要复述你理解的需求、提出 1-2 个关键澄清点（如有必要）和执行方案（准备交给哪个工作智能体、预期产物是什么）；\n"
                "   - 最后问用户一句：“需要我现在派给后台去执行吗？”\n"
                "4. 只有当用户明确回复确认（如“好的/可以/开始吧/执行/派发”），或用户原话中明确要求“立刻/直接让 xxx 去执行”时，才调用 dispatch_worker_task。"
            )

        worker_summary = self.worker_manager.get_status_summary(limit=8)
        sections.append(f"## 当前后台工作智能体实时状态\n{worker_summary}")

        if cfg.memory.enabled:
            recalled = self.memory_store.recall(current_query, limit=cfg.memory.max_recall_items)
            if recalled:
                mem_lines = [f"- [{m.category}] {m.content}" for m in recalled]
                sections.append("## 相关长期记忆\n" + "\n".join(mem_lines))

        return "\n\n".join(sections)

    async def _execute_tool(self, name: str, args: Dict[str, Any]) -> str:
        try:
            if name == "dispatch_worker_task":
                task = await self.worker_manager.dispatch_task(
                    title=args.get("title", "后台任务"),
                    instruction=args.get("instruction", ""),
                    adapter=args.get("adapter"),
                    workspace=args.get("workspace"),
                )
                return json.dumps(
                    {
                        "ok": True,
                        "task_id": task.id,
                        "adapter": task.adapter,
                        "status": task.status.value,
                        "message": f"已委派给 {task.adapter} 在后台执行，不会阻塞当前对话。",
                    },
                    ensure_ascii=False,
                )

            if name == "list_worker_tasks":
                tasks = [
                    {
                        "id": t.id,
                        "title": t.title,
                        "adapter": t.adapter,
                        "status": t.status.value,
                        "progress": t.progress_summary,
                        "created_at": t.created_at,
                    }
                    for t in self.worker_manager.list_tasks()[:10]
                ]
                return json.dumps({"tasks": tasks}, ensure_ascii=False)

            if name == "get_worker_task_detail":
                task = self.worker_manager.get_task(args.get("task_id", ""))
                if not task:
                    return json.dumps({"ok": False, "error": "未找到该任务"}, ensure_ascii=False)
                return json.dumps(
                    {
                        "id": task.id,
                        "title": task.title,
                        "adapter": task.adapter,
                        "status": task.status.value,
                        "progress": task.progress_summary,
                        "result": task.result[-2000:],
                        "error": task.error,
                        "recent_logs": task.logs[-15:],
                        "artifacts": [{"name": a.name, "path": a.path, "action": a.action} for a in task.artifacts],
                    },
                    ensure_ascii=False,
                )

            if name == "cancel_worker_task":
                task = await self.worker_manager.cancel_task(args.get("task_id", ""))
                if not task:
                    return json.dumps({"ok": False, "error": "未找到该任务"}, ensure_ascii=False)
                return json.dumps({"ok": True, "task_id": task.id, "status": task.status.value}, ensure_ascii=False)

            if name == "save_memory":
                cfg = self.config_manager.get()
                if not cfg.memory.enabled:
                    return json.dumps({"ok": False, "error": "记忆模式当前已关闭"}, ensure_ascii=False)
                mem = self.memory_store.add_memory(
                    content=args.get("content", ""),
                    category=args.get("category", "fact"),
                    tags=args.get("tags", []),
                    importance=args.get("importance", 3),
                )
                return json.dumps({"ok": True, "memory_id": mem.id}, ensure_ascii=False)

            if name == "dispatch_pipeline":
                raw_steps = args.get("steps") or []
                steps = [PipelineStepSpec.model_validate(s) for s in raw_steps]
                pipe = await self.worker_manager.dispatch_pipeline(
                    name=args.get("name", "多智能体接力流水线"),
                    steps=steps,
                    workspace=args.get("workspace"),
                )
                return json.dumps(
                    {"ok": True, "pipeline_id": pipe.id, "total_steps": pipe.total_steps},
                    ensure_ascii=False,
                )

            if name == "approve_or_reject_task":
                tid = args.get("task_id", "")
                approve = bool(args.get("approve", False))
                task = (
                    await self.worker_manager.approve_task(tid)
                    if approve
                    else await self.worker_manager.reject_task(tid)
                )
                if not task:
                    return json.dumps({"ok": False, "error": "未找到该任务"}, ensure_ascii=False)
                return json.dumps({"ok": True, "task_id": task.id, "status": task.status.value}, ensure_ascii=False)

            if name == "create_schedule":
                if not self.scheduler:
                    return json.dumps({"ok": False, "error": "定时调度器未启用"}, ensure_ascii=False)
                item = self.scheduler.create(
                    CreateScheduleRequest(
                        name=args.get("name", "定时任务"),
                        schedule_type=args.get("schedule_type", "interval"),
                        daily_time=args.get("daily_time", "09:00"),
                        interval_minutes=int(args.get("interval_minutes") or 60),
                        adapter=args.get("adapter") or "claude_code",
                        prompt=args.get("prompt", ""),
                    )
                )
                return json.dumps({"ok": True, "schedule_id": item.id, "name": item.name}, ensure_ascii=False)

            if name.startswith("mcp__") and self.mcp_manager:
                return await self.mcp_manager.call_tool(name, args)

            return json.dumps({"ok": False, "error": f"Unknown tool: {name}"}, ensure_ascii=False)
        except Exception as exc:
            return json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False)

    async def _call_openai_compatible(self, system_prompt: str, conversation_id: Optional[str] = None) -> str:
        cfg = self.config_manager.get().orchestrator
        history = self.memory_store.list_messages(limit=cfg.max_history_turns, conversation_id=conversation_id)

        messages: List[Dict[str, Any]] = [{"role": "system", "content": system_prompt}]
        for m in history:
            if m.role in ("user", "assistant"):
                messages.append({"role": m.role, "content": m.content})

        base = cfg.api_base.rstrip("/")
        url = f"{base}/chat/completions" if not base.endswith("/chat/completions") else base
        headers = {"Content-Type": "application/json"}
        if cfg.api_key:
            headers["Authorization"] = f"Bearer {cfg.api_key}"

        async with httpx.AsyncClient(timeout=90.0) as client:
            for _ in range(4):
                payload: Dict[str, Any] = {
                    "model": cfg.model,
                    "messages": messages,
                    "temperature": cfg.temperature,
                    "tools": self._all_openai_tools(),
                    "tool_choice": "auto",
                }
                resp = await client.post(url, headers=headers, json=payload)
                resp.raise_for_status()
                data = resp.json()
                usage = data.get("usage") or {}
                if usage:
                    self.memory_store.record_usage(
                        role_type="orchestrator",
                        source_name=cfg.model or cfg.provider,
                        input_tokens=int(usage.get("prompt_tokens") or usage.get("input_tokens") or 0),
                        output_tokens=int(usage.get("completion_tokens") or usage.get("output_tokens") or 0),
                        total_tokens=int(usage.get("total_tokens") or 0),
                    )
                choice = data["choices"][0]["message"]
                tool_calls = choice.get("tool_calls") or []
                if not tool_calls:
                    return (choice.get("content") or "").strip() or "好的，我收到了。"

                messages.append(choice)
                for tc in tool_calls:
                    fn = tc.get("function", {})
                    fn_name = fn.get("name", "")
                    try:
                        fn_args = json.loads(fn.get("arguments") or "{}")
                    except json.JSONDecodeError:
                        fn_args = {}
                    result_str = await self._execute_tool(fn_name, fn_args)
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc.get("id", "call_1"),
                            "content": result_str,
                        }
                    )
        return "已完成调度处理。"

    async def _call_anthropic(self, system_prompt: str, conversation_id: Optional[str] = None) -> str:
        cfg = self.config_manager.get().orchestrator
        history = self.memory_store.list_messages(limit=cfg.max_history_turns, conversation_id=conversation_id)

        messages: List[Dict[str, Any]] = []
        for m in history:
            if m.role in ("user", "assistant"):
                messages.append({"role": m.role, "content": m.content})

        base = (cfg.api_base or "https://api.anthropic.com").rstrip("/")
        url = f"{base}/v1/messages" if not base.endswith("/messages") else base
        headers = {
            "Content-Type": "application/json",
            "x-api-key": cfg.api_key,
            "anthropic-version": "2023-06-01",
        }

        async with httpx.AsyncClient(timeout=90.0) as client:
            for _ in range(4):
                payload = {
                    "model": cfg.model or "claude-3-5-sonnet-latest",
                    "max_tokens": 1024,
                    "system": system_prompt,
                    "messages": messages,
                    "tools": self._all_anthropic_tools(),
                }
                resp = await client.post(url, headers=headers, json=payload)
                resp.raise_for_status()
                data = resp.json()
                usage = data.get("usage") or {}
                if usage:
                    in_t = int(usage.get("input_tokens") or 0)
                    out_t = int(usage.get("output_tokens") or 0)
                    self.memory_store.record_usage(
                        role_type="orchestrator",
                        source_name=cfg.model or "anthropic",
                        input_tokens=in_t,
                        output_tokens=out_t,
                        total_tokens=in_t + out_t,
                    )
                blocks = data.get("content", [])
                tool_uses = [b for b in blocks if b.get("type") == "tool_use"]
                if not tool_uses:
                    texts = [b.get("text", "") for b in blocks if b.get("type") == "text"]
                    return "\n".join(t for t in texts if t).strip() or "好的，我明白了。"

                messages.append({"role": "assistant", "content": blocks})
                tool_results = []
                for tu in tool_uses:
                    res = await self._execute_tool(tu.get("name", ""), tu.get("input") or {})
                    tool_results.append(
                        {
                            "type": "tool_result",
                            "tool_use_id": tu.get("id"),
                            "content": res,
                        }
                    )
                messages.append({"role": "user", "content": tool_results})
        return "已完成后台任务协调。"

    async def _handle_local_fallback(self, user_text: str) -> str:
        """Built-in rule-based coordinator so task dispatch, status query, and memory work even before configuring an LLM API key."""
        text = user_text.strip()
        lower = text.lower()

        # 1. Explicit memory save
        mem_match = re.match(r"^(?:请)?记住[：:\s]*(.+)$", text)
        if mem_match:
            content = mem_match.group(1).strip()
            self.memory_store.add_memory(content=content, category="fact", importance=4)
            return f"好的，我已经把这条信息记入长期记忆：{content}"

        # 2. Task status query
        if any(k in text for k in ["进度", "任务状态", "做到哪", "在干嘛", "工作智能体", "后台任务"]):
            return "这是当前后台工作智能体的最新状态：\n" + self.worker_manager.get_status_summary(limit=6)

        # 3. Cancel task
        cancel_match = re.search(r"(?:取消|停止|终止).*(task-[a-z0-9]+)", lower)
        if cancel_match:
            tid = cancel_match.group(1)
            task = await self.worker_manager.cancel_task(tid)
            if task:
                return f"已按你的要求终止后台任务 {tid}（{task.title}）。"
            return f"没有找到编号为 {tid} 的后台任务。"

        # 4. Dispatch to specific or default worker (only when explicitly confirmed if require_dispatch_confirm is enabled)
        adapter = None
        if "claude" in lower or "克劳德" in text:
            adapter = "claude_code"
        elif "codex" in lower:
            adapter = "codex_cli"
        elif "gemini" in lower:
            adapter = "gemini_cli"

        explicit_now = any(k in text for k in ["立刻执行", "直接执行", "马上执行", "确认派发", "直接派发", "开始执行"])
        wants_task = adapter or any(k in text for k in ["帮我写", "帮我改", "帮我查", "派发任务", "执行任务", "运行命令"])

        if wants_task:
            cfg = self.config_manager.get()
            if cfg.orchestrator.require_dispatch_confirm and not explicit_now:
                chosen = adapter or cfg.workers.default_adapter
                return (
                    f"我理解你的需求是：「{text}」。\n"
                    f"计划交给后台工作智能体 **{chosen}** 执行，但当前已开启「派发前先确认」保护，不会自动下单。\n"
                    "如果确认开始，请回复 **“确认派发”** 或 **“直接执行”**，也可以先补充细节要求。"
                )
            task = await self.worker_manager.dispatch_task(
                title=text[:28],
                instruction=text,
                adapter=adapter,
            )
            return (
                f"好的，我已将任务「{task.title}」委派给后台工作智能体（{task.adapter}，编号 {task.id}）执行。"
                "你可以继续和我聊天，不会打断它的工作；随时问我“进度怎么样”即可了解进展。"
            )

        return (
            "你好！我是顶层对话主智能体「灵犀」。当前尚未配置主对话大模型的 API Key（或本地 Ollama），已启用本地调度模式。\n"
            "你现在可以直接说：\n"
            "• “让 Claude Code 帮我分析当前项目结构” —— 后台派发任务\n"
            "• “查看任务进度” —— 查询工作智能体状态\n"
            "• “记住 我平时用 Python 3.12 开发” —— 写入长期记忆\n"
            "在左侧「设置」中填入 OpenAI / Anthropic / Ollama 配置后，即可解锁完整自然语言对话与智能规划。"
        )
