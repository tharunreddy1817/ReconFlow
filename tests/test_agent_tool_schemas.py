import json

import pytest

from pydantic import ValidationError

from app.agent.tool_schemas import (
    InvoiceArguments,
    PurchaseOrderArguments,
    PreviousInvoicesArguments,
    SupplierHistoryArguments,
    PolicyArguments,
)


def test_valid_invoice_arguments():

    args = InvoiceArguments(
        invoice_id="INV-001"
    )

    assert args.invoice_id == "INV-001"


def test_strip_identifier_whitespace():

    args = InvoiceArguments(
        invoice_id="  INV-001  "
    )

    assert args.invoice_id == "INV-001"


@pytest.mark.parametrize(
    "invoice_id",
    ["", "   ", "A" * 129, 123, None],
)
def test_invalid_invoice_id(invoice_id):

    with pytest.raises(ValidationError):

        InvoiceArguments(
            invoice_id=invoice_id
        )


def test_forbid_database_path():

    with pytest.raises(ValidationError):

        InvoiceArguments.model_validate({
            "invoice_id": "INV-001",
            "db_path": "other.db",
        })


def test_forbid_unknown_arguments():

    with pytest.raises(ValidationError):

        PurchaseOrderArguments.model_validate({
            "po_id": "PO-001",
            "execute_sql": "SELECT * FROM invoices",
        })


def test_valid_previous_invoice_arguments():

    args = PreviousInvoicesArguments(
        invoice_id="INV-001",
        limit=10,
    )

    assert args.limit == 10


def test_default_history_limit():

    args = SupplierHistoryArguments(
        supplier_id="SUP-001"
    )

    assert args.limit == 20


@pytest.mark.parametrize(
    "limit",
    [0, -1, 101, True, "20", 1.5],
)
def test_invalid_history_limit(limit):

    with pytest.raises(ValidationError):

        SupplierHistoryArguments(
            supplier_id="SUP-001",
            limit=limit,
        )


def test_policy_without_exception_type():

    args = PolicyArguments()

    assert args.exception_type is None


def test_valid_policy_exception_type():

    args = PolicyArguments.model_validate_json(
        json.dumps({
            "exception_type": "QUANTITY_MISMATCH"
        })
    )

    assert args.exception_type is not None
    assert args.exception_type.value == "QUANTITY_MISMATCH"


def test_invalid_policy_exception_type():

    with pytest.raises(ValidationError):

        PolicyArguments.model_validate_json(
            json.dumps({
                "exception_type": "UNKNOWN"
            })
        )


def test_json_schema_forbids_extra_fields():

    schema = InvoiceArguments.model_json_schema()

    assert schema["additionalProperties"] is False

    assert "invoice_id" in schema["required"]


def test_database_path_not_exposed():

    schema = InvoiceArguments.model_json_schema()

    assert "db_path" not in schema["properties"]