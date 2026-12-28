import json

from unittest.mock import MagicMock

import pytest

import app.agent.executor as executor_module

from app.agent.config import AgentConfig

from app.agent.executor import AgentExecutor

from app.agent.models import (
    AgentStatus,
    InvestigationRequest,
    ToolCall,
    ToolResult,
    ToolExecutionStatus,
)

from app.agent.providers import (
    FinishReason,
    MockProvider,
    ProviderRequestError,
    ProviderResponse,
    TokenUsage,
)

from app.agent.registry import InvestigationScope

from app.agent.tools.base import RecordNotFoundError


@pytest.fixture
def config():

    return AgentConfig(
        provider="mock",
        model_name="test-model",
        max_steps=5,
        max_tool_calls=5,
        max_execution_seconds=30,
        max_total_tokens=5000,
    )


@pytest.fixture
def registry(monkeypatch):

    instance = MagicMock()

    instance.scope = InvestigationScope(
        invoice_id="INV-001",
        po_id="PO-001",
        supplier_id="SUP-001",
    )

    instance.get_tool_specs.return_value = [
        {
            "name": "get_invoice",
            "description": "Retrieve invoice",
            "parameters": {
                "type": "object"
            },
        }
    ]

    def execute(call):

        return ToolResult(
            call_id=call.call_id,
            tool_name=call.tool_name,
            status=ToolExecutionStatus.SUCCESS,
            data={
                "invoice_id": "INV-001",
                "source": "test",
            },
        )

    instance.execute.side_effect = execute

    monkeypatch.setattr(
        executor_module,
        "ToolRegistry",
        lambda **kwargs: instance,
    )

    return instance


def make_request():

    return InvestigationRequest(
        invoice_id="INV-001"
    )


def make_tool_response(
    call_id="call-001",
    tool_name="get_invoice",
):

    return ProviderResponse(
        finish_reason=FinishReason.TOOL_CALLS,

        tool_calls=[
            ToolCall(
                call_id=call_id,
                tool_name=tool_name,
                arguments={
                    "invoice_id": "INV-001"
                },
            )
        ],

        usage=TokenUsage(
            input_tokens=100,
            output_tokens=25,
        ),
    )


def make_final_response():

    return ProviderResponse(
        finish_reason=FinishReason.STOP,

        content="Investigation completed.",

        usage=TokenUsage(
            input_tokens=200,
            output_tokens=50,
        ),
    )


def make_executor(config, responses):

    provider = MockProvider(responses)

    executor = AgentExecutor(
        config=config,
        provider=provider,
    )

    return executor, provider

def test_successful_investigation(
    config,
    registry,
):

    executor, provider = make_executor(
        config,
        [
            make_tool_response(),
            make_final_response(),
        ],
    )

    result = executor.investigate(
        make_request()
    )

    assert result.status == AgentStatus.COMPLETED

    assert result.final_response == (
        "Investigation completed."
    )

    assert result.error_message is None

    assert result.total_tool_calls == 1

    assert len(result.steps) == 2

    assert provider.request_count == 2


def test_multiple_investigation_steps(
    config,
    registry,
):

    executor, provider = make_executor(
        config,
        [
            make_tool_response("call-001"),
            make_tool_response("call-002"),
            make_final_response(),
        ],
    )

    result = executor.investigate(
        make_request()
    )

    assert result.status == AgentStatus.COMPLETED

    assert result.total_tool_calls == 2

    assert len(result.steps) == 3

    assert registry.execute.call_count == 2


def test_token_usage_accumulated(
    config,
    registry,
):

    executor, _ = make_executor(
        config,
        [
            make_tool_response(),
            make_final_response(),
        ],
    )

    result = executor.investigate(
        make_request()
    )

    assert result.total_input_tokens == 300

    assert result.total_output_tokens == 75


def test_execution_timestamps(
    config,
    registry,
):

    executor, _ = make_executor(
        config,
        [
            make_tool_response(),
            make_final_response(),
        ],
    )

    result = executor.investigate(
        make_request()
    )

    assert result.completed_at is not None

    assert (
        result.completed_at
        >= result.started_at
    )


