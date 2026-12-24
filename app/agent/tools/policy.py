from copy import deepcopy
from typing import Any


RECONCILIATION_POLICY = {
    "policy_version": "1.0",
    "matching_method": "THREE_WAY_MATCHING",

    "documents": [
        "Purchase order",
        "Goods receipt",
        "Supplier invoice",
    ],

    "rules": {
        "QUANTITY_MISMATCH": {
            "description": (
                "Invoice quantity exceeds the quantity "
                "supported by the purchase order and "
                "eligible goods receipts, accounting "
                "for previous billing."
            ),
            "recommended_action": (
                "Verify delivery quantities and request "
                "a corrected invoice or delivery evidence."
            ),
        },

        "PRICE_MISMATCH": {
            "description": (
                "Invoice unit price differs from "
                "the agreed purchase order unit price."
            ),
            "recommended_action": (
                "Verify agreed pricing and request "
                "a corrected invoice if necessary."
            ),
        },

        "MISSING_RECEIPT": {
            "description": (
                "Required goods receipt evidence "
                "is unavailable."
            ),
            "recommended_action": (
                "Request receiving confirmation "
                "before approving payment."
            ),
        },

        "DUPLICATE_INVOICE": {
            "description": (
                "An invoice may duplicate another "
                "invoice from the same supplier."
            ),
            "recommended_action": (
                "Review previous invoices and confirm "
                "whether the billing is duplicated."
            ),
        },

        "UNMATCHED_PRODUCT": {
            "description": (
                "An invoice line item cannot be "
                "reliably matched to a purchase "
                "order product."
            ),
            "recommended_action": (
                "Request product identification "
                "or perform manual product matching."
            ),
        },
    },

    "financial_policy": {
        "currency_representation": "INTEGER_CENTS",
        "calculation_authority": (
            "DETERMINISTIC_RECONCILIATION_ENGINE"
        ),
        "unknown_financial_impact": (
            "Do not assume unknown impact is zero."
        ),
    },

    "agent_restrictions": [
        "Do not modify financial records.",
        "Do not approve or initiate payments.",
        "Do not invent evidence.",
        "Do not override reconciliation results.",
        "Distinguish facts from possible explanations.",
        "Require human approval for resolution decisions.",
    ],
}


def get_reconciliation_policy(
    exception_type: str | None = None,
) -> dict[str, Any]:

    policy = deepcopy(RECONCILIATION_POLICY)

    if exception_type is not None:

        normalized = exception_type.strip().upper()

        if normalized not in policy["rules"]:
            raise ValueError(
                f"Unknown exception type: {exception_type}"
            )

        policy["rules"] = {
            normalized: policy["rules"][normalized]
        }

    return {
        "source": "reconciliation_policy",
        "policy": policy,
    }