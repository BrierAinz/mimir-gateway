"""Tests for the  provider layer: registry resolution + proxying.

Backends are mocked (no live LMStudio/Ollama needed). We patch
Provider.list_models / Provider.chat / Provider.chat_stream so the
registry logic and server proxy path are exercised in isolation.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from mimir.config import get_settings
from mimir.providers import ProviderError, Registry
from mimir.providers.lmstudio import LMStudioProvider
from mimir.providers.ollama import OllamaProvider


# ── Registry resolution ─────────────────────────────────────────────
@pytest.mark.asyncio
async def test_resolve_explicit_prefix() -> None:
    reg = Registry([LMStudioProvider("http://x/v1"), OllamaProvider("http://y/v1")])
    provider, native = await reg.resolve("ollama/chat-demo")
    assert provider.name == "ollama"
    assert native == "chat-demo"


@pytest.mark.asyncio
async def test_resolve_unknown_prefix() -> None:
    reg = Registry([LMStudioProvider("http://x/v1")])
    with pytest.raises(ProviderError) as exc:
        await reg.resolve("bogus/model")
    assert exc.value.status_code == 400


@pytest.mark.asyncio
async def test_resolve_bare_name_probes_providers(monkeypatch) -> None:
    lm = LMStudioProvider("http://x/v1")
    ol = OllamaProvider("http://y/v1")

    async def lm_models(self):
        return ["code-demo"]

    async def ol_models(self):
        return ["chat-demo"]

    monkeypatch.setattr(LMStudioProvider, "list_models", lm_models)
    monkeypatch.setattr(OllamaProvider, "list_models", ol_models)

    reg = Registry([lm, ol])
    provider, native = await reg.resolve("chat-demo")
    assert provider.name == "ollama"
    assert native == "chat-demo"


@pytest.mark.asyncio
async def test_resolve_bare_name_not_found(monkeypatch) -> None:
    async def empty(self):
        return []

    monkeypatch.setattr(LMStudioProvider, "list_models", empty)
    monkeypatch.setattr(OllamaProvider, "list_models", empty)
    reg = Registry([LMStudioProvider("http://x/v1"), OllamaProvider("http://y/v1")])
    with pytest.raises(ProviderError) as exc:
        await reg.resolve("ghost-model")
    assert exc.value.status_code == 400


@pytest.mark.asyncio
async def test_aggregate_models_namespaces_ids(monkeypatch) -> None:
    async def lm_models(self):
        return ["code-demo"]

    async def ol_models(self):
        raise ProviderError("ollama down")

    monkeypatch.setattr(LMStudioProvider, "list_models", lm_models)
    monkeypatch.setattr(OllamaProvider, "list_models", ol_models)
    reg = Registry([LMStudioProvider("http://x/v1"), OllamaProvider("http://y/v1")])
    out = await reg.aggregate_models()
    # Only the reachable provider contributes; ids are namespaced.
    assert out == [("lmstudio/code-demo", "lmstudio")]


# ── Server proxy path (mocked backend) ──────────────────────────────
@pytest.fixture
def client(monkeypatch) -> TestClient:
    settings = get_settings()
    settings.auth_required = True
    settings.auth_token = "fixture-only"

    # Reset the cached registry so monkeypatches take effect.
    import mimir.server as srv

    srv._registry = None

    async def fake_chat(self, payload):
        return {
            "id": "chatcmpl-upstream",
            "object": "chat.completion",
            "created": 1,
            "model": payload["model"],
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": "hi from " + self.name},
                    "finish_reason": "stop",
                }
            ],
            "usage": {"prompt_tokens": 1, "completion_tokens": 2, "total_tokens": 3},
        }

    monkeypatch.setattr(LMStudioProvider, "chat", fake_chat)
    return TestClient(srv.app)


HDR = {"Authorization": "Bearer fixture-only"}


def test_proxy_to_lmstudio(client: TestClient) -> None:
    r = client.post(
        "/v1/chat/completions",
        headers=HDR,
        json={
            "model": "lmstudio/code-demo",
            "messages": [{"role": "user", "content": "hi"}],
        },
    )
    assert r.status_code == 200
    body = r.json()
    # Response model id is re-namespaced back to what the client asked for.
    assert body["model"] == "lmstudio/code-demo"
    assert body["choices"][0]["message"]["content"] == "hi from lmstudio"


def test_proxy_upstream_error_maps_502(client: TestClient, monkeypatch) -> None:
    async def boom(self, payload):
        raise ProviderError("connection refused", status_code=502)

    monkeypatch.setattr(LMStudioProvider, "chat", boom)
    r = client.post(
        "/v1/chat/completions",
        headers=HDR,
        json={
            "model": "lmstudio/code-demo",
            "messages": [{"role": "user", "content": "hi"}],
        },
    )
    assert r.status_code == 502
    body = r.json()
    assert body["detail"]["error"]["code"] == "provider_error"


def test_synthetic_streaming_sse(client: TestClient) -> None:
    r = client.post(
        "/v1/chat/completions",
        headers=HDR,
        json={
            "model": "mimir-responder",
            "messages": [{"role": "user", "content": "stream me"}],
            "stream": True,
        },
    )
    assert r.status_code == 200
    assert "text/event-stream" in r.headers["content-type"]
    text = r.text
    assert "chat.completion.chunk" in text
    assert "data: [DONE]" in text
    assert "stream me" in text
