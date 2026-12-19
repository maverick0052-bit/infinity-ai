"""Infinity AI web page.  Start it with:  streamlit run app.py

Safe to host publicly: it starts in demo mode (sample answers, no AI service is called). Visitors can paste their
own keys, which live only in their session. The owner's keys (Streamlit secrets or .env) are used only after the
DEMO_PASSWORD is entered."""
import base64
import hmac
import html
import io
import os
import queue
import re
import threading
import time
from datetime import datetime
from pathlib import Path

import streamlit as st

import files
import gems
import infinity
import keyfile

HERE = Path(__file__).parent
STONES = {  # name: (colour, role, text colour on that colour with at least 4.5:1 contrast)
    "mind": ("#F5C518", "Reasoning and maths", "#070A14"),
    "power": ("#8E44AD", "Writing code", "#FFFFFF"),
    "time": ("#27AE60", "Live web search", "#070A14"),
    "space": ("#2E86DE", "Very long text", "#070A14"),
    "reality": ("#D63031", "Making pictures", "#FFFFFF"),
    "soul": ("#F28C28", "Routes and judges", "#070A14"),
}
STATE_TEXT = {"idle": "Ready", "routing": "Choosing stones", "merging": "Merging answers", "merged": "Merged answers",
              "picked": "Asking", "flash": "Switching provider", "answered": "Answered",
              "skipped": "Not needed", "failed": "No answer"}
RING = 2 * 3.14159 * 52  # circumference of the quota ring (r = 52 in a 120 box)
VISITOR_KEYS = {"GROQ_API_KEY": "Groq", "OPENROUTER_API_KEY": "OpenRouter", "GEMINI_API_KEY": "Gemini",
                "TAVILY_API_KEY": "Tavily (web search)", "NVIDIA_NIM_API_KEY": "NVIDIA NIM", "COHERE_API_KEY": "Cohere"}
MAX_QUESTIONS_PER_HOUR = 20  # per session, for live answers
MIN_SECONDS_BETWEEN = 5
MAX_QUESTION_CHARS = 4000
MAX_PASSWORD_TRIES = 5
DEMO_ANSWERS = {
    "mind": "This is a sample answer. With keys, the mind stone sends your question to a reasoning model "
            "(Groq first) and moves to the next free service if one fails.",
    "power": "Sample answer: with keys, the power stone asks a coding model and shows its code here.",
    "time": "Sample answer: with keys, the time stone runs a web search first and answers with the sources.",
    "space": "Sample answer: with keys, the space stone reads long text and attached files.",
    "reality": "Sample answer: with keys, the reality stone makes a picture from your words.",
}


def theme_css():
    return (HERE / "static" / "theme.css").read_text(encoding="utf-8")


def gem_image(stone):  # not cached: photos added or re-cut later show up without a restart
    """A local photo override (assets/private/<stone>.png, never uploaded), else the published stone image
    (static/stones/<stone>.webp, served by Streamlit), else a gem drawn in SVG."""
    photo = HERE / "assets" / "private" / f"{stone}.png"
    if photo.exists():
        data = base64.b64encode(photo.read_bytes()).decode()
        return f'<img class="ia-gem" src="data:image/png;base64,{data}" alt="">'
    if (HERE / "static" / "stones" / f"{stone}.webp").exists():
        return f'<img class="ia-gem" src="app/static/stones/{stone}.webp" alt="" loading="lazy" decoding="async">'
    return gems.gem_svg(stone, STONES[stone][0])


def setting(name):
    """A secret from Streamlit secrets (hosted) or the environment / .env (local). Empty if not set."""
    try:
        value = st.secrets.get(name)
    except Exception:  # no secrets.toml: a local run
        value = None
    return str(value or os.environ.get(name) or "")


