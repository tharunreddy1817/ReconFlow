import json

from collections import defaultdict
from contextlib import closing
from time import perf_counter

from scripts.evaluate_reconciliation import (
    load_ground_truth,
)

from scripts.evaluate_reconciliation_ablation import (
    ROOT_DIR,
    STRATEGY_CONFIGS,
    capture_source_metadata,
    open_read_only,
    validate_database,
    build_authorized_catalogs,
    get_all_invoice_ids,
    file_metadata,
    run_experiment,
    write_report,
)

from scripts.generate_reconciliation_challenge import (
    OUTPUT_DIR,
    validate_mutations,
)

from app.matching.normalizer import normalize_product_id


MANIFEST_PATH = OUTPUT_DIR / "manifest.json"

REPORT_PATH = (
    OUTPUT_DIR.parent
    / "day14_reconciliation_challenge.json"
)


def load_manifest() -> dict:

    manifest = json.loads(
        MANIFEST_PATH.read_text(encoding="utf-8")
    )

    if not manifest["complete"]:
        raise ValueError("Incomplete challenge manifest.")

    if not manifest["source_integrity_verified"]:
        raise ValueError("Unverified challenge sources.")

    if manifest["source_files"] != capture_source_metadata():
        raise ValueError(
            "Original sources changed after generation."
        )

    if len(manifest["records"]) != manifest["eligible_items"]:
        raise ValueError("Manifest item count mismatch.")

    return manifest


def verify_artifact(metadata: dict):

    path = ROOT_DIR / metadata["path"]

    if file_metadata(path) != metadata:
        raise ValueError(
            f"Artifact integrity mismatch: {path}"
        )

    return path


def summarize_items(rows: list[dict]) -> dict:

    total = len(rows)

    correct = sum(
        row["outcome"] == "CORRECT"
        for row in rows
    )

    wrong = sum(
        row["outcome"] == "WRONG_PRODUCT"
        for row in rows
    )

    reviews = sum(
        row["outcome"] == "REVIEW"
        for row in rows
    )

    rejected = sum(
        row["outcome"] == "REJECTED"
        for row in rows
    )

    if correct + wrong + reviews + rejected != total:
        raise ValueError("Outcome count mismatch.")

    accepted = correct + wrong

    return {
        "total_items": total,
        "correct_matches": correct,
        "wrong_product_acceptances": wrong,
        "manual_reviews": reviews,
        "rejections": rejected,
        "automatic_matches": accepted,

        "mapping_accuracy": (
            correct / total if total else 0.0
        ),

        "unsafe_acceptance_rate": (
            wrong / total if total else 0.0
        ),

        "accepted_match_error_rate": (
            wrong / accepted if accepted else 0.0
        ),

        "review_rate": (
            reviews / total if total else 0.0
        ),

        "rejection_rate": (
            rejected / total if total else 0.0
        ),
    }


def evaluate_challenge_items(
    experiment: dict,
    records: list[dict],
) -> dict:

    predictions = {}

    for result in experiment["predictions"]:

        for item in result["matched_items"]:

            key = (
                result["invoice_id"],
                item["invoice_item_id"],
            )

            if key in predictions:
                raise ValueError(
                    f"Duplicate prediction: {key}"
                )

            predictions[key] = item

    rows = []
    categories = defaultdict(list)
    discrepancies = defaultdict(list)

    for record in records:

        key = (
            record["invoice_id"],
            record["invoice_item_id"],
        )

        if key not in predictions:
            raise ValueError(
                f"Missing challenge prediction: {key}"
            )

        item = predictions[key]

        status = item["matching_status"]

        expected_id = normalize_product_id(
            record["canonical_product_id"]
        )

        predicted_id = (
            normalize_product_id(item["product_id"])
            if status == "MATCHED"
            else None
        )

        if status == "MATCHED":

            outcome = (
                "CORRECT"
                if predicted_id == expected_id
                else "WRONG_PRODUCT"
            )

        elif status == "AMBIGUOUS":

            outcome = "REVIEW"

        elif status == "UNMATCHED":

            outcome = "REJECTED"

        else:

            raise ValueError(
                f"Unexpected matching status: {status}"
            )

        row = {
            "invoice_id": record["invoice_id"],
            "invoice_item_id": record["invoice_item_id"],
            "po_id": record["po_id"],

            "variation_type": record["variation_type"],
            "discrepancy_type": record["discrepancy_type"],

            "original_description": (
                record["original_description"]
            ),

            "modified_description": (
                record["modified_description"]
            ),

            "expected_product_id": expected_id,
            "predicted_product_id": predicted_id,

            "matching_status": status,
            "matching_method": item["matching_method"],
            "matching_confidence": item["matching_confidence"],
            "matching_reason": item["matching_reason"],

            "outcome": outcome,
        }

        rows.append(row)

        categories[
            record["variation_type"]
        ].append(row)

        discrepancies[
            record["discrepancy_type"]
        ].append(row)

    return {
        "overall": summarize_items(rows),

        "by_variation": {
            category: summarize_items(items)
            for category, items in sorted(
                categories.items()
            )
        },

        "by_discrepancy": {
            category: summarize_items(items)
            for category, items in sorted(
                discrepancies.items()
            )
        },

        "failure_records": [
            row for row in rows
            if row["outcome"] != "CORRECT"
        ],

        "predictions": rows,
    }


