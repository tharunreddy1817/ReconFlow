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

-- ==========================================
-- Reconciliation Persistence
-- ==========================================

-- 9. Reconciliation Runs

CREATE TABLE IF NOT EXISTS reconciliation_runs (
    run_id TEXT PRIMARY KEY NOT NULL,

    run_type TEXT NOT NULL CHECK (
        run_type IN ('SINGLE', 'BATCH')
    ),

    matching_strategy TEXT NOT NULL,

    matching_config_json TEXT NOT NULL,

    status TEXT NOT NULL CHECK (
        status IN (
            'RUNNING',
            'COMPLETED',
            'PARTIAL',
            'FAILED'
        )
    ),

    started_at TEXT NOT NULL,

    completed_at TEXT,

    total_invoices INTEGER NOT NULL DEFAULT 0
        CHECK (total_invoices >= 0),

    successful_invoices INTEGER NOT NULL DEFAULT 0
        CHECK (successful_invoices >= 0),

    failed_invoices INTEGER NOT NULL DEFAULT 0
        CHECK (failed_invoices >= 0),

    error_message TEXT,

    CHECK (
        successful_invoices + failed_invoices
        <= total_invoices
    )
);


-- 10. Reconciliation Results

CREATE TABLE IF NOT EXISTS reconciliation_results (
    result_id TEXT PRIMARY KEY NOT NULL,

    run_id TEXT NOT NULL,

    invoice_id TEXT NOT NULL,

    po_id TEXT NOT NULL,

    supplier_id TEXT NOT NULL,

    status TEXT NOT NULL CHECK (
        status IN (
            'MATCHED',
            'EXCEPTION',
            'REVIEW_REQUIRED'
        )
    ),

    invoice_total_cents INTEGER NOT NULL
        CHECK (invoice_total_cents >= 0),

    total_disputed_amount_cents INTEGER
        CHECK (total_disputed_amount_cents >= 0),

    validation_issues_json TEXT NOT NULL DEFAULT '[]',

    evidence_json TEXT NOT NULL DEFAULT '{}',

    review_status TEXT NOT NULL DEFAULT 'PENDING'
        CHECK (
            review_status IN (
                'PENDING',
                'APPROVED',
                'REJECTED'
            )
        ),

    reconciled_at TEXT NOT NULL,

    FOREIGN KEY (run_id)
        REFERENCES reconciliation_runs(run_id),

    FOREIGN KEY (invoice_id)
        REFERENCES invoices(invoice_id),

    FOREIGN KEY (po_id)
        REFERENCES purchase_orders(po_id),

    FOREIGN KEY (supplier_id)
        REFERENCES suppliers(supplier_id),

    UNIQUE (run_id, invoice_id)
);


-- 11. Reconciliation Matched Items

CREATE TABLE IF NOT EXISTS reconciliation_matched_items (
    matched_item_id TEXT PRIMARY KEY NOT NULL,

    result_id TEXT NOT NULL,

    item_position INTEGER NOT NULL
        CHECK (item_position >= 0),

    invoice_item_id TEXT NOT NULL,

    po_item_id TEXT,

    product_id TEXT,

    original_product_id TEXT,

    matching_status TEXT NOT NULL CHECK (
        matching_status IN (
            'MATCHED',
            'UNMATCHED',
            'AMBIGUOUS'
        )
    ),

    matching_method TEXT,

    matching_confidence REAL CHECK (
        matching_confidence >= 0
        AND matching_confidence <= 1
    ),

    matching_reason TEXT,

    matching_candidates_json TEXT NOT NULL
        DEFAULT '[]',

    quantity_ordered INTEGER
        CHECK (quantity_ordered >= 0),

    quantity_received INTEGER
        CHECK (quantity_received >= 0),

    quantity_previously_billed INTEGER
        CHECK (quantity_previously_billed >= 0),

    quantity_billed INTEGER NOT NULL
        CHECK (quantity_billed > 0),

    supported_quantity INTEGER
        CHECK (supported_quantity >= 0),

    unsupported_quantity INTEGER
        CHECK (unsupported_quantity >= 0),

    po_unit_price_cents INTEGER
        CHECK (po_unit_price_cents >= 0),

    invoice_unit_price_cents INTEGER NOT NULL
        CHECK (invoice_unit_price_cents >= 0),

    evidence_json TEXT NOT NULL DEFAULT '{}',

    FOREIGN KEY (result_id)
        REFERENCES reconciliation_results(result_id),

    UNIQUE (result_id, item_position)
);


