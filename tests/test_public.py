"""The public page: demo mode by default, visitor keys per session, owner keys only behind the password."""
import pytest

import infinity

AppTest = pytest.importorskip("streamlit.testing.v1").AppTest


@pytest.fixture
def offline(monkeypatch):
    """Any call to an AI service or the web fails the test."""
    def no_call(*a, **kw):
        raise AssertionError("a service was called")
    for name in ("completion", "image_generation"):
        monkeypatch.setattr(infinity.litellm, name, no_call)
    monkeypatch.setattr(infinity.requests, "get", no_call)
    monkeypatch.setattr(infinity.requests, "post", no_call)
    monkeypatch.setattr(infinity, "council", no_call)


def text_of(at):
    return " ".join(m.value for m in at.markdown) + " ".join(c.value for c in at.caption)


def test_demo_mode_is_the_default_and_calls_nothing(offline, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "owner-key-123456")  # the owner's key is set, but must not be used
    at = AppTest.from_file("../app.py", default_timeout=60).run()
    assert "Demo mode" in text_of(at)
    at.chat_input[0].set_value("Write a python function").run()
    assert not at.exception
    page = text_of(at)
    assert "Sample answer" in page and "no service called" in page
    assert "owner-key-123456" not in page


def test_visitor_keys_switch_to_live_and_are_never_shown(monkeypatch):
    seen = []
    monkeypatch.setattr(infinity, "council", lambda q, c, **kw: seen.append(c["keys"]) or {
        "answer": "[mind] real", "receipts": [], "routes": [("mind", "r")], "text": ""})
    at = AppTest.from_file("../app.py", default_timeout=60).run()
    at.text_input(key="in_GROQ_API_KEY").input("visitor-key-987654")
    next(b for b in at.button if b.label == "Use these keys").click().run()
    assert at.session_state["who"] == "visitor"
    at.chat_input[0].set_value("hi").run()
    assert seen == [{"GROQ_API_KEY": "visitor-key-987654"}]
    assert "visitor-key-987654" not in text_of(at) and "Demo mode" not in text_of(at)
    next(b for b in at.button if b.label.startswith("Forget keys")).click().run()
    assert "Demo mode" in text_of(at) and "api_keys" not in at.session_state


def test_owner_keys_need_the_password(monkeypatch):
    monkeypatch.setenv("DEMO_PASSWORD", "correct-horse")
    monkeypatch.setenv("GROQ_API_KEY", "owner-key-123456")
    at = AppTest.from_file("../app.py", default_timeout=60).run()
    password = next(t for t in at.text_input if t.label == "Password")
    password.input("wrong")
    next(b for b in at.button if b.label == "Unlock").click().run()
    assert "who" not in at.session_state and any("Wrong password" in e.value for e in at.error)
    next(t for t in at.text_input if t.label == "Password").input("correct-horse")
    next(b for b in at.button if b.label == "Unlock").click().run()
    assert at.session_state["who"] == "owner" and at.session_state["api_keys"]["GROQ_API_KEY"] == "owner-key-123456"


def test_no_password_set_means_no_owner_unlock(monkeypatch):
    monkeypatch.delenv("DEMO_PASSWORD", raising=False)
    at = AppTest.from_file("../app.py", default_timeout=60).run()
    assert not any(t.label == "Password" for t in at.text_input)


def test_live_questions_are_rate_limited(monkeypatch):
    seen = []
    monkeypatch.setattr(infinity, "council", lambda q, c, **kw: seen.append(q) or {
        "answer": "[mind] ok", "receipts": [], "routes": [("mind", "r")], "text": ""})
    at = AppTest.from_file("../app.py", default_timeout=60)
    at.session_state["api_keys"], at.session_state["who"] = {"GROQ_API_KEY": "k" * 12}, "visitor"
    at.run()
    at.chat_input[0].set_value("one").run()
    at.chat_input[0].set_value("two").run()  # straight after: must wait
    assert seen == ["one"] and any("wait" in w.value for w in at.warning)


def test_engine_uses_the_callers_keys_not_the_environment(monkeypatch, capsys):
    monkeypatch.setenv("GROQ_API_KEY", "env-key-0000000")
    used, status = [], []

    def fake(**kw):
        used.append(kw["api_key"])
        kw["mock_response"] = "fine"
        return real(**kw)
    real = infinity.litellm.completion
    monkeypatch.setattr(infinity.litellm, "completion", fake)
    stones = {"stones": {"mind": [{"model": "groq/openai/gpt-oss-120b", "key": "GROQ_API_KEY"}]}}
    cfg = {**stones, "keys": {"GROQ_API_KEY": "visitor-key-111"}, "on_status": status.append}
    assert infinity.ask("mind", "hi", cfg) == "fine" and used == ["visitor-key-111"]
    assert status and status[-1].startswith("[ok] mind") and capsys.readouterr().err == ""  # nothing on shared stderr
    with pytest.raises(SystemExit):  # keys given but none for Groq: skipped, never the env key
        infinity.ask("mind", "hi", {**stones, "keys": {}, "on_status": status.append})
    assert used == ["visitor-key-111"]


def test_redact_hides_visitor_keys():
    assert "visitor-key-111" not in infinity.redact("bad key visitor-key-111", {"keys": {"X": "visitor-key-111"}})


def test_demo_upload_shows_a_preview_and_sends_nothing(offline):
    at = AppTest.from_file("../app.py", default_timeout=60).run()
    at.chat_input[0].upload("notes.txt", b"hello from the file", "text/plain").set_value("summarise").run()
    page = text_of(at)
    assert "notes.txt" in page and "hello from the file" in page and "not sent to any AI service" in page
    next(b for b in at.button if b.label == "Send").click().run()
    assert not at.exception and "1 attached file" in text_of(at)


def test_demo_upload_still_checks_the_content(offline):
    at = AppTest.from_file("../app.py", default_timeout=60).run()
    at.chat_input[0].upload("fake.png", b"%PDF-1.4 not a picture", "image/png").set_value("look").run()
    assert any("content is not" in e.value for e in at.error)


def test_demo_disagreements_use_the_sample_table(offline):
    at = AppTest.from_file("../app.py", default_timeout=60).run()
    at.chat_input[0].set_value("Is 221 prime?").run()
    next(b for b in at.button if b.label == "Show disagreements").click().run()
    assert not at.exception and "Agreement: mixed" in text_of(at)
