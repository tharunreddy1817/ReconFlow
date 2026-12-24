import sqlite3

from pathlib import Path

import pytest

from app.agent.config import AgentConfig

from app.agent.tools.base import (
    read_only_connection,
)

from app.database.repository import (
    get_all_invoice_ids,
    get_invoice,
)

from app.database.reconciliation_repository import (
    get_latest_reconciliation_result,
)


@pytest.fixture(scope="session")
def agent_integration_db(tmp_path_factory):

    project_root = Path(__file__).resolve().parents[1]

    source_db = (
        project_root
        / "data"
        / "reconflow.db"
    )

    if not source_db.is_file():

        pytest.fail(
            "Synthetic ReconFlow database not found"
        )

    directory = tmp_path_factory.mktemp(
        "agent_integration"
    )

    destination_db = (
        directory / "integration.db"
    )

    with read_only_connection(source_db) as source:

        destination = sqlite3.connect(
            destination_db
        )

        try:

            source.backup(destination)

        finally:

            destination.close()

    return destination_db


@pytest.fixture
def agent_integration_config():

    return AgentConfig(
        provider="mock",
        model_name="test-model",
        max_steps=8,
        max_tool_calls=20,
        max_execution_seconds=60,
        max_total_tokens=50000,
        max_history_records=5,
        max_tool_result_chars=200000,
    )


@pytest.fixture
def agent_invoice(agent_integration_db):

    with read_only_connection(
        agent_integration_db
    ) as conn:

        invoice_ids = get_all_invoice_ids(conn)

        if not invoice_ids:

            pytest.fail(
                "Integration database contains no invoices"
            )

        invoice = get_invoice(
            conn,
            invoice_ids[0],
        )

        assert invoice is not None

        return invoice


@pytest.fixture
def agent_other_invoice(
    agent_integration_db,
    agent_invoice,
):

    with read_only_connection(
        agent_integration_db
    ) as conn:

        for invoice_id in get_all_invoice_ids(conn):

            invoice = get_invoice(
                conn,
                invoice_id,
            )

            if invoice is None:

                continue

            if (
                invoice.invoice_id
                != agent_invoice.invoice_id

                and invoice.po_id
                != agent_invoice.po_id

                and invoice.supplier_id
                != agent_invoice.supplier_id
            ):

                return invoice

    pytest.fail(
        "No invoice with an unrelated PO and supplier found"
    )


@pytest.fixture
def agent_reconciled_invoice(
    agent_integration_db,
):

    with read_only_connection(
        agent_integration_db
    ) as conn:

        for invoice_id in get_all_invoice_ids(conn):

            result = get_latest_reconciliation_result(
                conn,
                invoice_id,
            )

            if result is not None:

                return get_invoice(
                    conn,
                    invoice_id,
                )

    pytest.fail(
        "No persisted reconciliation results found. "
        "Run batch reconciliation before integration testing."
    )