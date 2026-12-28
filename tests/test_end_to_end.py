import sqlite3

from contextlib import closing
from pathlib import Path

import pytest

from app.database.connection import (
    get_connection,
    initialize_database,
)

from app.database.repository import (
    get_purchase_order,
    get_goods_receipt,
    get_invoice,
    get_goods_receipts_by_po,
    get_invoices_by_po,
)

from app.schemas.ingestion import IngestionStatus

from app.schemas.reconciliation import (
    ReconciliationStatus,
    ExceptionType,
)

from app.services import (
    IngestionService,
    ReconciliationService,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]

DB_PATH: Path
NATIVE_DOCUMENTS: Path

@pytest.fixture(scope="module", autouse=True)
def isolated_source_resources(
    agent_seed_db,
    native_test_documents,
):

    with pytest.MonkeyPatch.context() as patch:

        patch.setitem(
            globals(),
            "DB_PATH",
            agent_seed_db,
        )

        patch.setitem(
            globals(),
            "NATIVE_DOCUMENTS",
            native_test_documents,
        )

        yield

@pytest.fixture
def integration_db(tmp_path):

    db_path = tmp_path / "integration.db"

    initialize_database(db_path)

    # Copy only supplier and product master data.
    with closing(get_connection(DB_PATH)) as source:

        with closing(get_connection(db_path)) as target:

            with target:

                for table in ("suppliers", "products"):

                    rows = source.execute(
                        f"SELECT * FROM {table}"
                    ).fetchall()

                    assert rows, (
                        f"No master data in {table}"
                    )

                    columns = list(rows[0].keys())

                    column_names = ", ".join(
                        columns
                    )

                    placeholders = ", ".join(
                        "?" for _ in columns
                    )

                    target.executemany(
                        f"""
                        INSERT INTO {table}
                        ({column_names})
                        VALUES ({placeholders})
                        """,
                        [
                            tuple(row[column]
                                  for column in columns)
                            for row in rows
                        ],
                    )

    return db_path


@pytest.fixture
def ingestion_service(integration_db):

    return IngestionService(
        db_path=integration_db
    )


@pytest.fixture
def reconciliation_service(integration_db):

    return ReconciliationService(
        db_path=integration_db
    )


def count_rows(db_path, table):

    with closing(get_connection(db_path)) as conn:

        return conn.execute(
            f"SELECT COUNT(*) FROM {table}"
        ).fetchone()[0]


def document_path(entity_id):

    path = NATIVE_DOCUMENTS / f"{entity_id}.pdf"

    assert path.is_file(), (
        f"Required PDF does not exist: {path}"
    )

    return path

def test_integration_database_isolation(
    integration_db,
):

    assert count_rows(
        integration_db,
        "suppliers",
    ) == 20

    assert count_rows(
        integration_db,
        "products",
    ) == 100

    empty_tables = [
        "purchase_orders",
        "purchase_order_items",
        "goods_receipts",
        "goods_receipt_items",
        "invoices",
        "invoice_items",
        "document_ingestions",
        "reconciliation_runs",
        "reconciliation_results",
        "reconciliation_matched_items",
        "reconciliation_exceptions",
    ]

    for table in empty_tables:

        assert count_rows(
            integration_db,
            table,
        ) == 0

def test_native_purchase_order_ingestion(
    integration_db,
    ingestion_service,
):

    result = ingestion_service.ingest_and_persist(
        document_path("PO-00001")
    )

    assert result.record.status == (
        IngestionStatus.INGESTED
    ), result.record.error_message

    assert result.record.document_type == (
        "PURCHASE_ORDER"
    )

    assert result.record.entity_id == (
        "PO-00001"
    )

    assert result.extraction_result is not None

    with closing(
        get_connection(integration_db)
    ) as conn:

        stored = get_purchase_order(
            conn,
            "PO-00001",
        )

    assert stored is not None

    assert ingestion_service._documents_equal(
        stored,
        result.extraction_result.document,
    )

    assert count_rows(
        integration_db,
        "purchase_orders",
    ) == 1

    assert count_rows(
        integration_db,
        "purchase_order_items",
    ) == len(stored.items)

    assert count_rows(
        integration_db,
        "document_ingestions",
    ) == 1

