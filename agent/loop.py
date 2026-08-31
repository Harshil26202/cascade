"""Generic tool calling loop shared by triage, hypothesis, and falsifier.

Runs the exploration phase with tools attached, then hands a written
summary of what was found to a completely fresh, tool free completion for
the final structured answer. This two phase split exists because the
Groq hosted gpt-oss-120b model, once a conversation has tool definitions
and tool call turns in it, keeps emitting tool calls no matter what
tool_choice is set to on a later turn in that same conversation, and Groq
validates that server side and rejects the whole request with a hard 400
instead of just ignoring it. A fresh conversation with no tools attached
and no tool call history to be primed by does not have this problem.

Groq also validates tool names server side, a hallucinated tool name
during exploration fails the whole request rather than coming back as a
normal tool_calls message for the caller to reject, so that is treated as
recoverable too, a corrective note gets appended and the turn retried.
"""

from __future__ import annotations

import json

from openai import BadRequestError

from agent import llm_client, tool_specs

MAX_TOOL_CHARS = 1200
MAX_TOOL_ROWS = 15
MAX_MALFORMED_RETRIES = 3
MAX_JSON_RETRIES = 3

VALID_TOOL_NAMES = ", ".join(t["function"]["name"] for t in tool_specs.TOOL_SCHEMAS)


def _serialize_tool_result(result: object) -> str:
    """Always returns valid JSON, a hard character slice can chop a JSON
    string mid object and hand the model garbage it cannot parse. Shrinks
    a list result until it fits rather than giving up after one attempt,
    real evidence beats an empty "too large" error every time."""
    if not isinstance(result, list):
        text = json.dumps(result, default=str)
        if len(text) <= MAX_TOOL_CHARS:
            return text
        return json.dumps({"error": "result too large to display, narrow your query"})

    n = min(len(result), MAX_TOOL_ROWS)
    while n > 0:
        wrapped = {"rows": result[:n]}
        if len(result) > n:
            wrapped["note"] = f"showing {n} of {len(result)} rows, narrow with since_ts/until_ts for the rest"
        text = json.dumps(wrapped, default=str)
        if len(text) <= MAX_TOOL_CHARS:
            return text
        n -= max(1, n // 2)
    return json.dumps({"rows": [], "note": f"{len(result)} rows, all too large to display, narrow your query"})


def _dispatch_all(incident_id: str, messages: list[dict], tool_calls: list[dict]) -> None:
    messages.append({"role": "assistant", "content": None, "tool_calls": tool_calls})
    for tc in tool_calls:
        name = tc["function"]["name"]
        arguments = json.loads(tc["function"]["arguments"] or "{}")
        try:
            result = tool_specs.dispatch(incident_id, name, arguments)
        except Exception as exc:  # noqa: BLE001, tool errors are fed back to the model, not raised
            result = {"error": str(exc)}
        messages.append(
            {"role": "tool", "tool_call_id": tc["id"], "content": _serialize_tool_result(result)}
        )


def _call_with_tools(model: str, messages: list[dict]) -> dict | None:
    """Returns the assistant message, or None if the provider rejected the
    turn outright and a corrective note was appended for a retry."""
    for attempt in range(MAX_MALFORMED_RETRIES):
        try:
            response = llm_client.call(model, messages, tools=tool_specs.TOOL_SCHEMAS, tool_choice="auto")
            return response["choices"][0]["message"]
        except BadRequestError as exc:
            if attempt == MAX_MALFORMED_RETRIES - 1:
                raise
            messages.append(
                {
                    "role": "user",
                    "content": (
                        f"Your last response was rejected: {exc} "
                        f"Only these exact tool names exist: {VALID_TOOL_NAMES}. "
                        "Try again."
                    ),
                }
            )
    return None


def _summarize_investigation(messages: list[dict]) -> str:
    lines = []
    for m in messages:
        if m["role"] == "assistant" and m.get("tool_calls"):
            for tc in m["tool_calls"]:
                lines.append(f"queried {tc['function']['name']}({tc['function']['arguments']})")
        elif m["role"] == "tool":
            lines.append(f"result: {m['content']}")
    return "\n".join(lines) if lines else "no tool calls were made"


def run_tool_loop(
    incident_id: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    final_instruction: str,
    max_tool_calls: int = 6,
) -> tuple[dict, list[dict]]:
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]

    for _ in range(max_tool_calls):
        message = _call_with_tools(model, messages)
        if message is None:
            continue
        tool_calls = message.get("tool_calls") or []
        if not tool_calls:
            break
        _dispatch_all(incident_id, messages, tool_calls)

    # Rebuilt as plain text, not the original messages list, on purpose,
    # a real tool_calls shaped message in history is what primed the model
    # to keep emitting tool calls no matter what this turn's request said.
    # The original system and user prompts are preserved here so a zero
    # tool stage like triage still gets its real, incident specific
    # question instead of a generic one identical across every incident.
    evidence = _summarize_investigation(messages)
    final_messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
        {"role": "assistant", "content": f"Investigation notes.\n{evidence}"},
        {"role": "user", "content": final_instruction},
    ]

    for attempt in range(MAX_JSON_RETRIES):
        response = llm_client.call(model, final_messages, temperature=0.0)
        text = llm_client.extract_text(response)
        try:
            result = json.loads(text)
            return result, messages + final_messages + [{"role": "assistant", "content": text}]
        except json.JSONDecodeError:
            final_messages.append({"role": "assistant", "content": text})
            final_messages.append(
                {"role": "user", "content": "That was not valid JSON. " + final_instruction}
            )

    raise RuntimeError(f"model would not produce valid JSON after {MAX_JSON_RETRIES} attempts")
