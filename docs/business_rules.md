# ReconFlow — Reconciliation Business Rules

## 1. Overview

ReconFlow performs three-way invoice reconciliation by comparing purchase orders, goods receipts, and supplier invoices.

The objective is to determine whether a supplier invoice is supported by authorized purchases and actual deliveries, identify discrepancies, and recommend appropriate resolutions for human review.

The reconciliation engine uses deterministic business rules to detect exceptions. An AI agent can investigate detected exceptions and generate evidence-based recommendations.

## 2. Three-Way Matching

| Document | Purpose | Information Used |
|---|---|---|
| Purchase Order (PO) | What was ordered | Products, ordered quantities, agreed prices |
| Goods Receipt (GRN) | What was received | Products, received quantities |
| Supplier Invoice | What was billed | Products, billed quantities, billed prices |

The reconciliation process compares corresponding product line items across these documents.

## 3. Reconciliation Results

| Result | Description |
|---|---|
| MATCHED | No blocking discrepancies detected |
| QUANTITY_MISMATCH | Billed quantity exceeds supported quantity |
| PRICE_MISMATCH | Invoice price differs from agreed purchase price |
| MISSING_RECEIPT | No goods receipt exists for the purchase order |
| DUPLICATE_INVOICE | Potential duplicate supplier invoice submission |
| UNMATCHED_PRODUCT | Invoice product cannot be matched to an authorized PO item |

An invoice may contain multiple exceptions simultaneously.

## 4. Rule 1 — Valid Transaction

### Purpose

Determine whether an invoice is supported by its corresponding purchase order and goods receipts.

### Conditions

- Invoice products match authorized purchase order products.
- Goods receipt evidence is available.
- Cumulative billed quantities do not exceed ordered quantities.
- Cumulative billed quantities do not exceed received quantities.
- Invoice unit prices match purchase order unit prices.
- No duplicate invoice is detected.
- No other blocking discrepancy exists.

### Example

| Attribute | Value |
|---|---|
| Ordered quantity | 100 |
| Received quantity | 100 |
| Billed quantity | 100 |
| PO unit price | $25 |
| Invoice unit price | $25 |
| Invoice total | $2,500 |

### Result

MATCHED

### Recommended Action

Send the invoice for human approval.

A matched result does not automatically authorize or execute payment.

## 5. Rule 2 — Quantity Mismatch

### Purpose

Detect invoices that charge for more products than were ordered or received.

### Conditions

A quantity mismatch occurs when the cumulative billed quantity exceeds the minimum of the ordered and received quantities.

Maximum supported quantity:

Q_max = min(Q_ordered, Q_received)

Cumulative billed quantity:

Q_cumulative = Q_previous_billed + Q_current_billed

Unsupported cumulative quantity:

Q_unsupported = max(0, Q_cumulative - Q_max)

For the current invoice, the available supported quantity is:

Q_available = max(0, Q_max - Q_previous_billed)

Unsupported current invoice quantity:

Q_current_unsupported = max(0, Q_current_billed - Q_available)

Disputed amount based on the current invoice price:

Disputed Amount = Q_current_unsupported × Invoice Unit Price

### Example

| Attribute | Value |
|---|---|
| Ordered quantity | 100 |
| Received quantity | 80 |
| Previously billed quantity | 0 |
| Current billed quantity | 100 |
| Invoice unit price | $25 |
| Unsupported quantity | 20 |
| Disputed amount | $500 |

### Result

QUANTITY_MISMATCH

### Recommended Action

- Verify whether additional products were delivered.
- Request missing delivery documentation.
- Request a corrected invoice if the billed quantity is incorrect.
- Hold the invoice for human review.

## 6. Rule 3 — Price Mismatch

### Purpose

Detect differences between the agreed purchase order price and the supplier's billed price.

### Conditions

A price mismatch occurs when:

Invoice Unit Price != Purchase Order Unit Price

Unit price difference:

Price Difference = Invoice Unit Price - PO Unit Price

Total price difference:

Total Difference = Billed Quantity × Price Difference

A positive difference indicates overbilling relative to the PO price.

A negative difference indicates underbilling relative to the PO price.

### Example

| Attribute | Value |
|---|---|
| Ordered quantity | 100 |
| Received quantity | 100 |
| Billed quantity | 100 |
| PO unit price | $25 |
| Invoice unit price | $30 |
| Unit price difference | $5 |
| Total price difference | $500 |

