import * as vscode from "vscode";
import { BackendClient, McpPendingCall } from "../client/backendClient";

interface PanelState {
  lastExplanation: string | null;
  lastDiagnosticsCount: number;
  lastAction: string | null;
  streamingText: string;
  mcpPendingCalls: McpPendingCall[];
}

export class AgentPanel {
  private panel: vscode.WebviewPanel | null = null;
  private client: BackendClient;
  private state: PanelState = {
    lastExplanation: null,
    lastDiagnosticsCount: 0,
    lastAction: null,
    streamingText: "",
    mcpPendingCalls: [],
  };

  constructor(client: BackendClient) {
    this.client = client;

    this.client.onToken((token) => {
      this.state.streamingText += token;
      this.postToWebview({ type: "streaming", text: this.state.streamingText });
    });

    this.client.onDone((result) => {
      this.state.streamingText = "";
      if (result.result?.explanation) {
        this.state.lastExplanation = result.result.explanation;
      }
      if (result.result?.diagnostics) {
        this.state.lastDiagnosticsCount = result.result.diagnostics.length;
      }
      this.postToWebview({
        type: "result",
        explanation: result.result?.explanation ?? null,
        refactoredCode: result.result?.refactored_code ?? null,
        summary: result.result?.summary ?? null,
        diagnosticsCount: result.result?.diagnostics?.length ?? 0,
      });
    });

    this.client.onError((message) => {
      this.state.streamingText = "";
      this.postToWebview({ type: "error", message });
    });
  }

  show(): void {
    if (this.panel) {
      this.panel.reveal(vscode.ViewColumn.Beside);
      return;
    }

    this.panel = vscode.window.createWebviewPanel(
      "ai-ide-builder-agent",
      "AI IDE Agent",
      vscode.ViewColumn.Beside,
      {
        enableScripts: true,
        retainContextWhenHidden: true,
        localResourceRoots: [],
      }
    );

    this.panel.webview.html = this.getWebviewHtml();
    this.panel.onDidDispose(() => { this.panel = null; });

    this.panel.webview.onDidReceiveMessage(async (msg) => {
      await this.handleWebviewMessage(msg);
    });
  }

  setAction(action: string): void {
    this.state.lastAction = action;
    this.state.streamingText = "";
    this.postToWebview({ type: "action", action });
  }

  showExplanation(text: string): void {
    this.state.lastExplanation = text;
    this.postToWebview({ type: "result", explanation: text, refactoredCode: null, summary: null, diagnosticsCount: 0 });
  }

  showRefactoredCode(code: string): void {
    this.postToWebview({ type: "result", explanation: null, refactoredCode: code, summary: null, diagnosticsCount: 0 });
  }

  showError(message: string): void {
    this.postToWebview({ type: "error", message });
  }

  private async handleWebviewMessage(msg: { command: string; data?: unknown }): Promise<void> {
    switch (msg.command) {
      case "refreshPending": {
        try {
          const calls = await this.client.getPendingMcpCalls();
          this.state.mcpPendingCalls = calls;
          this.postToWebview({ type: "mcpPending", calls });
        } catch {
          this.postToWebview({ type: "mcpPending", calls: [] });
        }
        break;
      }
      case "approveCall": {
        const callId = msg.data as string;
        if (callId) {
          try {
            await this.client.approveMcpCall(callId);
            this.postToWebview({ type: "mcpApproved", callId });
            const calls = await this.client.getPendingMcpCalls();
            this.state.mcpPendingCalls = calls;
            this.postToWebview({ type: "mcpPending", calls });
          } catch (err) {
            this.postToWebview({ type: "error", message: `Approval failed: ${String(err)}` });
          }
        }
        break;
      }
      case "denyCall": {
        const denyCallId = msg.data as string;
        if (denyCallId) {
          try {
            await this.client.denyMcpCall(denyCallId);
            this.postToWebview({ type: "mcpDenied", callId: denyCallId });
            const pendingCalls = await this.client.getPendingMcpCalls();
            this.state.mcpPendingCalls = pendingCalls;
            this.postToWebview({ type: "mcpPending", calls: pendingCalls });
          } catch (err) {
            this.postToWebview({ type: "error", message: `Denial failed: ${String(err)}` });
          }
        }
        break;
      }
    }
  }

