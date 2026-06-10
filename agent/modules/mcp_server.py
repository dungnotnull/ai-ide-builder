"""
MCP Server module — Model Context Protocol tool host.
Handles tool registration, approval state machine, JSON-RPC envelope,
and streaming result delivery for MCP-aware agents.
"""

import asyncio
import json
import logging
import uuid
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, AsyncGenerator, Callable

logger = logging.getLogger("ai-ide-builder.mcp_server")

MCP_VERSION = "1.0"


class ApprovalState(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    DENIED = "denied"
    EXPIRED = "expired"


@dataclass
class MCPTool:
    name: str
    description: str
    input_schema: dict[str, Any]
    handler: Callable[..., Any]
    requires_approval: bool = True


@dataclass
class PendingApproval:
    call_id: str
    tool_name: str
    params: dict[str, Any]
    state: ApprovalState = ApprovalState.PENDING
    result: Any = None
    created_at: float = 0.0


@dataclass
class JSONRPCRequest:
    jsonrpc: str = "2.0"
    id: str | int | None = None
    method: str = ""
    params: dict[str, Any] = field(default_factory=dict)


@dataclass
class JSONRPCResponse:
    jsonrpc: str = "2.0"
    id: str | int | None = None
    result: Any = None
    error: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {"jsonrpc": self.jsonrpc, "id": self.id}
        if self.error is not None:
            d["error"] = self.error
        else:
            d["result"] = self.result
        return d


class MCPServer:
    """
    MCP-compatible tool host with JSON-RPC support.

    Protocol:
      tools/list          — list registered tools
      tools/call          — invoke a tool (with optional approval gate)
      approval/resolve    — approve or deny a pending tool call
      approval/pending    — list pending approvals

    Built-in tools:
      read_file, write_file, run_terminal, list_tools, search_workspace
    """

    APPROVAL_TIMEOUT = 60.0

    def __init__(self, memory):
        self.memory = memory
        self._tools: dict[str, MCPTool] = {}
        self._pending: dict[str, PendingApproval] = {}
        self._approval_events: dict[str, asyncio.Event] = {}

    async def startup(self):
        self._register_builtin_tools()
        logger.info("MCP server started with %d built-in tools", len(self._tools))

    async def shutdown(self):
        for call_id in list(self._pending):
            self._pending[call_id].state = ApprovalState.EXPIRED
            event = self._approval_events.pop(call_id, None)
            if event:
                event.set()
        self._pending.clear()
        logger.info("MCP server shut down")

    # ── Tool Registration ────────────────────────────────────────────────────

    def register_tool(self, tool: MCPTool):
        self._tools[tool.name] = tool
        logger.info("Registered MCP tool: %s (approval=%s)", tool.name, tool.requires_approval)

    def unregister_tool(self, name: str) -> bool:
        if name in self._tools:
            del self._tools[name]
            logger.info("Unregistered MCP tool: %s", name)
            return True
        return False

    def _register_builtin_tools(self):
        self.register_tool(MCPTool(
            name="read_file",
            description="Read the contents of a workspace file.",
            input_schema={
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Absolute or workspace-relative path"},
                    "encoding": {"type": "string", "default": "utf-8"},
                },
                "required": ["path"],
            },
            handler=self._tool_read_file,
            requires_approval=False,
        ))

        self.register_tool(MCPTool(
            name="write_file",
            description="Write content to a workspace file.",
            input_schema={
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "content": {"type": "string"},
                    "encoding": {"type": "string", "default": "utf-8"},
                },
                "required": ["path", "content"],
            },
            handler=self._tool_write_file,
            requires_approval=True,
        ))

        self.register_tool(MCPTool(
            name="run_terminal",
            description="Execute a shell command in the workspace terminal.",
            input_schema={
                "type": "object",
                "properties": {
                    "command": {"type": "string"},
                    "cwd": {"type": "string", "default": "."},
                    "timeout_seconds": {"type": "integer", "default": 30},
                },
                "required": ["command"],
            },
            handler=self._tool_run_terminal,
            requires_approval=True,
        ))

        self.register_tool(MCPTool(
            name="list_tools",
            description="List all registered MCP tools with their schemas.",
            input_schema={"type": "object", "properties": {}},
            handler=self._tool_list_tools,
            requires_approval=False,
        ))

        self.register_tool(MCPTool(
            name="search_workspace",
            description="Search for files by name pattern in the workspace.",
            input_schema={
                "type": "object",
                "properties": {
                    "pattern": {"type": "string", "description": "Glob pattern, e.g. '**/*.py'"},
                    "max_results": {"type": "integer", "default": 50},
                },
                "required": ["pattern"],
            },
            handler=self._tool_search_workspace,
            requires_approval=False,
        ))

    # ── JSON-RPC Handler ─────────────────────────────────────────────────────

    def parse_jsonrpc(self, raw: str | dict) -> JSONRPCRequest:
        if isinstance(raw, str):
            data = json.loads(raw)
        else:
            data = raw
        return JSONRPCRequest(
            jsonrpc=data.get("jsonrpc", "2.0"),
            id=data.get("id"),
            method=data.get("method", ""),
            params=data.get("params", {}),
        )

    async def handle_jsonrpc(self, request: JSONRPCRequest) -> JSONRPCResponse:
        method = request.method
        params = request.params

        if method == "tools/list":
            tools = self.list_tools()
            return JSONRPCResponse(id=request.id, result={"tools": tools})

        if method == "tools/call":
            tool_name = params.get("name", "")
            tool_params = params.get("arguments", {})
            session_id = params.get("_session_id", "mcp-jsonrpc")
            result = await self.handle_tool_call(
                tool_name=tool_name,
                params=tool_params,
                session_id=session_id,
                require_approval=params.get("require_approval", True),
            )
            return JSONRPCResponse(id=request.id, result=result)

        if method == "approval/resolve":
            call_id = params.get("call_id", "")
            approved = params.get("approved", False)
            self.resolve_approval(call_id, approved)
            return JSONRPCResponse(id=request.id, result={"resolved": True, "call_id": call_id})

        if method == "approval/pending":
            pending = self.get_pending_approvals()
            return JSONRPCResponse(id=request.id, result={"pending": pending})

        if method == "initialize":
            return JSONRPCResponse(id=request.id, result={
                "protocolVersion": MCP_VERSION,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "ai-ide-builder-mcp", "version": "1.0.0"},
            })

        return JSONRPCResponse(
            id=request.id,
            error={"code": -32601, "message": f"Method not found: {method}"},
        )

    # ── Tool Call Handling ────────────────────────────────────────────────────

    async def handle_tool_call(
        self,
        tool_name: str,
        params: dict[str, Any],
        session_id: str,
        require_approval: bool = True,
    ) -> dict[str, Any]:
        tool = self._tools.get(tool_name)
        if not tool:
            return {
                "error": f"Unknown tool: {tool_name}",
                "available_tools": list(self._tools.keys()),
            }

        if require_approval and tool.requires_approval:
            approved = await self._request_approval(tool_name, params, session_id)
            if not approved:
                self.memory.store_tool_call(
                    session_id=session_id,
                    tool_name=tool_name,
                    params=params,
                    result={"denied": True},
                    approved=False,
                )
                return {"error": "Tool call denied by user", "tool": tool_name}

        try:
            result = await tool.handler(**params)
            self.memory.store_tool_call(
                session_id=session_id,
                tool_name=tool_name,
                params=params,
                result=result,
                approved=True,
            )
            return {"tool": tool_name, "result": result}
        except Exception as exc:
            logger.exception("Tool execution failed: %s", tool_name)
            self.memory.store_tool_call(
                session_id=session_id,
                tool_name=tool_name,
                params=params,
                result={"error": str(exc)},
                approved=require_approval and tool.requires_approval,
            )
            return {"error": str(exc), "tool": tool_name}

    async def _request_approval(
        self, tool_name: str, params: dict[str, Any], session_id: str
    ) -> bool:
        call_id = str(uuid.uuid4())
        event = asyncio.Event()
        self._approval_events[call_id] = event
        self._pending[call_id] = PendingApproval(
            call_id=call_id,
            tool_name=tool_name,
            params=params,
            created_at=asyncio.get_event_loop().time(),
        )

        logger.info(
            "Approval requested: call_id=%s tool=%s", call_id, tool_name,
        )

        try:
            await asyncio.wait_for(event.wait(), timeout=self.APPROVAL_TIMEOUT)
            state = self._pending.get(call_id)
            return state is not None and state.state == ApprovalState.APPROVED
        except asyncio.TimeoutError:
            logger.warning("Approval timed out: call_id=%s", call_id)
            if call_id in self._pending:
                self._pending[call_id].state = ApprovalState.EXPIRED
            return False
        finally:
            self._approval_events.pop(call_id, None)
            self._pending.pop(call_id, None)

    def resolve_approval(self, call_id: str, approved: bool):
        pending = self._pending.get(call_id)
        if pending is None:
            logger.warning("resolve_approval: unknown call_id=%s", call_id)
            return
        pending.state = ApprovalState.APPROVED if approved else ApprovalState.DENIED
        event = self._approval_events.get(call_id)
        if event:
            event.set()
        logger.info("Approval %s: call_id=%s tool=%s",
                     pending.state.value, call_id, pending.tool_name)

    def get_pending_approvals(self) -> list[dict[str, Any]]:
        return [
            {
                "call_id": p.call_id,
                "tool_name": p.tool_name,
                "params": p.params,
                "state": p.state.value,
                "requires_input_schema": self._tools.get(p.tool_name, MCPTool(
                    name="", description="", input_schema={}, handler=lambda: None
                )).input_schema if p.tool_name in self._tools else {},
            }
            for p in self._pending.values()
            if p.state == ApprovalState.PENDING
        ]

    def list_tools(self) -> list[dict[str, Any]]:
        return [
            {
                "name": t.name,
                "description": t.description,
                "inputSchema": t.input_schema,
                "requires_approval": t.requires_approval,
            }
            for t in self._tools.values()
        ]

    # ── Streaming Tool Execution ─────────────────────────────────────────────

    async def stream_tool_call(
        self,
        tool_name: str,
        params: dict[str, Any],
        session_id: str,
    ) -> AsyncGenerator[dict[str, Any], None]:
        tool = self._tools.get(tool_name)
        if not tool:
            yield {"type": "error", "error": f"Unknown tool: {tool_name}"}
            return

        if tool.requires_approval:
            approved = await self._request_approval(tool_name, params, session_id)
            if not approved:
                yield {"type": "error", "error": "Tool call denied by user"}
                return

        yield {"type": "start", "tool": tool_name}
        try:
            result = await tool.handler(**params)
            yield {"type": "result", "data": result}
            self.memory.store_tool_call(
                session_id=session_id, tool_name=tool_name,
                params=params, result=result, approved=True,
            )
        except Exception as exc:
            yield {"type": "error", "error": str(exc)}
        yield {"type": "done", "tool": tool_name}

    # ── Built-in Tool Implementations ────────────────────────────────────────

    async def _tool_read_file(self, path: str, encoding: str = "utf-8") -> dict[str, Any]:
        file_path = Path(path).resolve()
        if not file_path.exists():
            return {"error": f"File not found: {path}"}
        content = file_path.read_text(encoding=encoding, errors="replace")
        return {
            "path": str(file_path),
            "content": content,
            "size_bytes": file_path.stat().st_size,
            "lines": content.count("\n") + 1,
        }

    async def _tool_write_file(
        self, path: str, content: str, encoding: str = "utf-8"
    ) -> dict[str, Any]:
        file_path = Path(path).resolve()
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_text(content, encoding=encoding)
        return {"path": str(file_path), "bytes_written": len(content.encode(encoding))}

    async def _tool_run_terminal(
        self, command: str, cwd: str = ".", timeout_seconds: int = 30
    ) -> dict[str, Any]:
        proc = await asyncio.create_subprocess_shell(
            command,
            cwd=cwd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout, stderr = await asyncio.wait_for(
                proc.communicate(), timeout=timeout_seconds
            )
        except asyncio.TimeoutError:
            proc.kill()
            return {"error": f"Command timed out after {timeout_seconds}s", "command": command}

        return {
            "command": command,
            "exit_code": proc.returncode,
            "stdout": stdout.decode(errors="replace"),
            "stderr": stderr.decode(errors="replace"),
        }

    async def _tool_list_tools(self) -> dict[str, Any]:
        return {"tools": self.list_tools()}

    async def _tool_search_workspace(
        self, pattern: str, max_results: int = 50
    ) -> dict[str, Any]:
        try:
            from pathlib import PurePosixPath
            matches = sorted(Path(".").glob(pattern))[:max_results]
            return {
                "pattern": pattern,
                "matches": [
                    {
                        "path": str(m),
                        "is_file": m.is_file(),
                        "size": m.stat().st_size if m.is_file() else 0,
                    }
                    for m in matches if not m.is_dir()
                ],
                "total": len(matches),
            }
        except Exception as exc:
            return {"error": str(exc), "pattern": pattern}
