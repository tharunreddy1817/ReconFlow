import csv
import json

from collections import Counter
from itertools import combinations

from scripts.evaluate_reconciliation_ablation import (
    OUTPUT_DIR,
    capture_source_metadata,
    file_metadata,
    write_report,
)


ABLATION_PATH = (
    OUTPUT_DIR / "day14_reconciliation_ablation.json"
)

CHALLENGE_PATH = (
    OUTPUT_DIR / "day14_reconciliation_challenge.json"
)

FINAL_PATH = (
    OUTPUT_DIR / "day14_reconciliation_final.json"
)

STRATEGIES = ("EXACT", "FUZZY", "HYBRID")

CONDITIONS = (
    "CONTROL",
    "CLEAN_DESCRIPTION",
    "VARIED_DESCRIPTION",
)


def load_report(path):

    report = json.loads(
        path.read_text(encoding="utf-8")
    )

    if not report["complete"]:
        raise ValueError(f"Incomplete report: {path}")

    if not report["source_integrity_verified"]:
        raise ValueError(f"Unverified report: {path}")

    if report["source_files"] != capture_source_metadata():
        raise ValueError(f"Source mismatch: {path}")

    return report


def build_summary_row(
    experiment,
    condition,
    strategy,
    result,
):

    exceptions = result["exception_metrics"]
    status = result["binary_status_metrics"]
    mapping = result["mapping_safety_metrics"]
    operational = result["operational_metrics"]
    financial = result["financial_metrics"]
    performance = result["performance"]

    challenge = result.get(
        "challenge_metrics", {}
    ).get("overall", {})

    return {
        "experiment": experiment,
        "condition": condition,
        "strategy": strategy,

        "total_scenarios": exceptions["total_scenarios"],
        "correct_scenarios": exceptions["correct_scenarios"],
        "scenario_accuracy": exceptions["exact_match_accuracy"],
        "binary_status_accuracy": status["accuracy"],

        "micro_precision": exceptions["micro"]["precision"],
        "micro_recall": exceptions["micro"]["recall"],
        "micro_f1": exceptions["micro"]["f1"],

        "macro_precision": exceptions["macro"]["precision"],
        "macro_recall": exceptions["macro"]["recall"],
        "macro_f1": exceptions["macro"]["f1"],

        "total_labelled_items": mapping["total_labelled_items"],
        "authorized_items": mapping["authorized_items"],
        "authorized_correct": mapping["authorized_correct"],
        "authorized_mapping_accuracy": mapping["authorized_mapping_accuracy"],
        "canonical_mapping_accuracy": mapping["canonical_mapping_accuracy"],
        "safe_decision_accuracy": mapping["safe_decision_accuracy"],

        "authorized_reviews": mapping["authorized_reviews"],
        "authorized_rejections": mapping["authorized_rejections"],
        "unsafe_acceptances": mapping["unsafe_acceptances"],
        "unsafe_acceptance_rate": mapping["unsafe_acceptance_rate"],
        "unauthorized_rejection_rate": mapping["unauthorized_rejection_rate"],

        "challenge_items": challenge.get("total_items"),
        "challenge_correct": challenge.get("correct_matches"),
        "challenge_accuracy": challenge.get("mapping_accuracy"),
        "challenge_reviews": challenge.get("manual_reviews"),
        "challenge_rejections": challenge.get("rejections"),

        "matched_invoices": operational["matched_invoices"],
        "exception_invoices": operational["exception_invoices"],
        "review_required_invoices": operational["review_required_invoices"],

        "false_clearances": operational["false_clearances"],
        "false_holds": operational["false_holds"],
        "false_hold_rate": operational["false_hold_rate"],

        "total_invoice_value_cents": financial["total_invoice_value_cents"],
        "known_disputed_amount_cents": financial["known_disputed_amount_cents"],
        "unknown_impact_invoices": financial["unknown_impact_invoices"],
        "unknown_impact_rate": financial["unknown_impact_rate"],

        "mean_latency_ms": performance["mean_latency_ms"],
        "median_latency_ms": performance["median_latency_ms"],
        "p95_latency_ms": performance["p95_latency_ms"],
        "max_latency_ms": performance["max_latency_ms"],
        "invoices_per_second": performance["invoices_per_second"],
        "model_initialization_ms": performance["model_initialization_ms"],
        "batch_wall_time_ms": performance["batch_wall_time_ms"],
    }


