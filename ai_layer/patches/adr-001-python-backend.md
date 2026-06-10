# ADR-001: Python Backend vs TypeScript-Only Architecture

**Status:** Accepted
**Date:** 2026-06-10
**Context:** Phase 0 — Research & Architecture

## Decision

Use a Python FastAPI backend (`localhost:8765`) as the agent runtime, communicating with the VS Code extension (TypeScript) via HTTP/WebSocket, instead of implementing all agent logic purely in TypeScript within the VS Code extension host process.

## Context

The ai-ide-builder IDE needs to support:
- LLM API integration (Claude, OpenAI, Ollama) with streaming
- HuggingFace model inference (CodeT5+, CodeBERT, MiniLM) for local code analysis
- MCP tool registration, approval state machine, and streaming result delivery
- Session memory with SQLite persistence
- Research knowledge crawl (ArXiv, Semantic Scholar)
- CloakBrowser WebView2 IPC bridge

Both the TypeScript-only and Python-backend approaches were evaluated.

## Alternatives Considered

### Option A: TypeScript-Only (Extension Host)
All agent logic runs in the VS Code Extension Host Node.js process.

**Pros:**
- Single process, no IPC overhead
- Direct access to VS Code APIs without HTTP bridge
- Simpler deployment (one extension package)

**Cons:**
- Node.js ecosystem has poor ML/AI library support (no HuggingFace transformers, no sentence-transformers, no PyTorch)
- Would require HTTP calls to an external model server for all HuggingFace inference anyway
- LLM client libraries (anthropic, openai) exist in both ecosystems but Python versions are more mature
- SQLite access possible via better-sqlite3 but less ergonomic than Python
- Knowledge crawl with ArXiv/Semantic Scholar has no equivalent Node.js libraries to crawl4ai
- Harder to integrate future ML models (FAISS, LangChain, custom fine-tuned models)

### Option B: Python Backend (FastAPI) + TypeScript Extension
Agent logic runs in a local Python FastAPI server. VS Code extension is a thin UI layer that communicates via HTTP/WebSocket.

**Pros:**
- Full access to Python ML ecosystem (HuggingFace, PyTorch, sentence-transformers, FAISS)
- Mature LLM SDKs (anthropic, openai) with streaming support
- SQLite built into Python stdlib, zero-dependency
- crawl4ai, requests, beautifulsoup4 for knowledge pipeline
- Separation of concerns: UI (TypeScript) vs. AI logic (Python)
- Can run independently of VS Code for testing and development
- Docker-friendly for deployment

**Cons:**
- Two processes to manage (extension + backend)
- HTTP/WebSocket latency between UI and backend (~1-5ms localhost)
- Requires Python runtime installed or Docker
- More complex debugging across process boundary

## Decision Rationale

The Python ecosystem advantage for AI/ML is decisive. Every HuggingFace model, every sentence-transformers pipeline, and every PyTorch inference workload requires Python. A TypeScript-only approach would need a Python sidecar for model inference regardless, adding the same IPC overhead without the clean separation.

The localhost HTTP latency (1-5ms) is negligible compared to LLM API latency (500ms-3000ms) and does not affect the user experience targets (MCP < 200ms, review < 3s, browser < 5s).

## Consequences

- The VS Code extension must verify the Python backend is running at startup (health check)
- Extension package must include instructions for Python runtime or Docker setup
- WebSocket connection manages streaming tokens for ghost text
- Backend can be developed and tested independently with `curl` or HTTP clients
- Future migration to a hosted backend (remote server) requires only changing the URL

## Related Decisions

- FastAPI chosen over Flask for async-native WebSocket and streaming support (see PROJECT-detail.md)
- SQLite chosen over Postgres for zero-dependency local persistence (see PROJECT-detail.md)
- WebSocket chosen over SSE for bidirectional communication (approval dialog responses flow from VS Code to backend)
