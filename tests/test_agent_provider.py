from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from openai import OpenAIError

from app.agent.config import AgentConfig

from app.agent.providers.base import (
    FinishReason,
    ProviderConfigurationError,
    ProviderRequestError,
    ProviderResponseError,
    TokenUsage,
)

from app.agent.providers.openai_provider import (
    OpenAIProvider,
)

import app.agent.providers.openai_provider as provider_module

@pytest.fixture
def config():

    return AgentConfig(
        provider="openai",
        model_name="test-model",
        max_output_tokens=500,
        timeout_seconds=10,
        max_retries=1,
    )


@pytest.fixture
def client():

    return MagicMock()


@pytest.fixture
def provider(config, client):

    return OpenAIProvider(
        config=config,
        client=client,
    )


def make_response(
    content=None,
    tool_calls=None,
    finish_reason="stop",
    refusal=None,
):

    message = SimpleNamespace(
        content=content,
        tool_calls=tool_calls,
        refusal=refusal,
    )

    return SimpleNamespace(
        id="response-001",
        model="test-model",
        choices=[
            SimpleNamespace(
                message=message,
                finish_reason=finish_reason,
            )
        ],
        usage=SimpleNamespace(
            prompt_tokens=100,
            completion_tokens=50,
        ),
    )


def make_raw_tool_call(
    arguments='{"invoice_id": "INV-001"}',
    call_id="call-001",
    name="get_invoice",
):

    return SimpleNamespace(
        id=call_id,
        type="function",
        function=SimpleNamespace(
            name=name,
            arguments=arguments,
        ),
    )


def test_token_usage():

    usage = TokenUsage(
        input_tokens=100,
        output_tokens=50,
    )

    assert usage.total_tokens == 150


def test_missing_api_key(
    config,
    monkeypatch,
):

    monkeypatch.delenv(
        "OPENAI_API_KEY",
        raising=False,
    )

    monkeypatch.setattr(
        "app.agent.providers.openai_provider.load_dotenv",
        lambda *args, **kwargs: None,
    )

    with pytest.raises(
        ProviderConfigurationError
    ):

        OpenAIProvider(config)


def test_client_configuration(
    config,
    monkeypatch,
):

    constructor = MagicMock()

    monkeypatch.setattr(
        "app.agent.providers.openai_provider.OpenAI",
        constructor,
    )

    OpenAIProvider(
        config,
        api_key="test-key",
    )

    constructor.assert_called_once_with(
        api_key="test-key",
        timeout=10,
        max_retries=1,
    )


def test_final_response(provider, client):

    client.chat.completions.create.return_value = (
        make_response(
            content="Investigation completed."
        )
    )

    response = provider.generate(
        messages=[
            {
                "role": "user",
                "content": "Investigate invoice",
            }
        ],
        tools=[],
    )

    assert response.content == (
        "Investigation completed."
    )

    assert response.finish_reason == (
        FinishReason.STOP
    )

    assert response.tool_calls == []

    assert response.usage.total_tokens == 150


def test_tool_call_response(provider, client):

    client.chat.completions.create.return_value = (
        make_response(
            tool_calls=[make_raw_tool_call()],
            finish_reason="tool_calls",
        )
    )

    response = provider.generate(
        messages=[
            {
                "role": "user",
                "content": "Investigate invoice",
            }
        ],
        tools=[],
    )

    assert response.finish_reason == (
        FinishReason.TOOL_CALLS
    )

    assert len(response.tool_calls) == 1

    call = response.tool_calls[0]

    assert call.call_id == "call-001"

    assert call.tool_name == "get_invoice"

    assert call.arguments == {
        "invoice_id": "INV-001"
    }


def test_multiple_tool_calls(
    provider,
    client,
):

    client.chat.completions.create.return_value = (
        make_response(
            tool_calls=[
                make_raw_tool_call(
                    call_id="call-001"
                ),
                make_raw_tool_call(
                    call_id="call-002"
                ),
            ],
            finish_reason="tool_calls",
        )
    )

    response = provider.generate(
        messages=[
            {
                "role": "user",
                "content": "Investigate",
            }
        ],
        tools=[],
    )

    assert len(response.tool_calls) == 2