def main():

    if REPORT_PATH.exists():
        raise FileExistsError(
            f"Report already exists: {REPORT_PATH}"
        )

    start = perf_counter()

    manifest = load_manifest()
    manifest_metadata = file_metadata(MANIFEST_PATH)

    source_metadata = capture_source_metadata()

    labels = load_ground_truth()
    records = manifest["records"]

    control_path = verify_artifact(
        manifest["control"]
    )

    conditions = {
        "CONTROL": manifest["control"],

        **{
            condition: details["database"]
            for condition, details
            in manifest["conditions"].items()
        },
    }

    with closing(
        open_read_only(control_path)
    ) as conn:

        validate_database(conn)

        authorized_catalogs = build_authorized_catalogs(
            conn,
            labels,
        )

        invoice_ids = sorted(
            get_all_invoice_ids(conn)
        )

    report = {
        "experiment": "MATCHING_SENSITIVE_RECONCILIATION",
        "complete": False,

        "source_files": source_metadata,
        "manifest": manifest_metadata,

        "dataset": {
            "scenarios": len(labels),
            "invoices": len(invoice_ids),
            "challenge_items": len(records),

            "affected_invoices": (
                manifest["affected_invoices"]
            ),

            "affected_scenarios": (
                manifest["affected_scenarios"]
            ),

            "variation_distribution": (
                manifest["variation_distribution"]
            ),
        },

        "methodology": {
            "conditions": list(conditions),
            "strategies": list(STRATEGY_CONFIGS),
            "paired_challenge_items": True,
            "frozen_configurations": True,
            "repetitions_per_condition": 1,
            "independent_held_out_dataset": False,
            "rate_units": "Fraction",
            "financial_units": "Integer cents",
        },

        "results": {},
    }

    for condition, metadata in conditions.items():

        print(f"\n{'=' * 70}")
        print(f"CONDITION: {condition}")
        print("=" * 70)

        database_path = verify_artifact(metadata)

        if condition != "CONTROL":

            validate_mutations(
                control_path,
                database_path,
                condition,
                records,
            )

        report["results"][condition] = {}

        for strategy in STRATEGY_CONFIGS:

            experiment = run_experiment(
                strategy=strategy,
                snapshot_path=database_path,
                labels=labels,
                authorized_catalogs=authorized_catalogs,
                invoice_ids=invoice_ids,
            )

            experiment["challenge_metrics"] = (
                evaluate_challenge_items(
                    experiment,
                    records,
                )
            )

            metrics = experiment[
                "challenge_metrics"
            ]["overall"]

            print(
                "Challenge mapping accuracy:",
                f"{metrics['mapping_accuracy']:.2%}",
            )

            print(
                "Wrong product acceptances:",
                metrics["wrong_product_acceptances"],
            )

            print(
                "Challenge reviews:",
                metrics["manual_reviews"],
            )

            print(
                "Challenge rejections:",
                metrics["rejections"],
            )

            report["results"][condition][strategy] = (
                experiment
            )

            verify_artifact(metadata)

            if capture_source_metadata() != source_metadata:
                raise RuntimeError(
                    "Original sources modified."
                )

            write_report(REPORT_PATH, report)

    for metadata in conditions.values():
        verify_artifact(metadata)

    if file_metadata(MANIFEST_PATH) != manifest_metadata:
        raise RuntimeError("Manifest modified.")

    report["source_integrity_verified"] = True
    report["complete"] = True

    report["total_wall_time_seconds"] = (
        perf_counter() - start
    )

    write_report(REPORT_PATH, report)

    print("\nCHALLENGE EXPERIMENT COMPLETE")
    print("=" * 90)

    for condition, strategies in report["results"].items():

        for strategy, result in strategies.items():

            metrics = result[
                "challenge_metrics"
            ]["overall"]

            scenario_accuracy = result[
                "exception_metrics"
            ]["exact_match_accuracy"]

            print(
                f"{condition:<20}"
                f" | {strategy:<7}"
                f" | Mapping={metrics['mapping_accuracy']:.2%}"
                f" | Scenario={scenario_accuracy:.2%}"
                f" | Unsafe={metrics['wrong_product_acceptances']}"
            )

    print(
        "\nRuntime:",
        f"{report['total_wall_time_seconds']:.2f} seconds",
    )

    print("Source integrity: PASSED")
    print("Report:", REPORT_PATH)


if __name__ == "__main__":

    main()
