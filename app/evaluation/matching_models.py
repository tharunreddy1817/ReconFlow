from enum import Enum

from pydantic import (
    BaseModel,
    Field,
    model_validator,
)

from app.matching.models import (
    MatchMethod,
    MatchStatus,
)

from app.schemas.product import Product


class EvaluationCategory(str, Enum):

    EXACT_ID = "EXACT_ID"

    EXACT_DESCRIPTION = "EXACT_DESCRIPTION"

    FORMATTING_VARIATION = "FORMATTING_VARIATION"

    TYPOGRAPHICAL_ERROR = "TYPOGRAPHICAL_ERROR"

    WORD_REORDERING = "WORD_REORDERING"

    ABBREVIATION = "ABBREVIATION"

    SYNONYM = "SYNONYM"

    ADDITIONAL_WORDS = "ADDITIONAL_WORDS"

    NUMERIC_CONFLICT = "NUMERIC_CONFLICT"

    AMBIGUOUS_DESCRIPTION = "AMBIGUOUS_DESCRIPTION"

    UNAUTHORIZED_PRODUCT_ID = "UNAUTHORIZED_PRODUCT_ID"

    UNRELATED_PRODUCT = "UNRELATED_PRODUCT"


class DatasetSplit(str, Enum):

    CALIBRATION = "CALIBRATION"

    TEST = "TEST"


class MatcherType(str, Enum):

    EXACT = "EXACT"

    FUZZY = "FUZZY"

    SEMANTIC = "SEMANTIC"

    HYBRID = "HYBRID"


class MatchingEvaluationCase(BaseModel):

    case_id: str = Field(min_length=1)

    category: EvaluationCategory

    split: DatasetSplit

    query_description: str = Field(min_length=1)

    query_product_id: str | None = None

    unit_of_measure: str = "EA"

    candidate_products: list[Product] = Field(
        min_length=1
    )

    ground_truth_product_id: str | None = None

    expected_product_id: str | None = None

    expected_status: MatchStatus

    notes: str | None = None

    @model_validator(mode="after")
    def validate_ground_truth(self):

        candidate_ids = [
            product.product_id
            for product in self.candidate_products
        ]

        if len(candidate_ids) != len(set(candidate_ids)):

            raise ValueError(
                "Candidate catalog contains duplicate IDs."
            )

        if self.expected_status == MatchStatus.MATCHED:

            if self.expected_product_id is None:

                raise ValueError(
                    "Matched cases require an expected product ID."
                )

            if self.expected_product_id not in candidate_ids:

                raise ValueError(
                    "Expected product must exist in candidate catalog."
                )

            if (
                self.ground_truth_product_id
                != self.expected_product_id
            ):

                raise ValueError(
                    "Expected product must match ground truth."
                )

        elif self.expected_product_id is not None:

            raise ValueError(
                "Nonmatched cases cannot have an expected "
                "automatic product match."
            )

        return self


class MatchingEvaluationPrediction(BaseModel):

    case_id: str = Field(min_length=1)

    category: EvaluationCategory

    split: DatasetSplit

    matcher: MatcherType

    ground_truth_product_id: str | None = None

    expected_product_id: str | None = None

    predicted_product_id: str | None = None

    expected_status: MatchStatus

    predicted_status: MatchStatus

    matching_method: MatchMethod

    confidence: float = Field(
        ge=0,
        le=1,
    )

    latency_ms: float = Field(ge=0)

    reason: str

    decision_correct: bool

    product_correct: bool

    unsafe_acceptance: bool


class MatchingEvaluationMetrics(BaseModel):

    matcher: MatcherType

    total_cases: int = Field(ge=0)

    matchable_cases: int = Field(ge=0)

    nonmatchable_cases: int = Field(ge=0)

    true_positives: int = Field(ge=0)

    false_positives: int = Field(ge=0)

    false_negatives: int = Field(ge=0)

    true_negatives: int = Field(ge=0)

    correct_decisions: int = Field(ge=0)

    automatic_matches: int = Field(ge=0)

    manual_reviews: int = Field(ge=0)

    unmatched_cases: int = Field(ge=0)

    unsafe_acceptances: int = Field(ge=0)

    product_accuracy: float = Field(ge=0, le=1)

    decision_accuracy: float = Field(ge=0, le=1)

    precision: float = Field(ge=0, le=1)

    recall: float = Field(ge=0, le=1)

    f1_score: float = Field(ge=0, le=1)

    false_acceptance_rate: float = Field(ge=0, le=1)

    manual_review_rate: float = Field(ge=0, le=1)

    automation_rate: float = Field(ge=0, le=1)

    average_latency_ms: float = Field(ge=0)

    median_latency_ms: float = Field(ge=0)

    p95_latency_ms: float = Field(ge=0)

    total_latency_ms: float = Field(ge=0)