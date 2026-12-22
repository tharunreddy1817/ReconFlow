import json

from itertools import product
from pathlib import Path
from time import perf_counter
from typing import cast

import numpy as np

from sentence_transformers import SentenceTransformer

from app.matching.semantic_matcher import EmbeddingModel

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

from app.evaluation.matching_metrics import (
    calculate_metrics,
)


DATASET_PATH = Path(
    "data/evaluation/matching/calibration.json"
)

RESULTS_DIR = Path(
    "data/results/matching"
)

FUZZY_THRESHOLDS = [
    0.70, 0.75, 0.80, 0.85, 0.90
]

SEMANTIC_THRESHOLDS = [
    0.65, 0.70, 0.75, 0.80, 0.85
]

HYBRID_THRESHOLDS = [
    0.65, 0.70, 0.75, 0.80, 0.85
]

FUZZY_WEIGHTS = [
    0.20, 0.30, 0.40, 0.50, 0.60
]

AMBIGUITY_MARGINS = [
    0.02, 0.03, 0.05
]

MIN_INDIVIDUAL_SCORES = [
    0.40, 0.50
]

class CachedEmbeddingModel:

    def __init__(
        self,
        model: EmbeddingModel,
    ):

        self.model = model

        self.cache: dict[
            tuple[str, bool],
            np.ndarray
        ] = {}

        self.cache_hits = 0

        self.cache_misses = 0

    def encode(
        self,
        sentences: list[str],
        *,
        normalize_embeddings: bool = True,
        convert_to_numpy: bool = True,
        show_progress_bar: bool = False,
    ) -> np.ndarray:

        missing = []

        seen = set()

        for sentence in sentences:

            key = (
                sentence,
                normalize_embeddings,
            )

            if key in self.cache:

                self.cache_hits += 1

            elif key not in seen:

                missing.append(sentence)

                seen.add(key)

                self.cache_misses += 1

        if missing:

            embeddings = self.model.encode(
                missing,
                normalize_embeddings=normalize_embeddings,
                convert_to_numpy=True,
                show_progress_bar=show_progress_bar,
            )

            for sentence, embedding in zip(
                missing,
                embeddings,
            ):

                key = (
                    sentence,
                    normalize_embeddings,
                )

                self.cache[key] = np.asarray(
                    embedding,
                    dtype=np.float32,
                ).copy()

        if not sentences:

            return np.empty(
                (0, 0),
                dtype=np.float32,
            )

        return np.stack([
            self.cache[
                (
                    sentence,
                    normalize_embeddings,
                )
            ]
            for sentence in sentences
        ])

    def get_statistics(self) -> dict:

        total = (
            self.cache_hits
            + self.cache_misses
        )

        return {
            "cached_embeddings": len(self.cache),

            "cache_hits": self.cache_hits,

            "cache_misses": self.cache_misses,

            "cache_hit_rate": (
                self.cache_hits / total
                if total > 0
                else 0.0
            ),
        }


def generate_configurations(
    matcher_type: MatcherType,
) -> list[BenchmarkConfig]:

    baseline = BenchmarkConfig()

    configurations = []

    if matcher_type == MatcherType.FUZZY:

        for threshold, margin in product(
            FUZZY_THRESHOLDS,
            AMBIGUITY_MARGINS,
        ):

            configurations.append(
                BenchmarkConfig.model_validate({
                    **baseline.model_dump(),

                    "fuzzy_match_threshold": threshold,

                    "ambiguity_margin": margin,
                })
            )

    elif matcher_type == MatcherType.SEMANTIC:

        for threshold, margin in product(
            SEMANTIC_THRESHOLDS,
            AMBIGUITY_MARGINS,
        ):

            configurations.append(
                BenchmarkConfig.model_validate({
                    **baseline.model_dump(),

                    "semantic_match_threshold": threshold,

                    "ambiguity_margin": margin,
                })
            )

    elif matcher_type == MatcherType.HYBRID:

        for (
            threshold,
            fuzzy_weight,
            margin,
            min_score,
        ) in product(
            HYBRID_THRESHOLDS,
            FUZZY_WEIGHTS,
            AMBIGUITY_MARGINS,
            MIN_INDIVIDUAL_SCORES,
        ):

            configurations.append(
                BenchmarkConfig.model_validate({
                    **baseline.model_dump(),

                    "hybrid_match_threshold": threshold,

                    "fuzzy_weight": fuzzy_weight,

                    "semantic_weight": round(
                        1.0 - fuzzy_weight,
                        10,
                    ),

                    "ambiguity_margin": margin,

                    "min_individual_score": min_score,
                })
            )

    else:

        raise ValueError(
            f"Cannot calibrate {matcher_type.value}"
        )

    return configurations

