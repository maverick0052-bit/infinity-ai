"""Send one tiny request per key in .env and print OK or the exact error.  Usage: python check_keys.py"""
import os

from infinity import call, load_config, redact, tavily_search, take_allowance

config = load_config()
seen = set()
for stone, providers in config["stones"].items():
    providers = providers or []  # a stone can be empty (e.g. reality while Cloudflare is off)
    for p in providers:
        key = p.get("key")
        if not key or key in seen or stone == "reality":
            continue  # one test per key; keyless providers have no key to test
        seen.add(key)
        if not os.environ.get(key):
            print(f"{key:22} MISSING (not in .env)")
            continue
        if not take_allowance(p):  # this test request counts against the daily limit too
            print(f"{key:22} SKIP (daily limit of {p['daily_limit']} requests used up for {p['model']})")
            continue
        try:
            call({"model": p["model"], "key": key, "api_base": p.get("api_base")}, "Reply with the word OK.", stone)
            print(f"{key:22} OK ({p['model']})")
        except Exception as e:
            print(f"{key:22} ERROR ({p['model']}): {type(e).__name__}: {redact(e)}")

if os.environ.get("TAVILY_API_KEY"):
    try:
        tavily_search("test")
        print(f"{'TAVILY_API_KEY':22} OK")
    except Exception as e:
        print(f"{'TAVILY_API_KEY':22} ERROR: {type(e).__name__}: {redact(e)}")
else:
    print(f"{'TAVILY_API_KEY':22} MISSING (not in .env)")
