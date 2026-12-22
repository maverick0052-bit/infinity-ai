"""Offline test: the first provider fails on purpose (LiteLLM mock), the second must answer."""
import time

import litellm
import pytest

import infinity

CONFIG = {"stones": {"power": [
    {"model": "groq/openai/gpt-oss-120b", "key": "GROQ_API_KEY"},
    {"model": "openrouter/openrouter/free", "key": "OPENROUTER_API_KEY"},
]}}


@pytest.fixture
def mocked(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "fake-key-1")
    monkeypatch.setenv("OPENROUTER_API_KEY", "fake-key-2")
    real = litellm.completion
    calls = []

    def fake(**kw):
        calls.append(kw["model"])
        if kw["model"].startswith("groq/"):
            kw["mock_response"] = litellm.RateLimitError("limit reached", llm_provider="groq", model=kw["model"])
        else:
            kw["mock_response"] = "answer from the second provider"
        return real(**kw)

    monkeypatch.setattr(infinity.litellm, "completion", fake)
    return calls


def test_falls_back_to_next_provider(mocked):
    assert infinity.ask("power", "hi", CONFIG) == "answer from the second provider"
    assert mocked == ["groq/openai/gpt-oss-120b", "openrouter/openrouter/free"]


def test_missing_key_is_skipped(mocked, monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY")
    assert infinity.ask("power", "hi", CONFIG) == "answer from the second provider"
    assert mocked == ["openrouter/openrouter/free"]


def test_redact_hides_keys(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "secret-123456")
    assert "secret-123456" not in infinity.redact("bad key secret-123456")


def test_waits_and_retries_when_all_limited(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "fake-key-1")
    monkeypatch.setattr(infinity, "ollama_ready", lambda m: False)
    slept = []
    monkeypatch.setattr(infinity.time, "sleep", slept.append)
    real = litellm.completion
    answers = iter([litellm.RateLimitError("limit", llm_provider="groq", model="x"), "answer after waiting"])
    monkeypatch.setattr(infinity.litellm, "completion", lambda **kw: real(**kw, mock_response=next(answers)))
    config = {"stones": {"power": [CONFIG["stones"]["power"][0]]}}
    assert infinity.ask("power", "hi", config) == "answer after waiting"
    assert slept == [60]


def fake_stream(real, text, delay=0, then_raise=None):
    """A real LiteLLM mock stream, optionally slow to start or breaking after the text."""
    def gen():
        time.sleep(delay)
        yield from real(model="gpt-4o-mini", messages=[{"role": "user", "content": "x"}],
                        mock_response=text, stream=True)
        if then_raise:
            raise then_raise
    return gen()


TWO = {"stones": {"power": [
    {"model": "groq/first", "key": "GROQ_API_KEY", "first_token": 0.3},
    {"model": "openrouter/second", "key": "OPENROUTER_API_KEY"},
]}}


def test_first_token_timeout_falls_through(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "fake-key-1")
    monkeypatch.setenv("OPENROUTER_API_KEY", "fake-key-2")
    real = litellm.completion
    called = {}

    def fake(**kw):
        called[kw["model"]] = time.perf_counter() - start
        slow = kw["model"] == "groq/first"
        return fake_stream(real, "slow answer" if slow else "fast answer", delay=3 if slow else 0)
    monkeypatch.setattr(infinity.litellm, "completion", fake)
    start = time.perf_counter()
    answer, model, fallback = infinity.ask_detail("power", "hi", TWO)
    assert (answer, model, fallback) == ("fast answer", "openrouter/second", True)
    assert called["openrouter/second"] < 1.5  # moved on after ~0.3 s instead of waiting 3 s for the slow one


def test_slow_answer_is_not_cut_off_once_tokens_flow(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "fake-key-1")
    real = litellm.completion

    def slow_tokens(**kw):
        for chunk in real(model="gpt-4o-mini", messages=[{"role": "user", "content": "x"}],
                          mock_response="one two three", stream=True):
            time.sleep(0.2)  # whole answer takes longer than the 0.3 s first-token limit
            yield chunk
    monkeypatch.setattr(infinity.litellm, "completion", slow_tokens)
    assert infinity.ask("power", "hi", {"stones": {"power": TWO["stones"]["power"][:1]}}) == "one two three"


def test_stream_breaking_mid_answer_restarts_with_next_provider(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "fake-key-1")
    monkeypatch.setenv("OPENROUTER_API_KEY", "fake-key-2")
    real = litellm.completion
    broken = litellm.APIConnectionError("connection lost", llm_provider="groq", model="groq/first")
    monkeypatch.setattr(infinity.litellm, "completion", lambda **kw: fake_stream(
        real, "half an ans", then_raise=broken) if kw["model"] == "groq/first" else fake_stream(real, "full answer"))
    shown = []
    answer = infinity.ask("power", "hi", TWO, write=shown.append)
    screen = "".join(shown)
    assert answer == "full answer"
    assert "[groq/first failed mid-answer, restarting with next provider]" in screen
    assert screen.endswith("full answer")


def test_daily_limit_skips_provider_once_used_up(monkeypatch, tmp_path):
    monkeypatch.setattr(infinity, "USAGE_FILE", tmp_path / "usage.json")
    monkeypatch.setenv("GEMINI_API_KEY", "fake-key-1")
    monkeypatch.setenv("GROQ_API_KEY", "fake-key-2")
    real = litellm.completion
    calls = []

    def fake(**kw):
        calls.append(kw["model"])
        return real(**kw, mock_response=f"from {kw['model']}")
    monkeypatch.setattr(infinity.litellm, "completion", fake)
    config = {"stones": {
        "mind": [{"model": "gemini/g", "key": "GEMINI_API_KEY", "daily_limit": 2},
                 {"model": "groq/q", "key": "GROQ_API_KEY"}],
        "space": [{"model": "gemini/g", "key": "GEMINI_API_KEY", "daily_limit": 2}],
    }}
    assert infinity.ask("mind", "hi", config) == "from gemini/g"
    assert infinity.ask("space", "hi", config) == "from gemini/g"  # same model: shares the count
    assert infinity.ask("mind", "hi", config) == "from groq/q"  # limit of 2 used up: skipped, not tried
    assert calls == ["gemini/g", "gemini/g", "groq/q"]
