"""Ollama provider.

Ollama ships an OpenAI-compatible surface at /v1 (default
http://localhost:11434/v1), so this is a thin concrete wrapper.
"""

from __future__ import annotations

from mimir.providers.base import Provider


class OllamaProvider(Provider):
    """OpenAI-compatible Ollama backend."""

    name = "ollama"

    def __repr__(self) -> str:
        return f"OllamaProvider(base_url={self.base_url!r})"
