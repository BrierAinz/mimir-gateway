"""Provider abstraction.

A Provider knows how to forward an OpenAI-compatible chat request to a
concrete backend (LMStudio, Ollama, …) and return the parsed response.
Backends that are already OpenAI-compatible (LMStudio, Ollama's /v1)
share almost all logic, so the base class does the heavy lifting and
subclasses only declare their name + base URL.
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from typing import Any

import httpx

logger = logging.getLogger("mimir.providers")


class ProviderError(Exception):
    """Raised when a backend is unreachable or returns an error.

    Carries an HTTP status so the server can map it to an OpenAI-style
    error envelope (502 for upstream failures, etc.).
    """

    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class Provider(ABC):
    """Base class for an OpenAI-compatible upstream backend."""

    #: Short identifier used in routing + model-prefix matching (e.g. "lmstudio").
    name: str

    def __init__(self, base_url: str, *, timeout: float = 120.0) -> None:
        # Normalise: strip trailing slash so we can append /chat/completions cleanly.
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    # ── Health ──────────────────────────────────────────────────────
    async def healthy(self) -> bool:
        """Best-effort liveness check: can we list models?"""
        try:
            await self.list_models()
            return True
        except Exception as exc:  # noqa: BLE001
            logger.debug("provider %s unhealthy: %s", self.name, exc)
            return False

    # ── Models ──────────────────────────────────────────────────────
    async def list_models(self) -> list[str]:
        """Return model ids advertised by the backend's /models endpoint."""
        url = f"{self.base_url}/models"
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            try:
                resp = await client.get(url)
                resp.raise_for_status()
            except httpx.HTTPError as exc:
                raise ProviderError(f"{self.name}: cannot list models: {exc}") from exc
        try:
            data = resp.json()["data"]
            if not isinstance(data, list) or any(
                not isinstance(row, dict) for row in data
            ):
                raise ValueError
        except (KeyError, TypeError, ValueError) as error:
            raise ProviderError("Invalid upstream model list") from error
        return [m.get("id", "") for m in data if m.get("id")]

    # ── Chat (non-streaming) ────────────────────────────────────────
    async def chat(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Forward a chat completion request and return the raw JSON dict.

        `payload` is an OpenAI-compatible request body. We pass it through
        largely untouched; the model name should already be the upstream's
        native model id (the router/registry strips any mimir prefix).
        """
        url = f"{self.base_url}/chat/completions"
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            try:
                resp = await client.post(url, json=payload)
                resp.raise_for_status()
            except httpx.HTTPStatusError as exc:
                body = "request rejected"
                raise ProviderError(
                    f"{self.name} upstream {exc.response.status_code}: {body}",
                    status_code=502
                    if exc.response.status_code >= 500
                    else exc.response.status_code,
                ) from exc
            except httpx.HTTPError as exc:
                raise ProviderError(f"{self.name}: request failed: {exc}") from exc
        try:
            result = resp.json()
        except ValueError as error:
            raise ProviderError("Invalid upstream JSON") from error
        if not isinstance(result, dict) or not isinstance(result.get("choices"), list):
            raise ProviderError("Invalid upstream chat response")
        return result

    # ── Chat (streaming) ────────────────────────────────────────────
    async def chat_stream(self, payload: dict[str, Any]) -> AsyncIterator[bytes]:
        """Yield raw SSE chunks (`data: {...}\\n\\n`) from the backend.

        The upstream is OpenAI-compatible, so its SSE frames are already in
        the shape clients expect — we relay them verbatim.
        """
        url = f"{self.base_url}/chat/completions"
        stream_payload = {**payload, "stream": True}
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            try:
                async with client.stream("POST", url, json=stream_payload) as resp:
                    if resp.status_code >= 400:
                        body = "stream rejected"
                        raise ProviderError(
                            f"{self.name} upstream {resp.status_code}: {body}",
                            status_code=502,
                        )
                    async for raw in resp.aiter_raw():
                        if raw:
                            yield raw
            except httpx.HTTPError as exc:
                raise ProviderError(f"{self.name}: stream failed: {exc}") from exc

    @abstractmethod
    def __repr__(self) -> str:  # pragma: no cover - trivial
        ...
