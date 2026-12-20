import re
from enum import Enum

from app.information_extraction.normalizer import (
    normalize_for_matching
)


class DocumentType(str, Enum):

    PURCHASE_ORDER = "PURCHASE_ORDER"
    GOODS_RECEIPT = "GOODS_RECEIPT"
    INVOICE = "INVOICE"
    UNKNOWN = "UNKNOWN"


CLASSIFICATION_RULES = {

    DocumentType.PURCHASE_ORDER: {
        "purchase order": 5,
        "order date": 3,
        "quantity ordered": 3,
        "po id": 1,
        "po number": 1
    },

    DocumentType.GOODS_RECEIPT: {
        "goods receipt": 5,
        "receipt id": 3,
        "receipt date": 3,
        "quantity received": 3,
        "received quantity": 3
    },

    DocumentType.INVOICE: {
        "invoice": 3,
        "invoice id": 3,
        "invoice number": 3,
        "invoice date": 3,
        "quantity billed": 3,
        "billed quantity": 3
    }
}


def calculate_scores(
    text: str
) -> dict[DocumentType, int]:

    normalized_text = normalize_for_matching(text)

    scores = {}

    for document_type, rules in CLASSIFICATION_RULES.items():

        score = 0

        for keyword, weight in rules.items():

            pattern = rf"\b{re.escape(keyword)}\b"

            if re.search(pattern, normalized_text):
                score += weight

        scores[document_type] = score

    return scores


def classify_document(text: str) -> DocumentType:

    if not text.strip():
        return DocumentType.UNKNOWN

    scores = calculate_scores(text)

    ranked_scores = sorted(
        scores.items(),
        key=lambda item: item[1],
        reverse=True
    )

    best_type, best_score = ranked_scores[0]

    second_score = ranked_scores[1][1]

    if best_score < 5:
        return DocumentType.UNKNOWN

    if best_score - second_score < 2:
        return DocumentType.UNKNOWN

    return best_type