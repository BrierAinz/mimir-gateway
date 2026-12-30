"""Intent router .

When a client requests the trigger model (default "auto"), the router
asks a small classifier model (classifier on LMStudio by default) to
label the request with one intent category, then maps that category to
a concrete "provider/model" target.

Design choices:
- The classifier is reached through the same Registry/Provider plumbing,
  so it benefits from the existing httpx + error handling.
- Classification is best-effort: any failure (router model down, weird
  output, empty response) falls back to `router_default_route`. The
  gateway must never hard-fail just because the classifier hiccuped.
- We constrain the classifier with a tight system prompt + low max_tokens
  and then fuzzy-match its output against the known categories, so minor
  formatting drift ("Category: code") still resolves.
"""

from __future__ import annotations

import json
import logging

from mimir.config import Settings
from mimir.providers import ProviderError, Registry

logger = logging.getLogger("mimir.router")

_SYSTEM_PROMPT = (
    "You are an intent classifier for an LLM gateway. "
    "Read the user's latest message and reply with EXACTLY ONE word: "
    "the category that best fits. Allowed categories: {categories}. "
    "Reply with the single category word only — no punctuation, no explanation."
)


class Router:
    """Classifies a request and resolves it to a target 'provider/model'."""

    def __init__(self, settings: Settings, registry: Registry) -> None:
        self.settings = settings
        self.registry = registry
        try:
            self.routes: dict[str, str] = json.loads(settings.router_routes_json)
        except (json.JSONDecodeError, TypeError) as exc:
            logger.warning("invalid router_routes_json, routing table empty: %s", exc)
            self.routes = {}
        self.default_route = settings.router_default_route

    @property
    def categories(self) -> list[str]:
        return list(self.routes)

    def matches(self, model: str) -> bool:
        """True if this incoming model id should trigger routing."""
        return self.settings.router_enabled and model == self.settings.router_trigger

    async def route(self, messages: list[dict]) -> tuple[str, str]:
        """Return (target_model, category). Falls back gracefully.

        target_model is a 'provider/model' string ready to hand to the
        registry. category is the label chosen (or 'default').
        """
        if not self.routes:
            return self.default_route, "default"

        category = await self._classify(messages)
        if category and category in self.routes:
            return self.routes[category], category

        logger.info("router fell back to default (category=%r)", category)
        return self.default_route, "default"

    async def _classify(self, messages: list[dict]) -> str | None:
        """Ask the classifier model for one category word. None on any failure."""
        provider = self.registry.get(self.settings.router_provider)
        if provider is None:
            logger.warning(
                "router provider %r not registered", self.settings.router_provider
            )
            return None

        user_text = ""
        for m in reversed(messages):
            if m.get("role") == "user":
                user_text = m.get("content", "")
                break
        if not user_text:
            return None

        system = _SYSTEM_PROMPT.format(categories=", ".join(self.categories))
        payload = {
            "model": self.settings.router_model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user_text[:2000]},
            ],
            "temperature": 0.0,
            "max_tokens": 8,
            "stream": False,
        }

        try:
            raw = await provider.chat(payload)
        except ProviderError as exc:
            logger.warning("router classify failed: %s", exc)
            return None

        try:
            content = raw["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            return None

        return self._normalise(content)

    def _normalise(self, content: str) -> str | None:
        """Map a possibly-messy classifier reply to a known category."""
        text = (content or "").strip().lower()
        if not text:
            return None
        # Exact word match first.
        if text in self.routes:
            return text
        # Fuzzy: find any category mentioned as a substring/word in the reply.
        for cat in self.routes:
            if cat in text:
                return cat
        return None