@pytest.mark.parametrize(
    "arguments",
    [
        "invalid-json",
        "[1, 2, 3]",
        "null",
        '"text"',
        "123",
    ],
)
def test_invalid_tool_arguments(
    provider,
    client,
    arguments,
):

    client.chat.completions.create.return_value = (
        make_response(
            tool_calls=[
                make_raw_tool_call(
                    arguments=arguments
                )
            ],
            finish_reason="tool_calls",
        )
    )

    with pytest.raises(
        ProviderResponseError
    ):

        provider.generate(
            messages=[
                {
                    "role": "user",
                    "content": "Investigate",
                }
            ],
            tools=[],
        )


def test_duplicate_call_ids(
    provider,
    client,
):

    client.chat.completions.create.return_value = (
        make_response(
            tool_calls=[
                make_raw_tool_call(),
                make_raw_tool_call(),
            ],
            finish_reason="tool_calls",
        )
    )

    with pytest.raises(
        ProviderResponseError
    ):

        provider.generate(
            messages=[
                {
                    "role": "user",
                    "content": "Investigate",
                }
            ],
            tools=[],
        )


def test_tool_spec_conversion(
    provider,
    client,
):

    client.chat.completions.create.return_value = (
        make_response(content="Done")
    )

    tools = [
        {
            "name": "get_invoice",
            "description": "Retrieve invoice",
            "parameters": {
                "type": "object",
                "properties": {
                    "invoice_id": {
                        "type": "string"
                    }
                },
                "required": ["invoice_id"],
                "additionalProperties": False,
            },
        }
    ]

    provider.generate(
        messages=[
            {
                "role": "user",
                "content": "Investigate",
            }
        ],
        tools=tools,
    )

    request = (
        client.chat.completions.create
        .call_args.kwargs
    )

    assert request["tools"][0]["type"] == (
        "function"
    )

    assert (
        request["tools"][0]["function"]["name"]
        == "get_invoice"
    )

    assert request["tool_choice"] == "auto"

    assert request["parallel_tool_calls"] is False

    assert request["store"] is False

    assert request["max_completion_tokens"] == 500


def test_request_without_tools(
    provider,
    client,
):

    client.chat.completions.create.return_value = (
        make_response(content="Done")
    )

    provider.generate(
        messages=[
            {
                "role": "user",
                "content": "Hello",
            }
        ],
        tools=[],
    )

    request = (
        client.chat.completions.create
        .call_args.kwargs
    )

    assert "tools" not in request

    assert "tool_choice" not in request


def test_empty_messages(provider, client):

    with pytest.raises(ProviderRequestError):

        provider.generate(
            messages=[],
            tools=[],
        )

    client.chat.completions.create.assert_not_called()


def test_api_failure_sanitized(
    provider,
    client,
):

    client.chat.completions.create.side_effect = (
        OpenAIError(
            "Sensitive internal request information"
        )
    )

    with pytest.raises(
        ProviderRequestError
    ) as exc:

        provider.generate(
            messages=[
                {
                    "role": "user",
                    "content": "Investigate",
                }
            ],
            tools=[],
        )

    assert str(exc.value) == (
        "OpenAI request failed"
    )


def test_empty_response_choices(
    provider,
    client,
):

    client.chat.completions.create.return_value = (
        SimpleNamespace(choices=[])
    )

    with pytest.raises(
        ProviderResponseError
    ):

        provider.generate(
            messages=[
                {
                    "role": "user",
                    "content": "Investigate",
                }
            ],
            tools=[],
        )


def test_missing_token_usage(
    provider,
    client,
):

    raw = make_response(content="Done")

    raw.usage = None

    client.chat.completions.create.return_value = raw

    response = provider.generate(
        messages=[
            {
                "role": "user",
                "content": "Investigate",
            }
        ],
        tools=[],
    )

    assert response.usage.total_tokens == 0


@pytest.mark.parametrize(
    "reason,expected",
    [
        ("stop", FinishReason.STOP),
        ("tool_calls", FinishReason.TOOL_CALLS),
        ("length", FinishReason.LENGTH),
        (
            "content_filter",
            FinishReason.CONTENT_FILTER,
        ),
        ("unknown", FinishReason.UNKNOWN),
        (None, FinishReason.UNKNOWN),
    ],
)
def test_finish_reason_mapping(
    provider,
    reason,
    expected,
):

    assert (
        provider._parse_finish_reason(reason)
        == expected
    )


