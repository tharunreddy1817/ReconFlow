import json
import os

from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from openai import OpenAI, OpenAIError

from app.agent.config import AgentConfig
from app.agent.models import ToolCall

from app.agent.providers.base import (
    BaseLLMProvider,
    FinishReason,
    ProviderConfigurationError,
    ProviderRequestError,
    ProviderResponse,
    ProviderResponseError,
    TokenUsage,
)


PROJECT_ROOT = Path(__file__).resolve().parents[3]


class OpenAIProvider(BaseLLMProvider):

    def __init__(
        self,
        config: AgentConfig,
        api_key: str | None = None,
        client: Any | None = None,
    ):

        self._config = config

        if client is not None:

            self._client = client

            return

        load_dotenv(
            PROJECT_ROOT / ".env",
            override=False,
        )

        resolved_key = (
            api_key
            if api_key is not None
            else os.getenv("OPENAI_API_KEY")
        )

        if (
            not resolved_key
            or not resolved_key.strip()
        ):

            raise ProviderConfigurationError(
                "OPENAI_API_KEY is not configured"
            )

        try:

            self._client = OpenAI(
                api_key=resolved_key.strip(),
                timeout=config.timeout_seconds,
                max_retries=config.max_retries,
            )

        except OpenAIError:

            raise ProviderConfigurationError(
                "Unable to initialize OpenAI client"
            ) from None

    @staticmethod
    def _format_tools(
        tools: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:

        return [

            {
                "type": "function",

                "function": {
                    "name": tool["name"],
                    "description": tool["description"],
                    "parameters": tool["parameters"],
                    "strict": False,
                },
            }

            for tool in tools

        ]

    @staticmethod
    def _parse_tool_calls(
        raw_tool_calls: Any,
    ) -> list[ToolCall]:

        parsed_calls = []

        seen_ids = set()

        for raw_call in raw_tool_calls or []:

            if raw_call.type != "function":

                raise ProviderResponseError(
                    "Unsupported tool call type"
                )

            try:

                arguments = json.loads(
                    raw_call.function.arguments
                )

            except (
                json.JSONDecodeError,
                TypeError,
            ):

                raise ProviderResponseError(
                    "Invalid tool call arguments"
                ) from None

            if not isinstance(arguments, dict):

                raise ProviderResponseError(
                    "Tool arguments must be a JSON object"
                )

            if raw_call.id in seen_ids:

                raise ProviderResponseError(
                    "Duplicate tool call identifier"
                )

            seen_ids.add(raw_call.id)

            try:

                parsed_call = ToolCall(
                    call_id=raw_call.id,
                    tool_name=raw_call.function.name,
                    arguments=arguments,
                )

            except ValueError:

                raise ProviderResponseError(
                    "Invalid tool call structure"
                ) from None

            parsed_calls.append(parsed_call)

        return parsed_calls

    @staticmethod
    def _parse_finish_reason(
        reason: str | None,
    ) -> FinishReason:

        mapping = {
            "stop": FinishReason.STOP,
            "tool_calls": FinishReason.TOOL_CALLS,
            "length": FinishReason.LENGTH,
            "content_filter": FinishReason.CONTENT_FILTER,
        }

        if reason is None:
            return FinishReason.UNKNOWN

        return mapping.get(
            reason,
            FinishReason.UNKNOWN,
        )

    def _parse_response(
        self,
        response: Any,
    ) -> ProviderResponse:

        if not response.choices:

            raise ProviderResponseError(
                "Provider returned no response choices"
            )

        choice = response.choices[0]

        message = choice.message

        if getattr(message, "refusal", None):

            return ProviderResponse(
                content=None,
                finish_reason=FinishReason.REFUSAL,
                model_name=response.model,
                response_id=response.id,
                usage=self._parse_usage(response),
            )

        finish_reason = self._parse_finish_reason(
            choice.finish_reason
        )

        tool_calls = self._parse_tool_calls(
            message.tool_calls
        )

        if (
            finish_reason == FinishReason.TOOL_CALLS
            and not tool_calls
        ):

            raise ProviderResponseError(
                "Tool call response contains no calls"
            )

        if (
            finish_reason == FinishReason.STOP
            and tool_calls
        ):

            raise ProviderResponseError(
                "Unexpected tool calls in final response"
            )

        if (
            finish_reason == FinishReason.STOP
            and not (
                message.content
                and message.content.strip()
            )
        ):

            raise ProviderResponseError(
                "Provider returned an empty response"
            )

        return ProviderResponse(
            content=message.content,
            tool_calls=tool_calls,
            finish_reason=finish_reason,
            usage=self._parse_usage(response),
            model_name=response.model,
            response_id=response.id,
        )

    @staticmethod
    def _parse_usage(
        response: Any,
    ) -> TokenUsage:

        usage = response.usage

        if usage is None:

            return TokenUsage()

        return TokenUsage(
            input_tokens=usage.prompt_tokens,
            output_tokens=usage.completion_tokens,
        )

    def generate(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> ProviderResponse:

        if not messages:

            raise ProviderRequestError(
                "At least one message is required"
            )

        request = {
            "model": self._config.model_name,

            "messages": messages,

            "max_completion_tokens": (
                self._config.max_output_tokens
            ),

            "store": False,
        }

        if tools:

            request["tools"] = self._format_tools(
                tools
            )

            request["tool_choice"] = "auto"

            request["parallel_tool_calls"] = False

        try:

            response = (
                self._client
                .chat
                .completions
                .create(**request)
            )

        except OpenAIError:

            raise ProviderRequestError(
                "OpenAI request failed"
            ) from None

        try:

            return self._parse_response(response)

        except ProviderResponseError:

            raise

        except (
            AttributeError,
            TypeError,
            ValueError,
        ):

            raise ProviderResponseError(
                "Unable to parse provider response"
            ) from None