def test_native_goods_receipt_ingestion(
    integration_db,
    ingestion_service,
):

    po_result = (
        ingestion_service.ingest_and_persist(
            document_path("PO-00001")
        )
    )

    assert po_result.inserted, (
        po_result.record.error_message
    )

    receipt_result = (
        ingestion_service.ingest_and_persist(
            document_path("GR-00001")
        )
    )

    assert receipt_result.inserted, (
        receipt_result.record.error_message
    )

    assert receipt_result.record.document_type == (
        "GOODS_RECEIPT"
    )

    with closing(
        get_connection(integration_db)
    ) as conn:

        receipt = get_goods_receipt(
            conn,
            "GR-00001",
        )

    assert receipt is not None

    assert receipt.po_id == "PO-00001"

    assert len(receipt.items) == 2

    assert ingestion_service._documents_equal(
        receipt,
        receipt_result.extraction_result.document,
    )

    assert count_rows(
        integration_db,
        "goods_receipts",
    ) == 1

    assert count_rows(
        integration_db,
        "goods_receipt_items",
    ) == 2

    assert count_rows(
        integration_db,
        "document_ingestions",
    ) == 2

def test_native_invoice_ingestion(
    integration_db,
    ingestion_service,
):

    with closing(get_connection(DB_PATH)) as conn:

        invoices = get_invoices_by_po(
            conn,
            "PO-00001",
        )

    assert invoices

    expected_invoice = invoices[0]

    po_result = (
        ingestion_service.ingest_and_persist(
            document_path("PO-00001")
        )
    )

    assert po_result.inserted, (
        po_result.record.error_message
    )

    result = ingestion_service.ingest_and_persist(
        document_path(
            expected_invoice.invoice_id
        )
    )

    assert result.inserted, (
        result.record.error_message
    )

    assert result.record.document_type == "INVOICE"

    with closing(
        get_connection(integration_db)
    ) as conn:

        stored = get_invoice(
            conn,
            expected_invoice.invoice_id,
        )

    assert stored is not None

    assert stored.po_id == "PO-00001"

    assert ingestion_service._documents_equal(
        stored,
        result.extraction_result.document,
    )

    assert count_rows(
        integration_db,
        "invoices",
    ) == 1

    assert count_rows(
        integration_db,
        "invoice_items",
    ) == len(stored.items)

def test_native_pdf_duplicate_prevention(
    integration_db,
    ingestion_service,
):

    path = document_path("PO-00001")

    first = ingestion_service.ingest_and_persist(
        path
    )

    assert first.inserted, (
        first.record.error_message
    )

    second = ingestion_service.ingest_and_persist(
        path
    )

    assert second.record.status == (
        IngestionStatus.SKIPPED_DUPLICATE_FILE
    )

    assert second.extraction_result is None

    assert first.record.file_hash == (
        second.record.file_hash
    )

    assert count_rows(
        integration_db,
        "purchase_orders",
    ) == 1

    assert count_rows(
        integration_db,
        "document_ingestions",
    ) == 2

def ingest_transaction_bundle(
    ingestion_service,
    po_id,
):

    with closing(get_connection(DB_PATH)) as conn:

        purchase_order = get_purchase_order(
            conn,
            po_id,
        )

        receipts = get_goods_receipts_by_po(
            conn,
            po_id,
        )

        invoices = get_invoices_by_po(
            conn,
            po_id,
        )

    assert purchase_order is not None
    assert invoices

    entity_ids = [
        purchase_order.po_id,
        *[
            receipt.receipt_id
            for receipt in receipts
        ],
        *[
            invoice.invoice_id
            for invoice in invoices
        ],
    ]

    results = []

    for entity_id in entity_ids:

        result = ingestion_service.ingest_and_persist(
            document_path(entity_id)
        )

        assert result.record.status == (
            IngestionStatus.INGESTED
        ), (
            f"Ingestion failed for {entity_id}: "
            f"{result.record.error_message}"
        )

        results.append(result)

    return results, invoices


