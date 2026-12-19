"""Offline Stage 4 tests: smart routing and private mode (LiteLLM mock answers, no network)."""
import litellm
import pytest

import infinity

CONFIG = {"stones": {
    "mind": [{"model": "groq/mind", "key": "GROQ_API_KEY", "trains_on_free_data": False}],
    "power": [{"model": "groq/power", "key": "GROQ_API_KEY", "trains_on_free_data": "unknown"}],
    "time": [{"model": "gemini/time", "key": "GROQ_API_KEY", "trains_on_free_data": True}],
    "space": [{"model": "groq/space", "key": "GROQ_API_KEY"}],  # no mark = unknown
    "soul": [{"model": "groq/soul", "key": "GROQ_API_KEY", "trains_on_free_data": False}],
}}


@pytest.fixture
def mock(monkeypatch):
    """mock(answers): each model returns answers[model] (text, or an exception). Returns the list of calls."""
    monkeypatch.setenv("GROQ_API_KEY", "fake-key-1")
    monkeypatch.setattr(infinity, "ollama_ready", lambda m: False)
    monkeypatch.setattr(infinity.time, "sleep", lambda s: None)
    real, calls = litellm.completion, []

    def setup(answers):
        def fake(**kw):
            calls.append((kw["model"], kw["messages"][0]["content"]))
            answer = answers[kw["model"]]
            return real(**kw, mock_response=answer(kw) if callable(answer) else answer)
        monkeypatch.setattr(infinity.litellm, "completion", fake)
        return calls
    return setup


def soul(router_reply, judge_reply="merged [mind] [power]"):
    return lambda kw: router_reply if "Which of these stones" in kw["messages"][0]["content"] else judge_reply


def test_router_picks_stones_with_reasons(mock):
    mock({"groq/soul": soul('Sure: {"stones": [{"stone": "power", "reason": "needs code"},'
                            ' {"stone": "nope", "reason": "x"}, {"stone": "mind", "reason": "logic"}]}')})
    assert infinity.route("anything", CONFIG) == [("power", "needs code"), ("mind", "logic")]


def test_router_keeps_at_most_three(mock):
    picks = ",".join(f'{{"stone": "{s}", "reason": "r"}}' for s in ["mind", "power", "time", "space"])
    mock({"groq/soul": soul('{"stones": [' + picks + "]}")})
    assert [s for s, _ in infinity.route("q", CONFIG)] == ["mind", "power", "time"]


def test_router_failure_uses_keyword_rule(mock, capsys):
    mock({"groq/soul": soul("I think mind and power.")})  # not JSON
    assert infinity.route("Fix this Python bug", CONFIG) == [("mind", "keyword rule"), ("power", "keyword rule")]
    assert "keyword rule picked: mind, power" in capsys.readouterr().err


def test_one_stone_skips_the_council(mock):
    calls = mock({"groq/soul": soul('{"stones": [{"stone": "mind", "reason": "maths only"}]}'),
                  "groq/mind": "221 = 13 x 17"})
    out = infinity.council("Is 221 prime?", CONFIG)
    assert out["answer"] == "[mind] 221 = 13 x 17"
    assert out["routes"] == [("mind", "maths only")]
    assert [m for m, _ in calls] == ["groq/soul", "groq/mind"]  # router + one stone, no judge call
    assert "soul (judge)" not in out["text"]


def test_two_stones_use_the_judge(mock):
    calls = mock({"groq/soul": soul('{"stones": [{"stone": "mind", "reason": "a"}, {"stone": "power", "reason": "b"}]}'),
                  "groq/mind": "m", "groq/power": "p"})
    out = infinity.council("q", CONFIG)
    assert out["answer"] == "merged [mind] [power]"
    assert len(calls) == 4 and "- soul (judge): groq/soul (first choice)" in out["text"]


def test_private_only_keeps_false_and_prints_skipped(capsys):
    private = infinity.private_only(CONFIG)
    assert private["stones"]["mind"] == CONFIG["stones"]["mind"]
    assert private["stones"]["power"] == private["stones"]["time"] == private["stones"]["space"] == []
    err = capsys.readouterr().err
    assert "skipped power: groq/power (trains_on_free_data: unknown)" in err
    assert "skipped time: gemini/time (trains_on_free_data: true)" in err
    assert "skipped space: groq/space (trains_on_free_data: unknown)" in err
    assert CONFIG["stones"]["power"]  # the original config is not changed


def test_private_ask_on_stone_without_private_provider_exits_cleanly(mock):
    calls = mock({})
    with pytest.raises(SystemExit, match="No private provider"):
        infinity.ask("power", "q", infinity.private_only(CONFIG))
    assert calls == []  # nothing was sent anywhere


def test_private_council_skips_stone_without_crashing(mock):
    calls = mock({"groq/soul": soul('{"stones": [{"stone": "mind", "reason": "a"}, {"stone": "power", "reason": "b"}]}'),
                  "groq/mind": "m"})
    out = infinity.council("q", infinity.private_only(CONFIG))
    # power has no private provider, so the router is not even offered it: one stone, no judge
    assert out["routes"] == [("mind", "a")] and out["answer"] == "[mind] m"
    assert {m for m, _ in calls} == {"groq/soul", "groq/mind"}


def test_private_council_keyword_rule_stone_is_skipped(mock):
    mock({"groq/soul": soul("not json", judge_reply="merged [mind]"), "groq/mind": "m"})
    out = infinity.council("Fix this Python bug", infinity.private_only(CONFIG))
    assert "- power: skipped, no working provider ([private]" in out["text"]
