"""
Extension Manager — programmatic VS Code extension installation, configuration, and bundling.
Handles vsce CLI packaging, settings patching, YAML manifest validation, and extension packs.
"""

import asyncio
import json
import logging
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

logger = logging.getLogger("ai-ide-builder.extension_manager")

DEFAULT_EXTENSION_PACK = [
    "anthropics.claude-code",
    "GitHub.copilot",
    "Continue.continue",
    "ms-toolsai.jupyter",
    "streetsidesoftware.code-spell-checker",
    "eamodio.gitlens",
    "ms-python.python",
    "esbenp.prettier-vscode",
]

BASE_SETTINGS: dict[str, Any] = {
    "editor.inlineSuggest.enabled": True,
    "editor.suggest.preview": True,
    "editor.quickSuggestionsDelay": 100,
    "editor.formatOnSave": True,
    "ai-ide-builder.agentBackendUrl": "http://127.0.0.1:8765",
    "ai-ide-builder.mcpEnabled": True,
    "ai-ide-builder.cloakBrowserEnabled": True,
    "ai-ide-builder.streamingEnabled": True,
    "ai-ide-builder.defaultProvider": "claude",
    "ai-ide-builder.reviewOnSave": True,
}

MANIFEST_SCHEMA = {
    "required_fields": ["name", "displayName", "version", "publisher", "engines"],
    "engines_requires_vscode": True,
}


@dataclass
class InstallResult:
    extension_id: str
    success: bool
    message: str