### Result

PRICE_MISMATCH

### Recommended Action

- Verify whether an authorized price change exists.
- Review the original purchase order.
- Request a corrected invoice if necessary.
- Send the discrepancy for human review.

## 7. Rule 4 — Missing Goods Receipt

### Purpose

Detect invoices that do not have recorded delivery evidence.

### Conditions

- A valid purchase order exists.
- A supplier invoice exists.
- No goods receipt record exists for the corresponding purchase order.

A missing receipt is represented by the absence of a receipt record, not an empty goods receipt object.

### Example

| Document | Status |
|---|---|
| Purchase order | Available |
| Goods receipt | Missing |
| Supplier invoice | Available |
| Ordered quantity | 100 |
| Billed quantity | 100 |

### Result

MISSING_RECEIPT

### Recommended Action

- Contact the receiving department.
- Request proof of delivery.
- Verify whether the receipt has been recorded.
- Hold the invoice until delivery evidence is available.

## 8. Rule 5 — Duplicate Invoice

### Purpose

Prevent potential duplicate payments caused by repeated invoice submissions.

### Conditions

A potential duplicate is detected when another invoice record contains the same combination of:

- supplier_id
- invoice_number

The current invoice must not be compared against itself.

### Example

| Internal Invoice ID | Supplier ID | Invoice Number |
|---|---|---|
| INV-REC-001 | SUP-001 | INV-3001 |
| INV-REC-002 | SUP-001 | INV-3001 |

Both records have different internal identifiers but the same supplier ID and supplier invoice number.

### Result

DUPLICATE_INVOICE

### Recommended Action

- Retrieve the previous invoice record.
- Compare invoice dates, amounts, and line items.
- Determine whether the submission is a duplicate or legitimate correction.
- Hold the new invoice for human review.

### Design Considerations

- Duplicate invoice records must be preserved.
- Internal invoice IDs must remain unique.
- Supplier invoice numbers are not globally unique.
- Different suppliers may use identical invoice numbers.
- Suspected duplicate submissions must not automatically contribute to supported billing totals.
- Confirmed duplicate records must be excluded from cumulative billed quantities.
- Unresolved duplicate cases require human investigation.

## 9. Rule 6 — Unmatched Product

### Purpose

Detect invoice products that cannot be matched to an authorized purchase order item.

### Conditions

An unmatched product exception occurs when the matching engine cannot establish a reliable correspondence between an invoice item and a purchase order item.

### Example

| Purchase Order Products | Invoice Products |
|---|---|
| Logitech Keyboard K270 | Logitech Keyboard K270 |
| Dell Monitor 24-inch | Dell Monitor 24-inch |
| Not ordered | HP Laser Printer |

The HP Laser Printer does not have a corresponding authorized purchase order item.

### Result

UNMATCHED_PRODUCT

### Recommended Action

- Review product identifiers and descriptions.
- Check for alternative product names or SKUs.
- Verify whether a product substitution was authorized.
- Request supporting documentation or a corrected invoice.

### Product Matching Approach

ReconFlow implements the following matching methods:

1. Exact product identifier matching.
2. Exact normalized description matching.
3. Fuzzy text matching.
4. Semantic similarity matching.
5. Hybrid fuzzy and semantic matching.

The default runtime strategy is calibrated fuzzy matching. Standalone semantic matching is evaluated separately.

A missing product ID does not automatically indicate an unmatched product.

Low-confidence matches require investigation rather than automatic acceptance.

## 10. Partial Delivery Handling

Partial deliveries are valid when the supplier only bills for quantities supported by the purchase order and actual receipts.

### Example

| Attribute | Value |
|---|---|
| Ordered quantity | 100 |
| Received quantity | 60 |
| Billed quantity | 60 |

Result: MATCHED

The remaining 40 products can be delivered and billed later.

A purchase order does not need to be completely fulfilled before a supported partial invoice can pass reconciliation.

## 11. Multiple Receipts and Invoices

A purchase order may be associated with multiple goods receipts and supplier invoices.

### Example

Purchase order quantity: 100

| Document | Quantity |
|---|---|
| GRN-001 | 60 |
| GRN-002 | 40 |
| INV-001 | 60 |
| INV-002 | 40 |

Total received quantity: 100

Total billed quantity: 100

