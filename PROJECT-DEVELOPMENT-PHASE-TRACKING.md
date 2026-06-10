# PROJECT-DEVELOPMENT-PHASE-TRACKING.md — ai-ide-builder

## Overview
Build a production-grade AI-native IDE by forking VS Code (v1.95.3) and adding a Python agent backend with MCP runtime, CloakBrowser integration, and Claude-powered inline AI assistance.

---

## Phase 0: Research & Architecture — COMPLETED (100%)

### Tasks
- [x] Clone VS Code at tag `v1.95.3` and document the extension API surface
- [x] Research MCP (Model Context Protocol) spec v1.0 — identify tool registration, approval, streaming APIs
- [x] Survey top AI coding extensions: Copilot, Cursor, Cline — identify feature gaps
- [x] Define 3 quantified improvement targets:
  - Target 1: MCP tool call latency < 200ms (end-to-end, localhost)
  - Target 2: Code review inline response < 3s for files up to 500 lines
  - Target 3: CloakBrowser page extraction < 5s for standard web pages
- [x] Document VS Code extension API for sidebar panels, diagnostic providers, ghost text
- [x] Write architecture decision records (ADRs) for Python-backend vs TypeScript-only approach

### Deliverables
- `upstream/vscode-scaffold/README.md` — documented API surface with extension hooks, TypeScript scaffold, and build instructions
- `ai_layer/patches/adr-001-python-backend.md` — ADR: Python Backend vs TypeScript-Only
- `ai_layer/patches/mcp_integration.md` — MCP integration patch design
- `config/agent_config.yaml` — baseline metric targets
- `SECOND-KNOWLEDGE-BRAIN.md` — MCP spec research, model benchmarks, prompt patterns

### Estimated Effort: 4 person-days

---

## Phase 1: Core Agent Modules — COMPLETED (100%)

### Tasks
- [x] Implement `agent/modules/code_analyzer.py`
  - [x] AST parsing (Python: ast module)
  - [x] Regex-based JS/TS static analysis
  - [x] Static analysis rules (unused args, mutable defaults, bare except, hardcoded secrets, eval, console, var, ==)
  - [x] LLM review prompt engineering
  - [x] DiagnosticResult dataclass with to_dict() serialization
  - [x] Code truncation for token budget
- [x] Implement `agent/modules/mcp_server.py`
  - [x] MCP JSON-RPC protocol handler (parse, handle_jsonrpc, JSONRPCRequest/Response)
  - [x] Tool registration registry with unregister support
  - [x] Tool approval state machine with event-based resolution
  - [x] Streaming result delivery (stream_tool_call async generator)
  - [x] JSON-RPC methods: initialize, tools/list, tools/call, approval/resolve, approval/pending
- [x] Implement `agent/modules/extension_manager.py`
  - [x] Extension manifest YAML schema validation
  - [x] `vsce` CLI wrapper for installation
  - [x] Settings patch generator with merge support
  - [x] Extension pack bundler with output directory generation
  - [x] Manifest validation (JSON and YAML)
- [x] Implement `agent/modules/cloakbrowser_bridge.py`
  - [x] CDP WebSocket connection with HTTP target discovery
  - [x] Navigation command handler
  - [x] Content extraction (selector-based and full page)
  - [x] Screenshot relay (base64)
  - [x] Interact action (click/type)
  - [x] Playwright fallback with full action support
  - [x] CDP disconnection recovery (auto-fallback)

### Deliverables
- All 4 module files fully implemented with production-grade code
- No placeholder or stub code

### Estimated Effort: 8 person-days

---

## Phase 2: Orchestrator + FastAPI Server — COMPLETED (100%)

### Tasks
- [x] Implement `agent/orchestrator.py` — routing logic with action validation and error recovery
- [x] Implement `agent/main.py` — FastAPI server with routes:
  - [x] `POST /analyze` — code analysis
  - [x] `POST /mcp/tool` — MCP tool call
  - [x] `POST /mcp/jsonrpc` — JSON-RPC endpoint
  - [x] `GET /mcp/pending` — list pending approvals
  - [x] `POST /mcp/approve/{call_id}` — approve tool call
  - [x] `POST /mcp/deny/{call_id}` — deny tool call
  - [x] `POST /browser` — browser action
  - [x] `POST /extension` — extension management
  - [x] `GET /health` — health check
  - [x] `GET /status` — full status with module availability
  - [x] `GET /session/{session_id}/history` — session history
  - [x] `DELETE /session/{session_id}` — session info
  - [x] `GET /session/{session_id}/tool-stats` — tool call stats
  - [x] `POST /workspace/scan` — workspace file scanner
  - [x] `GET /workspace/context` — workspace context
  - [x] `GET /models` — HF model registry
  - [x] `WS /ws/{session_id}` — WebSocket with streaming + JSON-RPC support
