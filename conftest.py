import os

os.environ["LITELLM_OFFLINE_MODE"] = "true"  # LiteLLM uses its bundled price list and header lists, no downloads

import pytest  # noqa: E402

import infinity  # noqa: E402


@pytest.fixture(autouse=True)
def private_files(monkeypatch, tmp_path):
    """Tests never touch the real call log or daily counts."""
    monkeypatch.setattr(infinity, "LOG_FILE", tmp_path / "calls.db")
    monkeypatch.setattr(infinity, "USAGE_FILE", tmp_path / "usage.json")