def test_model_refusal(provider, client):

    client.chat.completions.create.return_value = (
        make_response(
            refusal="Request refused"
        )
    )

    response = provider.generate(
        messages=[
            {
                "role": "user",
                "content": "Investigate",
            }
        ],
        tools=[],
    )

    assert response.finish_reason == (
        FinishReason.REFUSAL
    )

    assert response.tool_calls == []


def test_missing_requested_tool_calls(
    provider,
    client,
):

    client.chat.completions.create.return_value = (
        make_response(
            finish_reason="tool_calls",
            tool_calls=[],
        )
    )

    with pytest.raises(
        ProviderResponseError
    ):

        provider.generate(
            messages=[
                {
                    "role": "user",
                    "content": "Investigate",
                }
            ],
            tools=[],
        )


def test_empty_final_response(
    provider,
    client,
):

    client.chat.completions.create.return_value = (
        make_response(content="   ")
    )

    with pytest.raises(
        ProviderResponseError
    ):

        provider.generate(
            messages=[
                {
                    "role": "user",
                    "content": "Investigate",
                }
            ],
            tools=[],
        )

def test_client_initialization_failure_sanitized(
    config,
    monkeypatch,
):

    constructor = MagicMock(
        side_effect=OpenAIError(
            "Private initialization diagnostic"
        )
    )

    monkeypatch.setattr(
        provider_module,
        "OpenAI",
        constructor,
    )

    with pytest.raises(
        ProviderConfigurationError
    ) as exc_info:

        OpenAIProvider(
            config=config,
            api_key="test-key",
        )

    assert str(exc_info.value) == (
        "Unable to initialize OpenAI client"
    )

    assert exc_info.value.__suppress_context__

    constructor.assert_called_once()

def test_unsupported_tool_call_type(
    provider,
    client,
):

    raw_call = make_raw_tool_call()
    raw_call.type = "unsupported"

    client.chat.completions.create.return_value = (
        make_response(
            tool_calls=[raw_call],
            finish_reason="tool_calls",
        )
    )

    with pytest.raises(
        ProviderResponseError,
        match="Unsupported tool call type",
    ):

        provider.generate(
            messages=[
                {
                    "role": "user",
                    "content": "Investigate invoice",
                }
            ],
            tools=[],
        )

@pytest.mark.parametrize(
    "call_id, name",
    [
        ("", "get_invoice"),
        ("call-001", ""),
    ],
)
def test_invalid_tool_call_structure(
    provider,
    client,
    call_id,
    name,
):

    client.chat.completions.create.return_value = (
        make_response(
            tool_calls=[
                make_raw_tool_call(
                    call_id=call_id,
                    name=name,
                )
            ],
            finish_reason="tool_calls",
        )
    )

    with pytest.raises(
        ProviderResponseError,
        match="Invalid tool call structure",
    ):

        provider.generate(
            messages=[
                {
                    "role": "user",
                    "content": "Investigate invoice",
                }
            ],
            tools=[],
        )

def test_final_response_contains_tool_calls(
    provider,
    client,
):

    client.chat.completions.create.return_value = (
        make_response(
            content="Investigation completed.",
            tool_calls=[make_raw_tool_call()],
            finish_reason="stop",
        )
    )

    with pytest.raises(
        ProviderResponseError,
        match="Unexpected tool calls in final response",
    ):

        provider.generate(
            messages=[
                {
                    "role": "user",
                    "content": "Investigate invoice",
                }
            ],
            tools=[],
        )

@pytest.mark.parametrize(
    "malformation",
    [
        "missing_choices",
        "invalid_choices",
        "invalid_token_usage",
        "missing_message",
    ],
)
def test_malformed_provider_response_sanitized(
    provider,
    client,
    malformation,
):

    response = make_response(
        content="Investigation completed."
    )

    if malformation == "missing_choices":
        del response.choices

    elif malformation == "invalid_choices":
        response.choices = 123

    elif malformation == "invalid_token_usage":
        response.usage.prompt_tokens = -1

    elif malformation == "missing_message":
        del response.choices[0].message

    client.chat.completions.create.return_value = (
        response
    )

    with pytest.raises(
        ProviderResponseError
    ) as exc_info:

        provider.generate(
            messages=[
                {
                    "role": "user",
                    "content": "Investigate invoice",
                }
            ],
            tools=[],
        )

    assert str(exc_info.value) == (
        "Unable to parse provider response"
    )

    assert exc_info.value.__suppress_context__
