import pytest

from app.agent.models import ToolCall

from app.agent.providers.base import (
    FinishReason,
    ProviderRequestError,
    ProviderResponse,
    TokenUsage,
)

from app.agent.providers.mock_provider import (
    MockProvider,
)


def make_messages():

    return [
        {
            "role": "user",
            "content": "Investigate INV-001",
        }
    ]


def test_scripted_final_response():

    provider = MockProvider([
        ProviderResponse(
            content="Investigation completed.",
            finish_reason=FinishReason.STOP,
        )
    ])

    result = provider.generate(
        make_messages(),
        [],
    )

    assert result.content == (
        "Investigation completed."
    )

    assert provider.request_count == 1

    assert provider.remaining_responses == 0


def test_scripted_tool_call():

    provider = MockProvider([
        ProviderResponse(
            finish_reason=FinishReason.TOOL_CALLS,
            tool_calls=[
                ToolCall(
                    call_id="call-001",
                    tool_name="get_invoice",
                    arguments={
                        "invoice_id": "INV-001"
                    },
                )
            ],
        )
    ])

    response = provider.generate(
        make_messages(),
        [],
    )

    assert len(response.tool_calls) == 1

    assert (
        response.tool_calls[0].tool_name
        == "get_invoice"
    )


def test_multiple_scripted_responses():

    provider = MockProvider([
        ProviderResponse(
            content="First",
            finish_reason=FinishReason.STOP,
        ),

        ProviderResponse(
            content="Second",
            finish_reason=FinishReason.STOP,
        ),
    ])

    first = provider.generate(
        make_messages(),
        [],
    )

    second = provider.generate(
        make_messages(),
        [],
    )

    assert first.content == "First"

    assert second.content == "Second"

    assert provider.request_count == 2


def test_exhausted_responses():

    provider = MockProvider([])

    with pytest.raises(
        ProviderRequestError
    ):

        provider.generate(
            make_messages(),
            [],
        )


def test_scripted_failure():

    provider = MockProvider([
        ProviderRequestError(
            "Simulated provider failure"
        )
    ])

    with pytest.raises(
        ProviderRequestError
    ):

        provider.generate(
            make_messages(),
            [],
        )


def test_request_history():

    provider = MockProvider([
        ProviderResponse(
            content="Done",
            finish_reason=FinishReason.STOP,
        )
    ])

    messages = make_messages()

    provider.generate(messages, [])

    assert provider.requests[0]["messages"] == (
        messages
    )


def test_request_history_is_copied():

    provider = MockProvider([
        ProviderResponse(
            content="Done",
            finish_reason=FinishReason.STOP,
        )
    ])

    messages = make_messages()

    provider.generate(messages, [])

    messages[0]["content"] = "Modified"

    assert (
        provider.requests[0]["messages"][0]["content"]
        == "Investigate INV-001"
    )


def test_response_is_copied():

    original = ProviderResponse(
        content="Original",
        finish_reason=FinishReason.STOP,
    )

    provider = MockProvider([original])

    result = provider.generate(
        make_messages(),
        [],
    )

    result.content = "Modified"

    assert original.content == "Original"


def test_mock_token_usage():

    provider = MockProvider([
        ProviderResponse(
            content="Done",
            finish_reason=FinishReason.STOP,
            usage=TokenUsage(
                input_tokens=200,
                output_tokens=100,
            ),
        )
    ])

    response = provider.generate(
        make_messages(),
        [],
    )

    assert response.usage.total_tokens == 300