def financial_signature(result):

    return {
        "invoice_id": result.invoice_id,
        "po_id": result.po_id,
        "supplier_id": result.supplier_id,
        "status": result.status.value,
        "invoice_total_cents": (
            result.invoice_total_cents
        ),
        "total_disputed_amount_cents": (
            result.total_disputed_amount_cents
        ),
        "exception_types": sorted(
            exception.exception_type.value
            for exception in result.exceptions
        ),
    }

@pytest.fixture
def clean_scenario():

    baseline_service = ReconciliationService(
        db_path=DB_PATH
    )

    results = baseline_service.reconcile_all()

    for result in results:

        if result.status != (
            ReconciliationStatus.MATCHED
        ):

            continue

        if result.exceptions:

            continue

        if result.total_disputed_amount_cents != 0:

            continue

        with closing(get_connection(DB_PATH)) as conn:

            invoices = get_invoices_by_po(
                conn,
                result.po_id,
            )

            receipts = get_goods_receipts_by_po(
                conn,
                result.po_id,
            )

        if len(invoices) == 1 and receipts:

            return result

    pytest.fail(
        "No suitable clean reconciliation scenario found"
    )

def test_complete_three_way_reconciliation(
    integration_db,
    ingestion_service,
    reconciliation_service,
    clean_scenario,
):

    ingestion_results, invoices = (
        ingest_transaction_bundle(
            ingestion_service,
            clean_scenario.po_id,
        )
    )

    assert len(ingestion_results) >= 3

    assert len(invoices) == 1

    result = reconciliation_service.reconcile(
        clean_scenario.invoice_id
    )

    assert result.status == (
        ReconciliationStatus.MATCHED
    )

    assert result.exceptions == []

    assert result.validation_issues == []

    assert result.total_disputed_amount_cents == 0

    assert result.matched_items

    assert financial_signature(result) == (
        financial_signature(clean_scenario)
    )

    assert count_rows(
        integration_db,
        "purchase_orders",
    ) == 1

    assert count_rows(
        integration_db,
        "goods_receipts",
    ) >= 1

    assert count_rows(
        integration_db,
        "invoices",
    ) == 1

    # Read-only reconciliation must not
    # create persistent result records.

    assert count_rows(
        integration_db,
        "reconciliation_runs",
    ) == 0

    assert count_rows(
        integration_db,
        "reconciliation_results",
    ) == 0

def line_financial_signature(item):

    return (
        item.product_id,
        item.matching_status.value,
        item.quantity_ordered,
        item.quantity_received,
        item.quantity_previously_billed,
        item.quantity_billed,
        item.supported_quantity,
        item.unsupported_quantity,
        item.po_unit_price_cents,
        item.invoice_unit_price_cents,
    )


def test_end_to_end_financial_calculations(
    ingestion_service,
    reconciliation_service,
    clean_scenario,
):

    ingest_transaction_bundle(
        ingestion_service,
        clean_scenario.po_id,
    )

    result = reconciliation_service.reconcile(
        clean_scenario.invoice_id
    )

    expected_items = sorted(
        [
            line_financial_signature(item)
            for item in clean_scenario.matched_items
        ],
        key=repr,
    )

    actual_items = sorted(
        [
            line_financial_signature(item)
            for item in result.matched_items
        ],
        key=repr,
    )

    assert actual_items == expected_items

    for item in result.matched_items:

        assert item.unsupported_quantity == 0

        assert item.supported_quantity == (
            item.quantity_billed
        )

        assert item.po_unit_price_cents == (
            item.invoice_unit_price_cents
        )

        assert item.evidence.po_id == (
            result.po_id
        )

