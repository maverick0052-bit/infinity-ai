"""Infinity AI: send one question to a stone; it tries free providers in order until one answers.

Usage:  python infinity.py ask <stone> "question" [--private] [--file PATH ...]
        python infinity.py council "question" [--private] [--file PATH ...]
"""
import base64
import json
import os
import queue
import re
import shutil
import sqlite3
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote, urlparse

import litellm
import openai
import requests
import yaml
from dotenv import load_dotenv

import files

HERE = Path(__file__).parent
load_dotenv(HERE / ".env")
OLLAMA_URL = "http://localhost:11434"
FIRST_TOKEN = 8  # seconds to wait for a provider's first token; set "first_token" per provider in config.yaml
TOTAL_LIMIT = 60  # safety net: seconds for a whole answer once tokens are flowing
litellm.suppress_debug_info = True  # hide LiteLLM's "Give Feedback" banner on errors


CONFIG_FILE = HERE / "config.yaml"


PAID_TAG = " [PAID]"
STYLE = ("Answer only what was asked, as briefly as possible while still complete and correct. Start with the "
         "answer itself, with no label or heading before it. Add steps, code, examples or background only if the user "
         "asked for them or the answer would be wrong without them. Use a list or table only when it makes the answer "
         "shorter or clearer; no headings in short answers. Be exact with numbers, names, units and versions; say so "
         "plainly if you are not sure. No filler, no repeating the question, no alternatives or tips nobody asked for, "
         "no closing offers.")


def load_config(paid=True):
    """Read config.yaml. If the paid tier is enabled there, its providers go first in their stones
    (paid=False gives the file's own lists, for learn)."""
    config = yaml.safe_load(CONFIG_FILE.read_text(encoding="utf-8"))
    tier = config.get("paid") or {}
    if paid and tier.get("enabled"):
        for stone, providers in (tier.get("stones") or {}).items():
            config["stones"][stone] = [{**p, "paid": True} for p in providers] + (config["stones"].get(stone) or [])
    return config


def secret(config, name):
    """A key's value: from config["keys"] when the caller supplies keys (the web page, per visitor), else from .env."""
    keys = (config or {}).get("keys")
    return keys.get(name) if keys is not None else os.environ.get(name)


def say(config, line):
    """One status line: to config["on_status"] if set (the web page, per visitor), else to stderr."""
    hook = (config or {}).get("on_status")
    if hook:
        hook(line)
    else:
        print(line, file=sys.stderr)


def redact(text, config=None):
    """Hide any key (from .env or from config["keys"]) that a provider echoes back in an error message."""
    text = str(text)
    values = [v for n, v in os.environ.items() if n.endswith(("_KEY", "_TOKEN", "_ACCOUNT_ID", "_PASSWORD"))]
    for value in values + list(((config or {}).get("keys") or {}).values()):
        if value and len(value) >= 8:
            text = text.replace(value, "***")
    return text


def tavily_search(query, key=None):
    r = requests.post("https://api.tavily.com/search", timeout=FIRST_TOKEN,
                      headers={"Authorization": f"Bearer {key or os.environ['TAVILY_API_KEY']}"},
                      json={"query": query, "max_results": 5})
    r.raise_for_status()
    return "\n\n".join(f"{x['title']} ({x['url']})\n{x['content']}" for x in r.json()["results"])


class Picture(str):
    """A picture made by the reality stone. Kept in memory only (nothing is saved); reads as a short note."""
    def __new__(cls, data, mime):
        note = super().__new__(cls, "Picture ready")
        note.data, note.mime = data, mime
        return note


class MidAnswerError(Exception):
    """A stream broke after some text had already arrived."""


def stream_text(on_text=None, first_token=FIRST_TOKEN, total=TOTAL_LIMIT, **kw):
    """Stream a LiteLLM answer, passing each piece of text to on_text(). Returns the full text.
    Gives up if no token arrives within first_token seconds, or the whole answer takes over total seconds.
    None means no limit."""
    chunks = queue.Queue()

    def pump():  # runs in its own thread so the main thread can stop waiting at any moment
        try:
            for chunk in litellm.completion(stream=True, **kw):
                chunks.put(("chunk", chunk))
            chunks.put(("end", None))
        except Exception as e:
            chunks.put(("error", e))

    threading.Thread(target=pump, daemon=True).start()
    start, parts, flowing = time.perf_counter(), [], False
    while True:
        limit = total if flowing else first_token
        wait = None if limit is None else limit - (time.perf_counter() - start)
        try:
            kind, item = chunks.get(timeout=None if wait is None else max(wait, 0))
        except queue.Empty:
            error = TimeoutError(f"no answer within {limit}s" if flowing else f"no first token within {limit}s")
            raise (MidAnswerError(error) if parts else error) from None
        if kind == "end":
            return "".join(parts)
        if kind == "error":
            raise (MidAnswerError(item) if parts else item)
        delta = item.choices[0].delta
        text = delta.content or ""
        if text or getattr(delta, "reasoning_content", None):  # a thinking token also counts as "flowing"
            flowing = True
        if text:
            parts.append(text)
            if on_text:
                on_text(text)


