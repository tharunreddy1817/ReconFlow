import json

from pathlib import Path
from collections import Counter

from app.evaluation.matching_evaluator import (
    save_benchmark_report,
)


RESULTS_DIR = Path("data/results/matching")

MATCHERS = [
    "EXACT",
    "FUZZY",
    "SEMANTIC",
    "HYBRID",
]

def load_report(filename: str) -> dict:

    path = RESULTS_DIR / filename

    if not path.is_file():

        raise FileNotFoundError(
            f"Required report not found: {path}"
        )

    with path.open(encoding="utf-8") as file:

        return json.load(file)

def load_all_results() -> dict:

    calibration_baseline = load_report(
        "calibration_baseline_all.json"
    )

    test_baseline = load_report(
        "test_baseline_all.json"
    )

    results = {}

    for matcher in MATCHERS:

        name = matcher.lower()

        calibration_original = (
            calibration_baseline["matchers"][matcher]
        )

        test_original = (
            test_baseline["matchers"][matcher]
        )

        if matcher == "EXACT":

            calibration_optimized = calibration_original

            test_optimized = test_original

        else:

            calibration_report = load_report(
                f"calibration_calibrated_{name}_{name}.json"
            )

            test_report = load_report(
                f"test_{name}_{name}.json"
            )

            calibration_optimized = (
                calibration_report["matchers"][matcher]
            )

            test_optimized = (
                test_report["matchers"][matcher]
            )

            if (
                calibration_report["configuration"]
                != test_report["configuration"]
            ):

                raise ValueError(
                    f"Configuration mismatch for {matcher}"
                )

            if test_report["dataset_split"] != "TEST":

                raise ValueError(
                    f"Invalid test split for {matcher}"
                )

        results[matcher] = {
            "calibration_baseline": calibration_original,

            "calibration_calibrated": calibration_optimized,

            "test_baseline": test_original,

            "test_calibrated": test_optimized,
        }

    return results

def calculate_improvements(
    results: dict,
) -> dict:

    improvements = {}

    for matcher, reports in results.items():

        calibration = reports[
            "calibration_calibrated"
        ]["overall_metrics"]

        baseline = reports[
            "test_baseline"
        ]["overall_metrics"]

        calibrated = reports[
            "test_calibrated"
        ]["overall_metrics"]

        improvements[matcher] = {
            "calibration_recall": calibration["recall"],

            "test_baseline_recall": baseline["recall"],

            "test_calibrated_recall": calibrated["recall"],

            "recall_improvement_pp": (
                calibrated["recall"]
                - baseline["recall"]
            ) * 100,

            "f1_improvement_pp": (
                calibrated["f1_score"]
                - baseline["f1_score"]
            ) * 100,

            "generalization_gap_pp": (
                calibration["recall"]
                - calibrated["recall"]
            ) * 100,

            "additional_correct_matches": (
                calibrated["true_positives"]
                - baseline["true_positives"]
            ),

            "manual_reviews_reduced": (
                baseline["manual_reviews"]
                - calibrated["manual_reviews"]
            ),

            "unsafe_acceptances": (
                calibrated["unsafe_acceptances"]
            ),
        }

    return improvements

def print_test_performance(
    results: dict,
) -> None:

    print("\nFINAL HELD-OUT TEST PERFORMANCE")

    print("=" * 110)

    print(
        f"{'Matcher':<12}"
        f"{'Precision':>12}"
        f"{'Recall':>12}"
        f"{'F1':>12}"
        f"{'Decision':>12}"
        f"{'Unsafe':>10}"
        f"{'Review':>12}"
        f"{'Avg ms':>12}"
    )

    for matcher, reports in results.items():

        metrics = reports[
            "test_calibrated"
        ]["overall_metrics"]

        print(
            f"{matcher:<12}"
            f"{metrics['precision']:>12.2%}"
            f"{metrics['recall']:>12.2%}"
            f"{metrics['f1_score']:>12.2%}"
            f"{metrics['decision_accuracy']:>12.2%}"
            f"{metrics['unsafe_acceptances']:>10}"
            f"{metrics['manual_review_rate']:>12.2%}"
            f"{metrics['average_latency_ms']:>12.3f}"
        )

