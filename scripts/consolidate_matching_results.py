
import csv
import hashlib
import json

from collections import Counter
from pathlib import Path

from app.evaluation.matching_models import (
    MatchingEvaluationPrediction,
    MatcherType,
)

from app.evaluation.matching_metrics import calculate_metrics

from app.evaluation.matching_safety_metrics import (
    calculate_safety_metrics,
    calculate_decision_confusion_matrix,
)

from scripts.analyze_matching_results import (
    load_all_results,
    calculate_improvements,
    analyze_errors,
    analyze_matcher_overlap,
    rank_matchers,
)


ROOT_DIR = Path(__file__).resolve().parents[1]

RESULTS_DIR = ROOT_DIR / "data" / "results" / "matching"

DATASET_DIR = ROOT_DIR / "data" / "evaluation" / "matching"

CONFIG_DIR = ROOT_DIR / "config" / "matching"

MATCHERS = ("EXACT", "FUZZY", "SEMANTIC", "HYBRID")


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def file_metadata(path: Path) -> dict:
    return {
        "path": path.relative_to(ROOT_DIR).as_posix(),
        "sha256": hashlib.sha256(
            path.read_bytes()
        ).hexdigest(),
        "size_bytes": path.stat().st_size,
    }


def write_csv(
    path: Path,
    rows: list[dict],
    fieldnames: list[str] | None = None,
) -> None:

    if fieldnames is None:
        if not rows:
            raise ValueError("CSV field names are required.")

        fieldnames = list(rows[0])

    with path.open(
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


def validate_predictions(
    predictions: list[MatchingEvaluationPrediction],
    matcher: str,
    expected_split: str,
    expected_count: int,
) -> None:

    if len(predictions) != expected_count:
        raise ValueError(
            f"Unexpected prediction count for {matcher}."
        )

    ids = {prediction.case_id for prediction in predictions}

    if len(ids) != expected_count:
        raise ValueError(
            f"Duplicate case IDs for {matcher}."
        )

    for prediction in predictions:

        if prediction.matcher.value != matcher:
            raise ValueError("Matcher mismatch.")

        if prediction.split.value != expected_split:
            raise ValueError("Dataset split mismatch.")

        expected_match = (
            prediction.expected_status.value == "MATCHED"
        )

        predicted_match = (
            prediction.predicted_status.value == "MATCHED"
        )

        product_correct = (
            expected_match
            and predicted_match
            and prediction.expected_product_id is not None
            and prediction.expected_product_id
            == prediction.predicted_product_id
        )

        if prediction.product_correct != product_correct:
            raise ValueError("Product correctness mismatch.")

        if prediction.decision_correct != (
            prediction.expected_status
            == prediction.predicted_status
        ):
            raise ValueError("Decision correctness mismatch.")

        if prediction.unsafe_acceptance != (
            predicted_match and not product_correct
        ):
            raise ValueError("Unsafe acceptance mismatch.")


def prediction_labels(
    predictions: list[MatchingEvaluationPrediction],
) -> dict:

    return {
        prediction.case_id: (
            prediction.category.value,
            prediction.expected_status.value,
            prediction.expected_product_id,
            prediction.ground_truth_product_id,
        )
        for prediction in predictions
    }


def percent(value: float) -> float:
    return round(value * 100, 4)


def build_summary_row(
    matcher: str,
    stage: str,
    metrics: dict,
    safety: dict,
) -> dict:

    return {
        "matcher": matcher,
        "stage": stage,
        "total_cases": metrics["total_cases"],
        "matchable_cases": metrics["matchable_cases"],
        "nonmatchable_cases": metrics["nonmatchable_cases"],
        "correct_matches": metrics["true_positives"],
        "false_positives": metrics["false_positives"],
        "false_negatives": metrics["false_negatives"],
        "true_negatives": metrics["true_negatives"],
        "automatic_matches": metrics["automatic_matches"],
        "manual_reviews": metrics["manual_reviews"],
        "unmatched_cases": metrics["unmatched_cases"],
        "unsafe_acceptances": safety["unsafe_acceptances"],
        "wrong_product_acceptances": (
            safety["wrong_product_acceptances"]
        ),
        "nonmatchable_acceptances": (
            safety["nonmatchable_acceptances"]
        ),
        "false_rejections": safety["false_rejections"],
        "precision_pct": percent(metrics["precision"]),
        "recall_pct": percent(metrics["recall"]),
        "f1_pct": percent(metrics["f1_score"]),
        "decision_accuracy_pct": percent(
            metrics["decision_accuracy"]
        ),
        "joint_accuracy_pct": percent(
            safety["joint_accuracy"]
        ),
        "false_acceptance_rate_pct": percent(
            metrics["false_acceptance_rate"]
        ),
        "unsafe_acceptance_rate_pct": percent(
            safety["unsafe_acceptance_rate"]
        ),
        "accepted_match_error_rate_pct": percent(
            safety["accepted_match_error_rate"]
        ),
        "false_rejection_rate_pct": percent(
            safety["false_rejection_rate"]
        ),
        "automation_rate_pct": percent(
            metrics["automation_rate"]
        ),
        "safe_automation_rate_pct": percent(
            safety["safe_automation_rate"]
        ),
        "manual_review_rate_pct": percent(
            metrics["manual_review_rate"]
        ),
        "matchable_review_rate_pct": percent(
            safety["matchable_review_rate"]
        ),
        "nonmatchable_review_rate_pct": percent(
            safety["nonmatchable_review_rate"]
        ),
        "average_latency_ms": round(
            metrics["average_latency_ms"], 6
        ),
        "median_latency_ms": round(
            metrics["median_latency_ms"], 6
        ),
        "p95_latency_ms": round(
            metrics["p95_latency_ms"], 6
        ),
        "total_latency_ms": round(
            metrics["total_latency_ms"], 6
        ),
    }


def build_category_rows(
    matcher: str,
    predictions: list[MatchingEvaluationPrediction],
) -> list[dict]:

    rows = []

    categories = sorted({
        prediction.category.value
        for prediction in predictions
    })

    for category in categories:

        subset = [
            prediction
            for prediction in predictions
            if prediction.category.value == category
        ]

        metrics = calculate_metrics(
            predictions=subset,
            matcher=MatcherType(matcher),
        ).model_dump(mode="json")

        safety = calculate_safety_metrics(subset)

        row = build_summary_row(
            matcher,
            "test_calibrated",
            metrics,
            safety,
        )

        row["category"] = category

        # Recall is undefined when no matchable cases exist.
        if metrics["matchable_cases"] == 0:
            row["recall_pct"] = None
            row["false_rejection_rate_pct"] = None
            row["matchable_review_rate_pct"] = None

        if metrics["automatic_matches"] == 0:
            row["precision_pct"] = None
            row["accepted_match_error_rate_pct"] = None

        if (
            metrics["matchable_cases"] == 0
            and metrics["automatic_matches"] == 0
        ):
            row["f1_pct"] = None

        if metrics["nonmatchable_cases"] == 0:
            row["false_acceptance_rate_pct"] = None
            row["nonmatchable_review_rate_pct"] = None

        rows.append(row)

    return rows


def main() -> None:

    results = load_all_results()

    metadata = load_json(
        DATASET_DIR / "metadata.json"
    )

    calibration_products = set(
        metadata["calibration_product_ids"]
    )

    test_products = set(
        metadata["test_product_ids"]
    )

    if calibration_products & test_products:
        raise ValueError("Target product split overlap.")

    summary_rows = []
    category_rows = []
    unsafe_rows = []

    consolidated = {}

    reference_labels = {}

    for matcher in MATCHERS:

        consolidated[matcher] = {}

        for stage, report in results[matcher].items():

            predictions = [
                MatchingEvaluationPrediction.model_validate(item)
                for item in report["predictions"]
            ]

            split = (
                "CALIBRATION"
                if stage.startswith("calibration")
                else "TEST"
            )

            expected_count = (
                metadata["calibration_cases"]
                if split == "CALIBRATION"
                else metadata["test_cases"]
            )

            validate_predictions(
                predictions,
                matcher,
                split,
                expected_count,
            )

            labels = prediction_labels(predictions)

            if split not in reference_labels:
                reference_labels[split] = labels

            elif labels != reference_labels[split]:
                raise ValueError(
                    f"Case alignment mismatch: {matcher}/{stage}"
                )

            metrics = report["overall_metrics"]

            safety = calculate_safety_metrics(predictions)

            matrix = calculate_decision_confusion_matrix(
                predictions
            )

            recalculated = calculate_metrics(
                predictions=predictions,
                matcher=MatcherType(matcher),
            ).model_dump(mode="json")

            for field, value in recalculated.items():

                original = metrics[field]

                if isinstance(value, float):
                    if abs(value - original) > 1e-8:
                        raise ValueError(
                            f"Metric mismatch: "
                            f"{matcher}/{stage}/{field}"
                        )

                elif value != original:
                    raise ValueError(
                        f"Metric mismatch: "
                        f"{matcher}/{stage}/{field}"
                    )

            consolidated[matcher][stage] = {
                "overall_metrics": metrics,
                "safety_metrics": safety,
                "decision_confusion_matrix": matrix,
            }

            summary_rows.append(
                build_summary_row(
                    matcher,
                    stage,
                    metrics,
                    safety,
                )
            )

            if stage == "test_calibrated":

                category_rows.extend(
                    build_category_rows(
                        matcher,
                        predictions,
                    )
                )

                unsafe_rows.extend(
                    safety["unsafe_predictions"]
                )

    if (
        set(reference_labels["CALIBRATION"])
        & set(reference_labels["TEST"])
    ):
        raise ValueError("Calibration/test case ID overlap.")

    report_names = [
        "calibration_summary.json",
        "final_evaluation_summary.json",
        "calibration_baseline_all.json",
        "test_baseline_all.json",
    ]

    for matcher in ("fuzzy", "semantic", "hybrid"):

        report_names.extend([
            f"calibration_calibrated_{matcher}_{matcher}.json",
            f"test_{matcher}_{matcher}.json",
        ])

    source_paths = [
        RESULTS_DIR / name
        for name in report_names
    ]

    source_paths.extend(
        sorted(CONFIG_DIR.glob("*.json"))
    )

    source_paths.extend([
        DATASET_DIR / "metadata.json",
        DATASET_DIR / "calibration.json",
        DATASET_DIR / "test.json",
    ])

    run_metadata = {}

    for name in report_names:

        source = load_json(RESULTS_DIR / name)

        if "configuration" in source:

            run_metadata[name] = {
                key: source[key]
                for key in (
                    "dataset_split",
                    "total_cases",
                    "configuration",
                    "model_initialization_ms",
                    "benchmark_wall_time_ms",
                )
                if key in source
            }

    final_report = {
        "experiment": "matching_benchmark_consolidation",
        "complete": True,
        "dataset": metadata,
        "source_files": [
            file_metadata(path)
            for path in source_paths
        ],
        "historical_run_metadata": run_metadata,
        "calibration_summary": load_json(
            RESULTS_DIR / "calibration_summary.json"
        ),
        "results": consolidated,
        "improvements": calculate_improvements(results),
        "error_analysis": analyze_errors(results),
        "matcher_overlap": analyze_matcher_overlap(results),
        "historical_ranking": rank_matchers(results),
        "test_category_metrics": category_rows,
        "unsafe_test_predictions": unsafe_rows,
        "production_configuration": load_json(
            CONFIG_DIR / "production.json"
        ),
        "production_strategy_justification": {
            "selected_strategy": "FUZZY",
            "reasons": [
                "Zero observed unsafe test acceptances.",
                "Low observed matching latency.",
                "Comparable correct-match count to HYBRID.",
                "Lower review workload than HYBRID.",
                "No semantic model required for matching.",
            ],
            "tradeoffs": [
                "Lower recall than SEMANTIC.",
                "Higher false rejection rate than HYBRID.",
                "Limited synonym matching capability.",
            ],
        },
        "methodology": {
            "evaluation_type": "historical_consolidation",
            "json_rate_units": "fraction",
            "csv_rate_units": "percentage",
            "latency_units": "milliseconds",
            "p95_method": "numpy percentile",
            "false_rejection_definition": (
                "Matchable case predicted UNMATCHED."
            ),
            "unsafe_acceptance_definition": (
                "Automatic match without correct product identity."
            ),
            "joint_accuracy_definition": (
                "Correct status and correct product when required."
            ),
            "limitations": [
                "Synthetic product descriptions and catalogs.",
                "Historical test results previously inspected.",
                "Historical execution environments not fully verified.",
                "Target product separation does not establish "
                "complete candidate catalog isolation.",
                "No new model inference or threshold calibration.",
                "Zero observed unsafe matches does not imply "
                "zero deployment risk.",
                "Exact matching is unchanged by calibration.",
                "Undefined category rates are blank in CSV "
                "where explicitly handled.",
                "Historical metrics retain their original "
                "zero-denominator convention.",
            ],
        },
    }

    json_path = RESULTS_DIR / "day14_matching_final.json"

    json_path.write_text(
        json.dumps(
            final_report,
            indent=4,
            ensure_ascii=False,
            allow_nan=False,
        ),
        encoding="utf-8",
    )

    write_csv(
        RESULTS_DIR / "day14_matching_summary.csv",
        summary_rows,
    )

    write_csv(
        RESULTS_DIR / "day14_matching_categories.csv",
        category_rows,
    )

    write_csv(
        RESULTS_DIR / "day14_matching_unsafe.csv",
        unsafe_rows,
        fieldnames=list(
            MatchingEvaluationPrediction.model_fields
        ),
    )

    print("\nFINAL MATCHING BENCHMARK")
    print("=" * 80)

    for row in summary_rows:

        if row["stage"] != "test_calibrated":
            continue

        print(
            f"{row['matcher']:<10} "
            f"F1={row['f1_pct']:.2f}% | "
            f"Joint={row['joint_accuracy_pct']:.2f}% | "
            f"Unsafe={row['unsafe_acceptances']} | "
            f"P95={row['p95_latency_ms']:.4f} ms"
        )

    print("\nSummary rows:", len(summary_rows))
    print("Category rows:", len(category_rows))
    print("Unsafe test predictions:", len(unsafe_rows))
    print("Source files:", len(source_paths))
    print("Evaluation complete:", final_report["complete"])
    print("JSON:", json_path)


if __name__ == "__main__":
    main()
