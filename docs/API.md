# ReconFlow REST API

## Overview

ReconFlow provides a REST API for document ingestion, structured transaction retrieval, automated three-way invoice reconciliation and persistent audit history.

The API is implemented using FastAPI and integrates with ReconFlow's document processing, information extraction, product matching, reconciliation and SQLite persistence layers.

## Running the API

From the project root, activate the virtual environment and execute:

```powershell
python -m uvicorn app.main:app --reload
```

Base URL: `http://127.0.0.1:8000`

Interactive documentation:

- Swagger UI: `/docs`
- ReDoc: `/redoc`
- OpenAPI specification: `/openapi.json`

## API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| GET | `/health` | Check application health |
| POST | `/api/v1/documents/upload` | Upload and ingest a document |
| GET | `/api/v1/ingestions` | List ingestion attempts |
| GET | `/api/v1/ingestions/{ingestion_id}` | Retrieve an ingestion record |
| GET | `/api/v1/purchase-orders/{po_id}` | Retrieve a purchase order |
| GET | `/api/v1/goods-receipts/{receipt_id}` | Retrieve a goods receipt |
| GET | `/api/v1/invoices/{invoice_id}` | Retrieve an invoice |
| POST | `/api/v1/reconciliation/batch` | Execute batch reconciliation |
| POST | `/api/v1/reconciliation/{invoice_id}` | Reconcile an individual invoice |
| GET | `/api/v1/reconciliation/{invoice_id}` | Retrieve the latest reconciliation result |
| GET | `/api/v1/reconciliation/{invoice_id}/history` | Retrieve reconciliation history |

## Document Ingestion

The upload endpoint accepts multipart file uploads.

Supported formats:

- PDF
- PNG
- JPG
- JPEG

Maximum file size: 20 MB.

Maximum image resolution: 25 million pixels.

Example:

```powershell
curl.exe -X POST "http://127.0.0.1:8000/api/v1/documents/upload" -F "file=@data/documents/native/PO-00001.pdf"
```

Supplier and product master data must exist before ingesting dependent transaction documents.

Purchase orders should be uploaded before their associated goods receipts and invoices.

### Ingestion Outcomes

| Status | HTTP status | Description |
|---|---:|---|
| INGESTED | 201 | Document successfully persisted |
| SKIPPED_DUPLICATE_FILE | 200 | Identical file already processed |
| SKIPPED_EXISTING_ENTITY | 200 | Equivalent transaction already exists |
| CONFLICT | 409 | Existing transaction contains different data |
| FAILED | 500 | Document processing or persistence failed |

ReconFlow uses SHA-256 file fingerprints and structured entity comparison to prevent duplicate transaction insertion.

Conflicting documents cannot silently overwrite existing transactions.

## Invoice Reconciliation

Execute reconciliation for an existing invoice:

```powershell
$invoiceId = "INV-00001"

Invoke-RestMethod `
    -Method Post `
    -Uri "http://127.0.0.1:8000/api/v1/reconciliation/$invoiceId"
```

Reconciliation outcomes:

- MATCHED
- EXCEPTION
- REVIEW_REQUIRED

Supported discrepancy categories:

- QUANTITY_MISMATCH
- PRICE_MISMATCH
- MISSING_RECEIPT
- DUPLICATE_INVOICE
- UNMATCHED_PRODUCT

Results include matched line items, discrepancy details, financial impact, document evidence and recommended actions where available.

Each execution creates persistent reconciliation records.

## Batch Reconciliation

Reconcile all stored invoices:

```powershell
Invoke-RestMethod `
    -Method Post `
    -Uri "http://127.0.0.1:8000/api/v1/reconciliation/batch" `
    -ContentType "application/json" `
    -Body '{}'
```

Reconcile selected invoices:

```json
{
    "invoice_ids": [
        "INV-00001",
        "INV-00002"
    ]
}
```

Explicit invoice lists support up to 500 unique invoice IDs.

Batch execution outcomes:

- COMPLETED
- PARTIAL
- FAILED

The response includes execution metadata and successful and failed invoice counts.

Financial discrepancies are business outcomes rather than HTTP request failures.

## Pagination

Ingestion and reconciliation history endpoints support:

- `limit`: 1–100, default 50.
- `offset`: non-negative integer, default 0.

Ingestion history additionally supports filtering by ingestion status.

Example:

```text
GET /api/v1/ingestions?status=INGESTED&limit=20&offset=0
```

Paginated responses include:

- items
- total
- limit
- offset

## Error Handling

HTTP and request-validation errors use a standardized response structure:

```json
{
    "error": {
        "code": "NOT_FOUND",
        "message": "Requested record not found",
        "field": null
    }
}
```

Common HTTP status codes:

| Code | Meaning |
|---|---|
| 400 | Invalid request or filename |
| 404 | Record not found |
| 405 | Method not allowed |
| 409 | Transaction conflict |
| 413 | Upload or image size limit exceeded |
| 415 | Unsupported document format |
| 422 | Request validation failed |
| 500 | Internal processing failure |

Audited ingestion failures and conflicts return typed ingestion results rather than the generic error structure.

Internal processing errors are sanitized before being returned to clients.

## Security and Reliability

Implemented safeguards:

- Filename and path traversal validation.
- File extension and signature validation.
- Image decoding and pixel limit validation.
- Upload size restrictions.
- Temporary file cleanup.
- SHA-256 duplicate detection.
- Atomic database persistence.
- Conflicting document protection.
- Persistent ingestion and reconciliation history.
- Sanitized internal error responses.
- Isolated database connections.

## Testing

Run the complete regression suite:

```powershell
python -m pytest -q
```

Run end-to-end API integration tests:

```powershell
python -m pytest tests/test_api_integration.py -v
```

Day 9 verification results:

- Total automated tests passed: 697.
- End-to-end integration tests passed: 20.

Integration tests exercise actual PDF generation, native document extraction, API ingestion, reconciliation, persistence and audit history using isolated temporary databases.

## Current Limitations

- Authentication and authorization are not implemented.
- Rate limiting is not implemented.
- Document processing and reconciliation requests are synchronous.
- PDF signature validation is not comprehensive malware detection.
- Upload limits are enforced during application-level file processing.
- Extraction supports established document layouts and product identifier conventions.
- Scanned-document OCR is not included in the default end-to-end integration suite.
- The API is intended for local development and MVP demonstration rather than unrestricted public deployment.