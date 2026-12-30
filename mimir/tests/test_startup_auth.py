import secrets
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from mimir import config, server


@pytest.mark.parametrize("interactive,configured", [(True, False), (False, False), (True, True)])
def test_startup_token(monkeypatch, tmp_path, capsys, caplog, interactive, configured):
    monkeypatch.delenv("MIMIR_AUTH_TOKEN", raising=False)
    options = {"auth_token": secrets.token_urlsafe()} if configured else {}
    settings = config.Settings(_env_file=None, log_dir=tmp_path, auth_required=True, **options)
    monkeypatch.setattr(config, "_settings", settings)
    monkeypatch.setattr(server.sys.stderr, "isatty", lambda: interactive)
    monkeypatch.setattr(server.uvicorn, "run", lambda *args, **kwargs: None)
    server.main()
    out, err = capsys.readouterr()
    assert ("MIMIR_AUTH_TOKEN" in err) == (not configured)
    assert (settings.auth_token in err) == (interactive and not configured)
    assert settings.auth_token not in out + caplog.text
    assert not list(tmp_path.iterdir())


def test_bearer_bytes(monkeypatch, tmp_path):
    settings = config.Settings(_env_file=None, log_dir=tmp_path, auth_required=True)
    monkeypatch.setattr(config, "_settings", settings)
    with TestClient(server.app) as client:
        for value, status in [(settings.auth_token, 200), ("invalid", 401)]:
            with patch("mimir.middleware.auth.secrets.compare_digest", wraps=secrets.compare_digest) as compare:
                response = client.get("/v1/models", headers={"Authorization": "Bearer " + value})
                assert response.status_code == status
                assert any(a == (value.encode(), settings.auth_token.encode()) for a, _ in compare.call_args_list)
