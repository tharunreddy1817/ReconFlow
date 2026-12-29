# ReconFlow Application Service Layer

## 1. Overview

The application service layer provides a unified interface between document processing, information extraction, database persistence, product matching and reconciliation.

Introduced on Day 8, the service layer separates business workflows from their entry points, allowing command-line interfaces, REST API endpoints and investigation agents to reuse the same application logic.

### Design objectives

- Separate application orchestration from business logic.
- Centralize database transaction management.
- Prevent duplicate document ingestion.
- Preserve legitimate duplicate business invoices.
- Maintain reconciliation history and ingestion audit records.
- Support recoverable document ingestion failures.
- Provide reusable interfaces for application components.

## 2. Architecture

```mermaid
flowchart TD
    A[Streamlit Dashboard] --> B[FastAPI]
    B --> C[Application Services]
    D[CLI and Python Callers] --> C
    C --> E[IngestionService]
    C --> F[ReconciliationService]
    C --> G[InvestigationService]
    E --> H[Document Processing and Extraction]
    F --> I[Matching and Reconciliation Engine]
    G --> J[Bounded Investigation Agent]
    E --> K[Database Repositories]
    F --> K
    G --> K
    K --> L[(SQLite)]```

The service layer coordinates workflows without duplicating
extraction, matching or financial reconciliation logic.

The dashboard communicates through the REST API rather than
accessing SQLite directly.

See [System Architecture](architecture.md) for the complete design.

## 3. Original Day 8 Module Organization

```text
app/
├── services/
│   ├── __init__.py
│   ├── ingestion_service.py
│   └── reconciliation_service.py
├── database/
│   ├── connection.py
│   ├── repository.py
│   ├── ingestion_repository.py
│   ├── reconciliation_repository.py
│   └── schema.sql
└── schemas/
    ├── ingestion.py
    ├── reconciliation.py
    └── reconciliation_persistence.py
```

## 4. IngestionService

### Responsibilities

The ingestion service coordinates document extraction, validation, duplicate detection, transactional persistence and ingestion history.

### Public interfaces

| Method | Responsibility |
|---|---|
| `ingest_document(file_path)` | Basic extraction and persistence |
| `ingest_and_persist(file_path)` | Audited, idempotent document ingestion |
| `get_ingestion(ingestion_id)` | Retrieve an ingestion record |
| `get_file_history(file_hash)` | Retrieve ingestion attempts for a file |
| `get_entity_history(document_type, entity_id)` | Retrieve ingestion history for a business entity |
| `list_ingestions(...)` | Retrieve paginated ingestion records |

New application entry points should use `ingest_and_persist()` rather than the basic ingestion method.

### Example

```python
from app.services import IngestionService

service = IngestionService()

result = service.ingest_and_persist(
    "data/documents/native/PO-00001.pdf"
)

print(result.record.status)
print(result.record.entity_id)
print(result.success)
print(result.inserted)
print(result.skipped)
```

## 5. Idempotent ingestion workflow

The ingestion workflow follows these stages:

1. Create an ingestion audit record with PROCESSING status.
2. Create a temporary snapshot of the source document.
3. Calculate its SHA-256 fingerprint and file size.
4. Check whether the same file was previously ingested successfully.
5. Extract and validate structured document information.
6. Identify the document type and business entity identifier.
7. Recheck duplicate-file status within a database write transaction.
8. Compare the extracted document against any existing business entity.
9. Insert, skip or reject the document.
10. Finalize the ingestion audit record.

Business entity insertion and successful audit finalization occur within the same transaction.

### Ingestion statuses

| Status | Meaning |
|---|---|
| PROCESSING | Ingestion attempt has started |
| INGESTED | A new business entity was persisted |
| SKIPPED_DUPLICATE_FILE | Identical file content was previously processed successfully |
| SKIPPED_EXISTING_ENTITY | Equivalent business entity already exists |
| CONFLICT | Existing entity has conflicting business content |
| FAILED | Ingestion could not be completed |

### Duplicate detection policy

ReconFlow distinguishes three forms of identity:

- File identity: SHA-256 fingerprint of document bytes.
- Entity identity: Purchase order ID, goods receipt ID or invoice ID.
- Business invoice identity: Supplier ID and invoice number.

Identical file uploads do not create additional business records.

Documents with different file fingerprints but equivalent structured business content are skipped when the entity already exists.

Documents sharing an entity identifier but containing conflicting business information are rejected without overwriting existing records.

Distinct invoice entities sharing the same supplier and invoice number are retained so that the reconciliation engine can identify potential duplicate invoices.

### Canonical document comparison

Structured document comparison excludes internally generated line-item identifiers and normalizes line-item ordering.

All other business fields remain part of the comparison, including product identifiers, descriptions, quantities, prices and document dates.

Repeated line items retain their multiplicity.

