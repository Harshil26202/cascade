"""Thin OpenAI wrapper with a committed disk cache.

Every call is keyed by a hash of its full request. In replay mode
(default) a cache miss is an error, this is what makes `make eval-replay`
reproduce the headline numbers offline with no API key and no cost. In
live mode a miss calls the API and writes the response to the cache for
next time.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path

from dotenv import load_dotenv
from openai import APIStatusError, OpenAI, RateLimitError

load_dotenv()

MAX_RETRIES = 5
RETRY_BACKOFF_S = 12

CACHE_DIR = Path(__file__).resolve().parent.parent / "cache" / "llm_cache"
CACHE_DIR.mkdir(parents=True, exist_ok=True)

REPLAY = os.environ.get("CASCADE_REPLAY", "1") == "1"

PROVIDER = os.environ.get("LLM_PROVIDER", "openai")

MODEL_HEAVY = os.environ.get("CASCADE_MODEL_HEAVY", "gpt-5.6-terra")
MODEL_LIGHT = os.environ.get("CASCADE_MODEL_LIGHT", "gpt-5.6-luna")

_client: OpenAI | None = None


def _get_client() -> OpenAI:
    global _client
    if _client is None:
        if PROVIDER == "groq":
            _client = OpenAI(
                base_url="https://api.groq.com/openai/v1",
                api_key=os.environ["GROQ_API_KEY"],
            )
        else:
            _client = OpenAI()
    return _client


def _cache_key(
    model: str,
    messages: list[dict],
    tools: list[dict] | None,
    temperature: float,
    response_format: dict | None,
) -> str:
    payload = json.dumps(
        {
            "model": model,
            "messages": messages,
            "tools": tools,
            "temperature": temperature,
            "response_format": response_format,
        },
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode()).hexdigest()


def call(
    model: str,
    messages: list[dict],
    tools: list[dict] | None = None,
    tool_choice: str | dict | None = None,
    temperature: float = 0.0,
    response_format: dict | None = None,
) -> dict:
    key = _cache_key(model, messages, tools, temperature, response_format)
    cache_path = CACHE_DIR / f"{key}.json"

    if cache_path.exists():
        return json.loads(cache_path.read_text())

    if REPLAY:
        raise RuntimeError(
            f"cache miss in replay mode for key {key[:12]}..., "
            "run with CASCADE_REPLAY=0 to call the live API and populate the cache"
        )

    client = _get_client()
    kwargs = {"model": model, "messages": messages}
    if tools:
        kwargs["tools"] = tools
        kwargs["tool_choice"] = tool_choice or "auto"
        if PROVIDER == "openai":
            # gpt-5.6-terra rejects function tools together with reasoning_effort
            # on /v1/chat/completions, the documented workaround is reasoning_effort
            # "none". Full reasoning plus tools would need the /v1/responses API,
            # tracked as a follow up experiment, not required to get a working
            # pipeline.
            kwargs["reasoning_effort"] = "none"
    if response_format:
        kwargs["response_format"] = response_format
    if PROVIDER != "openai":
        # gpt-5.6-terra rejects a custom temperature outright, ordinary chat
        # models do not have that restriction, use it for real determinism.
        kwargs["temperature"] = temperature

    response = _create_with_retry(client, kwargs)
    result = response.model_dump()
    cache_path.write_text(json.dumps(result, indent=2))
    return result


def _create_with_retry(client: OpenAI, kwargs: dict):
    """Groq's free tier throttles at 8000 tokens per minute, shared across
    every model, a 429 or a 413 tokens-per-minute error both mean wait and
    retry, not fail."""
    for attempt in range(MAX_RETRIES):
        try:
            return client.chat.completions.create(**kwargs)
        except (RateLimitError, APIStatusError) as exc:
            is_rate_limit = isinstance(exc, RateLimitError) or getattr(exc, "status_code", None) in (
                413,
                429,
            )
            if not is_rate_limit or attempt == MAX_RETRIES - 1:
                raise
            wait_s = RETRY_BACKOFF_S * (attempt + 1)
            print(f"rate limited, waiting {wait_s}s before retry {attempt + 1}/{MAX_RETRIES}")
            time.sleep(wait_s)
    raise RuntimeError("unreachable")


def extract_text(response: dict) -> str:
    return response["choices"][0]["message"].get("content") or ""


def extract_tool_calls(response: dict) -> list[dict]:
    return response["choices"][0]["message"].get("tool_calls") or []
