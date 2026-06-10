"""
Unified LLM client — provider chain: Claude -> OpenAI -> Ollama.
Supports streaming, retry with exponential backoff, and token budget management.
"""

import asyncio
import json
import logging
import os
from typing import Any, AsyncGenerator

logger = logging.getLogger("ai-ide-builder.llm_client")

PROVIDER_PRIORITY = ["claude", "openai", "ollama"]

PROVIDER_MODELS = {
    "claude": os.getenv("CLAUDE_MODEL", "claude-opus-4-8"),
    "openai": os.getenv("OPENAI_MODEL", "gpt-4o"),
    "ollama": os.getenv("OLLAMA_MODEL", "codellama"),
}

MAX_RETRIES = 3
RETRY_DELAY = 1.5
DEFAULT_MAX_TOKENS = 4096
TOKEN_BUDGET_CHARS = 24000  # ~6k tokens at 4 chars/token


class LLMClient:
    """
    Async LLM client with provider fallback, streaming, retry, and token budget.
    """

    def __init__(
        self,
        provider_priority: list[str] | None = None,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        token_budget_chars: int = TOKEN_BUDGET_CHARS,
    ):
        self.provider_priority = provider_priority or PROVIDER_PRIORITY
        self.max_tokens = max_tokens
        self.token_budget_chars = token_budget_chars

    def truncate_prompt(self, prompt: str) -> str:
        if len(prompt) <= self.token_budget_chars:
            return prompt
        return prompt[:self.token_budget_chars] + "\n... [truncated to fit token budget]"

    async def complete(self, prompt: str, system: str = "") -> str:
        prompt = self.truncate_prompt(prompt)
        for provider in self.provider_priority:
            try:
                return await self._complete_with(provider, prompt, system)
            except Exception as exc:
                logger.warning("Provider %s failed: %s — trying next", provider, exc)
        return "[LLM unavailable — all providers failed]"

    async def stream(self, prompt: str, system: str = "") -> AsyncGenerator[str, None]:
        prompt = self.truncate_prompt(prompt)
        for provider in self.provider_priority:
            try:
                async for token in self._stream_with(provider, prompt, system):
                    yield token
                return
            except Exception as exc:
                logger.warning("Streaming provider %s failed: %s — trying next", provider, exc)
        yield "[LLM streaming unavailable]"

    # ── Per-provider dispatch ────────────────────────────────────────────────

    async def _complete_with(self, provider: str, prompt: str, system: str) -> str:
        for attempt in range(MAX_RETRIES):
            try:
                if provider == "claude":
                    return await self._claude_complete(prompt, system)
                elif provider == "openai":
                    return await self._openai_complete(prompt, system)
                elif provider == "ollama":
                    return await self._ollama_complete(prompt, system)
                else:
                    raise ValueError(f"Unknown provider: {provider}")
            except Exception as exc:
                if attempt < MAX_RETRIES - 1:
                    delay = RETRY_DELAY * (2 ** attempt)
                    logger.debug("Retry %d/%d for %s in %.1fs: %s",
                                 attempt + 1, MAX_RETRIES, provider, delay, exc)
                    await asyncio.sleep(delay)
                else:
                    raise

    async def _stream_with(self, provider: str, prompt: str, system: str) -> AsyncGenerator[str, None]:
        if provider == "claude":
            async for token in self._claude_stream(prompt, system):
                yield token
        elif provider == "openai":
            async for token in self._openai_stream(prompt, system):
                yield token
        elif provider == "ollama":
            async for token in self._ollama_stream(prompt, system):
                yield token

    # ── Claude ──────────────────────────────────────────────────────────────

    async def _claude_complete(self, prompt: str, system: str) -> str:
        import anthropic
        client = anthropic.AsyncAnthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
        kwargs: dict[str, Any] = {
            "model": PROVIDER_MODELS["claude"],
            "max_tokens": self.max_tokens,
            "messages": [{"role": "user", "content": prompt}],
        }
        if system:
            kwargs["system"] = system
        response = await client.messages.create(**kwargs)
        return response.content[0].text

    async def _claude_stream(self, prompt: str, system: str) -> AsyncGenerator[str, None]:
        import anthropic
        client = anthropic.AsyncAnthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
        kwargs: dict[str, Any] = {
            "model": PROVIDER_MODELS["claude"],
            "max_tokens": self.max_tokens,
            "messages": [{"role": "user", "content": prompt}],
        }
        if system:
            kwargs["system"] = system
        async with client.messages.stream(**kwargs) as stream:
            async for text in stream.text_stream:
                yield text

    # ── OpenAI ──────────────────────────────────────────────────────────────

    async def _openai_complete(self, prompt: str, system: str) -> str:
        from openai import AsyncOpenAI
        client = AsyncOpenAI(api_key=os.environ["OPENAI_API_KEY"])
        messages: list[dict[str, str]] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        response = await client.chat.completions.create(
            model=PROVIDER_MODELS["openai"],
            messages=messages,
            max_tokens=self.max_tokens,
        )
        return response.choices[0].message.content

    async def _openai_stream(self, prompt: str, system: str) -> AsyncGenerator[str, None]:
        from openai import AsyncOpenAI
        client = AsyncOpenAI(api_key=os.environ["OPENAI_API_KEY"])
        messages: list[dict[str, str]] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        stream = await client.chat.completions.create(
            model=PROVIDER_MODELS["openai"],
            messages=messages,
            max_tokens=self.max_tokens,
            stream=True,
        )
        async for chunk in stream:
            delta = chunk.choices[0].delta.content
            if delta:
                yield delta

    # ── Ollama (local) ─────────────────────────────────────────────────────

    async def _ollama_complete(self, prompt: str, system: str) -> str:
        import aiohttp
        base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
        payload = {
            "model": PROVIDER_MODELS["ollama"],
            "prompt": f"{system}\n\n{prompt}" if system else prompt,
            "stream": False,
        }
        async with aiohttp.ClientSession() as session:
            async with session.post(
                f"{base_url}/api/generate", json=payload,
                timeout=aiohttp.ClientTimeout(total=120),
            ) as resp:
                data = await resp.json()
                return data.get("response", "")

    async def _ollama_stream(self, prompt: str, system: str) -> AsyncGenerator[str, None]:
        import aiohttp
        base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
        payload = {
            "model": PROVIDER_MODELS["ollama"],
            "prompt": f"{system}\n\n{prompt}" if system else prompt,
            "stream": True,
        }
        async with aiohttp.ClientSession() as session:
            async with session.post(
                f"{base_url}/api/generate", json=payload,
                timeout=aiohttp.ClientTimeout(total=120),
            ) as resp:
                async for line in resp.content:
                    if line.strip():
                        data = json.loads(line)
                        token = data.get("response", "")
                        if token:
                            yield token
                        if data.get("done"):
                            break
