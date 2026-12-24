from unittest.mock import Mock

import pytest

from app.agent.executor import AgentExecutor

from app.agent.models import (
    AgentStatus,
    InvestigationRequest,
    ToolCall,
    ToolResult,
    ToolExecutionStatus,
)

from app.agent.providers.base import (
    FinishReason,
    ProviderResponse,
)

from app.agent.providers.mock_provider import (
    MockProvider,
)

from app.agent.registry import InvestigationScope


@pytest.mark.parametrize(
    "structured",
    [False, True],
)
def test_executor_output_modes(
    monkeypatch,
    structured,
):

    registry = Mock()

    registry.scope = InvestigationScope(
        invoice_id="INV-001",
        po_id="PO-001",
        supplier_id="SUP-001",
    )

    registry.get_tool_specs.return_value = []

    registry.execute.return_value = ToolResult(
        call_id="call-001",

        tool_name="get_invoice",

        status=ToolExecutionStatus.SUCCESS,

        data={
            "invoice_id": "INV-001",
        },
    )

    monkeypatch.setattr(
        "app.agent.executor.ToolRegistry",
        Mock(return_value=registry),
    )

    provider = MockProvider(
        responses=[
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
            ),

            ProviderResponse(
                finish_reason=FinishReason.STOP,

                content=(
                    '{"summary": "Investigation completed"}'
                    if structured
                    else "Investigation completed"
                ),
            ),
        ]
    )

    executor = AgentExecutor(
        provider=provider,
    )

    request = InvestigationRequest(
        invoice_id="INV-001"
    )

    if structured:

        execution = executor.investigate(
            request,
            structured=True,
        )

    else:

        # Verify the original Day 10 interface.
        execution = executor.investigate(
            request
        )

    assert execution.status == AgentStatus.COMPLETED

    assert execution.total_tool_calls == 1

    assert provider.request_count == 2

    system_prompt = (
        provider.requests[0]["messages"][0]["content"]
    )

    assert (
        "STRUCTURED INVESTIGATION OUTPUT:"
        in system_prompt
    ) == structured

    assert (
        "REQUIRED JSON SCHEMA:"
        in system_prompt
    ) == structured