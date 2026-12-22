from enum import Enum

from pydantic import BaseModel, Field


class MatchMethod(str, Enum):
    EXACT_ID = "EXACT_ID"
    EXACT_DESCRIPTION = "EXACT_DESCRIPTION"
    FUZZY = "FUZZY"
    SEMANTIC = "SEMANTIC"
    HYBRID = "HYBRID"
    NONE = "NONE"


class MatchStatus(str, Enum):
    MATCHED = "MATCHED"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"
    UNMATCHED = "UNMATCHED"


class MatchCandidate(BaseModel):

    product_id: str
    description: str

    score: float = Field(ge=0, le=1)

    method: MatchMethod

    fuzzy_score: float | None = Field(
        default=None,
        ge=0,
        le=1,
    )

    semantic_score: float | None = Field(
        default=None,
        ge=0,
        le=1,
    )


class MatchResult(BaseModel):
    query_description: str
    query_product_id: str | None = None

    status: MatchStatus
    method: MatchMethod

    matched_product_id: str | None = None

    confidence: float = Field(default=0.0, ge=0, le=1)

    candidates: list[MatchCandidate] = Field(
        default_factory=list
    )

    reason: str