"""Stream one tiny reply from each provider in config.yaml and print OK or the exact error,
with the time to the first token.  Usage: python check_stream.py
Providers whose key is missing from .env are left out. Keyless providers (no key needed) are included."""
import os
import time

from infinity import FIRST_TOKEN, call, load_config, redact, take_allowance

seen = set()
for stone, providers in load_config()["stones"].items():
    for p in providers or []:
        key = p.get("key")
        if (p["model"], key) in seen or stone == "reality" or (key and not os.environ.get(key)):
            continue
        seen.add((p["model"], key))
        p = {k: v for k, v in p.items() if k != "search"}  # test the model itself; do not spend search credits
        label = f"{p['model']} ({key or 'no key needed'})"
        if not take_allowance(p):  # this test request counts against the daily limit too
            print(f"SKIP   {label}: daily limit of {p['daily_limit']} requests used up")
            continue
        start, first = time.perf_counter(), []
        try:
            call(p, "Reply with the word OK.", stone, lambda text: first or first.append(time.perf_counter() - start))
            print(f"OK     {label}: first token {first[0]:.1f}s, total {time.perf_counter() - start:.1f}s"
                  if first else f"ERROR  {label}: stream ended with no text")
        except Exception as e:
            limit = p.get("first_token", FIRST_TOKEN)
            print(f"ERROR  {label} (first-token limit {limit}s): {type(e).__name__}: {redact(e)}")
