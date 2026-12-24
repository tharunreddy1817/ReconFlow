from abc import ABC, abstractmethod
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field

from app.agent.models import ToolCall


class ProviderError(Exception):
    pass


class ProviderConfigurationError(ProviderError):
    pass


class ProviderRequestError(ProviderError):
    pass


class ProviderResponseError(ProviderError):
    pass


class FinishReason(str, Enum):

    STOP = "STOP"
    TOOL_CALLS = "TOOL_CALLS"
    LENGTH = "LENGTH"
    CONTENT_FILTER = "CONTENT_FILTER"
    REFUSAL = "REFUSAL"
    UNKNOWN = "UNKNOWN"


class TokenUsage(BaseModel):

    input_tokens: int = Field(
        default=0,
        ge=0,
    )

    output_tokens: int = Field(
        default=0,
        ge=0,
    )

    @property
    def total_tokens(self) -> int:

        return (
            self.input_tokens
            + self.output_tokens
        )


class ProviderResponse(BaseModel):

    content: str | None = None

    tool_calls: list[ToolCall] = Field(
        default_factory=list
    )

    finish_reason: FinishReason

    usage: TokenUsage = Field(
        default_factory=TokenUsage
    )

    model_name: str | None = None

    response_id: str | None = None


class BaseLLMProvider(ABC):

    @abstractmethod
    def generate(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> ProviderResponse:

        raise NotImplementedError