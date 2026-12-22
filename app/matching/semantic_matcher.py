from typing import Protocol, cast

import numpy as np
from sentence_transformers import SentenceTransformer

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

from app.matching.fuzzy_matcher import FuzzyMatcher


class EmbeddingModel(Protocol):

    def encode(
        self,
        sentences: list[str],
        *,
        normalize_embeddings: bool,
        convert_to_numpy: bool,
        show_progress_bar: bool,
    ) -> np.ndarray:
        ...


class SemanticMatcher:

    def __init__(
        self,
        products: list[Product],
        model_name: str = "all-MiniLM-L6-v2",
        match_threshold: float = 0.85,
        review_threshold: float = 0.55,
        ambiguity_margin: float = 0.05,
        top_k: int = 5,
        model: EmbeddingModel | None = None,
    ):

        if not 0 <= review_threshold <= match_threshold <= 1:
            raise ValueError("Invalid matching thresholds.")

        if not 0 <= ambiguity_margin <= 1:
            raise ValueError("Invalid ambiguity margin.")

        if top_k < 2:
            raise ValueError("top_k must be at least 2.")

        self.products = list(products)

        self.model_name = model_name
        self.match_threshold = match_threshold
        self.review_threshold = review_threshold
        self.ambiguity_margin = ambiguity_margin
        self.top_k = top_k

        self.model: EmbeddingModel = (
            model
            if model is not None
            else cast(
                EmbeddingModel,
                SentenceTransformer(model_name),
            )
        )

        # Generate catalog embeddings once
        self.catalog_embeddings = (
            self._build_catalog_embeddings()
        )

    def _encode(
        self,
        descriptions: list[str],
    ) -> np.ndarray:

        embeddings = self.model.encode(
            descriptions,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        )

        return np.asarray(
            embeddings,
            dtype=np.float32,
        )

    def _build_catalog_embeddings(self) -> np.ndarray:

        if not self.products:
            return np.empty(
                (0, 0),
                dtype=np.float32,
            )

        descriptions = [
            normalize_description(
                product.product_name
            )
            for product in self.products
        ]

        return self._encode(descriptions)

    def calculate_similarity(
        self,
        first: str,
        second: str,
    ) -> float:

        first = normalize_description(first)
        second = normalize_description(second)

        if not first or not second:
            return 0.0

        embeddings = self._encode(
            [first, second]
        )

        similarity = np.dot(
            embeddings[0],
            embeddings[1],
        )

        return float(
            np.clip(similarity, 0.0, 1.0)
        )

    def rank_candidates(
        self,
        description: str,
        unit_of_measure: str = "EA",
    ) -> list[MatchCandidate]:

        normalized_description = (
            normalize_description(description)
        )

        normalized_unit = normalize_unit(
            unit_of_measure
        )

        if not normalized_description:
            return []

        if not self.products:
            return []

        # Identify products with compatible units
        eligible_indices = [
            index
            for index, product in enumerate(self.products)
            if normalize_unit(
                product.unit_of_measure
            ) == normalized_unit
        ]

        if not eligible_indices:
            return []

        # Encode only the incoming query
        query_embedding = self._encode(
            [normalized_description]
        )[0]

        # Retrieve cached eligible product embeddings
        eligible_embeddings = (
            self.catalog_embeddings[eligible_indices]
        )

        # Dot product equals cosine similarity
        # because embeddings are normalized
        similarities = (
            eligible_embeddings @ query_embedding
        )

        similarities = np.clip(
            similarities,
            0.0,
            1.0,
        )

        candidates = []

        for index, score in zip(
            eligible_indices,
            similarities,
        ):

            product = self.products[index]

            candidates.append(
                MatchCandidate(
                    product_id=product.product_id,
                    description=product.product_name,
                    score=float(score),
                    method=MatchMethod.SEMANTIC,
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

        # Explicit IDs must be handled by ExactMatcher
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
                method=MatchMethod.SEMANTIC,
                reason=(
                    "No eligible semantic candidates found."
                ),
            )

        best = candidates[0]

        # Low semantic similarity
        if best.score < self.review_threshold:

            return MatchResult(
                query_description=description,
                query_product_id=product_id,
                status=MatchStatus.UNMATCHED,
                method=MatchMethod.SEMANTIC,
                confidence=best.score,
                candidates=candidates,
                reason=(
                    "Semantic similarity below "
                    "review threshold."
                ),
            )

        # Reuse numeric validation from fuzzy matcher
        if FuzzyMatcher.has_numeric_conflict(
            description,
            best.description,
        ):

            return MatchResult(
                query_description=description,
                query_product_id=product_id,
                status=MatchStatus.REVIEW_REQUIRED,
                method=MatchMethod.SEMANTIC,
                confidence=best.score,
                candidates=candidates,
                reason=(
                    "Potential numeric identifier conflict."
                ),
            )

        # Check ambiguity between top candidates
        if len(candidates) > 1:

            second_best = candidates[1]

            margin = best.score - second_best.score

            if margin <= self.ambiguity_margin:

                return MatchResult(
                    query_description=description,
                    query_product_id=product_id,
                    status=MatchStatus.REVIEW_REQUIRED,
                    method=MatchMethod.SEMANTIC,
                    confidence=best.score,
                    candidates=candidates,
                    reason=(
                        "Multiple similarly ranked "
                        "semantic candidates."
                    ),
                )

        # High semantic similarity
        if best.score >= self.match_threshold:

            return MatchResult(
                query_description=description,
                query_product_id=product_id,
                status=MatchStatus.MATCHED,
                method=MatchMethod.SEMANTIC,
                matched_product_id=best.product_id,
                confidence=best.score,
                candidates=candidates,
                reason=(
                    "Product matched using "
                    "semantic similarity."
                ),
            )

        # Moderate semantic similarity
        return MatchResult(
            query_description=description,
            query_product_id=product_id,
            status=MatchStatus.REVIEW_REQUIRED,
            method=MatchMethod.SEMANTIC,
            confidence=best.score,
            candidates=candidates,
            reason=(
                "Semantic similarity requires manual review."
            ),
        )