# CLAUDE.md — ai-ide-builder

## Agent Identity
- **Name:** ai-ide-builder
- **Tagline:** AI-Native IDE — VS Code Fork with Inline Agent Panel, MCP Runtime, and CloakBrowser Integration
- **Build Phase:** All Phases Complete (0-7) — Ready for Integration Testing
- **Cluster:** B — Agent Platform, Tooling & Meta-Agents

## Problem Statement
Standard IDEs treat AI as an afterthought — a chat sidebar bolted on after the fact. Developers working with AI agents need an IDE that natively speaks MCP (Model Context Protocol), where the editor can trigger, monitor, and approve AI tool calls inline. `ai-ide-builder` forks VS Code (MIT) to produce a lightweight, agent-optimized editor that ships with Claude Code pre-configured, an embedded MCP runtime, CloakBrowser as a side-panel WebView2, and a Python backend agent that handles code analysis, review, and orchestration. The result is an IDE where the AI agent IS the IDE — not a guest.

## Agent Architecture Summary

```
User Action (keystroke / command palette / file save)
        ↓
[VS Code Extension Layer — TypeScript]
  ai-ide-agent.vscode-extension ← talks to → Python Agent Backend (HTTP/WebSocket)
        ↓                                          ↓
[Inline Agent Panel]              [MCP Server Runtime (agent/mcp_server.py)]
[CloakBrowser WebView2]           [Code Analyzer (agent/modules/code_analyzer.py)]
[Tool Approval Dialog]            [Extension Manager (agent/modules/extension_manager.py)]
                                  [Session Memory (agent/memory/memory_manager.py)]
        ↓
[LLM API: Claude (primary) → OpenAI → Ollama]
        ↓
[Response: inline review / refactor / explanation / tool result]
```

1. **Trigger** — user saves file, selects code, or issues a command palette action
2. **VS Code Extension** — TypeScript extension captures context (file, selection, cursor) and sends to Python backend via local HTTP API
3. **Orchestrator** — routes request to appropriate module (code review, MCP tool call, explanation, refactor)
4. **Code Analyzer** — AST parsing + LLM review with inline diagnostic annotations
5. **MCP Runtime** — manages tool registration, approval, and execution for MCP-aware agents
6. **CloakBrowser** — embedded WebView2 panel for web-based AI interfaces
7. **LLM Client** — generates response (Claude primary, OpenAI fallback, Ollama offline)
8. **Output** — pushed back to VS Code extension as inline ghost text, diagnostics, or panel content

## Module List (`agent/modules/`)
| File | Description |
|------|-------------|
| `code_analyzer.py` | AST-based code analysis + LLM inline review and refactor suggestions |
| `mcp_server.py` | MCP-compatible tool server: registers tools, handles approval UI, executes calls |
| `extension_manager.py` | Manages VS Code extension installation, configuration, and extension pack bundling |
| `cloakbrowser_bridge.py` | IPC bridge between Python backend and CloakBrowser WebView2 panel |

## Tools (`agent/tools/`)
| File | Description |
|------|-------------|
| `knowledge_updater.py` | Weekly ArXiv cs.SE + CHI + HuggingFace Papers crawl → SECOND-KNOWLEDGE-BRAIN.md |
| `llm_client.py` | Unified Claude/OpenAI/Ollama client with streaming and fallback |
| `hf_model_manager.py` | Loads CodeT5+ for code summarization, all-MiniLM for semantic search |

## HuggingFace Models
| Model ID | Task | Why Chosen |
|----------|------|-----------|
| `Salesforce/codet5p-770m` | Code summarization, code → docstring | Best open code-understanding model on HF for offline use |
| `sentence-transformers/all-MiniLM-L6-v2` | Semantic code search within workspace | Fastest sentence embedding with strong quality/speed ratio |
| `microsoft/codebert-base` | Code similarity, bug detection patterns | Pre-trained on code+NL bimodal data from GitHub |

## LLM API Integration
- **Primary (Claude):** Long-context reasoning, multi-file refactor, code explanation, inline review
- **Fallback (OpenAI):** Multimodal analysis when images (screenshots) are part of context
- **Offline (Ollama):** Privacy mode — local `codellama` model for air-gapped environments
- **Providers:** `claude-opus-4-8` → `gpt-4o` → `ollama/codellama`

## Knowledge Crawl Sources
- ArXiv: `cs.SE`, `cs.PL`, `cs.HC` (weekly)
- CHI conference proceedings (annual)
- HuggingFace Papers daily digest
- VS Code extension marketplace changelog RSS
- GitHub trending: AI coding tools, MCP ecosystem repos

## Supporting Tools (`tools/`)
- `knowledge_updater.py` — crawl4ai pipeline → SECOND-KNOWLEDGE-BRAIN.md (weekly)
- `llm_client.py` — unified Claude/GPT/Ollama client with retry and streaming
- `hf_model_manager.py` — lazy-load CodeT5+, CodeBERT, MiniLM with ./models/ cache

## Active Development Tasks
- [x] Phase 0: Document VS Code fork delta and improvement targets
- [x] Phase 1: Implement code_analyzer.py with AST + LLM review
- [x] Phase 1: Implement mcp_server.py with tool registration and approval
- [x] Phase 1: Implement extension_manager.py with bundle packaging
- [x] Phase 1: Implement cloakbrowser_bridge.py with WebSocket IPC
- [x] Phase 2: Wire orchestrator.py decision loop
- [x] Phase 2: Build VS Code extension scaffold (TypeScript)
- [x] Phase 3: Integrate CodeT5+ and CodeBERT via hf_model_manager
- [x] Phase 4: Connect llm_client to all modules
- [x] Phase 5: First knowledge_updater.py run against ArXiv cs.SE
- [x] Phase 6: Docker Compose stack + integration tests
- [x] Phase 7: Deployment docs, benchmark instrumentation, extension packaging