def test_end_to_end_result_persistence(
    integration_db,
    ingestion_service,
    reconciliation_service,
    clean_scenario,
):

    ingest_transaction_bundle(
        ingestion_service,
        clean_scenario.po_id,
    )

    reconciliation_service.reconcile_and_persist(
        clean_scenario.invoice_id
    )

    runs = reconciliation_service.list_runs()

    assert len(runs) == 1

    run = runs[0]

    assert run.status.value == "COMPLETED"

    assert run.total_invoices == 1

    assert run.successful_invoices == 1

    assert run.failed_invoices == 0

    assert run.completed_at is not None

    stored_results = (
        reconciliation_service.get_run_results(
            run.run_id
        )
    )

    assert len(stored_results) == 1

    stored = stored_results[0]

    assert stored.run_id == run.run_id

    assert financial_signature(
        stored.result
    ) == financial_signature(
        clean_scenario
    )

    retrieved = reconciliation_service.get_result(
        stored.result_id
    )

    assert retrieved == stored

    latest = reconciliation_service.get_latest_result(
        clean_scenario.invoice_id
    )

    assert latest == stored

    history = reconciliation_service.get_invoice_history(
        clean_scenario.invoice_id
    )

    assert history == [stored]

    assert count_rows(
        integration_db,
        "reconciliation_runs",
    ) == 1

    assert count_rows(
        integration_db,
        "reconciliation_results",
    ) == 1

    assert count_rows(
        integration_db,
        "reconciliation_matched_items",
    ) == len(stored.result.matched_items)

    assert count_rows(
        integration_db,
        "reconciliation_exceptions",
    ) == 0

def test_end_to_end_reconciliation_history(
    integration_db,
    ingestion_service,
    reconciliation_service,
    clean_scenario,
):

    ingest_transaction_bundle(
        ingestion_service,
        clean_scenario.po_id,
    )

    reconciliation_service.reconcile_and_persist(
        clean_scenario.invoice_id
    )

    first = reconciliation_service.get_latest_result(
        clean_scenario.invoice_id
    )

    assert first is not None

    reconciliation_service.reconcile_and_persist(
        clean_scenario.invoice_id
    )

    second = reconciliation_service.get_latest_result(
        clean_scenario.invoice_id
    )

    assert second is not None

    assert first.result_id != second.result_id

    assert first.run_id != second.run_id

    assert financial_signature(
        first.result
    ) == financial_signature(
        second.result
    )

    history = reconciliation_service.get_invoice_history(
        clean_scenario.invoice_id
    )

    assert len(history) == 2

    assert history[0] == second

    assert history[1] == first

    assert count_rows(
        integration_db,
        "reconciliation_runs",
    ) == 2

    assert count_rows(
        integration_db,
        "reconciliation_results",
    ) == 2

    assert count_rows(
        integration_db,
        "invoices",
    ) == 1

@pytest.fixture(scope="module")
def exception_scenarios():

    baseline_service = ReconciliationService(
        db_path=DB_PATH
    )

    results = baseline_service.reconcile_all()

    scenarios = {}

    for result in results:

        exception_types = {
            exception.exception_type
            for exception in result.exceptions
        }

        # Select isolated exception categories.
        if len(exception_types) != 1:

            continue

        exception_type = next(
            iter(exception_types)
        )

        if exception_type not in scenarios:

            scenarios[exception_type] = result

    for exception_type in ExceptionType:

        assert exception_type in scenarios, (
            f"No scenario found for "
            f"{exception_type.value}"
        )

    return scenarios

@pytest.mark.parametrize(
    "exception_type",
    [
        ExceptionType.QUANTITY_MISMATCH,
        ExceptionType.PRICE_MISMATCH,
        ExceptionType.MISSING_RECEIPT,
        ExceptionType.DUPLICATE_INVOICE,
        ExceptionType.UNMATCHED_PRODUCT,
    ],
)
def test_end_to_end_exception_detection(
    integration_db,
    ingestion_service,
    reconciliation_service,
    exception_scenarios,
    exception_type,
):

    expected = exception_scenarios[
        exception_type
    ]

    ingestion_results, invoices = (
        ingest_transaction_bundle(
            ingestion_service,
            expected.po_id,
        )
    )

    assert ingestion_results

    assert invoices

    result = reconciliation_service.reconcile(
        expected.invoice_id
    )

    detected_types = {
        exception.exception_type
        for exception in result.exceptions
    }

    assert exception_type in detected_types

    assert result.status == expected.status

    assert financial_signature(result) == (
        financial_signature(expected)
    )

    expected_items = sorted(
        [
            line_financial_signature(item)
            for item in expected.matched_items
        ],
        key=repr,
    )

    actual_items = sorted(
        [
            line_financial_signature(item)
            for item in result.matched_items
        ],
        key=repr,
    )

    assert actual_items == expected_items

    if exception_type == (
        ExceptionType.MISSING_RECEIPT
    ):

        assert count_rows(
            integration_db,
            "goods_receipts",
        ) == 0

    if exception_type == (
        ExceptionType.DUPLICATE_INVOICE
    ):

        assert count_rows(
            integration_db,
            "invoices",
        ) >= 2

        if exception_type == (
            ExceptionType.UNMATCHED_PRODUCT
        ):

            unmatched_exceptions = [
                exception
                for exception in result.exceptions
                if exception.exception_type
                == ExceptionType.UNMATCHED_PRODUCT
            ]

            assert unmatched_exceptions

            for exception in unmatched_exceptions:

                assert exception.financial_difference_cents is None

                assert exception.disputed_amount_cents is None

            unmatched_items = [
                item
                for item in result.matched_items
                if item.matching_status.value == "UNMATCHED"
            ]

            assert unmatched_items

            for item in unmatched_items:

                assert item.po_item_id is None

                assert item.supported_quantity is None

                assert item.unsupported_quantity is None

                assert item.po_unit_price_cents is None

            assert result.total_disputed_amount_cents == (
                expected.total_disputed_amount_cents
            )

