import json

from pathlib import Path
from time import perf_counter
from typing import cast

from pydantic import BaseModel, Field, model_validator

from sentence_transformers import SentenceTransformer

from app.matching.exact_matcher import ExactMatcher

from app.matching.fuzzy_matcher import FuzzyMatcher

from app.matching.semantic_matcher import (
    SemanticMatcher,
    EmbeddingModel,
)

from app.matching.hybrid_matcher import HybridMatcher

from app.matching.models import (
    MatchResult,
    MatchStatus,
)

from app.evaluation.matching_models import (
    DatasetSplit,
    MatcherType,
    MatchingEvaluationCase,
    MatchingEvaluationPrediction,
)

from app.evaluation.matching_metrics import (
    evaluate_prediction,
    calculate_metrics,
    calculate_category_metrics,
    get_incorrect_predictions,
    get_unsafe_predictions,
    get_missed_matches,
)

class BenchmarkConfig(BaseModel):

    model_name: str = "all-MiniLM-L6-v2"

    fuzzy_match_threshold: float = Field(
        default=0.90,
        ge=0,
        le=1,
    )

    fuzzy_review_threshold: float = Field(
        default=0.65,
        ge=0,
        le=1,
    )

    semantic_match_threshold: float = Field(
        default=0.85,
        ge=0,
        le=1,
    )

    semantic_review_threshold: float = Field(
        default=0.55,
        ge=0,
        le=1,
    )

    hybrid_match_threshold: float = Field(
        default=0.85,
        ge=0,
        le=1,
    )

    hybrid_review_threshold: float = Field(
        default=0.60,
        ge=0,
        le=1,
    )

    fuzzy_weight: float = Field(
        default=0.40,
        ge=0,
        le=1,
    )

    semantic_weight: float = Field(
        default=0.60,
        ge=0,
        le=1,
    )

    ambiguity_margin: float = Field(
        default=0.05,
        ge=0,
        le=1,
    )

    min_individual_score: float = Field(
        default=0.50,
        ge=0,
        le=1,
    )

    top_k: int = Field(
        default=5,
        ge=2,
    )

    @model_validator(mode="after")
    def validate_configuration(self):

        threshold_pairs = [
            (
                self.fuzzy_review_threshold,
                self.fuzzy_match_threshold,
            ),
            (
                self.semantic_review_threshold,
                self.semantic_match_threshold,
            ),
            (
                self.hybrid_review_threshold,
                self.hybrid_match_threshold,
            ),
        ]

        for review, match in threshold_pairs:

            if review > match:

                raise ValueError(
                    "Review threshold cannot exceed "
                    "match threshold."
                )

        if abs(
            self.fuzzy_weight
            + self.semantic_weight
            - 1.0
        ) > 1e-9:

            raise ValueError(
                "Hybrid weights must sum to 1."
            )

        return self

def load_evaluation_cases(
    path: Path,
    expected_split: DatasetSplit | None = None,
) -> list[MatchingEvaluationCase]:

    if not path.is_file():

        raise FileNotFoundError(
            f"Evaluation dataset not found: {path}"
        )

    with path.open(
        encoding="utf-8"
    ) as file:

        records = json.load(file)

    if not isinstance(records, list):

        raise ValueError(
            "Evaluation dataset must contain a list."
        )

    cases = [
        MatchingEvaluationCase.model_validate(record)
        for record in records
    ]

    if not cases:

        raise ValueError(
            "Evaluation dataset is empty."
        )

    case_ids = [
        case.case_id
        for case in cases
    ]

    if len(case_ids) != len(set(case_ids)):

        raise ValueError(
            "Duplicate evaluation case IDs."
        )

    if expected_split is not None:

        if any(
            case.split != expected_split
            for case in cases
        ):

            raise ValueError(
                "Dataset contains unexpected split values."
            )

    return cases