def call(p, prompt, stone, on_text=None, images=(), system=None, config=None):
    """One request to one provider. Streams text to on_text() if given. Raises on any error.
    images: Attachments sent with the prompt (only to providers marked vision: true). system: writing rules.
    config: where keys come from (see secret())."""
    key = secret(config, p["key"]) if p.get("key") else "none"
    if stone == "reality":
        if p["model"].startswith("pollinations/"):  # keyless; LiteLLM does not know it: one GET returns the picture
            for attempt in range(3):  # anonymous users are throttled with 402 or 429 now and then; it passes quickly
                r = requests.get(f"{p['api_base']}/{quote(prompt[:1500])}", timeout=TOTAL_LIMIT,
                                 params={"model": p["model"].split("/", 1)[1], "width": 1024, "height": 1024})
                if getattr(r, "status_code", 200) not in (402, 429) or attempt == 2:
                    break
                time.sleep(10)  # shortcut: fixed pause; upgrade if Pollinations documents a Retry-After
            r.raise_for_status()
            if not r.headers.get("content-type", "").startswith("image/"):
                raise ValueError(f"expected an image, got {r.headers.get('content-type')}")
            return Picture(r.content, r.headers["content-type"].split(";")[0])
        resp = litellm.image_generation(model=p["model"], prompt=prompt, api_key=key, timeout=TOTAL_LIMIT)
        return Picture(base64.b64decode(resp.data[0].b64_json), "image/png")
    extra = {}
    if not p.get("key"):  # keyless services refuse any Authorization header, even a dummy one
        extra["extra_headers"] = {"Authorization": openai.Omit()}
    if p.get("reasoning_effort"):  # less "thinking" before answering = faster (only where the model supports it)
        extra["reasoning_effort"] = p["reasoning_effort"]
    if p.get("search") == "google":
        extra["tools"] = [{"googleSearch": {}}]
    if p.get("search") == "tavily":
        prompt = f"Use these web search results to answer. Cite the URLs.\n\n{tavily_search(prompt, secret(config, 'TAVILY_API_KEY'))}\n\nQuestion: {prompt}"
    content = [{"type": "text", "text": prompt}] + [{"type": "image_url", "image_url": {"url": a.data_url()}}
                                                    for a in images] if images else prompt
    return stream_text(on_text, p.get("first_token", FIRST_TOKEN), model=p["model"],
                       messages=([{"role": "system", "content": system}] if system else [])
                       + [{"role": "user", "content": content}], api_key=key, api_base=p.get("api_base"),
                       num_retries=0, timeout=TOTAL_LIMIT, **extra)


def wait_seconds(err):
    """Seconds until the provider says we may retry (from its Retry-After header), else 60."""
    headers = getattr(getattr(err, "response", None), "headers", None) or {}
    try:
        return max(1, int(float(headers.get("retry-after", 60))))
    except ValueError:
        return 60  # shortcut: daily limits rarely send Retry-After; upgrade by parsing each provider's reset header


USAGE_FILE = HERE / "usage.json"  # requests sent today to providers that have a daily_limit
_usage_lock = threading.Lock()