def configuration_distance(
    config: BenchmarkConfig,
) -> float:

    baseline = BenchmarkConfig()

    fields = [
        "fuzzy_match_threshold",
        "semantic_match_threshold",
        "hybrid_match_threshold",
        "fuzzy_weight",
        "ambiguity_margin",
        "min_individual_score",
    ]

    return sum(
        abs(
            getattr(config, field)
            - getattr(baseline, field)
        )
        for field in fields
    )

def configuration_rank(
    result: dict,
) -> tuple:

    metrics = result["metrics"]

    return (
        -metrics["unsafe_acceptances"],

        metrics["true_positives"],

        metrics["decision_accuracy"],

        -metrics["manual_review_rate"],

        -result["baseline_distance"],
    )

def calibrate_matcher(
    cases,
    matcher_type: MatcherType,
    model: EmbeddingModel | None = None,
) -> dict:

    configurations = generate_configurations(
        matcher_type
    )

    results = []

    start = perf_counter()

    print(
        f"\nCALIBRATING {matcher_type.value}"
    )

    print("=" * 75)

    print(
        "Configurations:",
        len(configurations),
    )

    for index, config in enumerate(
        configurations,
        start=1,
    ):

        evaluator = MatchingEvaluator(
            config=config,
            model=model,
        )

        predictions = evaluator.evaluate_matcher(
            cases=cases,
            matcher_type=matcher_type,
            show_progress=False,
        )

        metrics = calculate_metrics(
            predictions=predictions,
            matcher=matcher_type,
        )

        result = {
            "configuration": config.model_dump(
                mode="json"
            ),

            "metrics": metrics.model_dump(
                mode="json"
            ),

            "baseline_distance": (
                configuration_distance(config)
            ),
        }

        results.append(result)

        if (
            index % 10 == 0
            or index == len(configurations)
        ):

            best_so_far = max(
                results,
                key=configuration_rank,
            )

            best_metrics = best_so_far["metrics"]

            print(
                f"{index:>3}/{len(configurations)} "
                f"| Best recall: "
                f"{best_metrics['recall']:.2%} "
                f"| Unsafe: "
                f"{best_metrics['unsafe_acceptances']}"
            )

    ranked_results = sorted(
        results,
        key=configuration_rank,
        reverse=True,
    )

    safe_results = [
        result
        for result in ranked_results
        if result["metrics"]["unsafe_acceptances"] == 0
    ]

    if not safe_results:

        raise RuntimeError(
            f"No safe configuration found "
            f"for {matcher_type.value}."
        )

    best_result = safe_results[0]

    return {
        "matcher": matcher_type.value,

        "total_configurations": len(configurations),

        "safe_configurations": len(safe_results),

        "unsafe_configurations": (
            len(configurations)
            - len(safe_results)
        ),

        "best_configuration": (
            best_result["configuration"]
        ),

        "best_metrics": best_result["metrics"],

        "elapsed_seconds": (
            perf_counter() - start
        ),

        "ranked_results": ranked_results,
    }

def print_calibration_summary(
    report: dict,
) -> None:

    print(
        f"\nBEST {report['matcher']} CONFIGURATION"
    )

    print("=" * 75)

    print(
        "Total configurations:",
        report["total_configurations"],
    )

    print(
        "Safe configurations:",
        report["safe_configurations"],
    )

    print(
        "Unsafe configurations:",
        report["unsafe_configurations"],
    )

    config = report["best_configuration"]

    baseline = BenchmarkConfig().model_dump()

    print("\nChanged parameters:")

    changed = False

    for key, value in config.items():

        if value != baseline[key]:

            changed = True

            print(
                f"  {key}: "
                f"{baseline[key]} -> {value}"
            )

    if not changed:

        print("  No changes from baseline.")

    metrics = report["best_metrics"]

    print("\nPerformance:")

    print(
        "  Correct matches:",
        metrics["true_positives"],
    )

    print(
        "  Missed matches:",
        metrics["false_negatives"],
    )

    print(
        "  Unsafe matches:",
        metrics["unsafe_acceptances"],
    )

    for metric in [
        "precision",
        "recall",
        "f1_score",
        "decision_accuracy",
        "false_acceptance_rate",
        "manual_review_rate",
        "automation_rate",
    ]:

        print(
            f"  {metric:<25}"
            f"{metrics[metric]:.2%}"
        )

    print(
        "\nCalibration time:",
        f"{report['elapsed_seconds']:.2f} seconds",
    )

