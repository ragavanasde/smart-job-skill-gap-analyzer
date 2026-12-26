"""Bounded, provider-free HTTP performance acceptance for an approved target.

This harness is deliberately conservative: local mode accepts only loopback,
staging mode requires an explicit process-scoped approval marker, requests and
concurrency are bounded, and provider/production hosts are rejected. It emits
aggregate latency and error data only; response bodies and authorization
material are never printed.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
import json
import math
import os
from pathlib import Path
import statistics
import time
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlparse
from urllib.request import Request, urlopen


MAX_SCENARIOS = 32
MAX_REQUESTS = 2_000
MAX_CONCURRENCY = 16
MAX_BODY_BYTES = 64 * 1024
MAX_TIMEOUT_SECONDS = 10.0
BLOCKED_HOSTS = {"api.razorpay.com", "api.razorpay.in"}
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


@dataclass(frozen=True)
class Scenario:
    name: str
    method: str
    path: str
    body: bytes | None
    expected_statuses: frozenset[int]
    requires_auth: bool


@dataclass(frozen=True)
class Result:
    elapsed_ms: float
    status: int | None
    error: str | None


def _bounded_int(value: Any, *, name: str, minimum: int, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= maximum:
        raise ValueError(f"{name} must be an integer between {minimum} and {maximum}")
    return value


def load_scenarios(path: Path) -> tuple[Scenario, ...]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_SCENARIOS:
        raise ValueError("performance scenario file must contain 1-32 scenarios")
    scenarios: list[Scenario] = []
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError("performance scenarios must be objects")
        name = item.get("name")
        method = item.get("method", "GET")
        path_value = item.get("path")
        if not isinstance(name, str) or not 1 <= len(name) <= 80 or any(ch in name for ch in "\r\n"):
            raise ValueError("scenario name is invalid")
        if not isinstance(method, str) or method.upper() not in {"GET", "POST"}:
            raise ValueError("only GET and POST performance scenarios are allowed")
        if not isinstance(path_value, str) or not path_value.startswith("/") or "\r" in path_value or "\n" in path_value:
            raise ValueError("scenario path must be an absolute relative path")
        expected = item.get("expected_statuses", [200])
        if not isinstance(expected, list) or not 1 <= len(expected) <= 5:
            raise ValueError("expected_statuses must contain 1-5 values")
        statuses = frozenset(_bounded_int(code, name="HTTP status", minimum=100, maximum=599) for code in expected)
        raw_body = item.get("body")
        requires_auth = item.get("requires_auth", False)
        if not isinstance(requires_auth, bool):
            raise ValueError("requires_auth must be boolean")
        body: bytes | None = None
        if raw_body is not None:
            if not isinstance(raw_body, (dict, list, str, int, float, bool)):
                raise ValueError("scenario body must be JSON-compatible")
            body = json.dumps(raw_body, separators=(",", ":")).encode("utf-8")
            if len(body) > MAX_BODY_BYTES:
                raise ValueError("scenario body exceeds the bounded limit")
        scenarios.append(
            Scenario(
                name=name,
                method=method.upper(),
                path=path_value,
                body=body,
                expected_statuses=statuses,
                requires_auth=requires_auth,
            )
        )
    return tuple(scenarios)


def validate_target(base_url: str, *, target: str, staging_approval: str | None = None) -> str:
    parsed = urlparse(base_url)
    if parsed.scheme not in {"http", "https"} or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("performance target must be a credential-free HTTP(S) URL")
    host = (parsed.hostname or "").casefold()
    if not host or host in BLOCKED_HOSTS or "razorpay" in host:
        raise ValueError("Razorpay/provider hosts are forbidden")
    if target == "local" and host not in LOOPBACK_HOSTS:
        raise ValueError("local performance mode accepts loopback hosts only")
    if target == "staging":
        if parsed.scheme != "https" or not staging_approval or not staging_approval.strip():
            raise ValueError("staging mode requires HTTPS and an explicit process-scoped approval marker")
    elif target != "local":
        raise ValueError("target must be local or staging")
    return base_url.rstrip("/") + "/"


def _request_once(base_url: str, scenario: Scenario, *, timeout: float, authorization: str | None,
                  opener: Callable[..., Any] = urlopen) -> Result:
    headers = {"Accept": "application/json"}
    if scenario.body is not None:
        headers["Content-Type"] = "application/json"
    if scenario.requires_auth:
        if not authorization:
            return Result(0.0, None, "missing_authorization")
        headers["Authorization"] = authorization
    request = Request(urljoin(base_url, scenario.path), data=scenario.body, headers=headers, method=scenario.method)
    started = time.perf_counter()
    try:
        with opener(request, timeout=timeout) as response:
            response.read(1)
            status = int(response.status)
        error = None if status in scenario.expected_statuses else f"unexpected_http_{status}"
    except HTTPError as exc:
        status = int(exc.code)
        error = None if status in scenario.expected_statuses else f"unexpected_http_{status}"
    except (TimeoutError, URLError, OSError) as exc:
        status = None
        error = type(exc).__name__.casefold()
    elapsed = (time.perf_counter() - started) * 1000
    return Result(elapsed, status, error)


def _percentile(values: list[float], percentile: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, math.ceil((percentile / 100) * len(ordered)) - 1)
    return ordered[index]


def run(*, base_url: str, target: str, scenarios: tuple[Scenario, ...], requests: int,
        concurrency: int, timeout: float, authorization: str | None,
        opener: Callable[..., Any] = urlopen) -> int:
    if not scenarios:
        raise ValueError("at least one scenario is required")
    requests = _bounded_int(requests, name="requests", minimum=1, maximum=MAX_REQUESTS)
    concurrency = _bounded_int(concurrency, name="concurrency", minimum=1, maximum=MAX_CONCURRENCY)
    if not 0.1 <= timeout <= MAX_TIMEOUT_SECONDS:
        raise ValueError("timeout must be between 0.1 and 10 seconds")
    results: dict[str, list[Result]] = {scenario.name: [] for scenario in scenarios}
    jobs = [(scenarios[index % len(scenarios)]) for index in range(requests)]
    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=concurrency, thread_name_prefix="sjsg-perf") as pool:
        futures = [pool.submit(_request_once, base_url, scenario, timeout=timeout, authorization=authorization, opener=opener)
                   for scenario in jobs]
        for scenario, future in zip(jobs, futures):
            results[scenario.name].append(future.result())
    elapsed = max(time.perf_counter() - started, 0.000001)
    overall_failure = False
    for scenario in scenarios:
        values = results[scenario.name]
        latencies = [result.elapsed_ms for result in values]
        failures = [result for result in values if result.error]
        overall_failure |= bool(failures)
        print(
            f"performance_scenario={scenario.name} requests={len(values)} failures={len(failures)} "
            f"p50_ms={statistics.median(latencies):.2f} p95_ms={_percentile(latencies, 95):.2f} "
            f"p99_ms={_percentile(latencies, 99):.2f}"
        )
    print(f"performance_requests={requests} concurrency={concurrency} throughput_rps={requests / elapsed:.2f}")
    print("cpu_memory_metrics=DEFERRED optional_process_sampler_required")
    print("database_metrics=DEFERRED approved_metrics_endpoint_required")
    print("worker_metrics=DEFERRED approved_metrics_endpoint_required")
    return 1 if overall_failure else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenarios", type=Path, required=True)
    parser.add_argument("--base-url", default=os.environ.get("SJSG_PERF_BASE_URL", "http://127.0.0.1:8000"))
    parser.add_argument("--target", choices=("local", "staging"), default="local")
    parser.add_argument("--requests", type=int, default=50)
    parser.add_argument("--concurrency", type=int, default=2)
    parser.add_argument("--timeout", type=float, default=5.0)
    args = parser.parse_args(argv)
    try:
        base_url = validate_target(args.base_url, target=args.target, staging_approval=os.environ.get("SJSG_PERF_STAGING_APPROVAL"))
        scenarios = load_scenarios(args.scenarios)
        return run(
            base_url=base_url,
            target=args.target,
            scenarios=scenarios,
            requests=args.requests,
            concurrency=args.concurrency,
            timeout=args.timeout,
            authorization=os.environ.get("SJSG_PERF_AUTHORIZATION"),
        )
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"performance_acceptance=BLOCKED reason={type(exc).__name__}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
