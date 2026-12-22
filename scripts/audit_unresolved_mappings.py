import json

from collections import Counter
from pathlib import Path

from app.database.connection import get_connection

from app.reconciliation.engine import (
    reconcile_all_invoices,
)

from app.schemas.reconciliation import (
    MatchingStatus,
)

from scripts.evaluate_reconciliation import (
    load_ground_truth,
    evaluate_product_matching,
)

from app.matching.config import (
    load_production_matching_config,
)

OUTPUT_PATH = Path(
    "data/results/matching/unresolved_mapping_audit.json"
)

def build_label_index(labels):

    index = {}

    for label in labels:

        for mapping in label["product_mappings"]:

            key = (
                mapping["invoice_id"],
                mapping["invoice_item_id"],
            )

            index[key] = {
                "po_id": label["po_id"],
                "discrepancy_type": label.get(
                    "discrepancy_type"
                ),
                "canonical_product_id": mapping[
                    "canonical_product_id"
                ],
            }

    return index


def build_prediction_index(results):

    index = {}

    for result in results:

        for item in result.matched_items:

            key = (
                result.invoice_id,
                item.invoice_item_id,
            )

            index[key] = {
                "result": result,
                "item": item,
            }

    return index

def audit_incorrect_mappings(
    labels,
    results,
    evaluation,
):

    label_index = build_label_index(labels)

    prediction_index = build_prediction_index(
        results
    )

    records = []

    for incorrect in evaluation["incorrect"]:

        key = (
            incorrect["invoice_id"],
            incorrect["invoice_item_id"],
        )

        label = label_index[key]

        prediction = prediction_index.get(key)

        record = {
            **incorrect,
            **label,
            "matching_status": None,
            "matching_method": None,
            "matching_reason": None,
            "original_product_id": None,
            "exception_types": [],
            "intentional_rejection": False,
        }

        if prediction is None:

            records.append(record)

            continue

        item = prediction["item"]

        result = prediction["result"]

        exception_types = [
            exception.exception_type.value
            for exception in result.exceptions
            if exception.invoice_item_id
            == item.invoice_item_id
        ]

        record.update({
            "matching_status": item.matching_status.value,
            "matching_method": item.matching_method,
            "matching_reason": item.matching_reason,
            "original_product_id": item.original_product_id,
            "exception_types": exception_types,
        })

        discrepancy_type = str(
            label["discrepancy_type"] or ""
        ).upper()

        record["intentional_rejection"] = (
            discrepancy_type == "UNMATCHED_PRODUCT"
            and item.matching_status == MatchingStatus.UNMATCHED
            and incorrect["predicted"] is None
            and "UNMATCHED_PRODUCT" in exception_types
            and item.original_product_id is not None
        )

        records.append(record)

    return records

def summarize_audit(
    evaluation,
    records,
):

    intentional = [
        record
        for record in records
        if record["intentional_rejection"]
    ]

    unexplained = [
        record
        for record in records
        if not record["intentional_rejection"]
    ]

    return {
        "total_labelled_items": evaluation["total"],
        "correct_product_mappings": evaluation["correct"],
        "product_mapping_accuracy": evaluation["accuracy"],
        "incorrect_mappings": len(records),
        "intentional_rejections": len(intentional),
        "unexplained_mappings": len(unexplained),
        "missing_prediction_records": evaluation["missing"],
        "unlabelled_prediction_items": evaluation[
            "unlabelled_items"
        ],
        "discrepancy_distribution": dict(
            Counter(
                str(record["discrepancy_type"])
                for record in records
            )
        ),
        "matching_status_distribution": dict(
            Counter(
                str(record["matching_status"])
                for record in records
            )
        ),
        "matching_reason_distribution": dict(
            Counter(
                str(record["matching_reason"])
                for record in records
            )
        ),
    }

def print_audit(summary, records):

    print("\nUNRESOLVED PRODUCT MAPPING AUDIT")

    print("=" * 75)

    for key, value in summary.items():

        if key == "product_mapping_accuracy":

            value = f"{value:.2%}"

        print(
            f"{key.replace('_', ' ').title()}: {value}"
        )

    print("\nSAMPLE REJECTED MAPPINGS")

    print("-" * 75)

    for record in records[:5]:

        print(json.dumps(
            record,
            indent=4,
        ))

    unexplained = [
        record
        for record in records
        if not record["intentional_rejection"]
    ]

    if unexplained:

        print("\nUNEXPLAINED MAPPINGS")

        for record in unexplained:

            print(json.dumps(
                record,
                indent=4,
            ))


def save_audit(summary, records):

    OUTPUT_PATH.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    report = {
        "summary": summary,
        "records": records,
    }

    OUTPUT_PATH.write_text(
        json.dumps(
            report,
            indent=4,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    print(f"\nAudit saved to: {OUTPUT_PATH}")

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

    evaluation = evaluate_product_matching(
        labels,
        results,
    )

    records = audit_incorrect_mappings(
        labels,
        results,
        evaluation,
    )

    summary = summarize_audit(
        evaluation,
        records,
    )

    summary["matching_configuration"] = (
        matching_config.model_dump(mode="json")
    )

    print_audit(summary, records)

    save_audit(summary, records)


if __name__ == "__main__":

    main()