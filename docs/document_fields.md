# ReconFlow — Document Fields and Entity Design

## 1. Overview

ReconFlow uses eight core entities to represent procurement documents and perform three-way invoice reconciliation.

All entities are implemented using Pydantic models in the `app/schemas/` directory.

The three primary documents are:

- Purchase Order (PO): What was ordered.
- Goods Receipt Note (GRN): What was received.
- Supplier Invoice: What was billed.

## 2. Field Requirement Conventions

| Requirement | Meaning |
|---|---|
| Required | Must be provided and cannot be null |
| Non-empty | Required string or list with at least one element |
| Optional | Can be omitted or assigned None |
| Default | Uses a predefined value when omitted |

## 3. Supplier

**Source file:** `app/schemas/supplier.py`

**Purpose:** Stores information about suppliers.

| Attribute | Type | Requirement | Constraint |
|---|---|---|---|
| supplier_id | str | Non-empty | Unique identifier |
| supplier_name | str | Non-empty | Minimum length 1 |
| email | str or None | Optional | Defaults to None |
| address | str or None | Optional | Defaults to None |

**Primary key:** supplier_id

## 4. Product

**Source file:** `app/schemas/product.py`

**Purpose:** Maintains the canonical product catalog.

| Attribute | Type | Requirement | Constraint |
|---|---|---|---|
| product_id | str | Non-empty | Unique identifier |
| sku | str | Non-empty | Unique catalog SKU |
| product_name | str | Non-empty | Minimum length 1 |
| category | str or None | Optional | Defaults to None |
| unit_price_cents | int | Required | Greater than or equal to 0 |
| unit_of_measure | str | Default | EA |

**Primary key:** product_id

The catalog price is a reference price. The purchase order contains the actual agreed purchase price.

## 5. PurchaseOrder

**Source file:** `app/schemas/purchase_order.py`

**Purpose:** Represents an order placed with a supplier.

| Attribute | Type | Requirement | Constraint |
|---|---|---|---|
| po_id | str | Non-empty | Unique identifier |
| supplier_id | str | Non-empty | References Supplier |
| order_date | date | Required | Valid date |
| currency | Literal["USD"] | Default | USD only |
| total_amount_cents | int | Required | Greater than or equal to 0 |
| items | list[PurchaseOrderItem] | Non-empty | At least one item |

**Primary key:** po_id

**Foreign key:** supplier_id

## 6. PurchaseOrderItem

**Source file:** `app/schemas/purchase_order.py`

**Purpose:** Represents an individual product ordered within a purchase order.

| Attribute | Type | Requirement | Constraint |
|---|---|---|---|
| po_item_id | str | Non-empty | Unique identifier |
| product_id | str | Non-empty | References Product |
| description | str | Non-empty | Minimum length 1 |
| quantity_ordered | int | Required | Greater than 0 |
| unit_price_cents | int | Required | Greater than or equal to 0 |
| unit_of_measure | str | Default | EA |
| line_total_cents | int | Required | Greater than or equal to 0 |

**Primary key:** po_item_id

**Foreign key:** product_id

The parent purchase order ID is stored as an additional foreign key in the database table.

## 7. GoodsReceipt

**Source file:** `app/schemas/goods_receipt.py`

**Purpose:** Records products physically received against a purchase order.

| Attribute | Type | Requirement | Constraint |
|---|---|---|---|
| receipt_id | str | Non-empty | Unique identifier |
| po_id | str | Non-empty | References PurchaseOrder |
| receipt_date | date | Required | Valid date |
| items | list[GoodsReceiptItem] | Non-empty | At least one item |

**Primary key:** receipt_id

**Foreign key:** po_id

Multiple goods receipts can reference the same purchase order.

A missing goods receipt is represented by the absence of a receipt record.

## 8. GoodsReceiptItem

**Source file:** `app/schemas/goods_receipt.py`

**Purpose:** Records the quantity received for an individual product.

| Attribute | Type | Requirement | Constraint |
|---|---|---|---|
| receipt_item_id | str | Non-empty | Unique identifier |
| product_id | str or None | Optional | References Product if known |
| description | str | Non-empty | Minimum length 1 |
| quantity_received | int | Required | Greater than or equal to 0 |
| unit_of_measure | str | Default | EA |

**Primary key:** receipt_item_id

**Optional foreign key:** product_id

The parent receipt ID is stored as an additional foreign key in the database table.

## 9. Invoice

**Source file:** `app/schemas/invoice.py`

**Purpose:** Represents a supplier's request for payment.

| Attribute | Type | Requirement | Constraint |
|---|---|---|---|
| invoice_id | str | Non-empty | Unique internal identifier |
| invoice_number | str | Non-empty | Duplicate values allowed |
| po_id | str | Non-empty | References PurchaseOrder |
| supplier_id | str | Non-empty | References Supplier |
| invoice_date | date | Required | Valid date |
| currency | Literal["USD"] | Default | USD only |
| total_amount_cents | int | Required | Greater than or equal to 0 |
| items | list[InvoiceItem] | Non-empty | At least one item |

