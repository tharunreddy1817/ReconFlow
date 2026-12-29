
from typing import Optional

import pytest

from app.evaluation.reconciliation_metrics import (
    calculate_mapping_safety_metrics,
    calculate_operational_metrics,
    calculate_financial_metrics,
    calculate_reconciliation_latency,
    safe_divide,
)

from app.schemas.reconciliation import (
    ReconciliationResult,
    ReconciliationStatus,
    ReconciliationException,
    MatchedLineItem,
    MatchingStatus,
    ExceptionType,
)


def make_label(
    canonical_id="PRD-001",
    is_matched=True,
):
    return {
        "po_id": "PO-001",
        "invoice_ids": ["INV-001"],
        "is_matched": is_matched,
        "product_mappings": [
            {
                "invoice_id": "INV-001",
                "invoice_item_id": "ITEM-001",
                "canonical_product_id": canonical_id,
            }
        ],
    }


def make_item(
    product_id: Optional[str] = "PRD-001",
    status=MatchingStatus.MATCHED,
):
    return MatchedLineItem(
        invoice_item_id="ITEM-001",
        product_id=product_id,
        matching_status=status,
        quantity_billed=2,
        invoice_unit_price_cents=500,
    )


def make_result(
    items=None,
    status=ReconciliationStatus.MATCHED,
    disputed_amount: Optional[int] = 0,
    exceptions=None,
):
    return ReconciliationResult(
        invoice_id="INV-001",
        po_id="PO-001",
        supplier_id="SUP-001",
        status=status,
        matched_items=items if items is not None else [],
        exceptions=exceptions if exceptions is not None else [],
        invoice_total_cents=1000,
        total_disputed_amount_cents=disputed_amount,
    )


@pytest.fixture
def catalog():
    return {
        "PO-001": {"PRD-001", "PRD-002"}
    }


@pytest.mark.parametrize(
    "numerator,denominator,expected",
    [
        (5, 10, 0.5),
        (0, 10, 0.0),
        (5, 0, 0.0),
    ],
)
def test_safe_divide(numerator, denominator, expected):
    assert safe_divide(numerator, denominator) == expected


# Mapping safety tests

def test_correct_authorized_mapping(catalog):

    metrics = calculate_mapping_safety_metrics(
        [make_label()],
        [make_result(items=[make_item()])],
        catalog,
    )

    assert metrics["authorized_correct"] == 1
    assert metrics["canonical_mapping_accuracy"] == 1.0
    assert metrics["authorized_mapping_accuracy"] == 1.0
    assert metrics["safe_decision_accuracy"] == 1.0
    assert metrics["unsafe_acceptances"] == 0
    assert metrics["failure_records"] == []


def test_correct_unauthorized_rejection(catalog):

    metrics = calculate_mapping_safety_metrics(
        [make_label("PRD-999", False)],
        [
            make_result(
                items=[
                    make_item(
                        None,
                        MatchingStatus.UNMATCHED,
                    )
                ]
            )
        ],
        catalog,
    )

    assert metrics["unauthorized_items"] == 1
    assert metrics["unauthorized_rejections"] == 1
    assert metrics["unauthorized_rejection_rate"] == 1.0
    assert metrics["canonical_mapping_accuracy"] == 0.0
    assert metrics["safe_decision_accuracy"] == 1.0
    assert metrics["unsafe_acceptances"] == 0


def test_wrong_product_acceptance(catalog):

    metrics = calculate_mapping_safety_metrics(
        [make_label()],
        [make_result(items=[make_item("PRD-002")])],
        catalog,
    )

    assert metrics["wrong_product_acceptances"] == 1
    assert metrics["unsafe_acceptances"] == 1
    assert metrics["accepted_match_error_rate"] == 1.0
    assert metrics["safe_decision_accuracy"] == 0.0


def test_unauthorized_acceptance(catalog):

    metrics = calculate_mapping_safety_metrics(
        [make_label("PRD-999", False)],
        [make_result(items=[make_item("PRD-001")])],
        catalog,
    )

    assert metrics["unauthorized_acceptances"] == 1
    assert metrics["unsafe_acceptances"] == 1
    assert metrics["unauthorized_rejection_rate"] == 0.0


def test_unauthorized_canonical_match_is_unsafe(catalog):

    metrics = calculate_mapping_safety_metrics(
        [make_label("PRD-999", False)],
        [make_result(items=[make_item("PRD-999")])],
        catalog,
    )

    assert metrics["canonical_mapping_accuracy"] == 1.0
    assert metrics["unsafe_acceptances"] == 1
    assert metrics["safe_decision_accuracy"] == 0.0


@pytest.mark.parametrize(
    "status,expected_key",
    [
        (MatchingStatus.AMBIGUOUS, "authorized_reviews"),
        (MatchingStatus.UNMATCHED, "authorized_rejections"),
    ],
)
def test_unresolved_authorized_mapping(
    catalog,
    status,
    expected_key,
):

    metrics = calculate_mapping_safety_metrics(
        [make_label()],
        [
            make_result(
                items=[make_item(None, status)]
            )
        ],
        catalog,
    )

    assert metrics[expected_key] == 1
    assert metrics["unsafe_acceptances"] == 0
    assert metrics["authorized_mapping_accuracy"] == 0.0


def test_unauthorized_review(catalog):

    metrics = calculate_mapping_safety_metrics(
        [make_label("PRD-999", False)],
        [
            make_result(
                items=[
                    make_item(
                        None,
                        MatchingStatus.AMBIGUOUS,
                    )
                ]
            )
        ],
        catalog,
    )

    assert metrics["unauthorized_reviews"] == 1
    assert metrics["unauthorized_rejections"] == 0
    assert metrics["unsafe_acceptances"] == 0