This allows equivalent native PDF and structured-data documents to be recognized even when their generated internal line-item identifiers differ.

## 6. ReconciliationService

### Responsibilities

The reconciliation service provides reusable interfaces for executing the deterministic reconciliation engine, applying production matching configuration, persisting reconciliation results and retrieving historical results.

### Public interfaces

| Method | Responsibility |
|---|---|
| `reconcile(invoice_id)` | Execute read-only single-invoice reconciliation |
| `reconcile_all()` | Execute read-only batch reconciliation |
| `reconcile_and_persist(invoice_id)` | Execute and persist single-invoice reconciliation |
| `reconcile_all_and_persist(invoice_ids=None)` | Execute and persist batch reconciliation |
| `get_run(run_id)` | Retrieve reconciliation run metadata |
| `get_result(result_id)` | Retrieve a stored reconciliation result |
| `get_latest_result(invoice_id)` | Retrieve the latest finalized result |
| `get_invoice_history(invoice_id, ...)` | Retrieve historical invoice results |
| `get_run_results(run_id)` | Retrieve results associated with a run |
| `list_runs(...)` | Retrieve paginated reconciliation runs |

### Read-only reconciliation

```python
from app.services import ReconciliationService

service = ReconciliationService()

result = service.reconcile("INV-00028")

print(result.status)
print(result.exceptions)
print(result.total_disputed_amount_cents)
```

Read-only reconciliation does not create persistent reconciliation runs or result records.

### Persistent reconciliation

```python
from app.services import ReconciliationService

service = ReconciliationService()

service.reconcile_and_persist("INV-00028")

stored = service.get_latest_result("INV-00028")

print(stored.result_id)
print(stored.run_id)
print(stored.result.status)
```

Repeated reconciliation creates new historical records instead of overwriting previous results.

## 7. Production matching configuration

The reconciliation service loads the production matching configuration unless an explicit configuration is provided.

Configuration file:

`config/matching/production.json`

Current production settings:

| Parameter | Value |
|---|---|
| Matching strategy | FUZZY |
| Fuzzy match threshold | 0.75 |
| Fuzzy review threshold | 0.65 |
| Top-k candidates | 5 |
| Ambiguity margin | 0.05 |

Exact-only and hybrid matching remain available as configurable runtime alternatives. Standalone semantic matching is supported for evaluation.

Product identification does not establish purchase order authorization. Products that cannot be safely associated with authorized purchase order items must not be automatically accepted.

Financial reconciliation remains deterministic and uses integer-cent arithmetic.

## 8. Reconciliation persistence

Reconciliation persistence introduces four database tables.

| Table | Responsibility |
|---|---|
| `reconciliation_runs` | Execution metadata and matching configuration |
| `reconciliation_results` | Invoice-level reconciliation outcomes |
| `reconciliation_matched_items` | Line-level matching and financial calculations |
| `reconciliation_exceptions` | Detected discrepancies and supporting evidence |

Each reconciliation run stores its matching configuration, execution timestamps, processing counts and execution status.

Each stored reconciliation result preserves invoice identifiers, reconciliation status, financial impact, validation issues, matched items, exceptions, evidence and review status.

### Reconciliation run statuses

| Status | Meaning |
|---|---|
| RUNNING | Reconciliation execution has started |
| COMPLETED | All requested invoices were processed successfully |
| PARTIAL | Some invoices succeeded and others failed |
| FAILED | No requested invoices were processed successfully |

Execution status is independent of business reconciliation status.

A completed reconciliation run may contain invoices classified as MATCHED, EXCEPTION or REVIEW_REQUIRED.

## 9. Transaction management

Database repositories execute persistence operations without independently committing transactions.

The application service layer controls transaction boundaries.

### Document ingestion

Business document headers, line items and successful ingestion audit updates are committed atomically.

If persistence fails, partial business records are rolled back.

Expected ingestion failures are recorded and may be retried after their underlying causes are resolved.

### Single-invoice reconciliation

A reconciliation run is created before execution.

Successful result persistence and run finalization occur within a transaction.

If execution or persistence fails, the service records a failed run and propagates the error.

### Batch reconciliation

Each invoice result is persisted independently.

A failure affecting one invoice does not require rolling back successful results for other invoices.

The final run status reflects the number of successful and failed invoices.

## 10. Audit history and recovery

The ingestion audit table is:

`document_ingestions`

It records file fingerprints, file sizes, document types, entity identifiers, extraction metadata, ingestion statuses, error messages and timestamps.

Supported recovery workflows include:

- Retrying an invoice after its missing purchase order becomes available.
- Retrying failed document ingestion.
- Reconciling an invoice again after missing goods receipts are uploaded.
- Retrieving previous reconciliation outcomes for comparison.
- Preserving historical exceptions after a subsequent reconciliation resolves them.

### Example recovery workflow

