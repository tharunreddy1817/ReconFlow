import pytest

from pydantic import ValidationError

from app.schemas.product import Product

from app.matching.config import (
    MatchingConfig,
    MatchingStrategy,
    load_matching_config,
)

from app.matching.strategy import ConfigurableMatcher

from app.matching.models import (
    MatchStatus,
    MatchMethod,
)

import json

from pydantic import ValidationError

from app.matching.config import (
    MatchingConfig,
    MatchingStrategy,
    PRODUCTION_CONFIG_PATH,
    load_matching_config,
    load_production_matching_config,
)

@pytest.fixture
def products():

    return [
        Product(
            product_id="PRD-001",
            sku="SKU-001",
            product_name="Wireless Keyboard",
            unit_price_cents=5000,
        ),

        Product(
            product_id="PRD-002",
            sku="SKU-002",
            product_name="Wireless Mouse",
            unit_price_cents=2500,
        ),

        Product(
            product_id="PRD-003",
            sku="SKU-003",
            product_name="Monitor Model 100",
            unit_price_cents=15000,
        ),
    ]

def test_default_matching_strategy():

    config = MatchingConfig()

    assert config.strategy == MatchingStrategy.FUZZY


def test_calibrated_default_thresholds():

    config = MatchingConfig()

    assert config.fuzzy_match_threshold == 0.75

    assert config.hybrid_match_threshold == 0.75

    assert config.fuzzy_weight == 0.60

    assert config.semantic_weight == 0.40


def test_invalid_fuzzy_thresholds():

    with pytest.raises(ValidationError):

        MatchingConfig(
            fuzzy_match_threshold=0.50,
            fuzzy_review_threshold=0.70,
        )


def test_invalid_hybrid_thresholds():

    with pytest.raises(ValidationError):

        MatchingConfig(
            hybrid_match_threshold=0.50,
            hybrid_review_threshold=0.70,
        )


def test_invalid_weights():

    with pytest.raises(ValidationError):

        MatchingConfig(
            fuzzy_weight=0.80,
            semantic_weight=0.80,
        )


def test_invalid_top_k():

    with pytest.raises(ValidationError):

        MatchingConfig(top_k=1)


def test_load_matching_config(tmp_path):

    path = tmp_path / "matching.json"

    config = MatchingConfig(
        strategy=MatchingStrategy.HYBRID
    )

    path.write_text(
        config.model_dump_json(),
        encoding="utf-8",
    )

    loaded = load_matching_config(path)

    assert loaded == config


def test_missing_configuration(tmp_path):

    with pytest.raises(FileNotFoundError):

        load_matching_config(
            tmp_path / "missing.json"
        )

@pytest.mark.parametrize(
    "strategy",
    list(MatchingStrategy),
)
def test_exact_id_preserved(
    products,
    strategy,
):

    matcher = ConfigurableMatcher(
        products=products,

        config=MatchingConfig(
            strategy=strategy
        ),
    )

    result = matcher.match(
        description="Wireless Keyboard",
        product_id="PRD-001",
    )

    assert result.status == MatchStatus.MATCHED

    assert result.method == MatchMethod.EXACT_ID

    assert result.matched_product_id == "PRD-001"


@pytest.mark.parametrize(
    "strategy",
    list(MatchingStrategy),
)
def test_exact_description_preserved(
    products,
    strategy,
):

    matcher = ConfigurableMatcher(
        products=products,

        config=MatchingConfig(
            strategy=strategy
        ),
    )

    result = matcher.match(
        description="Wireless Keyboard"
    )

    assert result.status == MatchStatus.MATCHED

    assert result.method == MatchMethod.EXACT_DESCRIPTION

    assert result.matched_product_id == "PRD-001"


def test_exact_only_does_not_use_fuzzy(products):

    matcher = ConfigurableMatcher(
        products=products,

        config=MatchingConfig(
            strategy=MatchingStrategy.EXACT
        ),
    )

    result = matcher.match(
        description="Wireless Keybaord"
    )

    assert result.status == MatchStatus.UNMATCHED


def test_default_fuzzy_fallback(products):

    matcher = ConfigurableMatcher(
        products=products
    )

    result = matcher.match(
        description="Wireless Keybaord"
    )

    assert result.status == MatchStatus.MATCHED

    assert result.method == MatchMethod.FUZZY

    assert result.matched_product_id == "PRD-001"


def test_fuzzy_does_not_initialize_hybrid(products):

    matcher = ConfigurableMatcher(
        products=products
    )

    assert matcher.fuzzy_matcher is not None

    assert matcher.hybrid_matcher is None


