"""Offline Stage 7 tests: the optional paid tier."""
import re

import litellm
import pytest

import infinity


@pytest.fixture
def config_file(tmp_path, monkeypatch):
    def make(enabled):
        text = re.sub(r"paid:\n  enabled: \w+", f"paid:\n  enabled: {'true' if enabled else 'false'}",
                      infinity.CONFIG_FILE.read_text(encoding="utf-8"))
        path = tmp_path / "config.yaml"
        path.write_text(text, encoding="utf-8")
        monkeypatch.setattr(infinity, "CONFIG_FILE", path)
    return make


@pytest.fixture
def calls(monkeypatch):
    for key in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("GROQ_API_KEY", "fake-key-1")
    real, seen = litellm.completion, []

    def fake(**kw):
        seen.append(kw["model"])
        return real(**kw, mock_response=f"from {kw['model']}")
    monkeypatch.setattr(infinity.litellm, "completion", fake)
    return seen


def test_paid_off_by_default(config_file):
    config_file(False)
    assert infinity.load_config() == infinity.load_config(paid=False)
    assert not any(p.get("paid") for ps in infinity.load_config()["stones"].values() for p in ps or [])


def test_paid_on_but_no_paid_keys_changes_nothing(config_file, calls):
    config_file(True)
    assert infinity.load_config()["stones"]["mind"][0]["paid"] is True
    with_paid = infinity.ask_detail("mind", "q", infinity.load_config())
    without = infinity.ask_detail("mind", "q", infinity.load_config(paid=False))
    assert with_paid == without and len(calls) == 2 and calls[0] == calls[1]  # same provider, no paid call


def test_paid_goes_first_and_is_marked(config_file, calls, monkeypatch):
    config_file(True)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "fake-paid-key")
    answer, model, fallback = infinity.ask_detail("mind", "q", infinity.load_config())
    assert model == "anthropic/claude-sonnet-5-5 [PAID]" and not fallback
    assert calls == ["anthropic/claude-sonnet-5-5"]
    assert infinity.read_calls()[0]["model"] == "anthropic/claude-sonnet-5-5"  # log keeps the plain name


def test_paid_kept_in_private_mode_and_never_moved_by_learn(config_file):
    config_file(True)
    private = infinity.private_only(infinity.load_config())
    assert [p["model"] for p in private["stones"]["mind"]] == ["anthropic/claude-sonnet-5-5", "openai/gpt-5.4-mini"]
    assert not any(p.get("paid") for ps in infinity.load_config(paid=False)["stones"].values() for p in ps or [])
