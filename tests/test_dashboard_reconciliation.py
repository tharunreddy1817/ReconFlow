from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from dashboard.views import reconciliation as recon

from dashboard.exceptions import (
    APIConnectionError,
    APITimeoutError,
    APINotFoundError,
)

@pytest.fixture
def ui(monkeypatch):

    mock = MagicMock()

    mock.session_state = {
        "selected_batch_invoice_ids": [],
        "batch_confirmation": False,
    }

    mock.columns.return_value = [
        nullcontext(),
        nullcontext(),
    ]

    mock.expander.return_value = nullcontext()
    mock.spinner.return_value = nullcontext()

    monkeypatch.setattr(recon, "st", mock)

    return mock


@pytest.fixture
def stored_result():

    return {
        "result_id": "RESULT-001",
        "run_id": "RUN-001",
        "result": {
            "invoice_id": "INV-001",
            "po_id": "PO-001",
            "supplier_id": "SUP-001",
            "status": "MATCHED",
            "invoice_total_cents": 50000,
            "total_disputed_amount_cents": 0,
            "reconciled_at": "2026-12-27T10:00:00Z",
            "exceptions": [],
            "matched_items": [],
            "validation_issues": [],
            "evidence": {},
        },
    }


@pytest.fixture
def batch_run():

    return {
        "run_id": "RUN-001",
        "run_type": "BATCH",
        "status": "COMPLETED",
        "total_invoices": 3,
        "successful_invoices": 3,
        "failed_invoices": 0,
        "started_at": "2026-12-27T10:00:00Z",
        "completed_at": "2026-12-27T10:00:01Z",
        "matching_config": {
            "strategy": "FUZZY",
        },
        "error_message": None,
    }

@pytest.mark.parametrize(
    "amount,expected",
    [
        (0, "$0.00"),
        (10000, "$100.00"),
        (123456, "$1,234.56"),
        (None, "Unknown"),
    ],
)
def test_render_result_financial_metrics(
    ui,
    monkeypatch,
    stored_result,
    amount,
    expected,
):

    metrics = MagicMock()

    monkeypatch.setattr(
        recon,
        "render_metrics",
        metrics,
    )

    result = stored_result["result"]

    result["total_disputed_amount_cents"] = amount

    recon.render_result_metrics(result)

    rendered = metrics.call_args.args[0]

    assert rendered[0].value == "$500.00"
    assert rendered[1].value == expected
    assert rendered[2].value == "0"

    if amount is None:

        ui.warning.assert_called_once()

    else:

        ui.warning.assert_not_called()
    
@pytest.mark.parametrize(
    "value,exception_type,expected",
    [
        (5000, "PRICE_MISMATCH", "$50.00"),
        (0, "PRICE_MISMATCH", "$0.00"),
        (-5000, "PRICE_MISMATCH",
         recon.format_currency(-5000)),
        (12, "QUANTITY_MISMATCH", "12"),
        (0, "QUANTITY_MISMATCH", "0"),
        ("PRD-001", "UNMATCHED_PRODUCT", "PRD-001"),
        (None, "PRICE_MISMATCH", "\u2014"),
    ],
)
def test_exception_value_formatting(
    value,
    exception_type,
    expected,
):

    assert recon.format_exception_value(
        value,
        exception_type,
    ) == expected

def test_render_document_evidence(ui):

    recon.render_document_evidence({
        "po_id": "PO-001",
        "invoice_ids": ["INV-001", "INV-002"],
        "receipt_ids": ["GR-001"],
        "po_item_ids": ["POI-001"],
        "invoice_item_ids": ["II-001"],
        "receipt_item_ids": ["GRI-001"],
    })

    rendered = [
        call.args[0]
        for call in ui.text.call_args_list
    ]

    assert "Purchase order: PO-001" in rendered
    assert "Invoices: INV-001, INV-002" in rendered
    assert "Goods receipts: GR-001" in rendered
    assert "PO line items: POI-001" in rendered
    assert "Invoice line items: II-001" in rendered
    assert "Receipt line items: GRI-001" in rendered

    ui.caption.assert_not_called()


def test_empty_document_evidence(ui):

    recon.render_document_evidence({})

    ui.text.assert_not_called()

    ui.caption.assert_called_once_with(
        "No document evidence available."
    )

