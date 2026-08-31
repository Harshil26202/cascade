"""Renders the final decision into a publishable postmortem.

Deliberately templated rather than a free text LLM call, every sentence
here is built directly from validated structured fields, so nothing in
the document can drift from the evidence that was actually checked.
"""

from __future__ import annotations


def _format_evidence(evidence: list[dict]) -> str:
    if not evidence:
        return "- no evidence recorded\n"
    lines = []
    for item in evidence:
        kind = item.get("type", "unknown")
        service = item.get("service", "unknown")
        ts = item.get("ts", "")
        detail = item.get("message") or item.get("text") or item.get("request_id") or ""
        lines.append(f"- [{kind}] {service} at {ts}, {detail}")
    return "\n".join(lines) + "\n"


def render(decision: dict) -> str:
    incident_id = decision["incident_id"]
    parts = [f"# Postmortem, {incident_id}\n"]

    if decision["abstained"]:
        parts.append("## Root cause\n")
        parts.append(
            "Insufficient evidence to name a single owning service. "
            f"{decision.get('fault_artifact', '')}\n"
        )
        parts.append("## Affected services\n")
        for svc in decision.get("blast_radius", []):
            parts.append(f"- {svc}\n")
        parts.append("## Recommendation\n")
        parts.append(
            "Add instrumentation below the application layer for the affected "
            "services, this incident cannot be localized further from service "
            "level telemetry alone.\n"
        )
    else:
        parts.append(f"## Root cause\n{decision['predicted_service']}\n")
        parts.append(f"## What happened\n{decision.get('fault_artifact', '')}\n")
        parts.append("## Evidence\n")
        surviving = decision.get("surviving_hypothesis") or {}
        parts.append(_format_evidence(surviving.get("evidence", [])))
        parts.append("## Blast radius\n")
        for svc in decision.get("blast_radius", []):
            parts.append(f"- {svc}\n")

    parts.append("## Hypotheses ruled out\n")
    ruled_out = decision.get("ruled_out", [])
    if not ruled_out:
        parts.append("- none proposed\n")
    for h in ruled_out:
        parts.append(f"- {h.get('service', 'unknown')}, {h.get('explanation', '')}\n")

    if decision.get("remediation_proposal"):
        parts.append("## Proposed remediation, requires human approval\n")
        parts.append(f"{decision['remediation_proposal']}\n")

    parts.append("## Approval\n")
    if decision.get("approved_by"):
        parts.append(f"Approved by {decision['approved_by']} at {decision.get('approved_at', '')}\n")
    else:
        parts.append("Pending human review, no action has been taken.\n")

    return "\n".join(parts)
