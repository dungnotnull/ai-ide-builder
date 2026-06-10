<div align="center">

# ai-ide-builder

**AI-Native IDE — VS Code Fork with Inline Agent Panel, MCP Runtime, and CloakBrowser Integration**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![VS Code](https://img.shields.io/badge/VS_Code-1.95.3-007ACC?logo=visualstudiocode&logoColor=white)](https://code.visualstudio.com/)
[![Docker](https://img.shields.io/badge/Docker-Ready-2496ED?logo=docker&logoColor=white)](https://www.docker.com/)

[Features](#-features) · [Architecture](#-architecture) · [Quick Start](#-quick-start) · [API Reference](#-api-reference) · [Docker](#-docker-deployment) · [Docs](#-documentation)

</div>

---

## The Problem

Standard IDEs treat AI as an afterthought — a chat sidebar bolted on after the fact. Developers working with AI agents need an IDE where:

- The editor **natively speaks MCP** (Model Context Protocol)
- AI tool calls can be **triggered, monitored, and approved inline**
- A **Python agent backend** handles code analysis, review, and orchestration
- **CloakBrowser** enables web research without leaving the editor

**ai-ide-builder** forks VS Code (MIT) to produce a lightweight, agent-optimized editor where the AI agent **IS** the IDE — not a guest.

---

## ✨ Features

| Icon | Feature | Description |
|:----:|---------|-------------|
| 🔍 | **Inline Code Review** | AST + LLM analysis on save. Diagnostics rendered directly in the editor as squiggles and ghost text. |
| 🔧 | **MCP Tool Host** | Native Model Context Protocol server. Any MCP-aware agent (Claude Code, Cline, etc.) can register tools and drive the IDE. |
| 🌐 | **CloakBrowser Panel** | Embedded WebView2 side-panel with CDP bridge. Navigate, extract content, take screenshots — all from agent commands. |
| 🤖 | **Multi-Provider LLM** | Provider chain: Claude (primary) → OpenAI (fallback) → Ollama (offline). Automatic failover with exponential backoff. |
| 🧠 | **HuggingFace Models** | Local inference with CodeT5+ (summarization), CodeBERT (similarity), MiniLM (semantic search). Cached in `./models/`. |
| 📦 | **Extension Pack** | 8 curated AI extensions (Claude Code, Copilot, Continue, Jupyter, GitLens, Prettier, Python, Spell Checker) auto-installed. |
| 📚 | **Knowledge Pipeline** | Weekly ArXiv + Semantic Scholar crawl. Self-updating knowledge base with deduplication. |
| ⚡ | **Streaming** | Real-time token streaming via WebSocket. Ghost text appears within 500ms of first token. |
| 🔒 | **Tool Approval** | MCP tool calls that mutate state require explicit user approval via VS Code dialog. |
| 💾 | **Session Memory** | SQLite-backed interaction history, workspace file index, and tool call audit trail. |

---

## 🏗 Architecture

```
┌────────────────────────────────────────────────────────────────────────┐
│  VS Code Fork (TypeScript / Electron)                                  │
│                                                                        │
│  ┌──────────────┐  ┌─────────────────┐  ┌──────────────────────────┐  │
│  │ 🔍 Inline    │  │ 🔧 Tool Approval │  │  🌐 CloakBrowser        │  │
│  │   Ghost Text │  │   Dialog (MCP)  │  │    WebView2 Panel        │  │
│  └──────┬───────┘  └────────┬────────┘  └───────────┬──────────────┘  │
└─────────┼───────────────────┼────────────────────────┼────────────────┘
          │ HTTP / WebSocket  │                        │ WebSocket
          ▼                   ▼                        ▼
┌─────────────────────────────────────────────────────────────────────────┐
│  🐍 Python Agent Backend (FastAPI — localhost:8765)                     │
│                                                                         │
│  ┌───────────────────────────────────────────────────────────────────┐  │
│  │  Orchestrator — routes requests to the right module              │  │
│  │                                                                   │  │
│  │  ┌──────────────┐  ┌────────────────┐  ┌──────────────────────┐ │  │
│  │  │ 🔍 Code      │  │ 🔧 MCP Server  │  │ 📦 Extension Mgr    │ │  │
│  │  │   Analyzer   │  │   (tool reg/   │  │   (install/bundle)   │ │  │
│  │  │ (AST + LLM)  │  │    approval)   │  │                      │ │  │
│  │  └──────────────┘  └────────────────┘  └──────────────────────┘ │  │
│  │  ┌──────────────────────────────────────────────────────────┐    │  │
│  │  │ 🌐 CloakBrowser Bridge (CDP ↔ WebView2)                  │    │  │
│  │  └──────────────────────────────────────────────────────────┘    │  │
│  │  ┌──────────────────────────────────────────────────────────┐    │  │
│  │  │ 💾 Memory Manager (SQLite session context + workspace)    │    │  │
│  │  └──────────────────────────────────────────────────────────┘    │  │
│  └───────────────────────────────────────────────────────────────────┘  │
└──────────┬──────────────────────────────────────┬───────────────────────┘
           │                                      │
           ▼                                      ▼
    🤖 LLM APIs                              🧠 HuggingFace
    Claude / OpenAI / Ollama                 CodeT5+ / CodeBERT / MiniLM
```

---

## ⚡ Quick Start

### Prerequisites

- **Python 3.11+**
- **Git**
- **4 GB+ RAM** (8 GB+ for local HuggingFace models)
- **Anthropic API key** (for Claude — primary LLM)

### Install & Run

```bash
# Clone
git clone https://github.com/dungnotnull/ai-ide-builder.git
cd ai-ide-builder

# Create virtual environment
python -m venv .venv

# Activate (Linux/macOS)
source .venv/bin/activate
# Activate (Windows)
.venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Configure API keys
cp config/.env.example config/.env
# Edit config/.env — add your ANTHROPIC_API_KEY

# Start the agent backend
python -m agent.main
```

### Verify

```bash
curl http://127.0.0.1:8765/health
# {"status":"ok","agent":"ai-ide-builder","version":"1.0.0"}
```

### Install VS Code Extension

```bash
cd upstream/vscode-scaffold
npm install
npm run compile
npx vsce package
code --install-extension ai-ide-builder-1.0.0.vsix
```

---

## 📡 API Reference

### Analysis

| Method | Endpoint | Description |
|:------:|----------|-------------|
| `POST` | `/analyze` | Code review, explain, refactor, or security audit |
| `POST` | `/workspace/scan` | Scan workspace files by glob pattern |
| `GET` | `/workspace/context` | Get recently analyzed files |

### MCP (Model Context Protocol)

| Method | Endpoint | Description |
|:------:|----------|-------------|
| `POST` | `/mcp/tool` | Execute a registered MCP tool |
| `POST` | `/mcp/jsonrpc` | JSON-RPC 2.0 compliant endpoint |
| `GET` | `/mcp/pending` | List tool calls awaiting user approval |
| `POST` | `/mcp/approve/{call_id}` | Approve a pending tool call |
| `POST` | `/mcp/deny/{call_id}` | Deny a pending tool call |

### Browser & Extensions

| Method | Endpoint | Description |
|:------:|----------|-------------|
| `POST` | `/browser` | Navigate, extract content, or take screenshot |
| `POST` | `/extension` | Install, bundle, or configure VS Code extensions |

### System

| Method | Endpoint | Description |
|:------:|----------|-------------|
| `GET` | `/health` | Health check |
| `GET` | `/status` | Module availability and registered tools |
| `GET` | `/models` | HuggingFace model registry |
| `GET` | `/session/{id}/history` | Interaction history for a session |
| `WS` | `/ws/{session_id}` | Streaming WebSocket for real-time tokens |

### Example: Code Review

```bash
curl -X POST http://127.0.0.1:8765/analyze \
  -H "Content-Type: application/json" \
  -d '{
    "session_id": "demo",
    "file_path": "app.py",
    "language": "python",
    "code": "def login(user, pwd):\n    if pwd == \"admin123\":\n        return True\n    return False",
    "action": "security"
  }'
```

### Example: MCP Tool Call

```bash
curl -X POST http://127.0.0.1:8765/mcp/tool \
  -H "Content-Type: application/json" \
  -d '{
    "session_id": "demo",
    "tool_name": "read_file",
    "params": {"path": "config/agent_config.yaml"},
    "require_approval": false
  }'
```

---

## 🐳 Docker Deployment

```bash
# Start all services (agent + ollama + knowledge updater)
docker compose -f docker/docker-compose.yml up -d

# Check health
curl http://127.0.0.1:8765/health

# View logs
docker compose -f docker/docker-compose.yml logs -f ai-ide-agent

# Stop
docker compose -f docker/docker-compose.yml down
```

| Service | Port | Description |
|---------|------|-------------|
| `ai-ide-agent` | 8765 | FastAPI backend (localhost only) |
| `ollama` | 11434 | Local LLM for offline mode |
| `knowledge-updater` | — | Weekly ArXiv crawl cron (Sunday 02:00) |

---

## 📁 Project Structure

```
ai-ide-builder/
│
├── agent/                          # Python Agent Backend
│   ├── main.py                     # FastAPI server (18 endpoints + WebSocket)
│   ├── orchestrator.py             # Request routing with action validation
│   ├── config.py                   # YAML config loader with env overrides
│   ├── memory/
│   │   └── memory_manager.py       # SQLite session store + workspace index
│   └── modules/
│       ├── code_analyzer.py        # AST (Python) + regex (JS/TS) + LLM analysis
│       ├── mcp_server.py           # MCP JSON-RPC tool host with approval flow
│       ├── extension_manager.py    # VS Code extension install/bundle/configure
│       └── cloakbrowser_bridge.py  # CDP + Playwright browser bridge
│
├── tools/                          # Shared Tooling
│   ├── llm_client.py               # Unified Claude/OpenAI/Ollama client
│   ├── prompt_templates.py         # 7 structured prompt templates
│   ├── hf_model_manager.py         # HuggingFace lazy model loader
│   ├── knowledge_updater.py        # ArXiv + Semantic Scholar + web crawler
│   └── benchmark.py                # Latency benchmark runner
│
├── upstream/                       # VS Code Extension Layer
│   ├── vscode-scaffold/            # Full TypeScript extension
│   │   ├── src/
│   │   │   ├── extension.ts        # Entry point — activation, health check, status bar
│   │   │   ├── client/
│   │   │   │   └── backendClient.ts    # HTTP + WebSocket client with reconnection
│   │   │   ├── providers/
│   │   │   │   ├── inlineCompletionProvider.ts  # Ghost text provider
│   │   │   │   └── diagnosticProvider.ts        # Diagnostic squiggles
│   │   │   ├── panel/
│   │   │   │   └── agentPanel.ts   # Webview sidebar with streaming
│   │   │   └── commands/
│   │   │       └── index.ts        # 5 command palette actions
│   │   ├── package.json            # Extension manifest
│   │   ├── tsconfig.json
│   │   └── webpack.config.js
│   └── extension-pack/             # Curated extension pack
│       └── package.json            # 8 AI extensions
│
├── config/
│   ├── agent_config.yaml           # Agent configuration
│   └── .env.example                # Environment variables template
│
├── docker/
│   ├── Dockerfile                  # Multi-stage production build
│   └── docker-compose.yml          # Full stack with resource limits
│
├── tests/
│   ├── test_agent.py               # 40+ test cases
│   └── test-scenarios.md           # 7 end-to-end test scenarios
│
├── docs/
│   └── DEPLOYMENT.md               # Windows/Linux/macOS/Docker guides
│
├── ai_layer/patches/
│   ├── adr-001-python-backend.md   # Architecture Decision Record
│   └── mcp_integration.md          # MCP integration design
│
├── SECOND-KNOWLEDGE-BRAIN.md       # Self-updating research knowledge base
├── requirements.txt                # Python dependencies
├── LICENSE                         # MIT License
└── .gitignore
```

---

## 🤖 LLM Provider Chain

```
Request ──► Claude (claude-opus-4-8)
               │ on 429/503/timeout
               ▼
           OpenAI (gpt-4o)
               │ on failure
               ▼
           Ollama (codellama) ── local, offline, private
```

| Provider | Model | Use Case | Token Budget |
|----------|-------|----------|:------------:|
| Claude | `claude-opus-4-8` | Multi-file refactor, PR review, long-context | 50k in / 4k out |
| Claude | `claude-sonnet-4-6` | Inline explain/review (low latency) | 8k in / 1k out |
| OpenAI | `gpt-4o` | Multimodal (screenshot + code) | 16k in / 2k out |
| Ollama | `codellama` | Offline/privacy mode, all tasks | 8k in / 2k out |

---

## 🧠 HuggingFace Models

| Model | Task | Size | Why |
|-------|------|:----:|-----|
| `Salesforce/codet5p-770m` | Code summarization | 770M | Best open offline code-to-docstring model |
| `sentence-transformers/all-MiniLM-L6-v2` | Semantic search | 80M | 14k tokens/sec on CPU — real-time IDE use |
| `microsoft/codebert-base` | Code similarity | 125M | Bimodal code+NL pre-training from GitHub |

Models are **lazy-loaded** on first use and cached in `./models/`. No download required until you use them.

---

## 🔧 MCP Built-in Tools

| Tool | Approval | Description |
|------|:--------:|-------------|
| `read_file` | No | Read workspace file contents |
| `write_file` | **Yes** | Write content to a workspace file |
| `run_terminal` | **Yes** | Execute a shell command |
| `search_workspace` | No | Search files by glob pattern |
| `list_tools` | No | List all registered tools |

Register custom tools via `MCPServer.register_tool()`.

---

## ⚙️ Configuration

All settings in `config/agent_config.yaml`. Environment variables override YAML values.

| Variable | Required | Default | Description |
|----------|:--------:|---------|-------------|
| `ANTHROPIC_API_KEY` | **Yes** | — | Claude API key |
| `OPENAI_API_KEY` | No | — | OpenAI fallback key |
| `OLLAMA_BASE_URL` | No | `localhost:11434` | Ollama server URL |
| `OLLAMA_MODEL` | No | `codellama` | Local model name |
| `CLAUDE_MODEL` | No | `claude-opus-4-8` | Override Claude model |
| `HF_HOME` | No | `./models` | HuggingFace cache directory |
| `LOG_LEVEL` | No | `INFO` | `DEBUG` / `INFO` / `WARNING` / `ERROR` |

---

## 🎯 Performance Targets

| Metric | Target | How to Measure |
|--------|:------:|----------------|
| MCP tool call latency | **< 200ms** | `python tools/benchmark.py` |
| Code review response | **< 3s** | `POST /analyze` p95 |
| Browser page extraction | **< 5s** | `POST /browser` p95 |
| Streaming first token | **< 500ms** | WebSocket `/ws/{id}` |

```bash
python tools/benchmark.py
```

---

## 🧪 Testing

```bash
python -m pytest tests/test_agent.py -v
```

**40+ test cases** covering:

- MemoryManager — store, retrieve, history, workspace index, tool call stats
- CodeAnalyzer — Python AST (bare except, mutable defaults, unused args, secrets), JS/TS regex (eval, var, console, ==, secrets), truncation
- MCPServer — tool registry, read/write/terminal, JSON-RPC, approval flow, custom tools, register/unregister
- ExtensionManager — manifest generation, settings merge, validation
- LLMClient — provider fallback, all-fail, token truncation
- PromptTemplates — all 7 templates, get/validate
- KnowledgeUpdater — deduplication, scoring, brain append, stats
- HFModelManager — registry structure, lazy load, unload

---

## 📚 Documentation

| Document | Description |
|----------|-------------|
| [DEPLOYMENT.md](docs/DEPLOYMENT.md) | Platform-specific setup: Windows, Linux, macOS, Docker |
| [ADR-001](ai_layer/patches/adr-001-python-backend.md) | Architecture Decision: Python backend vs TypeScript-only |
| [MCP Integration](ai_layer/patches/mcp_integration.md) | MCP host design for VS Code |
| [SECOND-KNOWLEDGE-BRAIN.md](SECOND-KNOWLEDGE-BRAIN.md) | Self-updating research knowledge base |
| [Test Scenarios](tests/test-scenarios.md) | 7 end-to-end test scenarios |

---

## 📜 License

This project is licensed under the **MIT License** — see the [LICENSE](LICENSE) file for details.

VS Code upstream: `microsoft/vscode` at tag `v1.95.3` (MIT License).

---

<div align="center">

**Built with purpose by [dungnotnull](https://github.com/dungnotnull)**

</div>
