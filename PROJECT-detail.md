# PROJECT-detail.md — ai-ide-builder

## Executive Summary

`ai-ide-builder` is an AI-native IDE produced by forking VS Code (MIT license) and layering a Python agent backend, MCP (Model Context Protocol) runtime, CloakBrowser WebView2 integration, and pre-configured Claude Code support on top. Unlike existing AI IDE plugins, this system treats the AI agent as a first-class runtime citizen — it can register tools, request approvals, stream responses, and maintain session context across the full workspace lifecycle.

**Upstream fork:** `microsoft/vscode` at tag `1.95.3` (latest stable as of 2025-Q4, MIT license)
**Improvement delta:**
1. Native MCP server/client runtime — VS Code speaks MCP natively, no extension required
2. CloakBrowser WebView2 side-panel — embedded AI-controlled browser, useful for web research and form automation during agentic workflows
3. Python agent backend exposed via local HTTP — enables any LLM framework to drive the IDE

## Problem Statement

AI coding assistants today are guests in the IDE. They access the editor via poorly-documented extension APIs, lack access to the full tool ecosystem, and require the developer to manually pipe context into chat. This creates friction that compounds for autonomous AI agents that need to: read files, trigger builds, run tests, browse web documentation, and approve/reject tool calls — all without leaving the editor. `ai-ide-builder` removes that friction by making agent orchestration a native IDE capability.

## Target Users & Use Cases

| User | Trigger | Agent Does Autonomously |
|------|---------|------------------------|
| Solo developer | Saves file with TODO comment | Agent reads TODO, fetches related docs via CloakBrowser, generates implementation, opens inline review panel |
| AI agent operator | Deploys agent task via MCP | IDE registers as MCP host, exposes file/terminal tools, streams progress to panel |
| Security researcher | Right-clicks function | Agent runs CodeBERT similarity against known vulnerable patterns, generates CVE-mapped explanation |
| Team lead | Opens PR in IDE | Agent analyzes diff, posts inline review comments with severity scores, suggests refactors |

## Agent Architecture (ASCII)

```
┌────────────────────────────────────────────────────────────────────────┐
│  VS Code Fork (TypeScript/Electron)                                    │
│  ┌──────────────┐  ┌─────────────────┐  ┌──────────────────────────┐  │
│  │ Inline Panel │  │ Tool Approval   │  │  CloakBrowser WebView2   │  │
│  │ (ghost text) │  │ Dialog (MCP)    │  │  (embedded browser IPC)  │  │
│  └──────┬───────┘  └────────┬────────┘  └───────────┬──────────────┘  │
└─────────┼───────────────────┼────────────────────────┼────────────────┘
          │ HTTP/WS           │ HTTP/WS                 │ WebSocket
          ▼                   ▼                         ▼
┌─────────────────────────────────────────────────────────────────────────┐
│  Python Agent Backend (FastAPI — localhost:8765)                        │
│  ┌──────────────────────────────────────────────────────────────────┐   │
│  │  Orchestrator (agent/orchestrator.py)                            │   │
│  │  ┌──────────────┐  ┌────────────────┐  ┌──────────────────────┐ │   │
│  │  │ Code Analyzer│  │ MCP Server     │  │ Extension Manager    │ │   │
│  │  │ (AST + LLM)  │  │ (tool reg/exec)│  │ (bundle/configure)   │ │   │
│  │  └──────────────┘  └────────────────┘  └──────────────────────┘ │   │
│  │  ┌──────────────────────────────────────────────────────────┐    │   │
│  │  │ CloakBrowser Bridge (WebSocket IPC ↔ WebView2)           │    │   │
│  │  └──────────────────────────────────────────────────────────┘    │   │
│  │  ┌──────────────────────────────────────────────────────────┐    │   │
│  │  │ Memory Manager (SQLite session context + workspace index) │    │   │
│  │  └──────────────────────────────────────────────────────────┘    │   │
│  └──────────────────────────────────────────────────────────────────┘   │
└─────────┬───────────────────┬──────────────────────────────────────────┘
          │                   │
          ▼                   ▼
   LLM API (Claude)    HuggingFace Models
   OpenAI / Ollama     CodeT5+, CodeBERT
```

## Full Module Catalog

### `agent/modules/code_analyzer.py`
- **Responsibility:** Parse source files with AST, run static analysis, send to LLM for review
- **Inputs:** file path, selected code range, analysis type (review/explain/refactor/security)
- **Outputs:** DiagnosticResult list with severity, message, line range, suggested fix
- **Tools called:** `llm_client.complete()`, `hf_model_manager.run("code_similarity")`
- **Quality gate:** Review must produce at least one actionable suggestion or return `NO_ISSUES`

### `agent/modules/mcp_server.py`
- **Responsibility:** Implement MCP server spec — register tools, handle tool calls, stream results
- **Inputs:** MCP JSON-RPC messages from VS Code extension or external agent
- **Outputs:** MCP tool results (JSON) streamed to caller
- **Tools called:** `llm_client.complete()` for tool planning, `memory_manager.store_tool_call()`
- **Quality gate:** All tool registrations validated against MCP schema before accepting calls

### `agent/modules/extension_manager.py`
- **Responsibility:** Install, configure, and bundle VS Code extensions programmatically
- **Inputs:** extension ID list or bundle manifest YAML
- **Outputs:** installation report, configured `settings.json` patch
- **Tools called:** `subprocess` (vsce CLI), file I/O
- **Quality gate:** Each extension validated against marketplace signature before install

