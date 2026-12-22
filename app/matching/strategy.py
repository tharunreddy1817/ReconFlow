from app.schemas.product import Product

from app.matching.config import (
    MatchingConfig,
    MatchingStrategy,
)

from app.matching.models import (
    MatchResult,
    MatchStatus,
)

from app.matching.exact_matcher import ExactMatcher

from app.matching.fuzzy_matcher import FuzzyMatcher

from app.matching.hybrid_matcher import HybridMatcher

from app.matching.semantic_matcher import EmbeddingModel


class ConfigurableMatcher:

    def __init__(
        self,
        products: list[Product],
        config: MatchingConfig | None = None,
        model: EmbeddingModel | None = None,
    ):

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

        self.config = (
            config.model_copy(deep=True)
            if config is not None
            else MatchingConfig()
        )

        self.exact_matcher = ExactMatcher(
            self.products
        )

        self.fuzzy_matcher: FuzzyMatcher | None = None

        self.hybrid_matcher: HybridMatcher | None = None

        if self.config.strategy == MatchingStrategy.FUZZY:

            self.fuzzy_matcher = FuzzyMatcher(
                products=self.products,

                match_threshold=(
                    self.config.fuzzy_match_threshold
                ),

                review_threshold=(
                    self.config.fuzzy_review_threshold
                ),

                ambiguity_margin=(
                    self.config.ambiguity_margin
                ),

                top_k=self.config.top_k,
            )

        elif self.config.strategy == MatchingStrategy.HYBRID:

            self.hybrid_matcher = HybridMatcher(
                products=self.products,

                fuzzy_weight=self.config.fuzzy_weight,

                semantic_weight=self.config.semantic_weight,

                match_threshold=(
                    self.config.hybrid_match_threshold
                ),

                review_threshold=(
                    self.config.hybrid_review_threshold
                ),

                ambiguity_margin=(
                    self.config.ambiguity_margin
                ),

                min_individual_score=(
                    self.config.min_individual_score
                ),

                top_k=self.config.top_k,

                model_name=self.config.model_name,

                model=model,
            )

    def match(
        self,
        description: str,
        product_id: str | None = None,
        unit_of_measure: str = "EA",
    ) -> MatchResult:

        # Hybrid matcher already implements exact-first
        # matching internally.
        if self.hybrid_matcher is not None:

            return self.hybrid_matcher.match(
                description=description,
                product_id=product_id,
                unit_of_measure=unit_of_measure,
            )

        # Stage 1: Exact matching
        exact_result = self.exact_matcher.match(
            description=description,
            product_id=product_id,
            unit_of_measure=unit_of_measure,
        )

        if self.config.strategy == MatchingStrategy.EXACT:

            return exact_result

        # Never override successful exact matches
        # or exact matching safety decisions.
        if exact_result.status in (
            MatchStatus.MATCHED,
            MatchStatus.REVIEW_REQUIRED,
        ):

            return exact_result

        # Stage 2: Fuzzy fallback
        if self.fuzzy_matcher is not None:

            return self.fuzzy_matcher.match(
                description=description,
                product_id=product_id,
                unit_of_measure=unit_of_measure,
            )

        raise RuntimeError(
            "Matching strategy was not initialized."
        )