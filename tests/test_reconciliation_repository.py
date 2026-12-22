import sqlite3

from contextlib import closing
from datetime import datetime, timezone

import pytest

from pydantic import ValidationError

from app.database.connection import (
    get_connection,
    initialize_database,
)

from app.database.repository import (
    get_all_invoice_ids,
)

from app.database.reconciliation_repository import (
    insert_reconciliation_run,
    update_reconciliation_run,
    insert_reconciliation_result,
    get_reconciliation_run,
    get_reconciliation_result,
    get_latest_reconciliation_result,
    get_invoice_reconciliation_history,
    get_run_reconciliation_results,
    list_reconciliation_runs,
)

from app.schemas.reconciliation_persistence import (
    ReconciliationRun,
    ReconciliationRunType,
    ReconciliationRunStatus,
    StoredReconciliationResult,
)

from app.services import ReconciliationService


@pytest.fixture
def db_path(tmp_path):

    path = tmp_path / "test_persistence.db"

    initialize_database(path)

    return path


@pytest.fixture
def populated_db_path(tmp_path):

    path = tmp_path / "populated.db"

    with closing(get_connection()) as source:

        with closing(sqlite3.connect(path)) as target:

            source.backup(target)

    with closing(get_connection(path)) as conn:

        with conn:

            for table in [
                "reconciliation_exceptions",
                "reconciliation_matched_items",
                "reconciliation_results",
                "reconciliation_runs",
            ]:

                conn.execute(
                    f"DELETE FROM {table}"
                )

    return path


@pytest.fixture
def service(populated_db_path):

    return ReconciliationService(
        db_path=populated_db_path
    )


@pytest.fixture
def invoice_id(populated_db_path):

    with closing(
        get_connection(populated_db_path)
    ) as conn:

        return get_all_invoice_ids(conn)[0]


@pytest.fixture
def run(service):

    return ReconciliationRun(
        run_type=ReconciliationRunType.SINGLE,
        matching_config=service.matching_config,
        total_invoices=1,
    )


@pytest.fixture
def stored(service, invoice_id, run):

    return StoredReconciliationResult(
        run_id=run.run_id,
        result=service.reconcile(invoice_id),
    )


def complete_run(run):

    return ReconciliationRun.model_validate({
        **run.model_dump(),
        "status": ReconciliationRunStatus.COMPLETED,
        "successful_invoices": run.total_invoices,
        "completed_at": datetime.now(timezone.utc),
    })

def test_invalid_run_counts(service):

    with pytest.raises(ValidationError):

        ReconciliationRun(
            run_type=ReconciliationRunType.BATCH,
            matching_config=service.matching_config,
            total_invoices=2,
            successful_invoices=3,
        )


def test_invalid_single_run(service):

    with pytest.raises(ValidationError):

        ReconciliationRun(
            run_type=ReconciliationRunType.SINGLE,
            matching_config=service.matching_config,
            total_invoices=2,
        )


def test_insert_and_retrieve_run(
    db_path,
    run,
):

    with closing(get_connection(db_path)) as conn:

        with conn:

            insert_reconciliation_run(conn, run)

        assert get_reconciliation_run(
            conn,
            run.run_id,
        ) == run


def test_duplicate_run_rejected(
    db_path,
    run,
):

    with closing(get_connection(db_path)) as conn:

        with conn:

            insert_reconciliation_run(conn, run)

        with pytest.raises(sqlite3.IntegrityError):

            with conn:

                insert_reconciliation_run(conn, run)


def test_invalid_run_finalization(
    db_path,
    run,
):

    with closing(get_connection(db_path)) as conn:

        with conn:

            insert_reconciliation_run(conn, run)

        completed = complete_run(run)

        with pytest.raises(
            ValueError,
            match="Successful invoice count",
        ):

            with conn:

                update_reconciliation_run(
                    conn,
                    completed,
                )

        retrieved = get_reconciliation_run(
            conn,
            run.run_id,
        )

        assert retrieved is not None
        assert retrieved.status.value == "RUNNING"

