import re

from datetime import date
from decimal import Decimal, InvalidOperation

from app.information_extraction.classifier import (
    DocumentType
)

from app.information_extraction.normalizer import (
    normalize_text
)


HEADER_FIELDS = {

    DocumentType.PURCHASE_ORDER: {
        "po_id": "Purchase Order ID",
        "supplier_id": "Supplier ID",
        "order_date": "Order Date",
        "currency": "Currency",
        "total_amount_cents": "Total Amount"
    },

    DocumentType.GOODS_RECEIPT: {
        "receipt_id": "Receipt ID",
        "po_id": "Purchase Order ID",
        "receipt_date": "Receipt Date"
    },

    DocumentType.INVOICE: {
        "invoice_id": "Invoice ID",
        "invoice_number": "Invoice Number",
        "po_id": "Purchase Order ID",
        "supplier_id": "Supplier ID",
        "invoice_date": "Invoice Date",
        "currency": "Currency",
        "total_amount_cents": "Total Amount"
    }
}


DATE_FIELDS = {
    "order_date",
    "receipt_date",
    "invoice_date"
}


def extract_field(
    text: str,
    label: str
) -> str | None:

    label_pattern = r"[ \t]+".join(
        re.escape(word)
        for word in label.split()
    )

    pattern = (
        rf"^[ \t]*{label_pattern}"
        rf"[ \t]*:[ \t]*([^\n]+)"
    )

    matches = re.findall(
        pattern,
        text,
        flags=re.IGNORECASE | re.MULTILINE
    )

    values = {
        value.strip()
        for value in matches
        if value.strip()
    }

    if not values:
        return None

    if len(values) > 1:
        raise ValueError(
            f"Conflicting values for field: {label}"
        )

    return next(iter(values))


def parse_date(value: str) -> date:

    return date.fromisoformat(value.strip())


def parse_money_to_cents(value: str) -> int:

    value = value.strip()

    pattern = (
        r"(?:USD[ \t]+|\$[ \t]*)?"
        r"(\d{1,3}(?:,\d{3})+|\d+)"
        r"\.(\d{2})"
    )

    match = re.fullmatch(
        pattern,
        value,
        flags=re.IGNORECASE
    )

    if not match:
        raise ValueError(
            f"Invalid monetary value: {value}"
        )

    amount = (
        match.group(1).replace(",", "")
        + "."
        + match.group(2)
    )

    try:
        return int(Decimal(amount) * 100)

    except InvalidOperation as exc:
        raise ValueError(
            f"Invalid monetary value: {value}"
        ) from exc


def convert_field(
    field_name: str,
    value: str
):

    if field_name in DATE_FIELDS:
        return parse_date(value)

    if field_name == "total_amount_cents":
        return parse_money_to_cents(value)

    if field_name == "currency":
        currency = value.strip().upper()

        if currency != "USD":
            raise ValueError(
                f"Unsupported currency: {currency}"
            )

        return currency

    return value.strip()


def extract_header(
    text: str,
    document_type: DocumentType
) -> dict:

    if document_type not in HEADER_FIELDS:
        raise ValueError(
            f"Unsupported document type: {document_type}"
        )

    normalized_text = normalize_text(text)

    extracted = {}
    missing_fields = []

    for field_name, label in HEADER_FIELDS[
        document_type
    ].items():

        value = extract_field(
            normalized_text,
            label
        )

        if value is None:
            missing_fields.append(field_name)
            continue

        extracted[field_name] = convert_field(
            field_name,
            value
        )

    if missing_fields:
        raise ValueError(
            "Missing required header fields: "
            + ", ".join(missing_fields)
        )

    return extracted