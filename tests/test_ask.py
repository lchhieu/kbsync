from types import SimpleNamespace as NS

import pytest

import ask


def test_prefix_is_identical_across_questions(monkeypatch):
    monkeypatch.delenv("OPENAI_PROMPT_CACHE_KEY", raising=False)
    monkeypatch.delenv("OPENAI_PROMPT_CACHE_RETENTION", raising=False)
    a = ask.build_request("How do I add a YouTube video?", "vs_1", "m")
    b = ask.build_request("How does caching work?", "vs_1", "m")
    for field in ("model", "instructions", "tools", "prompt_cache_key"):
        assert a[field] == b[field]
    assert a["prompt_cache_key"] == "optibot-v1"
    assert "prompt_cache_retention" not in a


def test_cache_options_from_env(monkeypatch):
    monkeypatch.setenv("OPENAI_PROMPT_CACHE_KEY", "")
    monkeypatch.setenv("OPENAI_PROMPT_CACHE_RETENTION", "24h")
    assert ask.cache_options() == {"prompt_cache_retention": "24h"}
    monkeypatch.setenv("OPENAI_PROMPT_CACHE_RETENTION", "forever")
    with pytest.raises(ValueError):
        ask.cache_options()


def test_chat_turn_chains_previous_response():
    req = ask.build_request("and on Android?", "vs_1", "m", previous_response_id="resp_1")
    assert req["previous_response_id"] == "resp_1"


def test_usage_line_reports_cached_share():
    usage = NS(input_tokens=2000, output_tokens=100, total_tokens=2100,
               input_tokens_details=NS(cached_tokens=1536))
    assert ask.usage_line(usage) == "usage: input=2000 cached=1536 (77%) output=100 total=2100"