def demo_council(question, config, attachments=None, **kw):
    """Demo mode: the same steps and result shape as infinity.council, with sample text. Calls no service."""
    stones = infinity.pick_stones(question)
    if attachments and "space" not in stones:
        stones = ["space"] + stones[:2]
    if len(stones) < 2 and stones != ["reality"]:  # two stones, so the merge and Show disagreements can be seen
        stones.append("power" if "power" not in stones else "mind")
    infinity.say(config, "[route] router picked: " + "; ".join(f"{s} (demo)" for s in stones))
    for s in stones:
        time.sleep(0.3)
        infinity.say(config, f"[ok] {s}: answered by demo/sample (0.0s)")
    answers = {s: DEMO_ANSWERS[s] for s in stones}
    if attachments:
        n = len(attachments)
        answers["space"] = (f"Sample answer: with keys, the space stone would read your {n} attached "
                            f"file{'s' if n > 1 else ''}. In demo mode they were checked on the server, kept in "
                            "memory only, and not sent to any AI service.")
    if len(stones) > 1:
        infinity.say(config, "[ok] soul: answered by demo/sample (0.0s)")
    return {"answer": "\n\n".join(f"[{s}] {a}" for s, a in answers.items()),
            "receipts": [f"- {s}: sample answer (no service called)" for s in stones],
            "routes": [(s, "demo: keyword rule") for s in stones], "text": "", "question": question,
            "answers": answers}


def rate_limited():
    """Why this session must wait before its next live question, or None. Timestamps live in the session."""
    now = time.time()
    asked = [t for t in st.session_state.setdefault("asked_at", []) if now - t < 3600]
    st.session_state.asked_at = asked
    if len(asked) >= MAX_QUESTIONS_PER_HOUR:
        return f"You have asked {MAX_QUESTIONS_PER_HOUR} questions in the last hour. Please try again later."
    if asked and now - asked[-1] < MIN_SECONDS_BETWEEN:
        return f"Please wait {MIN_SECONDS_BETWEEN} seconds between questions."
    asked.append(now)
    return None


def quotas(config):
    """Per stone: (requests sent today, known free daily amount of its usable providers or 0)."""
    midnight = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    today = infinity.read_calls(midnight)
    out = {}
    for stone in STONES:
        usable = [p for p in config["stones"].get(stone) or [] if not p.get("key") or infinity.secret(config, p["key"])]
        out[stone] = (sum(1 for c in today if c["stone"] == stone),
                      sum(p.get("daily_limit") or p.get("daily") or 0 for p in usable))
    return out


def gauntlet(states, quota, merging=False):
    """The six sockets. states: stone -> one of STATE_TEXT's keys."""
    sockets = []
    for i, (stone, (colour, role, _)) in enumerate(STONES.items()):
        state = states.get(stone, "idle")
        used, allowance = quota.get(stone) or (0, 0)
        share = min(used / allowance, 1) if allowance else 0
        label = ("demo" if stone not in quota else f"{used:,}/{allowance:,} today" if allowance
                 else f'{used:,} today<span class="sr-only">, no known daily limit</span>')
        css = {"picked": "is-picked", "flash": "is-picked is-flash", "answered": "is-answered",
               "routing": "is-picked", "merging": "is-picked", "merged": "is-answered",
               "skipped": "is-dim", "failed": "is-dim"}.get(state, "")
        sockets.append(
            f'<div class="ia-socket {css}" style="--c:{colour};--i:{i};--col:{i % 3}">'
            f'<div class="ia-ring"><svg class="meter" viewBox="0 0 120 120" aria-hidden="true">'
            f'<circle class="track" cx="60" cy="60" r="52"/>'
            f'<circle class="arc" cx="60" cy="60" r="52" stroke-dasharray="{RING:.1f}" '
            f'stroke-dashoffset="{RING * (1 - share):.1f}"{" hidden" if not share else ""}/></svg>'
            f'<div class="ia-stone">{gem_image(stone)}</div></div>'
            f'<p class="ia-name">{stone.capitalize()}</p><p class="ia-role">{role}</p>'
            f'<p class="ia-state">{STATE_TEXT[state]}</p>'
            f'<p class="ia-quota"><span class="sr-only">Requests: </span>{label}</p></div>')
    return (f'<section class="ia-gauntlet{" is-merging" if merging else ""}" aria-label="The six stones">'
            + "".join(sockets) + "</section>")


def inline(text):
    """Escape model text (its HTML is never rendered), then allow **bold**, `code` and [stone] tags."""
    text = html.escape(re.sub(r"\[\[(" + "|".join(STONES) + r")\]\]", r"[\1]", text))  # the judge sometimes writes [[mind]]
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"`([^`\n]+)`", r"<code>\1</code>", text)
    for stone, (colour, _, ink) in STONES.items():
        text = text.replace(f"[{stone}]", f'<span class="ia-tag" style="background:{colour};color:{ink}">'
                                          f'[{stone}]</span>')
    return text


