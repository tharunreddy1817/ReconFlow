import sqlite3

from datetime import date
from types import SimpleNamespace

import pytest

from app.agent.tools import (
    documents,
    evidence,
    history,
)

from app.agent.tools.base import (
    EvidenceUnavailableError,
    RecordNotFoundError,
    read_only_connection,
    require_record,
    serialize_record,
)

from app.agent.tools.policy import (
    get_reconciliation_policy,
)


@pytest.fixture
def tool_db(tmp_path):

    path = tmp_path / "agent_test.db"

    conn = sqlite3.connect(path)

    try:
        conn.executescript(
            """
            CREATE TABLE invoices (
                invoice_id TEXT PRIMARY KEY,
                supplier_id TEXT NOT NULL,
                invoice_date TEXT NOT NULL
            );

            INSERT INTO invoices VALUES
                ('INV-001', 'SUP-001', '2026-01-01'),
                ('INV-002', 'SUP-001', '2026-01-02'),
                ('INV-003', 'SUP-002', '2026-01-03');
            """
        )

        conn.commit()

    finally:
        conn.close()

    return path


def make_invoice(
    invoice_id="INV-001",
    invoice_date=date(2026, 1, 1),
):

    return SimpleNamespace(
        invoice_id=invoice_id,
        invoice_number="BILL-001",
        supplier_id="SUP-001",
        po_id="PO-001",
        invoice_date=invoice_date,
    )


def test_read_only_connection(tool_db):

    with read_only_connection(tool_db) as conn:

        count = conn.execute(
            "SELECT COUNT(*) FROM invoices"
        ).fetchone()[0]

        assert count == 3


def test_read_only_blocks_insert(tool_db):

    with read_only_connection(tool_db) as conn:

        with pytest.raises(sqlite3.OperationalError):

            conn.execute(
                """
                INSERT INTO invoices VALUES
                ('INV-004', 'SUP-001', '2026-01-04')
                """
            )


def test_read_only_blocks_update(tool_db):

    with read_only_connection(tool_db) as conn:

        with pytest.raises(sqlite3.OperationalError):

            conn.execute(
                """
                UPDATE invoices
                SET supplier_id = 'OTHER'
                """
            )


def test_read_only_blocks_delete(tool_db):

    with read_only_connection(tool_db) as conn:

        with pytest.raises(sqlite3.OperationalError):
            conn.execute("DELETE FROM invoices")


def test_read_only_blocks_schema_changes(tool_db):

    with read_only_connection(tool_db) as conn:

        with pytest.raises(sqlite3.OperationalError):
            conn.execute("DROP TABLE invoices")


def test_missing_database(tmp_path):

    path = tmp_path / "missing.db"

    with pytest.raises(FileNotFoundError):

        with read_only_connection(path):
            pass

    assert not path.exists()


def test_connection_closed(tool_db):

    with read_only_connection(tool_db) as conn:
        conn.execute("SELECT 1")

    with pytest.raises(sqlite3.ProgrammingError):
        conn.execute("SELECT 1")


def test_require_record():

    record = {"invoice_id": "INV-001"}

    assert require_record(
        record,
        "Invoice",
        "INV-001",
    ) == record


def test_require_missing_record():

    with pytest.raises(RecordNotFoundError):

        require_record(
            None,
            "Invoice",
            "MISSING",
        )


def test_nested_serialization():

    data = {
        "records": [
            {"invoice_id": "INV-001"},
            {"invoice_id": "INV-002"},
        ]
    }

    assert serialize_record(data) == data


def test_get_invoice(tool_db, monkeypatch):

    monkeypatch.setattr(
        documents.repository,
        "get_invoice",
        lambda conn, invoice_id: {
            "invoice_id": invoice_id
        },
    )

    result = documents.get_invoice(
        "INV-001",
        tool_db,
    )

    assert result["source"] == "invoice"
    assert result["invoice"]["invoice_id"] == "INV-001"


def test_get_missing_invoice(tool_db, monkeypatch):

    monkeypatch.setattr(
        documents.repository,
        "get_invoice",
        lambda conn, invoice_id: None,
    )

    with pytest.raises(RecordNotFoundError):

        documents.get_invoice(
            "MISSING",
            tool_db,
        )


def test_get_purchase_order(tool_db, monkeypatch):

    monkeypatch.setattr(
        documents.repository,
        "get_purchase_order",
        lambda conn, po_id: {"po_id": po_id},
    )

    result = documents.get_purchase_order(
        "PO-001",
        tool_db,
    )

    assert result["purchase_order"]["po_id"] == "PO-001"


def test_get_goods_receipts(tool_db, monkeypatch):

    monkeypatch.setattr(
        documents.repository,
        "get_purchase_order",
        lambda conn, po_id: {"po_id": po_id},
    )

    monkeypatch.setattr(
        documents.repository,
        "get_goods_receipts_by_po",
        lambda conn, po_id: [
            {"receipt_id": "GR-001"},
            {"receipt_id": "GR-002"},
        ],
    )

    result = documents.get_goods_receipts(
        "PO-001",
        tool_db,
    )

    assert result["receipt_count"] == 2


def test_missing_goods_receipts(tool_db, monkeypatch):

    monkeypatch.setattr(
        documents.repository,
        "get_purchase_order",
        lambda conn, po_id: {"po_id": po_id},
    )

    monkeypatch.setattr(
        documents.repository,
        "get_goods_receipts_by_po",
        lambda conn, po_id: [],
    )

    result = documents.get_goods_receipts(
        "PO-001",
        tool_db,
    )

    assert result["receipt_count"] == 0
    assert result["goods_receipts"] == []


