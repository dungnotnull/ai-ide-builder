"""
Code Analyzer module — AST-based static analysis + LLM-powered code review.
Two-stage pipeline: local AST/regex checks (zero cost), then LLM review.
Supports Python (ast module), JS/TS (regex structural), and generic languages.
"""

from __future__ import annotations

import ast
import json
import logging
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Awaitable, Callable

if TYPE_CHECKING:
    from agent.memory.memory_manager import MemoryManager

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from tools.llm_client import LLMClient

logger = logging.getLogger("ai-ide-builder.code_analyzer")

StreamCallback = Callable[[str], Awaitable[None]] | None

MAX_FILE_LINES = 2000
TOKEN_BUDGET_CHARS = 24000


@dataclass
class DiagnosticResult:
    line: int
    severity: str  # "error" | "warning" | "info"
    message: str
    fix: str = ""
    source: str = "ai-ide-builder"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class AnalysisResult:
    action: str
    language: str
    diagnostics: list[DiagnosticResult] = field(default_factory=list)
    explanation: str = ""
    refactored_code: str = ""
    summary: str = ""
    raw_llm_response: str = ""


class CodeAnalyzer:
    def __init__(self, memory: MemoryManager):
        self.memory = memory
        self.llm = LLMClient()

    async def analyze(
        self,
        action: str,
        payload: dict[str, Any],
        stream_callback: StreamCallback = None,
    ) -> dict[str, Any]:
        code = payload.get("code", "")
        language = payload.get("language", "python")
        file_path = payload.get("file_path", "unknown")
        context_snippet = payload.get("context_snippet", "")
        refactor_goal = payload.get("refactor_goal", "improve readability")

        code = self._truncate_code(code)

        static_diagnostics: list[DiagnosticResult] = []
        if language == "python":
            static_diagnostics = self._python_static_analysis(code)
        elif language in ("javascript", "typescript", "javascriptreact", "typescriptreact"):
            static_diagnostics = self._js_ts_static_analysis(code)

        llm_result = await self._llm_analyze(
            action=action,
            code=code,
            language=language,
            file_path=file_path,
            context_snippet=context_snippet,
            refactor_goal=refactor_goal,
            stream_callback=stream_callback,
        )

        all_diagnostics = static_diagnostics + llm_result.diagnostics

        self.memory.index_file(
            file_path=file_path,
            language=language,
            summary=llm_result.summary,
        )

        return {
            "action": action,
            "language": language,
            "diagnostics": [d.to_dict() for d in all_diagnostics],
            "explanation": llm_result.explanation,
            "refactored_code": llm_result.refactored_code,
            "summary": llm_result.summary,
        }

    def _truncate_code(self, code: str) -> str:
        lines = code.split("\n")
        if len(lines) > MAX_FILE_LINES:
            return "\n".join(lines[:MAX_FILE_LINES])
        if len(code) > TOKEN_BUDGET_CHARS:
            return code[:TOKEN_BUDGET_CHARS]
        return code

    # ── Python AST Analysis ──────────────────────────────────────────────────

    def _python_static_analysis(self, code: str) -> list[DiagnosticResult]:
        diagnostics: list[DiagnosticResult] = []

        try:
            tree = ast.parse(code)
        except SyntaxError as exc:
            return [DiagnosticResult(
                line=exc.lineno or 1,
                severity="error",
                message=f"Syntax error: {exc.msg}",
                fix="Fix the syntax error before LLM review.",
                source="ast-static",
            )]

        for node in ast.walk(tree):
            diagnostics.extend(self._check_python_node(node, code))

        return diagnostics

    def _check_python_node(self, node: ast.AST, code: str) -> list[DiagnosticResult]:
        diagnostics: list[DiagnosticResult] = []

        if isinstance(node, ast.ExceptHandler) and node.type is None:
            diagnostics.append(DiagnosticResult(
                line=node.lineno,
                severity="warning",
                message="Bare `except:` catches all exceptions including KeyboardInterrupt. "
                        "Specify the exception type.",
                fix="Replace `except:` with `except Exception:`",
                source="ast-static",
            ))

        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            diagnostics.extend(self._check_function_defaults(node))
            diagnostics.extend(self._check_unused_args(node, code))

        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            diagnostics.extend(self._check_hardcoded_secret(node, code))

        return diagnostics

    def _check_function_defaults(
        self, node: ast.FunctionDef | ast.AsyncFunctionDef
    ) -> list[DiagnosticResult]:
        diagnostics: list[DiagnosticResult] = []
        for default in node.args.defaults:
            if isinstance(default, (ast.List, ast.Dict, ast.Set)):
                diagnostics.append(DiagnosticResult(
                    line=node.lineno,
                    severity="warning",
                    message=f"Mutable default argument in `{node.name}()`. "
                            "Shared across all calls.",
                    fix="Use `None` as default and assign mutable inside the function body.",
                    source="ast-static",
                ))
        return diagnostics

    def _check_unused_args(
        self, node: ast.FunctionDef | ast.AsyncFunctionDef, code: str
    ) -> list[DiagnosticResult]:
        diagnostics: list[DiagnosticResult] = []
        if node.name.startswith("_"):
            return diagnostics

        arg_names = {a.arg for a in node.args.args}
        body_names = set()
        for child in ast.walk(node):
            if isinstance(child, ast.Name):
                body_names.add(child.id)

        unused = arg_names - body_names - {"self", "cls"}
        if unused:
            for name in sorted(unused):
                diagnostics.append(DiagnosticResult(
                    line=node.lineno,
                    severity="info",
                    message=f"Parameter `{name}` in `{node.name}()` appears unused.",
                    fix=f"Remove `{name}` if not needed, or prefix with `_` to signal intentional.",
                    source="ast-static",
                ))
        return diagnostics

    def _check_hardcoded_secret(
        self, node: ast.Constant, code: str
    ) -> list[DiagnosticResult]:
        value = node.value
        secret_patterns = [
            (r"(?i)(api[_-]?key|secret|token|password|passwd|auth)\s*[:=]\s*['\"][^'\"]{8,}", "secret assignment"),
            (r"(?i)(AKIA|AGPA|AIDA|AROA|AIPA|ANPA|ANVA|ASIA)[A-Z0-9]{16}", "AWS access key"),
            (r"(?i)sk-[a-zA-Z0-9]{20,}", "OpenAI API key pattern"),
        ]
        diagnostics: list[DiagnosticResult] = []
        for pattern, label in secret_patterns:
            if re.search(pattern, value):
                diagnostics.append(DiagnosticResult(
                    line=node.lineno,
                    severity="error",
                    message=f"Possible hardcoded {label} detected.",
                    fix="Move sensitive values to environment variables.",
                    source="ast-static",
                ))
                break
        return diagnostics

    # ── JS/TS Regex-Based Analysis ───────────────────────────────────────────

    def _js_ts_static_analysis(self, code: str) -> list[DiagnosticResult]:
        diagnostics: list[DiagnosticResult] = []
        lines = code.split("\n")

        for i, line in enumerate(lines, start=1):
            stripped = line.strip()

            if re.search(r"\beval\s*\(", stripped):
                diagnostics.append(DiagnosticResult(
                    line=i,
                    severity="error",
                    message="`eval()` is a security risk and performance hazard.",
                    fix="Use JSON.parse() for data or Function constructor only if unavoidable.",
                    source="regex-static",
                ))

            if re.search(r"\bvar\s+", stripped) and not stripped.startswith("//"):
                diagnostics.append(DiagnosticResult(
                    line=i,
                    severity="warning",
                    message="`var` has function-scoped semantics. Prefer `const` or `let`.",
                    fix="Replace `var` with `const` (if never reassigned) or `let`.",
                    source="regex-static",
                ))

            if re.search(r"console\.(log|debug|info|warn|error)\s*\(", stripped):
                if not stripped.startswith("//") and not stripped.startswith("*"):
                    diagnostics.append(DiagnosticResult(
                        line=i,
                        severity="info",
                        message="Console statement left in code.",
                        fix="Remove or replace with a proper logging library.",
                        source="regex-static",
                    ))

            if re.search(r"==\s", stripped) and not re.search(r"===?\s*=", stripped):
                if "==" in stripped and "!==" not in stripped and "===" not in stripped:
                    diagnostics.append(DiagnosticResult(
                        line=i,
                        severity="warning",
                        message="Use `===` instead of `==` to avoid type coercion.",
                        fix="Replace `==` with `===`.",
                        source="regex-static",
                    ))

            if re.search(r"(?i)(api[_-]?key|secret|token|password)\s*[:=]\s*['\"][^'\"]{8,}", stripped):
                diagnostics.append(DiagnosticResult(
                    line=i,
                    severity="error",
                    message="Possible hardcoded secret detected.",
                    fix="Move sensitive values to environment variables.",
                    source="regex-static",
                ))

        return diagnostics

    # ── LLM Analysis ─────────────────────────────────────────────────────────

    async def _llm_analyze(
        self,
        action: str,
        code: str,
        language: str,
        file_path: str,
        context_snippet: str,
        refactor_goal: str,
        stream_callback: StreamCallback,
    ) -> AnalysisResult:
        if not code.strip():
            return AnalysisResult(
                action=action, language=language,
                summary="Empty code — skipping LLM analysis.",
            )

        prompt = self._build_prompt(
            action=action,
            code=code,
            language=language,
            file_path=file_path,
            context_snippet=context_snippet,
            refactor_goal=refactor_goal,
        )

        raw = ""
        if stream_callback and action in ("explain", "refactor"):
            async for token in self.llm.stream(prompt):
                await stream_callback(token)
                raw += token
        else:
            raw = await self.llm.complete(prompt)

        return self._parse_llm_response(action=action, language=language, raw=raw)

    def _build_prompt(
        self,
        action: str,
        code: str,
        language: str,
        file_path: str,
        context_snippet: str,
        refactor_goal: str,
    ) -> str:
        if action == "review":
            return (
                f"You are an expert code reviewer. "
                f"Review this {language} code from {file_path} for: "
                f"correctness bugs, security issues (OWASP Top 10), and style violations.\n\n"
                f"Code:\n```{language}\n{code}\n```\n\n"
                f"Return ONLY a JSON array: "
                f'[{{"line": int, "severity": "error|warning|info", "message": str, "fix": str}}]\n'
                f"If no issues found, return []. Do not include any text outside the JSON array."
            )

        if action == "explain":
            parts = [
                f"You are a senior developer explaining code to a teammate. "
                f"Be concise (max 150 words). Use plain language.\n",
                f"Explain this {language} code:\n```{language}\n{code}\n```",
            ]
            if context_snippet:
                parts.append(f"\nSurrounding context:\n{context_snippet}")
            return "\n".join(parts)

        if action == "refactor":
            return (
                f"You are a code refactoring expert. "
                f"Refactor this {language} code. Goal: {refactor_goal}. "
                f"Preserve all behavior exactly. "
                f"Return ONLY the refactored code inside a code block, no explanation.\n\n"
                f"Code:\n```{language}\n{code}\n```"
            )

        if action == "security":
            return (
                f"You are a security auditor. "
                f"Audit this {language} code from {file_path} for: "
                f"SQL injection, XSS, path traversal, hardcoded secrets, "
                f"insecure deserialization, improper error handling, and OWASP Top 10.\n\n"
                f"Code:\n```{language}\n{code}\n```\n\n"
                f"Return ONLY a JSON array: "
                f'[{{"line": int, "severity": "error|warning|info", "cwe": str, "message": str, "fix": str}}]\n'
                f"If no issues found, return []."
            )

        return f"Analyze this {language} code:\n```{language}\n{code}\n```"

    def _parse_llm_response(
        self, action: str, language: str, raw: str
    ) -> AnalysisResult:
        result = AnalysisResult(action=action, language=language, raw_llm_response=raw)

        if action in ("review", "security"):
            json_match = re.search(r"\[.*\]", raw, re.DOTALL)
            if json_match:
                try:
                    items = json.loads(json_match.group())
                    for item in items:
                        if not isinstance(item, dict):
                            continue
                        result.diagnostics.append(DiagnosticResult(
                            line=item.get("line", 1),
                            severity=item.get("severity", "info"),
                            message=item.get("message", ""),
                            fix=item.get("fix", ""),
                            source="llm",
                        ))
                except (json.JSONDecodeError, TypeError):
                    logger.warning("LLM returned invalid JSON for %s action", action)
            result.summary = f"{len(result.diagnostics)} issue(s) found by LLM review."

        elif action == "explain":
            result.explanation = raw.strip()
            result.summary = raw[:120] + "..." if len(raw) > 120 else raw

        elif action == "refactor":
            code_match = re.search(rf"```(?:{language})?\n(.*?)```", raw, re.DOTALL)
            result.refactored_code = code_match.group(1).strip() if code_match else raw.strip()
            result.summary = "Refactored code generated."

        return result
