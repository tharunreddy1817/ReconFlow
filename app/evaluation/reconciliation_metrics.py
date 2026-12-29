
import math

from collections import Counter
from statistics import mean, median

from app.schemas.reconciliation import (
    MatchingStatus,
    ReconciliationStatus,
    ReconciliationResult,
)

from app.matching.normalizer import normalize_product_id


def safe_divide(
    numerator: int | float,
    denominator: int | float,
) -> float:

    return numerator / denominator if denominator else 0.0


def calculate_mapping_safety_metrics(
    labels: list[dict],
    results: list[ReconciliationResult],
    authorized_products_by_po: dict[str, set[str]],
) -> dict:

    expected_items = {}

    for label in labels:

        po_id = label["po_id"]

        if po_id not in authorized_products_by_po:
            raise ValueError(
                f"Missing authorized catalog: {po_id}"
            )

        authorized_products = {
            normalize_product_id(product_id)
            for product_id in authorized_products_by_po[po_id]
        }

        for mapping in label["product_mappings"]:

            key = (
                mapping["invoice_id"],
                mapping["invoice_item_id"],
            )

            if key in expected_items:
                raise ValueError(
                    f"Duplicate mapping label: {key}"
                )

            canonical_id = normalize_product_id(
                mapping["canonical_product_id"]
            )

            if canonical_id is None:
                raise ValueError(
                    f"Missing canonical product: {key}"
                )

            expected_items[key] = {
                "po_id": po_id,
                "canonical_product_id": canonical_id,
                "authorized": (
                    canonical_id in authorized_products
                ),
            }

    if not expected_items:
        raise ValueError("No product mapping labels.")

    predicted_items = {}

    for result in results:

        for item in result.matched_items:

            key = (
                result.invoice_id,
                item.invoice_item_id,
            )

            if key in predicted_items:
                raise ValueError(
                    f"Duplicate prediction: {key}"
                )

            predicted_items[key] = (result, item)

    unexpected_items = (
        set(predicted_items) - set(expected_items)
    )

    if unexpected_items:
        raise ValueError(
            f"Unexpected prediction items: {unexpected_items}"
        )

    counts = Counter()
    failure_records = []

    for key, expected in expected_items.items():

        authorized = expected["authorized"]

        counts["authorized_items" if authorized
               else "unauthorized_items"] += 1

        prediction = predicted_items.get(key)

        record = {
            "invoice_id": key[0],
            "invoice_item_id": key[1],
            **expected,
        }

        if prediction is None:

            counts["missing_predictions"] += 1

            failure_records.append({
                **record,
                "outcome": "MISSING_PREDICTION",
            })

            continue

        result, item = prediction

        if result.po_id != expected["po_id"]:
            raise ValueError(
                f"Prediction PO mismatch: {key}"
            )

        accepted = (
            item.matching_status == MatchingStatus.MATCHED
        )

        predicted_id = (
            normalize_product_id(item.product_id)
            if accepted
            else None
        )

        canonical_correct = (
            accepted
            and predicted_id == expected["canonical_product_id"]
        )

        if canonical_correct:
            counts["canonical_correct"] += 1

        if accepted:
            counts["automatic_matches"] += 1

        if authorized:

            if canonical_correct:

                counts["authorized_correct"] += 1
                outcome = "CORRECT_AUTHORIZED_MATCH"

            elif accepted:

                counts["wrong_product_acceptances"] += 1
                outcome = "WRONG_PRODUCT_ACCEPTANCE"

            elif item.matching_status == MatchingStatus.AMBIGUOUS:

                counts["authorized_reviews"] += 1
                outcome = "AUTHORIZED_REVIEW"

            else:

                counts["authorized_rejections"] += 1
                outcome = "AUTHORIZED_REJECTION"

        else:

            if accepted:

                counts["unauthorized_acceptances"] += 1
                outcome = "UNAUTHORIZED_ACCEPTANCE"

            elif item.matching_status == MatchingStatus.UNMATCHED:

                counts["unauthorized_rejections"] += 1
                outcome = "CORRECT_UNAUTHORIZED_REJECTION"

            else:

                counts["unauthorized_reviews"] += 1
                outcome = "UNAUTHORIZED_REVIEW"

        if outcome not in (
            "CORRECT_AUTHORIZED_MATCH",
            "CORRECT_UNAUTHORIZED_REJECTION",
        ):

            failure_records.append({
                **record,
                "outcome": outcome,
                "predicted_product_id": predicted_id,
                "matching_status": item.matching_status.value,
                "matching_method": item.matching_method,
                "matching_reason": item.matching_reason,
                "matching_confidence": item.matching_confidence,
            })

    total = len(expected_items)

    unsafe_acceptances = (
        counts["wrong_product_acceptances"]
        + counts["unauthorized_acceptances"]
    )

    correct_safe_decisions = (
        counts["authorized_correct"]
        + counts["unauthorized_rejections"]
    )

    return {
        "total_labelled_items": total,
        "authorized_items": counts["authorized_items"],
        "unauthorized_items": counts["unauthorized_items"],
        "canonical_correct": counts["canonical_correct"],
        "authorized_correct": counts["authorized_correct"],
        "automatic_matches": counts["automatic_matches"],
        "authorized_reviews": counts["authorized_reviews"],
        "authorized_rejections": counts["authorized_rejections"],
        "unauthorized_reviews": counts["unauthorized_reviews"],
        "unauthorized_rejections": counts["unauthorized_rejections"],
        "wrong_product_acceptances": (
            counts["wrong_product_acceptances"]
        ),
        "unauthorized_acceptances": (
            counts["unauthorized_acceptances"]
        ),
        "missing_predictions": counts["missing_predictions"],
        "unsafe_acceptances": unsafe_acceptances,
        "correct_safe_decisions": correct_safe_decisions,

        "canonical_mapping_accuracy": safe_divide(
            counts["canonical_correct"], total
        ),

        "authorized_mapping_accuracy": safe_divide(
            counts["authorized_correct"],
            counts["authorized_items"],
        ),

        "unauthorized_rejection_rate": safe_divide(
            counts["unauthorized_rejections"],
            counts["unauthorized_items"],
        ),

        "unsafe_acceptance_rate": safe_divide(
            unsafe_acceptances, total
        ),

        "accepted_match_error_rate": safe_divide(
            unsafe_acceptances,
            counts["automatic_matches"],
        ),

        "safe_decision_accuracy": safe_divide(
            correct_safe_decisions, total
        ),

        "failure_records": failure_records,
    }