def exception_financial_signature(exception):

    return (
        exception.exception_type.value,
        exception.product_id,
        exception.expected_value,
        exception.actual_value,
        exception.difference,
        exception.financial_difference_cents,
        exception.disputed_amount_cents,
    )


@pytest.mark.parametrize(
    "exception_type",
    list(ExceptionType),
)
def test_end_to_end_exception_persistence(
    integration_db,
    ingestion_service,
    reconciliation_service,
    exception_scenarios,
    exception_type,
):

    expected = exception_scenarios[
        exception_type
    ]

    ingest_transaction_bundle(
        ingestion_service,
        expected.po_id,
    )

    reconciliation_service.reconcile_and_persist(
        expected.invoice_id
    )

    stored = (
        reconciliation_service.get_latest_result(
            expected.invoice_id
        )
    )

    assert stored is not None

    result = stored.result

    assert financial_signature(result) == (
        financial_signature(expected)
    )

    expected_exceptions = sorted(
        [
            exception_financial_signature(exception)
            for exception in expected.exceptions
        ],
        key=repr,
    )

    actual_exceptions = sorted(
        [
            exception_financial_signature(exception)
            for exception in result.exceptions
        ],
        key=repr,
    )

    assert actual_exceptions == (
        expected_exceptions
    )

    assert count_rows(
        integration_db,
        "reconciliation_exceptions",
    ) == len(result.exceptions)

    assert count_rows(
        integration_db,
        "reconciliation_matched_items",
    ) == len(result.matched_items)

    assert result.evidence.po_id == (
        expected.po_id
    )

    assert expected.invoice_id in (
        result.evidence.invoice_ids
    )

    for exception in result.exceptions:

        assert exception.message

        assert exception.recommended_action

        assert exception.evidence is not None

    retrieved = (
        reconciliation_service.get_result(
            stored.result_id
        )
    )

    assert retrieved == stored

    run = reconciliation_service.get_run(
        stored.run_id
    )

    assert run is not None

    assert run.status.value == "COMPLETED"

    assert run.successful_invoices == 1

    assert run.failed_invoices == 0