def test_result_round_trip(
    populated_db_path,
    run,
    stored,
):

    with closing(
        get_connection(populated_db_path)
    ) as conn:

        with conn:

            insert_reconciliation_run(conn, run)

            insert_reconciliation_result(
                conn,
                stored,
            )

            update_reconciliation_run(
                conn,
                complete_run(run),
            )

        retrieved = get_reconciliation_result(
            conn,
            stored.result_id,
        )

        assert retrieved is not None
        assert retrieved == stored

        assert retrieved.model_dump(mode="json") == (
            stored.model_dump(mode="json")
        )


def test_result_requires_transaction(
    populated_db_path,
    stored,
):

    with closing(
        get_connection(populated_db_path)
    ) as conn:

        with pytest.raises(
            RuntimeError,
            match="active database transaction",
        ):

            insert_reconciliation_result(
                conn,
                stored,
            )


def test_duplicate_result_rejected(
    populated_db_path,
    run,
    stored,
):

    with closing(
        get_connection(populated_db_path)
    ) as conn:

        with conn:

            insert_reconciliation_run(conn, run)

            insert_reconciliation_result(
                conn,
                stored,
            )

            with pytest.raises(ValueError):

                insert_reconciliation_result(
                    conn,
                    stored,
                )

        results = get_run_reconciliation_results(
            conn,
            run.run_id,
        )

        assert results == [stored]


def test_finished_run_cannot_be_modified(
    populated_db_path,
    run,
    stored,
):

    with closing(
        get_connection(populated_db_path)
    ) as conn:

        completed = complete_run(run)

        with conn:

            insert_reconciliation_run(conn, run)

            insert_reconciliation_result(
                conn,
                stored,
            )

            update_reconciliation_run(
                conn,
                completed,
            )

        with pytest.raises(
            ValueError,
            match="cannot be modified",
        ):

            with conn:

                update_reconciliation_run(
                    conn,
                    completed,
                )


def test_finished_run_rejects_new_results(
    populated_db_path,
    run,
    stored,
):

    with closing(
        get_connection(populated_db_path)
    ) as conn:

        with conn:

            insert_reconciliation_run(conn, run)

            insert_reconciliation_result(
                conn,
                stored,
            )

            update_reconciliation_run(
                conn,
                complete_run(run),
            )

        with pytest.raises(
            ValueError,
            match="finished run",
        ):

            with conn:

                conn.execute("BEGIN IMMEDIATE")

                insert_reconciliation_result(
                    conn,
                    stored,
                )

def test_result_savepoint_rollback(
    populated_db_path,
    run,
    stored,
    monkeypatch,
):

    def failing_insert(*args, **kwargs):

        raise RuntimeError(
            "Simulated exception insertion failure"
        )

    monkeypatch.setattr(
        "app.database.reconciliation_repository._insert_exceptions",
        failing_insert,
    )

    with closing(
        get_connection(populated_db_path)
    ) as conn:

        with conn:

            insert_reconciliation_run(conn, run)

            with pytest.raises(
                RuntimeError,
                match="Simulated exception insertion failure",
            ):

                insert_reconciliation_result(
                    conn,
                    stored,
                )

        assert get_reconciliation_run(
            conn,
            run.run_id,
        ) is not None

        for table in [
            "reconciliation_results",
            "reconciliation_matched_items",
            "reconciliation_exceptions",
        ]:

            count = conn.execute(
                f"""
                SELECT COUNT(*)
                FROM {table}
                WHERE result_id = ?
                """,
                (stored.result_id,),
            ).fetchone()[0]

            assert count == 0


