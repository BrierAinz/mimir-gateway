"""Mimir FastAPI application.

Exposes an OpenAI-compatible /v1/chat/completions endpoint plus
/v1/models and /health. The gateway routes requests to real backends
(LMStudio / Ollama) via the provider Registry, with the synthetic
"mimir-responder" kept as an always-available diagnostic model.
"""

from __future__ import annotations

import json
import logging
import sys
import time
import uuid

import uvicorn
from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import StreamingResponse

from mimir.config import Settings, get_settings
from mimir.middleware.auth import require_auth
from mimir.models import (
    ChatCompletionChoice,
    ChatCompletionRequest,
    ChatCompletionResponse,
    ChatMessage,
    ErrorDetail,
    ModelCard,
    ModelList,
    Usage,
)
from mimir.providers import ProviderError, Registry
from mimir.router import Router

logger = logging.getLogger("mimir")

SYNTHETIC_MODEL = "mimir-responder"

# ── App ─────────────────────────────────────────────────────────────
app = FastAPI(
    title="Mimir",
    description="OpenAI-compatible gateway bridging LLM clients to local models and sub-agents.",
    version="0.1.1",
    docs_url="/docs",
    redoc_url=None,
)


def get_registry() -> Registry:
    """Build (and cache) the provider registry from settings."""
    global _registry
    if _registry is None:
        _registry = Registry.from_settings(get_settings())
    return _registry


def get_router() -> Router:
    """Build (and cache) the intent router from settings + registry."""
    global _router
    if _router is None:
        _router = Router(get_settings(), get_registry())
    return _router


_registry: Registry | None = None
_router: Router | None = None


# ── Endpoints ───────────────────────────────────────────────────────
@app.get("/health", tags=["meta"])
async def health() -> dict:
    """Liveness probe. No auth required. Reports reachable providers."""
    registry = get_registry()
    providers = {}
    for p in registry.providers:
        providers[p.name] = await p.healthy()
    return {"status": "ok", "version": "0.1.1", "providers": providers}


@app.get("/v1/models", response_model=ModelList, tags=["openai"])
async def list_models(_user: str = Depends(require_auth)) -> ModelList:
    """OpenAI-compatible model listing: synthetic model + all reachable backends."""
    registry = get_registry()
    now = int(time.time())
    cards = [ModelCard(id=SYNTHETIC_MODEL, created=now, owned_by="mimir")]
    for exposed_id, owner in await registry.aggregate_models():
        cards.append(ModelCard(id=exposed_id, created=now, owned_by=owner))
    return ModelList(data=cards)


@app.post(
    "/v1/chat/completions",
    tags=["openai"],
    responses={
        400: {"description": "Bad request"},
        401: {"description": "Unauthorized"},
        502: {"description": "Upstream provider error"},
    },
)
async def chat_completions(
    request: ChatCompletionRequest,
    user: str = Depends(require_auth),
):
    """OpenAI-compatible chat completions.

    - model == "mimir-responder": synthetic diagnostic echo (no backend).
    - otherwise: resolved to a provider and proxied (streaming or not).
    """
    settings = get_settings()
    registry = get_registry()

    # Synthetic diagnostic model — never touches a backend.
    if request.model == SYNTHETIC_MODEL:
        response = _synthetic_response(request, user)
        _log_request(settings, user, request, response.model, streamed=request.stream)
        if request.stream:
            return _sse_from_response(response)
        return response

    # Intent routing: if the client asked for the trigger model (e.g. "auto"),
    # classify the request and rewrite the target to a concrete provider/model.
    effective_model = request.model
    routed_category: str | None = None
    router = get_router()
    if router.matches(request.model):
        messages = [m.model_dump() for m in request.messages]
        effective_model, routed_category = await router.route(messages)
        logger.info(
            "router: %s -> %s (category=%s)",
            request.model,
            effective_model,
            routed_category,
        )

    # Resolve to a real provider.
    try:
        provider, native_model = await registry.resolve(effective_model)
    except ProviderError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={
                "error": ErrorDetail(
                    message=exc.message,
                    type="invalid_request_error",
                    param="model",
                    code="model_not_found",
                ).model_dump()
            },
        ) from exc

    # Build the upstream payload: pass through, but swap in the native model id.
    payload = request.model_dump(exclude_none=True)
    payload["model"] = native_model

    # ── Streaming path ──────────────────────────────────────────────
    if request.stream:
        _log_request(
            settings,
            user,
            request,
            provider.name,
            streamed=True,
            category=routed_category,
        )

        async def relay():
            try:
                async for chunk in provider.chat_stream(payload):
                    yield chunk
            except ProviderError as exc:
                err = {
                    "error": {
                        "message": exc.message,
                        "type": "upstream_error",
                        "code": "provider_error",
                    }
                }
                yield f"data: {json.dumps(err)}\n\n".encode()
                yield b"data: [DONE]\n\n"

        return StreamingResponse(
            relay(),
            media_type="text/event-stream",
            headers={"X-Mimir-Route": effective_model},
        )

    # ── Non-streaming path ──────────────────────────────────────────
    try:
        try:
            raw = await provider.chat(payload)
        except ProviderError as failure:
            # Never replay an editing request, a client error or a partial stream.
            backup = settings.failover_route
            if (
                failure.status_code < 500
                or provider.name == "aider"
                or not backup
                or "/" not in backup
                or backup.split("/", 1)[0] in (provider.name, "aider")
            ):
                raise
            provider, native_model = await registry.resolve(backup)
            effective_model = backup
            routed_category = "failover"
            raw = await provider.chat({**payload, "model": native_model})
    except ProviderError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={
                "error": ErrorDetail(
                    message=exc.message,
                    type="upstream_error",
                    code="provider_error",
                ).model_dump()
            },
        ) from exc

    # Re-namespace the model id in the response. For a routed request the
    # client asked for "auto", so surface the concrete target they actually
    # got; otherwise echo back exactly what they requested.
    raw["model"] = effective_model if routed_category else request.model
    _log_request(
        settings, user, request, provider.name, streamed=False, category=routed_category
    )
    return raw


