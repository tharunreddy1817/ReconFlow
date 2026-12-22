import math

from app.schemas.product import Product

from app.matching.models import (
    MatchCandidate,
    MatchMethod,
    MatchResult,
    MatchStatus,
)

from app.matching.normalizer import (
    normalize_description,
)

from app.matching.exact_matcher import ExactMatcher
from app.matching.fuzzy_matcher import FuzzyMatcher

from app.matching.semantic_matcher import (
    SemanticMatcher,
    EmbeddingModel,
)


class HybridMatcher:

    def __init__(
        self,
        products: list[Product],
        fuzzy_weight: float = 0.40,
        semantic_weight: float = 0.60,
        match_threshold: float = 0.85,
        review_threshold: float = 0.60,
        ambiguity_margin: float = 0.05,
        min_individual_score: float = 0.50,
        top_k: int = 5,
        model_name: str = "all-MiniLM-L6-v2",
        model: EmbeddingModel | None = None,
    ):

        # Validate weights
        if not 0 <= fuzzy_weight <= 1:
            raise ValueError("Invalid fuzzy weight.")

        if not 0 <= semantic_weight <= 1:
            raise ValueError("Invalid semantic weight.")

        if not math.isclose(
            fuzzy_weight + semantic_weight,
            1.0,
            abs_tol=1e-9,
        ):
            raise ValueError(
                "Matching weights must sum to 1."
            )

        # Validate thresholds
        if not 0 <= review_threshold <= match_threshold <= 1:
            raise ValueError("Invalid matching thresholds.")

        if not 0 <= ambiguity_margin <= 1:
            raise ValueError("Invalid ambiguity margin.")

        if not 0 <= min_individual_score <= 1:
            raise ValueError(
                "Invalid minimum individual score."
            )

        if top_k < 2:
            raise ValueError(
                "top_k must be at least 2."
            )

        self.products = [
            product.model_copy(deep=True)
            for product in products
        ]

        product_ids = [
            product.product_id
            for product in self.products
        ]

        if len(product_ids) != len(set(product_ids)):
            raise ValueError(
                "Product catalog contains duplicate IDs."
            )

        self.fuzzy_weight = fuzzy_weight
        self.semantic_weight = semantic_weight

        self.match_threshold = match_threshold
        self.review_threshold = review_threshold
        self.ambiguity_margin = ambiguity_margin

        self.min_individual_score = (
            min_individual_score
        )

        self.top_k = top_k

        self.model_name = model_name
        self.model = model

        # Retrieve all candidates before score fusion
        candidate_limit = max(
            len(self.products),
            2,
        )

        self.exact_matcher = ExactMatcher(
            self.products
        )

        self.fuzzy_matcher = FuzzyMatcher(
            self.products,
            top_k=candidate_limit,
        )

        # Lazy initialization of semantic matcher
        self._semantic_matcher: SemanticMatcher | None = None

    @property
    def semantic_matcher(self) -> SemanticMatcher:

        if self._semantic_matcher is None:

            self._semantic_matcher = SemanticMatcher(
                products=self.products,
                model_name=self.model_name,
                model=self.model,
                top_k=max(len(self.products), 2),
            )

        return self._semantic_matcher

    def calculate_hybrid_score(
        self,
        fuzzy_score: float,
        semantic_score: float,
    ) -> float:

        score = (
            self.fuzzy_weight * fuzzy_score
            + self.semantic_weight * semantic_score
        )

        return min(
            1.0,
            max(0.0, score),
        )

    def _rank_with_agreement(
        self,
        description: str,
        unit_of_measure: str = "EA",
    ) -> tuple[list[MatchCandidate], bool]:

        if not normalize_description(description):
            return [], False

        if not self.products:
            return [], False

        # Retrieve fuzzy scores
        fuzzy_candidates = (
            self.fuzzy_matcher.rank_candidates(
                description=description,
                unit_of_measure=unit_of_measure,
            )
        )

        # No products with compatible units
        if not fuzzy_candidates:
            return [], False

        # Retrieve semantic scores
        semantic_candidates = (
            self.semantic_matcher.rank_candidates(
                description=description,
                unit_of_measure=unit_of_measure,
            )
        )

        # Index semantic candidates by product ID
        semantic_by_id = {
            candidate.product_id: candidate
            for candidate in semantic_candidates
        }

        hybrid_candidates = []

        for fuzzy_candidate in fuzzy_candidates:

            product_id = fuzzy_candidate.product_id

            semantic_candidate = semantic_by_id.get(
                product_id
            )

            if semantic_candidate is None:
                raise RuntimeError(
                    "Semantic and fuzzy catalogs "
                    "are inconsistent."
                )

            fuzzy_score = fuzzy_candidate.score

            semantic_score = (
                semantic_candidate.score
            )

            hybrid_score = (
                self.calculate_hybrid_score(
                    fuzzy_score,
                    semantic_score,
                )
            )

            hybrid_candidates.append(
                MatchCandidate(
                    product_id=product_id,
                    description=(
                        fuzzy_candidate.description
                    ),
                    score=hybrid_score,
                    method=MatchMethod.HYBRID,
                    fuzzy_score=fuzzy_score,
                    semantic_score=semantic_score,
                )
            )

        hybrid_candidates.sort(
            key=lambda candidate: (
                -candidate.score,
                candidate.product_id,
            )
        )

        best_hybrid_id = (
            hybrid_candidates[0].product_id
        )

        # Both matchers should independently support
        # the same highest-ranked hybrid product.
        agreement = (
            bool(semantic_candidates)
            and fuzzy_candidates[0].product_id
            == semantic_candidates[0].product_id
            == best_hybrid_id
        )

        return (
            hybrid_candidates[:self.top_k],
            agreement,
        )

    def rank_candidates(
        self,
        description: str,
        unit_of_measure: str = "EA",
    ) -> list[MatchCandidate]:

        candidates, _ = self._rank_with_agreement(
            description=description,
            unit_of_measure=unit_of_measure,
        )

        return candidates

    def match(
        self,
        description: str,
        product_id: str | None = None,
        unit_of_measure: str = "EA",
    ) -> MatchResult:

        # Stage 1: Exact matching
        exact_result = self.exact_matcher.match(
            description=description,
            product_id=product_id,
            unit_of_measure=unit_of_measure,
        )

        if exact_result.status in (
            MatchStatus.MATCHED,
            MatchStatus.REVIEW_REQUIRED,
        ):

            return exact_result

        # Stage 2: Fuzzy and semantic score fusion
        candidates, agreement = (
            self._rank_with_agreement(
                description=description,
                unit_of_measure=unit_of_measure,
            )
        )

        if not candidates:

            return MatchResult(
                query_description=description,
                query_product_id=product_id,
                status=MatchStatus.UNMATCHED,
                method=MatchMethod.HYBRID,
                reason=(
                    "No eligible hybrid candidates found."
                ),
            )

        best = candidates[0]

        # Stage 3: Determine final matching decision
        status, reason = self._evaluate_candidate(
            description=description,
            candidates=candidates,
            agreement=agreement,
        )

        return MatchResult(
            query_description=description,
            query_product_id=product_id,
            status=status,
            method=MatchMethod.HYBRID,
            matched_product_id=(
                best.product_id
                if status == MatchStatus.MATCHED
                else None
            ),
            confidence=best.score,
            candidates=candidates,
            reason=reason,
        )

    def _evaluate_candidate(
        self,
        description: str,
        candidates: list[MatchCandidate],
        agreement: bool,
    ) -> tuple[MatchStatus, str]:

        best = candidates[0]

        # Low combined similarity
        if best.score < self.review_threshold:

            return (
                MatchStatus.UNMATCHED,
                "Hybrid similarity below review threshold.",
            )

        # Numeric identifier conflicts
        if FuzzyMatcher.has_numeric_conflict(
            description,
            best.description,
        ):

            return (
                MatchStatus.REVIEW_REQUIRED,
                "Potential numeric identifier conflict.",
            )

        # Ambiguous candidate ranking
        if len(candidates) > 1:

            margin = (
                best.score - candidates[1].score
            )

            if margin <= self.ambiguity_margin:

                return (
                    MatchStatus.REVIEW_REQUIRED,
                    "Multiple similarly ranked hybrid candidates.",
                )

        # Insufficient combined similarity
        if best.score < self.match_threshold:

            return (
                MatchStatus.REVIEW_REQUIRED,
                "Hybrid similarity requires manual review.",
            )

        # Ensure both matchers support the candidate
        if (
            best.fuzzy_score is None
            or best.semantic_score is None
            or best.fuzzy_score < self.min_individual_score
            or best.semantic_score < self.min_individual_score
        ):

            return (
                MatchStatus.REVIEW_REQUIRED,
                "Insufficient individual matcher support.",
            )

        # Fuzzy and semantic matchers disagree
        if not agreement:

            return (
                MatchStatus.REVIEW_REQUIRED,
                "Fuzzy and semantic matchers disagree.",
            )

        return (
            MatchStatus.MATCHED,
            "Product matched using hybrid similarity.",
        )