def test_no_exceptions_rendering(ui):

    recon.render_exceptions([])

    ui.success.assert_called_once_with(
        "No exceptions detected."
    )


@pytest.mark.parametrize(
    "disputed,financial_difference,action",
    [
        (10000, 10000, "Request corrected invoice"),
        (0, -5000, None),
        (None, None, None),
    ],
)
def test_exception_financial_rendering(
    ui,
    monkeypatch,
    disputed,
    financial_difference,
    action,
):

    monkeypatch.setattr(
        recon,
        "render_metrics",
        MagicMock(),
    )

    evidence_renderer = MagicMock()

    monkeypatch.setattr(
        recon,
        "render_document_evidence",
        evidence_renderer,
    )

    evidence = {
        "po_id": "PO-001",
    }

    exception = {
        "exception_type": "PRICE_MISMATCH",
        "message": "Invoice price differs.",
        "expected_value": 5000,
        "actual_value": 6000,
        "difference": 1000,
        "product_id": "PRD-001",
        "invoice_item_id": "II-001",
        "disputed_amount_cents": disputed,
        "financial_difference_cents": financial_difference,
        "recommended_action": action,
        "evidence": evidence,
    }

    recon.render_exceptions([exception])

    expected_disputed = (
        recon.format_currency(disputed)
        if disputed is not None
        else "Unknown"
    )

    ui.metric.assert_any_call(
        "Disputed amount",
        expected_disputed,
    )

    if financial_difference is not None:

        ui.metric.assert_any_call(
            "Financial difference",
            recon.format_currency(financial_difference),
        )

        assert ui.metric.call_count == 2

    else:

        assert ui.metric.call_count == 1

    if action:

        ui.text.assert_any_call(action)

    evidence_renderer.assert_called_once_with(evidence)

    ui.success.assert_not_called()

def test_empty_matched_items(ui):

    recon.render_matched_items([])

    ui.info.assert_called_once_with(
        "No line item results available."
    )


@pytest.mark.parametrize(
    "has_candidates",
    [True, False],
)
def test_matched_item_rendering(
    ui,
    has_candidates,
):

    candidates = (
        [
            {
                "product_id": "PRD-001",
                "score": 0.98,
            },
        ]
        if has_candidates
        else []
    )

    item = {
        "invoice_item_id": "II-001",
        "product_id": "PRD-001",
        "matching_status": "MATCHED",
        "matching_method": "FUZZY",
        "matching_confidence": 0.98,
        "quantity_ordered": 10,
        "quantity_received": 10,
        "quantity_previously_billed": 2,
        "quantity_billed": 9,
        "supported_quantity": 8,
        "unsupported_quantity": 1,
        "po_unit_price_cents": 5000,
        "invoice_unit_price_cents": 6000,
        "matching_reason": (
            "Fuzzy match accepted"
            if has_candidates
            else None
        ),
        "matching_candidates": candidates,
    }

    recon.render_matched_items([item])

    dataframe = ui.dataframe.call_args_list[0].args[0]

    row = dataframe.iloc[0]

    assert row["Invoice item"] == "II-001"
    assert row["Previously billed"] == 2
    assert row["Supported"] == 8
    assert row["Unsupported"] == 1
    assert row["PO unit price"] == "$50.00"
    assert row["Invoice unit price"] == "$60.00"

    assert ui.dataframe.call_count == (
        2 if has_candidates else 1
    )

    ui.text.assert_any_call(
        "Fuzzy match accepted"
        if has_candidates
        else "No matching explanation available."
    )

def test_result_validation_issues(
    ui,
    monkeypatch,
    stored_result,
):

    for name in (
        "render_status",
        "render_result_metrics",
        "render_exceptions",
        "render_matched_items",
        "render_document_evidence",
        "render_investigation_actions",
    ):

        monkeypatch.setattr(
            recon,
            name,
            MagicMock(),
        )

    stored_result["result"]["status"] = "REVIEW_REQUIRED"

    stored_result["result"]["validation_issues"] = [
        "Supplier mismatch",
        "Currency mismatch",
    ]

    recon.render_reconciliation_result(stored_result)

    ui.warning.assert_any_call("Supplier mismatch")
    ui.warning.assert_any_call("Currency mismatch")

    ui.text.assert_any_call("Invoice ID: INV-001")
    ui.text.assert_any_call("Result ID: RESULT-001")
    ui.text.assert_any_call("Run ID: RUN-001")

    recon.render_status.assert_called_once_with(
        "REVIEW_REQUIRED"
    )

    recon.render_investigation_actions.assert_called_once_with(
        stored_result
    )