LIST = re.compile(r"(\s*)(?:[-*+\u2022]|(\d+)[.)])\s+(.*)")


def block_body(para):
    """One paragraph of markdown as HTML: ### headings, - and 1. lists, | tables |, and plain lines.
    An optional [stone] tag may come before a heading."""
    out, rows, items, kind = [], [], [], None

    def flush():
        nonlocal rows, items, kind
        if items:
            out.append(f"<{kind}>" + "".join(f"<li>{inline(text)}" + ("<ul>" + "".join(f"<li>{inline(c)}</li>" for c in sub)
                                                                         + "</ul>" if sub else "") + "</li>"
                                              for text, sub in items) + f"</{kind}>")
        if rows:
            cells = [[c.strip() for c in r.strip().strip("|").split("|")] for r in rows
                     if not re.fullmatch(r"[\s|:-]+", r)]  # drop the |---| line
            head, body = cells[0], cells[1:]
            out.append('<div class="ia-table"><table><thead><tr>' + "".join(f"<th>{inline(c)}</th>" for c in head)
                       + "</tr></thead><tbody>" + "".join("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r)
                                                          + "</tr>" for r in body) + "</tbody></table></div>")
        rows, items, kind = [], [], None

    for line in para.split("\n"):
        heading = re.match(r"\s*((?:\[\w+\]\s*)?)#{1,6}\s+(.+)", line)
        listed = LIST.match(line)
        if line.strip().startswith("|") and line.strip().endswith("|"):
            if items:
                flush()
            rows.append(line)
        elif listed and items and len(listed.group(1).expandtabs(4)) >= 2:  # indented: a sub-point of the last item
            items[-1][1].append(listed.group(3))
        elif listed:
            if rows or (kind and kind != ("ol" if listed.group(2) else "ul")):
                flush()
            kind = "ol" if listed.group(2) else "ul"
            items.append((listed.group(3), []))
        elif items and line.startswith(("  ", "\t")) and line.strip():  # a wrapped list item continues
            items[-1] = (items[-1][0] + " " + line.strip(), items[-1][1])
        else:
            flush()
            if heading:
                out.append(f'<h4 class="ia-h">{inline(heading.group(1))}{inline(heading.group(2))}</h4>')
            elif line.strip():
                out.append(f"<p>{inline(line.strip())}</p>")
    flush()
    return "".join(out)


def answer_html(answer):
    """One block per paragraph. A block's left border takes the colour of the stone it cites; untagged blocks
    (such as code) keep the colour of the last cited stone, until a 'Disagreement:' line.
    The result has no raw line breaks: a blank line would end Streamlit's HTML block and the rest of the
    answer would be parsed as markdown (indented lines turning into code)."""
    blocks, colour = [], None
    for n, part in enumerate(re.split(r"```", answer)):
        if n % 2:  # inside a code fence
            code = part.split("\n", 1)[1] if "\n" in part else part
            style = f' style="border-left-color:{colour}"' if colour else ""
            code = html.escape(code.strip()).replace("\n", "&#10;")  # no raw newline: see the docstring
            blocks.append(f'<div class="ia-block"{style}><pre><code>{code}</code></pre></div>')
            continue
        for para in re.split(r"\n\s*\n", part.strip()):
            if not para.strip() or re.fullmatch(r"\s*[-*_]{3,}\s*", para):  # skip empty lines and --- rules
                continue
            tag = re.search(r"\[(" + "|".join(STONES) + r")\]", para)
            colour = STONES[tag.group(1)][0] if tag else colour
            disagree = bool(re.match(r"\W*disagreement", para.lower()))
            colour = None if disagree else colour
            style = f' style="border-left-color:{colour}"' if colour else ""
            lead = " ia-lead" if not blocks and not disagree else ""  # the opening answer reads a little larger
            blocks.append(f'<div class="ia-block{lead}{" ia-disagree" if disagree else ""}"{style}>'
                          f'{block_body(para.strip())}</div>')
    return '<div class="ia-answer">' + "".join(blocks) + "</div>"


