import numpy as np
import pytest

from app.schemas.product import Product

from app.matching import (
    HybridMatcher,
    MatchMethod,
    MatchStatus,
)


class FakeEmbeddingModel:

    def __init__(self):

        self.encode_calls = 0

        self.vectors = {
            "wireless keyboard": [1.0, 0.0, 0.0],
            "wireles keyboard": [0.99, 0.01, 0.0],
            "cordless keyboard": [0.98, 0.1, 0.0],
            "wireless mouse": [0.0, 1.0, 0.0],
            "usb flash drive": [0.0, 0.0, 1.0],
            "usb memory stick": [0.0, 0.1, 0.98],
            "samsung ssd 500gb": [0.0, 0.0, 1.0],
            "samsung ssd 250gb": [0.0, 0.1, 0.98],
            "industrial water pump": [-1.0, -1.0, -1.0],
            "wireless keybord": [0.0, 1.0, 0.0],
        }

    def encode(
        self,
        sentences: list[str],
        *,
        normalize_embeddings: bool = True,
        convert_to_numpy: bool = True,
        show_progress_bar: bool = False,
    ) -> np.ndarray:

        self.encode_calls += 1

        embeddings = np.array(
            [
                self.vectors.get(
                    sentence,
                    [0.0, 0.0, 0.0],
                )
                for sentence in sentences
            ],
            dtype=np.float32,
        )

        if normalize_embeddings:

            norms = np.linalg.norm(
                embeddings,
                axis=1,
                keepdims=True,
            )

            embeddings = embeddings / np.maximum(
                norms,
                1e-12,
            )

        return embeddings


@pytest.fixture
def products():

    return [
        Product(
            product_id="P001",
            sku="SKU-001",
            product_name="Wireless Keyboard",
            unit_price_cents=2999,
        ),
        Product(
            product_id="P002",
            sku="SKU-002",
            product_name="Wireless Mouse",
            unit_price_cents=1999,
        ),
        Product(
            product_id="P003",
            sku="SKU-003",
            product_name="USB Flash Drive",
            unit_price_cents=1499,
        ),
    ]


@pytest.fixture
def model():

    return FakeEmbeddingModel()


@pytest.fixture
def matcher(products, model):

    return HybridMatcher(
        products,
        model=model,
    )


def test_hybrid_score(matcher):

    score = matcher.calculate_hybrid_score(
        fuzzy_score=0.8,
        semantic_score=0.9,
    )

    assert score == pytest.approx(0.86)


def test_custom_weights(products, model):

    matcher = HybridMatcher(
        products,
        fuzzy_weight=0.7,
        semantic_weight=0.3,
        model=model,
    )

    score = matcher.calculate_hybrid_score(
        fuzzy_score=0.8,
        semantic_score=0.9,
    )

    assert score == pytest.approx(0.83)


def test_exact_id_priority(matcher):

    result = matcher.match(
        description="Wireless Keyboard",
        product_id="P001",
    )

    assert result.status == MatchStatus.MATCHED
    assert result.method == MatchMethod.EXACT_ID
    assert result.matched_product_id == "P001"


def test_exact_description_priority(matcher):

    result = matcher.match(
        "Wireless Keyboard"
    )

    assert result.status == MatchStatus.MATCHED

    assert (
        result.method
        == MatchMethod.EXACT_DESCRIPTION
    )


def test_invalid_explicit_id(matcher):

    result = matcher.match(
        description="Wireless Keyboard",
        product_id="P999",
    )

    assert result.status == MatchStatus.REVIEW_REQUIRED
    assert result.matched_product_id is None


def test_exact_match_skips_semantic_model(
    matcher,
    model,
):

    matcher.match(
        description="Wireless Keyboard",
        product_id="P001",
    )

    matcher.match("Wireless Mouse")

    assert model.encode_calls == 0
    assert matcher._semantic_matcher is None


def test_invalid_id_skips_semantic_model(
    matcher,
    model,
):

    matcher.match(
        description="Wireless Keyboard",
        product_id="P999",
    )

    assert model.encode_calls == 0


def test_lazy_semantic_initialization(
    matcher,
    model,
):

    assert matcher._semantic_matcher is None

    matcher.match("Wireles Keyboard")

    assert matcher._semantic_matcher is not None

    # One catalog encoding + one query encoding
    assert model.encode_calls == 2


def test_semantic_model_reused(matcher, model):

    matcher.match("Wireles Keyboard")

    first_instance = matcher._semantic_matcher

    matcher.match("Cordless Keyboard")

    assert matcher._semantic_matcher is first_instance

    # One catalog encoding + two query encodings
    assert model.encode_calls == 3


def test_hybrid_typo_match(matcher):

    result = matcher.match(
        "Wireles Keyboard"
    )

    assert result.status == MatchStatus.MATCHED
    assert result.method == MatchMethod.HYBRID
    assert result.matched_product_id == "P001"
    assert result.confidence >= 0.85


def test_hybrid_candidate_ranking(matcher):

    candidates = matcher.rank_candidates(
        "Cordless Keyboard"
    )

    assert candidates[0].product_id == "P001"

    scores = [
        candidate.score
        for candidate in candidates
    ]

    assert scores == sorted(
        scores,
        reverse=True,
    )


def test_component_scores_preserved(matcher):

    candidates = matcher.rank_candidates(
        "Wireles Keyboard"
    )

    best = candidates[0]

    assert best.fuzzy_score is not None
    assert best.semantic_score is not None

    expected = (
        0.4 * best.fuzzy_score
        + 0.6 * best.semantic_score
    )

    assert best.score == pytest.approx(expected)


