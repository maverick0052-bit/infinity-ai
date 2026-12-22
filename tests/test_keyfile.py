"""Save my keys / Load my keys: an encrypted file the visitor keeps; nothing is stored on the server."""
import json

import pytest

import keyfile

KEYS = {"GROQ_API_KEY": "gsk-test-value-123456", "TAVILY_API_KEY": "tvly-test-value-654321"}
ALLOWED = {"GROQ_API_KEY", "TAVILY_API_KEY"}


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    monkeypatch.setattr(keyfile, "ITERATIONS", 1000)  # the real count is slow on purpose


def test_round_trip_and_no_key_in_the_file():
    data = keyfile.encrypt(KEYS, "correct horse")
    assert all(v.encode() not in data for v in KEYS.values())
    assert keyfile.decrypt(data, "correct horse", ALLOWED) == KEYS


def test_each_file_uses_a_new_salt():
    assert keyfile.encrypt(KEYS, "correct horse") != keyfile.encrypt(KEYS, "correct horse")


def test_wrong_passphrase_gives_a_safe_error():
    data = keyfile.encrypt(KEYS, "correct horse")
    with pytest.raises(keyfile.KeyFileError) as e:
        keyfile.decrypt(data, "wrong horse!", ALLOWED)
    assert "Wrong passphrase" in str(e.value) and "horse" not in str(e.value)


@pytest.mark.parametrize("data", [b"", b"not json", b'{"format": "other"}', b"[1, 2]", b"x" * 20000])
def test_broken_files_are_rejected(data):
    with pytest.raises(keyfile.KeyFileError):
        keyfile.decrypt(data, "correct horse", ALLOWED)


def test_tampered_file_is_rejected():
    box = json.loads(keyfile.encrypt(KEYS, "correct horse"))
    box["token"] = box["token"][:-6] + "AAAAAA"
    with pytest.raises(keyfile.KeyFileError):
        keyfile.decrypt(json.dumps(box).encode(), "correct horse", ALLOWED)


def test_short_passphrase_is_refused():
    with pytest.raises(keyfile.KeyFileError):
        keyfile.encrypt(KEYS, "short")


def test_unknown_key_names_are_dropped():
    data = keyfile.encrypt({**KEYS, "OTHER": "x" * 12}, "correct horse")
    assert keyfile.decrypt(data, "correct horse", {"GROQ_API_KEY"}) == {"GROQ_API_KEY": KEYS["GROQ_API_KEY"]}


def test_page_offers_save_and_demo_meters_show_no_counts():
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file("../app.py", default_timeout=60).run()
    stage = next(m.value for m in at.markdown if m.value.startswith('<section class="ia-gauntlet'))
    assert "today" not in stage and stage.count(">demo</p>") == 6
    at.session_state["api_keys"], at.session_state["who"] = KEYS, "visitor"
    at.run()
    next(t for t in at.text_input if t.label.startswith("Passphrase (8+")).input("correct horse")
    next(b for b in at.button if b.label == "Make keys file").click().run()
    assert not at.exception and at.session_state["keys_file"]
    page = " ".join(m.value for m in at.markdown)
    assert all(v not in page for v in KEYS.values())