def test_hybrid_strategy_initialization(products):

    matcher = ConfigurableMatcher(
        products=products,

        config=MatchingConfig(
            strategy=MatchingStrategy.HYBRID
        ),
    )

    assert matcher.hybrid_matcher is not None

    assert matcher.fuzzy_matcher is None

    assert matcher.hybrid_matcher.match_threshold == 0.75

    assert matcher.hybrid_matcher.fuzzy_weight == 0.60

@pytest.mark.parametrize(
    "strategy",
    list(MatchingStrategy),
)
def test_unauthorized_id_cannot_be_overridden(
    products,
    strategy,
):

    matcher = ConfigurableMatcher(
        products=products,

        config=MatchingConfig(
            strategy=strategy
        ),
    )

    result = matcher.match(
        description="Wireless Keyboard",
        product_id="UNKNOWN",
    )

    assert result.status == MatchStatus.REVIEW_REQUIRED

    assert result.matched_product_id is None


@pytest.mark.parametrize(
    "strategy",
    list(MatchingStrategy),
)
def test_conflicting_description_cannot_be_overridden(
    products,
    strategy,
):

    matcher = ConfigurableMatcher(
        products=products,

        config=MatchingConfig(
            strategy=strategy
        ),
    )

    result = matcher.match(
        description="Wireless Mouse",
        product_id="PRD-001",
    )

    assert result.status == MatchStatus.REVIEW_REQUIRED

    assert result.matched_product_id is None


@pytest.mark.parametrize(
    "strategy",
    list(MatchingStrategy),
)
def test_numeric_conflict(
    products,
    strategy,
):

    matcher = ConfigurableMatcher(
        products=products,

        config=MatchingConfig(
            strategy=strategy
        ),
    )

    result = matcher.match(
        description="Monitor Model 200",
        product_id="PRD-003",
    )

    assert result.status == MatchStatus.REVIEW_REQUIRED

    assert result.matched_product_id is None


@pytest.mark.parametrize(
    "strategy",
    list(MatchingStrategy),
)
def test_unit_conflict(
    products,
    strategy,
):

    matcher = ConfigurableMatcher(
        products=products,

        config=MatchingConfig(
            strategy=strategy
        ),
    )

    result = matcher.match(
        description="Wireless Keyboard",
        product_id="PRD-001",
        unit_of_measure="BOX",
    )

    assert result.status == MatchStatus.REVIEW_REQUIRED

    assert result.matched_product_id is None


def test_duplicate_catalog_ids(products):

    products.append(
        products[0].model_copy(deep=True)
    )

    with pytest.raises(ValueError):

        ConfigurableMatcher(products)

def test_production_configuration_exists():

    assert PRODUCTION_CONFIG_PATH.is_file()


def test_load_production_configuration():

    config = load_production_matching_config()

    assert config.strategy == MatchingStrategy.FUZZY

    assert config.fuzzy_match_threshold == 0.75

    assert config.fuzzy_review_threshold == 0.65

    assert config.ambiguity_margin == 0.05


def test_production_config_matches_python_defaults():

    config = load_production_matching_config()

    assert config == MatchingConfig()


def test_production_config_independent_of_working_directory(
    tmp_path,
    monkeypatch,
):

    monkeypatch.chdir(tmp_path)

    config = load_production_matching_config()

    assert config.strategy == MatchingStrategy.FUZZY


def test_load_custom_matching_configuration(tmp_path):

    path = tmp_path / "custom.json"

    path.write_text(
        json.dumps({
            "strategy": "EXACT"
        }),
        encoding="utf-8",
    )

    config = load_matching_config(path)

    assert config.strategy == MatchingStrategy.EXACT


def test_missing_matching_configuration(tmp_path):

    path = tmp_path / "missing.json"

    with pytest.raises(FileNotFoundError):

        load_matching_config(path)


def test_invalid_matching_configuration(tmp_path):

    path = tmp_path / "invalid.json"

    path.write_text(
        json.dumps({
            "strategy": "UNKNOWN"
        }),
        encoding="utf-8",
    )

    with pytest.raises(ValidationError):

        load_matching_config(path)


def test_malformed_matching_configuration(tmp_path):

    path = tmp_path / "malformed.json"

    path.write_text(
        "{invalid json}",
        encoding="utf-8",
    )

    with pytest.raises(ValidationError):

        load_matching_config(path)


def test_invalid_configuration_thresholds(tmp_path):

    path = tmp_path / "invalid_thresholds.json"

    path.write_text(
        json.dumps({
            "fuzzy_match_threshold": 0.50,
            "fuzzy_review_threshold": 0.80,
        }),
        encoding="utf-8",
    )

    with pytest.raises(ValidationError):

        load_matching_config(path)

