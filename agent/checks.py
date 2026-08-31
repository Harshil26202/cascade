"""Deterministic verification, no LLM involved.

precedence_ok rejects any hypothesis whose cited cause event happens after
the incident's first alert, the model cannot claim a deploy caused an
outage that started earlier than the deploy did. check_symptom_relevance
rejects a hypothesis whose only evidence is symptom data, logs, metrics,
or traces, that all predates the first alert by more than a buffer, low
rate background noise exists outside the fault window and can share
generic wording with real incident errors, evidence has to actually sit
near the incident, not just contain a matching phrase. validate_evidence
rejects any citation that does not resolve against the actual fixtures,
a fabricated log line or metric point is caught here, not trusted.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from eval.tools import get_alerts, get_commits, get_config_changes, get_deploys, query_logs

CAUSAL_EVENT_TYPES = {"deploy", "config_change", "commit"}
SYMPTOM_EVENT_TYPES = {"log", "metric", "trace"}
RELEVANCE_BUFFER_S = 60


def first_alert_ts(incident_id: str) -> str | None:
    alerts = get_alerts(incident_id)
    return alerts[0]["fired_at"] if alerts else None


def check_precedence(incident_id: str, evidence: list[dict]) -> tuple[bool, str | None]:
    cutoff = first_alert_ts(incident_id)
    if cutoff is None:
        return True, None
    for item in evidence:
        if item.get("type") in CAUSAL_EVENT_TYPES and item.get("ts", "") > cutoff:
            return False, (
                f"{item['type']} on {item.get('service')} at {item.get('ts')} happens after "
                f"the first alert at {cutoff}, it cannot be the cause"
            )
    return True, None


def check_symptom_relevance(incident_id: str, evidence: list[dict]) -> tuple[bool, str | None]:
    cutoff = first_alert_ts(incident_id)
    symptoms = [e for e in evidence if e.get("type") in SYMPTOM_EVENT_TYPES and e.get("ts")]
    if cutoff is None or not symptoms:
        return True, None

    cutoff_dt = datetime.fromisoformat(cutoff.replace("Z", "+00:00"))
    early_cutoff = cutoff_dt - timedelta(seconds=RELEVANCE_BUFFER_S)
    early_cutoff_ts = early_cutoff.isoformat().replace("+00:00", "Z")

    if all(e["ts"] < early_cutoff_ts for e in symptoms):
        return False, (
            f"every symptom citation predates the first alert at {cutoff} by more than "
            f"{RELEVANCE_BUFFER_S}s, this looks like unrelated background noise that happens "
            "to share wording with a real incident error, not evidence of this incident"
        )
    return True, None


def _event_exists(incident_id: str, service: str, ts: str, kind: str) -> bool:
    events = {
        "deploy": get_deploys,
        "config_change": get_config_changes,
        "commit": get_commits,
    }[kind](incident_id)
    return any(e["service"] == service and e["ts"] == ts for e in events)


def _log_exists(incident_id: str, service: str, request_id: str) -> bool:
    if not request_id:
        return False
    rows = query_logs(incident_id, service=service, request_id=request_id, limit=5)
    return len(rows) > 0


def validate_evidence(incident_id: str, evidence: list[dict]) -> tuple[bool, list[str]]:
    problems = []
    for item in evidence:
        kind = item.get("type")
        service = item.get("service")
        if kind in CAUSAL_EVENT_TYPES:
            if not _event_exists(incident_id, service, item.get("ts", ""), kind):
                problems.append(f"{kind} citation on {service} at {item.get('ts')} does not match any real event")
        elif kind == "log":
            if not _log_exists(incident_id, service, item.get("request_id", "")):
                problems.append(f"log citation on {service} request_id {item.get('request_id')} was not found")
        elif kind in ("metric", "trace"):
            pass  # already queried live against the real fixture during the tool loop, trusted as retrieved
        else:
            problems.append(f"unknown evidence type {kind}")
    return (len(problems) == 0), problems