@pytest.fixture
def batch_form(
    ui,
    monkeypatch,
    batch_run,
):

    state = SimpleNamespace(
        batch_confirmation=False,
        batch_confirmation_reset_pending=False,
        selected_batch_invoice_ids=["INV-001"],
        last_reconciliation_result=None,
        last_batch_run=None,
    )

    ui.session_state = state

    ui.radio.return_value = "Selected invoices"
    ui.checkbox.return_value = True

    ui.button.side_effect = (
        lambda label, **kwargs:
        kwargs.get("key") == "execute_batch_reconciliation"
    )

    client = MagicMock()

    client.reconcile_batch.return_value = batch_run

    selector = MagicMock(return_value=True)
    renderer = MagicMock()
    error_renderer = MagicMock()

    monkeypatch.setattr(
        recon,
        "render_batch_invoice_selector",
        selector,
    )

    monkeypatch.setattr(
        recon,
        "render_reconciliation_run",
        renderer,
    )

    monkeypatch.setattr(
        recon,
        "render_api_error",
        error_renderer,
    )

    return SimpleNamespace(
        state=state,
        ui=ui,
        client=client,
        selector=selector,
        renderer=renderer,
        error_renderer=error_renderer,
    )

@pytest.mark.parametrize(
    "count,confirmed,loaded,expected_execution",
    [
        (0, True, True, False),
        (1, False, True, False),
        (1, True, False, False),
        (1, True, True, True),
        (500, True, True, True),
        (501, True, True, False),
    ],
)
def test_selected_batch_execution_boundaries(
    batch_form,
    count,
    confirmed,
    loaded,
    expected_execution,
):

    ids = [
        f"INV-{index:04d}"
        for index in range(count)
    ]

    batch_form.state.selected_batch_invoice_ids = ids

    batch_form.ui.checkbox.return_value = confirmed

    batch_form.selector.return_value = loaded

    recon.render_batch_reconciliation(
        batch_form.client
    )

    if expected_execution:

        batch_form.client.reconcile_batch.assert_called_once_with(
            invoice_ids=ids
        )

        assert (
            batch_form.state.batch_confirmation_reset_pending
            is True
        )

    else:

        batch_form.client.reconcile_batch.assert_not_called()
        batch_form.renderer.assert_not_called()

@pytest.mark.parametrize(
    "total,confirmed,expected_execution",
    [
        (0, True, False),
        (330, False, False),
        (330, True, True),
    ],
)
def test_all_invoice_batch_execution(
    batch_form,
    total,
    confirmed,
    expected_execution,
):

    batch_form.ui.radio.return_value = "All invoices"

    batch_form.ui.checkbox.return_value = confirmed

    batch_form.client.list_invoices.return_value = {
        "total": total,
        "items": [],
    }

    recon.render_batch_reconciliation(
        batch_form.client
    )

    batch_form.client.list_invoices.assert_called_once_with(
        limit=1,
        offset=0,
    )

    batch_form.selector.assert_not_called()

    if expected_execution:

        batch_form.client.reconcile_batch.assert_called_once_with(
            invoice_ids=None
        )

    else:

        batch_form.client.reconcile_batch.assert_not_called()


def test_all_invoice_count_failure(batch_form):

    batch_form.ui.radio.return_value = "All invoices"

    batch_form.client.list_invoices.side_effect = (
        APIConnectionError("Unavailable")
    )

    recon.render_batch_reconciliation(
        batch_form.client
    )

    batch_form.error_renderer.assert_called_once()

    batch_form.client.reconcile_batch.assert_not_called()

