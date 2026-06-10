import * as vscode from "vscode";

export interface AnalyzeRequest {
  session_id: string;
  file_path: string;
  language: string;
  code: string;
  action: string;
  refactor_goal?: string;
  context_snippet?: string;
}

export interface DiagnosticResult {
  line: number;
  message: string;
  severity: "error" | "warning" | "info" | "hint";
  fix?: string;
  code?: string;
}

export interface AnalyzeResponse {
  session_id: string;
  result: {
    diagnostics: DiagnosticResult[];
    explanation?: string;
    refactored_code?: string;
    summary?: string;
  };
}

export interface McpToolRequest {
  session_id: string;
  tool_name: string;
  params: Record<string, unknown>;
  require_approval: boolean;
}

export interface McpToolResponse {
  call_id: string;
  status: "pending" | "approved" | "denied" | "completed" | "failed";
  result?: unknown;
  error?: string;
}

export interface McpPendingCall {
  call_id: string;
  tool_name: string;
  params: Record<string, unknown>;
  status: string;
}

export interface HealthResponse {
  status: string;
  version: string;
  model: string;
}

export interface StatusResponse {
  uptime: number;
  sessions: number;
  pending_calls: number;
  providers: Record<string, string>;
}

export interface StreamToken {
  type: "token";
  data: string;
}

export interface StreamDone {
  type: "done";
  result: AnalyzeResponse;
}

export interface StreamError {
  type: "error";
  message: string;
}

export type StreamMessage = StreamToken | StreamDone | StreamError;

export type TokenCallback = (token: string) => void;
export type DoneCallback = (result: AnalyzeResponse) => void;
export type ErrorCallback = (error: string) => void;

export class BackendClient {
  private baseUrl: string;
  private sessionId: string;
  private ws: WebSocket | null = null;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private tokenCallbacks: Set<TokenCallback> = new Set();
  private doneCallbacks: Set<DoneCallback> = new Set();
  private errorCallbacks: Set<ErrorCallback> = new Set();
  private connected = false;

  constructor() {
    this.sessionId = this.generateSessionId();
    this.baseUrl = this.getBackendUrl();
    vscode.workspace.onDidChangeConfiguration((e) => {
      if (e.affectsConfiguration("ai-ide-builder.agentBackendUrl")) {
        this.baseUrl = this.getBackendUrl();
        this.reconnect();
      }
    });
  }

  private getBackendUrl(): string {
    const config = vscode.workspace.getConfiguration("ai-ide-builder");
    return config.get<string>("agentBackendUrl", "http://127.0.0.1:8765");
  }

  private generateSessionId(): string {
    const crypto = require("crypto");
    return crypto.randomUUID();
  }

  getSessionId(): string {
    return this.sessionId;
  }

  isConnected(): boolean {
    return this.connected;
  }

  private buildWsUrl(): string {
    const url = new URL(this.baseUrl);
    const protocol = url.protocol === "https:" ? "wss:" : "ws:";
    return `${protocol}//${url.host}/ws/${this.sessionId}`;
  }

  connectWebSocket(): void {
    const streamingEnabled = vscode.workspace
      .getConfiguration("ai-ide-builder")
      .get<boolean>("streamingEnabled", true);

    if (!streamingEnabled) {
      return;
    }

    this.disconnectWebSocket();

    try {
      this.ws = new WebSocket(this.buildWsUrl());

      this.ws.onopen = () => {
        this.connected = true;
      };

      this.ws.onmessage = (event: MessageEvent) => {
        try {
          const msg: StreamMessage = JSON.parse(event.data as string);
          if (msg.type === "token") {
            this.tokenCallbacks.forEach((cb) => cb(msg.data));
          } else if (msg.type === "done") {
            this.doneCallbacks.forEach((cb) => cb(msg.result));
          } else if (msg.type === "error") {
            this.errorCallbacks.forEach((cb) => cb(msg.message));
          }
        } catch {
          // ignore malformed messages
        }
      };

      this.ws.onclose = () => {
        this.connected = false;
        this.scheduleReconnect();
      };

      this.ws.onerror = () => {
        this.connected = false;
      };
    } catch {
      this.connected = false;
      this.scheduleReconnect();
    }
  }

  private disconnectWebSocket(): void {
    if (this.reconnectTimer !== null) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    if (this.ws) {
      this.ws.onclose = null;
      this.ws.onerror = null;
      this.ws.onmessage = null;
      this.ws.close();
      this.ws = null;
    }
    this.connected = false;
  }

  private scheduleReconnect(): void {
    if (this.reconnectTimer !== null) {
      return;
    }
    this.reconnectTimer = setTimeout(() => {
      this.reconnectTimer = null;
      this.connectWebSocket();
    }, 5000);
  }

  private reconnect(): void {
    this.disconnectWebSocket();
    this.connectWebSocket();
  }

  onToken(cb: TokenCallback): () => void {
    this.tokenCallbacks.add(cb);
    return () => { this.tokenCallbacks.delete(cb); };
  }

  onDone(cb: DoneCallback): () => void {
    this.doneCallbacks.add(cb);
    return () => { this.doneCallbacks.delete(cb); };
  }

