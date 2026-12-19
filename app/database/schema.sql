PRAGMA foreign_keys = ON;

-- 1. Suppliers
CREATE TABLE IF NOT EXISTS suppliers (
    supplier_id TEXT PRIMARY KEY NOT NULL,
    supplier_name TEXT NOT NULL,
    email TEXT,
    address TEXT
);

-- 2. Products
CREATE TABLE IF NOT EXISTS products (
    product_id TEXT PRIMARY KEY NOT NULL,
    sku TEXT NOT NULL,
    product_name TEXT NOT NULL,
    category TEXT,
    unit_price_cents INTEGER NOT NULL CHECK (unit_price_cents >= 0),
    unit_of_measure TEXT NOT NULL DEFAULT 'EA'
);

-- 3. Purchase Orders
CREATE TABLE IF NOT EXISTS purchase_orders (
    po_id TEXT PRIMARY KEY NOT NULL,
    supplier_id TEXT NOT NULL,
    order_date TEXT NOT NULL,
    currency TEXT NOT NULL DEFAULT 'USD' CHECK (currency = 'USD'),
    total_amount_cents INTEGER NOT NULL CHECK (total_amount_cents >= 0),

    FOREIGN KEY (supplier_id) REFERENCES suppliers(supplier_id)
);

-- 4. Purchase Order Items
CREATE TABLE IF NOT EXISTS purchase_order_items (
    po_item_id TEXT PRIMARY KEY NOT NULL,
    po_id TEXT NOT NULL,
    product_id TEXT NOT NULL,
    description TEXT NOT NULL,
    quantity_ordered INTEGER NOT NULL CHECK (quantity_ordered > 0),
    unit_price_cents INTEGER NOT NULL CHECK (unit_price_cents >= 0),
    unit_of_measure TEXT NOT NULL DEFAULT 'EA',
    line_total_cents INTEGER NOT NULL CHECK (line_total_cents >= 0),

    FOREIGN KEY (po_id) REFERENCES purchase_orders(po_id),
    FOREIGN KEY (product_id) REFERENCES products(product_id)
);

-- 5. Goods Receipts
CREATE TABLE IF NOT EXISTS goods_receipts (
    receipt_id TEXT PRIMARY KEY NOT NULL,
    po_id TEXT NOT NULL,
    receipt_date TEXT NOT NULL,

    FOREIGN KEY (po_id) REFERENCES purchase_orders(po_id)
);

-- 6. Goods Receipt Items
CREATE TABLE IF NOT EXISTS goods_receipt_items (
    receipt_item_id TEXT PRIMARY KEY NOT NULL,
    receipt_id TEXT NOT NULL,
    product_id TEXT,
    description TEXT NOT NULL,
    quantity_received INTEGER NOT NULL CHECK (quantity_received >= 0),
    unit_of_measure TEXT NOT NULL DEFAULT 'EA',

    FOREIGN KEY (receipt_id) REFERENCES goods_receipts(receipt_id),
    FOREIGN KEY (product_id) REFERENCES products(product_id)
);

-- 7. Invoices
CREATE TABLE IF NOT EXISTS invoices (
    invoice_id TEXT PRIMARY KEY NOT NULL,
    invoice_number TEXT NOT NULL,
    po_id TEXT NOT NULL,
    supplier_id TEXT NOT NULL,
    invoice_date TEXT NOT NULL,
    currency TEXT NOT NULL DEFAULT 'USD' CHECK (currency = 'USD'),
    total_amount_cents INTEGER NOT NULL CHECK (total_amount_cents >= 0),

    FOREIGN KEY (po_id) REFERENCES purchase_orders(po_id),
    FOREIGN KEY (supplier_id) REFERENCES suppliers(supplier_id)
);

-- 8. Invoice Items
CREATE TABLE IF NOT EXISTS invoice_items (
    invoice_item_id TEXT PRIMARY KEY NOT NULL,
    invoice_id TEXT NOT NULL,
    product_id TEXT,
    description TEXT NOT NULL,
    quantity_billed INTEGER NOT NULL CHECK (quantity_billed > 0),
    unit_price_cents INTEGER NOT NULL CHECK (unit_price_cents >= 0),
    unit_of_measure TEXT NOT NULL DEFAULT 'EA',
    line_total_cents INTEGER NOT NULL CHECK (line_total_cents >= 0),

    FOREIGN KEY (invoice_id) REFERENCES invoices(invoice_id),
    FOREIGN KEY (product_id) REFERENCES products(product_id)
);


-- Indexes for faster queries

CREATE INDEX IF NOT EXISTS idx_po_supplier
ON purchase_orders(supplier_id);

CREATE INDEX IF NOT EXISTS idx_po_items_po
ON purchase_order_items(po_id);

CREATE INDEX IF NOT EXISTS idx_receipts_po
ON goods_receipts(po_id);

CREATE INDEX IF NOT EXISTS idx_receipt_items_receipt
ON goods_receipt_items(receipt_id);

CREATE INDEX IF NOT EXISTS idx_invoices_po
ON invoices(po_id);

CREATE INDEX IF NOT EXISTS idx_invoice_items_invoice
ON invoice_items(invoice_id);

CREATE INDEX IF NOT EXISTS idx_invoice_supplier_number
ON invoices(supplier_id, invoice_number);