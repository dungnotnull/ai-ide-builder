# MCP Integration Patch Notes — ai-ide-builder

## Patch: Native MCP Host in VS Code

**Target file:** `src/vs/workbench/contrib/chat/browser/chatAgent.ts` (upstream)
**Delta:** Add MCP tool registration, tool approval dialog, and streaming result relay

### Rationale
VS Code's existing chat API does not expose MCP tool calls to extensions. The patch adds:
1. A `McpHostService` singleton that Python backend can register tools with
2. An `ToolApprovalProvider` that shows VS Code's native info-message dialog
3. A `McpResultStreamHandler` that relays streaming results to the extension WebSocket

### Patch Summary (conceptual diff)

```diff
// src/vs/workbench/contrib/aiide/mcp/mcpHostService.ts (NEW FILE)
+ export class McpHostService extends Disposable implements IMcpHostService {
+   private readonly _tools = new Map<string, McpTool>();
+   private readonly _pendingApprovals = new Map<string, DeferredPromise<boolean>>();
+
+   registerTool(name: string, schema: McpToolSchema): void {
+     this._tools.set(name, { name, schema });
+   }
+
+   async requestApproval(callId: string, toolName: string, params: unknown): Promise<boolean> {
+     const choice = await vscode.window.showInformationMessage(
+       `AI agent wants to run: ${toolName}`,
+       { detail: JSON.stringify(params, null, 2) },
+       'Approve', 'Deny'
+     );
+     return choice === 'Approve';
+   }
+ }
```

### Python Backend Integration
The Python `MCPServer` communicates with this service via the WebSocket channel:
- `POST /mcp/tool` → Python validates, creates `PendingApproval`
- Python notifies VS Code extension via WebSocket: `{type: "mcp_approval_required", call_id, tool_name, params}`
- VS Code extension calls `McpHostService.requestApproval()` → shows dialog
- User response sent back: `POST /mcp/approve/{call_id}` or `/mcp/deny/{call_id}`
- Python `MCPServer.approve_call(call_id)` / `deny_call(call_id)` resolves the approval event
