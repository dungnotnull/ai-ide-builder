import * as vscode from "vscode";
import { BackendClient, AnalyzeResponse } from "../client/backendClient";
import { DiagnosticProvider } from "../providers/diagnosticProvider";
import { AgentPanel } from "../panel/agentPanel";

function getActiveEditor(): vscode.TextEditor | undefined {
  const editor = vscode.window.activeTextEditor;
  if (!editor) {
    vscode.window.showWarningMessage("No active editor.");
    return undefined;
  }
  return editor;
}

function getSelectionOrDocument(editor: vscode.TextEditor): { code: string; isSelection: boolean } {
  const selection = editor.selection;
  if (!selection.isEmpty) {
    return { code: editor.document.getText(selection), isSelection: true };
  }
  return { code: editor.document.getText(), isSelection: false };
}

async function runAnalysis(
  client: BackendClient,
  diagnosticProvider: DiagnosticProvider,
  panel: AgentPanel,
  action: string,
  options?: { refactorGoal?: string }
): Promise<void> {
  const editor = getActiveEditor();
  if (!editor) {
    return;
  }

  const { code, isSelection } = getSelectionOrDocument(editor);
  if (code.trim().length === 0) {
    vscode.window.showWarningMessage("No code to analyze.");
    return;
  }

  panel.show();
  panel.setAction(action);

  try {
    const response: AnalyzeResponse = await client.analyze({
      file_path: editor.document.fileName,
      language: editor.document.languageId,
      code,
      action,
      refactor_goal: options?.refactorGoal,
      context_snippet: isSelection ? undefined : code.split("\n").slice(0, 5).join("\n"),
    });

    if (response.result?.diagnostics && response.result.diagnostics.length > 0) {
      diagnosticProvider.setDiagnostics(editor.document, response.result.diagnostics);
    } else if (action === "review" || action === "security") {
      diagnosticProvider.clearDiagnostics(editor.document);
    }

    if (response.result?.explanation) {
      panel.showExplanation(response.result.explanation);
    }

    if (response.result?.refactored_code) {
      panel.showRefactoredCode(response.result.refactored_code);
    }

    if (response.result?.summary) {
      const item = await vscode.window.showInformationMessage(
        response.result.summary,
        "Apply Refactor",
        "Dismiss"
      );
      if (item === "Apply Refactor" && response.result.refactored_code) {
        await applyRefactor(editor, response.result.refactored_code, isSelection);
      }
    }
  } catch (err) {
    const message = err instanceof Error ? err.message : String(err);
    panel.showError(message);
    vscode.window.showErrorMessage(`AI IDE: ${message}`);
  }
}

async function applyRefactor(
  editor: vscode.TextEditor,
  refactoredCode: string,
  wasSelection: boolean
): Promise<void> {
  const selection = editor.selection;
  const edit = new vscode.WorkspaceEdit();

  if (wasSelection && !selection.isEmpty) {
    edit.replace(editor.document.uri, selection, refactoredCode);
  } else {
    const fullRange = new vscode.Range(
      editor.document.positionAt(0),
      editor.document.positionAt(editor.document.getText().length)
    );
    edit.replace(editor.document.uri, fullRange, refactoredCode);
  }

  await vscode.workspace.applyEdit(edit);
}

export function registerCommands(
  context: vscode.ExtensionContext,
  client: BackendClient,
  diagnosticProvider: DiagnosticProvider,
  panel: AgentPanel
): void {
  context.subscriptions.push(
    vscode.commands.registerCommand("ai-ide-builder.reviewSelection", async () => {
      await runAnalysis(client, diagnosticProvider, panel, "review");
    })
  );

  context.subscriptions.push(
    vscode.commands.registerCommand("ai-ide-builder.explainSelection", async () => {
      await runAnalysis(client, diagnosticProvider, panel, "explain");
    })
  );

  context.subscriptions.push(
    vscode.commands.registerCommand("ai-ide-builder.refactorSelection", async () => {
      const editor = getActiveEditor();
      if (!editor) {
        return;
      }

      const refactorGoal = await vscode.window.showInputBox({
        prompt: "Refactor goal (optional)",
        placeHolder: "e.g., simplify, optimize, make more readable",
      });

      await runAnalysis(client, diagnosticProvider, panel, "refactor", {
        refactorGoal: refactorGoal || undefined,
      });
    })
  );

  context.subscriptions.push(
    vscode.commands.registerCommand("ai-ide-builder.securityAudit", async () => {
      await runAnalysis(client, diagnosticProvider, panel, "security");
    })
  );

  context.subscriptions.push(
    vscode.commands.registerCommand("ai-ide-builder.lookUpDocs", async () => {
      const editor = getActiveEditor();
      if (!editor) {
        return;
      }

      const selection = editor.selection;
      const code = selection.isEmpty
        ? editor.document.lineAt(selection.active.line).text
        : editor.document.getText(selection);

      if (code.trim().length === 0) {
        vscode.window.showWarningMessage("Select code or place cursor on a line to look up docs.");
        return;
      }

      panel.show();
      panel.setAction("docs");

      try {
        const response = await client.analyze({
          file_path: editor.document.fileName,
          language: editor.document.languageId,
          code,
          action: "docs",
        });

        if (response.result?.explanation) {
          panel.showExplanation(response.result.explanation);
        }
      } catch (err) {
        const message = err instanceof Error ? err.message : String(err);
        panel.showError(message);
        vscode.window.showErrorMessage(`AI IDE: ${message}`);
      }
    })
  );
}
