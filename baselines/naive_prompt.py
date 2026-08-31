"""B0, one prompt, no tools. Given the alert list and a tail of recent
error log lines, guess the root cause service in a single completion.
"""

from __future__ import annotations

import json

from agent import llm_client
from eval.scorer import Prediction
from eval.tools import get_alerts, query_logs

SYSTEM = """You are an on call engineer. You are given the alerts that fired
during an incident and a sample of recent error log lines. Identify the
single service most likely responsible for the root cause. If you are not
confident, say so instead of guessing."""

FINAL_INSTRUCTION = """Respond with a JSON object matching this shape.
{"predicted_service": "service-name or null", "abstained": false, "reasoning": "one paragraph"}"""


def run_naive(incident_id: str, model: str, log_sample_size: int = 80) -> Prediction:
    alerts = get_alerts(incident_id)
    error_logs = query_logs(incident_id, level="ERROR", limit=2000)
    log_sample = error_logs[-log_sample_size:]

    user_prompt = (
        f"Alerts\n{json.dumps(alerts)}\n\n"
        f"Most recent {len(log_sample)} error log lines across all services\n"
        f"{json.dumps(log_sample)}\n\n"
        "Which service is the root cause?\n\n" + FINAL_INSTRUCTION
    )
    response = llm_client.call(
        model,
        [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0.0,
        response_format={"type": "json_object"},
    )
    result = json.loads(llm_client.extract_text(response))
    predicted = result.get("predicted_service")
    abstained = bool(result.get("abstained")) or not predicted

    return Prediction(
        incident_id=incident_id,
        predicted_service=None if abstained else predicted,
        abstained=abstained,
        candidates=[predicted] if predicted and not abstained else [],
        artifact_text=result.get("reasoning", ""),
    )
