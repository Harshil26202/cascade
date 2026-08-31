"""OpenAI tool schemas for the telemetry query layer, bound to one incident.

The model never sees incident_id, the orchestrator binds it so a run can
never accidentally read another incident's fixtures.
"""

from __future__ import annotations

from eval import tools as t

TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "query_logs",
            "description": "Search structured log lines. Use filters to narrow before reading, the full log is too large to read at once.",
            "parameters": {
                "type": "object",
                "properties": {
                    "service": {"type": "string"},
                    "level": {"type": "string", "enum": ["INFO", "WARN", "ERROR"]},
                    "contains": {"type": "string", "description": "substring match against the log message"},
                    "since_ts": {"type": "string", "description": "ISO timestamp lower bound"},
                    "until_ts": {"type": "string", "description": "ISO timestamp upper bound"},
                    "limit": {"type": "integer", "default": 50},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_metric",
            "description": "Get per bucket latency and error rate history for one service, whether or not it ever alerted.",
            "parameters": {
                "type": "object",
                "properties": {
                    "service": {"type": "string"},
                    "since_ts": {"type": "string"},
                    "until_ts": {"type": "string"},
                },
                "required": ["service"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_traces",
            "description": "Get sampled distributed traces, use to see the actual call chain and where time was spent for a specific request.",
            "parameters": {
                "type": "object",
                "properties": {
                    "trace_id": {"type": "string"},
                    "service": {"type": "string"},
                    "since_ts": {"type": "string"},
                    "until_ts": {"type": "string"},
                    "limit": {"type": "integer", "default": 20},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_alerts",
            "description": "List every error rate alert that fired during the incident window, in order.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_deploys",
            "description": "List deploy events across all services in and around the window.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_config_changes",
            "description": "List config change events across all services in and around the window.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_commits",
            "description": "List commits across all services in and around the window, each with its diff summary text.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_dep_graph",
            "description": "Get the static service dependency graph, who calls whom, and each service's baseline latency, error rate, timeout, and retry policy.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
]

_DISPATCH = {
    "query_logs": t.query_logs,
    "get_metric": t.get_metric,
    "get_traces": t.get_traces,
    "get_alerts": lambda incident_id: t.get_alerts(incident_id),
    "get_deploys": lambda incident_id: t.get_deploys(incident_id),
    "get_config_changes": lambda incident_id: t.get_config_changes(incident_id),
    "get_commits": lambda incident_id: t.get_commits(incident_id),
    "get_dep_graph": lambda incident_id: t.get_dep_graph(incident_id),
}


def dispatch(incident_id: str, name: str, arguments: dict) -> object:
    if name not in _DISPATCH:
        raise ValueError(f"unknown tool {name}")
    fn = _DISPATCH[name]
    if name in ("get_alerts", "get_deploys", "get_config_changes", "get_commits", "get_dep_graph"):
        return fn(incident_id)
    return fn(incident_id=incident_id, **arguments)
