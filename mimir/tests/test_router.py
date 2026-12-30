"""Tests for the  intent router.

The classifier backend is mocked. We verify category->route mapping,
graceful fallback on bad/empty/failed classification, the matches()
trigger gate, and the full server path when a client requests model="auto".
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from mimir.config import Settings
from mimir.providers import ProviderError, Registry
from mimir.providers.lmstudio import LMStudioProvider
from mimir.providers.ollama import OllamaProvider
from mimir.router import Router


def _settings(**over) -> Settings:
    s = Settings()
    s.router_enabled = True
    s.router_provider = "lmstudio"
    s.router_trigger = "auto"
    s.router_default_route = "lmstudio/code-demo"
    s.router_routes_json = '{"code":"lmstudio/code-demo","chat":"ollama/chat-demo"}'
    for k, v in over.items():
        setattr(s, k, v)
    return s


def _registry() -> Registry:
    return Registry([LMStudioProvider("http://x/v1"), OllamaProvider("http://y/v1")])


# ── matches() gate ──────────────────────────────────────────────────
def test_matches_only_trigger_when_enabled() -> None:
    r = Router(_settings(), _registry())
    assert r.matches("auto") is True
    assert r.matches("lmstudio/foo") is False


def test_matches_false_when_disabled() -> None:
    r = Router(_settings(router_enabled=False), _registry())
    assert r.matches("auto") is False


# ── classification + routing ────────────────────────────────────────
def _patch_classifier(monkeypatch, reply: str):
    async def fake_chat(self, payload):
        return {"choices": [{"message": {"role": "assistant", "content": reply}}]}

    monkeypatch.setattr(LMStudioProvider, "chat", fake_chat)


@pytest.mark.asyncio
async def test_route_code_category(monkeypatch) -> None:
    _patch_classifier(monkeypatch, "code")
    r = Router(_settings(), _registry())
    target, cat = await r.route([{"role": "user", "content": "fix this python bug"}])
    assert target == "lmstudio/code-demo"
    assert cat == "code"


@pytest.mark.asyncio
async def test_route_chat_category(monkeypatch) -> None:
    _patch_classifier(monkeypatch, "chat")
    r = Router(_settings(), _registry())
    target, cat = await r.route([{"role": "user", "content": "how are you?"}])
    assert target == "ollama/chat-demo"
    assert cat == "chat"


@pytest.mark.asyncio
async def test_route_fuzzy_match(monkeypatch) -> None:
    # Classifier adds noise; normaliser should still find the category word.
    _patch_classifier(monkeypatch, "Category: CODE.")
    r = Router(_settings(), _registry())
    target, cat = await r.route([{"role": "user", "content": "refactor"}])
    assert cat == "code"
    assert target == "lmstudio/code-demo"


@pytest.mark.asyncio
async def test_route_unknown_category_falls_back(monkeypatch) -> None:
    _patch_classifier(monkeypatch, "banana")
    r = Router(_settings(), _registry())
    target, cat = await r.route([{"role": "user", "content": "??"}])
    assert cat == "default"
    assert target == "lmstudio/code-demo"


@pytest.mark.asyncio
async def test_route_classifier_down_falls_back(monkeypatch) -> None:
    async def boom(self, payload):
        raise ProviderError("router model offline")

    monkeypatch.setattr(LMStudioProvider, "chat", boom)
    r = Router(_settings(), _registry())
    target, cat = await r.route([{"role": "user", "content": "hi"}])
    assert cat == "default"
    assert target == "lmstudio/code-demo"


# ── full server path with model="auto" ──────────────────────────────
@pytest.fixture
def routed_client(monkeypatch) -> TestClient:
    import mimir.server as srv
    from mimir.config import get_settings

    s = get_settings()
    s.auth_required = False
    s.router_enabled = True
    s.router_provider = "lmstudio"
    s.router_trigger = "auto"
    s.router_default_route = "lmstudio/code-demo"
    s.router_routes_json = '{"code":"lmstudio/code-demo","chat":"ollama/chat-demo"}'

    # Reset caches so the new settings take effect.
    srv._registry = None
    srv._router = None

    # Classifier says "chat" -> should route to ollama/chat-demo.
    async def fake_classify(self, payload):
        return {"choices": [{"message": {"role": "assistant", "content": "chat"}}]}

    # The downstream chat call (ollama) returns a normal completion.
    async def fake_serve(self, payload):
        return {
            "id": "chatcmpl-routed",
            "object": "chat.completion",
            "created": 1,
            "model": payload["model"],
            "choices": [
                {
                    "index": 0,
                    "message": {
                        "role": "assistant",
                        "content": "served by " + self.name,
                    },
                    "finish_reason": "stop",
                }
            ],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        }

    monkeypatch.setattr(LMStudioProvider, "chat", fake_classify)
    monkeypatch.setattr(OllamaProvider, "chat", fake_serve)
    return TestClient(srv.app)


def test_server_auto_routes_to_target(routed_client: TestClient) -> None:
    r = routed_client.post(
        "/v1/chat/completions",
        json={"model": "auto", "messages": [{"role": "user", "content": "hey there"}]},
    )
    assert r.status_code == 200
    body = r.json()
    # Routed to ollama/chat-demo, response model id surfaces the concrete target.
    assert body["model"] == "ollama/chat-demo"
    assert body["choices"][0]["message"]["content"] == "served by ollama"
