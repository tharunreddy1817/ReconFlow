import json

from pathlib import Path
from collections import defaultdict, Counter

from app.database.connection import get_connection

from app.reconciliation.engine import (
    reconcile_all_invoices
)

from app.schemas.reconciliation import (
    MatchingStatus,
    ReconciliationStatus
)

from app.matching.config import (
    load_production_matching_config,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]

GROUND_TRUTH_PATH = (
    PROJECT_ROOT
    / "data"
    / "ground_truth"
    / "reconciliation_labels.json"
)


EXCEPTION_TYPES = [
    "QUANTITY_MISMATCH",
    "PRICE_MISMATCH",
    "MISSING_RECEIPT",
    "DUPLICATE_INVOICE",
    "UNMATCHED_PRODUCT"
]


def load_ground_truth():

    with open(
        GROUND_TRUTH_PATH,
        "r",
        encoding="utf-8"
    ) as file:

        return json.load(file)

def group_results_by_po(results):

    grouped = defaultdict(list)

    for result in results:

        grouped[result.po_id].append(result)

    return grouped


def get_predicted_exceptions(results):

    return {
        exception.exception_type.value
        for result in results
        for exception in result.exceptions
    }


def get_expected_exceptions(label):

    if label["is_matched"]:
        return set()

    exception_type = (
        label["discrepancy_type"].upper()
    )

    if exception_type not in EXCEPTION_TYPES:

        raise ValueError(
            f"Unknown exception type: {exception_type}"
        )

    return {exception_type}

def safe_divide(numerator, denominator):

    if denominator == 0:
        return 0.0

    return numerator / denominator


def calculate_metrics(tp, fp, fn):

    precision = safe_divide(
        tp,
        tp + fp
    )

    recall = safe_divide(
        tp,
        tp + fn
    )

    f1 = safe_divide(
        2 * precision * recall,
        precision + recall
    )

    return {
        "precision": precision,
        "recall": recall,
        "f1": f1
    }

def evaluate_exception_detection(labels, results):

    grouped = group_results_by_po(results)

    statistics = {
        category: Counter()
        for category in EXCEPTION_TYPES
    }

    correct = 0
    incorrect_predictions = []

    expected_po_ids = {
        label["po_id"]
        for label in labels
    }

    if len(expected_po_ids) != len(labels):
        raise ValueError("Repeated ground-truth PO IDs")

    if expected_po_ids != set(grouped):
        raise ValueError(
            "Ground-truth and prediction PO IDs differ"
        )

    for label in labels:

        po_id = label["po_id"]

        po_results = grouped[po_id]

        expected_invoice_ids = set(
            label["invoice_ids"]
        )

        predicted_invoice_ids = {
            result.invoice_id
            for result in po_results
        }

        if expected_invoice_ids != predicted_invoice_ids:

            raise ValueError(
                f"Invoice coverage mismatch: {po_id}"
            )

        expected = get_expected_exceptions(label)

        predicted = get_predicted_exceptions(
            po_results
        )

        if expected == predicted:

            correct += 1

        else:

            incorrect_predictions.append({
                "po_id": po_id,
                "expected": sorted(expected),
                "predicted": sorted(predicted)
            })

        for category in EXCEPTION_TYPES:

            actual_positive = category in expected
            predicted_positive = category in predicted

            if actual_positive and predicted_positive:

                statistics[category]["tp"] += 1

            elif predicted_positive:

                statistics[category]["fp"] += 1

            elif actual_positive:

                statistics[category]["fn"] += 1

            else:

                statistics[category]["tn"] += 1

    return {
        "total": len(labels),
        "correct": correct,

        "accuracy": safe_divide(
            correct, len(labels)
        ),

        "statistics": statistics,

        "incorrect_predictions": incorrect_predictions
    }

def evaluate_reconciliation_status(labels, results):

    grouped = group_results_by_po(results)

    correct = 0
    incorrect = []

    for label in labels:

        po_results = grouped[label["po_id"]]

        expected_matched = label["is_matched"]

        predicted_matched = all(
            result.status == ReconciliationStatus.MATCHED
            for result in po_results
        )

        if expected_matched == predicted_matched:

            correct += 1

        else:

            incorrect.append(label["po_id"])

    return {
        "total": len(labels),
        "correct": correct,

        "accuracy": safe_divide(
            correct, len(labels)
        ),

        "incorrect": incorrect
    }

