"""Show disagreements: hidden by default, one judge call only on click, cached, and never a crash."""
import json

import pytest

import infinity

AppTest = pytest.importorskip("streamlit.testing.v1").AppTest
TWO = {"mind": "221 = 13 x 17, so not prime", "power": "221 is prime"}


def judge_reply(monkeypatch, reply=None, error=None):
    """Fake the soul call; returns the list of prompts it was asked."""
    asked = []

    def fake(stone, prompt, config=None, write=None, _retried=False, **kw):
        asked.append((stone, prompt))
        if error:
            raise error
        return reply, "groq/judge", False
    monkeypatch.setattr(infinity, "ask_detail", fake)
    return asked


def test_claims_table_and_agreement_level(monkeypatch):
    asked = judge_reply(monkeypatch, "ok " + json.dumps({"claims": [
        {"claim": "221 is not prime", "agree": ["mind"], "disagree": ["power"]},
        {"claim": "221 = 13 x 17", "agree": ["mind", "nonsense"], "disagree": []}]}))
    result = infinity.disagreements("Is 221 prime?", TWO, {"stones": {}})
    assert [s for s, _ in asked] == ["soul"] and TWO["power"] in asked[0][1]
    assert result["claims"][0] == {"claim": "221 is not prime", "agree": ["mind"], "disagree": ["power"], "silent": []}
    assert result["claims"][1]["silent"] == ["power"]  # unknown stone names are dropped
    assert result["agreement"] == "mixed"
    assert "Agreement: mixed" in infinity.disagreements_text(result)


def test_single_stone_makes_no_call(monkeypatch):
    asked = judge_reply(monkeypatch, "{}")
    assert infinity.disagreements("q", {"mind": "x"}) == {"error": "Not available: only one stone answered"}
    assert asked == []


@pytest.mark.parametrize("reply, error", [("not json", None), (None, SystemExit("no provider"))])
def test_failure_gives_a_short_message(monkeypatch, reply, error):
    judge_reply(monkeypatch, reply, error)
    assert infinity.disagreements("q", TWO, {"stones": {}})["error"].startswith("Could not check disagreements")


def test_demo_mode_makes_no_call(monkeypatch):
    asked = judge_reply(monkeypatch, "{}")
    monkeypatch.setenv("INFINITY_DEMO", "1")
    assert infinity.disagreements("q", TWO)["claims"] and asked == []


def test_judge_no_longer_writes_a_disagreement_line(monkeypatch):
    prompts = []
    monkeypatch.setattr(infinity, "route", lambda q, c, *a: [("mind", "r"), ("power", "r")])
    monkeypatch.setattr(infinity, "try_ask", lambda s, p, c, **kw: prompts.append(p) or ("x", "m", False))
    result = infinity.council("q", {"stones": {}})
    assert "Disagreement" not in prompts[-1] and result["answers"] == {"mind": "x", "power": "x"}


def live_app(keys=None):
    """The page in live mode, as after a visitor pasted keys (demo mode is the default)."""
    at = AppTest.from_file("../app.py", default_timeout=60)
    at.session_state["api_keys"] = keys or {"GROQ_API_KEY": "k" * 12}
    at.session_state["who"] = "visitor"
    return at.run()


def page(monkeypatch, answers):
    monkeypatch.setattr(infinity, "council", lambda q, c, **kw: {
        "answer": "merged [mind]", "receipts": [], "routes": [(s, "r") for s in answers], "text": "",
        "question": q, "answers": answers})
    at = live_app()
    at.chat_input[0].set_value("Is 221 prime?").run()
    return at


def dis_button(at, label="Show disagreements"):
    return next(b for b in at.button if b.label == label)


def test_page_hides_disagreements_and_caches_the_call(monkeypatch):
    calls = []
    monkeypatch.setattr(infinity, "disagreements", lambda q, a, c=None: calls.append(q) or {
        "agreement": "low", "claims": [{"claim": "prime?", "agree": ["mind"], "disagree": ["power"], "silent": []}]})
    at = page(monkeypatch, TWO)
    shown = lambda: " ".join(m.value for m in at.markdown)
    assert not at.exception and calls == [] and 'class="ia-dis"' not in shown() and "Agreement" not in shown()
    dis_button(at).click().run()
    assert calls == ["Is 221 prime?"] and "Agreement: low" in shown() and "merged" in shown()
    dis_button(at, "Hide").click().run()
    assert 'class="ia-dis"' not in shown()
    dis_button(at).click().run()
    assert calls == ["Is 221 prime?"] and "Agreement: low" in shown()  # second show: from the cache


def test_page_single_stone_and_failure_keep_the_answer(monkeypatch):
    asked = judge_reply(monkeypatch, error=RuntimeError("down"))
    at = page(monkeypatch, {"mind": "x"})
    assert not any(b.label == "Show disagreements" for b in at.button) and asked == []  # one stone: no button
    at = page(monkeypatch, TWO)
    dis_button(at).click().run()
    text = " ".join(m.value for m in at.markdown)
    assert not at.exception and "Could not check disagreements" in text and "merged" in text


def test_cli_flag_prints_the_table(monkeypatch, capsys):
    monkeypatch.setattr(infinity, "load_config", lambda paid=True: {"stones": {}})
    monkeypatch.setattr(infinity, "council", lambda q, c, write=None, attachments=None: {"question": q, "answers": TWO})
    monkeypatch.setenv("INFINITY_DEMO", "1")
    infinity.main(["council", "q"])
    assert "Agreement" not in capsys.readouterr().out  # off by default
    infinity.main(["council", "q", "--disagreements"])
    assert "Agreement: mixed" in capsys.readouterr().out
