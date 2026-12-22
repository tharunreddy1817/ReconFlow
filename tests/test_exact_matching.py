import pytest

from app.schemas.product import Product

from app.matching import (
    ExactMatcher,
    MatchStatus,
    MatchMethod,
    normalize_description,
    normalize_product_id,
    normalize_unit,
)

from app.matching.normalizer import (
    normalize_product_aliases,
)

@pytest.fixture
def products():
    return [
        Product(
            product_id="P001",
            sku="SKU-001",
            product_name="Logitech Wireless Keyboard",
            unit_price_cents=2999,
            unit_of_measure="EA",
        ),
        Product(
            product_id="P002",
            sku="SKU-002",
            product_name="Logitech Wireless Mouse",
            unit_price_cents=1999,
            unit_of_measure="EA",
        ),
        Product(
            product_id="P003",
            sku="SKU-003",
            product_name="Samsung 24 Inch Monitor",
            unit_price_cents=14999,
            unit_of_measure="EA",
        ),
    ]


@pytest.mark.parametrize(
    "original, expected",
    [
        ("  Wireless Keyboard  ", "wireless keyboard"),
        ("LOGITECH MOUSE", "logitech mouse"),
        ("Logitech, Mouse", "logitech mouse"),
        ("USB-C Cable", "usb-c cable"),
        ("Cable 2.5m", "cable 2.5m"),
        ("Monitor    24 Inch", "monitor 24 inch"),
        ("", ""),
    ],
)
def test_description_normalization(original, expected):
    assert normalize_description(original) == expected


@pytest.mark.parametrize(
    "original, expected",
    [
        (" P001 ", "P001"),
        ("p001", "p001"),
        ("", None),
        (None, None),
    ],
)
def test_product_id_normalization(original, expected):
    assert normalize_product_id(original) == expected


def test_unit_normalization():
    assert normalize_unit(" ea ") == "EA"


def test_exact_id_match(products):
    matcher = ExactMatcher(products)

    result = matcher.match(
        description="Wireless Keyboard",
        product_id="P001",
    )

    assert result.status == MatchStatus.MATCHED
    assert result.method == MatchMethod.EXACT_ID
    assert result.matched_product_id == "P001"
    assert result.confidence == 1.0


def test_exact_description_match(products):
    matcher = ExactMatcher(products)

    result = matcher.match(
        description="  LOGITECH WIRELESS MOUSE  "
    )

    assert result.status == MatchStatus.MATCHED
    assert result.method == MatchMethod.EXACT_DESCRIPTION
    assert result.matched_product_id == "P002"


def test_unmatched_product(products):
    matcher = ExactMatcher(products)

    result = matcher.match("Unknown Product")

    assert result.status == MatchStatus.UNMATCHED
    assert result.method == MatchMethod.NONE
    assert result.matched_product_id is None


def test_unknown_product_id(products):
    matcher = ExactMatcher(products)

    result = matcher.match(
        description="Logitech Wireless Mouse",
        product_id="P999",
    )

    assert result.status == MatchStatus.REVIEW_REQUIRED
    assert result.matched_product_id is None


def test_unit_mismatch(products):
    matcher = ExactMatcher(products)

    result = matcher.match(
        description="Logitech Wireless Mouse",
        unit_of_measure="BOX",
    )

    assert result.status == MatchStatus.REVIEW_REQUIRED
    assert result.matched_product_id is None


def test_ambiguous_description(products):
    products.append(
        Product(
            product_id="P004",
            sku="SKU-004",
            product_name="Logitech Wireless Mouse",
            unit_price_cents=2499,
            unit_of_measure="EA",
        )
    )

    matcher = ExactMatcher(products)

    result = matcher.match("Logitech Wireless Mouse")

    assert result.status == MatchStatus.REVIEW_REQUIRED
    assert len(result.candidates) == 2
    assert result.matched_product_id is None

    matcher = ExactMatcher(products)

    result = matcher.match("Logitech Wireless Mouse")

    assert result.status == MatchStatus.REVIEW_REQUIRED
    assert len(result.candidates) == 2
    assert result.matched_product_id is None


def test_empty_catalog():
    matcher = ExactMatcher([])

    result = matcher.match("Wireless Keyboard")

    assert result.status == MatchStatus.UNMATCHED


def test_empty_description(products):
    matcher = ExactMatcher(products)

    result = matcher.match("")

    assert result.status == MatchStatus.UNMATCHED


def test_product_name_with_model_number():
    products = [
        Product(
            product_id="P001",
            sku="SKU-001",
            product_name="Logitech K270 Keyboard",
            unit_price_cents=2999,
            unit_of_measure="EA",
        )
    ]

    matcher = ExactMatcher(products)

    result = matcher.match("Logitech K270 Keyboard")

    assert result.status == MatchStatus.MATCHED
    assert result.method == MatchMethod.EXACT_DESCRIPTION
    assert result.matched_product_id == "P001"

