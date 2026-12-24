import pytest
from pydantic import ValidationError

from app.agent.models import (
    AgentExecution,
    AgentStatus,
    AgentStep,
    InvestigationRequest,
    ToolCall,
    ToolResult,
    ToolExecutionStatus,
)


def test_valid_investigation_request():
    request = InvestigationRequest(
        invoice_id="INV-00001",
        question="Why was this invoice flagged?",
    )

    assert request.invoice_id == "INV-00001"


def test_investigation_request_without_question():
    request = InvestigationRequest(
        invoice_id="INV-00001"
    )

    assert request.question is None


def test_empty_invoice_id():
    with pytest.raises(ValidationError):
        InvestigationRequest(invoice_id="")


def test_unknown_request_field():
    with pytest.raises(ValidationError):
        InvestigationRequest(
            invoice_id="INV-00001",
            **{"approve_payment": True},  # pyright: ignore[reportArgumentType]
        )


def test_tool_call():
    call = ToolCall(
        call_id="call-001",
        tool_name="get_invoice",
        arguments={"invoice_id": "INV-00001"},
    )

    assert call.tool_name == "get_invoice"
    assert call.arguments["invoice_id"] == "INV-00001"


def test_successful_tool_result():
    result = ToolResult(
        call_id="call-001",
        tool_name="get_invoice",
        status=ToolExecutionStatus.SUCCESS,
        data={"invoice_id": "INV-00001"},
        duration_ms=5.0,
    )

    assert result.status == ToolExecutionStatus.SUCCESS
    assert result.error_message is None


def test_failed_tool_result():
    result = ToolResult(
        call_id="call-001",
        tool_name="get_invoice",
        status=ToolExecutionStatus.FAILED,
        error_message="Invoice not found",
    )

    assert result.data is None
    assert result.error_message == "Invoice not found"


def test_negative_tool_duration():
    with pytest.raises(ValidationError):
        ToolResult(
            call_id="call-001",
            tool_name="get_invoice",
            status=ToolExecutionStatus.SUCCESS,
            duration_ms=-1,
        )


def test_agent_step():
    step = AgentStep(step_number=1)

    assert step.tool_calls == []
    assert step.tool_results == []
    assert step.timestamp.tzinfo is not None


def test_invalid_step_number():
    with pytest.raises(ValidationError):
        AgentStep(step_number=0)


def test_agent_execution_defaults():
    execution = AgentExecution(
        invoice_id="INV-00001"
    )

    assert execution.status == AgentStatus.PENDING
    assert execution.steps == []
    assert execution.total_tool_calls == 0
    assert execution.total_input_tokens == 0
    assert execution.total_output_tokens == 0
    assert execution.completed_at is None


def test_unique_execution_ids():
    first = AgentExecution(invoice_id="INV-00001")
    second = AgentExecution(invoice_id="INV-00001")

    assert first.execution_id != second.execution_id


def test_execution_serialization():
    execution = AgentExecution(
        invoice_id="INV-00001"
    )

    data = execution.model_dump(mode="json")

    restored = AgentExecution.model_validate(data)

    assert restored == execution


def test_independent_execution_steps():
    first = AgentExecution(invoice_id="INV-00001")
    second = AgentExecution(invoice_id="INV-00002")

    first.steps.append(AgentStep(step_number=1))

    assert len(first.steps) == 1
    assert len(second.steps) == 0