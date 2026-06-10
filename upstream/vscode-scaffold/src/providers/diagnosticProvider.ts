import * as vscode from "vscode";
import { DiagnosticResult } from "../client/backendClient";

const DIAGNOSTIC_SOURCE = "ai-ide-builder";

export class DiagnosticProvider {
  private collection: vscode.DiagnosticCollection;

  constructor() {
    this.collection = vscode.languages.createDiagnosticCollection("ai-ide-builder");
  }

  setDiagnostics(document: vscode.TextDocument, diagnostics: DiagnosticResult[]): void {
    const lineCount = document.lineCount;
    const vsDiagnostics: vscode.Diagnostic[] = [];

    for (const d of diagnostics) {
      const line = Math.max(0, Math.min((d.line ?? 1) - 1, lineCount - 1));
      const range = document.lineAt(line).range;

      const severity = this.mapSeverity(d.severity);
      const diagnostic = new vscode.Diagnostic(range, d.message, severity);
      diagnostic.source = DIAGNOSTIC_SOURCE;

      if (d.code) {
        diagnostic.code = d.code;
      }

      if (d.fix) {
        diagnostic.relatedInformation = [
          new vscode.DiagnosticRelatedInformation(
            new vscode.Location(document.uri, range),
            `Suggested fix: ${d.fix}`
          ),
        ];
      }

      vsDiagnostics.push(diagnostic);
    }

    this.collection.set(document.uri, vsDiagnostics);
  }

  clearDiagnostics(document: vscode.TextDocument): void {
    this.collection.delete(document.uri);
  }

  clearAll(): void {
    this.collection.clear();
  }

  private mapSeverity(severity: string): vscode.DiagnosticSeverity {
    switch (severity) {
      case "error":
        return vscode.DiagnosticSeverity.Error;
      case "warning":
        return vscode.DiagnosticSeverity.Warning;
      case "info":
        return vscode.DiagnosticSeverity.Information;
      case "hint":
        return vscode.DiagnosticSeverity.Hint;
      default:
        return vscode.DiagnosticSeverity.Information;
    }
  }

  dispose(): void {
    this.collection.dispose();
  }
}
