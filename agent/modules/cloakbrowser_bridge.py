"""
CloakBrowser Bridge — IPC between Python backend and CloakBrowser WebView2 panel.
Communicates via Chrome DevTools Protocol (CDP) WebSocket.
Falls back to headless Playwright when CloakBrowser is unavailable.
"""

import asyncio
import base64
import json
import logging
from typing import Any

logger = logging.getLogger("ai-ide-builder.cloakbrowser")

CDP_PORT = 9222
CDP_HTTP_URL = f"http://localhost:{CDP_PORT}"
NAVIGATE_TIMEOUT = 15.0


class CloakBrowserBridge:
    """
    Drives CloakBrowser via CDP WebSocket.
    Falls back to headless Playwright when CloakBrowser is unavailable.

    Actions:
      navigate  — load URL, wait for DOM ready
      extract   — extract text (full page or CSS selector), optionally summarize with LLM
      screenshot — capture viewport as base64 PNG
      interact  — click, type, or submit a form element
    """

    def __init__(self, memory):
        self.memory = memory
        self._ws = None
        self._session_id: str | None = None
        self._msg_id = 0
        self._available = False

    async def startup(self):
        try:
            import aiohttp
            async with aiohttp.ClientSession() as session:
                async with session.get(
                    f"{CDP_HTTP_URL}/json",
                    timeout=aiohttp.ClientTimeout(total=3.0),
                ) as resp:
                    targets = await resp.json(content_type=None)

            if not targets:
                logger.warning("CloakBrowser has no open targets")
                return

            ws_url = targets[0].get("webSocketDebuggerUrl")
            if not ws_url:
                logger.warning("CloakBrowser target missing webSocketDebuggerUrl")
                return

            import websockets
            self._ws = await asyncio.wait_for(websockets.connect(ws_url), timeout=3.0)
            self._session_id = targets[0].get("id")
            self._available = True
            logger.info("CloakBrowser connected: session=%s", self._session_id)
        except Exception as exc:
            logger.info("CloakBrowser not available (%s) — Playwright fallback", exc)
            self._available = False

    async def shutdown(self):
        if self._ws:
            try:
                await self._ws.close()
            except Exception:
                pass
        self._ws = None
        self._available = False

    async def execute(
        self,
        url: str,
        action: str,
        selector: str = "",
        session_id: str = "default",
        value: str = "",
    ) -> dict[str, Any]:
        if not url:
            return {"error": "URL is required"}

        if self._available:
            return await self._execute_cdp(url, action, selector, value)
        return await self._playwright_fallback(url, action, selector, value)

    # ── CDP operations ───────────────────────────────────────────────────────

    async def _execute_cdp(
        self, url: str, action: str, selector: str, value: str
    ) -> dict[str, Any]:
        try:
            if action == "navigate":
                return await self._cdp_navigate(url)
            elif action == "extract":
                return await self._cdp_extract(url, selector)
            elif action == "screenshot":
                return await self._cdp_screenshot(url)
            elif action == "interact":
                return await self._cdp_interact(url, selector, value)
            else:
                return {"error": f"Unknown browser action: {action}"}
        except Exception as exc:
            logger.exception("CDP operation failed, switching to Playwright")
            self._available = False
            return await self._playwright_fallback(url, action, selector, value)

    async def _send_cdp(self, method: str, params: dict | None = None) -> dict:
        if not self._ws:
            raise ConnectionError("CDP WebSocket not connected")
        self._msg_id += 1
        message = json.dumps({"id": self._msg_id, "method": method, "params": params or {}})
        await self._ws.send(message)
        while True:
            raw = await asyncio.wait_for(self._ws.recv(), timeout=NAVIGATE_TIMEOUT)
            data = json.loads(raw)
            if data.get("id") == self._msg_id:
                if "error" in data:
                    raise RuntimeError(f"CDP error: {data['error'].get('message', data['error'])}")
                return data.get("result", {})

    async def _cdp_navigate(self, url: str) -> dict[str, Any]:
        result = await self._send_cdp("Page.navigate", {"url": url})
        frame_id = result.get("frameId", "")
        await self._send_cdp("Page.domContentEventFired", {})
        return {"url": url, "frame_id": frame_id, "status": "navigated"}

    async def _cdp_extract(self, url: str, selector: str) -> dict[str, Any]:
        await self._cdp_navigate(url)
        if selector:
            js = f"document.querySelector({json.dumps(selector)})?.innerText || ''"
        else:
            js = "document.body?.innerText || ''"
        result = await self._send_cdp("Runtime.evaluate", {
            "expression": js, "returnByValue": True,
        })
        text = result.get("result", {}).get("value", "") or ""
        html_result = await self._send_cdp("Runtime.evaluate", {
            "expression": "document.title", "returnByValue": True,
        })
        title = html_result.get("result", {}).get("value", "") or ""
        return {
            "url": url, "selector": selector, "text": text,
            "title": title, "chars": len(text),
        }

    async def _cdp_screenshot(self, url: str) -> dict[str, Any]:
        await self._cdp_navigate(url)
        result = await self._send_cdp("Page.captureScreenshot", {"format": "png"})
        data = result.get("data", "")
        return {
            "url": url, "format": "png",
            "data_base64": data,
            "bytes": len(base64.b64decode(data)) if data else 0,
        }

    async def _cdp_interact(
        self, url: str, selector: str, value: str
    ) -> dict[str, Any]:
        await self._cdp_navigate(url)
        if not selector:
            return {"error": "Selector required for interact action"}

        click_js = f"document.querySelector({json.dumps(selector)})?.click(); 'clicked'"
        type_js = (
            f"const el = document.querySelector({json.dumps(selector)}); "
            f"if (el) {{ el.focus(); el.value = {json.dumps(value)}; "
            f"el.dispatchEvent(new Event('input', {{bubbles: true}})); 'typed' }} else 'not_found'"
        )

        if value:
            result = await self._send_cdp("Runtime.evaluate", {
                "expression": type_js, "returnByValue": True,
            })
        else:
            result = await self._send_cdp("Runtime.evaluate", {
                "expression": click_js, "returnByValue": True,
            })

        return {"url": url, "selector": selector, "action": "interact",
                "result": result.get("result", {}).get("value", "")}

    # ── Playwright fallback ──────────────────────────────────────────────────

    async def _playwright_fallback(
        self, url: str, action: str, selector: str, value: str
    ) -> dict[str, Any]:
        try:
            from playwright.async_api import async_playwright
        except ImportError:
            return {
                "error": "Neither CloakBrowser nor Playwright available. "
                         "Run: pip install playwright && playwright install chromium",
            }

        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True)
            page = await browser.new_page()
            await page.goto(url, wait_until="domcontentloaded", timeout=int(NAVIGATE_TIMEOUT * 1000))

            result: dict[str, Any] = {}

            if action == "navigate":
                result = {"url": url, "title": await page.title(), "status": "navigated"}

            elif action == "extract":
                if selector:
                    el = page.locator(selector).first
                    count = await el.count()
                    text = await el.inner_text() if count > 0 else ""
                else:
                    text = await page.inner_text("body")
                title = await page.title()
                result = {"url": url, "selector": selector, "text": text,
                          "title": title, "chars": len(text)}

            elif action == "screenshot":
                png_bytes = await page.screenshot(full_page=False)
                result = {
                    "url": url, "format": "png",
                    "data_base64": base64.b64encode(png_bytes).decode(),
                    "bytes": len(png_bytes),
                }

            elif action == "interact":
                if not selector:
                    result = {"error": "Selector required for interact action"}
                else:
                    el = page.locator(selector).first
                    if value:
                        await el.fill(value)
                        result = {"url": url, "selector": selector, "action": "typed", "value": value}
                    else:
                        await el.click()
                        result = {"url": url, "selector": selector, "action": "clicked"}
            else:
                result = {"error": f"Unknown action: {action}"}

            await browser.close()
            return result