-- 12. Reconciliation Exceptions

CREATE TABLE IF NOT EXISTS reconciliation_exceptions (
    exception_id TEXT PRIMARY KEY NOT NULL,

    result_id TEXT NOT NULL,

    exception_position INTEGER NOT NULL
        CHECK (exception_position >= 0),

    exception_type TEXT NOT NULL CHECK (
        exception_type IN (
            'QUANTITY_MISMATCH',
            'PRICE_MISMATCH',
            'MISSING_RECEIPT',
            'DUPLICATE_INVOICE',
            'UNMATCHED_PRODUCT'
        )
    ),

    message TEXT NOT NULL,

    product_id TEXT,

    invoice_item_id TEXT,

    expected_value_json TEXT,

    actual_value_json TEXT,

    difference INTEGER,

    financial_difference_cents INTEGER,

    disputed_amount_cents INTEGER
        CHECK (disputed_amount_cents >= 0),

    evidence_json TEXT NOT NULL DEFAULT '{}',

    recommended_action TEXT,

    FOREIGN KEY (result_id)
        REFERENCES reconciliation_results(result_id),

    UNIQUE (result_id, exception_position)
);


-- ==========================================
-- Reconciliation Persistence Indexes
-- ==========================================

CREATE INDEX IF NOT EXISTS idx_reconciliation_runs_started
ON reconciliation_runs(started_at);

CREATE INDEX IF NOT EXISTS idx_reconciliation_results_invoice
ON reconciliation_results(invoice_id, reconciled_at);

CREATE INDEX IF NOT EXISTS idx_reconciliation_results_run
ON reconciliation_results(run_id);

CREATE INDEX IF NOT EXISTS idx_reconciliation_results_status
ON reconciliation_results(status);

CREATE INDEX IF NOT EXISTS idx_reconciliation_results_review
ON reconciliation_results(review_status);

CREATE INDEX IF NOT EXISTS idx_reconciliation_matched_result
ON reconciliation_matched_items(result_id);

CREATE INDEX IF NOT EXISTS idx_reconciliation_exceptions_result
ON reconciliation_exceptions(result_id);

CREATE INDEX IF NOT EXISTS idx_reconciliation_exceptions_type
ON reconciliation_exceptions(exception_type);

-- Document ingestion audit history

CREATE TABLE IF NOT EXISTS document_ingestions (

    ingestion_id TEXT PRIMARY KEY NOT NULL,

    file_name TEXT NOT NULL,

    file_hash TEXT CHECK (
        file_hash IS NULL OR length(file_hash) = 64
    ),

    file_size_bytes INTEGER CHECK (
        file_size_bytes >= 0
    ),

    document_type TEXT,

    entity_id TEXT,

    status TEXT NOT NULL CHECK (
        status IN (
            'PROCESSING',
            'INGESTED',
            'SKIPPED_DUPLICATE_FILE',
            'SKIPPED_EXISTING_ENTITY',
            'CONFLICT',
            'FAILED'
        )
    ),

    extraction_method TEXT,

    extraction_confidence REAL CHECK (
        extraction_confidence >= 0
        AND extraction_confidence <= 1
    ),

    extraction_stage TEXT,

    error_message TEXT,

    started_at TEXT NOT NULL,

    completed_at TEXT,

    CHECK (
        (
            status = 'PROCESSING'
            AND completed_at IS NULL
        )
        OR
        (
            status != 'PROCESSING'
            AND completed_at IS NOT NULL
        )
    ),

    CHECK (
        status NOT IN (
            'INGESTED',
            'SKIPPED_DUPLICATE_FILE',
            'SKIPPED_EXISTING_ENTITY'
        )
        OR (
            file_hash IS NOT NULL
            AND document_type IS NOT NULL
            AND entity_id IS NOT NULL
        )
    ),

    CHECK (
        status NOT IN ('FAILED', 'CONFLICT')
        OR error_message IS NOT NULL
    )
);


