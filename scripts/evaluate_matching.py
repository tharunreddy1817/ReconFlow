import argparse

from pathlib import Path

from app.evaluation.matching_models import (
    DatasetSplit,
    MatcherType,
)

from app.evaluation.matching_evaluator import (
    BenchmarkConfig,
    MatchingEvaluator,
    load_evaluation_cases,
    save_benchmark_report,
)


DATASET_DIR = Path(
    "data/evaluation/matching"
)

RESULTS_DIR = Path(
    "data/results/matching"
)

def parse_arguments():

    parser = argparse.ArgumentParser(
        description=(
            "Benchmark ReconFlow product matching."
        )
    )

    parser.add_argument(
        "--split",
        choices=["calibration", "test"],
        default="calibration",
    )

    parser.add_argument(
        "--matcher",
        choices=[
            "all",
            "exact",
            "fuzzy",
            "semantic",
            "hybrid",
        ],
        default="all",
    )

    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Limit cases for smoke testing.",
    )

    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Optional benchmark configuration JSON.",
    )

    return parser.parse_args()

def print_summary(
    report: dict,
) -> None:

    print("\n" + "=" * 100)

    print("RECONFLOW PRODUCT MATCHING BENCHMARK")

    print("=" * 100)

    print(
        "Dataset split:",
        report["dataset_split"],
    )

    print(
        "Cases per matcher:",
        report["total_cases"],
    )

    print(
        "Model initialization:",
        f'{report["model_initialization_ms"]:.2f} ms',
    )

    print()

    header = (
        f"{'Matcher':<12}"
        f"{'Accuracy':>12}"
        f"{'Precision':>12}"
        f"{'Recall':>12}"
        f"{'F1':>10}"
        f"{'FAR':>10}"
        f"{'Review':>10}"
        f"{'Avg ms':>12}"
    )

    print(header)

    print("-" * len(header))

    for matcher, matcher_report in (
        report["matchers"].items()
    ):

        metrics = matcher_report[
            "overall_metrics"
        ]

        print(
            f"{matcher:<12}"
            f"{metrics['product_accuracy']:>12.2%}"
            f"{metrics['precision']:>12.2%}"
            f"{metrics['recall']:>12.2%}"
            f"{metrics['f1_score']:>10.2%}"
            f"{metrics['false_acceptance_rate']:>10.2%}"
            f"{metrics['manual_review_rate']:>10.2%}"
            f"{metrics['average_latency_ms']:>12.3f}"
        )

    print("\nSAFETY AND AUTOMATION")

    print("-" * 80)

    for matcher, matcher_report in (
        report["matchers"].items()
    ):

        metrics = matcher_report[
            "overall_metrics"
        ]

        print(f"\n{matcher}")

        print(
            "  Correct automatic matches:",
            metrics["true_positives"],
        )

        print(
            "  Unsafe automatic matches:",
            metrics["unsafe_acceptances"],
        )

        print(
            "  Manual reviews:",
            metrics["manual_reviews"],
        )

        print(
            "  Automation rate:",
            f'{metrics["automation_rate"]:.2%}',
        )

        print(
            "  Decision accuracy:",
            f'{metrics["decision_accuracy"]:.2%}',
        )

        print(
            "  P95 latency:",
            f'{metrics["p95_latency_ms"]:.3f} ms',
        )

    print(
        "\nTotal benchmark time:",
        f'{report["benchmark_wall_time_ms"] / 1000:.2f} seconds',
    )

def print_category_summary(
    report: dict,
) -> None:

    matchers = report["matchers"]

    categories = sorted({
        category
        for matcher_report in matchers.values()
        for category in matcher_report[
            "category_metrics"
        ]
    })

    print("\nCATEGORY-LEVEL F1 SCORES")

    print("=" * 80)

    header = f"{'Category':<30}"

    for matcher in matchers:

        header += f"{matcher:>12}"

    print(header)

    print("-" * len(header))

    for category in categories:

        row = f"{category:<30}"

        for matcher_report in matchers.values():

            metrics = matcher_report[
                "category_metrics"
            ].get(category)

            if metrics is None:

                row += f"{'N/A':>12}"

            elif metrics["matchable_cases"] == 0:

                row += f"{'N/A':>12}"

            else:

                row += (
                    f"{metrics['f1_score']:>12.2%}"
                )

        print(row)

    print("\nCATEGORY-LEVEL DECISION ACCURACY")

    print("=" * 80)

    print(header)

    print("-" * len(header))

    for category in categories:

        row = f"{category:<30}"

        for matcher_report in matchers.values():

            metrics = matcher_report[
                "category_metrics"
            ].get(category)

            if metrics is None:

                row += f"{'N/A':>12}"

            else:

                row += (
                    f"{metrics['decision_accuracy']:>12.2%}"
                )

        print(row)

def print_error_summary(
    report: dict,
) -> None:

    print("\nERROR ANALYSIS")

    print("=" * 80)

    for matcher, matcher_report in (
        report["matchers"].items()
    ):

        errors = matcher_report[
            "error_summary"
        ]

        print(f"\n{matcher}")

        print(
            "  Incorrect predictions:",
            errors["incorrect_predictions"],
        )

        print(
            "  Unsafe predictions:",
            errors["unsafe_predictions"],
        )

        print(
            "  Missed matches:",
            errors["missed_matches"],
        )

        unsafe = matcher_report[
            "unsafe_predictions"
        ]

        if unsafe:

            print(
                "\n  Sample unsafe predictions:"
            )

            for prediction in unsafe[:3]:

                print(
                    "   ",
                    prediction["case_id"],
                )

                print(
                    "     Expected:",
                    prediction["expected_product_id"],
                )

                print(
                    "     Predicted:",
                    prediction["predicted_product_id"],
                )

                print(
                    "     Reason:",
                    prediction["reason"],
                )

def main() -> None:

    args = parse_arguments()

    split = DatasetSplit(
        args.split.upper()
    )

    dataset_path = (
        DATASET_DIR / f"{args.split}.json"
    )

    cases = load_evaluation_cases(
        path=dataset_path,
        expected_split=split,
    )

    if args.limit is not None:

        if args.limit <= 0:

            raise ValueError(
                "Case limit must be positive."
            )

        cases = cases[:args.limit]

    if args.config is not None:

        config = BenchmarkConfig.model_validate_json(
            args.config.read_text(
                encoding="utf-8"
            )
        )

    else:

        config = BenchmarkConfig()

    matcher_types = (
        list(MatcherType)
        if args.matcher == "all"
        else [
            MatcherType(
                args.matcher.upper()
            )
        ]
    )

    print(
        "Dataset:",
        dataset_path,
    )

    print(
        "Evaluation cases:",
        len(cases),
    )

    print(
        "Selected matchers:",
        ", ".join(
            matcher.value
            for matcher in matcher_types
        ),
    )

    evaluator = MatchingEvaluator(
        config=config
    )

    report = evaluator.run_benchmark(
        cases=cases,
        matcher_types=matcher_types,
    )

    print_summary(report)

    print_category_summary(report)

    print_error_summary(report)

    config_name = (
        args.config.stem
        if args.config is not None
        else "baseline"
    )

    suffix = (
        f"_limit{args.limit}"
        if args.limit is not None
        else ""
    )

    output_path = RESULTS_DIR / (
        f"{args.split}_"
        f"{config_name}_"
        f"{args.matcher}"
        f"{suffix}.json"
    )

    save_benchmark_report(
        report=report,
        output_path=output_path,
    )

    print(
        "\nReport saved to:",
        output_path,
    )


if __name__ == "__main__":

    main()