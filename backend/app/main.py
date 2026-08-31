from __future__ import annotations

import json
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sse_starlette.sse import EventSourceResponse

from agent.orchestrator import diagnose_stream
from eval import tools as t
from eval.scorer import load_ground_truth

app = FastAPI(title="Cascade")

# In memory, this is a hackathon demo of the human approval gate, not a
# durable store, a real deployment would persist this alongside the
# decision it approves.
_approvals: dict[str, dict] = {}

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/incidents")
def list_incidents():
    return [t.get_incident_meta(i) for i in t.list_incidents()]


@app.get("/incidents/{incident_id}/topology")
def incident_topology(incident_id: str):
    _require_incident(incident_id)
    return t.get_dep_graph(incident_id)


@app.get("/incidents/{incident_id}/alerts")
def incident_alerts(incident_id: str):
    _require_incident(incident_id)
    return t.get_alerts(incident_id)


@app.get("/incidents/{incident_id}/metrics")
def incident_metrics(incident_id: str, service: str):
    _require_incident(incident_id)
    return t.get_metric(incident_id, service)


@app.get("/incidents/{incident_id}/logs")
def incident_logs(incident_id: str, service: str | None = None, level: str | None = None, limit: int = 200):
    _require_incident(incident_id)
    return t.query_logs(incident_id, service=service, level=level, limit=limit)


@app.get("/incidents/{incident_id}/changes")
def incident_changes(incident_id: str):
    _require_incident(incident_id)
    return {
        "deploys": t.get_deploys(incident_id),
        "config_changes": t.get_config_changes(incident_id),
        "commits": t.get_commits(incident_id),
    }


@app.get("/incidents/{incident_id}/ground_truth")
def incident_ground_truth(incident_id: str):
    """Only used to render the scoreboard after a run, never exposed to the agent."""
    _require_incident(incident_id)
    return load_ground_truth(incident_id)


@app.get("/incidents/{incident_id}/diagnose")
def diagnose_incident(incident_id: str):
    """GET, not POST, so the browser's native EventSource can call this directly."""
    _require_incident(incident_id)

    def event_stream():
        for event in diagnose_stream(incident_id):
            yield {"event": event["stage"], "data": json.dumps(event, default=str)}

    return EventSourceResponse(event_stream())


class ApprovalRequest(BaseModel):
    reviewer: str
    remediation_proposal: str


@app.post("/incidents/{incident_id}/approve")
def approve_remediation(incident_id: str, body: ApprovalRequest):
    """A qualified human signs off before any proposed action is taken.
    Nothing here executes the action itself, this only records consent."""
    _require_incident(incident_id)
    record = {
        "incident_id": incident_id,
        "reviewer": body.reviewer,
        "remediation_proposal": body.remediation_proposal,
        "approved_at": datetime.now(timezone.utc).isoformat(),
    }
    _approvals[incident_id] = record
    return record


@app.get("/incidents/{incident_id}/approval")
def get_approval(incident_id: str):
    _require_incident(incident_id)
    return _approvals.get(incident_id)


def _require_incident(incident_id: str) -> None:
    if incident_id not in t.list_incidents():
        raise HTTPException(status_code=404, detail=f"unknown incident {incident_id}")
