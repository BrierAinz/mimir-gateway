"""Provider registry + model resolution.

Maps incoming model identifiers to a concrete Provider and the native
model id the backend expects. Naming convention:

    "lmstudio/<model>"  → LMStudioProvider, native id "<model>"
    "ollama/<model>"    → OllamaProvider,   native id "<model>"
    "<model>"           → first provider that advertises "<model>"
    "mimir-responder"   → reserved synthetic model (handled by server)

The registry is built once from Settings and cached.
"""

from __future__ import annotations

import logging

from mimir.config import Settings
from mimir.providers.aider import AiderProvider
from mimir.providers.base import Provider, ProviderError
from mimir.providers.lmstudio import LMStudioProvider
from mimir.providers.ollama import OllamaProvider

logger = logging.getLogger("mimir.providers")


class Registry:
    """Holds the configured providers and resolves model ids to them."""

    def __init__(self, providers: list[Provider]) -> None:
        self._providers = providers
        self._by_name = {p.name: p for p in providers}

    @classmethod
    def from_settings(cls, settings: Settings) -> Registry:
        providers: list[Provider] = [
            LMStudioProvider(settings.lmstudio_url),
            OllamaProvider(settings.ollama_url),
        ]
        # Aider is opt-in: only registered when MIMIR_CODER_AGENT_URL is set.
        # This keeps the chat path identical for users who do not run Aider.
        if settings.coder_agent_url:
            providers.append(
                AiderProvider(
                    settings.coder_agent_url,
                    timeout=settings.aider_timeout,
                )
            )
        return cls(providers)

    @property
    def providers(self) -> list[Provider]:
        return list(self._providers)

    def get(self, name: str) -> Provider | None:
        return self._by_name.get(name)

    async def resolve(self, model: str) -> tuple[Provider, str]:
        """Resolve a model id to (provider, native_model_id).

        Raises ProviderError(400) if no provider can serve the model.
        """
        # Explicit prefix form: "provider/model".
        if "/" in model:
            prefix, _, native = model.partition("/")
            provider = self._by_name.get(prefix)
            if provider is None:
                raise ProviderError(
                    f"Unknown provider prefix '{prefix}'. "
                    f"Known: {sorted(self._by_name)}.",
                    status_code=400,
                )
            return provider, native

        # Bare model name: probe providers in order, first that advertises it wins.
        for provider in self._providers:
            try:
                models = await provider.list_models()
            except ProviderError:
                continue
            if model in models:
                return provider, model

        raise ProviderError(
            f"No reachable provider advertises model '{model}'. "
            "Use the 'provider/model' form, or check that LMStudio/Ollama "
            "is running with that model loaded.",
            status_code=400,
        )

    async def aggregate_models(self) -> list[tuple[str, str]]:
        """Return [(exposed_id, owner)] across all reachable providers.

        Exposed id is namespaced as "<provider>/<model>" to keep ids unique.
        Unreachable providers are skipped silently.
        """
        out: list[tuple[str, str]] = []
        for provider in self._providers:
            try:
                models = await provider.list_models()
            except ProviderError as exc:
                logger.debug("skipping %s in model list: %s", provider.name, exc)
                continue
            for m in models:
                out.append((f"{provider.name}/{m}", provider.name))
        return out
