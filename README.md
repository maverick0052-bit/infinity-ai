# Infinity AI

Infinity AI answers questions with free AI services. A router sends each question to one or more specialised "stones". Each stone tries its free providers in order and falls back to the next one when a provider is busy, rate-limited or out of quota. When several stones answer, a judge model merges their answers and tags each point with its source.

It runs as a command-line tool and as a Streamlit web app.

## Features

- **Six stones:** `mind` (reasoning and maths), `power` (code), `time` (web search), `space` (long documents and images), `reality` (image generation), `soul` (routing and judging).
- **Automatic fallback** across free providers (Groq, Gemini, OpenRouter, NVIDIA NIM, Cohere, Kilo, Pollinations and others), configured in `config.yaml`, with an optional local Ollama model as the last resort.
- **Council mode:** a router picks up to three stones, asks them in parallel, and a judge merges the answers. An optional extra call lists where the stones disagree.
- **File and image attachments** (pdf, docx, txt, md, csv, png, jpg, webp), checked by content and sent only to providers that can read them.
- **Private mode:** uses only providers marked as not training on your data.
- **Learning:** every call is logged locally; `learn` reorders providers by success rate, speed and judge score.
- **Safe public web app:** demo mode by default, bring-your-own-key for visitors, and the owner's keys only behind a password.

## Requirements

- Python 3.12 or newer
- Free API keys for the providers you want to use (see [PROVIDERS.md](PROVIDERS.md)). Groq, OpenRouter, Gemini and Tavily are a good start.

## Install

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
```

On macOS or Linux, use `source .venv/bin/activate` and `cp .env.example .env`.

## Configure

Put your keys in `.env`. Empty keys are skipped. `.env` is ignored by Git.

Providers, their order and their limits are in `config.yaml`.

## Run

| Task | Command |
| --- | --- |
| Ask one stone | `python infinity.py ask power "Reverse a string in Python"` |
| Council (router + judge) | `python infinity.py council "How do I read a CSV file?"` |
| Attach files | add `--file report.pdf` |
| Private mode | add `--private` |
| Show disagreements | add `--disagreements` to `council` |
| Reorder providers from the log | `python infinity.py learn --dry-run` |
| Check your keys | `python check_keys.py` |
| Web app | `streamlit run app.py` |

## Web app

The web app starts in **demo mode**: it shows sample answers and calls no AI service. For real answers, a visitor pastes their own keys in the sidebar. Those keys stay in that browser session's memory only; they are never saved, logged or shown again. With **Save my keys** they can download their keys as a passphrase-encrypted file and load it on a later visit; the server never stores it.

The owner's keys are used only after the owner types the password set in `DEMO_PASSWORD`. Without that secret, the owner's keys are never used. Live questions are rate-limited per session, and file uploads are available only in live mode.

### Deploy on Streamlit Community Cloud

1. Sign in at [share.streamlit.io](https://share.streamlit.io) with GitHub and choose **Create app**.
2. Repository `maverick0052-bit/infinity-ai`, branch `main`, main file `app.py`.
3. Under **Advanced settings**, choose Python 3.12 or newer.
4. Optional: paste your secrets in the format of [`.streamlit/secrets.toml.example`](.streamlit/secrets.toml.example). Set `DEMO_PASSWORD` only if you want to use your own keys on the hosted app.

## Tests

```powershell
python -m pytest
```

The tests run offline and use no keys.

## Limitations

- Free tiers have rate and daily limits; fallback stretches them but cannot remove them.
- Some free providers may use prompts for training. Do not send personal or confidential data.
- On a shared host, the call log and daily counters reset when the app restarts.

## Images

The stone images in `static/stones/` are used for illustration and will be removed on request. If they are missing, the app draws its own gems.

## License

MIT. See [LICENSE](LICENSE).
