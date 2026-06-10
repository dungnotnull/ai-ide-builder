# Test Scenarios — ai-ide-builder

## Scenario 1: Inline Code Review on File Save

**Trigger:** Developer saves a Python file containing a bare `except:` clause and a hardcoded API key.

**Steps:**
1. VS Code extension detects `onDidSaveTextDocument` event
2. Extension sends `POST /analyze` with `action=review`, `language=python`, full file content
3. Orchestrator routes to `CodeAnalyzer`
4. AST static analysis identifies bare `except:` at line 14 → DiagnosticResult(severity=warning)
5. LLM (Claude) review identifies hardcoded API key at line 7 → DiagnosticResult(severity=error)
6. Response JSON returned with 2 diagnostics
7. Extension renders: red squiggle on line 7 (hover: "Hardcoded secret — move to env var"), yellow squiggle on line 14

**Expected Output:**
```json
{
  "diagnostics": [
    {"line": 7, "severity": "error", "message": "Hardcoded API key detected", "fix": "Use os.environ['API_KEY'] instead"},
    {"line": 14, "severity": "warning", "message": "Bare except: catches all exceptions", "fix": "Use except Exception:"}
  ]
}
```

**Pass Criteria:** Both diagnostics present, severities correct, latency < 3s

---

## Scenario 2: MCP Tool Call — Read File with Approval

**Trigger:** External AI agent (e.g. Claude Code) sends MCP request to read `/workspace/config.yaml`

**Steps:**
1. MCP client sends JSON-RPC to `POST /mcp/tool` with `tool_name=read_file`, `params={path: "/workspace/config.yaml"}`
2. `MCPServer` finds tool in registry, `requires_approval=false` for read_file
3. `_tool_read_file()` reads the file
4. Returns content, size, line count

**Expected Output:**
```json
{
  "tool": "read_file",
  "result": {
    "path": "/workspace/config.yaml",
    "content": "...",
    "size_bytes": 1240,
    "lines": 45
  }
}
```

**Pass Criteria:** File content returned correctly, no approval prompt triggered for read_file

---

## Scenario 3: MCP Tool Call — Terminal Command Requires Approval

**Trigger:** AI agent requests `run_terminal` with `command="rm -rf ./tmp"`

**Steps:**
1. `POST /mcp/tool` with `tool_name=run_terminal`, `params={command: "rm -rf ./tmp"}`, `require_approval=true`
2. `MCPServer` creates `PendingApproval` entry, logs call_id
3. VS Code extension receives pending approval notification via WebSocket
4. Developer sees approval dialog: "run_terminal: rm -rf ./tmp — Approve/Deny?"
5. Developer clicks **Deny**
6. `MCPServer.deny_call(call_id)` called — returns `{"error": "Tool call denied by user"}`

**Expected Output:**
```json
{"error": "Tool call denied by user"}
```

**Pass Criteria:** No command executed, denial recorded in memory tool_calls table, response within 2s of user action

---

## Scenario 4: CloakBrowser Web Research During Coding

**Trigger:** Developer right-clicks on an import statement `from fastapi import FastAPI` and selects "Look up docs"

**Steps:**
1. Extension sends `POST /browser` with `url="https://fastapi.tiangolo.com/reference/applications/"`, `action=extract`
2. Orchestrator routes to `CloakBrowserBridge`
3. Bridge navigates to URL (or Playwright fallback if CloakBrowser unavailable)
4. Extracts main content text from page body
5. LLM (Claude) summarizes extracted text into 3 bullet points
6. Summary rendered in VS Code side panel

**Expected Output:**
```json
{
  "url": "https://fastapi.tiangolo.com/reference/applications/",
  "text": "FastAPI class — The main FastAPI application class...",
  "chars": 4520
}
```

**Pass Criteria:** Page content extracted (≥ 200 chars), extraction latency < 5s, summary rendered in panel

---

## Scenario 5: Extension Pack Installation

**Trigger:** First-time setup wizard runs `POST /extension` with `action=bundle`

**Steps:**
1. `ExtensionManager.handle(action="bundle", ...)` called
2. Iterates over `DEFAULT_EXTENSION_PACK` (8 extensions)
3. Calls `code --install-extension {id}` for each
4. Reports results: installed count, failed count, per-extension status
5. Applies `BASE_SETTINGS` patch to VS Code settings.json:
   - `ai-ide-builder.agentBackendUrl` = http://127.0.0.1:8765
   - `editor.inlineSuggest.enabled` = true
   - etc.

**Expected Output:**
```json
{
  "installed": 7,
  "failed": 1,
  "results": [
    {"id": "anthropics.claude-code", "success": true, "message": "Installed successfully"},
    {"id": "GitHub.copilot", "success": true, "message": "Installed successfully"},
    ...
  ]
}
```

**Pass Criteria:** ≥ 6/8 extensions installed, settings.json patched with all AI IDE keys, latency < 120s total

---

## Scenario 6: Code Refactor with Streaming

**Trigger:** Developer selects a function and runs "Refactor: Improve Readability" from command palette

**Steps:**
1. Extension sends `action=refactor` with `language=python`, `code=<selected function>`, `refactor_goal="improve readability"`
2. WebSocket connection active — orchestrator uses streaming path
3. Claude streams refactored code tokens → extension renders as ghost text in real-time
4. `WebSocket.send_json({"type": "token", "data": token})` for each token
5. Final `{"type": "done", "result": {...}}` message closes stream

**Expected Output (streaming):**
```
{"type": "token", "data": "def "}
{"type": "token", "data": "calculate"}
... (streaming tokens)
{"type": "done", "result": {"refactored_code": "def calculate_total(items): ..."}}
```

**Pass Criteria:** First token arrives within 500ms, full response within 5s, refactored code preserves function signature

---

## Scenario 7: Knowledge Updater Weekly Run

**Trigger:** Cron fires `tools/knowledge_updater.py` (Sunday 02:00)

**Steps:**
1. `KnowledgeUpdater.run()` called
2. Fetches ArXiv cs.SE last 25 papers, cs.PL last 25, cs.HC last 25
3. Fetches Semantic Scholar for 4 query terms (10 results each)
4. Scores each entry: recency × keyword relevance
5. Filters: score >= 0.4, not already in `knowledge_hashes.db`
6. Takes top-10 by score
7. Appends table rows to `SECOND-KNOWLEDGE-BRAIN.md` under Knowledge Update Log
8. Marks all 10 as seen in hash DB

**Expected Output:**
- Console: "Knowledge updater complete: 10 new entries added"
- `SECOND-KNOWLEDGE-BRAIN.md` has 10 new table rows under today's date
- Second run of same week: "No new entries above relevance threshold"

**Pass Criteria:** Run completes in < 60s, no duplicates added on second run, all entries have valid URLs