**Primary key:** invoice_id

**Foreign keys:** po_id, supplier_id

The internal invoice ID uniquely identifies each stored invoice record. Supplier invoice numbers are not required to be unique because duplicate submissions must be preserved for investigation.

## 10. InvoiceItem

**Source file:** `app/schemas/invoice.py`

**Purpose:** Represents an individual product for which payment is requested.

| Attribute | Type | Requirement | Constraint |
|---|---|---|---|
| invoice_item_id | str | Non-empty | Unique identifier |
| product_id | str or None | Optional | References Product if known |
| description | str | Non-empty | Minimum length 1 |
| quantity_billed | int | Required | Greater than 0 |
| unit_price_cents | int | Required | Greater than or equal to 0 |
| unit_of_measure | str | Default | EA |
| line_total_cents | int | Required | Greater than or equal to 0 |

**Primary key:** invoice_item_id

**Optional foreign key:** product_id

The parent invoice ID is stored as an additional foreign key in the database table.

## 11. Entity Relationships

| Parent Entity | Related Entity | Relationship |
|---|---|---|
| Supplier | PurchaseOrder | One-to-many |
| Supplier | Invoice | One-to-many |
| PurchaseOrder | PurchaseOrderItem | One-to-many |
| PurchaseOrder | GoodsReceipt | One-to-many |
| PurchaseOrder | Invoice | One-to-many |
| GoodsReceipt | GoodsReceiptItem | One-to-many |
| Invoice | InvoiceItem | One-to-many |
| Product | PurchaseOrderItem | One-to-many |
| Product | GoodsReceiptItem | One-to-many, optional product reference |
| Product | InvoiceItem | One-to-many, optional product reference |

## 12. Monetary Representation

All monetary values are stored as integer cents to avoid floating-point precision errors.

| Actual Amount | Stored Value |
|---|---|
| $0.99 | 99 |
| $15.50 | 1550 |
| $25.00 | 2500 |
| $1,700.00 | 170000 |

Expected line total:

Line Total = Quantity × Unit Price

Expected document total:

Document Total = Sum of Line Totals

Arithmetic discrepancies in incoming documents must be preserved for later investigation rather than automatically corrected during schema validation.

## 13. Validation Responsibilities

### Pydantic Schemas

- Validate required attributes.
- Validate supported data types.
- Reject empty required strings and lists.
- Validate quantity and monetary ranges.
- Restrict currency to USD.
- Support optional product identifiers.

### SQLite Database

- Enforce primary key uniqueness.
- Enforce foreign key relationships.
- Maintain persistent document records.
- Support multiple receipts and invoices per purchase order.

### Reconciliation Engine

- Detect quantity mismatches.
- Detect price discrepancies.
- Detect missing goods receipts.
- Detect duplicate invoices.
- Detect unmatched products.
- Evaluate cumulative quantities.
- Identify arithmetic inconsistencies.

Schema validation must not reject validly structured documents simply because they contain business discrepancies.

## 14. Product Matching Design

Purchase order items contain known canonical product identifiers.

Goods receipt and invoice items may contain missing product identifiers or different product descriptions.

Example:

| Document | Product ID | Description |
|---|---|---|
| Purchase Order | P-001 | Logitech Wireless Keyboard K270 |
| Goods Receipt | None | Logitech K270 Keyboard |
| Invoice | None | LOGI K270 WL KB |

The matching subsystem implements exact, fuzzy, semantic and hybrid matching. Runtime reconciliation supports exact, fuzzy and hybrid strategies, with calibrated fuzzy matching as the default.

## 15. MVP Assumptions and Limitations

- Only USD transactions are supported.
- Monetary values are represented using integer cents.
- Product quantities are represented using whole numbers.
- Physical products are supported.
- Taxes, shipping charges and discounts are excluded.
- EA is the default unit of measure.
- Unit-of-measure conversions are excluded.
- Partial deliveries are supported.
- Multiple invoices and receipts per purchase order are supported.
- Duplicate invoice records are preserved.
- Supplier contact information is optional.
- Purchase order references are required in validated documents.
- Unknown product identifiers are permitted in receipts and invoices.
- Real financial payments are not executed.
- Investigation report approval does not authorize payment.

## 16. Known Validation Limitations

The original entity schemas had the following validation limitations. This historical list is not a comprehensive description of current validation:

- Email format validation.
- Whitespace-only string rejection.
- Strict integer input types.
- Restricted units of measure.
- Unknown attribute rejection.
- Cross-record uniqueness.
- Foreign key existence.

SQLite now enforces primary and foreign key constraints. Application services and reconciliation rules provide additional validation.

## 17. Implementation Status

- All eight Pydantic entity classes implemented.
- Entity imports verified successfully.
- Initial validation tests completed by the developer.
- SQLite persistence implemented.
- Deterministic reconciliation implemented.
- Document extraction and ingestion implemented.
- Intelligent product resolution implemented.
- Investigation persistence and human review implemented.