def print_baseline_comparison(
    reports: dict,
) -> None:

    baseline_path = (
        RESULTS_DIR
        / "calibration_baseline_all.json"
    )

    if not baseline_path.exists():

        print("Baseline report not found.")

        return

    with baseline_path.open(
        encoding="utf-8"
    ) as file:

        baseline = json.load(file)

    print("\nBASELINE VS CALIBRATED PERFORMANCE")

    print("=" * 100)

    print(
        f"{'Matcher':<12}"
        f"{'Old Recall':>14}"
        f"{'New Recall':>14}"
        f"{'Gain (pp)':>12}"
        f"{'Old F1':>12}"
        f"{'New F1':>12}"
        f"{'Unsafe':>10}"
    )

    for matcher, report in reports.items():

        old = baseline["matchers"][matcher][
            "overall_metrics"
        ]

        new = report["best_metrics"]

        gain = (
            new["recall"]
            - old["recall"]
        ) * 100

        print(
            f"{matcher:<12}"
            f"{old['recall']:>14.2%}"
            f"{new['recall']:>14.2%}"
            f"{gain:>+12.2f}"
            f"{old['f1_score']:>12.2%}"
            f"{new['f1_score']:>12.2%}"
            f"{new['unsafe_acceptances']:>10}"
        )

def main() -> None:

    start = perf_counter()

    cases = load_evaluation_cases(
        path=DATASET_PATH,
        expected_split=DatasetSplit.CALIBRATION,
    )

    RESULTS_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    print("RECONFLOW MATCHING CALIBRATION")

    print("=" * 75)

    print("Calibration cases:", len(cases))

    print("\nInitializing embedding model...")

    baseline = BenchmarkConfig()

    base_model = cast(
        EmbeddingModel,
        SentenceTransformer(
            baseline.model_name
        ),
    )

    cached_model = CachedEmbeddingModel(
        base_model
    )

    reports = {}

    for matcher_type in [
        MatcherType.FUZZY,
        MatcherType.SEMANTIC,
        MatcherType.HYBRID,
    ]:

        report = calibrate_matcher(
            cases=cases,
            matcher_type=matcher_type,
            model=cached_model,
        )

        reports[matcher_type.value] = report

        print_calibration_summary(report)

        matcher_name = matcher_type.value.lower()

        save_benchmark_report(
            report=report,
            output_path=(
                RESULTS_DIR
                / f"calibration_search_{matcher_name}.json"
            ),
        )

        save_benchmark_report(
            report=report["best_configuration"],
            output_path=(
                RESULTS_DIR
                / f"calibrated_{matcher_name}.json"
            ),
        )

    print_baseline_comparison(reports)

    cache_stats = cached_model.get_statistics()

    print("\nEMBEDDING CACHE STATISTICS")

    print("=" * 75)

    print(
        json.dumps(
            cache_stats,
            indent=4,
        )
    )

    elapsed = perf_counter() - start

    summary = {
        "dataset_split": "CALIBRATION",

        "total_cases": len(cases),

        "total_configurations": sum(
            report["total_configurations"]
            for report in reports.values()
        ),

        "total_matching_decisions": (
            len(cases)
            * sum(
                report["total_configurations"]
                for report in reports.values()
            )
        ),

        "embedding_cache": cache_stats,

        "elapsed_seconds": elapsed,

        "matchers": {
            matcher: {
                "best_configuration": (
                    report["best_configuration"]
                ),

                "best_metrics": (
                    report["best_metrics"]
                ),

                "safe_configurations": (
                    report["safe_configurations"]
                ),
            }
            for matcher, report in reports.items()
        },
    }

    save_benchmark_report(
        report=summary,
        output_path=(
            RESULTS_DIR
            / "calibration_summary.json"
        ),
    )

    print(
        "\nTotal calibration time:",
        f"{elapsed:.2f} seconds",
    )

    print(
        "Reports saved to:",
        RESULTS_DIR,
    )


if __name__ == "__main__":

    main()