def take_allowance(p):
    """For a provider with daily_limit: count one request and return True, or return False if the limit is used up.
    Providers without daily_limit are not counted. The count is per model, shared by every stone that uses it."""
    if not p.get("daily_limit"):
        return True
    # shortcut: fixed UTC-8 (Google resets at midnight Pacific); off by one hour in summer daylight time.
    today = (datetime.now(timezone.utc) - timedelta(hours=8)).date().isoformat()
    with _usage_lock:
        try:
            usage = json.loads(USAGE_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            usage = {}
        if usage.get("date") != today:
            usage = {"date": today, "counts": {}}
        used = usage["counts"].get(p["model"], 0)
        if used >= p["daily_limit"]:
            return False
        usage["counts"][p["model"]] = used + 1
        USAGE_FILE.write_text(json.dumps(usage, indent=1), encoding="utf-8")
        return True


LOG_FILE = HERE / "calls.db"  # one row per provider call; git-ignored
_log_lock = threading.Lock()


def _db():
    db = sqlite3.connect(LOG_FILE)
    db.execute("CREATE TABLE IF NOT EXISTS calls (ts REAL, stone TEXT, provider TEXT, model TEXT, ok INTEGER,"
               " first_token REAL, seconds REAL, score INTEGER)")
    return db


def log_call(stone, p, ok, first_token, seconds):
    """Save one provider call. Never raises: a broken log must not stop an answer."""
    provider = urlparse(p.get("api_base") or "").hostname or p["model"].split("/")[0]
    try:
        with _log_lock, _db() as db:
            db.execute("INSERT INTO calls VALUES (?,?,?,?,?,?,?,NULL)",
                       (time.time(), stone, provider, p["model"], int(ok), first_token, round(seconds, 2)))
    except sqlite3.Error as e:
        print(f"[log] could not write {LOG_FILE.name}: {e}", file=sys.stderr)


def log_score(stone, model, score):
    """Attach the judge's 1-5 score to the latest successful call of that stone and model."""
    try:
        with _log_lock, _db() as db:
            db.execute("UPDATE calls SET score=? WHERE rowid=(SELECT max(rowid) FROM calls"
                       " WHERE stone=? AND model=? AND ok=1)", (score, stone, model))
    except sqlite3.Error as e:
        print(f"[log] could not write {LOG_FILE.name}: {e}", file=sys.stderr)


def read_calls(since=0):
    """Logged calls since a time.time() value, oldest first, as dicts."""
    try:
        with _log_lock, _db() as db:
            db.row_factory = sqlite3.Row
            return [dict(r) for r in db.execute("SELECT * FROM calls WHERE ts >= ? ORDER BY ts", (since,))]
    except sqlite3.Error:
        return []


def ollama_ready(model):
    if not shutil.which("ollama"):
        return False
    try:
        tags = requests.get(f"{OLLAMA_URL}/api/tags", timeout=3).json()["models"]
    except (requests.RequestException, KeyError, ValueError):
        return False
    return any(m["name"] == model for m in tags)


def has_keys(p, config=None):
    needs = [p["key"]] if p.get("key") else []
    if p.get("search") == "tavily":
        needs.append("TAVILY_API_KEY")
    if p.get("key") == "CLOUDFLARE_API_KEY":
        needs.append("CLOUDFLARE_ACCOUNT_ID")
    return all(secret(config, k) for k in needs)


def file_targets(config, stone, attachments):
    """Names of the providers of a stone that may receive these files (in fallback order).
    Raises files.FileRejected, saying why, when there is none: then nothing is sent."""
    pics = files.images(attachments)
    names = [p["model"] + (PAID_TAG if p.get("paid") else "") for p in config["stones"].get(stone) or []
             if has_keys(p, config) and (p.get("vision") or not pics)]
    model = config.get("ollama_model")
    if not pics and stone != "reality" and model and ollama_ready(model):
        names.append(f"ollama/{model} (on this computer)")
    if names:
        return names
    why = ("Private mode: no provider that is marked as not training on your data" if config.get("private")
           else "No provider with a key in .env")
    what = "read images" if pics else "read documents"
    raise files.FileRejected(f"{why} can {what} for the {stone} stone, so your files were not sent.")


def ask_detail(stone, prompt, config=None, write=None, _retried=False, attachments=None, style=False):
    """Like ask(), but returns (answer, model that answered, True if a fallback was used).
    attachments: checked files (see files.py); images go only to providers marked vision: true.
    style: send the STYLE writing rules as a system message (answers yes, the router's JSON no)."""
    config = config or load_config()
    if stone not in config["stones"]:
        raise SystemExit(f"Unknown stone '{stone}'. Choose one of: {', '.join(config['stones'])}")
    if attachments:
        file_targets(config, stone, attachments)  # raises before anything is sent if no provider may take them
    pics = files.images(attachments)
    waits, fallback = [], False  # fallback: an earlier provider failed or was out of daily requests
    for p in config["stones"][stone] or []:
        name = p["model"] + (PAID_TAG if p.get("paid") else "")
        if not has_keys(p, config):
            continue  # no key in .env: skip quietly
        if pics and not p.get("vision"):
            say(config, f"[skip] {stone}: {name}: cannot read images")
            continue
        if not take_allowance(p):
            say(config, f"[skip] {stone}: {name}: daily limit of {p['daily_limit']} requests used up")
            fallback = True
            continue
        sent = prompt
        if attachments:
            sent, cut = files.with_documents(prompt, attachments, p.get("context", files.DEFAULT_CONTEXT))
            if cut:
                say(config, f"[cut] {stone}: {cut} ({name})")
        start = time.perf_counter()
        first = []  # time the first text arrived

        def on_text(text):
            first or first.append(time.perf_counter() - start)
            if write:
                write(text)
        try:
            answer = call(p, sent, stone, on_text, pics, STYLE if style else None, config)
            log_call(stone, p, True, first[0] if first else None, time.perf_counter() - start)
            shown = f", first text after {first[0]:.1f}s" if first else ""
            newline = "\n" if first and write else ""  # end the streamed line before the status line
            say(config, f"{newline}[ok] {stone}: answered by {name} ({time.perf_counter() - start:.1f}s{shown})")
            return answer, name, fallback
        except Exception as e:  # any failure (limit, quota, bad key, outage): try the next provider
            log_call(stone, p, False, first[0] if first else None, time.perf_counter() - start)
            fallback = True
            if isinstance(e, MidAnswerError) and write:  # part of an answer is on screen: say it restarts
                write(f"\n[{name} failed mid-answer, restarting with next provider]\n")
            detail = "" if attachments else ": " + " ".join(redact(e, config).split())[:300]  # an error may quote the file
            say(config, f"[fail] {stone}: {name} ({time.perf_counter() - start:.1f}s): {type(e).__name__}{detail}")
            if isinstance(e, litellm.RateLimitError) or getattr(e, "status_code", None) == 429:
                waits.append(wait_seconds(e))

    model = config.get("ollama_model")
    if stone != "reality" and not pics and model and ollama_ready(model):
        say(config, f"[local] {stone}: every cloud provider failed, using Ollama {model}")
        if attachments:
            prompt, cut = files.with_documents(prompt, attachments, files.OLLAMA_CONTEXT)
            if cut:
                say(config, f"[cut] {stone}: {cut} (ollama/{model})")
        start = time.perf_counter()
        # no time limits: a local model can be slow to load, and there is nothing left to fall back to
        answer = stream_text(write, None, None, model=f"ollama/{model}", api_base=OLLAMA_URL,
                             messages=([{"role": "system", "content": STYLE}] if style else [])
                             + [{"role": "user", "content": prompt}])
        say(config, f"[ok] {stone}: answered by ollama/{model} ({time.perf_counter() - start:.1f}s)")
        log_call(stone, {"model": f"ollama/{model}"}, True, None, time.perf_counter() - start)
        return answer, f"ollama/{model}", True

    if waits and not _retried:
        secs = min(waits)
        say(config, f"[wait] {stone}: all providers are at their limit. Waiting {secs} seconds, then trying again...")
        time.sleep(secs)
        return ask_detail(stone, prompt, config, write, _retried=True, attachments=attachments, style=style)
    if config.get("private"):
        raise SystemExit(f"[private] No private provider could answer for stone '{stone}'; skipped.")
    raise SystemExit(f"No provider could answer for stone '{stone}'. Check your keys with: python check_keys.py")


def ask(stone, prompt, config=None, write=None, attachments=None, style=True):
    return ask_detail(stone, prompt, config, write, attachments=attachments, style=style)[0]


CODE_WORDS = re.compile(r"\b(code|coding|function|python|javascript|script|program|bug|error|sql|api|class)\b")
IMAGE_WORDS = re.compile(r"\b(draw|paint|sketch|generate|create|make|design)\b.*\b(picture|image|illustration|drawing|"
                         r"logo|photo|poster|wallpaper)\b")
NOW_WORDS = re.compile(r"\b(latest|current|currently|today|now|news|recent|this week|this year|price|2026)\b")
STONE_INFO = {"mind": "step-by-step reasoning and maths", "power": "writing or fixing code",
              "time": "current information from a web search", "space": "reading very long text",
              "reality": "making a picture from text", "soul": "improving prompts and checking answers"}


def pick_stones(question):
    """Keyword rule, used when the router fails."""
    q = question.lower()
    if IMAGE_WORDS.search(q):
        return ["reality"]
    stones = ["mind"]
    if CODE_WORDS.search(q):
        stones.append("power")
    if NOW_WORDS.search(q):
        stones.append("time")
    return stones


def route(question, config, attachments=None):
    """Ask a small fast model (the soul stone) which stones the question needs: up to 3 (stone, reason) pairs.
    Falls back to the keyword rule if the router fails or replies with nothing usable."""
    choices = [s for s in STONE_INFO if s != "soul" and config["stones"].get(s)]  # soul judges; it never answers
    if not choices or not config["stones"].get("soul"):  # e.g. private mode with no private provider: skip the router
        routes = [(s, "keyword rule") for s in pick_stones(question)]
        say(config, f"[route] no router available; keyword rule picked: {', '.join(s for s, _ in routes)}")
        return routes
    prompt = ("Which of these stones does the question need? Pick the fewest that cover it, at most 3. "
              "If the user wants a picture made, pick only reality.\n"
              + "\n".join(f"- {s}: {STONE_INFO[s]}" for s in choices)
              + '\nReply with JSON only, like {"stones": [{"stone": "mind", "reason": "one short line"}]}\n\n'
              + files_line(attachments) + f"Question: {question}")
    try:
        text = ask_detail("soul", prompt, config, _retried=True)[0]  # _retried: never wait 60 s just to route
        routes = {}
        for x in json.loads(re.search(r"\{.*\}", text, re.S).group())["stones"]:
            if x.get("stone") in choices:
                routes.setdefault(x["stone"], " ".join(str(x.get("reason", "")).split())[:120])
        if routes:
            routes = list(routes.items())[:3]
            say(config, "[route] router picked: " + "; ".join(f"{s} ({r})" for s, r in routes))
            return routes
        error = "no known stone in the reply"
    except (Exception, SystemExit) as e:  # bad JSON, no provider, anything: use the keyword rule
        error = f"{type(e).__name__}: {' '.join(redact(e, config).split())[:120]}"
    routes = [(s, "keyword rule") for s in pick_stones(question)]
    say(config, f"[route] router failed ({error}); keyword rule picked: {', '.join(s for s, _ in routes)}")
    return routes


def files_line(attachments):
    """What the router is told about attached files: counts only, never names or contents."""
    pics, docs = len(files.images(attachments)), len(files.documents(attachments))
    if not pics and not docs:
        return ""
    return (f"The user attached {pics} image(s) and {docs} document(s) (not shown to you). Documents need space; "
            "images can be read by space, or reality if the user wants a new picture.\n")


def private_only(config):
    """Private mode: keep only providers marked trains_on_free_data: false. A missing mark counts as unknown.
    Prints each provider it skips. Ollama (on your own PC) is still used as the last resort."""
    config = {**config, "private": True, "stones": dict(config["stones"])}
    for stone, providers in config["stones"].items():
        keep = [p for p in providers or [] if p.get("trains_on_free_data", "unknown") is False]
        for p in providers or []:
            if p not in keep:
                mark = str(p.get("trains_on_free_data", "unknown")).lower()
                say(config, f"[private] skipped {stone}: {p['model']} (trains_on_free_data: {mark})")
        if providers and not keep:
            say(config, f"[private] {stone}: no private cloud provider left (only Ollama, if installed)")
        config["stones"][stone] = keep
    return config


def try_ask(stone, prompt, config, write=None, attachments=None, style=True):
    """ask_detail() that never raises: returns (answer, model, fallback) or (None, reason, False)."""
    try:
        return ask_detail(stone, prompt, config, write, attachments=attachments, style=style)
    except (Exception, SystemExit) as e:  # ask_detail ends with SystemExit when nothing can answer
        return None, redact(e, config), False


def council(question, config=None, write=None, attachments=None):
    """Route the question, ask the chosen stones in parallel, let soul merge the answers, and add receipts.
    One stone only: its answer is used directly (no judge). Every answer is collected in full first,
    so a half-answer is never shown. Given write(), the answer is passed to it once complete, then the receipts.
    Attached files go to the space stone only (it is always asked when there are files).
    Returns {"answer", "receipts" (list of lines), "routes" (list of (stone, reason)), "text" (all of it),
    "question", "answers" ({stone: its own answer}, for disagreements())}."""
    config = config or load_config()
    emit = write or (lambda s: None)
    if attachments:
        file_targets(config, "space", attachments)  # raises files.FileRejected before anything is sent
    routes = route(question, config, attachments)
    if attachments and "space" not in dict(routes):
        routes = [("space", "reads the attached files")] + routes[:2]
    if "reality" in dict(routes):  # a picture request gets the picture only, no extra text
        routes = [("reality", dict(routes)["reality"])]
    stones = [s for s, _ in routes]
    with ThreadPoolExecutor() as pool:
        results = dict(zip(stones, pool.map(
            lambda s: try_ask(s, question, config, attachments=attachments if s == "space" else None), stones)))
    answered = {s: r for s, r in results.items() if r[0] is not None}

    judge = None
    if not answered:
        merged = "No stone could answer. Check your keys with: python check_keys.py"
    elif len(stones) == 1:  # one stone is enough: skip the council
        merged = f"[{stones[0]}] {answered[stones[0]][0]}"
    else:
        parts = "\n\n".join(f"[{s}] answer:\n{r[0]}" for s, r in answered.items())
        judge_prompt = (
            "You are the judge. Merge the answers below into one clear answer to the question.\n"
            "Tag every point with the stone it came from, using the exact tags shown, like [mind] or [power].\n"
            "Keep only what is correct and answers the question; drop repeats and extras. Be as short as possible.\n"
            "On the very last line, score each answer from 1 (poor) to 5 (excellent), like: Scores: mind=4, power=3\n\n"
            f"Question: {question}\n\n{parts}")
        judge = try_ask("soul", judge_prompt, config)
        if judge[0] is None:  # no judge available: show the answers side by side instead
            merged = "(The judge stone, soul, could not answer, so here are the answers as they came.)\n\n" + parts
        else:
            merged = judge[0]
            last = merged.rstrip().rsplit("\n", 1)
            if re.match(r"\W*scores?\W", last[-1], re.I):  # parse defensively: the judge may skip or garble it
                for s, n in re.findall(r"(\w+)\W*=\W*([1-5])\b", last[-1]):
                    if s in answered:
                        log_score(s, answered[s][1].removesuffix(PAID_TAG), int(n))
                merged = last[0].rstrip() if len(last) > 1 else merged
    emit(merged)

    receipts = []
    for s, (answer, model, fallback) in results.items():
        if answer is None:
            receipts.append(f"- {s}: skipped, no working provider ({model})")
        else:
            receipts.append(f"- {s}: {model}" + (" (fallback used)" if fallback else " (first choice)"))
    if judge and judge[0] is not None:
        receipts.append(f"- soul (judge): {judge[1]}" + (" (fallback used)" if judge[2] else " (first choice)"))
    elif judge:
        receipts.append(f"- soul (judge): skipped, no working provider ({judge[1]})")
    emit("\n\nWho gave what:\n" + "\n".join(receipts) + "\n")
    return {"answer": merged, "receipts": receipts, "routes": routes,
            "text": "\n".join([merged, "", "Who gave what:", *receipts]),
            "question": question, "answers": {s: r[0] for s, r in answered.items()}}


DEMO_DISAGREEMENTS = {"agreement": "mixed", "claims": [
    {"claim": "221 is not a prime number", "agree": ["mind", "power"], "disagree": [], "silent": ["time"]},
    {"claim": "221 = 13 x 17", "agree": ["mind"], "disagree": [], "silent": ["power", "time"]},
    {"claim": "Trial division up to 15 is enough", "agree": ["mind"], "disagree": ["power"], "silent": ["time"]}]}


def disagreements(question, answers, config=None):
    """One extra judge call (soul, normal fallback) over answers the stones already gave; the stones are not asked
    again. Returns {"claims": [{"claim", "agree", "disagree", "silent"}], "agreement": "high"|"mixed"|"low"},
    or {"error": short text}. Never raises. With INFINITY_DEMO=1 or config["demo"] it returns a fixed example and calls nothing."""
    if os.environ.get("INFINITY_DEMO") == "1" or (config or {}).get("demo"):
        return DEMO_DISAGREEMENTS
    if len(answers) < 2:
        return {"error": "Not available: only one stone answered"}
    stones = list(answers)
    parts = "\n\n".join(f"[{s}] answer:\n{a}" for s, a in answers.items())
    prompt = ("List up to 6 key claims made in the answers below. For each claim, say which stones state or support "
              "it (agree) and which contradict it (disagree). Reply with JSON only, like "
              '{"claims": [{"claim": "one short line", "agree": ["mind"], "disagree": ["power"]}]}\n'
              f"Stones: {', '.join(stones)}\n\nQuestion: {question}\n\n{parts}")
    try:
        text = ask_detail("soul", prompt, config or load_config(), _retried=True)[0]
        claims = []
        for c in json.loads(re.search(r"\{.*\}", text, re.S).group())["claims"][:6]:
            agree = [s for s in stones if s in c.get("agree", [])]
            disagree = [s for s in stones if s in c.get("disagree", []) and s not in agree]
            claims.append({"claim": " ".join(str(c.get("claim", "")).split())[:160], "agree": agree,
                           "disagree": disagree, "silent": [s for s in stones if s not in agree + disagree]})
        if not claims:
            return {"error": "The judge found no claims to compare"}
    except (Exception, SystemExit) as e:  # bad JSON, no provider, anything: a short message, never a crash
        return {"error": f"Could not check disagreements ({type(e).__name__})"}
    clear = sum(not c["disagree"] for c in claims) / len(claims)  # share of claims nobody contradicts
    return {"claims": claims, "agreement": "high" if clear >= .8 else "mixed" if clear >= .5 else "low"}


def disagreements_text(result):
    if "error" in result:
        return result["error"]
    names = lambda ss: ", ".join(ss) or "-"
    rows = [f"- {c['claim']}\n    agree: {names(c['agree'])} | disagree: {names(c['disagree'])} | silent: "
            f"{names(c['silent'])}" for c in result["claims"]]
    return "\n".join(["Disagreements:", *rows, f"Agreement: {result['agreement']}"])


MIN_SAMPLES = 5  # calls a provider needs in the log before learn may move it
RECENT_DAYS = 14  # learn only looks at calls from this many days back


def provider_stats(stone, since):
    """Per model for one stone: calls, success rate, average first-token time, average judge score."""
    rows = [r for r in read_calls(since) if r["stone"] == stone]
    stats = {}
    for model in {r["model"] for r in rows}:
        mine = [r for r in rows if r["model"] == model]
        firsts = [r["first_token"] for r in mine if r["ok"] and r["first_token"] is not None]
        scores = [r["score"] for r in mine if r["score"] is not None]
        stats[model] = {"calls": len(mine), "success": sum(r["ok"] for r in mine) / len(mine),
                        "first": sum(firsts) / len(firsts) if firsts else None,
                        "score": sum(scores) / len(scores) if scores else None}
    return stats


def rank(st):
    """Higher is better: success counts most, then judge score (3 if none yet), then speed (capped at 10 s)."""
    first = 10 if st["first"] is None else min(st["first"], 10)
    return st["success"] * 2 + ((st["score"] or 3) - 3) / 2 - first / 10


def learned_order(providers, stats):
    """New order (list of indexes into providers). Only keyed providers with MIN_SAMPLES calls move, and only
    into each other's places; keyless (shared) providers and providers with too little data stay where they are."""
    movable = [i for i, p in enumerate(providers)
               if p.get("key") and stats.get(p["model"], {}).get("calls", 0) >= MIN_SAMPLES]
    best = sorted(movable, key=lambda i: -rank(stats[providers[i]["model"]]))  # stable: ties keep their order
    order = list(range(len(providers)))
    for slot, i in zip(movable, best):
        order[slot] = i
    return order


def write_order(stone, order, path=None):
    """Move whole provider lines of one stone in config.yaml, so comments and privacy marks stay as they are."""
    path = path or CONFIG_FILE
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    start = next(i for i, line in enumerate(lines) if re.match(rf"  {stone}:\s*(#.*)?$", line))
    end = next((i for i in range(start + 1, len(lines)) if re.match(r"(  )?[A-Za-z_]", lines[i])), len(lines))
    slots = [i for i in range(start + 1, end) if re.match(r"\s+- \{model:", lines[i])]
    assert len(slots) == len(order), f"config.yaml lines for {stone} do not match its providers"
    old = [lines[i] for i in slots]
    for slot, i in zip(slots, order):
        lines[slot] = old[i]
    path.write_text("".join(lines), encoding="utf-8")


def learn(dry_run=False):
    """Reorder each stone's fallback list in config.yaml by recent success, speed and judge score."""
    config = load_config(paid=False)  # paid providers are not lines in the stones lists, so they never move
    since = time.time() - RECENT_DAYS * 86400
    for stone, providers in config["stones"].items():
        providers = providers or []
        stats = provider_stats(stone, since)
        order = learned_order(providers, stats)
        if order == list(range(len(providers))):
            print(f"{stone}: no change")
            continue
        print(f"{stone}: {'would change' if dry_run else 'changed'} to:")
        for n, i in enumerate(order, 1):
            st = stats.get(providers[i]["model"])
            info = "not enough data, stays in place" if not st or st["calls"] < MIN_SAMPLES or not providers[i].get("key") \
                else (f"{st['calls']} calls, {st['success']:.0%} ok, first token "
                      + ("-" if st["first"] is None else f"{st['first']:.1f}s")
                      + ", judge " + ("-" if st["score"] is None else f"{st['score']:.1f}"))
            print(f"  {n}. {providers[i]['model']}  (was {i + 1}; {info})")
        if not dry_run:
            write_order(stone, order)
    print(f"(Looked at the last {RECENT_DAYS} days; a provider needs {MIN_SAMPLES} calls before it can move."
          + (" Dry run: config.yaml was not changed.)" if dry_run else ")"))


def main(argv=None):
    import argparse
    sys.stdout.reconfigure(encoding="utf-8")  # model answers often contain non-ASCII characters
    parser = argparse.ArgumentParser(prog="infinity.py", description="Infinity AI: free AI providers, one stone per job.")
    sub = parser.add_subparsers(dest="command", required=True)
    a = sub.add_parser("ask", help="ask one stone")
    a.add_argument("stone", help=", ".join(STONE_INFO))
    a.add_argument("question")
    c = sub.add_parser("council", help="let the router pick stones, then merge their answers")
    c.add_argument("question")
    c.add_argument("--disagreements", action="store_true",
                   help="after the answer, one extra judge call lists key claims and which stones agree")
    for p in (a, c):
        p.add_argument("--out", metavar="FILE", help="save a picture made by the reality stone to FILE")
        p.add_argument("--private", action="store_true",
                       help="skip every provider whose trains_on_free_data is true or unknown")
        p.add_argument("--file", action="append", default=[], metavar="PATH",
                       help=f"attach a file (repeatable, at most {files.MAX_FILES}): {', '.join(files.ALLOWED)}")
    lr = sub.add_parser("learn", help="reorder each stone's providers by recent success, speed and judge score")
    lr.add_argument("--dry-run", action="store_true", help="show the new order without changing config.yaml")
    args = parser.parse_args(argv)
    if args.command == "learn":
        return learn(args.dry_run)

    config = load_config()
    if any(p.get("paid") and os.environ.get(p["key"]) for ps in config["stones"].values() for p in ps or []):
        print("[PAID] paid tier is ON: paid providers go first and cost money (see paid: in config.yaml)",
              file=sys.stderr)
    if args.private:
        config = private_only(config)
    attachments = None
    if args.file:
        attachments, rejected = files.check_all([(f, Path(f).read_bytes()) for f in args.file])
        for name, reason in rejected:
            print(f"[file] rejected {name}: {reason}", file=sys.stderr)
        if rejected:
            raise SystemExit("Nothing was sent. Remove or fix the rejected files and try again.")
        try:
            targets = file_targets(config, args.stone if args.command == "ask" else "space", attachments)
        except files.FileRejected as e:
            raise SystemExit(str(e)) from None
        print(f"[file] Your file will be sent to: {', '.join(targets)} (first that answers)", file=sys.stderr)
        if input("Send it? [y/N] ").strip().lower() not in ("y", "yes"):
            raise SystemExit("Nothing was sent.")
    started = time.perf_counter()
    picture = None
    if args.command == "ask":
        picture = ask(args.stone, args.question, config, write=lambda text: print(text, end="", flush=True),
                      attachments=attachments)
        if not isinstance(picture, Picture):
            print()
    else:
        result = council(args.question, config, write=lambda text: print(text, end="", flush=True),
                         attachments=attachments)
        picture = result["answers"].get("reality")
        if args.disagreements:
            print("\n" + disagreements_text(disagreements(result["question"], result["answers"], config)))
    if isinstance(picture, Picture):  # saved only when asked for
        if args.out:
            Path(args.out).write_bytes(picture.data)
            print(f"Saved to {args.out}")
        else:
            print("Picture ready. Add --out picture.jpg to save it.")
    print(f"[time] {args.command} total: {time.perf_counter() - started:.1f}s", file=sys.stderr)


if __name__ == "__main__":
    main()