### `agent/modules/cloakbrowser_bridge.py`
- **Responsibility:** IPC bridge between Python backend and CloakBrowser WebView2 panel
- **Inputs:** navigation commands, page extraction requests, form automation instructions
- **Outputs:** page content (text/HTML), screenshots (base64), extracted structured data
- **Tools called:** `websockets`, `llm_client.complete()` for content extraction
- **Quality gate:** Navigation must verify page loaded successfully before extraction

## HuggingFace Model Selection

| Model ID | Task | Benchmark | Reason vs Alternatives |
|----------|------|-----------|------------------------|
| `Salesforce/codet5p-770m` | Code summarization | CodeXGLUE BLEU-4: 20.01 | Best offline code-NL model; CodeLLaMA is larger and API-only |
| `sentence-transformers/all-MiniLM-L6-v2` | Semantic code search | SBERT STS: 68.07 | 80MB footprint, 14k tokens/sec on CPU — fast enough for real-time IDE use |
| `microsoft/codebert-base` | Code similarity / security patterns | CodeSearchNet MRR: 0.676 | Bimodal code+NL pre-training matches IDE search use case |

## LLM API Integration Spec

| Provider | Model | Use Case | Token Budget |
|----------|-------|----------|-------------|
| Claude | `claude-opus-4-8` | Multi-file refactor, PR review, long-context analysis | 50k input / 4k output |
| Claude | `claude-sonnet-4-6` | Inline explain/review (low latency) | 8k input / 1k output |
| OpenAI | `gpt-4o` | Multimodal (screenshot + code) | 16k input / 2k output |
| Ollama | `codellama` | Offline/privacy mode, all tasks | 8k input / 2k output |

**Prompt templates:**
- Code review: `"Review this {language} code for correctness, security, and style. File: {filename}. Code:\n{code}\n\nReturn JSON: [{line, severity, message, fix}]"`
- Explain: `"Explain this code selection in plain language for a developer. Context: {context}. Code: {code}"`
- Refactor: `"Refactor this code to be cleaner and more idiomatic {language}. Preserve behavior exactly. Code: {code}"`

## E2E Execution Flow

1. **User selects code in editor** → VS Code extension captures selection, language, file path
2. **Extension sends POST** to `localhost:8765/analyze` with `{code, language, file, action}`
3. **Orchestrator routes** based on `action` field → `code_analyzer`, `mcp_server`, or `cloakbrowser_bridge`
4. **Code Analyzer:** runs `ast.parse()` on Python or tree-sitter for other languages → generates structural context
5. **LLM call:** structured prompt sent to `llm_client` → streamed response tokens
6. **Memory stored:** `memory_manager.store_interaction(session_id, request, response)`
7. **Response pushed:** JSON-RPC response sent back to VS Code extension via WebSocket
8. **Extension renders:** inline ghost text (suggestions) or diagnostic markers (errors/warnings)
9. **CloakBrowser flow (async):** if action requires web research, `cloakbrowser_bridge` navigates to URL and returns extracted content
10. **MCP tool call flow:** external agent sends MCP request → `mcp_server` validates → prompts user approval → executes → streams result

**Error handling:**
- LLM timeout: fall back to next provider in chain (Claude → OpenAI → Ollama)
- AST parse failure: send raw text to LLM with warning about missing structure
- WebSocket disconnect: queue responses in SQLite, flush on reconnect

## SECOND-KNOWLEDGE-BRAIN.md Integration

- **Sources:** ArXiv `cs.SE` + `cs.PL` + `cs.HC`, CHI proceedings, VS Code blog, MCP spec changelog
- **Schedule:** weekly (Sunday 02:00 local), daily for MCP/Claude API updates
- **Dedup:** SHA-256 hash of DOI+title stored in `knowledge_hashes.db`
- **Output:** appends formatted entries to `SECOND-KNOWLEDGE-BRAIN.md` with ISO date stamps

## Quality Gates

1. **LLM response validation:** all LLM outputs parsed as JSON; invalid responses retried up to 3×
2. **MCP schema compliance:** tool registrations validated against MCP 1.0 JSON schema before use
3. **Code analysis completeness:** analyzer must cover all functions in selection or return `PARTIAL_ANALYSIS`
4. **Extension signature:** each extension `.vsix` package signature verified via `vsce` before install
5. **Memory consistency:** session context hash verified on load; corrupt sessions rebuilt from file index

## Test Scenarios

See `tests/test-scenarios.md` for 5 detailed end-to-end scenarios.

## Key Design Decisions

1. **FastAPI over Flask** — async-native allows concurrent LLM streaming + WebSocket connections
2. **MCP over custom protocol** — MCP is the emerging standard for AI tool orchestration; using it makes the IDE compatible with any MCP-aware agent
3. **Python backend instead of TypeScript** — Python ecosystem (HuggingFace, LangChain, FAISS) vastly richer for AI/ML work
4. **SQLite for session memory** — zero-dependency, file-based, survives IDE restarts; upgrade to Postgres if multi-user server mode needed
5. **CloakBrowser as WebView2** — avoids shipping a separate browser process; leverages system Edge WebView2 runtime (Windows) or Electron WebView (Linux/Mac)
6. **VS Code fork at v1.95.3** — last MIT-tagged release with stable extension API; avoids telemetry concerns of newer builds
