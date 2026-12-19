from pathlib import Path
from contextlib import closing

from app.database.connection import get_connection, SCHEMA_PATH
from app.database.repository import insert_supplier, insert_product
from app.schemas.supplier import Supplier
from app.schemas.product import Product


with closing(get_connection(Path(":memory:"))) as conn:
    conn.executescript(
        SCHEMA_PATH.read_text(encoding="utf-8")
    )

    supplier = Supplier(
        supplier_id="SUP-TEST",
        supplier_name="Test Supplier"
    )

    product = Product(
        product_id="PROD-TEST",
        sku="SKU-TEST",
        product_name="Test Product",
        unit_price_cents=1500
    )

    with conn:
        insert_supplier(conn, supplier)
        insert_product(conn, product)

    suppliers = conn.execute(
        "SELECT * FROM suppliers"
    ).fetchall()

    products = conn.execute(
        "SELECT * FROM products"
    ).fetchall()

    print("Suppliers:", len(suppliers))
    print("Products:", len(products))

    print(dict(suppliers[0]))
    print(dict(products[0]))

    assert len(suppliers) == 1
    assert len(products) == 1

    print("Repository test passed!")

