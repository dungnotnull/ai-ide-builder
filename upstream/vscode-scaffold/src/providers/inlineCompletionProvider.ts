import * as vscode from "vscode";
import { BackendClient, AnalyzeResponse } from "../client/backendClient";

export class InlineCompletionProvider implements vscode.InlineCompletionItemProvider {
  private client: BackendClient;

  constructor(client: BackendClient) {
    this.client = client;
  }

  async provideInlineCompletionItems(
    document: vscode.TextDocument,
    position: vscode.Position,
    context: vscode.InlineCompletionContext,
    token: vscode.CancellationToken
  ): Promise<vscode.InlineCompletionItem[] | vscode.InlineCompletionList | undefined> {
    if (token.isCancellationRequested) {
      return undefined;
    }

    const triggerKind = context.triggerKind;
    if (
      triggerKind === vscode.InlineCompletionTriggerKind.InvokeAutomatic &&
      context.selectedCompletionInfo
    ) {
      return undefined;
    }

    const editor = vscode.window.activeTextEditor;
    if (!editor) {
      return undefined;
    }

    const codeUpToCursor = document.getText(
      new vscode.Range(new vscode.Position(0, 0), position)
    );

    if (codeUpToCursor.trim().length < 20) {
      return undefined;
    }

    const lastNewline = codeUpToCursor.lastIndexOf("\n");
    const currentLineText = lastNewline >= 0
      ? codeUpToCursor.substring(lastNewline + 1)
      : codeUpToCursor;

    const isEndOfLine = position.character >= document.lineAt(position.line).text.length;
    if (!isEndOfLine) {
      return undefined;
    }

    const precedingLines = codeUpToCursor.split("\n").slice(-10).join("\n");

    try {
      const response: AnalyzeResponse = await this.client.analyze({
        file_path: document.fileName,
        language: document.languageId,
        code: precedingLines,
        action: "refactor",
        refactor_goal: "complete",
        context_snippet: currentLineText,
      });

      if (token.isCancellationRequested) {
        return undefined;
      }

      const refactored = response.result?.refactored_code;
      if (!refactored || typeof refactored !== "string") {
        return undefined;
      }

      const insertionText = this.extractCompletion(refactored, precedingLines);
      if (!insertionText || insertionText.trim().length === 0) {
        return undefined;
      }

      const item = new vscode.InlineCompletionItem(
        insertionText,
        new vscode.Range(position, position)
      );

      return [item];
    } catch {
      return undefined;
    }
  }

  private extractCompletion(suggestion: string, original: string): string {
    const normalizedOriginal = original.replace(/\r\n/g, "\n").trimEnd();
    const normalizedSuggestion = suggestion.replace(/\r\n/g, "\n").trimEnd();

    if (normalizedSuggestion.startsWith(normalizedOriginal)) {
      return normalizedSuggestion.substring(normalizedOriginal.length);
    }

    const originalLines = normalizedOriginal.split("\n");
    const suggestionLines = normalizedSuggestion.split("\n");

    let matchLineIndex = -1;
    for (let i = 0; i < originalLines.length; i++) {
      const origLine = originalLines[i].trim();
      for (let j = 0; j < suggestionLines.length; j++) {
        if (suggestionLines[j].trim() === origLine && origLine.length > 0) {
          matchLineIndex = j;
          break;
        }
      }
      if (matchLineIndex >= 0) {
        break;
      }
    }

    if (matchLineIndex >= 0 && matchLineIndex < suggestionLines.length - 1) {
      const remaining = suggestionLines.slice(matchLineIndex + 1).join("\n");
      return "\n" + remaining;
    }

    return normalizedSuggestion;
  }
}
