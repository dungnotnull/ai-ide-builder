"""
Automated tests for ai-ide-builder agent.
Covers: MemoryManager, CodeAnalyzer, MCPServer, ExtensionManager, CloakBrowserBridge,
        LLMClient, HFModelManager, KnowledgeUpdater, PromptTemplates.
"""

import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

sys.path.insert(0, str(Path(__file__).parent.parent))


# ── MemoryManager Tests ──────────────────────────────────────────────────────

class TestMemoryManager(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp()
        db_path = Path(self.tmp_dir) / "test_memory.db"
        from agent.memory.memory_manager import MemoryManager
        self.memory = MemoryManager(db_path=db_path)

    def test_store_and_retrieve_interaction(self):
        self.memory.store_interaction(
            session_id="test-session",
            request={"action": "review", "code": "x = 1"},
            response={"diagnostics": []},
        )
        history = self.memory.get_history("test-session")
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["request"]["action"], "review")
        self.assertEqual(history[0]["response"]["diagnostics"], [])

    def test_get_history_empty_session(self):
        history = self.memory.get_history("nonexistent-session")
        self.assertEqual(history, [])

    def test_get_history_respects_limit(self):
        for i in range(5):
            self.memory.store_interaction("s", {"i": i}, {"r": i})
        history = self.memory.get_history("s", limit=3)
        self.assertEqual(len(history), 3)

    def test_index_file(self):
        self.memory.index_file("/workspace/main.py", "python", "Entry point")
        ctx = self.memory.get_workspace_context("any-session")
        self.assertIsNotNone(ctx)
        self.assertEqual(len(ctx["recent_files"]), 1)
        self.assertEqual(ctx["recent_files"][0]["language"], "python")

    def test_index_file_upsert(self):
        self.memory.index_file("/workspace/main.py", "python", "v1")
        self.memory.index_file("/workspace/main.py", "python", "v2")
        ctx = self.memory.get_workspace_context("any")
        self.assertEqual(len(ctx["recent_files"]), 1)
        self.assertEqual(ctx["recent_files"][0]["summary"], "v2")

    def test_workspace_context_returns_none_when_empty(self):
        ctx = self.memory.get_workspace_context("empty")
        self.assertIsNone(ctx)

    def test_store_tool_call(self):
        self.memory.store_tool_call(
            session_id="test-session",
            tool_name="read_file",
            params={"path": "/tmp/test.txt"},
            result={"content": "hello"},
            approved=True,
        )
        stats = self.memory.get_tool_call_stats("test-session")
        self.assertIn("read_file", stats)
        self.assertEqual(stats["read_file"]["calls"], 1)
        self.assertEqual(stats["read_file"]["approved"], 1)

    def test_tool_call_stats_denied(self):
        self.memory.store_tool_call("s", "run_terminal", {"cmd": "rm"}, approved=False)
        stats = self.memory.get_tool_call_stats("s")
        self.assertEqual(stats["run_terminal"]["approved"], 0)

    def test_multiple_sessions_isolated(self):
        self.memory.store_interaction("session-a", {"x": 1}, {"y": 1})
        self.memory.store_interaction("session-b", {"x": 2}, {"y": 2})
        hist_a = self.memory.get_history("session-a")
        hist_b = self.memory.get_history("session-b")
        self.assertEqual(len(hist_a), 1)
        self.assertEqual(len(hist_b), 1)
        self.assertEqual(hist_a[0]["request"]["x"], 1)
        self.assertEqual(hist_b[0]["request"]["x"], 2)


# ── CodeAnalyzer Tests ──────────────────────────────────────────────────────

