import json

from app.agent.executor import AgentExecutor

from app.agent.models import (
    AgentStatus,
    InvestigationRequest,
    ToolCall,
    ToolExecutionStatus,
)

from app.agent.providers import (
    FinishReason,
    MockProvider,
    ProviderResponse,
    TokenUsage,
)


def tool_response(
    call_id,
    tool_name,
    arguments,
):

    return ProviderResponse(
        finish_reason=FinishReason.TOOL_CALLS,

        tool_calls=[
            ToolCall(
                call_id=call_id,
                tool_name=tool_name,
                arguments=arguments,
            )
        ],

        usage=TokenUsage(
            input_tokens=100,
            output_tokens=25,
        ),
    )


def final_response():

    return ProviderResponse(
        finish_reason=FinishReason.STOP,

        content=(
            "Scripted integration investigation completed."
        ),

        usage=TokenUsage(
            input_tokens=200,
            output_tokens=50,
        ),
    )


def run_investigation(
    db_path,
    config,
    invoice_id,
    responses,
    question=None,
):

    provider = MockProvider(responses)

    executor = AgentExecutor(
        config=config,
        provider=provider,
        db_path=db_path,
    )

    result = executor.investigate(
        InvestigationRequest(
            invoice_id=invoice_id,
            question=question,
        )
    )

    return result, provider


def collect_tool_results(execution):

    return [
        result

        for step in execution.steps

        for result in step.tool_results
    ]

def test_three_way_investigation(
    agent_integration_db,
    agent_integration_config,
    agent_invoice,
):

    invoice = agent_invoice

    result, provider = run_investigation(
        agent_integration_db,
        agent_integration_config,
        invoice.invoice_id,

        [
            tool_response(
                "call-001",
                "get_invoice",
                {
                    "invoice_id": invoice.invoice_id
                },
            ),

            tool_response(
                "call-002",
                "get_purchase_order",
                {
                    "po_id": invoice.po_id
                },
            ),

            tool_response(
                "call-003",
                "get_goods_receipts",
                {
                    "po_id": invoice.po_id
                },
            ),

            final_response(),
        ],
    )

    assert result.status == AgentStatus.COMPLETED

    assert result.total_tool_calls == 3

    assert len(result.steps) == 4

    assert provider.request_count == 4

    results = collect_tool_results(result)

    assert all(
        item.status == ToolExecutionStatus.SUCCESS

        for item in results
    )

    invoice_data = results[0].data
    assert invoice_data is not None

    assert (
        invoice_data["invoice"]["invoice_id"]
        == invoice.invoice_id
    )

    purchase_order_data = results[1].data
    assert purchase_order_data is not None

    assert (
        purchase_order_data["purchase_order"]["po_id"]
        == invoice.po_id
    )

    goods_receipts_data = results[2].data
    assert goods_receipts_data is not None

    assert goods_receipts_data["po_id"] == invoice.po_id

    assert "goods_receipts" in goods_receipts_data

def test_reconciliation_evidence_investigation(
    agent_integration_db,
    agent_integration_config,
    agent_reconciled_invoice,
):

    invoice_id = (
        agent_reconciled_invoice.invoice_id
    )

    result, _ = run_investigation(
        agent_integration_db,
        agent_integration_config,
        invoice_id,

        [
            tool_response(
                "call-001",
                "get_matching_evidence",
                {"invoice_id": invoice_id},
            ),

            tool_response(
                "call-002",
                "calculate_discrepancy",
                {"invoice_id": invoice_id},
            ),

            final_response(),
        ],
    )

    assert result.status == AgentStatus.COMPLETED

    results = collect_tool_results(result)

    assert len(results) == 2

    assert all(
        item.status == ToolExecutionStatus.SUCCESS

        for item in results
    )

    assert results[0].data is not None
    assert results[1].data is not None

    assert (
        results[0].data["reconciliation_evidence"]
        == results[1].data["reconciliation_evidence"]
    )

    assert (
        results[0].data["invoice_id"]
        == invoice_id
    )

def test_history_investigation(
    agent_integration_db,
    agent_integration_config,
    agent_invoice,
):

    invoice = agent_invoice

    result, _ = run_investigation(
        agent_integration_db,
        agent_integration_config,
        invoice.invoice_id,

        [
            tool_response(
                "call-001",
                "get_previous_invoices",
                {
                    "invoice_id": invoice.invoice_id,
                    "limit": 3,
                },
            ),

            tool_response(
                "call-002",
                "get_supplier_history",
                {
                    "supplier_id": invoice.supplier_id,
                    "limit": 3,
                },
            ),

            final_response(),
        ],
    )

    assert result.status == AgentStatus.COMPLETED

    results = collect_tool_results(result)

    assert all(
        item.status == ToolExecutionStatus.SUCCESS

        for item in results
    )

    assert results[0].data is not None
    assert results[1].data is not None

    assert len(
        results[0].data["previous_invoices"]
    ) <= 3

    assert len(
        results[0].data["duplicate_candidates"]
    ) <= 3

    assert len(
        results[1].data["invoices"]
    ) <= 3

    assert all(
        item["supplier_id"] == invoice.supplier_id

        for item in results[1].data["invoices"]
    )