def test_unmatched_product(matcher):

    result = matcher.match(
        "Industrial Water Pump"
    )

    assert result.status == MatchStatus.UNMATCHED
    assert result.matched_product_id is None


def test_empty_description(matcher, model):

    result = matcher.match("")

    assert result.status == MatchStatus.UNMATCHED
    assert result.candidates == []
    assert model.encode_calls == 0


def test_empty_catalog(model):

    matcher = HybridMatcher(
        [],
        model=model,
    )

    result = matcher.match(
        "Wireless Keyboard"
    )

    assert result.status == MatchStatus.UNMATCHED
    assert model.encode_calls == 0


def test_unit_mismatch(matcher, model):

    result = matcher.match(
        description="Wireles Keyboard",
        unit_of_measure="BOX",
    )

    assert result.status == MatchStatus.UNMATCHED
    assert result.candidates == []
    assert model.encode_calls == 0


def test_numeric_conflict(model):

    products = [
        Product(
            product_id="P004",
            sku="SKU-004",
            product_name="Samsung SSD 500GB",
            unit_price_cents=4999,
        )
    ]

    matcher = HybridMatcher(
        products,
        model=model,
    )

    result = matcher.match(
        "Samsung SSD 250GB"
    )

    assert result.status == MatchStatus.REVIEW_REQUIRED
    assert result.matched_product_id is None
    assert "numeric" in result.reason.lower()


def test_ambiguous_hybrid_candidates(
    products,
    model,
):

    products.append(
        Product(
            product_id="P004",
            sku="SKU-004",
            product_name="Wireless Keyboard",
            unit_price_cents=3499,
        )
    )

    matcher = HybridMatcher(
        products,
        model=model,
    )

    result = matcher.match(
        "Wireles Keyboard"
    )

    assert result.status == MatchStatus.REVIEW_REQUIRED
    assert result.matched_product_id is None
    assert "similarly ranked" in result.reason


def test_exact_ambiguity_not_overridden(
    products,
    model,
):

    products.append(
        Product(
            product_id="P004",
            sku="SKU-004",
            product_name="Wireless Keyboard",
            unit_price_cents=3499,
        )
    )

    matcher = HybridMatcher(
        products,
        model=model,
    )

    result = matcher.match(
        "Wireless Keyboard"
    )

    assert result.status == MatchStatus.REVIEW_REQUIRED
    assert model.encode_calls == 0


def test_moderate_similarity_requires_review(
    products,
    model,
):

    matcher = HybridMatcher(
        products,
        match_threshold=1.0,
        model=model,
    )

    result = matcher.match(
        "Cordless Keyboard"
    )

    assert result.status == MatchStatus.REVIEW_REQUIRED
    assert result.matched_product_id is None


def test_matcher_disagreement(products, model):

    matcher = HybridMatcher(
        products,
        fuzzy_weight=0.2,
        semantic_weight=0.8,
        match_threshold=0.8,
        min_individual_score=0.0,
        model=model,
    )

    result = matcher.match(
        "Wireless Keybord"
    )

    assert result.status == MatchStatus.REVIEW_REQUIRED
    assert result.matched_product_id is None
    assert "disagree" in result.reason.lower()


def test_insufficient_individual_support(
    products,
    model,
):

    matcher = HybridMatcher(
        products,
        fuzzy_weight=0.2,
        semantic_weight=0.8,
        match_threshold=0.8,
        min_individual_score=0.99,
        model=model,
    )

    result = matcher.match(
        "Cordless Keyboard"
    )

    assert result.status == MatchStatus.REVIEW_REQUIRED
    assert "individual" in result.reason.lower()


def test_top_k_limit(products, model):

    matcher = HybridMatcher(
        products,
        top_k=2,
        model=model,
    )

    candidates = matcher.rank_candidates(
        "Wireles Keyboard"
    )

    assert len(candidates) == 2


def test_duplicate_product_ids(products, model):

    products.append(
        products[0].model_copy(deep=True)
    )

    with pytest.raises(ValueError):

        HybridMatcher(
            products,
            model=model,
        )


@pytest.mark.parametrize(
    "fuzzy_weight, semantic_weight",
    [
        (0.5, 0.6),
        (-0.1, 1.1),
        (1.2, -0.2),
        (0.0, 0.0),
    ],
)
def test_invalid_weights(
    products,
    model,
    fuzzy_weight,
    semantic_weight,
):

    with pytest.raises(ValueError):

        HybridMatcher(
            products,
            fuzzy_weight=fuzzy_weight,
            semantic_weight=semantic_weight,
            model=model,
        )


@pytest.mark.parametrize(
    "match_threshold, review_threshold",
    [
        (1.1, 0.6),
        (0.85, -0.1),
        (0.5, 0.8),
    ],
)
def test_invalid_thresholds(
    products,
    model,
    match_threshold,
    review_threshold,
):

    with pytest.raises(ValueError):

        HybridMatcher(
            products,
            match_threshold=match_threshold,
            review_threshold=review_threshold,
            model=model,
        )


def test_invalid_top_k(products, model):

    with pytest.raises(ValueError):

        HybridMatcher(
            products,
            top_k=1,
            model=model,
        )


def test_invalid_ambiguity_margin(products, model):

    with pytest.raises(ValueError):

        HybridMatcher(
            products,
            ambiguity_margin=-0.1,
            model=model,
        )


def test_invalid_individual_score(products, model):

    with pytest.raises(ValueError):

        HybridMatcher(
            products,
            min_individual_score=1.1,
            model=model,
        )