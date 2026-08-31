from __future__ import annotations

from dataclasses import dataclass

import yaml


@dataclass
class ServiceSpec:
    name: str
    calls: list[str]
    p50_ms: float
    p99_ms: float
    error_rate: float
    rps: float
    timeout_ms: float
    max_retries: int
    backoff_ms: float


def load_topology(path: str) -> dict[str, ServiceSpec]:
    with open(path) as f:
        raw = yaml.safe_load(f)["services"]
    services: dict[str, ServiceSpec] = {}
    for name, cfg in raw.items():
        services[name] = ServiceSpec(
            name=name,
            calls=list(cfg.get("calls", [])),
            p50_ms=float(cfg["p50_ms"]),
            p99_ms=float(cfg["p99_ms"]),
            error_rate=float(cfg["error_rate"]),
            rps=float(cfg["rps"]),
            timeout_ms=float(cfg["timeout_ms"]),
            max_retries=int(cfg["retry"]["max_retries"]),
            backoff_ms=float(cfg["retry"]["backoff_ms"]),
        )
    return services


def leaves_first_order(services: dict[str, ServiceSpec]) -> list[str]:
    """Topological order where every callee appears before its callers."""
    visited: set[str] = set()
    order: list[str] = []

    def visit(name: str) -> None:
        if name in visited:
            return
        visited.add(name)
        for child in services[name].calls:
            visit(child)
        order.append(name)

    for name in services:
        visit(name)
    return order


def callers_of(services: dict[str, ServiceSpec]) -> dict[str, list[str]]:
    result: dict[str, list[str]] = {name: [] for name in services}
    for name, spec in services.items():
        for child in spec.calls:
            result[child].append(name)
    return result
