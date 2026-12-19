"""Offline council test: mocked stone answers, one stone with no working provider."""
import litellm

import infinity

CONFIG = {"stones": {
    "mind": [{"model": "groq/mind-model", "key": "GROQ_API_KEY"}],
    "power": [{"model": "groq/power-model", "key": "GROQ_API_KEY"}],  # will fail
    "soul": [{"model": "openrouter/judge-bad", "key": "OPENROUTER_API_KEY"},  # fails, so judge falls back
             {"model": "openrouter/judge-model", "key": "OPENROUTER_API_KEY"}],
}}

MOCKS = {
    "groq/mind-model": "Use a loop.",
    "groq/power-model": litellm.RateLimitError("limit reached", llm_provider="groq", model="power"),
    "openrouter/judge-bad": litellm.AuthenticationError("bad key", llm_provider="openrouter", model="judge"),
    "openrouter/judge-model": "Reverse the string with a loop. [mind]",
}


def test_council_tags_receipts_and_skips_failed_stone(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "fake-key-1")
    monkeypatch.setenv("OPENROUTER_API_KEY", "fake-key-2")
    monkeypatch.setattr(infinity, "ollama_ready", lambda m: False)
    monkeypatch.setattr(infinity.time, "sleep", lambda s: None)
    monkeypatch.setattr(infinity, "route", lambda q, c, *a: [(s, "keyword rule") for s in infinity.pick_stones(q)])
    real = litellm.completion
    monkeypatch.setattr(infinity.litellm, "completion", lambda **kw: real(**kw, mock_response=MOCKS[kw["model"]]))

    out = infinity.council("How do I reverse a string in Python code?", CONFIG)["text"]

    assert "[mind]" in out
    assert "Who gave what:" in out
    assert "- mind: groq/mind-model (first choice)" in out
    assert "- power: skipped, no working provider" in out
    assert "- soul (judge): openrouter/judge-model (fallback used)" in out
    assert "fake-key" not in out
    assert "time" not in infinity.pick_stones("How do I reverse a string in Python code?")
    assert infinity.pick_stones("What is the latest news?") == ["mind", "time"]


def test_council_prints_only_complete_answers(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "fake-key-1")
    monkeypatch.setenv("OPENROUTER_API_KEY", "fake-key-2")
    monkeypatch.setattr(infinity, "ollama_ready", lambda m: False)
    monkeypatch.setattr(infinity.time, "sleep", lambda s: None)
    monkeypatch.setattr(infinity, "route", lambda q, c, *a: [(s, "keyword rule") for s in infinity.pick_stones(q)])
    real = litellm.completion
    monkeypatch.setattr(infinity.litellm, "completion", lambda **kw: real(**kw, mock_response=MOCKS[kw["model"]]))
    chunks = []
    out = infinity.council("How do I reverse a string in Python code?", CONFIG, write=chunks.append)["text"]
    # the judge's answer streams from the provider in many pieces, but council prints it once, complete
    assert chunks[0] == MOCKS["openrouter/judge-model"]
    assert len(chunks) == 2 and chunks[1].lstrip().startswith("Who gave what:")
    assert "".join(chunks).strip() == out.strip()
