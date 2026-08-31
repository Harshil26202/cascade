from __future__ import annotations

import json
from pathlib import Path

import duckdb

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures"

# Files an agent tool is allowed to touch. ground_truth.json is never listed
# here, it is read only by eval/scorer.py.
ALLOWED_EVIDENCE_FILES = {
    "logs.jsonl",
    "metrics.jsonl",
    "traces.jsonl",
    "alerts.json",
    "deploys.json",
    "config_changes.json",
    "commits.json",
    "topology.json",
    "incident_meta.json",
}


def _incident_dir(incident_id: str) -> Path:
    d = FIXTURES_DIR / incident_id
    if not d.exists():
        raise ValueError(f"unknown incident {incident_id}")
    return d


def _read_json(incident_id: str, filename: str):
    if filename not in ALLOWED_EVIDENCE_FILES:
        raise ValueError(f"{filename} is not readable by tools")
    path = _incident_dir(incident_id) / filename
    return json.loads(path.read_text())


def get_incident_meta(incident_id: str) -> dict:
    return _read_json(incident_id, "incident_meta.json")


def get_dep_graph(incident_id: str) -> dict:
    return _read_json(incident_id, "topology.json")


def get_alerts(incident_id: str) -> list[dict]:
    return _read_json(incident_id, "alerts.json")


def get_deploys(incident_id: str) -> list[dict]:
    return _read_json(incident_id, "deploys.json")


def get_config_changes(incident_id: str) -> list[dict]:
    return _read_json(incident_id, "config_changes.json")


def get_commits(incident_id: str) -> list[dict]:
    return _read_json(incident_id, "commits.json")


def diff_commit(incident_id: str, sha: str) -> dict | None:
    for c in get_commits(incident_id):
        if c["sha"] == sha:
            return c
    return None


def query_logs(
    incident_id: str,
    service: str | None = None,
    level: str | None = None,
    contains: str | None = None,
    request_id: str | None = None,
    since_ts: str | None = None,
    until_ts: str | None = None,
    limit: int = 200,
) -> list[dict]:
    path = _incident_dir(incident_id) / "logs.jsonl"
    clauses = ["1=1"]
    params: list = []
    if service:
        clauses.append("service = ?")
        params.append(service)
    if level:
        clauses.append("level = ?")
        params.append(level)
    if contains:
        clauses.append("message ILIKE ?")
        params.append(f"%{contains}%")
    if request_id:
        clauses.append("request_id = ?")
        params.append(request_id)
    if since_ts:
        clauses.append("ts >= ?")
        params.append(since_ts)
    if until_ts:
        clauses.append("ts <= ?")
        params.append(until_ts)
    query = (
        f"select * from read_json_auto(?) where {' and '.join(clauses)} "
        f"order by ts limit ?"
    )
    con = duckdb.connect()
    rows = con.execute(query, [str(path), *params, limit]).fetchall()
    cols = [d[0] for d in con.description]
    con.close()
    return [dict(zip(cols, r)) for r in rows]


def get_metric(
    incident_id: str,
    service: str,
    since_ts: str | None = None,
    until_ts: str | None = None,
) -> list[dict]:
    path = _incident_dir(incident_id) / "metrics.jsonl"
    clauses = ["service = ?"]
    params: list = [service]
    if since_ts:
        clauses.append("ts >= ?")
        params.append(since_ts)
    if until_ts:
        clauses.append("ts <= ?")
        params.append(until_ts)
    query = f"select * from read_json_auto(?) where {' and '.join(clauses)} order by ts"
    con = duckdb.connect()
    rows = con.execute(query, [str(path), *params]).fetchall()
    cols = [d[0] for d in con.description]
    con.close()
    return [dict(zip(cols, r)) for r in rows]


def get_traces(
    incident_id: str,
    trace_id: str | None = None,
    service: str | None = None,
    since_ts: str | None = None,
    until_ts: str | None = None,
    limit: int = 100,
) -> list[dict]:
    path = _incident_dir(incident_id) / "traces.jsonl"
    clauses = ["1=1"]
    params: list = []
    if trace_id:
        clauses.append("trace_id = ?")
        params.append(trace_id)
    if service:
        clauses.append("service = ?")
        params.append(service)
    if since_ts:
        clauses.append("start_ts >= ?")
        params.append(since_ts)
    if until_ts:
        clauses.append("start_ts <= ?")
        params.append(until_ts)
    query = (
        f"select * from read_json_auto(?) where {' and '.join(clauses)} "
        f"order by start_ts limit ?"
    )
    con = duckdb.connect()
    rows = con.execute(query, [str(path), *params, limit]).fetchall()
    cols = [d[0] for d in con.description]
    con.close()
    return [dict(zip(cols, r)) for r in rows]


def list_incidents() -> list[str]:
    return sorted(p.name for p in FIXTURES_DIR.iterdir() if p.is_dir())