def receipts_html(calls, paid_models):
    rows, seen_other = [], False
    for c in calls:
        stone = c["stone"]
        if stone != "soul":
            seen_other = True
        role = " (router)" if stone == "soul" and not seen_other else " (judge)" if stone == "soul" else ""
        colour = STONES.get(stone, ("#A9B0C8",))[0]
        first = "-" if c["first_token"] is None else f'{c["first_token"]:.1f} s'
        paid = ' <span class="ia-paid">[PAID]</span>' if c["model"] in paid_models else ""
        rows.append(f'<tr><td><span class="ia-dot" style="background:{colour}"></span>{stone}{role}</td>'
                    f'<td>{html.escape(c["provider"])}</td><td class="model">{html.escape(c["model"])}{paid}</td>'
                    f'<td class="num">{first}</td><td class="num">{c["seconds"]:.1f} s</td>'
                    f'<td{"" if c["ok"] else " class=fail"}>{"Answered" if c["ok"] else "Failed, moved on"}</td></tr>')
    return ('<div class="ia-receipts"><table><thead><tr><th scope="col">Stone</th><th scope="col">Provider</th>'
            '<th scope="col">Model</th><th scope="col" class="num">First word</th><th scope="col" class="num">Total</th>'
            '<th scope="col">Result</th></tr></thead><tbody>' + "".join(rows) + "</tbody></table></div>")


def step_html(line, routed):
    """One status line of the engine as a step of the run trace, or None for lines that are not steps."""
    m = re.match(r"\[(\w+)\] (?:(\w+): )?(.*)", line.strip())
    if not m:
        return None
    kind, stone, rest = m.groups()
    colour = STONES.get(stone, ("var(--muted)",))[0]
    if kind == "route":
        picked = [s for s in picked_from(line) if s in STONES] if "picked:" in line else []
        how = "Router" if "router picked:" in line else "Keyword rule (router unavailable)"
        text, meta, colour = f"{how} chose {', '.join(picked)}", "", STONES["soul"][0]
    elif kind == "ok":
        done = re.match(r"answered by (\S+) \(([\d.]+)s", rest)
        who = ("Router" if not routed else "Judge") if stone == "soul" else stone.capitalize()
        text = f"{who} answered" if stone != "soul" or routed else "Router read the question"
        meta = f"{html.escape(done.group(1))} <span>{float(done.group(2)):.1f} s</span>" if done else ""
    elif kind == "fail":
        done = re.match(r"(\S+) \(([\d.]+)s\): (\w+)", rest)
        text = f"{stone.capitalize()}: service failed, trying the next one"
        meta = f"{html.escape(done.group(1))} <span>{done.group(3)}</span>" if done else ""
    elif kind in ("skip", "local", "wait", "private", "cut"):
        text, meta = f"{(stone or '').capitalize()}: {rest}".lstrip(": "), ""
    else:
        return None
    return (f'<li class="ia-step ia-{kind}" style="--c:{colour}"><span class="ia-step-text">{html.escape(text)}</span>'
            f'<span class="ia-step-meta">{meta}</span></li>')


def trace_html(lines):
    steps, routed = [], False
    for line in lines:
        step = step_html(line, routed)
        routed = routed or line.startswith("[route]")
        if step:
            steps.append(step)
    return '<ol class="ia-trace">' + "".join(steps) + "</ol>" if steps else ""


class Lines(io.TextIOBase):
    """Stands in for stderr while the council runs: keeps the text and queues each status line."""
    def __init__(self):
        self.text, self.lines, self._part = [], queue.Queue(), ""

    def write(self, s):
        self.text.append(s)
        self._part += s
        *done, self._part = self._part.split("\n")
        for line in done:
            self.lines.put(line)
        return len(s)


def picked_from(line):
    """Stones named in the engine's '[route] ...' line."""
    if "router picked:" in line:
        return [part.strip().split(" ")[0] for part in line.split("router picked:", 1)[1].split(";")]
    return [s.strip() for s in line.rsplit("picked:", 1)[1].split(",")]


