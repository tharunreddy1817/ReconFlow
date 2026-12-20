import pytest

from app.information_extraction.classifier import (
    DocumentType,
    classify_document
)

from app.information_extraction.normalizer import (
    normalize_text,
    normalize_for_matching
)


@pytest.mark.parametrize(
    "text, expected",
    [
        (
            "Purchase Order\nPO ID: PO-001\nOrder Date: 2026-12-19",
            DocumentType.PURCHASE_ORDER
        ),
        (
            "Goods Receipt\nReceipt ID: GR-001\nReceipt Date: 2026-12-19",
            DocumentType.GOODS_RECEIPT
        ),
        (
            "Invoice\nInvoice Number: 10001\nInvoice Date: 2026-12-19",
            DocumentType.INVOICE
        ),
        (
            "Invoice\nInvoice ID: INV-001\nPO ID: PO-001",
            DocumentType.INVOICE
        ),
        (
            "PURCHASE ORDER",
            DocumentType.PURCHASE_ORDER
        ),
        (
            "goods receipt",
            DocumentType.GOODS_RECEIPT
        ),
        (
            "Purchase Order\nGoods Receipt",
            DocumentType.UNKNOWN
        ),
        (
            "Random unrelated document",
            DocumentType.UNKNOWN
        ),
        (
            "",
            DocumentType.UNKNOWN
        )
    ]
)
def test_document_classification(text, expected):

    assert classify_document(text) == expected


def test_normalize_text():

    text = "  Invoice  \r\n  Invoice ID: INV-001  "

    assert normalize_text(text) == (
        "Invoice\nInvoice ID: INV-001"
    )


def test_normalize_for_matching():

    text = "  PURCHASE   ORDER \n"

    assert normalize_for_matching(text) == "purchase order"