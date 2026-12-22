import numpy as np
import pytest

from app.schemas.product import Product

from app.matching import (
    SemanticMatcher,
    MatchMethod,
    MatchStatus,
)


class FakeEmbeddingModel:

    def __init__(self):

        self.encode_calls = 0

        self.vectors = {
            "wireless keyboard": [1.0, 0.0, 0.0],
            "cordless keyboard": [0.98, 0.1, 0.0],
            "wireless mouse": [0.0, 1.0, 0.0],
            "cordless mouse": [0.1, 0.98, 0.0],
            "usb flash drive": [0.0, 0.0, 1.0],
            "usb memory stick": [0.0, 0.1, 0.98],
            "samsung ssd 500gb": [0.0, 0.0, 1.0],
            "samsung ssd 250gb": [0.0, 0.1, 0.98],
            "industrial water pump": [-1.0, -1.0, -1.0],
            "moderate keyboard": [0.8, 0.6, 0.0],
            "ambiguous device": [1.0, 1.0, 0.0],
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

    return SemanticMatcher(
        products,
        model=model,
    )


def test_catalog_embeddings_created(matcher):

    assert matcher.catalog_embeddings.shape == (3, 3)


def test_catalog_encoded_once(matcher, model):

    assert model.encode_calls == 1


def test_catalog_embedding_cache(matcher, model):

    matcher.rank_candidates("Cordless Keyboard")

    matcher.rank_candidates("Cordless Mouse")

    # One catalog encoding + two query encodings
    assert model.encode_calls == 3


def test_identical_similarity(matcher):

    score = matcher.calculate_similarity(
        "Wireless Keyboard",
        "Wireless Keyboard",
    )

    assert score == pytest.approx(1.0)


def test_semantic_similarity(matcher):

    score = matcher.calculate_similarity(
        "Wireless Keyboard",
        "Cordless Keyboard",
    )

    assert score >= 0.95


def test_unrelated_similarity(matcher):

    score = matcher.calculate_similarity(
        "Wireless Keyboard",
        "USB Flash Drive",
    )

    assert score == pytest.approx(0.0)


def test_negative_similarity_clamped(matcher):

    score = matcher.calculate_similarity(
        "Wireless Keyboard",
        "Industrial Water Pump",
    )

    assert score == 0.0


def test_empty_similarity(matcher):

    score = matcher.calculate_similarity(
        "",
        "Wireless Keyboard",
    )

    assert score == 0.0


def test_candidate_ranking(matcher):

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


def test_semantic_match(matcher):

    result = matcher.match(
        "Cordless Keyboard"
    )

    assert result.status == MatchStatus.MATCHED
    assert result.method == MatchMethod.SEMANTIC
    assert result.matched_product_id == "P001"
    assert result.confidence >= 0.85


def test_semantic_synonym_match(matcher):

    result = matcher.match(
        "USB Memory Stick"
    )

    assert result.status == MatchStatus.MATCHED
    assert result.matched_product_id == "P003"


def test_moderate_similarity(matcher):

    result = matcher.match(
        "Moderate Keyboard"
    )

    assert result.status == MatchStatus.REVIEW_REQUIRED
    assert result.matched_product_id is None


def test_ambiguous_candidates(matcher):

    result = matcher.match(
        "Ambiguous Device"
    )

    assert result.status == MatchStatus.REVIEW_REQUIRED
    assert result.matched_product_id is None
    assert "similarly ranked" in result.reason


def test_numeric_conflict(model):

    products = [
        Product(
            product_id="P004",
            sku="SKU-004",
            product_name="Samsung SSD 500GB",
            unit_price_cents=4999,
        )
    ]

    matcher = SemanticMatcher(
        products,
        model=model,
    )

    result = matcher.match(
        "Samsung SSD 250GB"
    )

    assert result.status == MatchStatus.REVIEW_REQUIRED
    assert result.matched_product_id is None
    assert "numeric" in result.reason.lower()


def test_unmatched_product(matcher):

    result = matcher.match(
        "Industrial Water Pump"
    )

    assert result.status == MatchStatus.UNMATCHED
    assert result.matched_product_id is None


def test_empty_description(matcher):

    result = matcher.match("")

    assert result.status == MatchStatus.UNMATCHED
    assert result.candidates == []


def test_empty_catalog(model):

    matcher = SemanticMatcher(
        [],
        model=model,
    )

    result = matcher.match(
        "Wireless Keyboard"
    )

    assert result.status == MatchStatus.UNMATCHED
    assert model.encode_calls == 0


def test_unit_mismatch(matcher):

    result = matcher.match(
        "Wireless Keyboard",
        unit_of_measure="BOX",
    )

    assert result.status == MatchStatus.UNMATCHED
    assert result.candidates == []


def test_explicit_product_id(matcher):

    result = matcher.match(
        description="Wireless Keyboard",
        product_id="P999",
    )

    assert result.status == MatchStatus.REVIEW_REQUIRED
    assert result.matched_product_id is None


def test_top_k_limit(products, model):

    matcher = SemanticMatcher(
        products,
        top_k=2,
        model=model,
    )

    candidates = matcher.rank_candidates(
        "Cordless Keyboard"
    )

    assert len(candidates) == 2


@pytest.mark.parametrize(
    "match_threshold, review_threshold",
    [
        (1.1, 0.55),
        (0.85, -0.1),
        (0.50, 0.80),
    ],
)
def test_invalid_thresholds(
    products,
    model,
    match_threshold,
    review_threshold,
):

    with pytest.raises(ValueError):

        SemanticMatcher(
            products,
            model=model,
            match_threshold=match_threshold,
            review_threshold=review_threshold,
        )


def test_invalid_top_k(products, model):

    with pytest.raises(ValueError):

        SemanticMatcher(
            products,
            model=model,
            top_k=1,
        )


def test_invalid_ambiguity_margin(products, model):

    with pytest.raises(ValueError):

        SemanticMatcher(
            products,
            model=model,
            ambiguity_margin=-0.1,
        )