def test_tool_results_recorded(
    config,
    registry,
):

    executor, _ = make_executor(
        config,
        [
            make_tool_response(),
            make_final_response(),
        ],
    )

    result = executor.investigate(
        make_request()
    )

    step = result.steps[0]

    assert len(step.tool_calls) == 1

    assert len(step.tool_results) == 1

    assert (
        step.tool_results[0].status
        == ToolExecutionStatus.SUCCESS
    )


def test_conversation_history(
    config,
    registry,
):

    executor, provider = make_executor(
        config,
        [
            make_tool_response(),
            make_final_response(),
        ],
    )

    executor.investigate(make_request())

    messages = provider.requests[1]["messages"]

    assert [
        message["role"]
        for message in messages
    ] == [
        "system",
        "user",
        "assistant",
        "tool",
    ]

    assert (
        messages[2]["tool_calls"][0]["id"]
        == messages[3]["tool_call_id"]
    )

    payload = json.loads(
        messages[3]["content"]
    )

    assert payload["status"] == "SUCCESS"


def test_tool_specs_passed_to_provider(
    config,
    registry,
):

    executor, provider = make_executor(
        config,
        [
            make_tool_response(),
            make_final_response(),
        ],
    )

    executor.investigate(make_request())

    assert provider.requests[0]["tools"] == (
        registry.get_tool_specs.return_value
    )

def test_maximum_steps(
    config,
    registry,
):

    config.max_steps = 2

    executor, provider = make_executor(
        config,
        [
            make_tool_response("call-001"),
            make_tool_response("call-002"),
        ],
    )

    result = executor.investigate(
        make_request()
    )

    assert (
        result.status
        == AgentStatus.LIMIT_REACHED
    )

    assert provider.request_count == 2

    assert result.total_tool_calls == 1

    assert result.error_message is not None
    assert "steps" in result.error_message


def test_maximum_tool_calls(
    config,
    registry,
):

    config.max_tool_calls = 1

    executor, _ = make_executor(
        config,
        [
            make_tool_response("call-001"),
            make_tool_response("call-002"),
        ],
    )

    result = executor.investigate(
        make_request()
    )

    assert (
        result.status
        == AgentStatus.LIMIT_REACHED
    )

    assert result.total_tool_calls == 1

    assert registry.execute.call_count == 1


def test_tool_batch_exceeds_limit(
    config,
    registry,
):

    config.max_tool_calls = 1

    response = make_tool_response()

    response.tool_calls.append(
        ToolCall(
            call_id="call-002",
            tool_name="get_invoice",
            arguments={
                "invoice_id": "INV-001"
            },
        )
    )

    executor, _ = make_executor(
        config,
        [response],
    )

    result = executor.investigate(
        make_request()
    )

    assert (
        result.status
        == AgentStatus.LIMIT_REACHED
    )

    assert result.total_tool_calls == 0

    registry.execute.assert_not_called()


def test_token_budget_reached(
    config,
    registry,
):

    config.max_total_tokens = 1000

    response = make_tool_response()

    response.usage = TokenUsage(
        input_tokens=900,
        output_tokens=200,
    )

    executor, _ = make_executor(
        config,
        [response],
    )

    result = executor.investigate(
        make_request()
    )

    assert (
        result.status
        == AgentStatus.LIMIT_REACHED
    )

    assert result.error_message is not None
    assert "token budget" in result.error_message

    registry.execute.assert_not_called()


def test_execution_deadline(
    config,
    registry,
    monkeypatch,
):

    config.max_execution_seconds = 1

    times = iter([0.0, 0.1, 2.0])

    monkeypatch.setattr(
        executor_module,
        "monotonic",
        lambda: next(times),
    )

    executor, _ = make_executor(
        config,
        [make_tool_response()],
    )

    result = executor.investigate(
        make_request()
    )

    assert (
        result.status
        == AgentStatus.LIMIT_REACHED
    )

    assert result.error_message is not None
    assert "duration" in result.error_message

    registry.execute.assert_not_called()


def test_provider_output_limit(
    config,
    registry,
):

    executor, _ = make_executor(
        config,
        [
            ProviderResponse(
                finish_reason=FinishReason.LENGTH,
                content="Incomplete response",
            )
        ],
    )

    result = executor.investigate(
        make_request()
    )

    assert (
        result.status
        == AgentStatus.LIMIT_REACHED
    )

    assert result.final_response is None