class MatchingEvaluator:

    def __init__(
        self,
        config: BenchmarkConfig | None = None,
        model: EmbeddingModel | None = None,
    ):

        self.config = (
            config
            if config is not None
            else BenchmarkConfig()
        )

        self.model = model

        self.model_initialization_ms = 0.0

    def initialize_model(
        self,
    ) -> EmbeddingModel:

        if self.model is not None:

            return self.model

        start = perf_counter()

        self.model = cast(
            EmbeddingModel,
            SentenceTransformer(
                self.config.model_name
            ),
        )

        self.model_initialization_ms = (
            perf_counter() - start
        ) * 1000

        return self.model

    def create_matcher(
        self,
        matcher_type: MatcherType,
        case: MatchingEvaluationCase,
    ) -> (
        ExactMatcher
        | FuzzyMatcher
        | SemanticMatcher
        | HybridMatcher
    ):

        products = case.candidate_products

        config = self.config

        if matcher_type == MatcherType.EXACT:

            return ExactMatcher(products)

        if matcher_type == MatcherType.FUZZY:

            return FuzzyMatcher(
                products=products,
                match_threshold=(
                    config.fuzzy_match_threshold
                ),
                review_threshold=(
                    config.fuzzy_review_threshold
                ),
                ambiguity_margin=(
                    config.ambiguity_margin
                ),
                top_k=config.top_k,
            )

        if matcher_type == MatcherType.SEMANTIC:

            return SemanticMatcher(
                products=products,
                model_name=config.model_name,
                model=self.initialize_model(),
                match_threshold=(
                    config.semantic_match_threshold
                ),
                review_threshold=(
                    config.semantic_review_threshold
                ),
                ambiguity_margin=(
                    config.ambiguity_margin
                ),
                top_k=config.top_k,
            )

        if matcher_type == MatcherType.HYBRID:

            return HybridMatcher(
                products=products,
                model_name=config.model_name,
                model=self.initialize_model(),
                fuzzy_weight=config.fuzzy_weight,
                semantic_weight=config.semantic_weight,
                match_threshold=(
                    config.hybrid_match_threshold
                ),
                review_threshold=(
                    config.hybrid_review_threshold
                ),
                ambiguity_margin=(
                    config.ambiguity_margin
                ),
                min_individual_score=(
                    config.min_individual_score
                ),
                top_k=config.top_k,
            )

        raise ValueError(
            f"Unsupported matcher: {matcher_type}"
        )

    def execute_match(
        self,
        case: MatchingEvaluationCase,
        matcher_type: MatcherType,
    ) -> MatchResult:

        arguments = {
            "description": case.query_description,
            "product_id": case.query_product_id,
            "unit_of_measure": case.unit_of_measure,
        }

        if matcher_type == MatcherType.HYBRID:

            matcher = self.create_matcher(
                matcher_type,
                case,
            )

            return matcher.match(
                description=case.query_description,
                product_id=case.query_product_id,
                unit_of_measure=case.unit_of_measure,
            )

        exact_matcher = ExactMatcher(
            case.candidate_products
        )

        exact_result = exact_matcher.match(
            description=case.query_description,
            product_id=case.query_product_id,
            unit_of_measure=case.unit_of_measure,
        )

        if matcher_type == MatcherType.EXACT:

            return exact_result

        if exact_result.status in (
            MatchStatus.MATCHED,
            MatchStatus.REVIEW_REQUIRED,
        ):

            return exact_result

        fallback_matcher = self.create_matcher(
            matcher_type,
            case,
        )

        return fallback_matcher.match(
            description=case.query_description,
            product_id=case.query_product_id,
            unit_of_measure=case.unit_of_measure,
        )

    def evaluate_case(
        self,
        case: MatchingEvaluationCase,
        matcher_type: MatcherType,
    ) -> MatchingEvaluationPrediction:

        start = perf_counter()

        result = self.execute_match(
            case=case,
            matcher_type=matcher_type,
        )

        latency_ms = (
            perf_counter() - start
        ) * 1000

        return evaluate_prediction(
            case=case,
            result=result,
            matcher=matcher_type,
            latency_ms=latency_ms,
        )

    def evaluate_matcher(
        self,
        cases: list[MatchingEvaluationCase],
        matcher_type: MatcherType,
        show_progress: bool = True,
    ) -> list[MatchingEvaluationPrediction]:

        if matcher_type in (
            MatcherType.SEMANTIC,
            MatcherType.HYBRID,
        ):

            self.initialize_model()

        predictions = []

        total = len(cases)

        for index, case in enumerate(
            cases,
            start=1,
        ):

            prediction = self.evaluate_case(
                case=case,
                matcher_type=matcher_type,
            )

            predictions.append(prediction)

            if show_progress and (
                index % 50 == 0
                or index == total
            ):

                print(
                    f"{matcher_type.value:<10} "
                    f"{index:>4}/{total} "
                    f"cases evaluated"
                )

        return predictions

    def build_matcher_report(
        self,
        predictions: list[
            MatchingEvaluationPrediction
        ],
        matcher_type: MatcherType,
    ) -> dict:

        metrics = calculate_metrics(
            predictions=predictions,
            matcher=matcher_type,
        )

        category_metrics = (
            calculate_category_metrics(
                predictions=predictions,
                matcher=matcher_type,
            )
        )

        incorrect = get_incorrect_predictions(
            predictions
        )

        unsafe = get_unsafe_predictions(
            predictions
        )

        missed = get_missed_matches(
            predictions
        )

        return {
            "matcher": matcher_type.value,

            "overall_metrics": metrics.model_dump(
                mode="json"
            ),

            "category_metrics": {
                category.value: values.model_dump(
                    mode="json"
                )
                for category, values
                in category_metrics.items()
            },

            "error_summary": {
                "incorrect_predictions": len(
                    incorrect
                ),

                "unsafe_predictions": len(
                    unsafe
                ),

                "missed_matches": len(
                    missed
                ),
            },

            "incorrect_predictions": [
                prediction.model_dump(mode="json")
                for prediction in incorrect
            ],

            "unsafe_predictions": [
                prediction.model_dump(mode="json")
                for prediction in unsafe
            ],

            "missed_matches": [
                prediction.model_dump(mode="json")
                for prediction in missed
            ],

            "predictions": [
                prediction.model_dump(mode="json")
                for prediction in predictions
            ],
        }

    def run_benchmark(
        self,
        cases: list[MatchingEvaluationCase],
        matcher_types: list[MatcherType] | None = None,
        show_progress: bool = True,
    ) -> dict:

        if not cases:

            raise ValueError(
                "Cannot benchmark an empty dataset."
            )

        selected_matchers = (
            list(MatcherType)
            if matcher_types is None
            else matcher_types
        )

        if not selected_matchers:

            raise ValueError(
                "No matchers selected."
            )

        splits = {
            case.split
            for case in cases
        }

        if len(splits) != 1:

            raise ValueError(
                "Benchmark cases must belong "
                "to a single dataset split."
            )

        reports = {}

        benchmark_start = perf_counter()

        for matcher_type in selected_matchers:

            if show_progress:

                print(
                    f"\nEvaluating "
                    f"{matcher_type.value} matcher"
                )

                print("-" * 60)

            matcher_start = perf_counter()

            predictions = self.evaluate_matcher(
                cases=cases,
                matcher_type=matcher_type,
                show_progress=show_progress,
            )

            report = self.build_matcher_report(
                predictions=predictions,
                matcher_type=matcher_type,
            )

            report["wall_time_ms"] = (
                perf_counter() - matcher_start
            ) * 1000

            reports[matcher_type.value] = report

        total_time_ms = (
            perf_counter() - benchmark_start
        ) * 1000

        return {
            "dataset_split": cases[0].split.value,

            "total_cases": len(cases),

            "configuration": self.config.model_dump(
                mode="json"
            ),

            "model_initialization_ms": (
                self.model_initialization_ms
            ),

            "benchmark_wall_time_ms": total_time_ms,

            "matchers": reports,
        }

def save_benchmark_report(
    report: dict,
    output_path: Path,
) -> None:

    output_path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    with output_path.open(
        "w",
        encoding="utf-8",
    ) as file:

        json.dump(
            report,
            file,
            indent=4,
            ensure_ascii=False,
        )

