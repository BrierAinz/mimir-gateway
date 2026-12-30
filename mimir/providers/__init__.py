"""Mimir provider layer.

Exposes the Provider base, concrete backends, and the Registry that
maps model ids to providers.
"""

from __future__ import annotations

from mimir.providers.aider import AiderProvider
from mimir.providers.base import Provider, ProviderError
from mimir.providers.lmstudio import LMStudioProvider
from mimir.providers.ollama import OllamaProvider
from mimir.providers.registry import Registry

__all__ = [
    "Provider",
    "ProviderError",
    "AiderProvider",
    "LMStudioProvider",
    "OllamaProvider",
    "Registry",
]
