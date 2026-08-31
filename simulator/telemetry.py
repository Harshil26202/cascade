from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone

from simulator.models import ServiceSpec
from simulator.propagate import BUCKET_S

GENERIC_ERROR_MESSAGES = [
    "upstream returned 500",
    "connection reset by peer",
    "request timeout after {latency}ms",
    "circuit breaker open, failing fast",
    "upstream returned 503, retrying",
]
GENERIC_WARN_MESSAGES = [
    "latency above p99 budget, {latency}ms",
    "retrying request, attempt {attempt}",
    "queue depth elevated",
]
GENERIC_INFO_MESSAGES = [
    "request completed",
    "health check ok",
    "cache hit ratio nominal",
]


def _ts(base: datetime, t_s: int, jitter_ms: int = 0) -> str:
    dt = base + timedelta(seconds=t_s, milliseconds=jitter_ms)
    return dt.isoformat().replace("+00:00", "Z")


def build_logs(
    services: dict[str, ServiceSpec],
    metrics: dict[str, list[dict]],
    callers: dict[str, list[str]],
    fault: dict,
    smoking_gun: str | None,
    base_ts: datetime,
    seed: int,
    error_cap: int = 20,
    baseline_cap: int = 3,
) -> list[dict]:
    rng = random.Random(seed + 7)
    targets = set(fault.get("targets") or [fault.get("target")])
    lines: list[dict] = []

    for name, spec in services.items():
        upstream = callers.get(name, [None])
        for row in metrics[name]:
            t_s = row["t_s"]
            n_requests = max(1, round(spec.rps * BUCKET_S))
            n_errors = min(error_cap, round(n_requests * row["error_rate"]))

            for _ in range(n_errors):
                jitter = rng.randint(0, BUCKET_S * 1000)
                caller = rng.choice(upstream) if upstream else None
                if name in targets and row["fault_active"] > 0 and smoking_gun and rng.random() < 0.5:
                    message = smoking_gun
                else:
                    template = rng.choice(GENERIC_ERROR_MESSAGES)
                    message = template.format(latency=round(row["latency_p99_ms"]))
                lines.append(
                    {
                        "ts": _ts(base_ts, t_s, jitter),
                        "service": name,
                        "level": "ERROR",
                        "trace_id": f"tr-{rng.randrange(16**8):08x}",
                        "request_id": f"req-{rng.randrange(16**10):010x}",
                        "upstream": caller,
                        "status_code": rng.choice([500, 502, 503, 504]),
                        "latency_ms": round(row["latency_p99_ms"]),
                        "message": message,
                    }
                )

            if row["latency_p99_ms"] > spec.p99_ms * 1.8:
                for _ in range(min(3, baseline_cap)):
                    jitter = rng.randint(0, BUCKET_S * 1000)
                    lines.append(
                        {
                            "ts": _ts(base_ts, t_s, jitter),
                            "service": name,
                            "level": "WARN",
                            "trace_id": f"tr-{rng.randrange(16**8):08x}",
                            "request_id": f"req-{rng.randrange(16**10):010x}",
                            "upstream": rng.choice(upstream) if upstream else None,
                            "status_code": 200,
                            "latency_ms": round(row["latency_p99_ms"]),
                            "message": rng.choice(GENERIC_WARN_MESSAGES).format(
                                latency=round(row["latency_p99_ms"]), attempt=rng.randint(1, 3)
                            ),
                        }
                    )

            for _ in range(baseline_cap):
                if rng.random() < 0.6:
                    continue
                jitter = rng.randint(0, BUCKET_S * 1000)
                lines.append(
                    {
                        "ts": _ts(base_ts, t_s, jitter),
                        "service": name,
                        "level": "INFO",
                        "trace_id": f"tr-{rng.randrange(16**8):08x}",
                        "request_id": f"req-{rng.randrange(16**10):010x}",
                        "upstream": rng.choice(upstream) if upstream else None,
                        "status_code": 200,
                        "latency_ms": round(row["latency_p50_ms"]),
                        "message": rng.choice(GENERIC_INFO_MESSAGES),
                    }
                )

    lines.sort(key=lambda x: x["ts"])
    return lines


def build_alerts(
    services: dict[str, ServiceSpec],
    metrics: dict[str, list[dict]],
    base_ts: datetime,
    breach_mult: float = 5.0,
    sustain_buckets: int = 2,
) -> list[dict]:
    alerts = []
    for name, spec in services.items():
        threshold = max(spec.error_rate * breach_mult, 0.02)
        streak = 0
        fired = False
        for row in metrics[name]:
            if row["error_rate"] >= threshold:
                streak += 1
            else:
                streak = 0
                fired = False
            if streak >= sustain_buckets and not fired:
                fired = True
                alerts.append(
                    {
                        "service": name,
                        "rule": "error_rate_breach",
                        "threshold": round(threshold, 4),
                        "observed_error_rate": row["error_rate"],
                        "fired_at": _ts(base_ts, row["t_s"]),
                    }
                )
    alerts.sort(key=lambda a: a["fired_at"])
    return alerts


def build_traces(
    services: dict[str, ServiceSpec],
    metrics: dict[str, list[dict]],
    root: str,
    base_ts: datetime,
    seed: int,
    window_s: int,
    every_s: int = 15,
) -> list[dict]:
    rng = random.Random(seed + 13)
    traces = []

    def nearest_row(name: str, t_s: int) -> dict:
        idx = min(t_s // BUCKET_S, len(metrics[name]) - 1)
        return metrics[name][idx]

    def build_span(name: str, t_s: int, trace_id: str, parent_id: str | None) -> dict:
        row = nearest_row(name, t_s)
        span_id = f"sp-{rng.randrange(16**8):08x}"
        errored = rng.random() < row["error_rate"]
        own_ms = row["latency_p50_ms"] if not errored else row["latency_p99_ms"]
        span = {
            "trace_id": trace_id,
            "span_id": span_id,
            "parent_span_id": parent_id,
            "service": name,
            "start_ts": _ts(base_ts, t_s),
            "duration_ms": round(own_ms),
            "status": "error" if errored else "ok",
        }
        traces.append(span)
        for child in services[name].calls:
            build_span(child, t_s, trace_id, span_id)
        return span

    for t_s in range(0, window_s, every_s):
        trace_id = f"trc-{rng.randrange(16**12):012x}"
        build_span(root, t_s, trace_id, None)

    traces.sort(key=lambda s: s["start_ts"])
    return traces


def build_change_events(base_ts: datetime, t0_s: int, entries: list[dict], kind_key: str) -> list[dict]:
    events = []
    for e in entries:
        events.append(
            {
                "service": e["service"],
                kind_key: e["ref"],
                "text": e["text"],
                "ts": _ts(base_ts, t0_s + e["offset_s"]),
            }
        )
    events.sort(key=lambda e: e["ts"])
    return events
