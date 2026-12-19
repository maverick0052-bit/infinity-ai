"""Checks the rules config.yaml must follow (no network)."""
import infinity

STONES = infinity.load_config(paid=False)["stones"]  # the file's own lists; learn may change their order


def test_config_rules():
    for stone, providers in STONES.items():
        for i, p in enumerate(providers or []):
            assert not p["model"].startswith("cloudflare/")  # Cloudflare stays off
            if p["model"].startswith("gemini/"):
                assert p["daily_limit"] == 20
            assert "trains_on_free_data" in p, f"{p['model']} has no privacy mark"
            if not p.get("key"):  # keyless
                assert p["trains_on_free_data"] == "unknown" and p["shared"] is True
                keyed = sum(1 for x in providers if x.get("key"))
                assert i >= min(2, keyed), f"keyless {p['model']} is ahead of keyed providers in {stone}"
