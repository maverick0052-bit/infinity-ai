"""Smoke test: the web page loads without crashing and sends nothing to any provider on load."""
import re

import pytest

import infinity

AppTest = pytest.importorskip("streamlit.testing.v1").AppTest


def live_app(keys=None):
    """The page in live mode, as after a visitor pasted keys (demo mode is the default)."""
    at = AppTest.from_file("../app.py", default_timeout=60)
    at.session_state["api_keys"] = keys or {"GROQ_API_KEY": "k" * 12}
    at.session_state["who"] = "visitor"
    return at.run()


def test_app_loads_without_calls(monkeypatch):
    def no_calls(**kw):
        raise AssertionError("the page called a provider while loading")
    monkeypatch.setattr(infinity.litellm, "completion", no_calls)
    at = AppTest.from_file("../app.py", default_timeout=60).run()
    assert not at.exception
    assert any("Infinity AI" in m.value for m in at.markdown)


def test_app_answers_with_mocked_council(monkeypatch):
    monkeypatch.setattr(infinity, "council", lambda q, c, **kw: {
        "answer": "[mind] ### Plan\n- Lists\n  + mutable\n1. step\n\nUse a loop [mind] <script>x</script>\n\n```python\ndef f():\n\n    return 1\n```\n\n    indented",
        "receipts": ["- mind: groq/m (first choice)"],
        "routes": [("mind", "logic")], "text": ""})
    at = live_app()
    at.chat_input[0].set_value("How do I reverse a string?").run()
    assert not at.exception
    page = " ".join(m.value for m in at.markdown)
    assert "Plan</h4>" in page and "<ul><li>Lists<ul><li>mutable</li></ul></li></ul><ol><li>step" in page and "[mind]</span>" in page and "&lt;script&gt;" in page and "<script>" not in page
    assert "- mind: groq/m (first choice)" in page
    answer = next(m.value for m in at.markdown if m.value.startswith('<div class="ia-answer"'))
    assert "\n" not in answer and "def f():&#10;&#10;    return 1" in answer  # one HTML block, no markdown inside


def test_gauntlet_follows_the_status_lines(monkeypatch):
    def fake_council(q, c, **kw):
        for line in ["[ok] soul: answered by groq/r (1.0s)", "[route] router picked: mind (logic); power (code)",
                     "[fail] power: groq/p (0.5s): RateLimitError", "[ok] power: answered by or/p (1.0s)",
                     "[ok] mind: answered by groq/m (1.0s)", "[ok] soul: answered by groq/j (1.0s)"]:
            c["on_status"](line)
        return {"answer": "x [mind] [power]", "receipts": [], "routes": [("mind", "logic"), ("power", "code")], "text": ""}
    monkeypatch.setattr(infinity, "council", fake_council)
    at = live_app()
    at.chat_input[0].set_value("q").run()
    assert not at.exception
    stage = next(m.value for m in at.markdown if m.value.startswith("<section class=\"ia-gauntlet"))
    states = dict(re.findall(r'<p class="ia-name">(\w+)</p>.*?<p class="ia-state">([^<]+)</p>', stage))
    assert states == {"Mind": "Answered", "Power": "Answered", "Time": "Not needed", "Space": "Not needed",
                      "Reality": "Not needed", "Soul": "Merged answers"}
    assert at.status[0].label.startswith("Done in")
    trace = next(m.value for m in at.markdown if m.value.startswith('<ol class="ia-trace"'))
    steps = re.findall(r'<span class="ia-step-text">([^<]+)</span>', trace)
    assert steps == ["Router read the question", "Router chose mind, power", "Power: service failed, trying the next one",
                     "Power answered", "Mind answered", "Judge answered"]


def test_chat_keeps_turns_until_new_chat(monkeypatch):
    monkeypatch.setattr(infinity, "council", lambda q, c, **kw: {
        "answer": f"answer to {q} [mind]", "receipts": [], "routes": [("mind", "logic")], "text": ""})
    at = live_app()
    at.chat_input[0].set_value("first").run()
    at.session_state["asked_at"] = []  # skip the 5-second wait between questions
    at.chat_input[0].set_value("second").run()
    assert not at.exception
    page = " ".join(m.value for m in at.markdown)
    assert "answer to first" in page and "answer to second" in page
    assert [s.label[:7] for s in at.status] == ["Done in", "Done in"]
    next(b for b in at.button if b.label == "New chat").click().run()
    assert not at.status and "answer to first" not in " ".join(m.value for m in at.markdown)


def test_files_from_the_plus_button_wait_for_send(monkeypatch):
    seen = []
    monkeypatch.setattr(infinity, "council", lambda q, c, **kw: seen.append(kw) or {
        "answer": "ok [space]", "receipts": [], "routes": [("space", "files")], "text": ""})
    monkeypatch.setattr(infinity, "ollama_ready", lambda m: False)
    at = live_app({"OPENROUTER_API_KEY": "k" * 12})
    at.chat_input[0].upload("fake.png", b"%PDF-1.4 not a picture", "image/png").set_value("look").run()
    assert not seen and any("content is not" in e.value for e in at.error)  # rejected by content, nothing sent
    at.chat_input[0].upload("notes.txt", b"hello", "text/plain").set_value("summarise").run()
    notice = " ".join(m.value for m in at.markdown if "will be sent to" in m.value)
    assert "nemotron-3.5-super-vl" in notice and not seen  # shown first, not sent yet
    next(b for b in at.button if b.label == "Send").click().run()
    assert not at.exception and len(seen) == 1 and seen[0]["attachments"][0].text == "hello"


def test_drawn_gems_are_one_line_svg_for_every_stone():
    import gems
    for stone in gems.CUTS:
        svg = gems.gem_svg(stone, "#2E86DE")
        assert svg.startswith('<svg class="ia-gem"') and svg.endswith("</svg>") and "\n" not in svg
