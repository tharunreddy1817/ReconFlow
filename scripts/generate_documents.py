import json
from importlib import import_module
from pathlib import Path
from xml.sax.saxutils import escape

try:
    colors = import_module("reportlab.lib.colors")
    A4 = import_module("reportlab.lib.pagesizes").A4
    getSampleStyleSheet = import_module("reportlab.lib.styles").getSampleStyleSheet
    platypus = import_module("reportlab.platypus")
    SimpleDocTemplate = platypus.SimpleDocTemplate
    Paragraph = platypus.Paragraph
    Spacer = platypus.Spacer
    Table = platypus.Table
    TableStyle = platypus.TableStyle
except ModuleNotFoundError as exc:
    if exc.name == "reportlab" or (exc.name and exc.name.startswith("reportlab.")):
        raise ImportError(
            "ReportLab is required to generate PDFs. Install it with: pip install reportlab"
        ) from exc
    raise

ROOT_DIR = Path(__file__).resolve().parents[1]

DATA_DIR = ROOT_DIR / "data" / "synthetic"
OUTPUT_DIR = ROOT_DIR / "data" / "documents" / "native"

STYLES = getSampleStyleSheet()

def load_json(filename):
    with open(DATA_DIR / filename, "r", encoding="utf-8") as file:
        return json.load(file)


def format_money(cents):
    return f"{cents / 100:,.2f}"


def make_paragraph(value):
    return Paragraph(
        escape(str(value)),
        STYLES["Normal"]
    )


def create_table(rows, column_widths):
    table = Table(
        rows,
        colWidths=column_widths,
        repeatRows=1
    )

    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#243447")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ALIGN", (2, 1), (-1, -1), "RIGHT"),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 10),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 1), (-1, -1), 7),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1),
         [colors.white, colors.HexColor("#F1F5F9")]),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.lightgrey),
    ]))

    return table

def create_pdf(
    filename,
    title,
    metadata,
    headers,
    items,
    column_widths,
    total=None
):
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    document = SimpleDocTemplate(
        str(OUTPUT_DIR / filename),
        pagesize=A4,
        rightMargin=40,
        leftMargin=40,
        topMargin=40,
        bottomMargin=40
    )

    elements = []

    elements.append(
        Paragraph(title, STYLES["Title"])
    )

    elements.append(Spacer(1, 20))

    for label, value in metadata.items():
        elements.append(
            Paragraph(
                f"<b>{escape(str(label))}:</b> "
                f"{escape(str(value))}",
                STYLES["Normal"]
            )
        )

        elements.append(Spacer(1, 6))

    elements.append(Spacer(1, 20))

    rows = [headers] + items

    elements.append(
        create_table(rows, column_widths)
    )

    if total is not None:
        elements.append(Spacer(1, 20))

        elements.append(
            Paragraph(
                f"<b>Total Amount: {escape(str(total))}</b>",
                STYLES["Heading2"]
            )
        )

    document.build(elements)

def generate_purchase_order_pdf(po, supplier):

    metadata = {
        "Purchase Order ID": po["po_id"],
        "Supplier ID": po["supplier_id"],
        "Supplier": supplier.get(
            "name",
            supplier.get("supplier_name", po["supplier_id"])
        ),
        "Order Date": po["order_date"],
        "Currency": po["currency"],
    }

    headers = [
        "Product ID",
        "Description",
        "Qty",
        "UOM",
        "Unit Price",
        "Amount"
    ]

    items = []

    for item in po["items"]:
        items.append([
            item["product_id"],
            make_paragraph(item["description"]),
            item["quantity_ordered"],
            item["unit_of_measure"],
            format_money(item["unit_price_cents"]),
            format_money(item["line_total_cents"])
        ])

    create_pdf(
        filename=f'{po["po_id"]}.pdf',
        title="PURCHASE ORDER",
        metadata=metadata,
        headers=headers,
        items=items,
        column_widths=[75, 155, 40, 40, 75, 85],
        total=(
            f'{po["currency"]} '
            f'{format_money(po["total_amount_cents"])}'
        )
    )

def generate_goods_receipt_pdf(receipt):

    metadata = {
        "Receipt ID": receipt["receipt_id"],
        "Purchase Order ID": receipt["po_id"],
        "Receipt Date": receipt["receipt_date"]
    }

    headers = [
        "Product ID",
        "Description",
        "Quantity Received",
        "UOM"
    ]

    items = []

    for item in receipt["items"]:
        items.append([
            item["product_id"] or "",
            make_paragraph(item["description"]),
            item["quantity_received"],
            item["unit_of_measure"]
        ])

    create_pdf(
        filename=f'{receipt["receipt_id"]}.pdf',
        title="GOODS RECEIPT NOTE",
        metadata=metadata,
        headers=headers,
        items=items,
        column_widths=[85, 215, 120, 50]
    )

def generate_invoice_pdf(invoice, supplier):

    metadata = {
        "Invoice ID": invoice["invoice_id"],
        "Invoice Number": invoice["invoice_number"],
        "Purchase Order ID": invoice["po_id"],
        "Supplier ID": invoice["supplier_id"],
        "Supplier": supplier.get(
            "name",
            supplier.get(
                "supplier_name",
                invoice["supplier_id"]
            )
        ),
        "Invoice Date": invoice["invoice_date"],
        "Currency": invoice["currency"]
    }

    headers = [
        "Product ID",
        "Description",
        "Qty",
        "UOM",
        "Unit Price",
        "Amount"
    ]

    items = []

    for item in invoice["items"]:
        items.append([
            item["product_id"] or "",
            make_paragraph(item["description"]),
            item["quantity_billed"],
            item["unit_of_measure"],
            format_money(item["unit_price_cents"]),
            format_money(item["line_total_cents"])
        ])

    create_pdf(
        filename=f'{invoice["invoice_id"]}.pdf',
        title="SUPPLIER INVOICE",
        metadata=metadata,
        headers=headers,
        items=items,
        column_widths=[75, 155, 40, 40, 75, 85],
        total=(
            f'{invoice["currency"]} '
            f'{format_money(invoice["total_amount_cents"])}'
        )
    )

def main():

    suppliers = load_json("suppliers.json")
    purchase_orders = load_json("purchase_orders.json")
    goods_receipts = load_json("goods_receipts.json")
    invoices = load_json("invoices.json")

    supplier_lookup = {
        supplier["supplier_id"]: supplier
        for supplier in suppliers
    }

    print("Generating purchase order PDFs...")

    for po in purchase_orders:
        supplier = supplier_lookup.get(
            po["supplier_id"], {}
        )
        generate_purchase_order_pdf(po, supplier)

    print("Generating goods receipt PDFs...")

    for receipt in goods_receipts:
        generate_goods_receipt_pdf(receipt)

    print("Generating invoice PDFs...")

    for invoice in invoices:
        supplier = supplier_lookup.get(
            invoice["supplier_id"], {}
        )
        generate_invoice_pdf(invoice, supplier)

    total = (
        len(purchase_orders)
        + len(goods_receipts)
        + len(invoices)
    )

    print("\nDocument generation completed.")
    print(f"Purchase Orders: {len(purchase_orders)}")
    print(f"Goods Receipts: {len(goods_receipts)}")
    print(f"Invoices: {len(invoices)}")
    print(f"Total PDFs: {total}")
    print(f"Output Directory: {OUTPUT_DIR}")


if __name__ == "__main__":
    main()