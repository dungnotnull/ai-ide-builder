"""
Benchmark instrumentation for ai-ide-builder.
Measures latency, throughput, and memory across all agent operations.
Results can be logged or exported as JSON for analysis.
"""

import asyncio
import json
import logging
import statistics
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable

logger = logging.getLogger("ai-ide-builder.benchmark")

BENCHMARK_DIR = Path(__file__).parent.parent / "benchmarks"
BENCHMARK_DIR.mkdir(exist_ok=True)


@dataclass
class BenchmarkRun:
    name: str
    timestamp: str
    iterations: int
    latencies_ms: list[float] = field(default_factory=list)
    errors: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def mean_ms(self) -> float:
        return statistics.mean(self.latencies_ms) if self.latencies_ms else 0.0

    @property
    def p50_ms(self) -> float:
        return statistics.median(self.latencies_ms) if self.latencies_ms else 0.0

    @property
    def p95_ms(self) -> float:
        if not self.latencies_ms:
            return 0.0
        sorted_lats = sorted(self.latencies_ms)
        idx = int(len(sorted_lats) * 0.95)
        return sorted_lats[min(idx, len(sorted_lats) - 1)]

    @property
    def p99_ms(self) -> float:
        if not self.latencies_ms:
            return 0.0
        sorted_lats = sorted(self.latencies_ms)
        idx = int(len(sorted_lats) * 0.99)
        return sorted_lats[min(idx, len(sorted_lats) - 1)]

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["mean_ms"] = self.mean_ms
        d["p50_ms"] = self.p50_ms
        d["p95_ms"] = self.p95_ms
        d["p99_ms"] = self.p99_ms
        return d


class BenchmarkRunner:
    """
    Runs benchmarks against agent operations and validates against targets.
    Targets from config/agent_config.yaml:
      - MCP tool call latency < 200ms
      - Code review inline response < 3000ms
      - CloakBrowser page extraction < 5000ms
    """

    TARGETS = {
        "mcp_tool_call_ms": 200,
        "code_review_ms": 3000,
        "browser_extract_ms": 5000,
    }

    def __init__(self, base_url: str = "http://127.0.0.1:8765"):
        self.base_url = base_url
        self.results: list[BenchmarkRun] = []

    async def run_http_benchmark(
        self,
        name: str,
        method: str,
        path: str,
        payload: dict[str, Any] | None = None,
        iterations: int = 10,
        target_ms: float | None = None,
    ) -> BenchmarkRun:
        import aiohttp

        run = BenchmarkRun(
            name=name,
            timestamp=time.strftime("%Y-%m-%dT%H:%M:%S"),
            iterations=iterations,
        )

        if target_ms:
            run.metadata["target_ms"] = target_ms

        async with aiohttp.ClientSession() as session:
            for _ in range(iterations):
                start = time.perf_counter()
                try:
                    if method == "GET":
                        async with session.get(f"{self.base_url}{path}", timeout=aiohttp.ClientTimeout(total=30)) as resp:
                            await resp.json()
                    else:
                        async with session.post(
                            f"{self.base_url}{path}",
                            json=payload,
                            timeout=aiohttp.ClientTimeout(total=30),
                        ) as resp:
                            await resp.json()
                except Exception as exc:
                    run.errors += 1
                    logger.warning("Benchmark %s error: %s", name, exc)
                elapsed_ms = (time.perf_counter() - start) * 1000
                run.latencies_ms.append(elapsed_ms)

        self.results.append(run)

        if target_ms and run.p95_ms > target_ms:
            logger.warning(
                "BENCHMARK FAIL: %s p95=%.1fms > target=%.1fms",
                name, run.p95_ms, target_ms,
            )
        else:
            logger.info(
                "BENCHMARK PASS: %s p95=%.1fms mean=%.1fms",
                name, run.p95_ms, run.mean_ms,
            )

        return run

    async def run_all(self) -> list[BenchmarkRun]:
        results: list[BenchmarkRun] = []

        results.append(await self.run_http_benchmark(
            name="health_check",
            method="GET", path="/health",
            iterations=20, target_ms=50,
        ))

        results.append(await self.run_http_benchmark(
            name="mcp_tool_call_list_tools",
            method="POST", path="/mcp/tool",
            payload={
                "session_id": "bench",
                "tool_name": "list_tools",
                "params": {},
                "require_approval": False,
            },
            iterations=20, target_ms=self.TARGETS["mcp_tool_call_ms"],
        ))

        results.append(await self.run_http_benchmark(
            name="code_review_python",
            method="POST", path="/analyze",
            payload={
                "session_id": "bench",
                "file_path": "bench.py",
                "language": "python",
                "code": "def add(a, b):\n    return a + b\n",
                "action": "review",
            },
            iterations=5, target_ms=self.TARGETS["code_review_ms"],
        ))

        return results

    def export_results(self, output_path: Path | None = None) -> str:
        path = output_path or BENCHMARK_DIR / f"bench_{time.strftime('%Y%m%d_%H%M%S')}.json"
        data = {
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "targets": self.TARGETS,
            "results": [r.to_dict() for r in self.results],
        }
        path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        logger.info("Benchmark results exported to %s", path)
        return str(path)

    def validate_targets(self) -> dict[str, bool]:
        report: dict[str, bool] = {}
        for run in self.results:
            target = run.metadata.get("target_ms")
            if target:
                passed = run.p95_ms <= target
                report[run.name] = passed
        return report


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)

    async def main():
        runner = BenchmarkRunner()
        results = await runner.run_all()
        for r in results:
            print(f"{r.name}: p50={r.p50_ms:.1f}ms p95={r.p95_ms:.1f}ms errors={r.errors}")
        report = runner.validate_targets()
        for name, passed in report.items():
            status = "PASS" if passed else "FAIL"
            print(f"  [{status}] {name}")
        runner.export_results()

    asyncio.run(main())