def test_provider_failure(
    config,
    registry,
):

    executor, _ = make_executor(
        config,
        [
            ProviderRequestError(
                "Sensitive provider error"
            )
        ],
    )

    result = executor.investigate(
        make_request()
    )

    assert result.status == AgentStatus.FAILED

    assert result.error_message == (
        "LLM provider execution failed"
    )


def test_missing_invoice(
    config,
    monkeypatch,
):

    def failing_registry(**kwargs):

        raise RecordNotFoundError(
            "Invoice does not exist"
        )

    monkeypatch.setattr(
        executor_module,
        "ToolRegistry",
        failing_registry,
    )

    executor, provider = make_executor(
        config,
        [],
    )

    result = executor.investigate(
        make_request()
    )

    assert result.status == AgentStatus.FAILED

    assert provider.request_count == 0


def test_final_response_without_evidence(
    config,
    registry,
):

    executor, _ = make_executor(
        config,
        [make_final_response()],
    )

    result = executor.investigate(
        make_request()
    )

    assert result.status == AgentStatus.FAILED

    assert result.final_response is None

    assert result.error_message is not None

    assert "No financial evidence" in result.error_message


def test_policy_alone_not_financial_evidence(
    config,
    registry,
):

    executor, _ = make_executor(
        config,
        [
            make_tool_response(
                tool_name="get_reconciliation_policy"
            ),
            make_final_response(),
        ],
    )

    result = executor.investigate(
        make_request()
    )

    assert result.status == AgentStatus.FAILED


def test_failed_tool_result_returned_to_model(
    config,
    registry,
):

    registry.execute.side_effect = [
        ToolResult(
            call_id="call-001",
            tool_name="get_invoice",
            status=ToolExecutionStatus.FAILED,
            error_message="Evidence unavailable",
        ),

        ToolResult(
            call_id="call-002",
            tool_name="get_invoice",
            status=ToolExecutionStatus.SUCCESS,
            data={
                "invoice_id": "INV-001"
            },
        ),
    ]

    executor, provider = make_executor(
        config,
        [
            make_tool_response("call-001"),
            make_tool_response("call-002"),
            make_final_response(),
        ],
    )

    result = executor.investigate(
        make_request()
    )

    assert result.status == AgentStatus.COMPLETED

    message = (
        provider.requests[1]["messages"][-1]
    )

    payload = json.loads(message["content"])

    assert payload["status"] == "FAILED"

    assert (
        payload["error_message"]
        == "Evidence unavailable"
    )


def test_all_tools_fail(
    config,
    registry,
):

    registry.execute.side_effect = None

    registry.execute.return_value = ToolResult(
        call_id="call-001",
        tool_name="get_invoice",
        status=ToolExecutionStatus.FAILED,
        error_message="Evidence unavailable",
    )

    executor, _ = make_executor(
        config,
        [
            make_tool_response(),
            make_final_response(),
        ],
    )

    result = executor.investigate(
        make_request()
    )

    assert result.status == AgentStatus.FAILED


def test_duplicate_call_id_across_steps(
    config,
    registry,
):

    executor, _ = make_executor(
        config,
        [
            make_tool_response("call-001"),
            make_tool_response("call-001"),
        ],
    )

    result = executor.investigate(
        make_request()
    )

    assert result.status == AgentStatus.FAILED

    assert result.error_message is not None
    assert "Duplicate" in result.error_message

    assert registry.execute.call_count == 1


def test_duplicate_call_ids_in_batch(
    config,
    registry,
):

    response = make_tool_response()

    response.tool_calls.append(
        response.tool_calls[0].model_copy()
    )

    executor, _ = make_executor(
        config,
        [response],
    )

    result = executor.investigate(
        make_request()
    )

    assert result.status == AgentStatus.FAILED

    registry.execute.assert_not_called()


@pytest.mark.parametrize(
    "finish_reason",
    [
        FinishReason.REFUSAL,
        FinishReason.CONTENT_FILTER,
        FinishReason.UNKNOWN,
    ],
)
def test_incomplete_provider_response(
    config,
    registry,
    finish_reason,
):

    executor, _ = make_executor(
        config,
        [
            ProviderResponse(
                finish_reason=finish_reason
            )
        ],
    )

    result = executor.investigate(
        make_request()
    )

    assert result.status == AgentStatus.FAILED

    assert result.final_response is None