@pytest.mark.parametrize(
    "error_type",
    [
        APIConnectionError,
        APITimeoutError,
    ],
)
def test_failed_batch_clears_stale_response(
    batch_form,
    batch_run,
    stored_result,
    error_type,
):

    batch_form.state.last_batch_run = batch_run

    batch_form.state.last_reconciliation_result = (
        stored_result
    )

    batch_form.client.reconcile_batch.side_effect = (
        error_type("Batch request failed")
    )

    recon.render_batch_reconciliation(
        batch_form.client
    )

    assert batch_form.state.last_batch_run is None

    assert (
        batch_form.state.last_reconciliation_result
        is None
    )

    assert (
        batch_form.state.batch_confirmation_reset_pending
        is True
    )

    batch_form.renderer.assert_not_called()

    batch_form.error_renderer.assert_called_once()

    assert (
        batch_form.error_renderer.call_args.kwargs["mutation"]
        is True
    )

def test_batch_rerun_does_not_execute_again(
    batch_form,
    batch_run,
):

    recon.render_batch_reconciliation(
        batch_form.client
    )

    assert batch_form.state.last_batch_run == batch_run

    batch_form.ui.button.side_effect = None
    batch_form.ui.button.return_value = False
    batch_form.ui.checkbox.return_value = False

    for _ in range(3):

        recon.render_batch_reconciliation(
            batch_form.client
        )

    batch_form.client.reconcile_batch.assert_called_once()

    assert batch_form.state.batch_confirmation is False

    assert (
        batch_form.state.batch_confirmation_reset_pending
        is False
    )

    assert batch_form.state.last_batch_run == batch_run

@pytest.mark.parametrize(
    "status,total,successful,failed",
    [
        ("COMPLETED", 3, 3, 0),
        ("PARTIAL", 3, 2, 1),
        ("FAILED", 3, 0, 3),
        ("COMPLETED", 0, 0, 0),
        ("RUNNING", 3, 1, 0),
    ],
)
def test_render_batch_run(
    ui,
    monkeypatch,
    batch_run,
    status,
    total,
    successful,
    failed,
):

    metrics = MagicMock()

    monkeypatch.setattr(
        recon,
        "render_metrics",
        metrics,
    )

    monkeypatch.setattr(
        recon,
        "render_status",
        MagicMock(),
    )

    batch_run.update({
        "status": status,
        "total_invoices": total,
        "successful_invoices": successful,
        "failed_invoices": failed,
        "error_message": (
            "Some invoices failed."
            if failed
            else None
        ),
    })

    recon.render_reconciliation_run(batch_run)

    rendered = metrics.call_args.args[0]

    assert rendered[0].value == total
    assert rendered[1].value == successful
    assert rendered[2].value == failed

    if total:

        ui.progress.assert_called_once_with(
            (successful + failed) / total,
            text=f"{successful + failed} of {total} processed",
        )

    else:

        ui.progress.assert_not_called()

    if status == "PARTIAL":

        ui.warning.assert_called_once()

    else:

        ui.warning.assert_not_called()

    if status == "FAILED":

        ui.error.assert_called_once()

    else:

        ui.error.assert_not_called()

    if failed:

        ui.text.assert_any_call(
            "Some invoices failed."
        )

class TestSessionState(dict):

    __test__ = False

    def __getattr__(self, name):

        try:
            return self[name]

        except KeyError as error:
            raise AttributeError(name) from error

    def __setattr__(self, name, value):

        self[name] = value

def test_batch_selection_preserves_other_pages(ui):

    ui.session_state = TestSessionState(
        selected_batch_invoice_ids=[
            "INV-001",
            "INV-002",
            "INV-003",
        ],
        batch_confirmation=True,
        batch_selector_0=["INV-002", "INV-004"],
    )

    recon.update_batch_selection(
        page_ids=[
            "INV-001",
            "INV-002",
            "INV-004",
        ],
        widget_key="batch_selector_0",
    )

    assert ui.session_state.selected_batch_invoice_ids == [
        "INV-002",
        "INV-003",
        "INV-004",
    ]

    assert ui.session_state.batch_confirmation is False


def test_clear_batch_selection(ui):

    ui.session_state = TestSessionState(
        selected_batch_invoice_ids=["INV-001"],
        batch_confirmation=True,
        batch_selector_0=["INV-001"],
        batch_selector_50=["INV-051"],
        unrelated_state="preserve",
    )

    recon.clear_batch_selection()

    assert ui.session_state.selected_batch_invoice_ids == []

    assert ui.session_state.batch_confirmation is False

    assert "batch_selector_0" not in ui.session_state
    assert "batch_selector_50" not in ui.session_state

    assert ui.session_state.unrelated_state == "preserve"

