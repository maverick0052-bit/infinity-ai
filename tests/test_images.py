"""Making pictures: the keyless Pollinations fallback and the keyword rule (no network)."""
import pytest

import infinity

PROVIDER = {"model": "pollinations/flux", "api_base": "https://image.example/prompt"}


class Reply:
    def __init__(self, content_type, content=b"\xff\xd8\xffjpeg"):
        self.headers, self.content = {"content-type": content_type}, content

    def raise_for_status(self):
        pass


def test_picture_stays_in_memory(monkeypatch, tmp_path):
    seen = {}
    monkeypatch.setattr(infinity, "HERE", tmp_path)
    monkeypatch.setattr(infinity.requests, "get", lambda url, **kw: seen.update(url=url, **kw) or Reply("image/jpeg"))
    out = infinity.call(PROVIDER, "a red cube & a blue ball", "reality")
    assert isinstance(out, infinity.Picture) and out.data.startswith(b"\xff\xd8\xff") and out.mime == "image/jpeg"
    assert list(tmp_path.iterdir()) == []  # nothing written to disk
    assert seen["url"].endswith("/a%20red%20cube%20%26%20a%20blue%20ball") and seen["params"]["model"] == "flux"


def test_a_page_instead_of_a_picture_is_a_failure(monkeypatch, tmp_path):
    monkeypatch.setattr(infinity, "HERE", tmp_path)
    monkeypatch.setattr(infinity.requests, "get", lambda url, **kw: Reply("text/html"))
    with pytest.raises(ValueError, match="expected an image"):
        infinity.call(PROVIDER, "cat", "reality")


@pytest.mark.parametrize("q, stones", [("Draw a picture of a cat", ["reality"]),
                                       ("make a logo for my bakery", ["reality"]),
                                       ("What is in this image?", ["mind"])])
def test_keyword_rule_picks_reality_for_pictures(q, stones):
    assert infinity.pick_stones(q) == stones


def test_reality_has_a_working_provider_in_config():
    assert infinity.load_config(paid=False)["stones"]["reality"][0]["model"] == "pollinations/flux"


def test_throttled_reply_is_retried(monkeypatch, tmp_path):
    replies = [Reply("text/plain"), Reply("image/jpeg")]
    replies[0].status_code = 402
    monkeypatch.setattr(infinity, "HERE", tmp_path)
    monkeypatch.setattr(infinity.time, "sleep", lambda s: None)
    monkeypatch.setattr(infinity.requests, "get", lambda url, **kw: replies.pop(0))
    assert isinstance(infinity.call(PROVIDER, "cat", "reality"), infinity.Picture) and not replies


def test_page_shows_only_the_picture_with_a_download_button(monkeypatch, tmp_path):
    from streamlit.testing.v1 import AppTest
    import io
    from PIL import Image
    png = io.BytesIO()
    Image.new("RGB", (8, 8), "red").save(png, "PNG")
    picture = infinity.Picture(png.getvalue(), "image/png")
    monkeypatch.setattr(infinity, "council", lambda q, c, **kw: {
        "answer": "[reality] Picture ready", "receipts": [], "routes": [("reality", "r")], "text": "",
        "question": q, "answers": {"reality": picture}})
    at = AppTest.from_file("../app.py", default_timeout=60)
    at.session_state["api_keys"], at.session_state["who"] = {"GROQ_API_KEY": "k" * 12}, "visitor"
    at.run()
    at.chat_input[0].set_value("Draw a cat").run()
    assert not at.exception and len(at.get("image")) == 1 and len(at.get("download_button")) == 1
    assert not any("Picture ready" in m.value or m.value.startswith('<div class="ia-answer"') for m in at.markdown)  # no extra text
    assert not any(b.label == "Show disagreements" for b in at.button)


def test_picture_request_asks_reality_only(monkeypatch):
    asked = []
    monkeypatch.setattr(infinity, "route", lambda q, c, *a: [("mind", "r"), ("reality", "picture")])
    monkeypatch.setattr(infinity, "try_ask", lambda s, p, c, **kw: asked.append(s) or ("x", "m", False))
    assert [s for s, _ in infinity.council("draw a boy", {"stones": {}})["routes"]] == ["reality"] and asked == ["reality"]


def test_router_never_offers_soul_as_an_answer(monkeypatch):
    prompts = []
    monkeypatch.setattr(infinity, "ask_detail", lambda s, p, c, **kw: prompts.append(p) or ('{"stones": []}', "m", False))
    infinity.route("q", {"stones": {"mind": [{}], "soul": [{}], "reality": [{}]}})
    assert "- soul:" not in prompts[0] and "- reality:" in prompts[0]


def test_cli_saves_a_picture_only_with_out(monkeypatch, tmp_path, capsys):
    picture = infinity.Picture(b"img", "image/jpeg")
    monkeypatch.setattr(infinity, "load_config", lambda paid=True: {"stones": {}})
    monkeypatch.setattr(infinity, "ask", lambda *a, **kw: picture)
    monkeypatch.chdir(tmp_path)
    infinity.main(["ask", "reality", "a cat"])
    assert "Add --out" in capsys.readouterr().out and list(tmp_path.iterdir()) == []
    infinity.main(["ask", "reality", "a cat", "--out", "cat.jpg"])
    assert (tmp_path / "cat.jpg").read_bytes() == b"img"
