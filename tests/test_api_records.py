
from datetime import date

import pytest

from fastapi.testclient import TestClient

from app.main import create_app
from app.database.connection import get_connection

from app.database.repository import (
    insert_supplier,
    insert_product,
    insert_purchase_order,
    insert_goods_receipt,
    insert_invoice,
)

from app.schemas.supplier import Supplier
from app.schemas.product import Product

from app.schemas.purchase_order import (
    PurchaseOrder,
    PurchaseOrderItem,
)

from app.schemas.goods_receipt import (
    GoodsReceipt,
    GoodsReceiptItem,
)

from app.schemas.invoice import (
    Invoice,
    InvoiceItem,
)


BASE_URL = "/api/v1"


@pytest.fixture
def api_client(tmp_path):

    db_path = tmp_path / "test.db"

    app = create_app(db_path=db_path)

    with TestClient(app) as client:

        conn = get_connection(db_path)

        try:

            supplier = Supplier(
                supplier_id="SUP-001",
                supplier_name="Test Supplier",
                email="supplier@example.com",
                address="Test Address",
            )

            product = Product(
                product_id="PROD-001",
                sku="SKU-001",
                product_name="Industrial Bearing",
                category="Industrial",
                unit_price_cents=5000,
                unit_of_measure="EA",
            )

            purchase_order = PurchaseOrder(
                po_id="PO-001",
                supplier_id="SUP-001",
                order_date=date(2026, 12, 1),
                currency="USD",
                total_amount_cents=50000,
                items=[
                    PurchaseOrderItem(
                        po_item_id="POI-001",
                        product_id="PROD-001",
                        description="Industrial Bearing",
                        quantity_ordered=10,
                        unit_price_cents=5000,
                        unit_of_measure="EA",
                        line_total_cents=50000,
                    )
                ],
            )

            receipt = GoodsReceipt(
                receipt_id="GR-001",
                po_id="PO-001",
                receipt_date=date(2026, 12, 5),
                items=[
                    GoodsReceiptItem(
                        receipt_item_id="GRI-001",
                        product_id="PROD-001",
                        description="Industrial Bearing",
                        quantity_received=10,
                        unit_of_measure="EA",
                    )
                ],
            )

            invoice = Invoice(
                invoice_id="INV-001",
                invoice_number="SUP-INV-001",
                po_id="PO-001",
                supplier_id="SUP-001",
                invoice_date=date(2026, 12, 6),
                currency="USD",
                total_amount_cents=50000,
                items=[
                    InvoiceItem(
                        invoice_item_id="INVI-001",
                        product_id="PROD-001",
                        description="Industrial Bearing",
                        quantity_billed=10,
                        unit_price_cents=5000,
                        unit_of_measure="EA",
                        line_total_cents=50000,
                    )
                ],
            )

            insert_supplier(conn, supplier)
            insert_product(conn, product)
            insert_purchase_order(conn, purchase_order)
            insert_goods_receipt(conn, receipt)
            insert_invoice(conn, invoice)

            conn.commit()

        finally:

            conn.close()

        yield client


def test_retrieve_purchase_order(api_client):

    response = api_client.get(
        f"{BASE_URL}/purchase-orders/PO-001"
    )

    assert response.status_code == 200

    data = response.json()

    assert data["po_id"] == "PO-001"
    assert data["supplier_id"] == "SUP-001"
    assert data["currency"] == "USD"
    assert data["total_amount_cents"] == 50000
    assert data["order_date"] == "2026-12-01"


def test_purchase_order_items(api_client):

    response = api_client.get(
        f"{BASE_URL}/purchase-orders/PO-001"
    )

    assert response.status_code == 200

    items = response.json()["items"]

    assert len(items) == 1
    assert items[0]["product_id"] == "PROD-001"
    assert items[0]["quantity_ordered"] == 10
    assert items[0]["unit_price_cents"] == 5000
    assert items[0]["line_total_cents"] == 50000


def test_retrieve_goods_receipt(api_client):

    response = api_client.get(
        f"{BASE_URL}/goods-receipts/GR-001"
    )

    assert response.status_code == 200

    data = response.json()

    assert data["receipt_id"] == "GR-001"
    assert data["po_id"] == "PO-001"
    assert data["receipt_date"] == "2026-12-05"


def test_goods_receipt_items(api_client):

    response = api_client.get(
        f"{BASE_URL}/goods-receipts/GR-001"
    )

    assert response.status_code == 200

    items = response.json()["items"]

    assert len(items) == 1
    assert items[0]["product_id"] == "PROD-001"
    assert items[0]["quantity_received"] == 10


def test_retrieve_invoice(api_client):

    response = api_client.get(
        f"{BASE_URL}/invoices/INV-001"
    )

    assert response.status_code == 200

    data = response.json()

    assert data["invoice_id"] == "INV-001"
    assert data["invoice_number"] == "SUP-INV-001"
    assert data["po_id"] == "PO-001"
    assert data["supplier_id"] == "SUP-001"
    assert data["currency"] == "USD"
    assert data["total_amount_cents"] == 50000
    assert data["invoice_date"] == "2026-12-06"


def test_invoice_items(api_client):

    response = api_client.get(
        f"{BASE_URL}/invoices/INV-001"
    )

    assert response.status_code == 200

    items = response.json()["items"]

    assert len(items) == 1
    assert items[0]["product_id"] == "PROD-001"
    assert items[0]["quantity_billed"] == 10
    assert items[0]["unit_price_cents"] == 5000
    assert items[0]["line_total_cents"] == 50000


@pytest.mark.parametrize(
    "endpoint",
    [
        "/purchase-orders/NONEXISTENT",
        "/goods-receipts/NONEXISTENT",
        "/invoices/NONEXISTENT",
    ],
)
def test_record_not_found(api_client, endpoint):

    response = api_client.get(
        f"{BASE_URL}{endpoint}"
    )

    assert response.status_code == 404
    assert (
        response.json()["error"]["code"]
        == "NOT_FOUND"
    )

    assert (
        "not found"
        in response.json()["error"]["message"]
    )


@pytest.mark.parametrize(
    "endpoint",
    [
        "/purchase-orders/PO-001",
        "/goods-receipts/GR-001",
        "/invoices/INV-001",
    ],
)
def test_retrieval_from_empty_database(
    tmp_path,
    endpoint,
):

    app = create_app(
        db_path=tmp_path / "empty.db"
    )

    with TestClient(app) as client:

        response = client.get(
            f"{BASE_URL}{endpoint}"
        )

        assert response.status_code == 404


@pytest.mark.parametrize(
    "endpoint,model",
    [
        (
            "/purchase-orders/PO-001",
            PurchaseOrder,
        ),
        (
            "/goods-receipts/GR-001",
            GoodsReceipt,
        ),
        (
            "/invoices/INV-001",
            Invoice,
        ),
    ],
)
def test_response_schema(
    api_client,
    endpoint,
    model,
):

    response = api_client.get(
        f"{BASE_URL}{endpoint}"
    )

    assert response.status_code == 200

    entity = model.model_validate(
        response.json()
    )

    assert isinstance(entity, model)


def test_openapi_record_endpoints(api_client):

    response = api_client.get("/openapi.json")

    assert response.status_code == 200

    paths = response.json()["paths"]

    assert "/api/v1/purchase-orders/{po_id}" in paths

    assert "/api/v1/goods-receipts/{receipt_id}" in paths

    assert "/api/v1/invoices/{invoice_id}" in paths