@pytest.fixture
def single_form(
    ui,
    monkeypatch,
    stored_result,
):

    ui.session_state = TestSessionState(
        last_reconciliation_result=None,
    )

    ui.button.return_value = False

    client = MagicMock()

    client.reconcile_invoice.return_value = stored_result
    client.get_reconciliation.return_value = stored_result

    selector = MagicMock(return_value="INV-001")
    renderer = MagicMock()
    history = MagicMock()
    error_renderer = MagicMock()

    for name, mock in (
        ("render_invoice_selector", selector),
        ("render_reconciliation_result", renderer),
        ("render_invoice_history", history),
        ("render_api_error", error_renderer),
    ):

        monkeypatch.setattr(recon, name, mock)

    return SimpleNamespace(
        ui=ui,
        client=client,
        selector=selector,
        renderer=renderer,
        history=history,
        error_renderer=error_renderer,
    )

@pytest.mark.parametrize(
    "execute,retrieve",
    [
        (True, False),
        (False, True),
        (False, False),
    ],
)
def test_single_reconciliation_actions(
    single_form,
    stored_result,
    execute,
    retrieve,
):

    form = single_form

    form.ui.button.side_effect = [
        execute,
        retrieve,
    ]

    recon.render_single_reconciliation(form.client)

    if execute:

        form.client.reconcile_invoice.assert_called_once_with(
            "INV-001"
        )

    else:

        form.client.reconcile_invoice.assert_not_called()

    if retrieve:

        form.client.get_reconciliation.assert_called_once_with(
            "INV-001"
        )

    else:

        form.client.get_reconciliation.assert_not_called()

    if execute or retrieve:

        assert (
            form.ui.session_state.last_reconciliation_result
            == stored_result
        )

        form.renderer.assert_called_once_with(stored_result)

    else:

        form.renderer.assert_not_called()

    form.history.assert_called_once_with(
        form.client,
        "INV-001",
    )

@pytest.mark.parametrize(
    "error_type",
    [
        APIConnectionError,
        APITimeoutError,
        APINotFoundError,
    ],
)
@pytest.mark.parametrize(
    "execute",
    [True, False],
)
def test_single_reconciliation_failure(
    single_form,
    stored_result,
    error_type,
    execute,
):

    form = single_form

    form.ui.session_state.last_reconciliation_result = (
        stored_result
    )

    form.ui.button.side_effect = [
        execute,
        not execute,
    ]

    error = error_type("Request failed")

    if execute:

        form.client.reconcile_invoice.side_effect = error

    else:

        form.client.get_reconciliation.side_effect = error

    recon.render_single_reconciliation(form.client)

    assert (
        form.ui.session_state.last_reconciliation_result
        is None
    )

    form.renderer.assert_not_called()

    if error_type is APINotFoundError and not execute:

        form.ui.info.assert_called_once_with(
            "No reconciliation result "
            "available for this invoice."
        )

        form.error_renderer.assert_not_called()

    else:

        form.error_renderer.assert_called_once_with(
            error,
            mutation=execute,
        )

    form.history.assert_called_once_with(
        form.client,
        "INV-001",
    )

def test_single_reconciliation_without_invoice(single_form):

    form = single_form

    form.selector.return_value = None

    recon.render_single_reconciliation(form.client)

    form.client.reconcile_invoice.assert_not_called()
    form.client.get_reconciliation.assert_not_called()

    form.renderer.assert_not_called()
    form.history.assert_not_called()


def test_single_reconciliation_hides_other_invoice_result(
    single_form,
    stored_result,
):

    form = single_form

    stored_result["result"]["invoice_id"] = "INV-002"

    form.ui.session_state.last_reconciliation_result = (
        stored_result
    )

    recon.render_single_reconciliation(form.client)

    form.renderer.assert_not_called()
    form.client.reconcile_invoice.assert_not_called()

    form.history.assert_called_once_with(
        form.client,
        "INV-001",
    )

