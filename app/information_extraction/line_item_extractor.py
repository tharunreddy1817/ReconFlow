import re

from app.information_extraction.classifier import (
    DocumentType
)

from app.information_extraction.normalizer import (
    normalize_text
)

from app.information_extraction.header_extractor import (
    parse_money_to_cents
)


MONEY_PATTERN = r"(?:\d{1,3}(?:,\d{3})+|\d+)\.\d{2}"

PRODUCT_PATTERN = r"PRD-\d+"

UOM_PATTERN = r"[A-Za-z][A-Za-z0-9_-]*"


FINANCIAL_ROW_PATTERN = re.compile(
    rf"^(?:(?P<product_id>{PRODUCT_PATTERN})\s+)?"
    rf"(?P<description>.+?)\s+"
    rf"(?P<quantity>\d+)\s+"
    rf"(?P<uom>{UOM_PATTERN})\s+"
    rf"(?P<unit_price>{MONEY_PATTERN})\s+"
    rf"(?P<line_total>{MONEY_PATTERN})$",
    flags=re.IGNORECASE
)


RECEIPT_ROW_PATTERN = re.compile(
    rf"^(?:(?P<product_id>{PRODUCT_PATTERN})\s+)?"
    rf"(?P<description>.+?)\s+"
    rf"(?P<quantity>\d+)\s+"
    rf"(?P<uom>{UOM_PATTERN})$",
    flags=re.IGNORECASE
)


QUANTITY_FIELDS = {
    DocumentType.PURCHASE_ORDER: "quantity_ordered",
    DocumentType.GOODS_RECEIPT: "quantity_received",
    DocumentType.INVOICE: "quantity_billed"
}


def is_table_header(
    line: str,
    document_type: DocumentType
) -> bool:

    normalized = " ".join(line.lower().split())

    if document_type == DocumentType.GOODS_RECEIPT:

        return normalized == (
            "product id description quantity received uom"
        )

    return normalized == (
        "product id description qty uom unit price amount"
    )


def extract_table_rows(
    text: str,
    document_type: DocumentType
) -> list[str]:

    rows = []
    inside_table = False

    text = text.replace("\r\n", "\n").replace("\r", "\n")

    for raw_line in text.splitlines():

        line = raw_line.strip()

        if not line:
            continue

        if is_table_header(line, document_type):
            inside_table = True
            continue

        if line.lower().startswith("total amount:"):
            break

        if inside_table:
            rows.append(raw_line.rstrip())

    if not inside_table:
        raise ValueError("Line-item table header not found")

    if not rows:
        raise ValueError("No line-item rows found")

    return rows


def parse_line_item(
    row: str,
    document_type: DocumentType
) -> dict:

    if document_type not in QUANTITY_FIELDS:
        raise ValueError(
            f"Unsupported document type: {document_type}"
        )

    row = row.strip()

    if document_type == DocumentType.GOODS_RECEIPT:
        pattern = RECEIPT_ROW_PATTERN

    else:
        pattern = FINANCIAL_ROW_PATTERN

    match = pattern.fullmatch(row)

    if not match:
        raise ValueError(
            f"Unable to parse line-item row: {row}"
        )

    values = match.groupdict()

    product_id = values["product_id"]

    if product_id is not None:
        product_id = product_id.upper()

    if (
        document_type == DocumentType.PURCHASE_ORDER
        and product_id is None
    ):
        raise ValueError(
            "Purchase order item is missing product ID"
        )

    quantity = int(values["quantity"])

    if (
        document_type != DocumentType.GOODS_RECEIPT
        and quantity <= 0
    ):
        raise ValueError(
            "Quantity must be greater than zero"
        )

    item = {
        "product_id": product_id,
        "description": values["description"].strip(),
        QUANTITY_FIELDS[document_type]: quantity,
        "unit_of_measure": values["uom"].upper()
    }

    if document_type != DocumentType.GOODS_RECEIPT:

        item["unit_price_cents"] = parse_money_to_cents(
            values["unit_price"]
        )

        item["line_total_cents"] = parse_money_to_cents(
            values["line_total"]
        )

    return item

def is_description_continuation(
    row: str,
    previous_row: str
) -> bool:

    if not row.strip():
        return False

    previous_indent = (
        len(previous_row)
        - len(previous_row.lstrip())
    )

    current_indent = (
        len(row)
        - len(row.lstrip())
    )

    if current_indent <= previous_indent:
        return False

    if re.match(
        PRODUCT_PATTERN,
        row.strip(),
        flags=re.IGNORECASE
    ):
        return False

    return bool(
        re.fullmatch(
            r"[A-Za-z][A-Za-z _/&().-]*",
            row.strip()
        )
    )

