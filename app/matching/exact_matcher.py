from app.schemas.product import Product
from app.matching.fuzzy_matcher import FuzzyMatcher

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
    normalize_product_aliases,
)


class ExactMatcher:

    def __init__(self, products: list[Product]):
        self.products = products

    def match(
        self,
        description: str,
        product_id: str | None = None,
        unit_of_measure: str = "EA",
    ) -> MatchResult:

        normalized_id = normalize_product_id(product_id)

        normalized_description = normalize_description(
            description
        )

        normalized_unit = normalize_unit(unit_of_measure)

        # Stage 1: Exact product ID matching
        if normalized_id is not None:

            id_matches = [
                product
                for product in self.products
                if normalize_product_id(product.product_id)
                == normalized_id
            ]

            if id_matches:
                return self._build_result(
                    description=description,
                    product_id=product_id,
                    products=id_matches,
                    method=MatchMethod.EXACT_ID,
                    unit_of_measure=normalized_unit,
                )

            return MatchResult(
                query_description=description,
                query_product_id=product_id,
                status=MatchStatus.REVIEW_REQUIRED,
                method=MatchMethod.NONE,
                reason="Provided product ID was not found.",
            )

        # Stage 2: Exact normalized description matching
        description_matches = []

        if normalized_description:

            for product in self.products:

                normalized_product_name = normalize_description(
                    product.product_name
                )

                if normalized_description == normalized_product_name:
                    description_matches.append(product)

        if description_matches:
            return self._build_result(
                description=description,
                product_id=product_id,
                products=description_matches,
                method=MatchMethod.EXACT_DESCRIPTION,
                unit_of_measure=normalized_unit,
            )

        # Stage 3: No exact match
        return MatchResult(
            query_description=description,
            query_product_id=product_id,
            status=MatchStatus.UNMATCHED,
            method=MatchMethod.NONE,
            reason="No exact product match found.",
        )

    def _build_result(
        self,
        description: str,
        product_id: str | None,
        products: list[Product],
        method: MatchMethod,
        unit_of_measure: str,
    ) -> MatchResult:

        candidates = [
            MatchCandidate(
                product_id=product.product_id,
                description=product.product_name,
                score=1.0,
                method=method,
            )
            for product in products
        ]

        # Multiple exact matches are ambiguous
        if len(products) > 1:
            return MatchResult(
                query_description=description,
                query_product_id=product_id,
                status=MatchStatus.REVIEW_REQUIRED,
                method=method,
                candidates=candidates,
                reason="Multiple exact product matches found.",
            )

        product = products[0]

        # Validate description consistency for explicit IDs
        if method == MatchMethod.EXACT_ID:

            normalized_query = normalize_product_aliases(
                description
            )

            normalized_name = normalize_product_aliases(
                product.product_name
            )

            if normalized_query and normalized_name:

                numeric_conflict = (
                    FuzzyMatcher.has_numeric_conflict(
                        description,
                        product.product_name,
                    )
                )

                contradictory_description = any(
                    other.product_id != product.product_id
                    and normalize_product_aliases(
                        other.product_name
                    ) == normalized_query
                    for other in self.products
                )

                similarity = (
                    FuzzyMatcher.calculate_similarity(
                        normalized_query,
                        normalized_name,
                    )
                )

                if (
                    numeric_conflict
                    or contradictory_description
                    or similarity < 0.50
                ):

                    return MatchResult(
                        query_description=description,
                        query_product_id=product_id,
                        status=MatchStatus.REVIEW_REQUIRED,
                        method=method,
                        candidates=candidates,
                        reason=(
                            "Provided product ID conflicts "
                            "with the product description."
                        ),
                    )

        # Validate unit of measure
        if normalize_unit(product.unit_of_measure) != unit_of_measure:

            return MatchResult(
                query_description=description,
                query_product_id=product_id,
                status=MatchStatus.REVIEW_REQUIRED,
                method=method,
                candidates=candidates,
                reason="Product matched but unit of measure differs.",
            )

        # Successful exact match
        return MatchResult(
            query_description=description,
            query_product_id=product_id,
            status=MatchStatus.MATCHED,
            method=method,
            matched_product_id=product.product_id,
            confidence=1.0,
            candidates=candidates,
            reason=f"Product matched using {method.value}.",
        )