  onError(cb: ErrorCallback): () => void {
    this.errorCallbacks.add(cb);
    return () => { this.errorCallbacks.delete(cb); };
  }

  async health(): Promise<HealthResponse> {
    const resp = await fetch(`${this.baseUrl}/health`);
    if (!resp.ok) {
      throw new Error(`Health check failed: ${resp.status}`);
    }
    return resp.json() as Promise<HealthResponse>;
  }

  async status(): Promise<StatusResponse> {
    const resp = await fetch(`${this.baseUrl}/status`);
    if (!resp.ok) {
      throw new Error(`Status check failed: ${resp.status}`);
    }
    return resp.json() as Promise<StatusResponse>;
  }

  async analyze(req: Partial<AnalyzeRequest> & Pick<AnalyzeRequest, "code" | "action">): Promise<AnalyzeResponse> {
    const body: AnalyzeRequest = {
      session_id: this.sessionId,
      file_path: req.file_path ?? "",
      language: req.language ?? "",
      code: req.code,
      action: req.action,
      refactor_goal: req.refactor_goal,
      context_snippet: req.context_snippet,
    };

    const resp = await fetch(`${this.baseUrl}/analyze`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });

    if (!resp.ok) {
      const text = await resp.text();
      throw new Error(`Analyze request failed (${resp.status}): ${text}`);
    }

    return resp.json() as Promise<AnalyzeResponse>;
  }

  async callMcpTool(req: Omit<McpToolRequest, "session_id">): Promise<McpToolResponse> {
    const resp = await fetch(`${this.baseUrl}/mcp/tool`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        session_id: this.sessionId,
        ...req,
      }),
    });

    if (!resp.ok) {
      const text = await resp.text();
      throw new Error(`MCP tool call failed (${resp.status}): ${text}`);
    }

    return resp.json() as Promise<McpToolResponse>;
  }

  async mcpJsonRpc(method: string, params: Record<string, unknown>): Promise<unknown> {
    const resp = await fetch(`${this.baseUrl}/mcp/jsonrpc`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        jsonrpc: "2.0",
        id: Date.now(),
        method,
        params,
      }),
    });

    if (!resp.ok) {
      const text = await resp.text();
      throw new Error(`MCP JSON-RPC failed (${resp.status}): ${text}`);
    }

    return resp.json();
  }

  async getPendingMcpCalls(): Promise<McpPendingCall[]> {
    const resp = await fetch(`${this.baseUrl}/mcp/pending`);
    if (!resp.ok) {
      throw new Error(`Failed to fetch pending calls: ${resp.status}`);
    }
    return resp.json() as Promise<McpPendingCall[]>;
  }

  async approveMcpCall(callId: string): Promise<McpToolResponse> {
    const resp = await fetch(`${this.baseUrl}/mcp/approve/${callId}`, {
      method: "POST",
    });
    if (!resp.ok) {
      throw new Error(`Failed to approve call: ${resp.status}`);
    }
    return resp.json() as Promise<McpToolResponse>;
  }

  async denyMcpCall(callId: string): Promise<McpToolResponse> {
    const resp = await fetch(`${this.baseUrl}/mcp/deny/${callId}`, {
      method: "POST",
    });
    if (!resp.ok) {
      throw new Error(`Failed to deny call: ${resp.status}`);
    }
    return resp.json() as Promise<McpToolResponse>;
  }

  async browse(sessionId: string, url: string, action: string, selector?: string): Promise<unknown> {
    const resp = await fetch(`${this.baseUrl}/browser`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        session_id: sessionId,
        url,
        action,
        selector,
      }),
    });
    if (!resp.ok) {
      throw new Error(`Browser action failed: ${resp.status}`);
    }
    return resp.json();
  }

  async manageExtensions(sessionId: string, extensionIds: string[], action: string): Promise<unknown> {
    const resp = await fetch(`${this.baseUrl}/extension`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        session_id: sessionId,
        extension_ids: extensionIds,
        action,
      }),
    });
    if (!resp.ok) {
      throw new Error(`Extension action failed: ${resp.status}`);
    }
    return resp.json();
  }

  async getHistory(sessionId?: string): Promise<unknown> {
    const id = sessionId ?? this.sessionId;
    const resp = await fetch(`${this.baseUrl}/session/${id}/history`);
    if (!resp.ok) {
      throw new Error(`Failed to get history: ${resp.status}`);
    }
    return resp.json();
  }

  async scanWorkspace(rootPath: string, pattern?: string): Promise<unknown> {
    const resp = await fetch(`${this.baseUrl}/workspace/scan`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        session_id: this.sessionId,
        root_path: rootPath,
        pattern: pattern ?? "**/*",
      }),
    });
    if (!resp.ok) {
      throw new Error(`Workspace scan failed: ${resp.status}`);
    }
    return resp.json();
  }

  dispose(): void {
    this.disconnectWebSocket();
    this.tokenCallbacks.clear();
    this.doneCallbacks.clear();
    this.errorCallbacks.clear();
  }
}