-- Document ingestion indexes

CREATE INDEX IF NOT EXISTS idx_ingestion_file_hash
ON document_ingestions(file_hash);


CREATE INDEX IF NOT EXISTS idx_ingestion_hash_status
ON document_ingestions(file_hash, status);


CREATE INDEX IF NOT EXISTS idx_ingestion_entity
ON document_ingestions(document_type, entity_id);


CREATE INDEX IF NOT EXISTS idx_ingestion_status
ON document_ingestions(status);


CREATE INDEX IF NOT EXISTS idx_ingestion_started_at
ON document_ingestions(started_at);

-- ==========================================
-- Investigation Persistence
-- ==========================================

-- 14. Investigations

CREATE UNIQUE INDEX IF NOT EXISTS
    idx_reconciliation_result_invoice_unique
ON reconciliation_results(result_id, invoice_id);


CREATE TABLE IF NOT EXISTS investigations (

    investigation_id TEXT PRIMARY KEY NOT NULL,

    invoice_id TEXT NOT NULL,

    reconciliation_result_id TEXT,

    question TEXT,

    status TEXT NOT NULL CHECK (
        status IN (
            'COMPLETED',
            'EVIDENCE_UNAVAILABLE',
            'EXECUTION_FAILED',
            'LIMIT_REACHED',
            'INVALID_RESPONSE',
            'VALIDATION_FAILED',
            'INTERNAL_ERROR'
        )
    ),

    report_json TEXT,

    execution_json TEXT,

    review_status TEXT CHECK (
        review_status IN (
            'PENDING',
            'APPROVED',
            'REJECTED'
        )
    ),

    error_message TEXT,

    created_at TEXT NOT NULL,

    completed_at TEXT NOT NULL,

    FOREIGN KEY (invoice_id)
        REFERENCES invoices(invoice_id),

    FOREIGN KEY (reconciliation_result_id, invoice_id)
        REFERENCES reconciliation_results(
            result_id, invoice_id
        ),

    CHECK (
        (
            status = 'COMPLETED'
            AND reconciliation_result_id IS NOT NULL
            AND report_json IS NOT NULL
            AND execution_json IS NOT NULL
            AND review_status IS NOT NULL
            AND error_message IS NULL
        )
        OR
        (
            status != 'COMPLETED'
            AND report_json IS NULL
            AND review_status IS NULL
            AND error_message IS NOT NULL
        )
    ),

    CHECK (
        report_json IS NULL
        OR json_valid(report_json)
    ),

    CHECK (
        execution_json IS NULL
        OR json_valid(execution_json)
    )
);


-- 15. Investigation Reviews

CREATE TABLE IF NOT EXISTS investigation_reviews (

    review_id TEXT PRIMARY KEY NOT NULL,

    investigation_id TEXT NOT NULL UNIQUE,

    reviewer_id TEXT NOT NULL CHECK (
        length(trim(reviewer_id)) > 0
    ),

    previous_status TEXT NOT NULL CHECK (
        previous_status = 'PENDING'
    ),

    decision TEXT NOT NULL CHECK (
        decision IN ('APPROVED', 'REJECTED')
    ),

    comment TEXT,

    reviewed_at TEXT NOT NULL,

    FOREIGN KEY (investigation_id)
        REFERENCES investigations(investigation_id)
);


-- Investigation indexes

CREATE INDEX IF NOT EXISTS idx_investigations_invoice
ON investigations(invoice_id, created_at);

CREATE INDEX IF NOT EXISTS idx_investigations_result
ON investigations(reconciliation_result_id);

CREATE INDEX IF NOT EXISTS idx_investigations_status
ON investigations(status);

CREATE INDEX IF NOT EXISTS idx_investigations_review
ON investigations(review_status);

CREATE INDEX IF NOT EXISTS idx_investigations_created
ON investigations(created_at);