def build_exception_rows(
    experiment,
    condition,
    strategy,
    result,
):

    return [
        {
            "experiment": experiment,
            "condition": condition,
            "strategy": strategy,
            "exception_type": category,
            **metrics,
        }
        for category, metrics
        in result["exception_metrics"]["categories"].items()
    ]


def build_variation_rows(
    condition,
    strategy,
    result,
):

    return [
        {
            "condition": condition,
            "strategy": strategy,
            "variation_type": category,
            **metrics,
        }
        for category, metrics
        in result["challenge_metrics"]["by_variation"].items()
    ]


def build_failure_rows(
    condition,
    strategy,
    result,
):

    return [
        {
            "condition": condition,
            "strategy": strategy,
            **row,
        }
        for row
        in result["challenge_metrics"]["failure_records"]
    ]


def index_predictions(result):

    rows = result["challenge_metrics"]["predictions"]

    index = {
        (row["invoice_id"], row["invoice_item_id"]): row
        for row in rows
    }

    if len(index) != len(rows):
        raise ValueError("Duplicate challenge predictions.")

    return index


def compare_strategies(
    condition,
    strategy_a,
    strategy_b,
    result_a,
    result_b,
):

    index_a = index_predictions(result_a)
    index_b = index_predictions(result_b)

    if set(index_a) != set(index_b):
        raise ValueError("Paired prediction coverage mismatch.")

    counts = Counter()

    for key in index_a:

        a = index_a[key]
        b = index_b[key]

        for field in (
            "expected_product_id",
            "variation_type",
            "discrepancy_type",
        ):

            if a[field] != b[field]:
                raise ValueError(
                    f"Paired label mismatch: {key}"
                )

        correct_a = a["outcome"] == "CORRECT"
        correct_b = b["outcome"] == "CORRECT"

        if correct_a and correct_b:
            counts["both_correct"] += 1

        elif correct_a:
            counts["a_only_correct"] += 1

        elif correct_b:
            counts["b_only_correct"] += 1

        else:
            counts["neither_correct"] += 1

    total = len(index_a)

    if not total:
        raise ValueError("Empty paired comparison.")

    if sum(counts.values()) != total:
        raise ValueError("Paired count mismatch.")

    net_improvement = (
        counts["b_only_correct"]
        - counts["a_only_correct"]
    )

    return {
        "condition": condition,
        "strategy_a": strategy_a,
        "strategy_b": strategy_b,
        "total_items": total,
        "both_correct": counts["both_correct"],
        "a_only_correct": counts["a_only_correct"],
        "b_only_correct": counts["b_only_correct"],
        "neither_correct": counts["neither_correct"],
        "net_additional_correct_b": net_improvement,
        "accuracy_improvement_b_pp": (
            net_improvement / total * 100
        ),
    }


def build_reason_rows(
    condition,
    strategy,
    result,
):

    counts = Counter(
        (row["outcome"], row["matching_reason"])
        for row
        in result["challenge_metrics"]["failure_records"]
    )

    return [
        {
            "condition": condition,
            "strategy": strategy,
            "outcome": outcome,
            "matching_reason": reason,
            "count": count,
        }
        for (outcome, reason), count
        in counts.most_common()
    ]


def write_csv(path, rows):

    if not rows:
        raise ValueError(f"No rows for {path}")

    fieldnames = list(dict.fromkeys(
        key
        for row in rows
        for key in row
    ))

    temporary_path = path.with_suffix(".csv.tmp")

    with temporary_path.open(
        "w",
        encoding="utf-8",
        newline="",
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=fieldnames,
        )

        writer.writeheader()
        writer.writerows(rows)

    temporary_path.replace(path)


