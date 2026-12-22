import pytest

from app.schemas.product import Product

from app.matching import (
    FuzzyMatcher,
    MatchMethod,
    MatchStatus,
)


@pytest.fixture
def products():

    return [
        Product(
            product_id="P001",
            sku="SKU-001",
            product_name="Logitech Wireless Keyboard",
            unit_price_cents=2999,
        ),
        Product(
            product_id="P002",
            sku="SKU-002",
            product_name="Logitech Wireless Mouse",
            unit_price_cents=1999,
        ),
        Product(
            product_id="P003",
            sku="SKU-003",
            product_name="Samsung 24 Inch Monitor",
            unit_price_cents=14999,
        ),
        Product(
            product_id="P004",
            sku="SKU-004",
            product_name="Samsung SSD 500GB",
            unit_price_cents=4999,
        ),
    ]


def test_identical_similarity():

    score = FuzzyMatcher.calculate_similarity(
        "Wireless Keyboard",
        "Wireless Keyboard",
    )

    assert score == pytest.approx(1.0)


def test_case_insensitive_similarity():

    score = FuzzyMatcher.calculate_similarity(
        "WIRELESS KEYBOARD",
        "wireless keyboard",
    )

    assert score == pytest.approx(1.0)


def test_typo_similarity():

    score = FuzzyMatcher.calculate_similarity(
        "Logitech Wireles Keyboard",
        "Logitech Wireless Keyboard",
    )

    assert score >= 0.90


def test_reordered_words_similarity():

    score = FuzzyMatcher.calculate_similarity(
        "Wireless Keyboard Logitech",
        "Logitech Wireless Keyboard",
    )

    assert score >= 0.65


def test_unrelated_similarity():

    score = FuzzyMatcher.calculate_similarity(
        "Wireless Keyboard",
        "HP Laser Printer",
    )

    assert score < 0.65


def test_empty_similarity():

    assert FuzzyMatcher.calculate_similarity(
        "",
        "Wireless Keyboard",
    ) == 0.0


@pytest.mark.parametrize(
    "description, expected",
    [
        ("Logitech K270", {"270"}),
        ("Cable 2.5m", {"2.5"}),
        ("Samsung 24 Inch Monitor", {"24"}),
        ("Samsung SSD 500GB", {"500"}),
        ("Wireless Keyboard", set()),
    ],
)
def test_numeric_token_extraction(description, expected):

    assert FuzzyMatcher.extract_numeric_tokens(
        description
    ) == expected


@pytest.mark.parametrize(
    "first, second, expected",
    [
        ("Logitech K270", "Logitech K380", True),
        ("Samsung SSD 500GB", "Samsung SSD 250GB", True),
        ("Monitor 24 Inch", "24 Inch Monitor", False),
        ("Wireless Keyboard", "Cordless Keyboard", False),
        ("Cable 2.5m", "Cable 25m", True),
        ("Monitor", "Monitor 24 Inch", True),
    ],
)
def test_numeric_conflict(first, second, expected):

    assert FuzzyMatcher.has_numeric_conflict(
        first, second
    ) == expected


def test_candidate_ranking(products):

    matcher = FuzzyMatcher(products)

    candidates = matcher.rank_candidates(
        "Logitech Wireles Keyboard"
    )

    assert candidates[0].product_id == "P001"

    scores = [
        candidate.score
        for candidate in candidates
    ]

    assert scores == sorted(scores, reverse=True)


def test_top_k_limit(products):

    matcher = FuzzyMatcher(products, top_k=2)

    candidates = matcher.rank_candidates(
        "Wireless Keyboard"
    )

    assert len(candidates) == 2


def test_fuzzy_match(products):

    matcher = FuzzyMatcher(products)

    result = matcher.match(
        "Logitech Wireles Keyboard"
    )

    assert result.status == MatchStatus.MATCHED
    assert result.method == MatchMethod.FUZZY
    assert result.matched_product_id == "P001"
    assert result.confidence >= 0.90


def test_numeric_conflict_requires_review(products):

    matcher = FuzzyMatcher(products)

    result = matcher.match("Samsung SSD 250GB")

    assert result.status == MatchStatus.REVIEW_REQUIRED
    assert result.matched_product_id is None
    assert "numeric" in result.reason.lower()


def test_ambiguous_candidates(products):

    products.append(
        Product(
            product_id="P005",
            sku="SKU-005",
            product_name="Logitech Wireless Keyboard",
            unit_price_cents=3499,
        )
    )

    matcher = FuzzyMatcher(products)

    result = matcher.match(
        "Logitech Wireles Keyboard"
    )

    assert result.status == MatchStatus.REVIEW_REQUIRED
    assert result.matched_product_id is None
    assert "similarly ranked" in result.reason


def test_unmatched_product(products):

    matcher = FuzzyMatcher(products)

    result = matcher.match("HP Laser Printer")

    assert result.status == MatchStatus.UNMATCHED
    assert result.matched_product_id is None


def test_empty_catalog():

    matcher = FuzzyMatcher([])

    result = matcher.match("Wireless Keyboard")

    assert result.status == MatchStatus.UNMATCHED


def test_empty_description(products):

    matcher = FuzzyMatcher(products)

    result = matcher.match("")

    assert result.status == MatchStatus.UNMATCHED
    assert result.candidates == []


def test_unit_mismatch(products):

    matcher = FuzzyMatcher(products)

    result = matcher.match(
        "Logitech Wireless Keyboard",
        unit_of_measure="BOX",
    )

    assert result.status == MatchStatus.UNMATCHED
    assert result.candidates == []


def test_explicit_product_id_requires_review(products):

    matcher = FuzzyMatcher(products)

    result = matcher.match(
        description="Logitech Wireless Keyboard",
        product_id="P999",
    )

    assert result.status == MatchStatus.REVIEW_REQUIRED
    assert result.matched_product_id is None


def test_moderate_similarity_requires_review():

    products = [
        Product(
            product_id="P001",
            sku="SKU-001",
            product_name="Logitech Wireless Keyboard",
            unit_price_cents=2999,
        )
    ]

    matcher = FuzzyMatcher(
        products,
        match_threshold=0.99,
        review_threshold=0.65,
    )

    result = matcher.match(
        "Logitech Wireles Keyboard"
    )

    assert result.status == MatchStatus.REVIEW_REQUIRED
    assert result.matched_product_id is None


@pytest.mark.parametrize(
    "match_threshold, review_threshold",
    [
        (1.1, 0.65),
        (0.90, -0.1),
        (0.60, 0.80),
    ],
)
def test_invalid_thresholds(
    products,
    match_threshold,
    review_threshold,
):

    with pytest.raises(ValueError):

        FuzzyMatcher(
            products,
            match_threshold=match_threshold,
            review_threshold=review_threshold,
        )


def test_invalid_top_k(products):

    with pytest.raises(ValueError):

        FuzzyMatcher(products, top_k=1)


def test_invalid_ambiguity_margin(products):

    with pytest.raises(ValueError):

        FuzzyMatcher(
            products,
            ambiguity_margin=-0.1,
        )