def test_outer_transaction_rollback(
    populated_db_path,
    run,
    stored,
):

    with closing(
        get_connection(populated_db_path)
    ) as conn:

        with pytest.raises(RuntimeError):

            with conn:

                insert_reconciliation_run(conn, run)

                insert_reconciliation_result(
                    conn,
                    stored,
                )

                raise RuntimeError(
                    "Simulated transaction failure"
                )

        assert get_reconciliation_run(
            conn,
            run.run_id,
        ) is None

        assert get_reconciliation_result(
            conn,
            stored.result_id,
        ) is None

        for table in [
            "reconciliation_matched_items",
            "reconciliation_exceptions",
        ]:

            count = conn.execute(
                f"""
                SELECT COUNT(*)
                FROM {table}
                WHERE result_id = ?
                """,
                (stored.result_id,),
            ).fetchone()[0]

            assert count == 0

def test_invoice_history(
    service,
    invoice_id,
):

    first = service.reconcile_and_persist(
        invoice_id
    )

    second = service.reconcile_and_persist(
        invoice_id
    )

    assert service.get_latest_result(
        invoice_id
    ) == second

    assert service.get_invoice_history(
        invoice_id
    ) == [second, first]


def test_history_pagination(
    service,
    invoice_id,
):

    first = service.reconcile_and_persist(
        invoice_id
    )

    second = service.reconcile_and_persist(
        invoice_id
    )

    assert service.get_invoice_history(
        invoice_id,
        limit=1,
        offset=0,
    ) == [second]

    assert service.get_invoice_history(
        invoice_id,
        limit=1,
        offset=1,
    ) == [first]


@pytest.mark.parametrize(
    "limit, offset",
    [
        (0, 0),
        (501, 0),
        (10, -1),
    ],
)
def test_invalid_pagination(
    db_path,
    limit,
    offset,
):

    with closing(get_connection(db_path)) as conn:

        with pytest.raises(ValueError):

            list_reconciliation_runs(
                conn,
                limit=limit,
                offset=offset,
            )

        with pytest.raises(ValueError):

            get_invoice_reconciliation_history(
                conn,
                "INV-TEST",
                limit=limit,
                offset=offset,
            )


def test_missing_records(db_path):

    with closing(get_connection(db_path)) as conn:

        assert get_reconciliation_run(
            conn,
            "UNKNOWN",
        ) is None

        assert get_reconciliation_result(
            conn,
            "UNKNOWN",
        ) is None

        assert get_latest_reconciliation_result(
            conn,
            "UNKNOWN",
        ) is None

        assert get_invoice_reconciliation_history(
            conn,
            "UNKNOWN",
        ) == []

        assert get_run_reconciliation_results(
            conn,
            "UNKNOWN",
        ) == []

        assert list_reconciliation_runs(conn) == []


def test_running_result_excluded_from_latest(
    populated_db_path,
    run,
    stored,
):

    with closing(
        get_connection(populated_db_path)
    ) as conn:

        with conn:

            insert_reconciliation_run(conn, run)

            insert_reconciliation_result(
                conn,
                stored,
            )

        assert get_latest_reconciliation_result(
            conn,
            stored.result.invoice_id,
        ) is None

        assert get_invoice_reconciliation_history(
            conn,
            stored.result.invoice_id,
        ) == []

        assert get_reconciliation_result(
            conn,
            stored.result_id,
        ) == stored

def test_unknown_financial_impact_preserved(
    service,
):

    results = service.reconcile_all()

    unknown = next(
        result
        for result in results
        if result.total_disputed_amount_cents is None
    )

    stored = service.reconcile_and_persist(
        unknown.invoice_id
    )

    retrieved = service.get_result(
        stored.result_id
    )

    assert stored.result.total_disputed_amount_cents is None

    assert retrieved.result.total_disputed_amount_cents is None

    assert retrieved == stored

def test_failed_single_execution(service):

    with pytest.raises(
        ValueError,
        match="Invoice not found",
    ):

        service.reconcile_and_persist(
            "NONEXISTENT-INVOICE"
        )

    runs = service.list_runs()

    assert len(runs) == 1

    run = runs[0]

    assert run.status.value == "FAILED"

    assert run.total_invoices == 1

    assert run.successful_invoices == 0

    assert run.failed_invoices == 1

    assert "NONEXISTENT-INVOICE" in run.error_message

    assert service.get_run_results(
        run.run_id
    ) == []

