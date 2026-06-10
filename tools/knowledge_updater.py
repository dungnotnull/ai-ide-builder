"""
Research Paper Crawler for ai-ide-builder.
Sources: ArXiv cs.SE/cs.PL/cs.HC, Semantic Scholar, web sources (MCP changelog, VS Code blog, HF Papers).
Output: appends structured entries to SECOND-KNOWLEDGE-BRAIN.md.
Supports crawl4ai for rich web extraction when available.
"""

import hashlib
import json
import logging
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

logger = logging.getLogger("ai-ide-builder.knowledge_updater")

REPO_ROOT = Path(__file__).parent.parent
KNOWLEDGE_BRAIN = REPO_ROOT / "SECOND-KNOWLEDGE-BRAIN.md"
HASH_DB = REPO_ROOT / "knowledge_hashes.db"

ARXIV_CATEGORIES = ["cs.SE", "cs.PL", "cs.HC"]
ARXIV_KEYWORDS = [
    "IDE", "code review", "LLM coding", "MCP", "code generation",
    "static analysis", "developer tools", "AI programming", "agentic coding",
    "language server", "code completion", "VS Code", "code summarization",
    "program repair", "automated testing", "developer experience",
]

SEMANTIC_SCHOLAR_QUERIES = [
    "AI-native IDE development",
    "LLM code review automation",
    "model context protocol MCP",
    "VS Code extension AI agent",
    "inline code suggestion LLM",
    "automated code refactoring AI",
]

WEB_SOURCES = [
    {
        "name": "MCP Spec Changelog",
        "url": "https://modelcontextprotocol.io/changelog",
        "keywords": ["MCP", "model context protocol", "tool", "server"],
    },
    {
        "name": "VS Code Blog",
        "url": "https://code.visualstudio.com/blogs",
        "keywords": ["VS Code", "extension API", "editor", "update"],
    },
    {
        "name": "HuggingFace Papers",
        "url": "https://huggingface.co/papers",
        "keywords": ["code", "LLM", "transformer", "model"],
    },
]

MAX_RESULTS_PER_RUN = 10
MIN_RELEVANCE_SCORE = 0.4