def test_receipts_for_missing_po(tool_db, monkeypatch):

    monkeypatch.setattr(
        documents.repository,
        "get_purchase_order",
        lambda conn, po_id: None,
    )

    with pytest.raises(RecordNotFoundError):

        documents.get_goods_receipts(
            "MISSING",
            tool_db,
        )


def test_previous_invoices(tool_db, monkeypatch):

    previous = make_invoice("INV-001")

    current = make_invoice(
        "INV-002",
        date(2026, 1, 2),
    )

    future = make_invoice(
        "INV-003",
        date(2026, 1, 3),
    )

    monkeypatch.setattr(
        history.repository,
        "get_invoice",
        lambda conn, invoice_id: current,
    )

    monkeypatch.setattr(
        history.repository,
        "get_invoices_by_po",
        lambda conn, po_id: [
            previous,
            current,
            future,
        ],
    )

    monkeypatch.setattr(
        history.repository,
        "get_invoices_by_supplier_number",
        lambda conn, supplier_id, invoice_number: [
            previous,
            current,
            future,
        ],
    )

    result = history.get_previous_invoices(
        "INV-002",
        db_path=tool_db,
    )

    assert result["previous_invoice_count"] == 1
    assert result["duplicate_candidate_count"] == 2


def test_supplier_history(tool_db, monkeypatch):

    monkeypatch.setattr(
        history.repository,
        "get_supplier",
        lambda conn, supplier_id: {
            "supplier_id": supplier_id
        },
    )

    monkeypatch.setattr(
        history.repository,
        "get_invoice",
        lambda conn, invoice_id: {
            "invoice_id": invoice_id
        },
    )

    result = history.get_supplier_history(
        "SUP-001",
        limit=1,
        db_path=tool_db,
    )

    assert result["total_invoice_count"] == 2
    assert result["returned_invoice_count"] == 1
    assert result["truncated"] is True

    assert (
        result["invoices"][0]["invoice_id"]
        == "INV-002"
    )


@pytest.mark.parametrize(
    "limit",
    [0, -1, 101, True, 1.5],
)
def test_invalid_history_limit(tool_db, limit):

    with pytest.raises(ValueError):

        history.get_supplier_history(
            "SUP-001",
            limit=limit,
            db_path=tool_db,
        )


def test_matching_evidence(tool_db, monkeypatch):

    monkeypatch.setattr(
        evidence.repository,
        "get_invoice",
        lambda conn, invoice_id: {
            "invoice_id": invoice_id
        },
    )

    monkeypatch.setattr(
        evidence,
        "get_latest_reconciliation_result",
        lambda conn, invoice_id: {
            "invoice_id": invoice_id,
            "matched_items": [],
        },
    )

    result = evidence.get_matching_evidence(
        "INV-001",
        tool_db,
    )

    assert result["source"] == "persisted_reconciliation"

    assert (
        result["reconciliation_evidence"]["invoice_id"]
        == "INV-001"
    )


def test_calculate_discrepancy(tool_db, monkeypatch):

    monkeypatch.setattr(
        evidence.repository,
        "get_invoice",
        lambda conn, invoice_id: {
            "invoice_id": invoice_id
        },
    )

    monkeypatch.setattr(
        evidence,
        "get_latest_reconciliation_result",
        lambda conn, invoice_id: {
            "disputed_amount_cents": 50000
        },
    )

    result = evidence.calculate_discrepancy(
        "INV-001",
        tool_db,
    )

    assert (
        result["reconciliation_evidence"]
        ["disputed_amount_cents"]
        == 50000
    )


def test_missing_reconciliation_evidence(
    tool_db,
    monkeypatch,
):

    monkeypatch.setattr(
        evidence.repository,
        "get_invoice",
        lambda conn, invoice_id: {
            "invoice_id": invoice_id
        },
    )

    monkeypatch.setattr(
        evidence,
        "get_latest_reconciliation_result",
        lambda conn, invoice_id: None,
    )

    with pytest.raises(EvidenceUnavailableError):

        evidence.get_matching_evidence(
            "INV-001",
            tool_db,
        )


def test_complete_policy():

    result = get_reconciliation_policy()

    assert len(result["policy"]["rules"]) == 5


def test_specific_policy():

    result = get_reconciliation_policy(
        "quantity_mismatch"
    )

    assert list(result["policy"]["rules"]) == [
        "QUANTITY_MISMATCH"
    ]


def test_invalid_policy():

    with pytest.raises(ValueError):
        get_reconciliation_policy("UNKNOWN")


def test_policy_cannot_be_mutated():

    first = get_reconciliation_policy()

    first["policy"]["rules"].clear()

    second = get_reconciliation_policy()

    assert len(second["policy"]["rules"]) == 5

def test_read_only_connection_closed_after_failure(
    tool_db,
):

    observed_connections = []

    with pytest.raises(
        RuntimeError,
        match="Simulated tool failure",
    ):

        with read_only_connection(tool_db) as conn:

            observed_connections.append(conn)

            assert conn.execute(
                "PRAGMA query_only"
            ).fetchone()[0] == 1

            raise RuntimeError(
                "Simulated tool failure"
            )

    assert len(observed_connections) == 1

    with pytest.raises(
        sqlite3.ProgrammingError,
        match="closed database",
    ):

        observed_connections[0].execute(
            "SELECT 1"
        )

    with read_only_connection(tool_db) as conn:

        assert conn.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0] == "ok"