def print_improvements(
    improvements: dict,
) -> None:

    print("\nTEST BASELINE VS CALIBRATED")

    print("=" * 100)

    print(
        f"{'Matcher':<12}"
        f"{'Baseline':>12}"
        f"{'Calibrated':>12}"
        f"{'Gain (pp)':>12}"
        f"{'F1 gain':>12}"
        f"{'Extra matches':>16}"
        f"{'Unsafe':>10}"
    )

    for matcher, values in improvements.items():

        print(
            f"{matcher:<12}"
            f"{values['test_baseline_recall']:>12.2%}"
            f"{values['test_calibrated_recall']:>12.2%}"
            f"{values['recall_improvement_pp']:>+12.2f}"
            f"{values['f1_improvement_pp']:>+12.2f}"
            f"{values['additional_correct_matches']:>16}"
            f"{values['unsafe_acceptances']:>10}"
        )

    print("\nCALIBRATION VS TEST GENERALIZATION")

    print("=" * 80)

    print(
        f"{'Matcher':<12}"
        f"{'Calibration':>16}"
        f"{'Test':>16}"
        f"{'Gap (pp)':>16}"
    )

    for matcher, values in improvements.items():

        print(
            f"{matcher:<12}"
            f"{values['calibration_recall']:>16.2%}"
            f"{values['test_calibrated_recall']:>16.2%}"
            f"{values['generalization_gap_pp']:>+16.2f}"
        )

def print_category_comparison(
    results: dict,
) -> None:

    categories = sorted({
        category
        for reports in results.values()
        for category in reports[
            "test_calibrated"
        ]["category_metrics"]
    })

    print("\nHELD-OUT CATEGORY-LEVEL RECALL")

    print("=" * 90)

    header = f"{'Category':<30}"

    for matcher in MATCHERS:

        header += f"{matcher:>14}"

    print(header)

    for category in categories:

        row = f"{category:<30}"

        for matcher in MATCHERS:

            metrics = results[matcher][
                "test_calibrated"
            ]["category_metrics"].get(category)

            if (
                metrics is None
                or metrics["matchable_cases"] == 0
            ):

                row += f"{'N/A':>14}"

            else:

                row += f"{metrics['recall']:>14.2%}"

        print(row)

    print("\nHELD-OUT CATEGORY-LEVEL DECISION ACCURACY")

    print("=" * 90)

    print(header)

    for category in categories:

        row = f"{category:<30}"

        for matcher in MATCHERS:

            metrics = results[matcher][
                "test_calibrated"
            ]["category_metrics"].get(category)

            if metrics is None:

                row += f"{'N/A':>14}"

            else:

                row += (
                    f"{metrics['decision_accuracy']:>14.2%}"
                )

        print(row)

def analyze_errors(
    results: dict,
) -> dict:

    analysis = {}

    for matcher, reports in results.items():

        report = reports["test_calibrated"]

        missed = report["missed_matches"]

        unsafe = report["unsafe_predictions"]

        missed_categories = Counter(
            prediction["category"]
            for prediction in missed
        )

        missed_reasons = Counter(
            prediction["reason"]
            for prediction in missed
        )

        unsafe_categories = Counter(
            prediction["category"]
            for prediction in unsafe
        )

        unsafe_reasons = Counter(
            prediction["reason"]
            for prediction in unsafe
        )

        analysis[matcher] = {
            "missed_matches": len(missed),

            "unsafe_matches": len(unsafe),

            "missed_by_category": dict(
                missed_categories
            ),

            "missed_by_reason": dict(
                missed_reasons
            ),

            "unsafe_by_category": dict(
                unsafe_categories
            ),

            "unsafe_by_reason": dict(
                unsafe_reasons
            ),

            "unsafe_predictions": unsafe,

            "sample_missed_predictions": missed[:5],
        }

    return analysis

def print_error_analysis(
    analysis: dict,
) -> None:

    print("\nHELD-OUT ERROR ANALYSIS")

    print("=" * 80)

    for matcher, errors in analysis.items():

        print(f"\n{matcher}")

        print("-" * 60)

        print(
            "Missed matches:",
            errors["missed_matches"],
        )

        print(
            "Unsafe matches:",
            errors["unsafe_matches"],
        )

        print("\nMissed matches by category:")

        for category, count in sorted(
            errors["missed_by_category"].items(),
            key=lambda item: -item[1],
        ):

            print(f"  {category:<35} {count}")

        print("\nMissed matches by reason:")

        for reason, count in sorted(
            errors["missed_by_reason"].items(),
            key=lambda item: -item[1],
        ):

            print(f"  {count:>4}  {reason}")

        if errors["unsafe_predictions"]:

            print("\nUNSAFE AUTOMATIC MATCHES:")

            for prediction in errors[
                "unsafe_predictions"
            ]:

                print(
                    json.dumps(
                        prediction,
                        indent=2,
                        ensure_ascii=False,
                    )
                )

