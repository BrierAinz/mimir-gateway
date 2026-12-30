"""Optional adapter for a trusted OpenAI-compatible editing service."""

from __future__ import annotations

from mimir.providers.base import Provider


class AiderProvider(Provider):
    """OpenAI-compatible Aider coding-agent backend.

    Aider typically takes longer than a chat model because it reads and
    edits repository files. The default ``timeout`` is therefore higher
    than the base class default (120s) — see ``config.aider_timeout``.
    """

    name = "aider"

    def __repr__(self) -> str:
        return f"AiderProvider(base_url={self.base_url!r})"