def run_council(question, config, private, show, quota, attachments=None):
    """Run the council in a thread; after each status line, redraw the gauntlet and the run trace.
    Status lines come back through config["on_status"], so each visitor sees only their own run."""
    out, log = {}, Lines()
    config = {**config, "on_status": lambda line: log.write(line + "\n")}

    def work():
        try:
            engine = demo_council if config.get("demo") else infinity.council
            out["result"] = engine(question, infinity.private_only(config) if private else config,
                                   attachments=attachments)
        except Exception as e:  # shown on the page, never a crash
            out["error"] = infinity.redact(e, config)
    thread = threading.Thread(target=work, daemon=True)
    thread.start()

    states, picked, merging, seen, status = {"soul": "routing"}, [], False, [], "Choosing the stones"
    show(gauntlet(states, quota), status, seen)
    while thread.is_alive() or not log.lines.empty():
        try:
            line = log.lines.get(timeout=0.15)
        except queue.Empty:
            continue
        seen.append(line)
        changed = False
        match = re.match(r"\[(ok|fail|skip)\] (\w+):", line)
        if line.startswith("[route]") and "picked:" in line:
            picked = [s for s in picked_from(line) if s in STONES]
            states = {s: ("picked" if s in picked else "skipped") for s in STONES}
            changed, status = True, "Asking " + " and ".join(", ".join(picked).rsplit(", ", 1))
        elif match and merging and match.group(2) == "soul":  # the judge
            states["soul"] = "merged" if match.group(1) == "ok" else "flash"
            changed, status = True, "Merged" if match.group(1) == "ok" else "The judge's service failed, trying the next one"
        elif match and match.group(2) in picked and states.get(match.group(2)) != "answered":
            kind, stone = match.groups()
            states[stone] = "answered" if kind == "ok" else "flash"
            if not merging and len(picked) > 1 and all(states[s] == "answered" for s in picked):
                merging, changed, status = True, True, "Merging the answers"
                states["soul"] = "merging"
            else:
                changed, status = True, f"{stone.capitalize()} {'answered' if kind == 'ok' else 'is switching to its next service'}"
        show(gauntlet(states, quota, merging), status, seen)  # every line: the trace grows step by step
        if changed:
            states = {s: ("picked" if v == "flash" else v) for s, v in states.items()}  # flash plays once
            if merging and states.get("soul") == "picked":
                states["soul"] = "merging"
    thread.join()
    states = {s: ("failed" if v in ("picked", "merging", "routing") else v) for s, v in states.items()}
    return out, states, "".join(log.text)


# ---------------------------------------------------------------- page
st.set_page_config(page_title="Infinity AI", layout="wide")  # sidebar open on desktop, closed on phones
st.markdown(f"<style>{theme_css()}</style>", unsafe_allow_html=True)
st.html("<script>document.addEventListener('visibilitychange',()=>document.documentElement"
        ".classList.toggle('ia-hidden',document.hidden));</script>", unsafe_allow_javascript=True)

turns = st.session_state.setdefault("turns", [])  # finished exchanges, already rendered to HTML
soul_photo = next((p for p in (HERE / "assets" / "private" / "soul.png", HERE / "static" / "stones" / "soul.webp")
                   if p.exists()), None)
BOT = str(soul_photo) if soul_photo else ":material/hexagon:"
base_config = infinity.load_config()
owner_password = setting("DEMO_PASSWORD")


def owner_keys():
    names = {p["key"] for ps in base_config["stones"].values() for p in ps or [] if p.get("key")}
    names |= {"TAVILY_API_KEY", "CLOUDFLARE_ACCOUNT_ID"}
    return {n: setting(n) for n in names if setting(n)}


