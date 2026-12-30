"""Keep tests independent of local servers and configuration."""

import os
import pytest
from mimir import server, config
from mimir.providers.base import Provider


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    for key in list(os.environ):
        if key.upper().startswith("MIMIR_"):
            monkeypatch.delenv(key)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        config,
        "_settings",
        config.Settings(_env_file=None, log_dir=tmp_path, auth_token="fixture-only"),
    )
    monkeypatch.setattr(server, "_registry", None)
    monkeypatch.setattr(server, "_router", None)

    async def empty(self):
        return []

    monkeypatch.setattr(Provider, "list_models", empty)