class KnowledgeUpdater:
    """
    Multi-source research paper and web content crawler.
    Pipeline: fetch -> score -> deduplicate -> append to knowledge brain.
    """

    def __init__(self):
        self._init_hash_db()

    def _init_hash_db(self):
        with sqlite3.connect(HASH_DB) as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS seen (hash TEXT PRIMARY KEY, added_at TEXT, source TEXT)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_seen_hash ON seen(hash)"
            )

    def _is_seen(self, identifier: str) -> bool:
        h = hashlib.sha256(identifier.encode()).hexdigest()
        with sqlite3.connect(HASH_DB) as conn:
            return conn.execute("SELECT 1 FROM seen WHERE hash=?", (h,)).fetchone() is not None

    def _mark_seen(self, identifier: str, source: str = ""):
        h = hashlib.sha256(identifier.encode()).hexdigest()
        with sqlite3.connect(HASH_DB) as conn:
            conn.execute(
                "INSERT OR IGNORE INTO seen (hash, added_at, source) VALUES (?,?,?)",
                (h, datetime.now(timezone.utc).isoformat(), source),
            )

    # ── Fetchers ────────────────────────────────────────────────────────────

    def _fetch_arxiv(self, category: str, max_results: int = 25) -> list[dict]:
        url = (
            f"http://export.arxiv.org/api/query"
            f"?search_query=cat:{category}&sortBy=submittedDate&sortOrder=descending"
            f"&max_results={max_results}"
        )
        try:
            resp = requests.get(url, timeout=30)
            resp.raise_for_status()
        except requests.RequestException as exc:
            logger.warning("ArXiv fetch failed for %s: %s", category, exc)
            return []

        entries = []
        for entry_xml in re.findall(r"<entry>(.*?)</entry>", resp.text, re.DOTALL):
            def _tag(tag: str) -> str:
                m = re.search(rf"<{tag}[^>]*>(.*?)</{tag}>", entry_xml, re.DOTALL)
                return m.group(1).strip() if m else ""

            title = re.sub(r"\s+", " ", _tag("title"))
            abstract = re.sub(r"\s+", " ", _tag("summary"))[:400]
            authors_raw = re.findall(r"<name>(.*?)</name>", entry_xml)
            authors = ", ".join(authors_raw[:3]) + (" et al." if len(authors_raw) > 3 else "")
            arxiv_id = _tag("id").split("/abs/")[-1].strip()
            published = _tag("published")[:10]
            link = f"https://arxiv.org/abs/{arxiv_id}"

            entries.append({
                "title": title,
                "authors": authors,
                "year": published[:4],
                "venue": f"ArXiv {category}",
                "url": link,
                "abstract": abstract,
                "published": published,
                "source": "arxiv",
            })

        return entries

    def _fetch_semantic_scholar(self, query: str, limit: int = 10) -> list[dict]:
        url = "https://api.semanticscholar.org/graph/v1/paper/search"
        params = {
            "query": query,
            "limit": limit,
            "fields": "title,authors,year,venue,externalIds,abstract",
        }
        try:
            resp = requests.get(url, params=params, timeout=30)
            resp.raise_for_status()
            data = resp.json()
        except Exception as exc:
            logger.warning("Semantic Scholar fetch failed: %s", exc)
            return []

        entries = []
        for paper in data.get("data", []):
            authors = ", ".join(
                a.get("name", "") for a in paper.get("authors", [])[:3]
            )
            doi = paper.get("externalIds", {}).get("DOI", "")
            arxiv_id = paper.get("externalIds", {}).get("ArXiv", "")
            url_link = (
                f"https://doi.org/{doi}" if doi
                else f"https://arxiv.org/abs/{arxiv_id}" if arxiv_id
                else f"https://www.semanticscholar.org/paper/{paper.get('paperId', '')}"
            )
            entries.append({
                "title": paper.get("title", ""),
                "authors": authors,
                "year": str(paper.get("year", "")),
                "venue": paper.get("venue", "Semantic Scholar"),
                "url": url_link,
                "abstract": (paper.get("abstract") or "")[:400],
                "published": f"{paper.get('year', '')}-01-01",
                "source": "semantic_scholar",
            })

        return entries

    def _fetch_web_sources(self) -> list[dict]:
        entries: list[dict] = []
        try:
            from crawl4ai import AsyncWebCrawler
            crawl4ai_available = True
        except ImportError:
            crawl4ai_available = False

        for source in WEB_SOURCES:
            try:
                if crawl4ai_available:
                    entries.extend(self._fetch_with_crawl4ai(source))
                else:
                    entries.extend(self._fetch_with_requests(source))
            except Exception as exc:
                logger.warning("Web source %s failed: %s", source["name"], exc)

        return entries

    def _fetch_with_requests(self, source: dict) -> list[dict]:
        try:
            resp = requests.get(source["url"], timeout=20, headers={
                "User-Agent": "ai-ide-builder/knowledge-updater (research)"
            })
            resp.raise_for_status()
        except requests.RequestException as exc:
            logger.warning("HTTP fetch failed for %s: %s", source["name"], exc)
            return []

        text = resp.text
        titles = re.findall(r"<(?:h[1-3]|title)[^>]*>(.*?)</(?:h[1-3]|title)>", text, re.DOTALL)
        links = re.findall(r'href="([^"]*)"', text)

        entries: list[dict] = []
        for title_raw in titles[:10]:
            title = re.sub(r"<[^>]+>", "", title_raw).strip()
            if not title or len(title) < 10:
                continue
            entries.append({
                "title": title,
                "authors": source["name"],
                "year": str(datetime.now().year),
                "venue": source["name"],
                "url": source["url"],
                "abstract": title[:400],
                "published": datetime.now().strftime("%Y-%m-%d"),
                "source": "web",
            })
        return entries

    def _fetch_with_crawl4ai(self, source: dict) -> list[dict]:
        try:
            import asyncio
            from crawl4ai import AsyncWebCrawler

            async def _crawl():
                async with AsyncWebCrawler() as crawler:
                    result = await crawler.arun(url=source["url"])
                    return result

            result = asyncio.run(_crawl())
            if not result or not result.get("markdown"):
                return []

            content = result["markdown"][:2000]
            lines = [l.strip() for l in content.split("\n") if l.strip() and len(l.strip()) > 15]

            return [
                {
                    "title": line[:120],
                    "authors": source["name"],
                    "year": str(datetime.now().year),
                    "venue": source["name"],
                    "url": source["url"],
                    "abstract": line[:400],
                    "published": datetime.now().strftime("%Y-%m-%d"),
                    "source": "web",
                }
                for line in lines[:5]
            ]
        except Exception as exc:
            logger.warning("crawl4ai fetch failed for %s: %s", source["name"], exc)
            return []

    # ── Scoring ─────────────────────────────────────────────────────────────

    def _score(self, entry: dict) -> float:
        text = f"{entry['title']} {entry.get('abstract', '')}".lower()
        keyword_hits = sum(1 for kw in ARXIV_KEYWORDS if kw.lower() in text)
        keyword_score = min(keyword_hits / max(len(ARXIV_KEYWORDS) * 0.3, 1), 1.0)

        try:
            pub_date = datetime.strptime(entry["published"][:10], "%Y-%m-%d")
            days_old = (datetime.now() - pub_date).days
            recency_score = max(0.0, 1.0 - days_old / 365)
        except Exception:
            recency_score = 0.3

        return round(keyword_score * 0.6 + recency_score * 0.4, 3)

    # ── Main pipeline ───────────────────────────────────────────────────────

    def run(self) -> int:
        logger.info("Knowledge updater starting...")
        all_entries: list[dict] = []

        for cat in ARXIV_CATEGORIES:
            entries = self._fetch_arxiv(cat, max_results=25)
            all_entries.extend(entries)
            logger.info("ArXiv %s: fetched %d entries", cat, len(entries))

        for query in SEMANTIC_SCHOLAR_QUERIES:
            entries = self._fetch_semantic_scholar(query, limit=10)
            all_entries.extend(entries)

        web_entries = self._fetch_web_sources()
        all_entries.extend(web_entries)
        logger.info("Web sources: fetched %d entries", len(web_entries))

        scored = [
            (self._score(e), e)
            for e in all_entries
            if e["title"] and not self._is_seen(e["url"])
        ]
        scored.sort(key=lambda x: x[0], reverse=True)
        top_entries = [e for score, e in scored if score >= MIN_RELEVANCE_SCORE][:MAX_RESULTS_PER_RUN]

        if not top_entries:
            logger.info("No new entries above relevance threshold")
            return 0

        self._append_to_brain(top_entries)

        for entry in top_entries:
            self._mark_seen(entry["url"], entry.get("source", ""))

        logger.info("Added %d new entries to SECOND-KNOWLEDGE-BRAIN.md", len(top_entries))
        return len(top_entries)

    def _append_to_brain(self, entries: list[dict]):
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        lines = [f"\n### {today} — Automated Crawl ({len(entries)} new entries)\n"]
        lines.append("| Title | Authors | Year | Venue | URL | Key Finding | Relevance |")
        lines.append("|-------|---------|------|-------|-----|-------------|-----------|")

        for e in entries:
            key_finding = e.get("abstract", "")[:200].replace("|", "/").replace("\n", " ")
            title = e["title"][:80].replace("|", "/")
            authors = e.get("authors", "")[:40].replace("|", "/")
            venue = e.get("venue", "")[:30]
            lines.append(
                f"| {title} | {authors} | {e.get('year', '')} "
                f"| {venue} | {e['url']} | {key_finding}... | IDE/AI tools |"
            )

        brain_text = KNOWLEDGE_BRAIN.read_text(encoding="utf-8") if KNOWLEDGE_BRAIN.exists() else ""

        insert_marker = "## Knowledge Update Log"
        if insert_marker in brain_text:
            idx = brain_text.index(insert_marker) + len(insert_marker)
            new_content = brain_text[:idx] + "\n" + "\n".join(lines) + "\n" + brain_text[idx:]
        else:
            new_content = brain_text + "\n" + "\n".join(lines) + "\n"

        KNOWLEDGE_BRAIN.write_text(new_content, encoding="utf-8")

    def get_stats(self) -> dict[str, Any]:
        with sqlite3.connect(HASH_DB) as conn:
            total = conn.execute("SELECT COUNT(*) FROM seen").fetchone()[0]
            sources = conn.execute(
                "SELECT source, COUNT(*) as cnt FROM seen GROUP BY source ORDER BY cnt DESC"
            ).fetchall()
        return {
            "total_seen": total,
            "by_source": {row[0] or "unknown": row[1] for row in sources},
            "brain_path": str(KNOWLEDGE_BRAIN),
            "brain_exists": KNOWLEDGE_BRAIN.exists(),
            "brain_size_bytes": KNOWLEDGE_BRAIN.stat().st_size if KNOWLEDGE_BRAIN.exists() else 0,
        }


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    updater = KnowledgeUpdater()
    n = updater.run()
    print(f"Knowledge updater complete: {n} new entries added")
    stats = updater.get_stats()
    print(f"Stats: {json.dumps(stats, indent=2)}")
