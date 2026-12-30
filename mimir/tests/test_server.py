"""Tests for Mimir — auth, schema, hardcoded responder."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from mimir.config import get_settings
from mimir.server import app


@pytest.fixture
def client() -> TestClient:
    settings = get_settings()
    settings.auth_required = True
    settings.auth_token = "fixture-only"
    return TestClient(app)


def test_health_no_auth(client: TestClient) -> None:
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["version"] == "0.1.1"
    # providers map present; values are bools (False when backends are down).
    assert "providers" in body
    assert set(body["providers"]) == {"lmstudio", "ollama"}


def _err(r) -> dict:
    """Unwrap FastAPI's HTTPException envelope: {"detail": {"error": {...}}}."""
    body = r.json()
    if (
        "detail" in body
        and isinstance(body["detail"], dict)
        and "error" in body["detail"]
    ):
        return body["detail"]["error"]
    return body.get("error", body)


def test_list_models_requires_auth(client: TestClient) -> None:
    r = client.get("/v1/models")
    assert r.status_code == 401
    assert _err(r)["code"] == "missing_authorization"


def test_list_models_with_auth(client: TestClient) -> None:
    r = client.get("/v1/models", headers={"Authorization": "Bearer fixture-only"})
    assert r.status_code == 200
    data = r.json()
    assert data["object"] == "list"
    assert any(m["id"] == "mimir-responder" for m in data["data"])


def test_invalid_token_rejected(client: TestClient) -> None:
    r = client.get(
        "/v1/models",
        headers={"Authorization": "Bearer invalid"},
    )
    assert r.status_code == 401
    assert _err(r)["code"] == "invalid_token"


def test_chat_completions_happy_path(client: TestClient) -> None:
    r = client.post(
        "/v1/chat/completions",
        headers={"Authorization": "Bearer fixture-only"},
        json={
            "model": "mimir-responder",
            "messages": [{"role": "user", "content": "hello mimir"}],
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert body["object"] == "chat.completion"
    assert body["model"] == "mimir-responder"
    assert len(body["choices"]) == 1
    assert body["choices"][0]["message"]["role"] == "assistant"
    assert "Mimir v0.1.1" in body["choices"][0]["message"]["content"]
    assert "hello mimir" in body["choices"][0]["message"]["content"]


def test_chat_completions_unknown_model(client: TestClient) -> None:
    r = client.post(
        "/v1/chat/completions",
        headers={"Authorization": "Bearer fixture-only"},
        json={
            "model": "gpt-9000",
            "messages": [{"role": "user", "content": "hi"}],
        },
    )
    assert r.status_code == 400
    assert _err(r)["code"] == "model_not_found"


def test_chat_completions_empty_messages_rejected(client: TestClient) -> None:
    r = client.post(
        "/v1/chat/completions",
        headers={"Authorization": "Bearer fixture-only"},
        json={"model": "mimir-responder", "messages": []},
    )
    assert r.status_code == 422  # Pydantic validation


def test_chat_completions_no_auth(client: TestClient) -> None:
    r = client.post(
        "/v1/chat/completions",
        json={
            "model": "mimir-responder",
            "messages": [{"role": "user", "content": "hi"}],
        },
    )
    assert r.status_code == 401
