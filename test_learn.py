"""Offline Stage 6 tests: call log, judge scores and the learn command, with mocked logs."""
import shutil
import time

import litellm

import infinity


def fill_log(rows):
    """rows: (stone, model, ok, first_token, score) -> written to the (temporary) log."""
    for stone, model, ok, first, score in rows:
        infinity.log_call(stone, {"model": model}, ok, first, 1.0)
        if score:
            infinity.log_score(stone, model, score)


def test_calls_are_logged_with_provider_and_first_token(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "fake-key-1")
    real = litellm.completion
    monkeypatch.setattr(infinity.litellm, "completion", lambda **kw: real(**kw, mock_response=(
        litellm.RateLimitError("limit", llm_provider="groq", model="x") if "bad" in kw["model"] else "hi")))
    config = {"stones": {"mind": [{"model": "groq/bad", "key": "GROQ_API_KEY"},
                                  {"model": "openai/x", "api_base": "https://api.kilo.ai/api/gateway"}]}}
    infinity.ask("mind", "q", config)
    rows = infinity.read_calls()
    assert [(r["stone"], r["provider"], r["model"], r["ok"]) for r in rows] == [
        ("mind", "groq", "groq/bad", 0), ("mind", "api.kilo.ai", "openai/x", 1)]
    assert rows[1]["first_token"] is not None and rows[0]["score"] is None


def test_judge_scores_are_logged_and_removed_from_the_answer(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "fake-key-1")
    monkeypatch.setattr(infinity, "route", lambda q, c, *a: [("mind", "r"), ("power", "r")])
    real = litellm.completion
    replies = {"groq/m": "m", "groq/p": "p", "groq/judge": "Merged [mind] [power]\nScores: mind=4, power=2, bogus=5"}
    monkeypatch.setattr(infinity.litellm, "completion", lambda **kw: real(**kw, mock_response=replies[kw["model"]]))
    config = {"stones": {s: [{"model": m, "key": "GROQ_API_KEY"}] for s, m in
                         [("mind", "groq/m"), ("power", "groq/p"), ("soul", "groq/judge")]}}
    out = infinity.council("q", config)
    assert out["answer"] == "Merged [mind] [power]"
    assert {r["model"]: r["score"] for r in infinity.read_calls()} == {"groq/m": 4, "groq/p": 2, "groq/judge": None}


def make_config(tmp_path, monkeypatch):
    path = tmp_path / "config.yaml"
    shutil.copy(infinity.CONFIG_FILE, path)
    monkeypatch.setattr(infinity, "CONFIG_FILE", path)
    return path


def test_learn_reorders_by_success_speed_and_score(tmp_path, monkeypatch, capsys):
    path = make_config(tmp_path, monkeypatch)
    power = infinity.load_config(paid=False)["stones"]["power"]  # groq, nvidia, kilo (keyless), openrouter 550b
    groq, nvidia, kilo, nemo = (p["model"] for p in power)
    fill_log([("power", groq, False, None, None)] * 4 + [("power", groq, True, 0.9, 3)] * 2  # 33% ok
             + [("power", nemo, True, 2.0, 5)] * 6  # always ok, best judge score
             + [("power", kilo, True, 0.1, 5)] * 9  # keyless: must never move
             + [("power", nvidia, True, 0.1, 5)] * 2)  # too few calls: must not move
    before = path.read_text(encoding="utf-8")

    infinity.learn(dry_run=True)
    assert path.read_text(encoding="utf-8") == before  # dry run changes nothing
    assert "power: would change to:" in capsys.readouterr().out

    infinity.learn()
    after = infinity.load_config(paid=False)["stones"]["power"]
    assert [p["model"] for p in after] == [nemo, nvidia, kilo, groq]  # only groq and nemo swapped places
    assert sorted(map(str, after)) == sorted(map(str, power))  # privacy marks and keys moved with their lines
    assert path.read_text(encoding="utf-8").count("#") == before.count("#")  # comments kept
    assert infinity.load_config(paid=False)["stones"]["mind"] == infinity.yaml.safe_load(before)["stones"]["mind"]


def test_learn_needs_minimum_samples_and_ignores_old_calls(tmp_path, monkeypatch, capsys):
    path = make_config(tmp_path, monkeypatch)
    before = path.read_text(encoding="utf-8")
    power = [p["model"] for p in infinity.load_config(paid=False)["stones"]["power"]]
    fill_log([("power", power[0], False, None, None)] * (infinity.MIN_SAMPLES - 1)
             + [("power", power[-1], True, 0.5, 5)] * 10)
    now = time.time
    monkeypatch.setattr(infinity.time, "time", lambda: now() + (infinity.RECENT_DAYS + 1) * 86400)
    fill_log([("power", power[0], False, None, None)] * 10)  # recent, but alone it has nothing to swap with
    infinity.learn()
    assert path.read_text(encoding="utf-8") == before
    assert "power: no change" in capsys.readouterr().out