def evaluate_product_matching(labels, results):

    predicted_items = {}

    for result in results:

        for item in result.matched_items:

            key = (
                result.invoice_id,
                item.invoice_item_id
            )

            predicted_items[key] = item

    total = 0
    correct = 0
    missing = 0
    incorrect = []

    seen = set()

    for label in labels:

        for mapping in label["product_mappings"]:

            key = (
                mapping["invoice_id"],
                mapping["invoice_item_id"]
            )

            if key in seen:
                raise ValueError(
                    f"Repeated product mapping: {key}"
                )

            seen.add(key)

            expected_product = (
                mapping["canonical_product_id"]
            )

            total += 1

            item = predicted_items.get(key)

            if item is None:

                missing += 1

                incorrect.append({
                    "invoice_id": key[0],
                    "invoice_item_id": key[1],
                    "expected": expected_product,
                    "predicted": "MISSING_RESULT"
                })

                continue

            if item.matching_status == MatchingStatus.MATCHED:

                predicted_product = item.product_id

            else:

                predicted_product = None

            if expected_product == predicted_product:

                correct += 1

            else:

                incorrect.append({
                    "invoice_id": key[0],
                    "invoice_item_id": key[1],
                    "expected": expected_product,
                    "predicted": predicted_product
                })

    return {
        "total": total,
        "correct": correct,
        "missing": missing,

        "accuracy": safe_divide(
            correct, total
        ),

        "incorrect": incorrect,

        "unlabelled_items": len(
            set(predicted_items) - seen
        )
    }

def print_exception_report(evaluation):

    print("\nEXCEPTION DETECTION EVALUATION")
    print("=" * 75)

    print("Total scenarios:", evaluation["total"])

    print("Correct scenarios:", evaluation["correct"])

    print(
        "Exact match accuracy:",
        f"{evaluation['accuracy']:.2%}"
    )

    print()

    print(
        f"{'Exception':<23}"
        f"{'TP':>5}"
        f"{'FP':>5}"
        f"{'FN':>5}"
        f"{'Precision':>12}"
        f"{'Recall':>10}"
        f"{'F1':>10}"
    )

    total_tp = 0
    total_fp = 0
    total_fn = 0

    macro_f1 = []

    for category, counts in (
        evaluation["statistics"].items()
    ):

        tp = counts["tp"]
        fp = counts["fp"]
        fn = counts["fn"]

        metrics = calculate_metrics(
            tp, fp, fn
        )

        total_tp += tp
        total_fp += fp
        total_fn += fn

        macro_f1.append(metrics["f1"])

        print(
            f"{category:<23}"
            f"{tp:>5}"
            f"{fp:>5}"
            f"{fn:>5}"
            f"{metrics['precision']:>12.2%}"
            f"{metrics['recall']:>10.2%}"
            f"{metrics['f1']:>10.2%}"
        )

    micro = calculate_metrics(
        total_tp,
        total_fp,
        total_fn
    )

    print("\nMicro Precision:", f"{micro['precision']:.2%}")
    print("Micro Recall:", f"{micro['recall']:.2%}")
    print("Micro F1:", f"{micro['f1']:.2%}")

    print(
        "Macro F1:",
        f"{safe_divide(sum(macro_f1), len(macro_f1)):.2%}"
    )

    print(
        "\nIncorrect scenarios:",
        len(evaluation["incorrect_predictions"])
    )

    for prediction in evaluation["incorrect_predictions"][:10]:

        print(prediction)

def main():

    labels = load_ground_truth()

    matching_config = load_production_matching_config()

    conn = get_connection()

    try:

        results = reconcile_all_invoices(
            conn=conn,
            matching_config=matching_config,
        )

    finally:

        conn.close()

    print("RECONFLOW RECONCILIATION EVALUATION")
    print("=" * 75)

    print("Ground-truth scenarios:", len(labels))
    print("Invoices processed:", len(results))

    print(
        "Matching strategy:",
        matching_config.strategy.value,
    )

    exception_evaluation = (
        evaluate_exception_detection(
            labels, results
        )
    )

    print_exception_report(
        exception_evaluation
    )

    status_evaluation = (
        evaluate_reconciliation_status(
            labels, results
        )
    )

    print("\nRECONCILIATION STATUS EVALUATION")
    print("=" * 75)

    print("Total scenarios:", status_evaluation["total"])

    print("Correct scenarios:", status_evaluation["correct"])

    print(
        "Status accuracy:",
        f"{status_evaluation['accuracy']:.2%}"
    )

    print(
        "Incorrect scenarios:",
        len(status_evaluation["incorrect"])
    )

    product_evaluation = (
        evaluate_product_matching(
            labels, results
        )
    )

    print("\nPRODUCT MATCHING EVALUATION")
    print("=" * 75)

    print(
        "Total labelled items:",
        product_evaluation["total"]
    )

    print(
        "Correct product mappings:",
        product_evaluation["correct"]
    )

    print(
        "Product matching accuracy:",
        f"{product_evaluation['accuracy']:.2%}"
    )

    print(
        "Missing prediction records:",
        product_evaluation["missing"]
    )

    print(
        "Unlabelled prediction items:",
        product_evaluation["unlabelled_items"]
    )

    print(
        "Incorrect mappings:",
        len(product_evaluation["incorrect"])
    )

    for item in product_evaluation["incorrect"][:10]:

        print(item)


if __name__ == "__main__":
    main()

