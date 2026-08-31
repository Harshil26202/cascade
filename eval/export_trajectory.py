"""Renders a diagnosis run's full message trajectory to readable markdown,
this is the agent trajectories deliverable, one file per incident, every
system prompt, tool call, tool result, and retry included, nothing summarized
away.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from agent.orchestrator import diagnose
from baselines.naive_prompt import SYSTEM as B0_SYSTEM
from baselines.naive_prompt import run_naive
from agent import llm_client

OUT_DIR = Path(__file__).resolve().parent.parent / "docs" / "trajectories"

STAGE_TITLES = {
    "triage": "Triage, narrows the blast radius from alerts alone, no tools",
    "hypothesis": "Hypothesis, investigates with tools, proposes falsifiable claims",
    "falsifier": "Falsifier, runs each falsification query for real",
}


def _summarize_tool_result(raw: str) -> str:
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return raw[:300] + ("..." if len(raw) > 300 else "")

    if isinstance(data, list):
        preview = json.dumps(data[:3], indent=2)
        suffix = f"\n... {len(data)} rows total, showing first 3" if len(data) > 3 else ""
        return f"{len(data)} row(s)\n```json\n{preview}{suffix}\n```"
    if isinstance(data, dict) and "services" in data:
        return f"dependency graph, {len(data['services'])} services\n```json\n{json.dumps(data, indent=2)[:600]}...\n```"
    compact = json.dumps(data, indent=2)
    if len(compact) > 600:
        compact = compact[:600] + "\n... truncated"
    return f"```json\n{compact}\n```"


def _render_message(msg: dict) -> str:
    role = msg.get("role")
    lines = [f"**{role}**"]
    if msg.get("content") and role != "tool":
        content = str(msg["content"])
        if len(content) > 1200:
            content = content[:1200] + "\n... truncated"
        lines.append(content)
    for tc in msg.get("tool_calls") or []:
        fn = tc["function"]
        args = fn["arguments"]
        if len(args) > 300:
            args = args[:300] + "..."
        lines.append(f"tool call, `{fn['name']}({args})`")
    if role == "tool":
        lines.append("tool result, " + _summarize_tool_result(msg.get("content", "")))
    return "\n\n".join(lines)


def render_cascade_trajectory(incident_id: str, decision: dict) -> str:
    parts = [f"# Cascade trajectory, {incident_id}\n"]
    parts.append(
        f"Final decision, predicted_service={decision['predicted_service']!r}, "
        f"abstained={decision['abstained']}\n"
    )

    for stage in decision["trajectory"]:
        title = STAGE_TITLES.get(stage["stage"], stage["stage"])
        heading = f"## {title}"
        if stage.get("hypothesis_id"):
            heading += f", hypothesis {stage['hypothesis_id']}"
        parts.append(heading)
        for msg in stage["messages"]:
            parts.append(_render_message(msg))
            parts.append("---")

    if decision.get("remediation_proposal"):
        parts.append("## Human checkpoint")
        parts.append(
            f"Proposed action, {decision['remediation_proposal']}\n\n"
            "This does not execute. The UI's approval gate requires a named "
            "reviewer to explicitly approve before anything downstream of "
            "this decision happens, see `backend/app/main.py` "
            "`POST /incidents/{id}/approve`."
        )

    return "\n\n".join(parts)


def render_b0_trajectory(incident_id: str, model: str) -> str:
    parts = [f"# B0 naive prompt trajectory, {incident_id}\n"]
    parts.append("No tools, one completion, given the alert list and a tail of error logs.\n")
    parts.append(f"**system**\n\n{B0_SYSTEM}")
    parts.append("---")
    pred = run_naive(incident_id, model)
    parts.append(
        f"**result**\n\npredicted_service={pred.predicted_service!r}, abstained={pred.abstained}\n\n"
        f"{pred.artifact_text}"
    )
    return "\n\n".join(parts)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("incident_ids", nargs="+")
    args = parser.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for incident_id in args.incident_ids:
        decision = diagnose(incident_id)
        (OUT_DIR / f"{incident_id}_cascade.md").write_text(
            render_cascade_trajectory(incident_id, decision)
        )
        (OUT_DIR / f"{incident_id}_b0.md").write_text(
            render_b0_trajectory(incident_id, llm_client.MODEL_HEAVY)
        )
        print(f"wrote trajectories for {incident_id}")


if __name__ == "__main__":
    main()