def main():

    source_metadata = capture_source_metadata()

    input_metadata = [
        file_metadata(ABLATION_PATH),
        file_metadata(CHALLENGE_PATH),
    ]

    ablation = load_report(ABLATION_PATH)
    challenge = load_report(CHALLENGE_PATH)

    summary_rows = []
    exception_rows = []
    variation_rows = []
    failure_rows = []
    paired_rows = []
    reason_rows = []

    if set(ablation["results"]) != set(STRATEGIES):
        raise ValueError("Incomplete ablation strategies.")

    if set(challenge["results"]) != set(CONDITIONS):
        raise ValueError("Incomplete challenge conditions.")

    for strategy in STRATEGIES:

        result = ablation["results"][strategy]

        summary_rows.append(
            build_summary_row(
                "ABLATION",
                "ORIGINAL",
                strategy,
                result,
            )
        )

        exception_rows.extend(
            build_exception_rows(
                "ABLATION",
                "ORIGINAL",
                strategy,
                result,
            )
        )

    for condition in CONDITIONS:

        strategies = challenge["results"][condition]

        if set(strategies) != set(STRATEGIES):
            raise ValueError(
                f"Incomplete strategies: {condition}"
            )

        for strategy in STRATEGIES:

            result = strategies[strategy]

            summary_rows.append(
                build_summary_row(
                    "CHALLENGE",
                    condition,
                    strategy,
                    result,
                )
            )

            exception_rows.extend(
                build_exception_rows(
                    "CHALLENGE",
                    condition,
                    strategy,
                    result,
                )
            )

            variation_rows.extend(
                build_variation_rows(
                    condition,
                    strategy,
                    result,
                )
            )

            failure_rows.extend(
                build_failure_rows(
                    condition,
                    strategy,
                    result,
                )
            )

            reason_rows.extend(
                build_reason_rows(
                    condition,
                    strategy,
                    result,
                )
            )

        for a, b in combinations(STRATEGIES, 2):

            paired_rows.append(
                compare_strategies(
                    condition,
                    a,
                    b,
                    strategies[a],
                    strategies[b],
                )
            )

    # Compare original ablation and repeated control.
    # Timing measurements are deliberately excluded.
    for strategy in STRATEGIES:

        original = ablation["results"][strategy]

        control = challenge["results"]["CONTROL"][strategy]

        for section in (
            "exception_metrics",
            "binary_status_metrics",
            "mapping_safety_metrics",
            "operational_metrics",
            "financial_metrics",
        ):

            if original[section] != control[section]:
                raise ValueError(
                    f"Control mismatch: {strategy}/{section}"
                )

    tables = {
        "summary": summary_rows,
        "exceptions": exception_rows,
        "variations": variation_rows,
        "failures": failure_rows,
        "paired": paired_rows,
        "failure_reasons": reason_rows,
    }

    if capture_source_metadata() != source_metadata:
        raise RuntimeError("Original sources changed.")

    if [
        file_metadata(ABLATION_PATH),
        file_metadata(CHALLENGE_PATH),
    ] != input_metadata:

        raise RuntimeError("Input reports changed.")

    output_metadata = []

    for name, rows in tables.items():

        path = (
            OUTPUT_DIR
            / f"day14_reconciliation_{name}.csv"
        )

        write_csv(path, rows)

        output_metadata.append(file_metadata(path))

        print(f"{name}: {len(rows)} rows")

    final_report = {
        "complete": True,
        "source_integrity_verified": True,
        "control_consistency_verified": True,

        "source_files": source_metadata,
        "input_reports": input_metadata,
        "output_files": output_metadata,

        "dataset": challenge["dataset"],

        "methodology": {
            "strategies": list(STRATEGIES),
            "conditions": list(CONDITIONS),
            "rate_units": "fractions",
            "accuracy_improvement_units": "percentage points",
            "financial_units": "integer cents",
            "latency_units": "milliseconds",
            "repetitions_per_combination": 1,
            "independent_held_out_dataset": False,
            "control_reuses_original_transactions": True,
            "financial_ground_truth_validated": False,
        },

        "production_strategy": "FUZZY",

        "production_decision": (
            "Retain existing production configuration. "
            "Hybrid improves challenge robustness but "
            "has higher observed inference latency."
        ),

        "limitations": [
            "Synthetic transaction dataset.",
            "Repeated control is not independent evidence.",
            "Challenge items reuse existing descriptions.",
            "Unauthorized product IDs remain explicit.",
            "Single-run latency measurements.",
            "Financial amounts lack independent ground truth.",
            "Zero observed unsafe acceptances does not "
            "guarantee zero deployment risk.",
        ],

        **tables,
    }

    write_report(FINAL_PATH, final_report)

    print("\nCONSOLIDATION COMPLETE")
    print("Control consistency: PASSED")
    print("Source integrity: PASSED")
    print("Final report:", FINAL_PATH)


if __name__ == "__main__":

    main()