@pytest.fixture
def invoice_page():

    return {
        "items": [
            {
                "invoice_id": "INV-001",
                "supplier_id": "SUP-001",
                "total_amount_cents": 50000,
                "reconciliation_status": "MATCHED",
            },
            {
                "invoice_id": "INV-002",
                "supplier_id": "SUP-002",
                "total_amount_cents": 60000,
                "reconciliation_status": None,
            },
        ],
        "total": 2,
        "limit": 50,
        "offset": 0,
    }

@pytest.mark.parametrize(
    "selected,expected_reset",
    [
        ("INV-001", False),
        ("INV-002", True),
        (None, True),
    ],
)
def test_invoice_selection_state(
    ui,
    invoice_page,
    stored_result,
    selected,
    expected_reset,
):

    ui.session_state = TestSessionState(
        invoice_list_offset=0,
        selected_invoice_id="INV-001",
        invoice_history_offset=50,
        last_reconciliation_result=stored_result,
    )

    client = MagicMock()
    client.config.page_size = 50
    client.list_invoices.return_value = invoice_page

    ui.selectbox.return_value = selected

    result = recon.render_invoice_selector(client)

    assert result == selected

    assert ui.session_state.selected_invoice_id == selected

    if expected_reset:

        assert ui.session_state.invoice_history_offset == 0

        assert (
            ui.session_state.last_reconciliation_result
            is None
        )

    else:

        assert ui.session_state.invoice_history_offset == 50

        assert (
            ui.session_state.last_reconciliation_result
            == stored_result
        )

    client.list_invoices.assert_called_once_with(
        limit=50,
        offset=0,
    )

@pytest.mark.parametrize("offset", [0, 100])
def test_empty_invoice_page(ui, offset):

    ui.session_state = TestSessionState(
        invoice_list_offset=offset,
    )

    client = MagicMock()
    client.config.page_size = 50

    client.list_invoices.return_value = {
        "items": [],
        "total": 0,
    }

    assert recon.render_invoice_selector(client) is None

    ui.info.assert_called_once_with(
        "No invoices on this page."
    )

    ui.selectbox.assert_not_called()

    if offset:

        ui.button.assert_called_once_with(
            "Return to first page",
            key="reset_invoice_page",
            on_click=recon.change_invoice_page,
            args=(0,),
        )

    else:

        ui.button.assert_not_called()

@pytest.mark.parametrize(
    "offset,expected",
    [
        (-50, 0),
        (0, 0),
        (50, 50),
    ],
)
def test_change_invoice_page(ui, offset, expected):

    ui.session_state = TestSessionState(
        invoice_list_offset=100,
    )

    recon.change_invoice_page(offset)

    assert ui.session_state.invoice_list_offset == expected

def test_invoice_selector_backend_failure(
    ui,
    monkeypatch,
):

    ui.session_state = TestSessionState(
        invoice_list_offset=0,
    )

    client = MagicMock()
    client.config.page_size = 50

    error = APIConnectionError("Unavailable")

    client.list_invoices.side_effect = error

    renderer = MagicMock()

    monkeypatch.setattr(
        recon,
        "render_api_error",
        renderer,
    )

    assert recon.render_invoice_selector(client) is None

    renderer.assert_called_once_with(error)

    ui.selectbox.assert_not_called()

@pytest.mark.parametrize(
    "selected",
    [
        [],
        ["INV-001", "INV-099"],
    ],
)
def test_batch_invoice_selector(
    ui,
    monkeypatch,
    invoice_page,
    selected,
):

    ui.session_state = TestSessionState(
        batch_invoice_offset=0,
        selected_batch_invoice_ids=selected,
    )

    client = MagicMock()
    client.config.page_size = 50
    client.list_invoices.return_value = invoice_page

    pagination = MagicMock()

    monkeypatch.setattr(
        recon,
        "render_pagination",
        pagination,
    )

    assert recon.render_batch_invoice_selector(client)

    assert ui.session_state.batch_selector_0 == [
        invoice_id
        for invoice_id in selected
        if invoice_id in ("INV-001", "INV-002")
    ]

    assert (
        ui.session_state.selected_batch_invoice_ids
        == selected
    )

    ui.metric.assert_called_once_with(
        "Selected invoices",
        len(selected),
    )

    pagination.assert_called_once_with(
        total=2,
        returned=2,
        limit=50,
        offset=0,
        state_key="batch_invoice_offset",
        key_prefix="batch_invoices",
    )