class TestCodeAnalyzerStatic(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        from agent.memory.memory_manager import MemoryManager
        from agent.modules.code_analyzer import CodeAnalyzer
        db_path = Path(tempfile.mkdtemp()) / "mem.db"
        memory = MemoryManager(db_path=db_path)
        self.analyzer = CodeAnalyzer(memory=memory)
        self.analyzer.llm = None

    async def test_bare_except_detected(self):
        code = "try:\n    x = 1\nexcept:\n    pass"
        result = await self.analyzer.analyze(
            action="review",
            payload={"code": code, "language": "python", "file_path": "test.py"},
        )
        messages = [d["message"] for d in result["diagnostics"]]
        self.assertTrue(any("Bare" in m for m in messages))

    async def test_mutable_default_detected(self):
        code = "def foo(items=[]):\n    items.append(1)\n    return items"
        result = await self.analyzer.analyze(
            action="review",
            payload={"code": code, "language": "python", "file_path": "test.py"},
        )
        messages = [d["message"] for d in result["diagnostics"]]
        self.assertTrue(any("Mutable default" in m for m in messages))

    async def test_syntax_error_detected(self):
        code = "def foo(\n    return 1"
        result = await self.analyzer.analyze(
            action="review",
            payload={"code": code, "language": "python", "file_path": "test.py"},
        )
        self.assertTrue(any(d["severity"] == "error" for d in result["diagnostics"]))

    async def test_clean_code_no_static_issues(self):
        code = "def add(a: int, b: int) -> int:\n    return a + b"
        result = await self.analyzer.analyze(
            action="review",
            payload={"code": code, "language": "python", "file_path": "test.py"},
        )
        static_issues = [d for d in result["diagnostics"] if d.get("source") == "ast-static"]
        self.assertEqual(len(static_issues), 0)

    async def test_explain_action_returns_structure(self):
        code = "x = [i**2 for i in range(10)]"
        result = await self.analyzer.analyze(
            action="explain",
            payload={"code": code, "language": "python", "file_path": "test.py"},
        )
        self.assertIn("explanation", result)
        self.assertEqual(result["action"], "explain")

    async def test_js_eval_detected(self):
        code = "const x = eval(userInput);"
        result = await self.analyzer.analyze(
            action="review",
            payload={"code": code, "language": "javascript", "file_path": "test.js"},
        )
        messages = [d["message"] for d in result["diagnostics"]]
        self.assertTrue(any("eval" in m for m in messages))

    async def test_js_var_detected(self):
        code = "var x = 1;"
        result = await self.analyzer.analyze(
            action="review",
            payload={"code": code, "language": "javascript", "file_path": "test.js"},
        )
        messages = [d["message"] for d in result["diagnostics"]]
        self.assertTrue(any("var" in m for m in messages))

    async def test_js_hardcoded_secret(self):
        code = 'const apiKey = "sk-1234567890abcdefghijklmnop";'
        result = await self.analyzer.analyze(
            action="review",
            payload={"code": code, "language": "javascript", "file_path": "test.js"},
        )
        severities = [d["severity"] for d in result["diagnostics"]]
        self.assertIn("error", severities)

    async def test_diagnostic_result_to_dict(self):
        from agent.modules.code_analyzer import DiagnosticResult
        d = DiagnosticResult(line=1, severity="error", message="test", fix="fix it")
        result_dict = d.to_dict()
        self.assertIsInstance(result_dict, dict)
        self.assertEqual(result_dict["line"], 1)

    async def test_empty_code_skips_llm(self):
        result = await self.analyzer.analyze(
            action="review",
            payload={"code": "   ", "language": "python", "file_path": "empty.py"},
        )
        self.assertIn("diagnostics", result)

    async def test_truncate_long_code(self):
        long_code = "x = 1\n" * 5000
        truncated = self.analyzer._truncate_code(long_code)
        self.assertLessEqual(len(truncated.split("\n")), 2001)


# ── MCPServer Tests ─────────────────────────────────────────────────────────

class TestMCPServer(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from agent.memory.memory_manager import MemoryManager
        from agent.modules.mcp_server import MCPServer
        db_path = Path(tempfile.mkdtemp()) / "mem.db"
        memory = MemoryManager(db_path=db_path)
        self.server = MCPServer(memory=memory)
        await self.server.startup()

    async def test_list_tools_returns_builtins(self):
        result = await self.server.handle_tool_call(
            tool_name="list_tools", params={}, session_id="test", require_approval=False
        )
        tool_names = [t["name"] for t in result["result"]["tools"]]
        self.assertIn("read_file", tool_names)
        self.assertIn("write_file", tool_names)
        self.assertIn("run_terminal", tool_names)
        self.assertIn("search_workspace", tool_names)

    async def test_read_existing_file(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".txt", delete=False) as f:
            f.write("hello world")
            tmp_path = f.name

        result = await self.server.handle_tool_call(
            tool_name="read_file",
            params={"path": tmp_path},
            session_id="test",
            require_approval=False,
        )
        self.assertIn("result", result)
        self.assertEqual(result["result"]["content"], "hello world")

    async def test_read_nonexistent_file(self):
        result = await self.server.handle_tool_call(
            tool_name="read_file",
            params={"path": "/nonexistent/path/file.txt"},
            session_id="test",
            require_approval=False,
        )
        self.assertIn("error", result["result"])

    async def test_write_and_read_file(self):
        tmp_path = Path(tempfile.mkdtemp()) / "test_write.txt"
        await self.server.handle_tool_call(
            tool_name="write_file",
            params={"path": str(tmp_path), "content": "written content"},
            session_id="test",
            require_approval=False,
        )
        result = await self.server.handle_tool_call(
            tool_name="read_file",
            params={"path": str(tmp_path)},
            session_id="test",
            require_approval=False,
        )
        self.assertEqual(result["result"]["content"], "written content")

    async def test_unknown_tool_returns_error(self):
        result = await self.server.handle_tool_call(
            tool_name="nonexistent_tool", params={}, session_id="test"
        )
        self.assertIn("error", result)

    async def test_terminal_command_runs(self):
        result = await self.server.handle_tool_call(
            tool_name="run_terminal",
            params={"command": "echo hello_ai_ide", "timeout_seconds": 10},
            session_id="test",
            require_approval=False,
        )
        self.assertIn("result", result)
        self.assertIn("hello_ai_ide", result["result"].get("stdout", ""))

    async def test_jsonrpc_tools_list(self):
        from agent.modules.mcp_server import JSONRPCRequest
        req = JSONRPCRequest(id=1, method="tools/list")
        resp = await self.server.handle_jsonrpc(req)
        self.assertIsNone(resp.error)
        self.assertIn("tools", resp.result)

    async def test_jsonrpc_initialize(self):
        from agent.modules.mcp_server import JSONRPCRequest
        req = JSONRPCRequest(id=1, method="initialize")
        resp = await self.server.handle_jsonrpc(req)
        self.assertIn("protocolVersion", resp.result)

    async def test_jsonrpc_unknown_method(self):
        from agent.modules.mcp_server import JSONRPCRequest
        req = JSONRPCRequest(id=1, method="nonexistent")
        resp = await self.server.handle_jsonrpc(req)
        self.assertIsNotNone(resp.error)
        self.assertEqual(resp.error["code"], -32601)

    async def test_register_custom_tool(self):
        from agent.modules.mcp_server import MCPTool
        self.server.register_tool(MCPTool(
            name="custom_tool",
            description="A test tool",
            input_schema={"type": "object", "properties": {}},
            handler=lambda: {"ok": True},
            requires_approval=False,
        ))
        result = await self.server.handle_tool_call(
            tool_name="custom_tool", params={}, session_id="test", require_approval=False,
        )
        self.assertIn("result", result)
        self.assertTrue(result["result"]["ok"])

    async def test_unregister_tool(self):
        removed = self.server.unregister_tool("read_file")
        self.assertTrue(removed)
        result = await self.server.handle_tool_call(
            tool_name="read_file", params={"path": "."}, session_id="test",
        )
        self.assertIn("error", result)

    async def test_approval_resolve(self):
        call_id = "test-call-123"
        from agent.modules.mcp_server import ApprovalState, PendingApproval
        import asyncio
        self.server._pending[call_id] = PendingApproval(
            call_id=call_id, tool_name="test", params={},
        )
        event = asyncio.Event()
        self.server._approval_events[call_id] = event

        self.server.resolve_approval(call_id, approved=True)
        self.assertEqual(self.server._pending[call_id].state, ApprovalState.APPROVED)
        self.assertTrue(event.is_set())


# ── ExtensionManager Tests ──────────────────────────────────────────────────

class TestExtensionManager(unittest.TestCase):
    def setUp(self):
        from agent.modules.extension_manager import ExtensionManager
        self.manager = ExtensionManager()

    def test_generate_extension_pack_manifest(self):
        manifest = self.manager.generate_extension_pack_manifest(
            pack_name="test-pack",
            extension_ids=["ext.one", "ext.two"],
        )
        self.assertEqual(manifest["name"], "test-pack")
        self.assertIn("ext.one", manifest["extensionPack"])
        self.assertEqual(manifest["categories"], ["Extension Packs"])

    def test_generate_manifest_with_output_dir(self):
        output = Path(tempfile.mkdtemp()) / "pack"
        manifest = self.manager.generate_extension_pack_manifest(
            pack_name="dir-test", output_dir=output,
        )
        self.assertTrue((output / "package.json").exists())
        self.assertTrue((output / "README.md").exists())

    def test_apply_base_settings(self):
        tmp_path = Path(tempfile.mkdtemp()) / "settings.json"
        result = self.manager.apply_base_settings(settings_path=tmp_path)
        self.assertIn("keys_written", result)
        settings = json.loads(tmp_path.read_text())
        self.assertIn("ai-ide-builder.agentBackendUrl", settings)

    def test_apply_settings_merges_existing(self):
        tmp_path = Path(tempfile.mkdtemp()) / "settings.json"
        existing = {"editor.fontSize": 14, "workbench.colorTheme": "dark"}
        tmp_path.write_text(json.dumps(existing))
        self.manager.apply_base_settings(settings_path=tmp_path)
        merged = json.loads(tmp_path.read_text())
        self.assertEqual(merged["editor.fontSize"], 14)
        self.assertIn("ai-ide-builder.agentBackendUrl", merged)

    def test_validate_manifest_valid(self):
        tmp = Path(tempfile.mkdtemp()) / "package.json"
        tmp.write_text(json.dumps({
            "name": "test", "displayName": "Test", "version": "1.0.0",
            "publisher": "pub", "engines": {"vscode": "^1.95.0"},
            "extensionPack": ["ext.a"],
        }))
        result = self.manager.validate_manifest(str(tmp))
        self.assertTrue(result["valid"])

    def test_validate_manifest_missing_fields(self):
        tmp = Path(tempfile.mkdtemp()) / "package.json"
        tmp.write_text(json.dumps({"name": "test"}))
        result = self.manager.validate_manifest(str(tmp))
        self.assertFalse(result["valid"])
        self.assertTrue(len(result["errors"]) > 0)

    def test_validate_manifest_nonexistent(self):
        result = self.manager.validate_manifest("/nonexistent/package.json")
        self.assertFalse(result["valid"])


# ── LLMClient Tests ─────────────────────────────────────────────────────────

class TestLLMClient(unittest.IsolatedAsyncioTestCase):
    async def test_fallback_on_provider_failure(self):
        from tools.llm_client import LLMClient
        client = LLMClient(provider_priority=["claude", "openai", "ollama"])

        call_order = []

        async def mock_claude(prompt, system):
            call_order.append("claude")
            raise ConnectionError("Claude unavailable")

        async def mock_openai(prompt, system):
            call_order.append("openai")
            return "openai response"

        client._claude_complete = mock_claude
        client._openai_complete = mock_openai

        result = await client.complete("test prompt")
        self.assertEqual(result, "openai response")
        self.assertEqual(call_order, ["claude", "openai"])

    async def test_all_providers_fail(self):
        from tools.llm_client import LLMClient
        client = LLMClient(provider_priority=["claude", "openai", "ollama"])

        async def always_fail(prompt, system):
            raise ConnectionError("unavailable")

        client._claude_complete = always_fail
        client._openai_complete = always_fail
        client._ollama_complete = always_fail

        result = await client.complete("test prompt")
        self.assertIn("unavailable", result.lower())

    async def test_truncate_long_prompt(self):
        from tools.llm_client import LLMClient
        client = LLMClient(token_budget_chars=100)
        long_prompt = "x" * 200
        truncated = client.truncate_prompt(long_prompt)
        self.assertLessEqual(len(truncated), 150)

    async def test_no_truncate_short_prompt(self):
        from tools.llm_client import LLMClient
        client = LLMClient(token_budget_chars=1000)
        short = "hello"
        self.assertEqual(client.truncate_prompt(short), "hello")


# ── PromptTemplates Tests ───────────────────────────────────────────────────

class TestPromptTemplates(unittest.TestCase):
    def test_review_template_contains_json_instruction(self):
        from tools.prompt_templates import PromptTemplates
        prompt = PromptTemplates.code_review("x = 1", "python", "test.py")
        self.assertIn("JSON", prompt)
        self.assertIn("python", prompt)
        self.assertIn("test.py", prompt)

    def test_explain_template_contains_code(self):
        from tools.prompt_templates import PromptTemplates
        prompt = PromptTemplates.code_explain("x = 1", "python")
        self.assertIn("x = 1", prompt)
        self.assertIn("python", prompt)

    def test_refactor_template(self):
        from tools.prompt_templates import PromptTemplates
        prompt = PromptTemplates.code_refactor("x = 1", "python", "improve speed")
        self.assertIn("improve speed", prompt)

    def test_security_template(self):
        from tools.prompt_templates import PromptTemplates
        prompt = PromptTemplates.security_audit("query = 'SELECT *'", "python")
        self.assertIn("SQL injection", prompt)

    def test_get_template_valid(self):
        from tools.prompt_templates import get_template
        template = get_template("review")
        self.assertTrue(callable(template))

    def test_get_template_invalid(self):
        from tools.prompt_templates import get_template
        with self.assertRaises(ValueError):
            get_template("nonexistent")

    def test_mcp_planning_template(self):
        from tools.prompt_templates import PromptTemplates
        tools = [{"name": "read_file", "description": "Read a file"}]
        prompt = PromptTemplates.mcp_tool_planning("Read config.yaml", tools)
        self.assertIn("read_file", prompt)
        self.assertIn("config.yaml", prompt)

    def test_summarize_extraction_template(self):
        from tools.prompt_templates import PromptTemplates
        prompt = PromptTemplates.summarize_extraction("Long text here", "https://example.com")
        self.assertIn("example.com", prompt)

    def test_commit_message_template(self):
        from tools.prompt_templates import PromptTemplates
        prompt = PromptTemplates.commit_message("+ added feature", "new auth module")
        self.assertIn("added feature", prompt)
        self.assertIn("auth module", prompt)


# ── KnowledgeUpdater Tests ──────────────────────────────────────────────────

class TestKnowledgeUpdater(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = Path(tempfile.mkdtemp())
        import tools.knowledge_updater as ku
        ku.HASH_DB = self.tmp_dir / "hashes.db"
        ku.KNOWLEDGE_BRAIN = self.tmp_dir / "brain.md"
        ku.KNOWLEDGE_BRAIN.write_text(
            "# Brain\n\n## Knowledge Update Log\n", encoding="utf-8"
        )
        from tools.knowledge_updater import KnowledgeUpdater
        self.updater = KnowledgeUpdater()

    def test_deduplication(self):
        self.updater._mark_seen("https://arxiv.org/abs/1234.56789", "arxiv")
        self.assertTrue(self.updater._is_seen("https://arxiv.org/abs/1234.56789"))
        self.assertFalse(self.updater._is_seen("https://arxiv.org/abs/9999.99999"))

    def test_score_high_for_relevant_recent_paper(self):
        from datetime import datetime, timedelta
        recent = (datetime.now() - timedelta(days=10)).strftime("%Y-%m-%d")
        entry = {
            "title": "LLM-based AI IDE code review automation MCP",
            "abstract": "This paper presents an IDE with AI code generation and MCP integration",
            "published": recent,
        }
        score = self.updater._score(entry)
        self.assertGreater(score, 0.4)

    def test_score_low_for_unrelated_old_paper(self):
        entry = {
            "title": "Agricultural crop yield prediction using CNNs",
            "abstract": "We predict crop yields using convolutional neural networks on satellite imagery",
            "published": "2018-01-01",
        }
        score = self.updater._score(entry)
        self.assertLess(score, 0.4)

    def test_append_to_brain_creates_entry(self):
        entries = [{
            "title": "Test Paper",
            "authors": "Author A",
            "year": "2025",
            "venue": "ArXiv cs.SE",
            "url": "https://arxiv.org/abs/test.001",
            "abstract": "This is a test abstract about AI IDE tools.",
        }]
        self.updater._append_to_brain(entries)
        content = (self.tmp_dir / "brain.md").read_text(encoding="utf-8")
        self.assertIn("Test Paper", content)
        self.assertIn("https://arxiv.org/abs/test.001", content)

    def test_append_to_brain_table_format(self):
        entries = [{
            "title": "Paper Two",
            "authors": "Author B",
            "year": "2025",
            "venue": "ArXiv cs.PL",
            "url": "https://arxiv.org/abs/test.002",
            "abstract": "Another test abstract.",
        }]
        self.updater._append_to_brain(entries)
        content = (self.tmp_dir / "brain.md").read_text(encoding="utf-8")
        self.assertIn("|", content)
        self.assertIn("Title", content)

    def test_get_stats(self):
        self.updater._mark_seen("https://example.com/1", "test")
        stats = self.updater.get_stats()
        self.assertEqual(stats["total_seen"], 1)
        self.assertIn("test", stats["by_source"])


# ── HFModelManager Tests ────────────────────────────────────────────────────

class TestHFModelManager(unittest.TestCase):
    def test_model_registry_structure(self):
        from tools.hf_model_manager import MODEL_REGISTRY
        self.assertIn("code_summarization", MODEL_REGISTRY)
        self.assertIn("code_similarity", MODEL_REGISTRY)
        self.assertIn("semantic_search", MODEL_REGISTRY)
        for name, spec in MODEL_REGISTRY.items():
            self.assertIn("model_id", spec)
            self.assertIn("task", spec)
            self.assertIn("description", spec)

    def test_get_available_models(self):
        from tools.hf_model_manager import HFModelManager
        mgr = HFModelManager(models_dir=Path(tempfile.mkdtemp()))
        available = mgr.get_available_models()
        self.assertEqual(len(available), 3)
        for name, info in available.items():
            self.assertFalse(info["loaded"])

    def test_unknown_task_raises(self):
        from tools.hf_model_manager import HFModelManager
        mgr = HFModelManager(models_dir=Path(tempfile.mkdtemp()))
        with self.assertRaises(ValueError):
            mgr.run("nonexistent_task")

    def test_is_loaded_false_initially(self):
        from tools.hf_model_manager import HFModelManager
        mgr = HFModelManager(models_dir=Path(tempfile.mkdtemp()))
        self.assertFalse(mgr.is_loaded("code_summarization"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