def test_empty_tool_call_response(
    config,
    registry,
):

    executor, _ = make_executor(
        config,
        [
            ProviderResponse(
                finish_reason=FinishReason.TOOL_CALLS
            )
        ],
    )

    result = executor.investigate(
        make_request()
    )

    assert result.status == AgentStatus.FAILED


def test_empty_final_response(
    config,
    registry,
):

    executor, _ = make_executor(
        config,
        [
            ProviderResponse(
                finish_reason=FinishReason.STOP,
                content="   ",
            )
        ],
    )

    result = executor.investigate(
        make_request()
    )

    assert result.status == AgentStatus.FAILED


def test_internal_failure_sanitized(
    config,
    registry,
):

    registry.execute.side_effect = RuntimeError(
        "Sensitive internal information"
    )

    executor, _ = make_executor(
        config,
        [make_tool_response()],
    )

    result = executor.investigate(
        make_request()
    )

    assert result.status == AgentStatus.FAILED

    assert result.error_message == (
        "Internal agent execution failure"
    )


def test_execution_serializable(
    config,
    registry,
):

    executor, _ = make_executor(
        config,
        [
            make_tool_response(),
            make_final_response(),
        ],
    )

    result = executor.investigate(
        make_request()
    )

    payload = json.loads(
        result.model_dump_json()
    )

    assert payload["status"] == "COMPLETED"

    assert len(payload["steps"]) == 2

    assert payload["completed_at"] is not None

@pytest.mark.parametrize(
    "clock_values, expected_tool_calls, expected_steps",
    [
        ([0, 31], 0, 0),
        ([0, 0, 31], 0, 1),
        ([0, 0, 0, 31], 0, 1),
        ([0, 0, 0, 0, 31], 1, 1),
    ],
    ids=[
        "before-provider",
        "after-provider",
        "before-tool",
        "after-tool",
    ],
)
def test_deadline_execution_boundaries(
    config,
    registry,
    monkeypatch,
    clock_values,
    expected_tool_calls,
    expected_steps,
):

    clock = MagicMock(
        side_effect=clock_values
    )

    monkeypatch.setattr(
        executor_module,
        "monotonic",
        clock,
    )

    executor, provider = make_executor(
        config,
        [
            make_tool_response(),
            make_final_response(),
        ],
    )

    result = executor.investigate(
        make_request()
    )

    assert result.status == (
        AgentStatus.LIMIT_REACHED
    )

    assert result.error_message == (
        "Maximum investigation duration reached"
    )

    assert result.final_response is None
    assert result.completed_at is not None

    assert result.total_tool_calls == (
        expected_tool_calls
    )

    assert registry.execute.call_count == (
        expected_tool_calls
    )

    assert len(result.steps) == expected_steps

def test_final_response_with_tool_calls_rejected(
    config,
    registry,
):

    response = make_tool_response()

    response.finish_reason = FinishReason.STOP
    response.content = "Investigation completed."

    executor, provider = make_executor(
        config,
        [response],
    )

    result = executor.investigate(
        make_request()
    )

    assert result.status == AgentStatus.FAILED

    assert result.error_message == (
        "Unexpected tool calls in final response"
    )

    assert result.final_response is None
    assert result.total_tool_calls == 0

    registry.execute.assert_not_called()

@pytest.mark.parametrize(
    "total_tokens",
    [5000, 5001, 10000],
)
def test_token_budget_blocks_tool_execution(
    config,
    registry,
    total_tokens,
):

    response = make_tool_response()

    response.usage = TokenUsage(
        input_tokens=total_tokens - 1,
        output_tokens=1,
    )

    executor, provider = make_executor(
        config,
        [response],
    )

    result = executor.investigate(
        make_request()
    )

    assert result.status == (
        AgentStatus.LIMIT_REACHED
    )

    assert result.error_message == (
        "Maximum investigation token budget reached"
    )

    assert (
        result.total_input_tokens
        + result.total_output_tokens
    ) == total_tokens

    assert result.total_tool_calls == 0
    assert result.final_response is None

    registry.execute.assert_not_called()

