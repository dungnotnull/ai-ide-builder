"""
Configuration loader for ai-ide-builder.
Reads agent_config.yaml and merges with environment variables.
"""

import os
from pathlib import Path
from typing import Any

import yaml

CONFIG_PATH = Path(__file__).parent.parent / "config" / "agent_config.yaml"


def load_config(config_path: Path | None = None) -> dict[str, Any]:
    path = config_path or CONFIG_PATH
    if not path.exists():
        return _defaults()

    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}

    return _merge_env(data)


def _defaults() -> dict[str, Any]:
    return {
        "server": {"host": "127.0.0.1", "port": 8765, "reload": False},
        "llm": {
            "provider_priority": ["claude", "openai", "ollama"],
            "claude": {"model": "claude-opus-4-8", "max_tokens": 4096},
            "openai": {"model": "gpt-4o", "max_tokens": 2048},
            "ollama": {"base_url": "http://localhost:11434", "model": "codellama", "max_tokens": 2048},
        },
        "mcp": {"enabled": True, "approval_timeout_seconds": 60},
        "memory": {"max_history_per_session": 200},
        "logging": {"level": "INFO"},
    }


def _merge_env(data: dict[str, Any]) -> dict[str, Any]:
    if os.getenv("AGENT_HOST"):
        data.setdefault("server", {})["host"] = os.environ["AGENT_HOST"]
    if os.getenv("AGENT_PORT"):
        data.setdefault("server", {})["port"] = int(os.environ["AGENT_PORT"])
    if os.getenv("LOG_LEVEL"):
        data.setdefault("logging", {})["level"] = os.environ["LOG_LEVEL"]
    if os.getenv("OLLAMA_BASE_URL"):
        data.setdefault("llm", {}).setdefault("ollama", {})["base_url"] = os.environ["OLLAMA_BASE_URL"]
    return data


def get_server_config(config: dict[str, Any]) -> dict[str, Any]:
    return config.get("server", {})


def get_llm_config(config: dict[str, Any]) -> dict[str, Any]:
    return config.get("llm", {})


def get_mcp_config(config: dict[str, Any]) -> dict[str, Any]:
    return config.get("mcp", {})


_config_cache: dict[str, Any] | None = None


def get_config() -> dict[str, Any]:
    global _config_cache
    if _config_cache is None:
        _config_cache = load_config()
    return _config_cache
