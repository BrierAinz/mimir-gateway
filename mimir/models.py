"""OpenAI-compatible request/response models.

Only the fields below are supported.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ChatMessage(BaseModel):
    """A single message in the conversation history."""

    role: Literal["system", "user", "assistant", "tool"]
    content: str
    name: str | None = None


class ChatCompletionRequest(BaseModel):
    """OpenAI-compatible Chat Completions request body.

    Reference: https://platform.openai.com/docs/api-reference/chat/create
    """

    model: str = Field(
        ..., description="Model identifier. Try 'mimir-responder' for diagnostics."
    )
    messages: list[ChatMessage] = Field(
        ..., min_length=1, description="Conversation history."
    )
    temperature: float = Field(default=1.0, ge=0.0, le=2.0)
    top_p: float = Field(default=1.0, ge=0.0, le=1.0)
    n: int = Field(default=1, ge=1, le=8)
    max_tokens: int | None = Field(
        default=None, description="Cap on tokens to generate. None = provider default."
    )
    stream: bool = Field(
        default=False, description="Server-sent events. Available for chat requests."
    )
    stop: str | list[str] | None = None
    presence_penalty: float = Field(default=0.0, ge=-2.0, le=2.0)
    frequency_penalty: float = Field(default=0.0, ge=-2.0, le=2.0)
    user: str | None = Field(
        default=None,
        description="Stable identifier for the end-user. Used for rate limiting.",
    )


class ChatCompletionChoice(BaseModel):
    """One generated completion (n=1)."""

    index: int
    message: ChatMessage
    finish_reason: Literal["stop", "length", "content_filter", "tool_calls"] = "stop"


class Usage(BaseModel):
    """Token accounting — the diagnostic responder returns zeros."""

    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


class ChatCompletionResponse(BaseModel):
    """OpenAI-compatible Chat Completions response."""

    id: str
    object: Literal["chat.completion"] = "chat.completion"
    created: int
    model: str
    choices: list[ChatCompletionChoice]
    usage: Usage


class ModelCard(BaseModel):
    """Single model in /v1/models response."""

    id: str
    object: Literal["model"] = "model"
    created: int
    owned_by: str = "mimir"


class ModelList(BaseModel):
    """Response body for GET /v1/models."""

    object: Literal["list"] = "list"
    data: list[ModelCard]


class ErrorDetail(BaseModel):
    message: str
    type: str
    param: str | None = None
    code: str | None = None


class ErrorResponse(BaseModel):
    """OpenAI-compatible error envelope."""

    error: ErrorDetail
