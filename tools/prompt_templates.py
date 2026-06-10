"""
Prompt template library for ai-ide-builder.
Each template is a callable that produces a structured prompt for a specific use case.
Templates are designed for Claude (primary), OpenAI, and Ollama compatibility.
"""

from __future__ import annotations

from typing import Any


class PromptTemplates:
    """Namespace for all prompt templates used across modules."""

    @staticmethod
    def code_review(
        code: str,
        language: str,
        file_path: str = "unknown",
        context: str = "",
    ) -> str:
        parts = [
            "You are an expert code reviewer. Analyze the following code for:",
            "- Correctness bugs (logic errors, off-by-one, null references)",
            "- Security issues (OWASP Top 10: injection, XSS, hardcoded secrets, etc.)",
            "- Style violations (naming, formatting, dead code)",
            "",
            f"Language: {language}",
            f"File: {file_path}",
        ]
        if context:
            parts.append(f"Context:\n{context}")
        parts.extend([
            "",
            f"Code:\n```{language}\n{code}\n```",
            "",
            "Return ONLY a JSON array. Each element must have:",
            '  {"line": <int>, "severity": "error|warning|info", "message": "<description>", "fix": "<suggestion>"}',
            "If no issues found, return: []",
            "Do not include any text outside the JSON array.",
        ])
        return "\n".join(parts)

    @staticmethod
    def code_explain(
        code: str,
        language: str,
        context: str = "",
    ) -> str:
        parts = [
            "You are a senior developer explaining code to a teammate.",
            "Be concise (max 150 words). Use plain English.",
            "No bullet points unless listing 3+ items.",
            "",
            f"Explain this {language} code:",
            f"```{language}\n{code}\n```",
        ]
        if context:
            parts.extend(["", f"Surrounding file context:\n{context}"])
        return "\n".join(parts)

    @staticmethod
    def code_refactor(
        code: str,
        language: str,
        goal: str = "improve readability",
    ) -> str:
        return "\n".join([
            "You are a code refactoring expert.",
            f"Goal: {goal}",
            "Preserve ALL behavior exactly. Change only structure and style.",
            f"Return ONLY the refactored {language} code inside a single code block.",
            "No explanation, no commentary, no markdown outside the code block.",
            "",
            f"Code:\n```{language}\n{code}\n```",
        ])

    @staticmethod
    def security_audit(
        code: str,
        language: str,
        file_path: str = "unknown",
    ) -> str:
        return "\n".join([
            "You are a security auditor performing a code audit.",
            f"File: {file_path}. Language: {language}",
            "",
            "Check for these vulnerability categories:",
            "- SQL injection, NoSQL injection",
            "- Cross-site scripting (XSS)",
            "- Path traversal / directory traversal",
            "- Hardcoded secrets (API keys, passwords, tokens)",
            "- Insecure deserialization",
            "- Improper error handling (stack trace leaks)",
            "- Command injection",
            "- Server-side request forgery (SSRF)",
            "",
            f"Code:\n```{language}\n{code}\n```",
            "",
            "Return ONLY a JSON array:",
            '  {"line": <int>, "severity": "error|warning|info", "cwe": "<CWE-ID>", "message": "<desc>", "fix": "<fix>"}',
            "If no vulnerabilities found, return: []",
        ])

    @staticmethod
    def mcp_tool_planning(
        task_description: str,
        tool_list: list[dict[str, Any]],
    ) -> str:
        tools_text = "\n".join(
            f"  - {t['name']}: {t.get('description', 'No description')}"
            for t in tool_list
        )
        return "\n".join([
            "You are an AI agent orchestrating tool calls.",
            "Given a user task and available tools, plan the tool calls needed.",
            "",
            f"Task: {task_description}",
            "",
            "Available tools:",
            tools_text,
            "",
            'Return JSON: {"steps": [{"tool": "<name>", "params": {<key>: <value>}, "reason": "<why>"}]}',
            "Return ONLY valid JSON, no other text.",
        ])

    @staticmethod
    def summarize_extraction(
        extracted_text: str,
        source_url: str = "",
        max_bullets: int = 5,
    ) -> str:
        url_line = f"\nSource: {source_url}" if source_url else ""
        return "\n".join([
            f"Summarize the following extracted web content into at most {max_bullets} key points.",
            "Each point should be a single sentence. Focus on technical accuracy.",
            url_line,
            "",
            extracted_text[:4000],
        ])

    @staticmethod
    def commit_message(diff: str, context: str = "") -> str:
        parts = [
            "Generate a concise git commit message for this diff.",
            "Use imperative mood (e.g. 'Add feature' not 'Added feature').",
            "First line: <= 72 chars summary.",
            "If the change is non-trivial, add a blank line then a brief body.",
            "",
            "Diff:",
            diff[:6000],
        ]
        if context:
            parts.extend(["", f"Context: {context}"])
        return "\n".join(parts)


TEMPLATES = {
    "review": PromptTemplates.code_review,
    "explain": PromptTemplates.code_explain,
    "refactor": PromptTemplates.code_refactor,
    "security": PromptTemplates.security_audit,
    "mcp_planning": PromptTemplates.mcp_tool_planning,
    "summarize_extraction": PromptTemplates.summarize_extraction,
    "commit_message": PromptTemplates.commit_message,
}


def get_template(action: str) -> Any:
    if action not in TEMPLATES:
        raise ValueError(f"Unknown prompt template: {action}. Available: {list(TEMPLATES)}")
    return TEMPLATES[action]
