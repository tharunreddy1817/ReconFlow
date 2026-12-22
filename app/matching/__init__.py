from app.matching.models import (
    MatchMethod,
    MatchStatus,
    MatchCandidate,
    MatchResult,
)

from app.matching.normalizer import (
    normalize_description,
    normalize_product_id,
    normalize_unit,
    normalize_product_aliases,
)

from app.matching.exact_matcher import ExactMatcher

from app.matching.fuzzy_matcher import FuzzyMatcher

from app.matching.semantic_matcher import SemanticMatcher

from app.matching.hybrid_matcher import HybridMatcher

from app.matching.config import (
    MatchingConfig,
    MatchingStrategy,
    load_matching_config,
)

from app.matching.strategy import ConfigurableMatcher

from app.matching.config import (
    PRODUCTION_CONFIG_PATH,
    load_production_matching_config,
)