  private postToWebview(message: Record<string, unknown>): void {
    this.panel?.webview.postMessage(message).catch(() => {});
  }

  private getWebviewHtml(): string {
    return /*html*/ `<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline';">
  <title>AI IDE Agent</title>
  <style>
    :root {
      --bg: var(--vscode-editor-background);
      --fg: var(--vscode-editor-foreground);
      --accent: var(--vscode-button-background);
      --accent-fg: var(--vscode-button-foreground);
      --error: var(--vscode-errorForeground);
      --border: var(--vscode-panel-border);
      --code-bg: var(--vscode-textCodeBlock-background);
    }
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      font-family: var(--vscode-font-family);
      font-size: var(--vscode-font-size);
      color: var(--fg);
      background: var(--bg);
      padding: 12px;
      line-height: 1.5;
    }
    h2 { font-size: 14px; font-weight: 600; margin: 16px 0 8px; text-transform: uppercase; letter-spacing: 0.5px; opacity: 0.8; }
    .action-badge { display: inline-block; padding: 2px 8px; border-radius: 3px; background: var(--accent); color: var(--accent-fg); font-size: 11px; font-weight: 600; }
    .streaming { white-space: pre-wrap; word-break: break-word; font-family: var(--vscode-editor-font-family); font-size: 13px; min-height: 40px; padding: 8px; background: var(--code-bg); border-radius: 4px; border: 1px solid var(--border); }
    .explanation { white-space: pre-wrap; word-break: break-word; padding: 8px; background: var(--code-bg); border-radius: 4px; border: 1px solid var(--border); }
    .code-block { white-space: pre-wrap; word-break: break-word; font-family: var(--vscode-editor-font-family); font-size: 13px; padding: 8px; background: var(--code-bg); border-radius: 4px; border: 1px solid var(--border); overflow-x: auto; }
    .error-msg { color: var(--error); padding: 8px; background: rgba(255,0,0,0.05); border-radius: 4px; border: 1px solid var(--error); }
    .mcp-call { display: flex; align-items: center; justify-content: space-between; padding: 6px 8px; margin: 4px 0; background: var(--code-bg); border-radius: 3px; border: 1px solid var(--border); }
    .mcp-call-name { font-weight: 600; font-size: 12px; }
    .mcp-actions { display: flex; gap: 4px; }
    .btn { padding: 3px 10px; border: none; border-radius: 2px; cursor: pointer; font-size: 11px; font-weight: 600; }
    .btn-approve { background: #2ea043; color: #fff; }
    .btn-deny { background: #cf222e; color: #fff; }
    .btn-refresh { background: var(--accent); color: var(--accent-fg); margin: 8px 0; }
    .summary { opacity: 0.85; font-size: 12px; }
    .diagnostics-count { font-size: 12px; opacity: 0.7; }
    .empty { opacity: 0.5; font-style: italic; padding: 12px 0; }
    #content { min-height: 100px; }
  </style>
</head>
<body>
  <h2>AI IDE Agent</h2>
  <div id="actionBadge"></div>
  <div id="content">
    <p class="empty">Run a command to see results here.</p>
  </div>
  <h2>MCP Pending Calls</h2>
  <button class="btn btn-refresh" id="refreshBtn">Refresh</button>
  <div id="mcpCalls"><p class="empty">No pending MCP calls.</p></div>

  <script>
    const vscode = acquireVsCodeApi();
    let currentAction = null;

    function escapeHtml(text) {
      const d = document.createElement('div');
      d.textContent = text;
      return d.innerHTML;
    }

    function renderAction(action) {
      const el = document.getElementById('actionBadge');
      if (action) {
        el.innerHTML = '<span class="action-badge">' + escapeHtml(action) + '</span>';
      } else {
        el.innerHTML = '';
      }
    }

    function renderContent(data) {
      const el = document.getElementById('content');
      let html = '';
      if (data.streaming) {
        html += '<div class="streaming">' + escapeHtml(data.streamingText || '') + '<span class="cursor">|</span></div>';
      }
      if (data.explanation) {
        html += '<div class="explanation">' + escapeHtml(data.explanation) + '</div>';
      }
      if (data.refactoredCode) {
        html += '<h2>Refactored Code</h2><div class="code-block">' + escapeHtml(data.refactoredCode) + '</div>';
      }
      if (data.summary) {
        html += '<p class="summary">' + escapeHtml(data.summary) + '</p>';
      }
      if (data.diagnosticsCount > 0) {
        html += '<p class="diagnostics-count">' + data.diagnosticsCount + ' diagnostic(s) found.</p>';
      }
      if (data.errorMessage) {
        html += '<div class="error-msg">' + escapeHtml(data.errorMessage) + '</div>';
      }
      if (!html) {
        html = '<p class="empty">Run a command to see results here.</p>';
      }
      el.innerHTML = html;
    }

    function renderMcpCalls(calls) {
      const el = document.getElementById('mcpCalls');
      if (!calls || calls.length === 0) {
        el.innerHTML = '<p class="empty">No pending MCP calls.</p>';
        return;
      }
      el.innerHTML = calls.map(function(c) {
        return '<div class="mcp-call">' +
          '<span class="mcp-call-name">' + escapeHtml(c.tool_name) + '</span>' +
          '<div class="mcp-actions">' +
          '<button class="btn btn-approve" data-call-id="' + escapeHtml(c.call_id) + '">Approve</button>' +
          '<button class="btn btn-deny" data-call-id="' + escapeHtml(c.call_id) + '">Deny</button>' +
          '</div></div>';
      }).join('');
      el.querySelectorAll('.btn-approve').forEach(function(b) {
        b.addEventListener('click', function() { vscode.postMessage({ command: 'approveCall', data: b.dataset.callId }); });
      });
      el.querySelectorAll('.btn-deny').forEach(function(b) {
        b.addEventListener('click', function() { vscode.postMessage({ command: 'denyCall', data: b.dataset.callId }); });
      });
    }

    const state = { streaming: false, streamingText: '', explanation: null, refactoredCode: null, summary: null, diagnosticsCount: 0, errorMessage: null };

    window.addEventListener('message', function(event) {
      const msg = event.data;
      if (msg.type === 'action') {
        currentAction = msg.action;
        state.streaming = true;
        state.streamingText = '';
        state.explanation = null;
        state.refactoredCode = null;
        state.summary = null;
        state.diagnosticsCount = 0;
        state.errorMessage = null;
        renderAction(currentAction);
        renderContent(state);
      } else if (msg.type === 'streaming') {
        state.streaming = true;
        state.streamingText = msg.text;
        renderContent(state);
      } else if (msg.type === 'result') {
        state.streaming = false;
        state.streamingText = '';
        state.explanation = msg.explanation;
        state.refactoredCode = msg.refactoredCode;
        state.summary = msg.summary;
        state.diagnosticsCount = msg.diagnosticsCount;
        renderContent(state);
      } else if (msg.type === 'error') {
        state.streaming = false;
        state.streamingText = '';
        state.errorMessage = msg.message;
        renderContent(state);
      } else if (msg.type === 'mcpPending') {
        renderMcpCalls(msg.calls);
      }
    });

    document.getElementById('refreshBtn').addEventListener('click', function() {
      vscode.postMessage({ command: 'refreshPending' });
    });
  </script>
</body>
</html>`;
  }

  dispose(): void {
    this.panel?.dispose();
    this.panel = null;
  }
}