def test_partial_batch_execution(
    service,
    populated_db_path,
    monkeypatch,
):

    from app.reconciliation.engine import (
        reconcile_invoice as real_reconcile_invoice,
    )

    with closing(
        get_connection(populated_db_path)
    ) as conn:

        invoice_ids = get_all_invoice_ids(conn)[:3]

    failed_invoice = invoice_ids[1]

    monkeypatch.setattr(
        "app.services.reconciliation_service.get_all_invoice_ids",
        lambda conn: invoice_ids,
    )

    def simulated_reconciliation(
        conn,
        invoice_id,
        **kwargs,
    ):

        if invoice_id == failed_invoice:

            raise RuntimeError(
                "Simulated invoice failure"
            )

        return real_reconcile_invoice(
            conn=conn,
            invoice_id=invoice_id,
            **kwargs,
        )

    monkeypatch.setattr(
        "app.services.reconciliation_service.reconcile_invoice",
        simulated_reconciliation,
    )

    run = service.reconcile_all_and_persist()

    assert run.status.value == "PARTIAL"

    assert run.total_invoices == 3

    assert run.successful_invoices == 2

    assert run.failed_invoices == 1

    assert failed_invoice in run.error_message

    results = service.get_run_results(
        run.run_id
    )

    assert len(results) == 2

    persisted_ids = {
        stored.result.invoice_id
        for stored in results
    }

    assert persisted_ids == {
        invoice_ids[0],
        invoice_ids[2],
    }

    assert service.get_latest_result(
        failed_invoice
    ) is None

def test_complete_batch_failure(
    service,
    populated_db_path,
    monkeypatch,
):

    with closing(
        get_connection(populated_db_path)
    ) as conn:

        invoice_ids = get_all_invoice_ids(conn)[:3]

    monkeypatch.setattr(
        "app.services.reconciliation_service.get_all_invoice_ids",
        lambda conn: invoice_ids,
    )

    def failing_reconciliation(*args, **kwargs):

        raise RuntimeError(
            "Simulated engine failure"
        )

    monkeypatch.setattr(
        "app.services.reconciliation_service.reconcile_invoice",
        failing_reconciliation,
    )

    run = service.reconcile_all_and_persist()

    assert run.status.value == "FAILED"

    assert run.total_invoices == 3

    assert run.successful_invoices == 0

    assert run.failed_invoices == 3

    assert service.get_run_results(
        run.run_id
    ) == []

def test_empty_batch_execution(db_path):

    service = ReconciliationService(
        db_path=db_path
    )

    run = service.reconcile_all_and_persist()

    assert run.status.value == "COMPLETED"

    assert run.total_invoices == 0

    assert run.successful_invoices == 0

    assert run.failed_invoices == 0

    assert service.get_run_results(
        run.run_id
    ) == []

def test_single_execution_persistence_failure(
    service,
    invoice_id,
    monkeypatch,
):

    def failing_insert(*args, **kwargs):

        raise sqlite3.IntegrityError(
            "Simulated persistence failure"
        )

    monkeypatch.setattr(
        "app.database.reconciliation_repository._insert_exceptions",
        failing_insert,
    )

    with pytest.raises(
        sqlite3.IntegrityError,
        match="Simulated persistence failure",
    ):

        service.reconcile_and_persist(
            invoice_id
        )

    runs = service.list_runs()

    assert len(runs) == 1

    run = runs[0]

    assert run.status.value == "FAILED"

    assert run.successful_invoices == 0

    assert run.failed_invoices == 1

    assert service.get_run_results(
        run.run_id
    ) == []

    assert service.get_latest_result(
        invoice_id
    ) is None