def test_end_to_end_missing_receipt_recovery(
    integration_db,
    ingestion_service,
    reconciliation_service,
    clean_scenario,
):

    with closing(get_connection(DB_PATH)) as conn:

        receipts = get_goods_receipts_by_po(
            conn,
            clean_scenario.po_id,
        )

    assert receipts

    # Step 1: Upload only the purchase order.

    po_result = (
        ingestion_service.ingest_and_persist(
            document_path(
                clean_scenario.po_id
            )
        )
    )

    assert po_result.inserted, (
        po_result.record.error_message
    )

    # Step 2: Upload the invoice without receipts.

    invoice_result = (
        ingestion_service.ingest_and_persist(
            document_path(
                clean_scenario.invoice_id
            )
        )
    )

    assert invoice_result.inserted, (
        invoice_result.record.error_message
    )

    assert count_rows(
        integration_db,
        "goods_receipts",
    ) == 0

    # Step 3: Perform initial reconciliation.

    reconciliation_service.reconcile_and_persist(
        clean_scenario.invoice_id
    )

    initial = (
        reconciliation_service.get_latest_result(
            clean_scenario.invoice_id
        )
    )

    assert initial is not None

    assert ExceptionType.MISSING_RECEIPT in {
        exception.exception_type
        for exception in initial.result.exceptions
    }

    assert initial.result.status != (
        ReconciliationStatus.MATCHED
    )

    # Step 4: Upload the missing goods receipts.

    for receipt in receipts:

        receipt_result = (
            ingestion_service.ingest_and_persist(
                document_path(
                    receipt.receipt_id
                )
            )
        )

        assert receipt_result.inserted, (
            receipt_result.record.error_message
        )

    # Step 5: Reconcile again.

    reconciliation_service.reconcile_and_persist(
        clean_scenario.invoice_id
    )

    recovered = (
        reconciliation_service.get_latest_result(
            clean_scenario.invoice_id
        )
    )

    assert recovered is not None

    assert recovered.result.status == (
        ReconciliationStatus.MATCHED
    )

    assert recovered.result.exceptions == []

    assert recovered.result.validation_issues == []

    assert (
        recovered.result.total_disputed_amount_cents
        == 0
    )

    assert financial_signature(
        recovered.result
    ) == financial_signature(
        clean_scenario
    )

    # Step 6: Verify historical results.

    history = (
        reconciliation_service.get_invoice_history(
            clean_scenario.invoice_id
        )
    )

    assert len(history) == 2

    assert history[0] == recovered

    assert history[1] == initial

    assert recovered.result_id != (
        initial.result_id
    )

    assert count_rows(
        integration_db,
        "invoices",
    ) == 1

    assert count_rows(
        integration_db,
        "reconciliation_runs",
    ) == 2

    assert count_rows(
        integration_db,
        "reconciliation_results",
    ) == 2

    assert count_rows(
        integration_db,
        "reconciliation_exceptions",
    ) == len(initial.result.exceptions)

def test_end_to_end_out_of_order_ingestion(
    integration_db,
    ingestion_service,
    reconciliation_service,
    clean_scenario,
):

    invoice_path = document_path(
        clean_scenario.invoice_id
    )

    # Step 1: Attempt invoice ingestion
    # before the purchase order exists.

    failed = ingestion_service.ingest_and_persist(
        invoice_path
    )

    assert failed.record.status == (
        IngestionStatus.FAILED
    )

    assert failed.record.error_message

    assert count_rows(
        integration_db,
        "invoices",
    ) == 0

    assert count_rows(
        integration_db,
        "invoice_items",
    ) == 0

    # Step 2: Upload the purchase order.

    po_result = (
        ingestion_service.ingest_and_persist(
            document_path(
                clean_scenario.po_id
            )
        )
    )

    assert po_result.inserted

    # Step 3: Retry the identical invoice.

    retried = ingestion_service.ingest_and_persist(
        invoice_path
    )

    assert retried.inserted, (
        retried.record.error_message
    )

    assert retried.record.file_hash == (
        failed.record.file_hash
    )

    # Step 4: Verify ingestion history.

    history = ingestion_service.get_file_history(
        retried.record.file_hash
    )

    assert len(history) == 2

    assert history[0].status == (
        IngestionStatus.INGESTED
    )

    assert history[1].status == (
        IngestionStatus.FAILED
    )

    # Step 5: Upload associated goods receipts.

    with closing(get_connection(DB_PATH)) as conn:

        receipts = get_goods_receipts_by_po(
            conn,
            clean_scenario.po_id,
        )

    assert receipts

    for receipt in receipts:

        result = ingestion_service.ingest_and_persist(
            document_path(
                receipt.receipt_id
            )
        )

        assert result.inserted

    # Step 6: Complete reconciliation.

    result = reconciliation_service.reconcile(
        clean_scenario.invoice_id
    )

    assert result.status == (
        ReconciliationStatus.MATCHED
    )

    assert financial_signature(result) == (
        financial_signature(clean_scenario)
    )

    assert count_rows(
        integration_db,
        "invoices",
    ) == 1

    # Step 7: Verify database integrity.

    with closing(
        get_connection(integration_db)
    ) as conn:

        assert not conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

        assert conn.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0] == "ok"

