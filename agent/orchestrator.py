"""Ties triage, hypothesis, falsifier, and the deterministic checks together
into one incident diagnosis. This is Cascade's advanced solution.

diagnose_stream is a generator so the API layer can forward progress as it
happens, diagnose consumes it and returns just the final decision, used by
the eval harness where only the end result matters.
"""

from __future__ import annotations

from typing import Iterator

from agent import checks, llm_client, postmortem, prompts
from agent.loop import run_tool_loop
from eval.scorer import Prediction
from eval.tools import get_alerts, get_dep_graph

CAUSAL_TYPES = {"deploy": "roll back", "config_change": "revert", "commit": "revert"}


def run_triage(incident_id: str, model: str) -> tuple[dict, list[dict]]:
    alerts = get_alerts(incident_id)
    graph = get_dep_graph(incident_id)
    user_prompt = (
        f"Alerts fired during this incident\n{alerts}\n\n"
        f"Service dependency graph\n{graph}\n\n"
        "Which services are in the blast radius, and which look most likely "
        "to be the origin. Remember the loudest alert is often downstream "
        "of the real cause."
    )
    return run_tool_loop(
        incident_id, model, prompts.TRIAGE_SYSTEM, user_prompt, prompts.TRIAGE_FINAL, max_tool_calls=0
    )


def run_hypothesis(incident_id: str, model: str, triage: dict) -> tuple[dict, list[dict]]:
    user_prompt = (
        f"Triage blast radius, {triage.get('blast_radius', [])}\n"
        f"Triage origin candidates, {triage.get('suspected_origin_candidates', [])}\n"
        f"Triage reasoning, {triage.get('reasoning', '')}\n\n"
        "Investigate using your tools and propose ranked, falsifiable hypotheses."
    )
    return run_tool_loop(
        incident_id, model, prompts.HYPOTHESIS_SYSTEM, user_prompt, prompts.HYPOTHESIS_FINAL, max_tool_calls=7
    )


def run_falsifier(incident_id: str, model: str, hypothesis: dict) -> tuple[dict, list[dict]]:
    user_prompt = (
        f"Hypothesis {hypothesis.get('id')}, service {hypothesis.get('service')}\n"
        f"Claim, {hypothesis.get('claim')}\n"
        f"Falsification query, {hypothesis.get('falsification_query')}\n"
        f"Expected if true, {hypothesis.get('expected_if_true')}\n\n"
        "Run the falsification query and any follow up queries you need, "
        "then decide whether this hypothesis survives."
    )
    return run_tool_loop(
        incident_id, model, prompts.FALSIFIER_SYSTEM, user_prompt, prompts.FALSIFIER_FINAL, max_tool_calls=4
    )


def _propose_remediation(decision: dict) -> str | None:
    if decision["abstained"]:
        return None
    hyp = decision.get("surviving_hypothesis") or {}
    causal = [e for e in hyp.get("evidence", []) if e.get("type") in CAUSAL_TYPES]
    if causal:
        e = causal[0]
        action = CAUSAL_TYPES[e["type"]]
        return f"{action} the {e['type']} on {e.get('service')}, {e.get('message') or e.get('text') or ''}".strip()
    return f"Investigate {hyp.get('service')} directly, no single change event was identified to revert"


def diagnose_stream(
    incident_id: str,
    heavy_model: str | None = None,
    light_model: str | None = None,
) -> Iterator[dict]:
    heavy_model = heavy_model or llm_client.MODEL_HEAVY
    light_model = light_model or llm_client.MODEL_LIGHT
    trajectory: list[dict] = []

    yield {"stage": "triage", "status": "started"}
    triage, triage_messages = run_triage(incident_id, light_model)
    blast_radius = triage.get("blast_radius", [])
    trajectory.append({"stage": "triage", "messages": triage_messages})
    yield {"stage": "triage", "status": "done", "result": triage}

    yield {"stage": "hypothesis", "status": "started"}
    hyp_result, hyp_messages = run_hypothesis(incident_id, heavy_model, triage)
    trajectory.append({"stage": "hypothesis", "messages": hyp_messages})
    yield {"stage": "hypothesis", "status": "done", "result": hyp_result}

    if hyp_result.get("abstain_recommended"):
        decision = {
            "incident_id": incident_id,
            "predicted_service": None,
            "abstained": True,
            "fault_artifact": hyp_result.get("abstain_reason", ""),
            "surviving_hypothesis": None,
            "ruled_out": [],
            "blast_radius": blast_radius,
            "remediation_proposal": None,
            "trajectory": trajectory,
        }
        decision["postmortem_md"] = postmortem.render(decision)
        yield {"stage": "decision", "status": "done", "result": decision}
        return

    survivors: list[dict] = []
    ruled_out: list[dict] = []

    for hypothesis in hyp_result.get("hypotheses", []):
        yield {"stage": "falsifier", "status": "started", "hypothesis_id": hypothesis.get("id")}
        verdict, falsifier_messages = run_falsifier(incident_id, heavy_model, hypothesis)
        trajectory.append(
            {"stage": "falsifier", "hypothesis_id": hypothesis.get("id"), "messages": falsifier_messages}
        )
        evidence = verdict.get("evidence", [])

        precedence_ok, precedence_reason = checks.check_precedence(incident_id, evidence)
        relevance_ok, relevance_reason = checks.check_symptom_relevance(incident_id, evidence)
        evidence_ok, evidence_problems = checks.validate_evidence(incident_id, evidence)

        merged = {**hypothesis, **verdict}
        if not precedence_ok:
            merged["verdict"] = "killed"
            merged["explanation"] = precedence_reason
        elif not relevance_ok:
            merged["verdict"] = "killed"
            merged["explanation"] = relevance_reason
        elif not evidence_ok:
            merged["verdict"] = "killed"
            merged["explanation"] = "evidence failed validation, " + "; ".join(evidence_problems)

        (survivors if merged.get("verdict") == "survive" else ruled_out).append(merged)
        yield {"stage": "falsifier", "status": "done", "result": merged}

    if not survivors:
        decision = {
            "incident_id": incident_id,
            "predicted_service": None,
            "abstained": True,
            "fault_artifact": "no hypothesis survived falsification and verification",
            "surviving_hypothesis": None,
            "ruled_out": ruled_out,
            "blast_radius": blast_radius,
            "remediation_proposal": None,
            "trajectory": trajectory,
        }
    else:
        best = survivors[0]
        decision = {
            "incident_id": incident_id,
            "predicted_service": best.get("service"),
            "abstained": False,
            "fault_artifact": best.get("explanation", best.get("claim", "")),
            "surviving_hypothesis": best,
            "ruled_out": ruled_out + survivors[1:],
            "blast_radius": blast_radius,
            "remediation_proposal": None,
            "trajectory": trajectory,
        }

    decision["remediation_proposal"] = _propose_remediation(decision)
    decision["postmortem_md"] = postmortem.render(decision)
    yield {"stage": "decision", "status": "done", "result": decision}


def diagnose(
    incident_id: str,
    heavy_model: str | None = None,
    light_model: str | None = None,
) -> dict:
    final_decision = None
    for event in diagnose_stream(incident_id, heavy_model, light_model):
        if event["stage"] == "decision":
            final_decision = event["result"]
    return final_decision


def to_prediction(decision: dict) -> Prediction:
    predicted = decision["predicted_service"]
    return Prediction(
        incident_id=decision["incident_id"],
        predicted_service=predicted,
        abstained=decision["abstained"],
        candidates=[predicted] if predicted else [],
        artifact_text=decision.get("fault_artifact", ""),
    )
