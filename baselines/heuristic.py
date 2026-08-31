"""B1: deploy correlation heuristic.

No LLM. Finds every service with an error rate alert and blames whichever
alerting service has the most recent deploy, config change, or commit
before the first alert fired. Falls back to the earliest alerting service
if nothing correlates. Candidates are limited to services that alerted
directly, mirroring a dashboard that only surfaces "recent changes" for
the service already flagged, it never goes looking upstream or downstream.
This never abstains either, which is deliberate, both gaps are what
Cascade is meant to close.
"""

from __future__ import annotations

from eval.scorer import Prediction
from eval.tools import get_alerts, get_commits, get_config_changes, get_deploys


def run_heuristic(incident_id: str) -> Prediction:
    alerts = get_alerts(incident_id)
    if not alerts:
        return Prediction(incident_id=incident_id, predicted_service=None, abstained=True)

    first_alert_ts = alerts[0]["fired_at"]
    candidates = {a["service"] for a in alerts}

    events = []
    for d in get_deploys(incident_id):
        events.append((d["service"], d["ts"]))
    for c in get_config_changes(incident_id):
        events.append((c["service"], c["ts"]))
    for c in get_commits(incident_id):
        events.append((c["service"], c["ts"]))

    relevant = [(svc, ts) for svc, ts in events if svc in candidates and ts < first_alert_ts]
    if relevant:
        relevant.sort(key=lambda e: e[1])
        predicted = relevant[-1][0]
    else:
        predicted = alerts[0]["service"]

    return Prediction(incident_id=incident_id, predicted_service=predicted, abstained=False)
