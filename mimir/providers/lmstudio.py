"""LMStudio provider.

LMStudio exposes an OpenAI-compatible server (default http://localhost:1234/v1),
so this is a thin concrete wrapper over the base Provider.
"""

from __future__ import annotations

from mimir.providers.base import Provider


class LMStudioProvider(Provider):
    """OpenAI-compatible LMStudio backend."""

    name = "lmstudio"

    def __repr__(self) -> str:
        return f"LMStudioProvider(base_url={self.base_url!r})"