def test_missing_prediction(catalog):

    metrics = calculate_mapping_safety_metrics(
        [make_label()],
        [make_result()],
        catalog,
    )

    assert metrics["missing_predictions"] == 1
    assert metrics["safe_decision_accuracy"] == 0.0
    assert len(metrics["failure_records"]) == 1


def test_duplicate_mapping_label(catalog):

    with pytest.raises(ValueError, match="Duplicate mapping"):

        calculate_mapping_safety_metrics(
            [make_label(), make_label()],
            [make_result()],
            catalog,
        )


def test_duplicate_prediction(catalog):

    with pytest.raises(ValueError, match="Duplicate prediction"):

        calculate_mapping_safety_metrics(
            [make_label()],
            [
                make_result(
                    items=[make_item(), make_item()]
                )
            ],
            catalog,
        )


def test_unexpected_prediction(catalog):

    item = make_item()
    item.invoice_item_id = "UNKNOWN"

    with pytest.raises(ValueError, match="Unexpected prediction"):

        calculate_mapping_safety_metrics(
            [make_label()],
            [make_result(items=[item])],
            catalog,
        )


def test_missing_catalog():

    with pytest.raises(ValueError, match="Missing authorized catalog"):

        calculate_mapping_safety_metrics(
            [make_label()],
            [make_result()],
            {},
        )


# Operational metrics tests

def test_correct_operational_status():

    metrics = calculate_operational_metrics(
        [make_label()],
        [make_result()],
    )

    assert metrics["matched_invoices"] == 1
    assert metrics["false_clearances"] == 0
    assert metrics["false_holds"] == 0


def test_false_clearance():

    metrics = calculate_operational_metrics(
        [make_label(is_matched=False)],
        [make_result()],
    )

    assert metrics["false_clearances"] == 1
    assert metrics["false_clearance_rate"] == 1.0


def test_false_hold_without_exception():

    metrics = calculate_operational_metrics(
        [make_label()],
        [
            make_result(
                status=ReconciliationStatus.REVIEW_REQUIRED
            )
        ],
    )

    assert metrics["false_holds"] == 1
    assert metrics["false_hold_rate"] == 1.0
    assert metrics["false_exception_scenarios"] == 0


def test_false_exception():

    exception = ReconciliationException(
        exception_type=ExceptionType.PRICE_MISMATCH,
        message="Unexpected price mismatch",
    )

    metrics = calculate_operational_metrics(
        [make_label()],
        [
            make_result(
                status=ReconciliationStatus.EXCEPTION,
                exceptions=[exception],
            )
        ],
    )

    assert metrics["false_holds"] == 1
    assert metrics["false_exception_scenarios"] == 1
    assert metrics["false_exception_rate"] == 1.0


def test_duplicate_invoice_result():

    with pytest.raises(ValueError, match="Duplicate invoice"):

        calculate_operational_metrics(
            [make_label()],
            [make_result(), make_result()],
        )


def test_invoice_coverage_mismatch():

    result = make_result()
    result.invoice_id = "UNKNOWN"

    with pytest.raises(ValueError, match="Invoice coverage"):

        calculate_operational_metrics(
            [make_label()],
            [result],
        )


# Financial metrics tests

def test_financial_metrics():

    known = make_result(disputed_amount=250)
    unknown = make_result(disputed_amount=None)
    unknown.invoice_id = "INV-002"

    metrics = calculate_financial_metrics(
        [known, unknown]
    )

    assert metrics["total_invoice_value_cents"] == 2000
    assert metrics["known_disputed_amount_cents"] == 250
    assert metrics["known_impact_invoices"] == 1
    assert metrics["unknown_impact_invoices"] == 1
    assert metrics["unknown_impact_rate"] == 0.5
    assert metrics["positive_dispute_invoices"] == 1


def test_zero_dispute_is_known():

    metrics = calculate_financial_metrics(
        [make_result(disputed_amount=0)]
    )

    assert metrics["known_impact_invoices"] == 1
    assert metrics["unknown_impact_invoices"] == 0
    assert metrics["known_disputed_amount_cents"] == 0


def test_empty_financial_results():

    with pytest.raises(ValueError):

        calculate_financial_metrics([])


# Latency tests

def test_latency_statistics():

    metrics = calculate_reconciliation_latency(
        [5.0, 2.0, 4.0, 1.0, 3.0]
    )

    assert metrics["samples"] == 5
    assert metrics["mean_latency_ms"] == 3.0
    assert metrics["median_latency_ms"] == 3.0
    assert metrics["p95_latency_ms"] == 5.0
    assert metrics["min_latency_ms"] == 1.0
    assert metrics["max_latency_ms"] == 5.0
    assert metrics["total_latency_ms"] == 15.0
    assert metrics["invoices_per_second"] == pytest.approx(
        333.333333
    )


def test_single_latency_sample():

    metrics = calculate_reconciliation_latency([10.0])

    assert metrics["p95_latency_ms"] == 10.0
    assert metrics["invoices_per_second"] == 100.0


@pytest.mark.parametrize(
    "latencies",
    [
        [],
        [-1.0],
        [float("nan")],
        [float("inf")],
    ],
)
def test_invalid_latency(latencies):

    with pytest.raises(ValueError):

        calculate_reconciliation_latency(latencies)