def calculate_operational_metrics(
    labels: list[dict],
    results: list[ReconciliationResult],
) -> dict:

    if not labels or not results:
        raise ValueError(
            "Labels and results must not be empty."
        )

    grouped = {}
    seen_invoice_ids = set()

    for result in results:

        if result.invoice_id in seen_invoice_ids:
            raise ValueError(
                f"Duplicate invoice result: {result.invoice_id}"
            )

        seen_invoice_ids.add(result.invoice_id)

        grouped.setdefault(
            result.po_id, []
        ).append(result)

    expected_po_ids = {
        label["po_id"] for label in labels
    }

    if len(expected_po_ids) != len(labels):
        raise ValueError("Duplicate scenario labels.")

    if expected_po_ids != set(grouped):
        raise ValueError("Scenario coverage mismatch.")

    status_counts = Counter(
        result.status.value
        for result in results
    )

    valid_scenarios = 0
    discrepancy_scenarios = 0

    false_clearances = []
    false_holds = []
    false_exceptions = []

    for label in labels:

        po_id = label["po_id"]
        po_results = grouped[po_id]

        if {
            result.invoice_id for result in po_results
        } != set(label["invoice_ids"]):

            raise ValueError(
                f"Invoice coverage mismatch: {po_id}"
            )

        all_matched = all(
            result.status == ReconciliationStatus.MATCHED
            for result in po_results
        )

        if label["is_matched"]:

            valid_scenarios += 1

            if not all_matched:
                false_holds.append(po_id)

            if any(
                result.exceptions
                for result in po_results
            ):
                false_exceptions.append(po_id)

        else:

            discrepancy_scenarios += 1

            if all_matched:
                false_clearances.append(po_id)

    return {
        "total_invoices": len(results),
        "total_scenarios": len(labels),
        "valid_scenarios": valid_scenarios,
        "discrepancy_scenarios": discrepancy_scenarios,

        "matched_invoices": status_counts["MATCHED"],
        "exception_invoices": status_counts["EXCEPTION"],
        "review_required_invoices": (
            status_counts["REVIEW_REQUIRED"]
        ),

        "false_clearances": len(false_clearances),
        "false_holds": len(false_holds),
        "false_exception_scenarios": len(false_exceptions),

        "false_clearance_rate": safe_divide(
            len(false_clearances),
            discrepancy_scenarios,
        ),

        "false_hold_rate": safe_divide(
            len(false_holds),
            valid_scenarios,
        ),

        "false_exception_rate": safe_divide(
            len(false_exceptions),
            valid_scenarios,
        ),

        "false_clearance_po_ids": false_clearances,
        "false_hold_po_ids": false_holds,
        "false_exception_po_ids": false_exceptions,
    }


def calculate_financial_metrics(
    results: list[ReconciliationResult],
) -> dict:

    if not results:
        raise ValueError("No reconciliation results.")

    known = [
        result
        for result in results
        if result.total_disputed_amount_cents is not None
    ]

    unknown = [
        result
        for result in results
        if result.total_disputed_amount_cents is None
    ]

    return {
        "total_invoices": len(results),

        "total_invoice_value_cents": sum(
            result.invoice_total_cents
            for result in results
        ),

        "known_disputed_amount_cents": sum(
            result.total_disputed_amount_cents
            for result in known
            if result.total_disputed_amount_cents is not None
        ),

        "known_impact_invoices": len(known),
        "unknown_impact_invoices": len(unknown),

        "unknown_impact_rate": safe_divide(
            len(unknown), len(results)
        ),

        "unknown_impact_invoice_ids": [
            result.invoice_id
            for result in unknown
        ],

        "positive_dispute_invoices": sum(
            result.total_disputed_amount_cents is not None
            and result.total_disputed_amount_cents > 0
            for result in known
        ),
    }


def calculate_reconciliation_latency(
    latencies_ms: list[float],
) -> dict:

    if not latencies_ms:
        raise ValueError("No latency measurements.")

    if any(
        not math.isfinite(value) or value < 0
        for value in latencies_ms
    ):
        raise ValueError("Invalid latency measurement.")

    ordered = sorted(latencies_ms)

    p95_index = math.ceil(
        0.95 * len(ordered)
    ) - 1

    total_ms = sum(ordered)

    return {
        "samples": len(ordered),
        "mean_latency_ms": mean(ordered),
        "median_latency_ms": median(ordered),
        "p95_latency_ms": ordered[p95_index],
        "min_latency_ms": ordered[0],
        "max_latency_ms": ordered[-1],
        "total_latency_ms": total_ms,

        "invoices_per_second": safe_divide(
            len(ordered) * 1000,
            total_ms,
        ),
    }