```text
Invoice uploaded before purchase order
                 |
          Ingestion FAILED
                 |
       Purchase order uploaded
                 |
          Invoice retried
                 |
          Ingestion INGESTED
                 |
         Goods receipt uploaded
                 |
         Reconciliation executed
                 |
         New result persisted
```

## 11. Historical Day 8 Testing and Validation

Day 8 introduced 104 automated tests across six new test modules.

| Test module | Tests |
|---|---:|
| `test_ingestion_service.py` | 8 |
| `test_reconciliation_service.py` | 7 |
| `test_reconciliation_repository.py` | 25 |
| `test_ingestion_repository.py` | 18 |
| `test_idempotent_ingestion.py` | 25 |
| `test_end_to_end.py` | 21 |
| **Total new tests** | **104** |

### Day 8 verification results

| Metric | Result |
|---|---:|
| Complete automated test suite | 521 passed |
| End-to-end integration tests | 21 passed |
| Ground-truth scenarios | 300 |
| Invoices processed | 330 |
| Exception detection exact-match accuracy | 100% |
| Reconciliation status accuracy | 100% |
| Canonical product mapping accuracy | 96.91% |
| Database tables | 13 |
| Foreign key violations | 0 |
| Database integrity check | Passed |

The canonical product mapping evaluation includes 30 previously audited intentional unauthorized product rejections.

End-to-end integration tests use actual generated native PDFs and isolated SQLite databases.

The original synthetic database remains unchanged in its verified business-record counts.

## 12. Current limitations

- Document extraction and integration testing primarily use synthetic documents.
- Synthetic evaluation results do not establish real-world document processing accuracy.
- File fingerprinting detects identical bytes, not semantic document equivalence across arbitrary document formats.
- Canonical comparison does not implement business document version management.
- Unexpected process termination may leave ingestion records in PROCESSING or reconciliation runs in RUNNING status.
- Batch reconciliation does not guarantee a single consistent database snapshot across all invoices.
- Historical reconciliation results are preserved through the current application workflow, but database-level immutability is not enforced.
- Investigation report review is implemented, but does not authorize or execute financial payments.
- REST API endpoints are implemented, but authentication and role-based authorization are not supported.
- The basic ingestion method does not provide the full idempotency and audit guarantees of the newer ingestion workflow.

## 13. Current Application Integration

The original service layer has been extended with:

- FastAPI document upload and ingestion history endpoints.
- Single-invoice and batch reconciliation endpoints.
- Persistent investigation reports and execution records.
- Evidence-based AI investigation.
- Human review and audit records.
- Streamlit dashboard integration.

Related documentation:

- [REST API](API.md)
- [Agent Architecture](AGENT_ARCHITECTURE.md)
- [Investigation Workflow](INVESTIGATION_WORKFLOW.md)
- [Dashboard Architecture](dashboard_architecture.md)
- [Day 14 Evaluation Findings](day14_evaluation_findings.md)

Future entry points should reuse application services rather
than duplicate persistence or financial reconciliation logic.

## 14. Persistence Design Decisions

### Snapshot-Based Ingestion

The source document is copied into a temporary snapshot while
its SHA-256 fingerprint and file size are calculated.

Extraction operates on the snapshot, ensuring that the
fingerprint describes the same bytes supplied to extraction.

### Transactional Duplicate Protection

Duplicate-file detection occurs before extraction and is
repeated before business persistence.

Both checks use SQLite BEGIN IMMEDIATE transactions.
The second check protects against another ingestion completing
while the current document is being extracted.

A successful duplicate-file lookup also verifies that the
associated business entity still exists.

### Idempotency Boundaries

Repeated successful ingestion of equivalent documents does not
create additional business entities. Each ingestion attempt
still produces its own audit record.

Reconciliation execution is intentionally not idempotent:
repeated execution creates new historical runs and results.

### Transaction Boundaries

| Operation | Transaction behavior |
|---|---|
| Initial ingestion record | Committed before extraction |
| Successful ingestion | Business entity and audit finalization committed together |
| Failed ingestion | Failure recorded after rollback of unsuccessful persistence |
| Single reconciliation | Result and successful run finalization committed together |
| Batch reconciliation | Each invoice result committed independently |
| Batch finalization | Run counts and final status committed separately |

### Connection Management

- SQLite connections enable foreign key enforcement.
- Services explicitly close their database connections.
- Transaction context managers commit successful operations
  and roll back operations that raise exceptions.
- Database paths can be injected to support isolated testing.

### Recovery Limitations

Atomic transactions protect individual persistence operations,
but do not guarantee automatic recovery of interrupted workflows.

Unexpected process termination may leave PROCESSING ingestion
records or RUNNING reconciliation runs.

Batch reconciliation may observe database changes between
invoices because the entire batch is not executed within a
single consistent snapshot.

The system does not provide distributed transaction guarantees
or exactly-once workflow execution.
