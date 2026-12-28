import sqlite3

from types import SimpleNamespace

import pytest

import app.agent.registry as registry_module

from app.agent.config import AgentConfig

from app.agent.models import (
    ToolCall,
    ToolExecutionStatus,
)

from app.agent.registry import ToolRegistry

from app.agent.tools.base import (
    RecordNotFoundError,
)

from app.agent import registry as registry_module

@pytest.fixture
def registry(tmp_path, monkeypatch):

    db_path = tmp_path / "registry_test.db"

    conn = sqlite3.connect(db_path)
    conn.close()

    invoice = SimpleNamespace(
        invoice_id="INV-001",
        po_id="PO-001",
        supplier_id="SUP-001",
    )

    monkeypatch.setattr(
        registry_module.repository,
        "get_invoice",
        lambda conn, invoice_id: invoice,
    )

    monkeypatch.setattr(
        registry_module,
        "get_invoice",
        lambda invoice_id, db_path: {
            "invoice_id": invoice_id
        },
    )

    monkeypatch.setattr(
        registry_module,
        "get_purchase_order",
        lambda po_id, db_path: {
            "po_id": po_id
        },
    )

    monkeypatch.setattr(
        registry_module,
        "get_goods_receipts",
        lambda po_id, db_path: {
            "po_id": po_id,
            "goods_receipts": [],
        },
    )

    monkeypatch.setattr(
        registry_module,
        "get_supplier_history",
        lambda supplier_id, limit, db_path: {
            "supplier_id": supplier_id,
            "limit": limit,
        },
    )

    config = AgentConfig(
        provider="mock",
        model_name="test-model",
        max_history_records=5,
        max_tool_result_chars=1000,
    )

    return ToolRegistry(
        invoice_id="INV-001",
        db_path=db_path,
        config=config,
    )


def make_call(
    tool_name,
    arguments=None,
):

    return ToolCall(
        call_id="call-001",
        tool_name=tool_name,
        arguments=(
            arguments
            if arguments is not None
            else {}
        ),
    )


def test_registry_scope(registry):

    assert registry.scope.invoice_id == "INV-001"

    assert registry.scope.po_id == "PO-001"

    assert registry.scope.supplier_id == "SUP-001"


def test_registered_tool_count(registry):

    assert len(registry.list_tools()) == 8


def test_registered_tool_names(registry):

    assert set(registry.list_tools()) == {

        "get_invoice",
        "get_purchase_order",
        "get_goods_receipts",
        "get_previous_invoices",
        "get_supplier_history",
        "get_matching_evidence",
        "calculate_discrepancy",
        "get_reconciliation_policy",

    }


def test_tool_specs(registry):

    specs = registry.get_tool_specs()

    assert len(specs) == 8

    for spec in specs:

        assert spec["name"]

        assert spec["description"]

        assert "parameters" in spec


def test_specs_hide_database_path(registry):

    for spec in registry.get_tool_specs():

        properties = (
            spec["parameters"]["properties"]
        )

        assert "db_path" not in properties


def test_execute_invoice_tool(registry):

    result = registry.execute(
        make_call(
            "get_invoice",
            {"invoice_id": "INV-001"},
        )
    )

    assert (
        result.status
        == ToolExecutionStatus.SUCCESS
    )

    assert result.data["invoice_id"] == "INV-001"

    assert result.error_message is None

    assert result.duration_ms >= 0


def test_execute_purchase_order_tool(registry):

    result = registry.execute(
        make_call(
            "get_purchase_order",
            {"po_id": "PO-001"},
        )
    )

    assert (
        result.status
        == ToolExecutionStatus.SUCCESS
    )

    assert result.data["po_id"] == "PO-001"


def test_execute_goods_receipts_tool(registry):

    result = registry.execute(
        make_call(
            "get_goods_receipts",
            {"po_id": "PO-001"},
        )
    )

    assert (
        result.status
        == ToolExecutionStatus.SUCCESS
    )

    assert result.data["goods_receipts"] == []


def test_unknown_tool_rejected(registry):

    result = registry.execute(
        make_call("execute_sql")
    )

    assert (
        result.status
        == ToolExecutionStatus.FAILED
    )

    assert result.data is None


def test_missing_required_argument(registry):

    result = registry.execute(
        make_call("get_invoice")
    )

    assert (
        result.status
        == ToolExecutionStatus.FAILED
    )

    assert (
        result.error_message
        == "Invalid tool arguments"
    )


def test_database_path_injection_rejected(registry):

    result = registry.execute(
        make_call(
            "get_invoice",
            {
                "invoice_id": "INV-001",
                "db_path": "unauthorized.db",
            },
        )
    )

    assert (
        result.status
        == ToolExecutionStatus.FAILED
    )