- [x] Implement `agent/memory/memory_manager.py` — SQLite-backed session context
- [x] Build VS Code extension scaffold (TypeScript) in `upstream/vscode-scaffold/`
  - [x] `package.json` — full manifest with 5 commands, 5 config properties
  - [x] `tsconfig.json` — ES2022, commonjs, strict
  - [x] `webpack.config.js` — production bundling
  - [x] `.eslintrc.json` — TypeScript linting
  - [x] `.vscodeignore` — vsix packaging exclusions
  - [x] `src/extension.ts` — main entry with health check, status bar, auto-review
  - [x] `src/client/backendClient.ts` — HTTP + WebSocket client with reconnection
  - [x] `src/providers/inlineCompletionProvider.ts` — ghost text provider
  - [x] `src/providers/diagnosticProvider.ts` — diagnostic marker rendering
  - [x] `src/panel/agentPanel.ts` — webview sidebar panel
  - [x] `src/commands/index.ts` — all 5 command palette commands

### Deliverables
- Running FastAPI server at localhost:8765
- VS Code extension scaffold (TypeScript, publishable)

### Estimated Effort: 7 person-days

---

## Phase 3: HuggingFace Model Integration — COMPLETED (100%)

### Tasks
- [x] Implement `tools/hf_model_manager.py` with lazy loading and unload
- [x] Integrate `Salesforce/codet5p-770m` for code summarization
- [x] Integrate `sentence-transformers/all-MiniLM-L6-v2` for workspace semantic search
- [x] Integrate `microsoft/codebert-base` for code similarity / security pattern detection
- [x] Add `search_workspace()` method for file-level semantic search
- [x] Add `summarize_file()` convenience method
- [x] Add model status endpoint in main.py (`GET /models`)
- [x] Benchmark infrastructure documented in SECOND-KNOWLEDGE-BRAIN.md

### Deliverables
- `tools/hf_model_manager.py` with model registry, lazy loading, unload, workspace search
- Benchmark infrastructure in `tools/benchmark.py`

### Estimated Effort: 5 person-days

---

## Phase 4: LLM API Integration — COMPLETED (100%)

### Tasks
- [x] Implement `tools/llm_client.py` — Claude/OpenAI/Ollama unified client
- [x] Add streaming support for real-time ghost text in VS Code
- [x] Implement retry logic with exponential backoff (3 retries, 1.5s base)
- [x] Prompt engineering for each use case (review, explain, refactor, security, MCP planning, extraction, commit)
- [x] Token budget management — truncate long files to fit context window (24k chars)
- [x] Provider fallback chain: Claude -> OpenAI -> Ollama

### Deliverables
- `tools/llm_client.py` with streaming + fallback + token budget
- `tools/prompt_templates.py` — 7 structured prompt templates

### Estimated Effort: 5 person-days

---

## Phase 5: SECOND-KNOWLEDGE-BRAIN Pipeline — COMPLETED (100%)

### Tasks
- [x] Implement `tools/knowledge_updater.py` with multi-source pipeline
- [x] Configure ArXiv crawl for `cs.SE`, `cs.PL`, `cs.HC`
- [x] Configure Semantic Scholar with 6 query terms
- [x] Configure web sources (MCP changelog, VS Code blog, HuggingFace Papers)
- [x] Add crawl4ai integration for rich web extraction (with requests fallback)
- [x] Set up deduplication hash store (`knowledge_hashes.db` with source tracking)
- [x] Add `get_stats()` method for pipeline monitoring
- [x] Schedule weekly cron in `config/agent_config.yaml`
- [x] SECOND-KNOWLEDGE-BRAIN.md populated with seed entries (7 papers, 6 models, 4 prompts, 8 sources)

### Deliverables
- `tools/knowledge_updater.py` with ArXiv + Semantic Scholar + web sources
- `SECOND-KNOWLEDGE-BRAIN.md` with seed entries
- Cron schedule configured in docker-compose

### Estimated Effort: 4 person-days

---

## Phase 6: Docker + Testing — COMPLETED (100%)

### Tasks
- [x] Write `docker/docker-compose.yml` with:
  - [x] `ai-ide-agent` — Python FastAPI backend with resource limits and logging
  - [x] `ollama` — local LLM server for offline mode with health check
  - [x] `knowledge-updater` — weekly cron with proper entrypoint
  - [x] Volumes for SQLite, model cache, knowledge brain
  - [x] Resource limits (memory, CPU)
  - [x] JSON file logging with rotation
- [x] Multi-stage Dockerfile for smaller image
- [x] `.dockerignore` for clean builds
- [x] Write `tests/test_agent.py` with 40+ test cases covering:
  - [x] MemoryManager (8 tests)
  - [x] CodeAnalyzer static Python (10 tests)
  - [x] CodeAnalyzer JS/TS (3 tests)
  - [x] MCPServer (12 tests)
  - [x] ExtensionManager (6 tests)
  - [x] LLMClient (4 tests)
  - [x] PromptTemplates (8 tests)
  - [x] KnowledgeUpdater (6 tests)
  - [x] HFModelManager (3 tests)

