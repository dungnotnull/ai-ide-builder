import * as vscode from "vscode";
import { BackendClient, HealthResponse } from "./client/backendClient";
import { InlineCompletionProvider } from "./providers/inlineCompletionProvider";
import { DiagnosticProvider } from "./providers/diagnosticProvider";
import { AgentPanel } from "./panel/agentPanel";
import { registerCommands } from "./commands";

let client: BackendClient;
let diagnosticProvider: DiagnosticProvider;
let panel: AgentPanel;
let healthCheckInterval: ReturnType<typeof setInterval> | null = null;

export async function activate(context: vscode.ExtensionContext): Promise<void> {
  client = new BackendClient();
  diagnosticProvider = new DiagnosticProvider();
  panel = new AgentPanel(client);

  const statusBar = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Right, 100);
  statusBar.command = "ai-ide-builder.reviewSelection";
  context.subscriptions.push(statusBar);

  statusBar.text = "$(loading~spin) AI IDE Connecting...";
  statusBar.tooltip = "AI IDE Builder - Checking backend connection";
  statusBar.show();

  const inlineProvider = new InlineCompletionProvider(client);
  const documentSelector: vscode.DocumentSelector = [
    { scheme: "file" },
    { scheme: "untitled" },
  ];

  context.subscriptions.push(
    vscode.languages.registerInlineCompletionItemProvider(
      documentSelector,
      inlineProvider
    )
  );

  context.subscriptions.push(
    vscode.workspace.onDidSaveTextDocument(async (document) => {
      const reviewOnSave = vscode.workspace
        .getConfiguration("ai-ide-builder")
        .get<boolean>("reviewOnSave", false);

      if (!reviewOnSave) {
        return;
      }

      const editor = vscode.window.visibleTextEditors.find(
        (e) => e.document === document
      );
      if (!editor) {
        return;
      }

      try {
        const response = await client.analyze({
          file_path: document.fileName,
          language: document.languageId,
          code: document.getText(),
          action: "review",
        });

        if (response.result?.diagnostics && response.result.diagnostics.length > 0) {
          diagnosticProvider.setDiagnostics(document, response.result.diagnostics);
        } else {
          diagnosticProvider.clearDiagnostics(document);
        }
      } catch {
        // silent on save — do not disrupt the user
      }
    })
  );

  context.subscriptions.push(
    vscode.workspace.onDidCloseTextDocument((document) => {
      diagnosticProvider.clearDiagnostics(document);
    })
  );

  registerCommands(context, client, diagnosticProvider, panel);

  const connected = await checkBackendHealth(statusBar);

  if (connected) {
    client.connectWebSocket();
  }

  healthCheckInterval = setInterval(async () => {
    await checkBackendHealth(statusBar);
  }, 30000);

  context.subscriptions.push({
    dispose: () => {
      if (healthCheckInterval !== null) {
        clearInterval(healthCheckInterval);
        healthCheckInterval = null;
      }
    },
  });

  context.subscriptions.push(
    vscode.commands.registerCommand("ai-ide-builder.showAgentPanel", () => {
      panel.show();
    })
  );

  context.subscriptions.push(
    { dispose: () => client.dispose() },
    diagnosticProvider,
    panel
  );
}

async function checkBackendHealth(
  statusBar: vscode.StatusBarItem
): Promise<boolean> {
  try {
    const health: HealthResponse = await client.health();
    statusBar.text = "$(sparkle) AI IDE";
    statusBar.tooltip = `AI IDE Builder\nBackend: ${health.version}\nModel: ${health.model}\nStatus: ${health.status}`;
    statusBar.backgroundColor = undefined;
    return true;
  } catch {
    statusBar.text = "$(error) AI IDE Offline";
    statusBar.tooltip = "AI IDE Builder - Backend unreachable. Start the agent server at localhost:8765.";
    statusBar.backgroundColor = new vscode.ThemeColor("statusBarItem.errorBackground");
    return false;
  }
}

export function deactivate(): void {
  client.dispose();
  diagnosticProvider.dispose();
  panel.dispose();
}