def analyze_matcher_overlap(
    results: dict,
) -> dict:

    correct_cases = {}

    for matcher, reports in results.items():

        predictions = reports[
            "test_calibrated"
        ]["predictions"]

        correct_cases[matcher] = {
            prediction["case_id"]

            for prediction in predictions

            if (
                prediction["expected_product_id"]
                is not None

                and prediction["product_correct"]

                and prediction["predicted_product_id"]
                == prediction["expected_product_id"]
            )
        }

    fuzzy = correct_cases["FUZZY"]

    semantic = correct_cases["SEMANTIC"]

    hybrid = correct_cases["HYBRID"]

    return {
        "fuzzy_correct": len(fuzzy),

        "semantic_correct": len(semantic),

        "hybrid_correct": len(hybrid),

        "all_three_correct": len(
            fuzzy & semantic & hybrid
        ),

        "fuzzy_correct_semantic_missed": len(
            fuzzy - semantic
        ),

        "semantic_correct_fuzzy_missed": len(
            semantic - fuzzy
        ),

        "hybrid_correct_semantic_missed": len(
            hybrid - semantic
        ),

        "semantic_correct_hybrid_missed": len(
            semantic - hybrid
        ),

        "at_least_one_correct": len(
            fuzzy | semantic | hybrid
        ),
    }

def rank_matchers(
    results: dict,
) -> list[dict]:

    ranking = []

    for matcher, reports in results.items():

        metrics = reports[
            "test_calibrated"
        ]["overall_metrics"]

        ranking.append({
            "matcher": matcher,

            "unsafe_acceptances": (
                metrics["unsafe_acceptances"]
            ),

            "precision": metrics["precision"],

            "recall": metrics["recall"],

            "f1_score": metrics["f1_score"],

            "correct_matches": (
                metrics["true_positives"]
            ),

            "manual_review_rate": (
                metrics["manual_review_rate"]
            ),

            "average_latency_ms": (
                metrics["average_latency_ms"]
            ),
        })

    ranking.sort(
        key=lambda result: (
            result["unsafe_acceptances"],

            -result["correct_matches"],

            -result["f1_score"],

            result["manual_review_rate"],

            result["average_latency_ms"],
        )
    )

    return ranking

def main() -> None:

    results = load_all_results()

    improvements = calculate_improvements(
        results
    )

    errors = analyze_errors(
        results
    )

    overlap = analyze_matcher_overlap(
        results
    )

    ranking = rank_matchers(
        results
    )

    print_test_performance(results)

    print_improvements(improvements)

    print_category_comparison(results)

    print_error_analysis(errors)

    print("\nMATCHER OVERLAP ANALYSIS")

    print("=" * 80)

    print(
        json.dumps(
            overlap,
            indent=4,
        )
    )

    print("\nMATCHER RANKING")

    print("=" * 80)

    for index, result in enumerate(
        ranking,
        start=1,
    ):

        print(
            f"{index}. {result['matcher']:<10}"
            f" Recall: {result['recall']:.2%}"
            f" | F1: {result['f1_score']:.2%}"
            f" | Unsafe: {result['unsafe_acceptances']}"
        )

    summary = {
        "improvements": improvements,

        "error_analysis": errors,

        "matcher_overlap": overlap,

        "ranking": ranking,

        "metrics": {
            matcher: {
                stage: report["overall_metrics"]

                for stage, report in reports.items()
            }

            for matcher, reports in results.items()
        },

        "test_category_metrics": {
            matcher: reports[
                "test_calibrated"
            ]["category_metrics"]

            for matcher, reports in results.items()
        },
    }

    output_path = (
        RESULTS_DIR
        / "final_evaluation_summary.json"
    )

    save_benchmark_report(
        report=summary,
        output_path=output_path,
    )

    print(
        "\nFinal evaluation summary saved to:",
        output_path,
    )


if __name__ == "__main__":

    main()