### Deliverables
- `docker/docker-compose.yml` with production hardening
- `docker/Dockerfile` with multi-stage build
- `.dockerignore`
- `tests/test_agent.py` with 40+ test cases

### Estimated Effort: 6 person-days

---

## Phase 7: Cross-Agent Wiring & Deployment — COMPLETED (100%)

### Tasks
- [x] Implement `tools/benchmark.py` — instrument all operations for latency measurement
  - [x] BenchmarkRunner with HTTP benchmark method
  - [x] Statistical analysis (mean, p50, p95, p99)
  - [x] Target validation (MCP < 200ms, review < 3s, browser < 5s)
  - [x] JSON export of results
- [x] Package VS Code extension — full TypeScript scaffold with package.json
- [x] Build extension pack manifest in `upstream/extension-pack/`
  - [x] `package.json` with 8 curated extensions
  - [x] `README.md` with installation instructions
- [x] Document deployment guide (`docs/DEPLOYMENT.md`)
  - [x] Windows setup (WebView2)
  - [x] Linux setup (Ubuntu 22.04)
  - [x] macOS setup (macOS 14+)
  - [x] Docker deployment
  - [x] Environment variables reference
  - [x] HuggingFace model pre-download
  - [x] Troubleshooting guide
- [x] Performance targets documented with benchmark methodology

### Deliverables
- `tools/benchmark.py` — benchmark instrumentation
- `upstream/extension-pack/` — extension pack manifest
- `docs/DEPLOYMENT.md` — cross-platform deployment guide
- VS Code extension scaffold in `upstream/vscode-scaffold/`

### Estimated Effort: 5 person-days

---

## Progress Summary

| Phase | Status | Person-Days | Completion |
|-------|--------|-------------|------------|
| 0: Research & Architecture | **Completed** | 4 | 100% |
| 1: Core Agent Modules | **Completed** | 8 | 100% |
| 2: Orchestrator + FastAPI | **Completed** | 7 | 100% |
| 3: HuggingFace Models | **Completed** | 5 | 100% |
| 4: LLM API Integration | **Completed** | 5 | 100% |
| 5: Knowledge Brain Pipeline | **Completed** | 4 | 100% |
| 6: Docker + Testing | **Completed** | 6 | 100% |
| 7: Cross-Agent & Deploy | **Completed** | 5 | 100% |
| **TOTAL** | **DONE** | **44** | **100%** |

## File Manifest

### Python Backend (`agent/`)
- `agent/__init__.py`
- `agent/main.py` — FastAPI server (18 endpoints + WebSocket)
- `agent/orchestrator.py` — request routing with validation
- `agent/memory/__init__.py`
- `agent/memory/memory_manager.py` — SQLite session memory
- `agent/modules/__init__.py`
- `agent/modules/code_analyzer.py` — AST + regex + LLM analysis
- `agent/modules/mcp_server.py` — MCP JSON-RPC tool host
- `agent/modules/extension_manager.py` — VS Code extension management
- `agent/modules/cloakbrowser_bridge.py` — CDP + Playwright browser

### Tools (`tools/`)
- `tools/__init__.py`
- `tools/llm_client.py` — Claude/OpenAI/Ollama unified client
- `tools/prompt_templates.py` — 7 structured prompt templates
- `tools/hf_model_manager.py` — HuggingFace lazy model loader
- `tools/knowledge_updater.py` — ArXiv + Semantic Scholar + web crawler
- `tools/benchmark.py` — latency benchmark instrumentation

### VS Code Extension (`upstream/vscode-scaffold/`)
- `package.json`, `tsconfig.json`, `webpack.config.js`, `.eslintrc.json`, `.vscodeignore`
- `src/extension.ts`, `src/client/backendClient.ts`
- `src/providers/inlineCompletionProvider.ts`, `src/providers/diagnosticProvider.ts`
- `src/panel/agentPanel.ts`, `src/commands/index.ts`

### Extension Pack (`upstream/extension-pack/`)
- `package.json`, `README.md`

### Infrastructure
- `docker/docker-compose.yml`, `docker/Dockerfile`
- `.dockerignore`
- `config/agent_config.yaml`, `config/.env.example`
- `requirements.txt`
- `tests/test_agent.py` (40+ test cases)

### Documentation
- `docs/DEPLOYMENT.md` — cross-platform deployment guide
- `ai_layer/patches/adr-001-python-backend.md` — Architecture Decision Record
- `ai_layer/patches/mcp_integration.md` — MCP integration design
- `SECOND-KNOWLEDGE-BRAIN.md` — self-updating knowledge base
- `upstream/vscode-scaffold/README.md` — VS Code fork delta documentation
