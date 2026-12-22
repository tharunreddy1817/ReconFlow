import math

from enum import Enum
from pathlib import Path

from pydantic import (
    BaseModel,
    Field,
    model_validator,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]

PRODUCTION_CONFIG_PATH = (
    PROJECT_ROOT
    / "config"
    / "matching"
    / "production.json"
)

class MatchingStrategy(str, Enum):

    EXACT = "EXACT"

    FUZZY = "FUZZY"

    HYBRID = "HYBRID"


class MatchingConfig(BaseModel):

    strategy: MatchingStrategy = MatchingStrategy.FUZZY

    model_name: str = "all-MiniLM-L6-v2"

    fuzzy_match_threshold: float = Field(
        default=0.75,
        ge=0,
        le=1,
    )

    fuzzy_review_threshold: float = Field(
        default=0.65,
        ge=0,
        le=1,
    )

    hybrid_match_threshold: float = Field(
        default=0.75,
        ge=0,
        le=1,
    )

    hybrid_review_threshold: float = Field(
        default=0.60,
        ge=0,
        le=1,
    )

    fuzzy_weight: float = Field(
        default=0.60,
        ge=0,
        le=1,
    )

    semantic_weight: float = Field(
        default=0.40,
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

        if (
            self.fuzzy_review_threshold
            > self.fuzzy_match_threshold
        ):

            raise ValueError(
                "Invalid fuzzy matching thresholds."
            )

        if (
            self.hybrid_review_threshold
            > self.hybrid_match_threshold
        ):

            raise ValueError(
                "Invalid hybrid matching thresholds."
            )

        if not math.isclose(
            self.fuzzy_weight + self.semantic_weight,
            1.0,
            rel_tol=0.0,
            abs_tol=1e-9,
        ):

            raise ValueError(
                "Matching weights must sum to 1."
            )

        return self


def load_matching_config(
    path: str | Path,
) -> MatchingConfig:

    path = Path(path)

    if not path.is_file():

        raise FileNotFoundError(
            f"Matching configuration not found: {path}"
        )

    return MatchingConfig.model_validate_json(
        path.read_text(encoding="utf-8")
    )

def load_production_matching_config() -> MatchingConfig:

    return load_matching_config(
        PRODUCTION_CONFIG_PATH
    )