Result: MATCHED, assuming prices and other checks also pass.

### Cumulative Quantity Rule

Total Received = Sum of corresponding received quantities

Total Billed = Sum of corresponding eligible billed quantities

The cumulative billed quantity must not exceed either the ordered or received quantity.

Only receipts and invoices associated with the relevant purchase order and matched product should contribute to these calculations.

Confirmed duplicate invoices must be excluded.

## 12. Multiple Exceptions

A single invoice may contain more than one discrepancy.

### Example

| Attribute | Value |
|---|---|
| Ordered quantity | 100 |
| Received quantity | 80 |
| Billed quantity | 100 |
| PO unit price | $25 |
| Invoice unit price | $30 |

Detected exceptions:

- QUANTITY_MISMATCH
- PRICE_MISMATCH

The reconciliation engine must preserve all applicable exceptions rather than stopping after detecting the first one.

Disputed amounts from different exceptions must not be blindly added together because their financial impact may overlap.

Quantity and price comparisons should only be performed when a reliable product match exists.

## 13. Document Arithmetic Checks

Monetary values are represented using integer cents.

Expected line total:

Line Total = Quantity × Unit Price

Expected document total:

Document Total = Sum of Line Totals

Reported totals should be compared against calculated totals.

Arithmetic inconsistencies must be preserved and flagged for review rather than silently corrected.

Arithmetic inconsistency detection is implemented as a validation check rather than a separate exception category. Validation issues produce REVIEW_REQUIRED status.

## 14. Reconciliation Workflow

1. Receive a supplier invoice.
2. Validate the document structure.
3. Retrieve the corresponding purchase order.
4. Retrieve associated goods receipts.
5. Retrieve previous relevant invoice records.
6. Check for potential duplicate invoices.
7. Match corresponding product line items.
8. Check delivery evidence.
9. Evaluate cumulative quantities.
10. Compare unit prices.
11. Validate document arithmetic.
12. Collect all applicable exceptions.
13. Generate the reconciliation result.
14. Optionally investigate persisted reconciliation results using the AI agent.
15. Generate evidence-based recommendations.
16. Present the result for human review.
17. Record decisions in the audit trail.

## 15. Reconciliation Output Design

Each reconciliation result contains:

- Invoice ID
- Purchase order ID
- Supplier ID
- Reconciliation status
- Matched product information
- Detected exceptions
- Expected values
- Actual values
- Calculated differences
- Supporting document references
- Recommended actions
- Human review status
- Reconciliation timestamp

The output models are defined in `app/schemas/reconciliation.py` and `app/schemas/reconciliation_persistence.py`.

## 16. MVP Business Policies

| Policy | MVP Approach |
|---|---|
| Supported currency | USD |
| Monetary representation | Integer cents |
| Price tolerance | Zero |
| Quantity tolerance | Zero unsupported billed units |
| Partial deliveries | Supported |
| Multiple goods receipts | Supported |
| Multiple invoices per PO | Supported |
| Multiple exceptions | Supported |
| Duplicate invoice detection | Supplier ID + invoice number |
| Taxes | Excluded |
| Shipping charges | Excluded |
| Discounts | Excluded |
| Unit conversions | Excluded |
| Exception detection | Deterministic rules |
| Exception investigation | AI agent |
| Investigation report approval | Human review |
| Automatic payment | Not supported |

## 17. AI Agent Responsibilities

The AI investigation agent can:

- Retrieve relevant purchase orders, receipts, and invoices.
- Investigate detected discrepancies.
- Retrieve supporting transaction history.
- Explain possible causes of exceptions.
- Recommend appropriate resolution steps.
- Provide evidence supporting its recommendations.

The AI agent must not:

- Modify original financial documents.
- Invent missing evidence.
- Override deterministic calculations.
- Approve invoices independently.
- Execute financial payments.

## 18. Audit and Traceability

ReconFlow maintains persistent audit records containing:

- Original document references.
- Reconciliation results.
- Detected exceptions.
- Supporting evidence.
- AI-generated recommendations.
- Human decisions.
- Timestamps and status changes.

This ensures that reconciliation decisions remain explainable and traceable.

## 19. Implementation Status

- Business rules defined.
- Core Pydantic entity schemas implemented.
- Deterministic reconciliation engine implemented.
- Intelligent product matching implemented.
- SQLite persistence and application services implemented.
- Bounded AI investigation agent implemented.
- Human review dashboard and audit history implemented.