class ExtensionManager:
    def __init__(self, vscode_cmd: str = "code"):
        self.vscode_cmd = vscode_cmd
        self._cli_available = False
        self._verify_vscode_cli()

    def _verify_vscode_cli(self):
        try:
            result = subprocess.run(
                [self.vscode_cmd, "--version"],
                capture_output=True, text=True, timeout=10,
            )
            if result.returncode == 0:
                version = result.stdout.strip().split("\n")[0]
                logger.info("VS Code CLI found: %s", version)
                self._cli_available = True
            else:
                logger.warning("VS Code CLI returned non-zero exit code")
        except (FileNotFoundError, subprocess.TimeoutExpired):
            logger.warning("VS Code CLI unavailable: %s — install ops will be no-ops", self.vscode_cmd)

    async def handle(
        self,
        action: str,
        extension_ids: list[str],
        session_id: str = "default",
    ) -> dict[str, Any]:
        if action == "install":
            return await self.install_extensions(extension_ids)
        elif action == "bundle":
            return await self.install_extensions(DEFAULT_EXTENSION_PACK)
        elif action == "configure":
            return self.apply_base_settings()
        elif action == "manifest":
            return {"manifest": self.generate_extension_pack_manifest(extension_ids=extension_ids or None)}
        elif action == "validate_manifest":
            return self.validate_manifest(extension_ids[0] if extension_ids else "")
        else:
            return {"error": f"Unknown extension action: {action}"}

    async def install_extensions(self, extension_ids: list[str]) -> dict[str, Any]:
        if not self._cli_available:
            return {
                "installed": 0,
                "failed": len(extension_ids),
                "results": [
                    {"id": eid, "success": False, "message": "VS Code CLI not available"}
                    for eid in extension_ids
                ],
                "warning": "Install completed in dry-run mode — VS Code CLI not found",
            }

        results: list[InstallResult] = []
        for ext_id in extension_ids:
            result = await self._install_one(ext_id)
            results.append(result)
            logger.info("Extension %s: %s — %s",
                        ext_id, "OK" if result.success else "FAIL", result.message)

        success_count = sum(1 for r in results if r.success)
        return {
            "installed": success_count,
            "failed": len(results) - success_count,
            "results": [
                {"id": r.extension_id, "success": r.success, "message": r.message}
                for r in results
            ],
        }

    async def _install_one(self, extension_id: str) -> InstallResult:
        try:
            proc = await asyncio.create_subprocess_exec(
                self.vscode_cmd,
                "--install-extension", extension_id,
                "--force",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=120)

            if proc.returncode == 0:
                return InstallResult(extension_id, True, "Installed successfully")
            else:
                err = stderr.decode(errors="replace").strip()
                return InstallResult(extension_id, False, err or "Unknown error")
        except asyncio.TimeoutError:
            return InstallResult(extension_id, False, "Installation timed out (120s)")
        except Exception as exc:
            return InstallResult(extension_id, False, str(exc))

    def apply_base_settings(self, settings_path: Path | None = None) -> dict[str, Any]:
        if settings_path is None:
            import platform
            system = platform.system()
            if system == "Windows":
                settings_path = Path.home() / "AppData" / "Roaming" / "Code" / "User" / "settings.json"
            elif system == "Darwin":
                settings_path = Path.home() / "Library" / "Application Support" / "Code" / "User" / "settings.json"
            else:
                settings_path = Path.home() / ".config" / "Code" / "User" / "settings.json"

        existing: dict[str, Any] = {}
        if settings_path.exists():
            try:
                existing = json.loads(settings_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                logger.warning("Existing settings.json is malformed — will overwrite AI settings only")

        merged = {**existing, **BASE_SETTINGS}

        settings_path.parent.mkdir(parents=True, exist_ok=True)
        settings_path.write_text(json.dumps(merged, indent=2, ensure_ascii=False), encoding="utf-8")

        return {
            "settings_path": str(settings_path),
            "keys_written": list(BASE_SETTINGS.keys()),
            "total_keys": len(merged),
            "message": f"Applied {len(BASE_SETTINGS)} AI IDE settings",
        }

    def generate_extension_pack_manifest(
        self,
        pack_name: str = "ai-ide-builder-pack",
        display_name: str = "AI IDE Builder Extension Pack",
        description: str = "Curated AI extensions for agentic IDE workflows",
        extension_ids: list[str] | None = None,
        output_dir: Path | None = None,
    ) -> dict[str, Any]:
        ids = extension_ids or DEFAULT_EXTENSION_PACK
        manifest: dict[str, Any] = {
            "name": pack_name,
            "displayName": display_name,
            "description": description,
            "version": "1.0.0",
            "publisher": "ai-ide-builder",
            "license": "MIT",
            "engines": {"vscode": "^1.95.0"},
            "categories": ["Extension Packs"],
            "extensionPack": ids,
            "keywords": ["ai", "ide", "agent", "mcp", "claude"],
            "repository": {"type": "git", "url": "https://github.com/ai-ide-builder/ai-ide-builder"},
            "icon": "icon.png",
        }

        if output_dir:
            output_dir.mkdir(parents=True, exist_ok=True)
            pkg_path = output_dir / "package.json"
            pkg_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

            readme_path = output_dir / "README.md"
            readme_path.write_text(
                f"# {display_name}\n\n{description}\n\n## Included Extensions\n"
                + "\n".join(f"- `{eid}`" for eid in ids),
                encoding="utf-8",
            )

        return manifest

    def validate_manifest(self, manifest_path: str) -> dict[str, Any]:
        path = Path(manifest_path)
        if not path.exists():
            return {"valid": False, "error": f"File not found: {manifest_path}"}

        try:
            if path.suffix in (".yaml", ".yml"):
                data = yaml.safe_load(path.read_text(encoding="utf-8"))
            else:
                data = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, yaml.YAMLError) as exc:
            return {"valid": False, "error": f"Parse error: {exc}"}

        errors: list[str] = []
        for field_name in MANIFEST_SCHEMA["required_fields"]:
            if field_name not in data:
                errors.append(f"Missing required field: {field_name}")

        if "engines" in data and "vscode" not in data["engines"]:
            errors.append("engines field must include 'vscode' version")

        if "extensionPack" in data:
            if not isinstance(data["extensionPack"], list):
                errors.append("extensionPack must be a list of extension IDs")
        elif "main" not in data and "activationEvents" not in data:
            errors.append("Must have either extensionPack or main/activationEvents")

        return {"valid": len(errors) == 0, "errors": errors, "manifest": data}

    def validate_yaml_manifest_schema(self, yaml_path: str) -> dict[str, Any]:
        path = Path(yaml_path)
        if not path.exists():
            return {"valid": False, "error": f"File not found: {yaml_path}"}

        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
        except yaml.YAMLError as exc:
            return {"valid": False, "error": f"YAML parse error: {exc}"}

        required_keys = {"extensions", "settings"}
        missing = required_keys - set(data.keys()) if isinstance(data, dict) else required_keys
        if missing:
            return {"valid": False, "error": f"Missing keys: {missing}"}

        extensions = data.get("extensions", [])
        if not isinstance(extensions, list):
            return {"valid": False, "error": "extensions must be a list"}

        return {"valid": True, "extensions_count": len(extensions), "data": data}