with st.sidebar:
    st.markdown('<div class="ia-brand"><h1>Infinity AI</h1><p>A router picks the stones your question needs. '
                'Each stone asks free AI services in turn, and the soul merges their answers.</p></div>',
                unsafe_allow_html=True)
    if st.button("New chat", icon=":material/add:", use_container_width=True):
        turns.clear()
    private = st.toggle("Private mode", help="Only services that do not train on your questions")

    who = st.session_state.get("who")  # None (demo), "visitor" or "owner"
    if who:
        whose = "the owner's" if who == "owner" else "your"
        names = ", ".join(sorted(VISITOR_KEYS.get(k, k) for k in st.session_state["api_keys"]))
        st.markdown(f'<p class="ia-notice">Live answers with {whose} keys: {html.escape(names)}</p>',
                    unsafe_allow_html=True)
        if who == "visitor":
            with st.expander("Save my keys"):
                st.caption("Download your keys as a file locked with a passphrase. Nothing is kept on this server; "
                           "next time, load the file under Load my keys.")
                with st.form("save_keys", clear_on_submit=True, border=False):
                    phrase = st.text_input("Passphrase (8+ characters)", type="password")
                    if st.form_submit_button("Make keys file", use_container_width=True):
                        try:
                            st.session_state["keys_file"] = keyfile.encrypt(st.session_state["api_keys"], phrase)
                        except keyfile.KeyFileError as e:
                            st.error(str(e))
                if st.session_state.get("keys_file"):
                    st.download_button("Download keys file", st.session_state["keys_file"],
                                       file_name="infinity-ai-keys.json", mime="application/json",
                                       use_container_width=True, on_click=lambda: st.session_state.pop("keys_file"))
        if st.button("Forget keys (back to demo)", use_container_width=True):
            st.session_state.pop("api_keys", None)
            st.session_state.pop("who", None)
            st.rerun()
    else:
        with st.expander("Use your own keys"):
            st.caption("Keys stay in this session's memory only: never saved, logged or shown again. "
                       "Free keys: console.groq.com, openrouter.ai, aistudio.google.com, tavily.com.")
            with st.form("visitor_keys", clear_on_submit=True, border=False):
                entered = {k: st.text_input(label, type="password", key=f"in_{k}") for k, label in VISITOR_KEYS.items()}
                if st.form_submit_button("Use these keys", use_container_width=True):
                    keys = {k: v.strip() for k, v in entered.items() if v.strip()}
                    if not keys:
                        st.error("Paste at least one key.")
                    elif any(len(v) > 300 or not v.isprintable() or " " in v for v in keys.values()):
                        st.error("That does not look like a key.")
                    else:
                        st.session_state["api_keys"], st.session_state["who"] = keys, "visitor"
                        st.rerun()
        with st.expander("Load my keys"):
            st.caption("Load a keys file you saved earlier. It is decrypted in this session's memory only.")
            with st.form("load_keys", clear_on_submit=True, border=False):
                upload = st.file_uploader("Keys file", type=["json"])
                phrase = st.text_input("Passphrase", type="password", key="load_phrase")
                if st.form_submit_button("Load keys", use_container_width=True):
                    try:
                        keys = keyfile.decrypt(upload.getvalue() if upload else b"", phrase, VISITOR_KEYS)
                        if not keys:
                            raise keyfile.KeyFileError("The file holds no usable keys.")
                        st.session_state["api_keys"], st.session_state["who"] = keys, "visitor"
                        st.rerun()
                    except keyfile.KeyFileError as e:
                        st.error(str(e))
        if owner_password:
            with st.expander("Owner"):
                with st.form("owner", clear_on_submit=True, border=False):
                    typed = st.text_input("Password", type="password")
                    if st.form_submit_button("Unlock", use_container_width=True):
                        tries = st.session_state.get("tries", 0)
                        if tries >= MAX_PASSWORD_TRIES:
                            st.error("Too many tries in this session.")
                        elif hmac.compare_digest(typed.encode(), owner_password.encode()) and owner_keys():
                            st.session_state["api_keys"], st.session_state["who"] = owner_keys(), "owner"
                            st.rerun()
                        else:
                            st.session_state.tries = tries + 1
                            time.sleep(1)  # slows down guessing
                            st.error("Wrong password.")

demo = not st.session_state.get("api_keys")
config = {**base_config, "keys": st.session_state.get("api_keys") or {}, "demo": demo}
quiet = {**config, "on_status": lambda line: None}
paid_models = {p["model"] for ps in config["stones"].values() for p in ps or []
               if p.get("paid") and infinity.secret(config, p["key"])}

if demo:
    st.markdown('<div class="ia-banner" role="status">Demo mode: answers are samples and no AI service is called. '
                'Open <b>Use your own keys</b> in the sidebar for real answers.</div>', unsafe_allow_html=True)
if paid_models:
    st.markdown('<div class="ia-banner" role="status"><span class="ia-paid">[PAID]</span> The paid tier is on, so '
                'paid models are asked first and cost money. Turn it off under <code>paid:</code> in config.yaml'
                '</div>', unsafe_allow_html=True)

quota = {} if demo else quotas(config)  # demo: no counts, each meter just says "demo"
stage = st.empty()
stage.markdown(gauntlet({}, quota), unsafe_allow_html=True)