def test_batch_invoice_selector_failure(
    ui,
    monkeypatch,
):

    ui.session_state = TestSessionState(
        batch_invoice_offset=0,
    )

    client = MagicMock()
    client.config.page_size = 50

    error = APIConnectionError("Unavailable")

    client.list_invoices.side_effect = error

    renderer = MagicMock()

    monkeypatch.setattr(
        recon,
        "render_api_error",
        renderer,
    )

    assert not recon.render_batch_invoice_selector(client)

    renderer.assert_called_once_with(error)

    ui.multiselect.assert_not_called()

@pytest.mark.parametrize(
    "status_filter,expected_status",
    [
        ("All", None),
        ("MATCHED", "MATCHED"),
        ("EXCEPTION", "EXCEPTION"),
        ("REVIEW_REQUIRED", "REVIEW_REQUIRED"),
    ],
)
def test_latest_results_filter(
    ui,
    monkeypatch,
    stored_result,
    status_filter,
    expected_status,
):

    ui.session_state = TestSessionState(
        latest_results_offset=0,
        selected_reconciliation_result_id=None,
    )

    ui.selectbox.side_effect = [
        status_filter,
        "RESULT-001",
    ]

    if expected_status is not None:

        stored_result["result"]["status"] = expected_status

    client = MagicMock()
    client.config.page_size = 50

    client.list_reconciliation_results.return_value = {
        "items": [stored_result],
        "total": 1,
    }

    renderer = MagicMock()

    monkeypatch.setattr(
        recon,
        "render_reconciliation_result",
        renderer,
    )

    monkeypatch.setattr(
        recon,
        "render_pagination",
        MagicMock(),
    )

    recon.render_latest_results(client)

    client.list_reconciliation_results.assert_called_once_with(
        status=expected_status,
        limit=50,
        offset=0,
    )

    dataframe = ui.dataframe.call_args.args[0]

    assert dataframe.iloc[0]["Invoice"] == "INV-001"

    assert dataframe.iloc[0]["Invoice total"] == "$500.00"

    renderer.assert_called_once_with(stored_result)

def test_latest_results_unknown_amount(
    ui,
    monkeypatch,
    stored_result,
):

    ui.session_state = TestSessionState(
        latest_results_offset=0,
        selected_reconciliation_result_id="OLD-RESULT",
    )

    stored_result["result"]["total_disputed_amount_cents"] = None

    ui.selectbox.side_effect = ["All", None]

    client = MagicMock()
    client.config.page_size = 50

    client.list_reconciliation_results.return_value = {
        "items": [stored_result],
        "total": 1,
    }

    monkeypatch.setattr(
        recon,
        "render_pagination",
        MagicMock(),
    )

    recon.render_latest_results(client)

    assert (
        ui.session_state.selected_reconciliation_result_id
        is None
    )

    dataframe = ui.dataframe.call_args.args[0]

    amount = dataframe.iloc[0]["Disputed amount"]

    assert amount == recon.format_currency(None)
    assert amount != "$0.00"


def test_reset_latest_results_pagination(ui):

    ui.session_state = TestSessionState(
        latest_results_offset=100,
        selected_reconciliation_result_id="RESULT-001",
    )

    recon.reset_latest_results_pagination()

    assert ui.session_state.latest_results_offset == 0

    assert (
        ui.session_state.selected_reconciliation_result_id
        is None
    )

@pytest.mark.parametrize(
    "selected_id",
    [None, "RUN-001"],
)
def test_run_history_inspection(
    ui,
    monkeypatch,
    batch_run,
    selected_id,
):

    ui.session_state = TestSessionState(
        reconciliation_run_offset=0,
        selected_reconciliation_run_id="OLD-RUN",
    )

    ui.selectbox.return_value = selected_id

    client = MagicMock()
    client.config.page_size = 50

    client.list_reconciliation_runs.return_value = {
        "items": [batch_run],
        "total": 1,
    }

    renderer = MagicMock()

    monkeypatch.setattr(
        recon,
        "render_reconciliation_run",
        renderer,
    )

    monkeypatch.setattr(
        recon,
        "render_pagination",
        MagicMock(),
    )

    recon.render_run_history(client)

    client.list_reconciliation_runs.assert_called_once_with(
        limit=50,
        offset=0,
    )

    dataframe = ui.dataframe.call_args.args[0]

    row = dataframe.iloc[0]

    assert row["Run ID"] == "RUN-001"
    assert row["Total"] == 3
    assert row["Successful"] == 3
    assert row["Failed"] == 0

    assert (
        ui.session_state.selected_reconciliation_run_id
        is None
    )

    if selected_id:

        renderer.assert_called_once_with(batch_run)

    else:

        renderer.assert_not_called()

