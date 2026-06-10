"""
ai-ide-builder — FastAPI backend for AI-native VS Code IDE.
HTTP + WebSocket endpoints consumed by the VS Code extension.
"""

import asyncio
import logging
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

sys.path.insert(0, str(Path(__file__).parent.parent))

from agent.memory.memory_manager import MemoryManager
from agent.orchestrator import Orchestrator

from agent.config import load_config

config = load_config()

logging.basicConfig(
    level=getattr(logging, config.get("logging", {}).get("level", "INFO")),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("ai-ide-builder")

memory = MemoryManager()
orchestrator: Orchestrator | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global orchestrator
    orchestrator = Orchestrator(memory=memory)
    await orchestrator.startup()
    logger.info("ai-ide-builder agent started on localhost:8765")
    yield
    await orchestrator.shutdown()
    logger.info("ai-ide-builder agent stopped")


app = FastAPI(
    title="ai-ide-builder Agent",
    description="AI-native IDE backend — code analysis, MCP runtime, CloakBrowser bridge",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["vscode-webview://*", "http://localhost:*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Request / Response models ────────────────────────────────────────────────

class AnalyzeRequest(BaseModel):
    session_id: str
    file_path: str
    language: str
    code: str
    action: str  # "review" | "explain" | "refactor" | "security"
    refactor_goal: str = ""
    context_snippet: str = ""


class MCPToolRequest(BaseModel):
    session_id: str
    tool_name: str
    params: dict[str, Any]
    require_approval: bool = True


class MCPJSONRPCRequest(BaseModel):
    jsonrpc: str = "2.0"
    id: str | int | None = None
    method: str = ""
    params: dict[str, Any] = {}


class MCPApprovalResolve(BaseModel):
    call_id: str
    approved: bool


class BrowserRequest(BaseModel):
    session_id: str
    url: str
    action: str  # "navigate" | "extract" | "screenshot" | "interact"
    selector: str = ""
    value: str = ""


class ExtensionRequest(BaseModel):
    session_id: str
    extension_ids: list[str]
    action: str  # "install" | "bundle" | "configure" | "manifest" | "validate_manifest"


class WorkspaceScanRequest(BaseModel):
    session_id: str
    root_path: str = "."
    pattern: str = "**/*.py"
    max_files: int = 500


# ── Health & Status ──────────────────────────────────────────────────────────

@app.get("/health")
async def health():
    mcp_tool_count = 0
    if orchestrator and orchestrator.mcp_server:
        mcp_tool_count = len(orchestrator.mcp_server.list_tools())
    return {
        "status": "ok",
        "agent": "ai-ide-builder",
        "version": "1.0.0",
        "mcp_tools": mcp_tool_count,
    }


@app.get("/status")
async def status():
    return {
        "version": "1.0.0",
        "modules": {
            "code_analyzer": orchestrator.code_analyzer is not None,
            "mcp_server": orchestrator.mcp_server is not None,
            "extension_manager": orchestrator.extension_manager is not None,
            "browser_bridge": orchestrator.browser_bridge is not None,
        },
        "mcp_tools": orchestrator.mcp_server.list_tools() if orchestrator.mcp_server else [],
        "browser_available": (
            orchestrator.browser_bridge._available if orchestrator.browser_bridge else False
        ),
    }


# ── Code Analysis ────────────────────────────────────────────────────────────

@app.post("/analyze")
async def analyze_code(req: AnalyzeRequest):
    try:
        result = await orchestrator.route(
            action=req.action,
            payload={
                "session_id": req.session_id,
                "file_path": req.file_path,
                "language": req.language,
                "code": req.code,
                "refactor_goal": req.refactor_goal,
                "context_snippet": req.context_snippet,
            },
        )
        return {"status": "ok", "result": result}
    except Exception as exc:
        logger.exception("analyze_code failed")
        raise HTTPException(status_code=500, detail=str(exc))


# ── MCP Tool Calls ───────────────────────────────────────────────────────────

@app.post("/mcp/tool")
async def mcp_tool_call(req: MCPToolRequest):
    try:
        result = await orchestrator.route(
            action="mcp_tool",
            payload={
                "session_id": req.session_id,
                "tool_name": req.tool_name,
                "params": req.params,
                "require_approval": req.require_approval,
            },
        )
        return {"status": "ok", "result": result}
    except Exception as exc:
        logger.exception("mcp_tool_call failed")
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/mcp/jsonrpc")
async def mcp_jsonrpc(req: MCPJSONRPCRequest):
    try:
        from agent.modules.mcp_server import JSONRPCRequest
        rpc_req = JSONRPCRequest(
            jsonrpc=req.jsonrpc, id=req.id,
            method=req.method, params={**req.params, "_session_id": "jsonrpc"},
        )
        response = await orchestrator.mcp_server.handle_jsonrpc(rpc_req)
        return response.to_dict()
    except Exception as exc:
        logger.exception("mcp_jsonrpc failed")
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/mcp/pending")
async def mcp_pending_approvals():
    if not orchestrator.mcp_server:
        return {"pending": []}
    return {"pending": orchestrator.mcp_server.get_pending_approvals()}


@app.post("/mcp/approve/{call_id}")
async def mcp_approve(call_id: str):
    if not orchestrator.mcp_server:
        raise HTTPException(status_code=503, detail="MCP server not initialized")
    orchestrator.mcp_server.resolve_approval(call_id, approved=True)
    return {"status": "ok", "call_id": call_id, "resolved": "approved"}


@app.post("/mcp/deny/{call_id}")
async def mcp_deny(call_id: str):
    if not orchestrator.mcp_server:
        raise HTTPException(status_code=503, detail="MCP server not initialized")
    orchestrator.mcp_server.resolve_approval(call_id, approved=False)
    return {"status": "ok", "call_id": call_id, "resolved": "denied"}


# ── Browser ──────────────────────────────────────────────────────────────────

@app.post("/browser")
async def browser_action(req: BrowserRequest):
    try:
        result = await orchestrator.route(
            action="browser",
            payload={
                "session_id": req.session_id,
                "url": req.url,
                "action": req.action,
                "selector": req.selector,
                "value": req.value,
            },
        )
        return {"status": "ok", "result": result}
    except Exception as exc:
        logger.exception("browser_action failed")
        raise HTTPException(status_code=500, detail=str(exc))


# ── Extensions ───────────────────────────────────────────────────────────────

@app.post("/extension")
async def extension_action(req: ExtensionRequest):
    try:
        result = await orchestrator.route(
            action="extension",
            payload={
                "session_id": req.session_id,
                "extension_ids": req.extension_ids,
                "action": req.action,
            },
        )
        return {"status": "ok", "result": result}
    except Exception as exc:
        logger.exception("extension_action failed")
        raise HTTPException(status_code=500, detail=str(exc))


# ── Session & Memory ─────────────────────────────────────────────────────────

@app.get("/session/{session_id}/history")
async def session_history(session_id: str, limit: int = 20):
    history = memory.get_history(session_id, limit=limit)
    return {"session_id": session_id, "history": history}


@app.delete("/session/{session_id}")
async def session_clear(session_id: str):
    history = memory.get_history(session_id, limit=1)
    if not history:
        raise HTTPException(status_code=404, detail="Session not found")
    return {"status": "ok", "message": f"Session {session_id} has {len(memory.get_history(session_id))} records"}


@app.get("/session/{session_id}/tool-stats")
async def session_tool_stats(session_id: str):
    stats = memory.get_tool_call_stats(session_id)
    return {"session_id": session_id, "tool_stats": stats}


# ── Workspace ────────────────────────────────────────────────────────────────

@app.post("/workspace/scan")
async def workspace_scan(req: WorkspaceScanRequest):
    try:
        root = Path(req.root_path).resolve()
        if not root.exists():
            raise HTTPException(status_code=400, detail=f"Path not found: {req.root_path}")

        files: list[dict[str, Any]] = []
        for fp in sorted(root.glob(req.pattern)):
            if fp.is_file() and len(files) < req.max_files:
                rel = str(fp.relative_to(root))
                lang_map = {
                    ".py": "python", ".js": "javascript", ".ts": "typescript",
                    ".tsx": "typescriptreact", ".jsx": "javascriptreact",
                    ".rs": "rust", ".go": "go", ".java": "java",
                    ".c": "c", ".cpp": "cpp", ".h": "c",
                }
                lang = lang_map.get(fp.suffix, "")
                files.append({
                    "path": rel,
                    "language": lang,
                    "size": fp.stat().st_size,
                    "modified": fp.stat().st_mtime,
                })
                if lang:
                    memory.index_file(rel, lang)

        return {
            "root": str(root),
            "pattern": req.pattern,
            "files_found": len(files),
            "files": files,
        }
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("workspace_scan failed")
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/workspace/context")
async def workspace_context():
    ctx = memory.get_workspace_context("any")
    return {"workspace_context": ctx}


# ── HF Models ────────────────────────────────────────────────────────────────

@app.get("/models")
async def models_status():
    if not orchestrator.code_analyzer:
        return {"models": {}, "error": "Code analyzer not initialized"}
    from tools.hf_model_manager import HFModelManager, MODEL_REGISTRY
    return {
        "available": {
            name: {
                "model_id": spec["model_id"],
                "task": spec["task"],
                "description": spec["description"],
            }
            for name, spec in MODEL_REGISTRY.items()
        },
    }


# ── WebSocket (streaming) ───────────────────────────────────────────────────

@app.websocket("/ws/{session_id}")
async def websocket_endpoint(websocket: WebSocket, session_id: str):
    await websocket.accept()
    logger.info("WebSocket connected: session=%s", session_id)

    try:
        while True:
            data = await websocket.receive_json()
            action = data.get("action", "review")

            mcp_method = data.get("method", "")
            if mcp_method:
                from agent.modules.mcp_server import JSONRPCRequest
                rpc_req = JSONRPCRequest(
                    jsonrpc=data.get("jsonrpc", "2.0"),
                    id=data.get("id"),
                    method=mcp_method,
                    params={**data.get("params", {}), "_session_id": session_id},
                )
                response = await orchestrator.mcp_server.handle_jsonrpc(rpc_req)
                await websocket.send_json(response.to_dict())
                continue

            async def stream_token(token: str):
                await websocket.send_json({"type": "token", "data": token})

            result = await orchestrator.route(
                action=action,
                payload={**data, "session_id": session_id},
                stream_callback=stream_token,
            )
            await websocket.send_json({"type": "done", "result": result})

    except WebSocketDisconnect:
        logger.info("WebSocket disconnected: session=%s", session_id)
    except Exception as exc:
        logger.exception("WebSocket error: session=%s", session_id)
        try:
            await websocket.send_json({"type": "error", "message": str(exc)})
        except Exception:
            pass


# ── CLI entry point ──────────────────────────────────────────────────────────

def main():
    server_cfg = config.get("server", {})
    uvicorn.run(
        "agent.main:app",
        host=server_cfg.get("host", "127.0.0.1"),
        port=server_cfg.get("port", 8765),
        log_level=server_cfg.get("log_level", "info").lower(),
        reload=server_cfg.get("reload", False),
    )


if __name__ == "__main__":
    main()