@pytest.mark.parametrize(
    "tool_name,arguments",
    [
        (
            "get_invoice",
            {"invoice_id": "INV-999"},
        ),
        (
            "get_purchase_order",
            {"po_id": "PO-999"},
        ),
        (
            "get_goods_receipts",
            {"po_id": "PO-999"},
        ),
        (
            "get_supplier_history",
            {"supplier_id": "SUP-999"},
        ),
        (
            "get_matching_evidence",
            {"invoice_id": "INV-999"},
        ),
        (
            "calculate_discrepancy",
            {"invoice_id": "INV-999"},
        ),
        (
            "get_previous_invoices",
            {"invoice_id": "INV-999"},
        ),
    ],
)
def test_scope_violations(
    registry,
    tool_name,
    arguments,
):

    result = registry.execute(
        make_call(
            tool_name,
            arguments,
        )
    )

    assert (
        result.status
        == ToolExecutionStatus.FAILED
    )

    assert "scope" in result.error_message

    assert result.data is None


def test_history_limit_enforced(registry):

    result = registry.execute(
        make_call(
            "get_supplier_history",
            {
                "supplier_id": "SUP-001",
                "limit": 100,
            },
        )
    )

    assert (
        result.status
        == ToolExecutionStatus.SUCCESS
    )

    assert result.data["limit"] == 5


def test_history_default_limit_enforced(registry):

    result = registry.execute(
        make_call(
            "get_supplier_history",
            {"supplier_id": "SUP-001"},
        )
    )

    assert result.data["limit"] == 5


def test_smaller_history_limit_preserved(registry):

    result = registry.execute(
        make_call(
            "get_supplier_history",
            {
                "supplier_id": "SUP-001",
                "limit": 2,
            },
        )
    )

    assert result.data["limit"] == 2


def test_oversized_tool_result(registry):

    result = registry.execute(
        make_call("get_reconciliation_policy")
    )

    assert (
        result.status
        == ToolExecutionStatus.FAILED
    )

    assert "size limit" in result.error_message

    assert result.data is None


def test_policy_tool(registry):

    result = registry.execute(
        make_call(
            "get_reconciliation_policy",
            {
                "exception_type":
                    "QUANTITY_MISMATCH"
            },
        )
    )

    # Increase the payload limit for this test.
    # The policy includes shared restrictions
    # in addition to the selected exception.

    registry._config.max_tool_result_chars = 30000

    result = registry.execute(
        make_call(
            "get_reconciliation_policy",
            {
                "exception_type":
                    "QUANTITY_MISMATCH"
            },
        )
    )

    assert (
        result.status
        == ToolExecutionStatus.SUCCESS
    )

    assert list(
        result.data["policy"]["rules"]
    ) == ["QUANTITY_MISMATCH"]


def test_call_id_preserved(registry):

    result = registry.execute(
        make_call("unknown_tool")
    )

    assert result.call_id == "call-001"

    assert result.tool_name == "unknown_tool"


def test_missing_investigation_invoice(
    tmp_path,
    monkeypatch,
):

    db_path = tmp_path / "missing_invoice.db"

    conn = sqlite3.connect(db_path)
    conn.close()

    monkeypatch.setattr(
        registry_module.repository,
        "get_invoice",
        lambda conn, invoice_id: None,
    )

    with pytest.raises(RecordNotFoundError):

        ToolRegistry(
            invoice_id="MISSING",
            db_path=db_path,
        )

from dataclasses import replace


def replace_handler(
    registry,
    tool_name,
    handler,
):

    original = registry._tools[tool_name]

    registry._tools[tool_name] = replace(
        original,
        handler=handler,
    )


def test_trusted_database_path_injected(registry):

    def handler(invoice_id, db_path):

        assert db_path == registry._db_path

        return {"invoice_id": invoice_id}

    replace_handler(
        registry,
        "get_invoice",
        handler,
    )

    result = registry.execute(
        make_call(
            "get_invoice",
            {"invoice_id": "INV-001"},
        )
    )

    assert (
        result.status
        == ToolExecutionStatus.SUCCESS
    )


def test_internal_exception_sanitized(registry):

    def failing_handler(**kwargs):

        raise RuntimeError(
            "Sensitive internal database path"
        )

    replace_handler(
        registry,
        "get_invoice",
        failing_handler,
    )

    result = registry.execute(
        make_call(
            "get_invoice",
            {"invoice_id": "INV-001"},
        )
    )

    assert (
        result.status
        == ToolExecutionStatus.FAILED
    )

    assert (
        result.error_message
        == "Internal tool execution failure"
    )

    assert "Sensitive" not in result.error_message


