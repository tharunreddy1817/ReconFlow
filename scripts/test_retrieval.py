from contextlib import closing

from app.database.connection import get_connection

from app.database.repository import (
    get_all_po_ids,
    get_transaction_bundle,
    get_purchase_order_summary,
    get_orders_without_receipts,
    get_duplicate_invoice_numbers
)


with closing(get_connection()) as conn:

    po_ids = get_all_po_ids(conn)

    print("Total purchase orders:", len(po_ids))

    assert po_ids, "No purchase orders found"

    po_id = po_ids[0]

    bundle = get_transaction_bundle(conn, po_id)
    assert bundle is not None, f"No transaction bundle found for purchase order {po_id}"

    print("\nTransaction Bundle")
    print("-" * 40)

    print("Purchase Order:", po_id)
    print("Supplier:", bundle["supplier"].supplier_name)
    print("Ordered Items:", len(bundle["purchase_order"].items))
    print("Goods Receipts:", len(bundle["goods_receipts"]))
    print("Invoices:", len(bundle["invoices"]))

    print("\nPurchase Order Summary")
    print("-" * 40)

    summaries = get_purchase_order_summary(conn)

    for summary in summaries[:3]:
        print(summary)

    print("\nMissing Receipts")
    print("-" * 40)

    missing = get_orders_without_receipts(conn)

    print("Orders without receipts:", len(missing))
    print("Examples:", missing[:5])

    print("\nPotential Duplicate Invoices")
    print("-" * 40)

    duplicates = get_duplicate_invoice_numbers(conn)

    print("Duplicate groups:", len(duplicates))

    for duplicate in duplicates[:5]:
        print(duplicate)

    assert bundle["purchase_order"].po_id == po_id
    assert len(summaries) == len(po_ids)
    assert get_transaction_bundle(conn, "INVALID-PO") is None

    print("\nRetrieval tests passed!")