# ── Helpers ─────────────────────────────────────────────────────────
def _synthetic_response(
    request: ChatCompletionRequest, user: str
) -> ChatCompletionResponse:
    """Diagnostic echo responder for the synthetic 'mimir-responder' model."""
    user_text = request.messages[-1].content if request.messages else ""
    snippet = (user_text or "").strip()
    if len(snippet) > 200:
        snippet = snippet[:200] + "…"
    reply = (
        f"🪞 Mimir v0.1.1 (synthetic responder)\n"
        f"user: {user}\n"
        f"echo: {snippet!r}\n"
        f"\n"
        f"This is the built-in diagnostic model. Use 'lmstudio/<model>' or "
        f"'ollama/<model>' to reach a real backend."
    )
    return ChatCompletionResponse(
        id=f"chatcmpl-{uuid.uuid4().hex[:24]}",
        created=int(time.time()),
        model=request.model,
        choices=[
            ChatCompletionChoice(
                index=0,
                message=ChatMessage(role="assistant", content=reply),
                finish_reason="stop",
            ),
        ],
        usage=Usage(prompt_tokens=0, completion_tokens=0, total_tokens=0),
    )


def _sse_from_response(response: ChatCompletionResponse) -> StreamingResponse:
    """Turn a non-streaming response into a single-chunk SSE stream."""

    async def gen():
        content = response.choices[0].message.content if response.choices else ""
        chunk = {
            "id": response.id,
            "object": "chat.completion.chunk",
            "created": response.created,
            "model": response.model,
            "choices": [
                {
                    "index": 0,
                    "delta": {"role": "assistant", "content": content},
                    "finish_reason": None,
                }
            ],
        }
        yield f"data: {json.dumps(chunk)}\n\n".encode()
        done = {
            "id": response.id,
            "object": "chat.completion.chunk",
            "created": response.created,
            "model": response.model,
            "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
        }
        yield f"data: {json.dumps(done)}\n\n".encode()
        yield b"data: [DONE]\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream")


def _log_request(
    settings: Settings,
    user: str,
    request: ChatCompletionRequest,
    routed_to: str,
    *,
    streamed: bool,
    category: str | None = None,
) -> None:
    """Append a JSON line per request. Best-effort, never raises."""
    try:
        log_path = settings.log_dir / "requests.jsonl"
        record = {
            "ts": time.time(),
            "user": user,
            "request_model": request.model,
            "routed_to": routed_to,
            "route_category": category,
            "streamed": streamed,
            "request_n_messages": len(request.messages),
            "request_max_tokens": request.max_tokens,
        }
        with log_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record) + "\n")
    except Exception as exc:  # noqa: BLE001 — logging must never break the request
        logger.warning("log write failed: %s", exc)


# ── Entrypoint ──────────────────────────────────────────────────────
def main() -> None:
    """Run uvicorn with Mimir config."""
    settings = get_settings()
    if settings.auth_required and "auth_token" not in settings.model_fields_set:
        notice = "Temporary bearer token generated"
        if sys.stderr.isatty():
            notice += f": {settings.auth_token}"
        print(f"{notice}. Set MIMIR_AUTH_TOKEN to use a persistent token.", file=sys.stderr)
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s %(name)s %(levelname)s %(message)s",
    )
    logger.info(
        "starting Mimir v0.1.1 on %s:%d (auth_required=%s)",
        settings.host,
        settings.port,
        settings.auth_required,
    )
    uvicorn.run(
        "mimir.server:app",
        host=settings.host,
        port=settings.port,
        log_level=settings.log_level.lower(),
        reload=False,
    )


if __name__ == "__main__":
    main()
