import logging

from app.schemas.product import Product
from app.schemas.purchase_order import PurchaseOrder

from app.matching.config import MatchingConfig

from app.matching.strategy import ConfigurableMatcher

from app.matching.semantic_matcher import EmbeddingModel

from app.matching.models import (
    MatchResult,
    MatchMethod,
    MatchStatus,
)

from app.matching.normalizer import normalize_product_id


logger = logging.getLogger(__name__)


class PurchaseOrderProductResolver:

    def __init__(
        self,
        purchase_order: PurchaseOrder,
        model: EmbeddingModel | None = None,
        config: MatchingConfig | None = None,
    ):

        self.purchase_order = purchase_order

        self.product_catalog = self._build_catalog()

        self.matcher = ConfigurableMatcher(
            products=self.product_catalog,
            config=config,
            model=model,
        )

        self._cache: dict[
        tuple[str, str | None, str],
        MatchResult,
    ] = {}

    def _build_catalog(self) -> list[Product]:

        products: dict[str, Product] = {}

        for item in self.purchase_order.items:

            product_id = normalize_product_id(
                item.product_id
            )

            if product_id is None:
                continue

            if product_id in products:
                continue

            products[product_id] = Product(
                product_id=product_id,
                sku=product_id,
                product_name=item.description,
                unit_price_cents=item.unit_price_cents,
                unit_of_measure=item.unit_of_measure,
            )

        return list(products.values())

    def resolve(
    self,
    description: str,
    product_id: str | None = None,
    unit_of_measure: str = "EA",
) -> MatchResult:

        cache_key = (
            description,
            product_id,
            unit_of_measure,
        )

        if cache_key in self._cache:

            return self._cache[cache_key].model_copy(
                deep=True
            )

        try:

            result = self.matcher.match(
                description=description,
                product_id=product_id,
                unit_of_measure=unit_of_measure,
            )

        except Exception:

            logger.exception(
                "Product matching failed for PO %s",
                self.purchase_order.po_id,
            )

            result = MatchResult(
                query_description=description,
                query_product_id=product_id,
                status=MatchStatus.REVIEW_REQUIRED,
                method=MatchMethod.NONE,
                reason=(
                    "Product matching failed. "
                    "Manual review is required."
                ),
            )

        self._cache[cache_key] = result.model_copy(
            deep=True
        )

        return result