The implemented rules have been evaluated against synthetic transaction datasets. See [Experimental Findings](day14_evaluation_findings.md) for results and limitations.

---

## Day 4 — Implemented Reconciliation Policies (Historical)

This section records the original deterministic implementation. Exact-only product resolution was subsequently extended with intelligent matching.

### Exact Product Matching

Invoice and goods receipt items are matched against purchase
order items using exact product IDs.

A missing identifier or an identifier without an authorized
PO match produces an unmatched result.

Multiple PO items sharing the same product ID produce an
ambiguous result.

Description-based, fuzzy and semantic matching are deferred
to later development stages.

### Chronological Reconciliation

Only goods receipts dated on or before the invoice date
are eligible.

Previous invoices are ordered by invoice date and invoice ID.

Invoice IDs are used as a deterministic tie-breaker when
multiple invoices have the same date.

### Cumulative Quantity Allocation

Maximum supported quantity:

    min(quantity_ordered, quantity_received)

Available quantity:

    max(0, maximum_supported - previously_billed)

Supported current quantity:

    min(current_billed, available_quantity)

Unsupported current quantity:

    current_billed - supported_current_quantity

Repeated product lines within the same invoice consume
available quantities cumulatively.

### Duplicate Invoice Handling

A suspected duplicate is identified using:

    supplier_id + invoice_number

All records belonging to a suspected duplicate group
are flagged.

No record is automatically designated as the legitimate
original invoice.

Unresolved duplicate records are excluded from previous
billing calculations, and the affected billing history
requires human review.

### Financial Discrepancy Calculation

Quantity dispute:

    unsupported_quantity * invoice_unit_price

Non-overlapping price dispute:

    supported_quantity *
    max(0, invoice_unit_price - po_unit_price)

Total line dispute:

    quantity_dispute + non_overlapping_price_dispute

Signed price differences are preserved separately.

Underbilling does not offset unrelated disputed amounts.

Missing receipts and suspected duplicate invoices can
trigger full-invoice withholding.

Unmatched or ambiguous products trigger withholding of
the affected line value.

Unreliable financial information produces an unknown
disputed amount rather than zero.

### Reconciliation Status Priority

1. REVIEW_REQUIRED — validation issues exist.
2. EXCEPTION — business exceptions exist.
3. MATCHED — no validation issues or exceptions exist.

All reconciliation results initially have a PENDING
human review status.

A MATCHED result does not authorize payment.

### Financial Reporting

Disputed amounts represent amounts requiring review or
potential withholding.

They do not represent confirmed financial losses or
actual savings.

Aggregate amounts may contain overlapping exposure
from suspected duplicate groups.


## Current Financial Calculation Policy

All monetary calculations use integer cents.

### Non-Overlapping Disputed Amount

For an invoice containing both quantity and price mismatches:

    quantity_dispute = unsupported_quantity * invoice_unit_price

    price_dispute = supported_quantity *
                    max(0, invoice_unit_price - po_unit_price)

    total_disputed = quantity_dispute + price_dispute

Example:

| Attribute | Value |
|---|---:|
| Ordered quantity | 100 |
| Received quantity | 80 |
| Previously billed quantity | 0 |
| Current billed quantity | 100 |
| PO unit price | $25 |
| Invoice unit price | $30 |
| Supported quantity | 80 |
| Unsupported quantity | 20 |
| Quantity dispute | $600 |
| Non-overlapping price dispute | $400 |
| Total disputed amount | $1,000 |

The signed price difference across all billed units is $500.
However, only $400 contributes to the aggregate disputed amount
because the unsupported units are already fully disputed.

### Financial Integrity Safeguards

- Validation issues produce an unknown aggregate disputed amount.
- Duplicate line identifiers invalidate aggregate calculations.
- Calculated invoice totals must match reported invoice totals.
- Missing receipts and suspected duplicate invoices produce
  full-invoice disputes when financial information is reliable.
- Unmatched or ambiguous products contribute their full line value
  when the aggregate calculation is otherwise valid.
- Underbilling does not offset unrelated disputed amounts.
- Disputed amounts represent potential withholding exposure,
  not confirmed losses or realized savings.

Implementation: `app/reconciliation/calculations.py` and
`app/reconciliation/rules.py`.