def test_explicit_id_description_conflict():

    products = [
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
    ]

    matcher = ExactMatcher(products)

    result = matcher.match(
        description="Wireless Mouse",
        product_id="P001",
    )

    assert result.status == MatchStatus.REVIEW_REQUIRED
    assert result.matched_product_id is None
    assert "conflict" in result.reason.lower()


def test_explicit_id_numeric_conflict():

    products = [
        Product(
            product_id="P001",
            sku="SKU-001",
            product_name="Samsung SSD 500GB",
            unit_price_cents=4999,
        ),
    ]

    matcher = ExactMatcher(products)

    result = matcher.match(
        description="Samsung SSD 250GB",
        product_id="P001",
    )

    assert result.status == MatchStatus.REVIEW_REQUIRED
    assert result.matched_product_id is None


def test_explicit_id_allows_minor_typo():

    products = [
        Product(
            product_id="P001",
            sku="SKU-001",
            product_name="Wireless Keyboard",
            unit_price_cents=2999,
        ),
    ]

    matcher = ExactMatcher(products)

    result = matcher.match(
        description="Wireles Keyboard",
        product_id="P001",
    )

    assert result.status == MatchStatus.MATCHED
    assert result.matched_product_id == "P001"


def test_explicit_id_unrelated_description():

    products = [
        Product(
            product_id="P001",
            sku="SKU-001",
            product_name="Wireless Keyboard",
            unit_price_cents=2999,
        ),
    ]

    matcher = ExactMatcher(products)

    result = matcher.match(
        description="Industrial Water Pump",
        product_id="P001",
    )

    assert result.status == MatchStatus.REVIEW_REQUIRED
    assert result.matched_product_id is None

@pytest.mark.parametrize(
    "description, expected",
    [
        (
            "Nova NIC",
            "nova network adapter",
        ),
        (
            "Nova Network Interface Card",
            "nova network adapter",
        ),
        (
            "Nova Network Adapter",
            "nova network adapter",
        ),
        (
            "Samsung SSD 500GB",
            "samsung solid state drive 500gb",
        ),
        (
            "Nova_Desk",
            "nova desk",
        ),
        (
            "Intel CPU",
            "intel central processing unit",
        ),
        (
            "Corsair PSU",
            "corsair power supply unit",
        ),
        (
            "NICHE Product",
            "niche product",
        ),
    ],
)
def test_product_alias_normalization(
    description,
    expected,
):

    assert (
        normalize_product_aliases(description)
        == expected
    )

def test_exact_id_network_adapter_abbreviation():

    products = [
        Product(
            product_id="PRD-051",
            sku="SKU-051",
            product_name="Nova Desk",
            unit_price_cents=14071,
        ),
        Product(
            product_id="PRD-061",
            sku="SKU-061",
            product_name="Nova SSD",
            unit_price_cents=14865,
        ),
        Product(
            product_id="PRD-063",
            sku="SKU-063",
            product_name="Nova Network Adapter",
            unit_price_cents=35843,
        ),
    ]

    matcher = ExactMatcher(products)

    result = matcher.match(
        description="Nova NIC",
        product_id="PRD-063",
        unit_of_measure="EA",
    )

    assert result.status == MatchStatus.MATCHED

    assert result.method == MatchMethod.EXACT_ID

    assert result.matched_product_id == "PRD-063"

    assert result.confidence == 1.0

def test_alias_normalization_preserves_numeric_conflict():

    products = [
        Product(
            product_id="P001",
            sku="SKU-001",
            product_name="Samsung Solid State Drive 500GB",
            unit_price_cents=10000,
        ),
    ]

    matcher = ExactMatcher(products)

    result = matcher.match(
        description="Samsung SSD 250GB",
        product_id="P001",
        unit_of_measure="EA",
    )

    assert (
        result.status
        == MatchStatus.REVIEW_REQUIRED
    )

    assert result.matched_product_id is None

def test_alias_normalization_preserves_contradiction():

    products = [
        Product(
            product_id="P001",
            sku="SKU-001",
            product_name="Nova Network Adapter",
            unit_price_cents=10000,
        ),
        Product(
            product_id="P002",
            sku="SKU-002",
            product_name="Nova Solid State Drive",
            unit_price_cents=15000,
        ),
    ]

    matcher = ExactMatcher(products)

    result = matcher.match(
        description="Nova SSD",
        product_id="P001",
        unit_of_measure="EA",
    )

    assert (
        result.status
        == MatchStatus.REVIEW_REQUIRED
    )

    assert result.matched_product_id is None

