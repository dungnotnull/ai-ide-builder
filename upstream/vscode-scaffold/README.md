# VS Code Fork Scaffold — ai-ide-builder

## Upstream Reference
- **Repository:** microsoft/vscode
- **Tag:** v1.95.3
- **License:** MIT
- **Fork Date:** 2026-06-08

## Improvement Delta (vs upstream v1.95.3)

| Feature | Upstream | ai-ide-builder |
|---------|----------|----------------|
| MCP Runtime | Not included | Native MCP host (tool registration, approval, streaming) |
| AI Inline Review | Via extensions only | Native diagnostic provider hooked to Python backend |
| CloakBrowser | Not included | WebView2 side-panel with CDP IPC bridge |
| Claude Code | Manual install | Pre-configured, auto-installed on first run |
| AI Extension Pack | Manual | Auto-installed bundle of 8 curated AI extensions |
| Agent Backend | Not included | Local FastAPI server (localhost:8765) pre-bundled |
| Ghost Text Streaming | Editor suggestion API | WebSocket streaming from LLM → real-time ghost text |

## Extension API Hooks Used

```typescript
// Key VS Code APIs used by the ai-ide-builder extension

// Inline suggestions (ghost text)
vscode.languages.registerInlineCompletionItemProvider(selector, provider)

// Diagnostic markers (squiggles)
vscode.languages.createDiagnosticCollection('ai-ide-builder')

// Side panel WebView (CloakBrowser)
vscode.window.createWebviewPanel('cloakbrowser', 'CloakBrowser', vscode.ViewColumn.Two, {
  enableScripts: true,
  retainContextWhenHidden: true,
})

// Command palette actions
vscode.commands.registerCommand('ai-ide-builder.reviewSelection', async () => { ... })
vscode.commands.registerCommand('ai-ide-builder.explainSelection', async () => { ... })
vscode.commands.registerCommand('ai-ide-builder.refactorSelection', async () => { ... })

// MCP tool approval dialog
vscode.window.showInformationMessage(
  `MCP Tool Request: ${toolName}\nParams: ${JSON.stringify(params)}`,
  'Approve', 'Deny'
)

// File save trigger
vscode.workspace.onDidSaveTextDocument(doc => { ... })

// Status bar (agent connection indicator)
const statusBar = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Right)
statusBar.text = '$(sparkle) AI IDE Ready'
```

## TypeScript Extension Entry Point Scaffold

```typescript
// src/extension.ts (scaffold — full implementation in Phase 2)
import * as vscode from 'vscode';

const AGENT_URL = 'http://127.0.0.1:8765';

export function activate(context: vscode.ExtensionContext) {
    const statusBar = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Right);
    statusBar.text = '$(loading~spin) Connecting AI IDE Agent...';
    statusBar.show();

    // Check backend health
    fetch(`${AGENT_URL}/health`)
        .then(r => r.json())
        .then(data => {
            statusBar.text = '$(sparkle) AI IDE';
            statusBar.tooltip = `Agent: ${data.version} | Model: claude-opus-4-8`;
        })
        .catch(() => {
            statusBar.text = '$(error) AI IDE Offline';
        });

    // Register review command
    context.subscriptions.push(
        vscode.commands.registerCommand('ai-ide-builder.reviewSelection', async () => {
            const editor = vscode.window.activeTextEditor;
            if (!editor) return;
            const code = editor.document.getText(editor.selection);
            const response = await fetch(`${AGENT_URL}/analyze`, {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({
                    session_id: vscode.env.sessionId,
                    file_path: editor.document.fileName,
                    language: editor.document.languageId,
                    code,
                    action: 'review',
                }),
            });
            const result = await response.json();
            applyDiagnostics(editor.document, result.result.diagnostics);
        })
    );
}

function applyDiagnostics(document: vscode.TextDocument, diagnostics: any[]) {
    const collection = vscode.languages.createDiagnosticCollection('ai-ide-builder');
    const vsDiagnostics = diagnostics.map(d => {
        const line = Math.max(0, (d.line || 1) - 1);
        const range = document.lineAt(line).range;
        const severity = d.severity === 'error'
            ? vscode.DiagnosticSeverity.Error
            : d.severity === 'warning'
            ? vscode.DiagnosticSeverity.Warning
            : vscode.DiagnosticSeverity.Information;
        const diagnostic = new vscode.Diagnostic(range, d.message, severity);
        diagnostic.source = 'ai-ide-builder';
        diagnostic.code = d.fix || undefined;
        return diagnostic;
    });
    collection.set(document.uri, vsDiagnostics);
}

export function deactivate() {}
```

## Build Instructions (Phase 2)

```bash
# Install VS Code extension development dependencies
npm install -g @vscode/vsce yo generator-code

# Scaffold new extension (one-time)
yo code --extensionType typescript --extensionName ai-ide-builder

# Package for distribution
vsce package

# Install locally
code --install-extension ai-ide-builder-1.0.0.vsix
```