def test_policy_investigation(
    agent_integration_db,
    agent_integration_config,
    agent_invoice,
):

    invoice_id = agent_invoice.invoice_id

    result, _ = run_investigation(
        agent_integration_db,
        agent_integration_config,
        invoice_id,

        [
            tool_response(
                "call-001",
                "get_invoice",
                {"invoice_id": invoice_id},
            ),

            tool_response(
                "call-002",
                "get_reconciliation_policy",
                {
                    "exception_type": "QUANTITY_MISMATCH"
                },
            ),

            final_response(),
        ],
    )

    assert result.status == AgentStatus.COMPLETED

    results = collect_tool_results(result)

    policy_result = results[1]

    assert (
        policy_result.status
        == ToolExecutionStatus.SUCCESS
    )

    assert policy_result.data is not None

    rules = policy_result.data["policy"]["rules"]

    assert set(rules) == {
        "QUANTITY_MISMATCH"
    }

def test_all_investigation_tools(
    agent_integration_db,
    agent_integration_config,
    agent_reconciled_invoice,
):

    invoice = agent_reconciled_invoice

    agent_integration_config.max_steps = 10

    requests = [
        (
            "get_invoice",
            {"invoice_id": invoice.invoice_id},
        ),

        (
            "get_purchase_order",
            {"po_id": invoice.po_id},
        ),

        (
            "get_goods_receipts",
            {"po_id": invoice.po_id},
        ),

        (
            "get_previous_invoices",
            {"invoice_id": invoice.invoice_id},
        ),

        (
            "get_supplier_history",
            {"supplier_id": invoice.supplier_id},
        ),

        (
            "get_matching_evidence",
            {"invoice_id": invoice.invoice_id},
        ),

        (
            "calculate_discrepancy",
            {"invoice_id": invoice.invoice_id},
        ),

        (
            "get_reconciliation_policy",
            {},
        ),
    ]

    responses = [

        tool_response(
            f"call-{index:03d}",
            name,
            arguments,
        )

        for index, (name, arguments)
        in enumerate(requests, start=1)
    ]

    responses.append(final_response())

    result, provider = run_investigation(
        agent_integration_db,
        agent_integration_config,
        invoice.invoice_id,
        responses,
    )

    assert result.status == AgentStatus.COMPLETED

    assert result.total_tool_calls == 8

    assert len(result.steps) == 9

    assert provider.request_count == 9

    results = collect_tool_results(result)

    assert all(
        item.status == ToolExecutionStatus.SUCCESS

        for item in results
    ), [
        (item.tool_name, item.error_message)

        for item in results

        if item.status != ToolExecutionStatus.SUCCESS
    ]

    assert result.total_input_tokens == 1000

    assert result.total_output_tokens == 250

def test_recovery_after_invalid_tool(
    agent_integration_db,
    agent_integration_config,
    agent_invoice,
):

    invoice_id = agent_invoice.invoice_id

    result, provider = run_investigation(
        agent_integration_db,
        agent_integration_config,
        invoice_id,

        [
            tool_response(
                "call-001",
                "unknown_tool",
                {},
            ),

            tool_response(
                "call-002",
                "get_invoice",
                {"invoice_id": invoice_id},
            ),

            final_response(),
        ],
    )

    assert result.status == AgentStatus.COMPLETED

    results = collect_tool_results(result)

    assert (
        results[0].status
        == ToolExecutionStatus.FAILED
    )

    assert (
        results[1].status
        == ToolExecutionStatus.SUCCESS
    )

    failed_message = (
        provider.requests[1]["messages"][-1]
    )

    payload = json.loads(
        failed_message["content"]
    )

    assert payload["status"] == "FAILED"


def test_missing_invoice_investigation(
    agent_integration_db,
    agent_integration_config,
):

    result, provider = run_investigation(
        agent_integration_db,
        agent_integration_config,
        "NONEXISTENT-AGENT-INVOICE-999999",
        [],
    )

    assert result.status == AgentStatus.FAILED

    assert provider.request_count == 0

    assert result.total_tool_calls == 0


def test_investigation_trace(
    agent_integration_db,
    agent_integration_config,
    agent_invoice,
):

    invoice_id = agent_invoice.invoice_id

    result, provider = run_investigation(
        agent_integration_db,
        agent_integration_config,
        invoice_id,

        [
            tool_response(
                "call-001",
                "get_invoice",
                {"invoice_id": invoice_id},
            ),

            final_response(),
        ],
    )

    assert result.status == AgentStatus.COMPLETED

    payload = json.loads(
        result.model_dump_json()
    )

    assert payload["invoice_id"] == invoice_id

    assert payload["execution_id"]

    assert payload["completed_at"] is not None

    step = payload["steps"][0]

    assert (
        step["tool_calls"][0]["call_id"]
        == step["tool_results"][0]["call_id"]
    )

    assert (
        step["tool_results"][0]["duration_ms"]
        >= 0
    )

    messages = provider.requests[1]["messages"]

    assert (
        messages[-1]["tool_call_id"]
        == "call-001"
    )

    evidence = json.loads(
        messages[-1]["content"]
    )

    assert evidence["data"]["invoice_id"] == invoice_id