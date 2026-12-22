import sqlite3

from unittest.mock import Mock

import pytest

from app.database.connection import (
    initialize_database,
)

from app.services.reconciliation_service import (
    ReconciliationService,
)

from app.schemas.reconciliation import (
    ReconciliationResult,
    ReconciliationStatus,
)

from app.matching.config import (
    PRODUCTION_CONFIG_PATH,
    load_matching_config,
)


@pytest.fixture
def db_path(tmp_path):

    path = tmp_path / "test_reconciliation.db"

    initialize_database(path)

    return path


@pytest.fixture
def service(db_path):

    return ReconciliationService(
        db_path=db_path
    )


@pytest.fixture
def reconciliation_result():

    return ReconciliationResult(
        invoice_id="INV-TEST",
        po_id="PO-TEST",
        supplier_id="SUP-TEST",
        status=ReconciliationStatus.MATCHED,
        invoice_total_cents=10000,
        total_disputed_amount_cents=0,
    )


def test_default_matching_configuration(
    service,
):

    assert (
        service.matching_config.strategy.value
        == "FUZZY"
    )

    assert (
        service.matching_config.fuzzy_match_threshold
        == 0.75
    )

    assert (
        service.matching_config.fuzzy_review_threshold
        == 0.65
    )


def test_custom_configuration(db_path):

    config = load_matching_config(
        PRODUCTION_CONFIG_PATH
    )

    model = Mock()

    service = ReconciliationService(
        db_path=db_path,
        matching_config=config,
        model=model,
    )

    assert service.matching_config is config
    assert service.model is model
    assert service.db_path == db_path


def test_reconcile_single_invoice(
    service,
    reconciliation_result,
    monkeypatch,
):

    engine_mock = Mock(
        return_value=reconciliation_result
    )

    monkeypatch.setattr(
        "app.services.reconciliation_service.reconcile_invoice",
        engine_mock,
    )

    result = service.reconcile(
        "INV-TEST"
    )

    assert result == reconciliation_result

    engine_mock.assert_called_once()

    kwargs = engine_mock.call_args.kwargs

    assert kwargs["invoice_id"] == "INV-TEST"

    assert (
        kwargs["matching_config"]
        is service.matching_config
    )

    assert kwargs["model"] is service.model


def test_reconcile_all_invoices(
    service,
    reconciliation_result,
    monkeypatch,
):

    engine_mock = Mock(
        return_value=[reconciliation_result]
    )

    monkeypatch.setattr(
        "app.services.reconciliation_service.reconcile_all_invoices",
        engine_mock,
    )

    results = service.reconcile_all()

    assert len(results) == 1

    assert results[0] == reconciliation_result

    engine_mock.assert_called_once()

    kwargs = engine_mock.call_args.kwargs

    assert (
        kwargs["matching_config"]
        is service.matching_config
    )


def test_missing_invoice(service):

    with pytest.raises(
        ValueError,
        match="Invoice not found",
    ):

        service.reconcile(
            "NONEXISTENT-INVOICE"
        )


def test_connection_closed_after_success(
    service,
    reconciliation_result,
    monkeypatch,
):

    engine_mock = Mock(
        return_value=reconciliation_result
    )

    monkeypatch.setattr(
        "app.services.reconciliation_service.reconcile_invoice",
        engine_mock,
    )

    service.reconcile("INV-TEST")

    conn = engine_mock.call_args.kwargs["conn"]

    with pytest.raises(sqlite3.ProgrammingError):

        conn.execute("SELECT 1")


def test_connection_closed_after_failure(
    service,
    monkeypatch,
):

    engine_mock = Mock(
        side_effect=RuntimeError(
            "Simulated engine failure"
        )
    )

    monkeypatch.setattr(
        "app.services.reconciliation_service.reconcile_invoice",
        engine_mock,
    )

    with pytest.raises(
        RuntimeError,
        match="Simulated engine failure",
    ):

        service.reconcile("INV-TEST")

    conn = engine_mock.call_args.kwargs["conn"]

    with pytest.raises(sqlite3.ProgrammingError):

        conn.execute("SELECT 1")