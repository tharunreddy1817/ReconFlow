import json
from pathlib import Path
from contextlib import closing

from app.database.connection import (
    get_connection,
    initialize_database
)

from app.database.repository import (
    insert_supplier,
    insert_product,
    insert_purchase_order,
    insert_goods_receipt,
    insert_invoice
)

from app.database.connection import (
    DB_PATH,
    get_connection,
    initialize_database,
)

from app.schemas.supplier import Supplier
from app.schemas.product import Product
from app.schemas.purchase_order import PurchaseOrder
from app.schemas.goods_receipt import GoodsReceipt
from app.schemas.invoice import Invoice


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data" / "synthetic"

def load_json(filename, model):
    file_path = DATA_DIR / filename

    with file_path.open("r", encoding="utf-8") as file:
        records = json.load(file)

    return [
        model.model_validate(record)
        for record in records
    ]

def import_data(db_path: str | Path = DB_PATH):
    db_path = Path(db_path)
    initialize_database(db_path)

    suppliers = load_json("suppliers.json", Supplier)
    products = load_json("products.json", Product)

    purchase_orders = load_json(
        "purchase_orders.json", PurchaseOrder
    )

    goods_receipts = load_json(
        "goods_receipts.json", GoodsReceipt
    )

    invoices = load_json("invoices.json", Invoice)

    with closing(get_connection(Path(db_path))) as conn:

        with conn:
            for supplier in suppliers:
                insert_supplier(conn, supplier)

            for product in products:
                insert_product(conn, product)

            for po in purchase_orders:
                insert_purchase_order(conn, po)

            for receipt in goods_receipts:
                insert_goods_receipt(conn, receipt)

            for invoice in invoices:
                insert_invoice(conn, invoice)

    print("Data imported successfully!")
    print(f"Suppliers: {len(suppliers)}")
    print(f"Products: {len(products)}")
    print(f"Purchase Orders: {len(purchase_orders)}")
    print(f"Goods Receipts: {len(goods_receipts)}")
    print(f"Invoices: {len(invoices)}")

def print_database_stats(db_path: str | Path = DB_PATH):
    tables = [
        "suppliers",
        "products",
        "purchase_orders",
        "purchase_order_items",
        "goods_receipts",
        "goods_receipt_items",
        "invoices",
        "invoice_items"
    ]

    print("\nDatabase Statistics")
    print("-" * 40)

    with closing(get_connection(Path(db_path))) as conn:
        for table in tables:
            count = conn.execute(
                f"SELECT COUNT(*) FROM {table}"
            ).fetchone()[0]

            print(f"{table:<25} {count:>6}")

if __name__ == "__main__":
    import_data()
    print_database_stats()