msg = st.chat_input("Ask the stones", accept_file="multiple", file_type=files.ALLOWED,  # the + button
                    max_upload_size=files.MAX_BYTES // 1048576, max_chars=MAX_QUESTION_CHARS)
if msg and msg.files:  # files wait for a Send click; until then they stay in memory (session state) only
    named = [(f.name, f.getvalue()) for f in msg.files]
    ok, rejected = files.check_all(named)
    bad = {n for n, _ in rejected}
    st.session_state.pending = {"question": msg.text.strip() or "Describe the attached files.",
                                "attachments": ok, "rejected": rejected,
                                "names": [n for n, _ in named if n not in bad][:len(ok)]}
elif msg and msg.text.strip():
    st.session_state.pop("pending", None)
    st.session_state.run = (msg.text.strip(), None)
run = st.session_state.pop("run", None)
pending = st.session_state.get("pending")
if not turns and not run and not pending:
    st.markdown('<p class="ia-empty">Ask a question below. Use + to attach images or documents. '
                'You will see each step as the stones work on it.</p>', unsafe_allow_html=True)


def disagreements_html(result):
    if "error" in result:
        return f'<p class="ia-notice">{html.escape(result["error"])}</p>'
    tags = lambda ss: " ".join(inline(f"[{s}]") for s in ss) or '<span class="ia-none">-</span>'
    rows = "".join(f"<tr><td>{html.escape(c['claim'])}</td><td>{tags(c['agree'])}</td><td>{tags(c['disagree'])}</td>"
                   f"<td>{tags(c['silent'])}</td></tr>" for c in result["claims"])
    return ('<div class="ia-dis"><div class="ia-table"><table><thead><tr><th scope="col">Claim</th>'
            '<th scope="col">Agree</th><th scope="col">Disagree</th><th scope="col">Silent</th></tr></thead><tbody>'
            + rows + f'</tbody></table></div><p class="ia-notice">Agreement: {result["agreement"]}</p></div>')


def disagreement_section(t, i):
    """Hidden until clicked; the extra judge call runs once per answer and is kept in the session."""
    if len(t.get("answers") or {}) < 2:  # one stone: nothing to compare, so no button
        return
    if t.get("dis_open"):
        st.markdown(disagreements_html(t["dis"]), unsafe_allow_html=True)
        if st.button("Hide", key=f"hide{i}"):
            t["dis_open"] = False
            st.rerun()
    elif st.button("Show disagreements", key=f"dis{i}"):
        if "dis" not in t:
            with st.spinner("Comparing the answers"):
                cfg = infinity.private_only(quiet) if t["private"] else quiet
                t["dis"] = infinity.disagreements(t["asked"], t["answers"], cfg)
        t["dis_open"] = True
        st.rerun()


def turn_body(t, i):
    picture = (t.get("answers") or {}).get("reality")
    if isinstance(picture, infinity.Picture):  # in memory only; saved only if you click Download
        try:
            st.image(picture.data, width=512)
        except Exception:  # a broken file from the service must not crash the page
            st.error("The service sent a picture that cannot be shown.")
            return
        st.download_button("Download", picture.data, file_name="picture." + picture.mime.split("/")[-1].replace(
            "jpeg", "jpg"), mime=picture.mime, key=f"dl{i}", icon=":material/download:")
    elif t["answer"]:
        st.markdown(t["answer"], unsafe_allow_html=True)
    disagreement_section(t, i)
    if t["calls"]:
        with st.expander("Who gave what"):
            st.markdown(t["calls"], unsafe_allow_html=True)


def show_turn(t, i):
    with st.chat_message("user", avatar=":material/person:"):
        st.markdown(f'<p class="ia-question">{html.escape(t["question"])}</p>', unsafe_allow_html=True)
    with st.chat_message("assistant", avatar=BOT):
        with st.status(t["label"], state=t["state"], expanded=False):
            st.markdown(t["trace"] or "(no steps)", unsafe_allow_html=True)
        turn_body(t, i)


def with_count(question, attachments):
    n = len(attachments or [])
    return question + (f" ({n} file{'s' if n > 1 else ''} attached)" if n else "")


def preview_files(pending):
    """Name, type and size of each checked file, with a thumbnail or the start of its text. Memory only."""
    for name, a in zip(pending.get("names") or [], pending["attachments"]):
        size = f"{len(a.data) / 1024:,.0f} KB"
        kind = a.mime if a.kind == "image" else "document"
        st.markdown(f'<p class="ia-notice"><b>{html.escape(name)}</b> · {kind} · {size}</p>', unsafe_allow_html=True)
        if a.kind == "image":
            try:
                st.image(a.data, width=160)
            except Exception:  # an image Pillow cannot draw: the check already passed, so just skip the thumbnail
                pass
        else:
            text = " ".join(a.text.split())[:300]
            st.markdown(f'<p class="ia-notice">{html.escape(text)}{"…" if len(a.text) > 300 else ""}</p>',
                        unsafe_allow_html=True)


def show_pending(pending):
    """A question with files: say where they would go, and wait for Send. Nothing has been sent yet."""
    with st.chat_message("user", avatar=":material/person:"):
        shown = with_count(pending["question"], pending["attachments"] + pending["rejected"])
        st.markdown(f'<p class="ia-question">{html.escape(shown)}</p>', unsafe_allow_html=True)
    with st.chat_message("assistant", avatar=BOT):
        for name, reason in pending["rejected"]:
            st.error(f"{name}: {reason}")
        if pending["rejected"]:
            st.markdown('<p class="ia-notice">Nothing was sent. Attach only allowed files and ask again.</p>',
                        unsafe_allow_html=True)
            return
        if demo:
            preview_files(pending)
            st.markdown('<p class="ia-notice">Demo mode: this file is not sent to any AI service.</p>',
                        unsafe_allow_html=True)
        else:
            try:
                targets = infinity.file_targets(infinity.private_only(quiet) if private else quiet, "space",
                                                pending["attachments"])
            except files.FileRejected as e:
                st.error(str(e))
                return
            st.markdown(f'<p class="ia-notice">Your file will be sent to: {html.escape(", ".join(targets))}.</p>',
                        unsafe_allow_html=True)
        send, cancel, _ = st.columns([1, 1, 4])
        if send.button("Send", type="primary", use_container_width=True):
            st.session_state.run = (pending["question"], pending["attachments"])
            st.session_state.pop("pending")
            st.rerun()
        if cancel.button("Cancel", use_container_width=True):
            st.session_state.pop("pending")
            st.rerun()


def answer(question, attachments):
    question_shown = with_count(question, attachments)
    with st.chat_message("user", avatar=":material/person:"):
        st.markdown(f'<p class="ia-question">{html.escape(question_shown)}</p>', unsafe_allow_html=True)
    with st.chat_message("assistant", avatar=BOT):
        box = st.status("Choosing the stones", expanded=True)
        steps = box.empty()

        def show(gauntlet_html, status, seen):
            stage.markdown(gauntlet_html, unsafe_allow_html=True)
            box.update(label=status)
            steps.markdown(trace_html(seen), unsafe_allow_html=True)

        started_at, started = datetime.now().timestamp(), time.perf_counter()
        out, states, log = run_council(question, config, private, show, quota, attachments)
        took = time.perf_counter() - started
        stage.markdown(gauntlet(states, quota if demo else quotas(config)), unsafe_allow_html=True)
        result = out.get("result")
        trace = trace_html(log.splitlines())
        if result:
            routes = "".join(f'<li><b>{s}</b>: {html.escape(r)}</li>' for s, r in result["routes"])
            turn = {"label": f"Done in {took:.1f} s", "state": "complete", "asked": result.get("question", question),
                    "answers": result.get("answers", {}), "private": private,
                    "trace": trace + f'<ul class="ia-routes" aria-label="Why these stones">{routes}</ul>',
                    "answer": answer_html(result["answer"]),
                    "calls": ("" if demo else receipts_html(infinity.read_calls(started_at), paid_models) + "\n\n")
                    + "\n".join(result["receipts"])}
        else:
            turn = {"label": f"No answer: {out.get('error', 'every service failed')}", "state": "error",
                    "trace": trace, "answer": "", "calls": ""}
        box.update(label=turn["label"], state=turn["state"], expanded=False)
        steps.markdown(turn["trace"], unsafe_allow_html=True)
        turn["question"] = question_shown
        turns.append(turn)
        turn_body(turn, len(turns) - 1)


for i, t in enumerate(turns):
    show_turn(t, i)
wait = run and (not demo or run[1]) and rate_limited()  # demo uploads are limited too: parsing costs CPU
if wait:
    st.warning(wait)
elif run:
    answer(*run)
elif pending:
    show_pending(pending)

if turns:
    st.markdown('<p class="ia-note">Each question is answered on its own: earlier messages are not sent with it.</p>',
                unsafe_allow_html=True)
