"""Ask OptiBot from the terminal (same prompt + vector store as the Playground).

    python ask.py "How do I add a YouTube video?"   # one question
    python ask.py --chat                            # multi-turn chat

Prompt caching: OpenAI caches the longest prompt prefix it has seen before
(prompts of 1,024+ tokens). This script keeps the prefix byte-identical on
every call (same instructions, same tool definition, in the same order), sends
a stable `prompt_cache_key` so requests are routed to the same cache, and
prints `cached_tokens` from the usage so you can see the hit rate.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from openai import OpenAI

from app.config import Settings

SYSTEM_PROMPT = (Path(__file__).parent / "prompts" / "system_prompt.txt").read_text(encoding="utf-8")


def cache_options() -> dict:
    """Caching parameters from the environment.

    OPENAI_PROMPT_CACHE_KEY        routing key; one value for all OptiBot traffic (default "optibot-v1").
                                   Change it when the prompt changes, or set "" to disable.
    OPENAI_PROMPT_CACHE_RETENTION  "in_memory" (default, minutes) or "24h" (extended,
                                   only on models that support it).
    """
    opts: dict = {}
    key = os.environ.get("OPENAI_PROMPT_CACHE_KEY", "optibot-v1").strip()
    if key:
        opts["prompt_cache_key"] = key
    retention = os.environ.get("OPENAI_PROMPT_CACHE_RETENTION", "").strip()
    if retention:
        if retention not in {"in_memory", "24h"}:
            raise ValueError("OPENAI_PROMPT_CACHE_RETENTION must be 'in_memory' or '24h'")
        opts["prompt_cache_retention"] = retention
    return opts


def build_request(question: str, vector_store_id: str, model: str, previous_response_id: str | None = None) -> dict:
    """The Responses API request. Static parts first and identical every time,
    so they form a cacheable prefix; only the user turn varies."""
    request = {
        "model": model,
        "instructions": SYSTEM_PROMPT,
        "tools": [{"type": "file_search", "vector_store_ids": [vector_store_id], "max_num_results": 8}],
        "input": question,
        **cache_options(),
    }
    if previous_response_id:
        # Earlier turns are replayed server-side ahead of this one: in a chat
        # they make up most of the prompt and are what the cache saves.
        request["previous_response_id"] = previous_response_id
    return request


def usage_line(usage) -> str:
    if usage is None:
        return "usage: n/a"
    details = getattr(usage, "input_tokens_details", None)
    cached = getattr(details, "cached_tokens", 0) or 0
    pct = 100 * cached / usage.input_tokens if usage.input_tokens else 0
    return (
        f"usage: input={usage.input_tokens} cached={cached} ({pct:.0f}%) "
        f"output={usage.output_tokens} total={usage.total_tokens}"
    )


def ask(client: OpenAI, settings: Settings, model: str, question: str, previous_id: str | None = None):
    response = client.responses.create(**build_request(question, settings.vector_store_id, model, previous_id))
    print(response.output_text)
    print(f"\n[{usage_line(response.usage)}]", file=sys.stderr)
    return response


def main() -> int:
    parser = argparse.ArgumentParser(description="Ask OptiBot")
    parser.add_argument("question", nargs="*", help='default: "How do I add a YouTube video?"')
    parser.add_argument("--chat", action="store_true", help="multi-turn chat; earlier turns are cached")
    args = parser.parse_args()

    settings = Settings.from_env()
    if not settings.openai_api_key or not settings.vector_store_id:
        print("Set OPENAI_API_KEY and VECTOR_STORE_ID first", file=sys.stderr)
        return 2
    client = OpenAI(api_key=settings.openai_api_key)
    model = os.environ.get("OPENAI_MODEL", "gpt-5.4-mini")

    if not args.chat:
        ask(client, settings, model, " ".join(args.question) or "How do I add a YouTube video?")
        return 0

    previous_id = None
    print("OptiBot chat. Empty line or Ctrl-D to quit.")
    while True:
        try:
            question = input("\nyou> ").strip()
        except EOFError:
            break
        if not question:
            break
        previous_id = ask(client, settings, model, question, previous_id).id
    return 0


if __name__ == "__main__":
    sys.exit(main())
