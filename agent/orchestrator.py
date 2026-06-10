"""
Core agent orchestrator for ai-ide-builder.
Routes incoming requests to the appropriate module based on action type.
"""

import logging
from typing import Any, Awaitable, Callable

from agent.memory.memory_manager import MemoryManager
from agent.modules.code_analyzer import CodeAnalyzer
from agent.modules.cloakbrowser_bridge import CloakBrowserBridge
from agent.modules.extension_manager import ExtensionManager
from agent.modules.mcp_server import MCPServer

logger = logging.getLogger("ai-ide-builder.orchestrator")

StreamCallback = Callable[[str], Awaitable[None]] | None

VALID_ANALYZE_ACTIONS = {"review", "explain", "refactor", "security"}
VALID_EXTENSION_ACTIONS = {"install", "bundle", "configure", "manifest", "validate_manifest"}
VALID_BROWSER_ACTIONS = {"navigate", "extract", "screenshot", "interact"}


class Orchestrator:
    """
    Central dispatcher. Instantiates modules once and keeps them warm.
    All modules share the same memory_manager instance for cross-module context.
    """

    def __init__(self, memory: MemoryManager):
        self.memory = memory
        self.code_analyzer: CodeAnalyzer | None = None
        self.mcp_server: MCPServer | None = None
        self.extension_manager: ExtensionManager | None = None
        self.browser_bridge: CloakBrowserBridge | None = None

    async def startup(self):
        self.code_analyzer = CodeAnalyzer(memory=self.memory)
        self.mcp_server = MCPServer(memory=self.memory)
        self.extension_manager = ExtensionManager()
        self.browser_bridge = CloakBrowserBridge(memory=self.memory)

        await self.mcp_server.startup()
        await self.browser_bridge.startup()
        logger.info("All modules initialized")

    async def shutdown(self):
        if self.mcp_server:
            await self.mcp_server.shutdown()
        if self.browser_bridge:
            await self.browser_bridge.shutdown()
        logger.info("All modules shut down")

    async def route(
        self,
        action: str,
        payload: dict[str, Any],
        stream_callback: StreamCallback = None,
    ) -> dict[str, Any]:
        session_id = payload.get("session_id", "default")
        logger.info("route: action=%s session=%s", action, session_id)

        workspace_context = self.memory.get_workspace_context(session_id)
        if workspace_context:
            payload["workspace_context"] = workspace_context

        try:
            result = await self._dispatch(action, payload, stream_callback)

            self.memory.store_interaction(
                session_id=session_id,
                request={"action": action, **payload},
                response=result,
            )
            return result

        except Exception as exc:
            logger.exception("route error: action=%s", action)
            error_result = {"error": str(exc), "action": action}
            self.memory.store_interaction(
                session_id=session_id,
                request={"action": action, **payload},
                response=error_result,
            )
            return error_result

    async def _dispatch(
        self,
        action: str,
        payload: dict[str, Any],
        stream_callback: StreamCallback,
    ) -> dict[str, Any]:
        if action in VALID_ANALYZE_ACTIONS:
            return await self.code_analyzer.analyze(
                action=action, payload=payload, stream_callback=stream_callback,
            )

        if action == "mcp_tool":
            return await self.mcp_server.handle_tool_call(
                tool_name=payload["tool_name"],
                params=payload["params"],
                session_id=payload.get("session_id", "default"),
                require_approval=payload.get("require_approval", True),
            )

        if action == "browser":
            browser_action = payload.get("action", "navigate")
            if browser_action not in VALID_BROWSER_ACTIONS:
                return {"error": f"Invalid browser action: {browser_action}. "
                                 f"Valid: {VALID_BROWSER_ACTIONS}"}
            return await self.browser_bridge.execute(
                url=payload.get("url", ""),
                action=browser_action,
                selector=payload.get("selector", ""),
                session_id=payload.get("session_id", "default"),
                value=payload.get("value", ""),
            )

        if action == "extension":
            ext_action = payload.get("action", "install")
            if ext_action not in VALID_EXTENSION_ACTIONS:
                return {"error": f"Invalid extension action: {ext_action}. "
                                 f"Valid: {VALID_EXTENSION_ACTIONS}"}
            return await self.extension_manager.handle(
                action=ext_action,
                extension_ids=payload.get("extension_ids", []),
                session_id=payload.get("session_id", "default"),
            )

        return {"error": f"Unknown action: {action}. "
                         f"Valid: {VALID_ANALYZE_ACTIONS | {'mcp_tool', 'browser', 'extension'}}"}
