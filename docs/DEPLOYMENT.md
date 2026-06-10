# Deployment Guide — ai-ide-builder

## Prerequisites

- Python 3.11+
- Node.js 18+ (for VS Code extension development only)
- Git
- 4GB+ RAM (8GB+ for local HuggingFace models)

## Quick Start (Local Development)

```bash
# Clone the repository
git clone https://github.com/ai-ide-builder/ai-ide-builder.git
cd ai-ide-builder

# Create virtual environment
python -m venv .venv
# Windows
.venv\Scripts\activate
# Linux/macOS
source .venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Copy environment template
cp config/.env.example config/.env
# Edit .env with your API keys

# Start the agent backend
python -m agent.main
```

The backend starts at `http://127.0.0.1:8765`. Verify with:
```bash
curl http://127.0.0.1:8765/health
```

## Windows Setup (WebView2)

WebView2 is pre-installed on Windows 11. For Windows 10:

1. Download and install [Microsoft Edge WebView2 Runtime](https://developer.microsoft.com/en-us/microsoft-edge/webview2/)
2. CloakBrowser uses WebView2's CDP interface on port 9222

```powershell
# Verify WebView2 is available
reg query "HKLM\SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BEB-5B0A05B5E711}" /v pv

# Start the agent
python -m agent.main
```

## Linux Setup (Ubuntu 22.04)

```bash
# System dependencies
sudo apt update && sudo apt install -y \
    python3.11 python3.11-venv python3-pip \
    libwebkit2gtk-4.1-dev build-essential

# Create venv and install
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# For Playwright browser fallback
playwright install chromium

# Start the agent
python -m agent.main
```

## macOS Setup (macOS 14+)

```bash
# Using Homebrew
brew install python@3.11

python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Playwright fallback for CloakBrowser
playwright install chromium

python -m agent.main
```

## Docker Deployment

```bash
# Build and start all services
docker compose -f docker/docker-compose.yml up -d

# Check health
curl http://127.0.0.1:8765/health

# View logs
docker compose -f docker/docker-compose.yml logs -f ai-ide-agent

# Stop all services
docker compose -f docker/docker-compose.yml down
```

### Docker Services

| Service | Port | Description |
|---------|------|-------------|
| ai-ide-agent | 8765 | FastAPI backend (localhost only) |
| ollama | 11434 | Local LLM for offline mode |
| knowledge-updater | - | Weekly ArXiv crawl cron |

### Docker with GPU (NVIDIA)

Uncomment the GPU section in `docker/docker-compose.yml`:
```yaml
deploy:
  resources:
    reservations:
      devices:
        - driver: nvidia
          count: 1
          capabilities: [gpu]
```

## VS Code Extension Installation

### From Source

```bash
cd upstream/vscode-scaffold
npm install
npm run compile
# Package as .vsix
npx vsce package
# Install
code --install-extension ai-ide-builder-1.0.0.vsix
```

### Pre-built Extension Pack

```bash
# Install the full AI extension pack
python -c "
from agent.modules.extension_manager import ExtensionManager
import asyncio
mgr = ExtensionManager()
result = asyncio.run(mgr.handle('bundle', []))
print(result)
"
```

## Environment Variables

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `ANTHROPIC_API_KEY` | Yes | - | Claude API key (primary LLM) |
| `OPENAI_API_KEY` | No | - | OpenAI API key (fallback) |
| `OLLAMA_BASE_URL` | No | `http://localhost:11434` | Ollama server URL |
| `OLLAMA_MODEL` | No | `codellama` | Local model name |
| `CLAUDE_MODEL` | No | `claude-opus-4-8` | Claude model override |
| `OPENAI_MODEL` | No | `gpt-4o` | OpenAI model override |
| `HF_HOME` | No | `./models` | HuggingFace cache dir |
| `LOG_LEVEL` | No | `INFO` | Logging level |

## HuggingFace Model Setup (Optional)

Models are downloaded automatically on first use. For offline environments:

```bash
# Pre-download all models (requires ~4GB disk)
python -c "
from tools.hf_model_manager import HFModelManager
mgr = HFModelManager()
for task in ['code_summarization', 'code_similarity', 'semantic_search']:
    print(f'Pre-loading {task}...')
    mgr._load(task)
print('All models cached.')
"
```

## Knowledge Brain Pipeline

```bash
# Run manually
python tools/knowledge_updater.py

# Check stats
python -c "
from tools.knowledge_updater import KnowledgeUpdater
import json
u = KnowledgeUpdater()
print(json.dumps(u.get_stats(), indent=2))
"
```

## Performance Targets

| Metric | Target | Measurement |
|--------|--------|-------------|
| MCP tool call latency | < 200ms | `tools/benchmark.py` |
| Code review response | < 3s | `POST /analyze` p95 |
| Browser extraction | < 5s | `POST /browser` p95 |

Run benchmarks:
```bash
python tools/benchmark.py
```

## Troubleshooting

### Backend won't start
- Check port 8765 is free: `lsof -i :8765` (Linux/macOS) or `netstat -ano | findstr :8765` (Windows)
- Verify Python 3.11+: `python --version`
- Check dependencies: `pip install -r requirements.txt`

### LLM calls fail
- Verify `ANTHROPIC_API_KEY` is set in `.env` or environment
- Check API key validity: `curl -H "x-api-key: $ANTHROPIC_API_KEY" https://api.anthropic.com/v1/messages`
- Fallback chain: Claude -> OpenAI -> Ollama

### CloakBrowser not connecting
- WebView2 runtime must be installed (Windows)
- CDP port 9222 must be available
- Agent falls back to headless Playwright automatically

### Docker issues
- Ensure Docker Desktop is running
- Check logs: `docker compose logs ai-ide-agent`
- Rebuild: `docker compose build --no-cache`
