"""Tests for the Aider provider.

Like test_providers.py, the backend is mocked. We verify:
- AiderProvider is a valid OpenAI-compatible Provider subclass
- AiderProvider is registered with the Registry when settings.coder_agent_url is set
- AiderProvider is NOT registered when settings.coder_agent_url is None
- The 'aider/' model prefix resolves to AiderProvider
- The aider-specific timeout is honoured
- Bare names never resolve to Aider (Aider exposes no list of "models"; we use
  a synthetic single 'coder' id only in aggregate_models when explicitly added)
"""

from __future__ import annotations

import pytest

from mimir.config import Settings
from mimir.providers import AiderProvider, ProviderError, Registry


def _settings_with_aider(
    url: str = "http://localhost:8080/v1", timeout: float = 600.0
) -> Settings:
    """Build a Settings instance with the Aider endpoint configured.

    Bypasses pydantic's env-file read so the test is hermetic.
    """
    return Settings(coder_agent_url=url, aider_timeout=timeout)


def _settings_without_aider() -> Settings:
    return Settings(coder_agent_url=None)


# ── Class shape ─────────────────────────────────────────────────────
def test_aider_provider_is_a_provider() -> None:
    p = AiderProvider("http://x/v1")
    assert p.name == "aider"
    assert p.base_url == "http://x/v1"  # rstrip("/") in base class


def test_aider_provider_default_timeout() -> None:
    """Aider uses the base-class default (120s) when no timeout is passed."""
    p = AiderProvider("http://x/v1")
    assert p.timeout == 120.0


def test_aider_provider_custom_timeout() -> None:
    p = AiderProvider("http://x/v1", timeout=600.0)
    assert p.timeout == 600.0


# ── Registry wiring ─────────────────────────────────────────────────
def test_registry_includes_aider_when_configured() -> None:
    settings = _settings_with_aider()
    reg = Registry.from_settings(settings)
    names = {p.name for p in reg.providers}
    assert "aider" in names
    assert "lmstudio" in names
    assert "ollama" in names


def test_registry_omits_aider_when_unconfigured() -> None:
    """behaviour: no MIMIR_CODER_AGENT_URL → no AiderProvider."""
    settings = _settings_without_aider()
    reg = Registry.from_settings(settings)
    names = {p.name for p in reg.providers}
    assert "aider" not in names
    assert names == {"lmstudio", "ollama"}


def test_registry_aider_timeout_from_settings() -> None:
    settings = _settings_with_aider(timeout=300.0)
    reg = Registry.from_settings(settings)
    provider = reg.get("aider")
    assert provider is not None
    assert provider.timeout == 300.0


# ── Resolution ──────────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_resolve_explicit_aider_prefix() -> None:
    settings = _settings_with_aider()
    reg = Registry.from_settings(settings)
    provider, native = await reg.resolve("aider/myrepo")
    assert provider.name == "aider"
    assert native == "myrepo"


@pytest.mark.asyncio
async def test_resolve_aider_prefix_without_config_returns_400() -> None:
    """When Aider is not configured, 'aider/...' is an unknown prefix."""
    settings = _settings_without_aider()
    reg = Registry.from_settings(settings)
    with pytest.raises(ProviderError) as exc:
        await reg.resolve("aider/myrepo")
    assert exc.value.status_code == 400
    assert "aider" in str(exc.value)


@pytest.mark.asyncio
async def test_resolve_bare_name_never_returns_aider(monkeypatch) -> None:
    """Bare names should never resolve to Aider — Aider has no 'list models'.

    If a user requests a bare name that no other provider advertises, the
    request must fail with 400, not silently fall through to Aider.
    """
    from mimir.providers.lmstudio import LMStudioProvider
    from mimir.providers.ollama import OllamaProvider

    async def empty(self):
        return []

    monkeypatch.setattr(LMStudioProvider, "list_models", empty)
    monkeypatch.setattr(OllamaProvider, "list_models", empty)

    settings = _settings_with_aider()
    reg = Registry.from_settings(settings)
    with pytest.raises(ProviderError) as exc:
        await reg.resolve("anything-not-real")
    assert exc.value.status_code == 400
    assert (
        "aider" not in str(exc.value).lower()
        or "no reachable provider" in str(exc.value).lower()
    )


# ── Settings validation ─────────────────────────────────────────────
def test_aider_timeout_default_in_settings() -> None:
    s = Settings()
    assert s.aider_timeout == 600.0


def test_coder_agent_url_default_is_none() -> None:
    """Default behaviour: Aider is opt-in via env var, not on by default."""
    s = Settings()
    assert s.coder_agent_url is None
