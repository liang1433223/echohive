from __future__ import annotations

import asyncio
import json
import logging
import os
from typing import Any, Dict, List, Optional

import httpx

from ..config import ConfigManager
from ..models import McpServerConfig

logger = logging.getLogger(__name__)


class McpManager:
    """Lightweight Model Context Protocol (MCP) client supporting stdio & HTTP JSON-RPC servers."""

    def __init__(self, config_manager: ConfigManager):
        self.config_manager = config_manager
        # server_id -> list of raw MCP tool definitions
        self._tools_by_server: Dict[str, List[Dict[str, Any]]] = {}
        self._errors: Dict[str, str] = {}

    def get_server_status(self) -> List[Dict[str, Any]]:
        cfg = self.config_manager.get().mcp
        out: List[Dict[str, Any]] = []
        for s in cfg.servers:
            tools = self._tools_by_server.get(s.id, [])
            out.append(
                {
                    **s.model_dump(),
                    "tool_count": len(tools),
                    "tools": [
                        {
                            "name": t.get("name", ""),
                            "description": t.get("description", ""),
                        }
                        for t in tools
                    ],
                    "error": self._errors.get(s.id, ""),
                }
            )
        return out

    def openai_tool_schemas(self) -> List[Dict[str, Any]]:
        cfg = self.config_manager.get().mcp
        enabled_ids = {s.id for s in cfg.servers if s.enabled}
        schemas: List[Dict[str, Any]] = []
        for sid, tools in self._tools_by_server.items():
            if sid not in enabled_ids:
                continue
            for t in tools:
                tname = t.get("name", "")
                if not tname:
                    continue
                qname = f"mcp__{sid}__{tname}"
                schemas.append(
                    {
                        "type": "function",
                        "function": {
                            "name": qname,
                            "description": f"[MCP:{sid}] {t.get('description', tname)}",
                            "parameters": t.get("inputSchema") or {"type": "object", "properties": {}},
                        },
                    }
                )
        return schemas

    async def refresh_all(self) -> List[Dict[str, Any]]:
        cfg = self.config_manager.get().mcp
        for s in cfg.servers:
            if s.enabled:
                await self.refresh_server(s.id)
        return self.get_server_status()

    async def refresh_server(self, server_id: str) -> Dict[str, Any]:
        cfg = self.config_manager.get().mcp
        srv = next((s for s in cfg.servers if s.id == server_id), None)
        if not srv:
            raise ValueError(f"未找到 MCP 服务: {server_id}")

        self._errors.pop(server_id, None)
        try:
            if srv.transport == "http":
                tools = await self._http_list_tools(srv)
            else:
                tools = await self._stdio_list_tools(srv)
            self._tools_by_server[server_id] = tools
        except Exception as exc:
            logger.warning("MCP server %s refresh failed: %s", server_id, exc)
            self._errors[server_id] = str(exc)
            self._tools_by_server[server_id] = []

        return next((x for x in self.get_server_status() if x["id"] == server_id), {})

    async def call_tool(self, qualified_name: str, arguments: Dict[str, Any]) -> str:
        parts = qualified_name.split("__", 2)
        if len(parts) != 3 or parts[0] != "mcp":
            return json.dumps({"ok": False, "error": f"Invalid MCP tool name: {qualified_name}"}, ensure_ascii=False)
        _, server_id, tool_name = parts
        cfg = self.config_manager.get().mcp
        srv = next((s for s in cfg.servers if s.id == server_id and s.enabled), None)
        if not srv:
            return json.dumps({"ok": False, "error": f"MCP 服务 {server_id} 未启用或不存在"}, ensure_ascii=False)

        try:
            if srv.transport == "http":
                res = await self._http_call_tool(srv, tool_name, arguments)
            else:
                res = await self._stdio_call_tool(srv, tool_name, arguments)
            return json.dumps({"ok": True, "result": res}, ensure_ascii=False)
        except Exception as exc:
            return json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False)

    async def _http_rpc(self, srv: McpServerConfig, method: str, params: Dict[str, Any]) -> Dict[str, Any]:
        if not srv.url.strip():
            raise ValueError("HTTP MCP 未配置 URL")
        headers = {"Content-Type": "application/json", **srv.headers}
        payload = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
        async with httpx.AsyncClient(timeout=25.0) as client:
            resp = await client.post(srv.url.strip(), headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
        if "error" in data:
            raise RuntimeError(str(data["error"]))
        return data.get("result") or {}

    async def _http_list_tools(self, srv: McpServerConfig) -> List[Dict[str, Any]]:
        res = await self._http_rpc(srv, "tools/list", {})
        return list(res.get("tools") or [])

    async def _http_call_tool(self, srv: McpServerConfig, name: str, arguments: Dict[str, Any]) -> Any:
        return await self._http_rpc(srv, "tools/call", {"name": name, "arguments": arguments})

    async def _stdio_session(self, srv: McpServerConfig, requests: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        if not srv.command.strip():
            raise ValueError("stdio MCP 未配置启动命令")
        env = {**os.environ, **srv.env}
        proc = await asyncio.create_subprocess_exec(
            srv.command.strip(),
            *srv.args,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=env,
        )
        assert proc.stdin is not None and proc.stdout is not None
        responses: List[Dict[str, Any]] = []
        try:
            init_req = {
                "jsonrpc": "2.0",
                "id": 0,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {},
                    "clientInfo": {"name": "echohive", "version": "1.0.0"},
                },
            }
            all_msgs = [
                init_req,
                {"jsonrpc": "2.0", "method": "notifications/initialized"},
                *requests,
            ]
            for msg in all_msgs:
                proc.stdin.write((json.dumps(msg) + "\n").encode("utf-8"))
            await proc.stdin.drain()

            expected_ids = {r["id"] for r in requests if "id" in r}
            while expected_ids:
                raw = await asyncio.wait_for(proc.stdout.readline(), timeout=15.0)
                if not raw:
                    break
                line = raw.decode("utf-8", errors="replace").strip()
                if not line.startswith("{"):
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                rid = obj.get("id")
                if rid in expected_ids:
                    responses.append(obj)
                    expected_ids.discard(rid)
            return responses
        finally:
            try:
                proc.terminate()
            except Exception:
                pass

    async def _stdio_list_tools(self, srv: McpServerConfig) -> List[Dict[str, Any]]:
        resps = await self._stdio_session(
            srv,
            [{"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}],
        )
        if not resps:
            raise RuntimeError("MCP stdio 服务未返回 tools/list 响应")
        if "error" in resps[0]:
            raise RuntimeError(str(resps[0]["error"]))
        return list((resps[0].get("result") or {}).get("tools") or [])

    async def _stdio_call_tool(self, srv: McpServerConfig, name: str, arguments: Dict[str, Any]) -> Any:
        resps = await self._stdio_session(
            srv,
            [
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {"name": name, "arguments": arguments},
                }
            ],
        )
        if not resps:
            raise RuntimeError("MCP stdio 服务未返回 tools/call 响应")
        if "error" in resps[0]:
            raise RuntimeError(str(resps[0]["error"]))
        return resps[0].get("result")