def test_repository_error_sanitized(registry):

    def failing_handler(**kwargs):

        raise RecordNotFoundError(
            "Sensitive record information"
        )

    replace_handler(
        registry,
        "get_invoice",
        failing_handler,
    )

    result = registry.execute(
        make_call(
            "get_invoice",
            {"invoice_id": "INV-001"},
        )
    )

    assert (
        result.status
        == ToolExecutionStatus.FAILED
    )

    assert "Sensitive" not in result.error_message


def test_invalid_tool_result_type(registry):

    replace_handler(
        registry,
        "get_invoice",
        lambda **kwargs: ["invalid", "result"],
    )

    result = registry.execute(
        make_call(
            "get_invoice",
            {"invoice_id": "INV-001"},
        )
    )

    assert (
        result.status
        == ToolExecutionStatus.FAILED
    )


def test_non_serializable_result(registry):

    replace_handler(
        registry,
        "get_invoice",
        lambda **kwargs: {
            "invalid": object()
        },
    )

    result = registry.execute(
        make_call(
            "get_invoice",
            {"invoice_id": "INV-001"},
        )
    )

    assert (
        result.status
        == ToolExecutionStatus.FAILED
    )


def test_scope_rejected_before_execution(registry):

    executed = False

    def handler(**kwargs):

        nonlocal executed

        executed = True

        return {}

    replace_handler(
        registry,
        "get_invoice",
        handler,
    )

    result = registry.execute(
        make_call(
            "get_invoice",
            {"invoice_id": "INV-999"},
        )
    )

    assert (
        result.status
        == ToolExecutionStatus.FAILED
    )

    assert executed is False


def test_invalid_arguments_rejected_before_execution(
    registry,
):

    executed = False

    def handler(**kwargs):

        nonlocal executed

        executed = True

        return {}

    replace_handler(
        registry,
        "get_invoice",
        handler,
    )

    result = registry.execute(
        make_call(
            "get_invoice",
            {
                "invoice_id": "INV-001",
                "db_path": "other.db",
            },
        )
    )

    assert (
        result.status
        == ToolExecutionStatus.FAILED
    )

    assert executed is False

def test_duplicate_tool_registration_rejected(
    agent_integration_db,
    agent_invoice,
    agent_integration_config,
    monkeypatch,
):

    definitions = (
        registry_module.build_tool_definitions()
    )

    duplicate_definitions = (
        *definitions,
        definitions[0],
    )

    monkeypatch.setattr(
        registry_module,
        "build_tool_definitions",
        lambda: duplicate_definitions,
    )

    with pytest.raises(
        ValueError,
        match="Duplicate tool names detected",
    ):

        registry_module.ToolRegistry(
            invoice_id=agent_invoice.invoice_id,
            db_path=agent_integration_db,
            config=agent_integration_config,
        )

def test_registry_recovers_after_unauthorized_call(
    registry,
):

    unauthorized_call = ToolCall(
        call_id="unauthorized-call",
        tool_name="get_invoice",
        arguments={
            "invoice_id": (
                registry.scope.invoice_id + "-OTHER"
            ),
        },
    )

    rejected = registry.execute(
        unauthorized_call
    )

    assert rejected.status == (
        ToolExecutionStatus.FAILED
    )

    assert rejected.data is None

    authorized_call = ToolCall(
        call_id="authorized-call",
        tool_name="get_invoice",
        arguments={
            "invoice_id": registry.scope.invoice_id,
        },
    )

    accepted = registry.execute(
        authorized_call
    )

    assert accepted.status == (
        ToolExecutionStatus.SUCCESS
    )

    assert accepted.data is not None

    assert registry.scope.invoice_id == (
        authorized_call.arguments["invoice_id"]
    )

@pytest.mark.parametrize(
    "tool_name",
    [
        "execute_sql",
        "approve_payment",
        "update_invoice",
        "delete_invoice",
        "read_file",
        "execute_command",
        "get_invoice ",
        "GET_INVOICE",
    ],
)
def test_unauthorized_capabilities_rejected(
    registry,
    tool_name,
):

    call = ToolCall(
        call_id="unauthorized-capability",
        tool_name=tool_name,
        arguments={},
    )

    result = registry.execute(call)

    assert result.status == (
        ToolExecutionStatus.FAILED
    )

    assert result.data is None

    assert result.error_message == (
        "Tool could not retrieve "
        "the requested evidence"
    )