def extract_native_line_items(
    text: str,
    document_type: DocumentType
) -> list[dict]:

    rows = extract_table_rows(
        text,
        document_type
    )

    items = []
    previous_row = ""

    for index, row in enumerate(rows, start=1):

        try:

            item = parse_line_item(
                row,
                document_type
            )

            items.append(item)
            previous_row = row

        except ValueError as exc:

            if items and is_description_continuation(
                row,
                previous_row
            ):

                items[-1]["description"] += (
                    " " + row.strip()
                )

            else:

                raise ValueError(
                    f"Line item {index}: {exc}"
                ) from exc

    return items

OCR_FINANCIAL_HEADERS = {
    "product id",
    "description",
    "qty",
    "uom",
    "unit price",
    "amount"
}


OCR_RECEIPT_HEADERS = {
    "product id",
    "description",
    "quantity received",
    "uom"
}

def extract_ocr_cells(
    text: str,
    document_type: DocumentType
) -> list[str]:

    lines = [
        line.strip()
        for line in text.splitlines()
        if line.strip()
    ]

    expected_headers = (
        OCR_RECEIPT_HEADERS
        if document_type == DocumentType.GOODS_RECEIPT
        else OCR_FINANCIAL_HEADERS
    )

    header_count = len(expected_headers)

    cells = []
    inside_table = False

    index = 0

    while index < len(lines):

        window = lines[index:index + header_count]

        normalized_window = {
            " ".join(value.lower().split())
            for value in window
        }

        if (
            len(window) == header_count
            and normalized_window == expected_headers
        ):

            inside_table = True
            index += header_count
            continue

        line = lines[index]

        if line.lower().startswith("total amount:"):
            break

        if inside_table:
            cells.append(line)

        index += 1

    if not inside_table:
        raise ValueError(
            "OCR table header not found"
        )

    if not cells:
        raise ValueError(
            "No OCR table cells found"
        )

    return cells


def extract_ocr_line_items(
    text: str,
    document_type: DocumentType
) -> list[dict]:

    cells = extract_ocr_cells(
        text,
        document_type
    )

    items = []
    index = 0

    financial_document = (
        document_type != DocumentType.GOODS_RECEIPT
    )

    while index < len(cells):

        start_index = index

        has_product_id = bool(
            re.fullmatch(
                PRODUCT_PATTERN,
                cells[index],
                flags=re.IGNORECASE
            )
        )

        if has_product_id:

            product_id = cells[index]
            index += 1

        else:

            product_id = None

        if (
            document_type == DocumentType.PURCHASE_ORDER
            and product_id is None
        ):

            raise ValueError(
                f"Missing OCR product ID at cell {index + 1}"
            )

        description_parts = []

        while index < len(cells):

            if re.fullmatch(r"\d+", cells[index]):
                break

            if re.fullmatch(
                PRODUCT_PATTERN,
                cells[index],
                flags=re.IGNORECASE
            ):
                raise ValueError(
                    "Unexpected product ID in description"
                )

            description_parts.append(cells[index])
            index += 1

        if not description_parts:
            raise ValueError(
                "Missing OCR product description"
            )

        required_cells = 4 if financial_document else 2

        if index + required_cells > len(cells):

            raise ValueError(
                "Incomplete OCR line item"
            )

        quantity = cells[index]
        uom = cells[index + 1]

        row_parts = []

        if product_id is not None:
            row_parts.append(product_id)

        row_parts.extend([
            " ".join(description_parts),
            quantity,
            uom
        ])

        if financial_document:

            row_parts.extend([
                cells[index + 2],
                cells[index + 3]
            ])

        reconstructed_row = " ".join(row_parts)

        try:

            item = parse_line_item(
                reconstructed_row,
                document_type
            )

        except ValueError as exc:

            raise ValueError(
                f"OCR item {len(items) + 1}, "
                f"starting at cell {start_index + 1}: {exc}"
            ) from exc

        items.append(item)

        index += required_cells

    return items

def extract_line_items(
    text: str,
    document_type: DocumentType
) -> list[dict]:

    if document_type not in QUANTITY_FIELDS:

        raise ValueError(
            f"Unsupported document type: {document_type}"
        )

    lines = text.splitlines()

    has_native_header = any(
        is_table_header(line, document_type)
        for line in lines
    )

    if has_native_header:

        return extract_native_line_items(
            text,
            document_type
        )

    return extract_ocr_line_items(
        text,
        document_type
    )