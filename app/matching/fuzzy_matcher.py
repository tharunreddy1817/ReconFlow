import re

from rapidfuzz import fuzz

from app.schemas.product import Product

from app.matching.models import (
    MatchCandidate,
    MatchMethod,
    MatchResult,
    MatchStatus,
)

from app.matching.normalizer import (
    normalize_description,
    normalize_product_id,
    normalize_unit,
)


class FuzzyMatcher:

    def __init__(
        self,
        products: list[Product],
        match_threshold: float = 0.90,
        review_threshold: float = 0.65,
        ambiguity_margin: float = 0.05,
        top_k: int = 5,
    ):

        if not 0 <= review_threshold <= match_threshold <= 1:
            raise ValueError("Invalid matching thresholds.")

        if not 0 <= ambiguity_margin <= 1:
            raise ValueError("Invalid ambiguity margin.")

        if top_k < 2:
            raise ValueError("top_k must be at least 2.")

        self.products = products
        self.match_threshold = match_threshold
        self.review_threshold = review_threshold
        self.ambiguity_margin = ambiguity_margin
        self.top_k = top_k

    @staticmethod
    def calculate_similarity(
        first: str,
        second: str,
    ) -> float:

        first = normalize_description(first)
        second = normalize_description(second)

        if not first or not second:
            return 0.0

        ratio_score = fuzz.ratio(first, second)

        token_sort_score = fuzz.token_sort_ratio(
            first, second
        )

        token_set_score = fuzz.token_set_ratio(
            first, second
        )

        combined_score = (
            0.40 * ratio_score
            + 0.40 * token_sort_score
            + 0.20 * token_set_score
        )

        return combined_score / 100.0

    @staticmethod
    def extract_numeric_tokens(text: str) -> set[str]:

        normalized = normalize_description(text)

        return set(
            re.findall(
                r"\d+(?:\.\d+)?",
                normalized,
            )
        )

    @classmethod
    def has_numeric_conflict(
        cls,
        first: str,
        second: str,
    ) -> bool:

        first_numbers = cls.extract_numeric_tokens(first)
        second_numbers = cls.extract_numeric_tokens(second)

        return first_numbers != second_numbers

    def rank_candidates(
        self,
        description: str,
        unit_of_measure: str = "EA",
    ) -> list[MatchCandidate]:

        normalized_unit = normalize_unit(unit_of_measure)

        candidates = []

        if not normalize_description(description):
            return candidates

        for product in self.products:

            # Exclude incompatible units
            if normalize_unit(
                product.unit_of_measure
            ) != normalized_unit:
                continue

            score = self.calculate_similarity(
                description,
                product.product_name,
            )

            candidates.append(
                MatchCandidate(
                    product_id=product.product_id,
                    description=product.product_name,
                    score=score,
                    method=MatchMethod.FUZZY,
                )
            )

        candidates.sort(
            key=lambda candidate: (
                -candidate.score,
                candidate.product_id,
            )
        )

        return candidates[:self.top_k]

    def match(
        self,
        description: str,
        product_id: str | None = None,
        unit_of_measure: str = "EA",
    ) -> MatchResult:

        # Do not override explicitly provided product IDs
        if normalize_product_id(product_id) is not None:

            return MatchResult(
                query_description=description,
                query_product_id=product_id,
                status=MatchStatus.REVIEW_REQUIRED,
                method=MatchMethod.NONE,
                reason=(
                    "Explicit product IDs must be "
                    "resolved by the exact matcher."
                ),
            )

        candidates = self.rank_candidates(
            description=description,
            unit_of_measure=unit_of_measure,
        )

        # No eligible candidates
        if not candidates:

            return MatchResult(
                query_description=description,
                query_product_id=product_id,
                status=MatchStatus.UNMATCHED,
                method=MatchMethod.FUZZY,
                reason="No eligible fuzzy candidates found.",
            )

        best = candidates[0]

        # Low similarity
        if best.score < self.review_threshold:

            return MatchResult(
                query_description=description,
                query_product_id=product_id,
                status=MatchStatus.UNMATCHED,
                method=MatchMethod.FUZZY,
                confidence=best.score,
                candidates=candidates,
                reason="Fuzzy similarity below review threshold.",
            )

        # Detect conflicting numeric identifiers
        if self.has_numeric_conflict(
            description,
            best.description,
        ):

            return MatchResult(
                query_description=description,
                query_product_id=product_id,
                status=MatchStatus.REVIEW_REQUIRED,
                method=MatchMethod.FUZZY,
                confidence=best.score,
                candidates=candidates,
                reason="Potential numeric identifier conflict.",
            )

        # Detect ambiguous candidates
        if len(candidates) > 1:

            second_best = candidates[1]

            margin = best.score - second_best.score

            if margin <= self.ambiguity_margin:

                return MatchResult(
                    query_description=description,
                    query_product_id=product_id,
                    status=MatchStatus.REVIEW_REQUIRED,
                    method=MatchMethod.FUZZY,
                    confidence=best.score,
                    candidates=candidates,
                    reason="Multiple similarly ranked candidates.",
                )

        # High-confidence fuzzy match
        if best.score >= self.match_threshold:

            return MatchResult(
                query_description=description,
                query_product_id=product_id,
                status=MatchStatus.MATCHED,
                method=MatchMethod.FUZZY,
                matched_product_id=best.product_id,
                confidence=best.score,
                candidates=candidates,
                reason="Product matched using fuzzy similarity.",
            )

        # Moderate similarity
        return MatchResult(
            query_description=description,
            query_product_id=product_id,
            status=MatchStatus.REVIEW_REQUIRED,
            method=MatchMethod.FUZZY,
            confidence=best.score,
            candidates=candidates,
            reason="Fuzzy similarity requires manual review.",
        )