def test_invoice_history_rendering(
    ui,
    monkeypatch,
    stored_result,
):

    ui.session_state = TestSessionState(
        invoice_history_offset=50,
    )

    client = MagicMock()
    client.config.page_size = 50

    client.get_reconciliation_history.return_value = {
        "items": [stored_result],
        "total": 51,
    }

    pagination = MagicMock()

    monkeypatch.setattr(
        recon,
        "render_pagination",
        pagination,
    )

    recon.render_invoice_history(
        client,
        "INV-001",
    )

    client.get_reconciliation_history.assert_called_once_with(
        "INV-001",
        limit=50,
        offset=50,
    )

    dataframe = ui.dataframe.call_args.args[0]

    assert dataframe.iloc[0]["Result ID"] == "RESULT-001"

    assert dataframe.iloc[0]["Disputed amount"] == "$0.00"

    pagination.assert_called_once_with(
        total=51,
        returned=1,
        limit=50,
        offset=50,
        state_key="invoice_history_offset",
        key_prefix="invoice_history",
    )

@pytest.mark.parametrize(
    "renderer_name,method_name,message",
    [
        (
            "render_latest_results",
            "list_reconciliation_results",
            "No reconciliation results found.",
        ),
        (
            "render_run_history",
            "list_reconciliation_runs",
            "No reconciliation runs found.",
        ),
        (
            "render_invoice_history",
            "get_reconciliation_history",
            "No reconciliation history available.",
        ),
    ],
)
@pytest.mark.parametrize("backend_failure", [False, True])
def test_history_empty_or_unavailable(
    ui,
    monkeypatch,
    renderer_name,
    method_name,
    message,
    backend_failure,
):

    ui.session_state = TestSessionState(
        latest_results_offset=0,
        reconciliation_run_offset=0,
        invoice_history_offset=0,
    )

    ui.selectbox.return_value = "All"

    client = MagicMock()
    client.config.page_size = 50

    method = getattr(client, method_name)

    method.return_value = {
        "items": [],
        "total": 0,
    }

    error = APIConnectionError("Unavailable")

    if backend_failure:

        method.side_effect = error

    error_renderer = MagicMock()
    pagination = MagicMock()

    monkeypatch.setattr(
        recon,
        "render_api_error",
        error_renderer,
    )

    monkeypatch.setattr(
        recon,
        "render_pagination",
        pagination,
    )

    renderer = getattr(recon, renderer_name)

    if renderer_name == "render_invoice_history":

        renderer(client, "INV-001")

    else:

        renderer(client)

    method.assert_called_once()

    ui.dataframe.assert_not_called()

    if backend_failure:

        error_renderer.assert_called_once_with(error)

        pagination.assert_not_called()

    else:

        ui.info.assert_called_once_with(message)

        pagination.assert_called_once()

@pytest.mark.parametrize(
    "workspace,expected_renderer",
    [
        ("Single invoice", "render_single_reconciliation"),
        ("Batch reconciliation", "render_batch_reconciliation"),
        ("Latest results", "render_latest_results"),
        ("Run history", "render_run_history"),
    ],
)
def test_reconciliation_workspace_routing(
    ui,
    monkeypatch,
    workspace,
    expected_renderer,
):

    ui.radio.return_value = workspace

    client = MagicMock()

    renderers = {}

    for name in (
        "render_single_reconciliation",
        "render_batch_reconciliation",
        "render_latest_results",
        "render_run_history",
    ):

        renderers[name] = MagicMock()

        monkeypatch.setattr(
            recon,
            name,
            renderers[name],
        )

    recon.render(client)

    for name, renderer in renderers.items():

        if name == expected_renderer:

            renderer.assert_called_once_with(client)

        else:

            renderer.assert_not_called()

