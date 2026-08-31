from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

from simulator.models import callers_of, leaves_first_order, load_topology
from simulator.propagate import simulate_window
from simulator.telemetry import build_alerts, build_change_events, build_logs, build_traces

BASE_TS = datetime(2026, 8, 14, 2, 0, 0, tzinfo=timezone.utc)
TOPOLOGY_PATH = Path(__file__).parent / "topology.yaml"
ROOT_SERVICE = "edge-gateway"


def _ts_at(t_s: int) -> str:
    return (BASE_TS + timedelta(seconds=t_s)).isoformat().replace("+00:00", "Z")


def generate_incident(spec_path: Path, out_dir: Path) -> dict:
    spec = yaml.safe_load(spec_path.read_text())
    services = load_topology(str(TOPOLOGY_PATH))
    order = leaves_first_order(services)
    callers = callers_of(services)

    fault = dict(spec["fault"])
    fault["t0_s"] = spec["t0_s"]
    metrics = simulate_window(services, order, fault, spec["seed"], spec["window_s"])

    logs = build_logs(
        services, metrics, callers, fault, spec.get("smoking_gun_log"), BASE_TS, spec["seed"]
    )
    alerts = build_alerts(services, metrics, BASE_TS)
    traces = build_traces(
        services, metrics, ROOT_SERVICE, BASE_TS, spec["seed"], spec["window_s"]
    )

    all_events = list(spec.get("evidence", [])) + list(spec.get("decoys", []))
    deploys = build_change_events(
        BASE_TS, spec["t0_s"], [e for e in all_events if e["kind"] == "deploy"], "deploy_id"
    )
    config_changes = build_change_events(
        BASE_TS,
        spec["t0_s"],
        [e for e in all_events if e["kind"] == "config_change"],
        "change_id",
    )
    commits = build_change_events(
        BASE_TS, spec["t0_s"], [e for e in all_events if e["kind"] == "commit"], "sha"
    )

    metrics_rows = []
    for name, rows in metrics.items():
        for row in rows:
            metrics_rows.append(
                {
                    "ts": _ts_at(row["t_s"]),
                    "service": name,
                    "latency_p50_ms": row["latency_p50_ms"],
                    "latency_p99_ms": row["latency_p99_ms"],
                    "error_rate": row["error_rate"],
                    "rps": row["rps"],
                }
            )
    metrics_rows.sort(key=lambda r: (r["ts"], r["service"]))

    topology_raw = yaml.safe_load(TOPOLOGY_PATH.read_text())

    out_dir.mkdir(parents=True, exist_ok=True)
    _write_jsonl(out_dir / "logs.jsonl", logs)
    _write_jsonl(out_dir / "metrics.jsonl", metrics_rows)
    _write_jsonl(out_dir / "traces.jsonl", traces)
    _write_json(out_dir / "alerts.json", alerts)
    _write_json(out_dir / "deploys.json", deploys)
    _write_json(out_dir / "config_changes.json", config_changes)
    _write_json(out_dir / "commits.json", commits)
    _write_json(out_dir / "topology.json", topology_raw)
    _write_json(
        out_dir / "incident_meta.json",
        {
            "incident_id": spec["id"],
            "window_start_ts": _ts_at(0),
            "window_end_ts": _ts_at(spec["window_s"]),
        },
    )

    ground_truth = dict(spec["ground_truth"])
    ground_truth.update(
        {
            "incident_id": spec["id"],
            "title": spec["title"],
            "difficulty": spec["difficulty"],
            "t0_ts": _ts_at(spec["t0_s"]),
        }
    )
    _write_json(out_dir / "ground_truth.json", ground_truth)

    return {
        "incident_id": spec["id"],
        "log_lines": len(logs),
        "alerts": len(alerts),
        "traces": len(traces),
        "metrics_rows": len(metrics_rows),
    }


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    with open(path, "w") as f:
        for row in rows:
            f.write(json.dumps(row) + "\n")


def _write_json(path: Path, obj) -> None:
    with open(path, "w") as f:
        json.dump(obj, f, indent=2)
