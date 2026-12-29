# ReconFlow REST API

## Overview

ReconFlow provides a REST API for document ingestion, structured transaction retrieval, automated three-way invoice reconciliation and persistent audit history.

The API is implemented using FastAPI and integrates with ReconFlow's document processing, information extraction, product matching, reconciliation and SQLite persistence layers.

## Running the API

From the project root, activate the virtual environment and execute:

```powershell
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Base URL: `http://127.0.0.1:8000`

Interactive documentation:

- Swagger UI: `/docs`
- ReDoc: `/redoc`
- OpenAPI specification: `/openapi.json`

## API Endpoints

The API exposes 21 endpoints, including the six investigation and human review endpoints documented below.

| Method | Endpoint | Description |
|---|---|---|
| GET | `/health` | Check application health |
| POST | `/api/v1/documents/upload` | Upload and ingest a document |
| GET | `/api/v1/ingestions` | List ingestion attempts |
| GET | `/api/v1/ingestions/{ingestion_id}` | Retrieve an ingestion record |
| GET | `/api/v1/purchase-orders/{po_id}` | Retrieve a purchase order |
| GET | `/api/v1/goods-receipts/{receipt_id}` | Retrieve a goods receipt |
| GET | `/api/v1/invoices` | List invoices |
| GET | `/api/v1/invoices/{invoice_id}` | Retrieve an invoice |
| POST | `/api/v1/reconciliation/batch` | Execute batch reconciliation |
| POST | `/api/v1/reconciliation/{invoice_id}` | Reconcile an individual invoice |
| GET | `/api/v1/reconciliation/{invoice_id}` | Retrieve the latest reconciliation result |
| GET | `/api/v1/reconciliation/results` | List latest reconciliation results |
| GET | `/api/v1/reconciliation/runs` | List reconciliation runs |
| GET | `/api/v1/reconciliation/summary` | Retrieve reconciliation summary |
| GET | `/api/v1/reconciliation/{invoice_id}/history` | Retrieve reconciliation history |

## Document Ingestion

The upload endpoint accepts multipart file uploads.

Supported formats:

- PDF
- PNG
- JPG
- JPEG

Maximum file size: 20 MiB (20,971,520 bytes).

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

Invoice listing, ingestion listing, reconciliation results, reconciliation runs, reconciliation history and investigation listing/history endpoints support:

- `limit`: 1–100, default 50.
- `offset`: non-negative integer, default 0.

Supported filters:

- Ingestion listing: status.
- Latest reconciliation results: status.
- Investigation listing: status and review_status.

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

Request validation failures return VALIDATION_ERROR and identify the first invalid field when available.

The OpenAPI specification does not explicitly declare every runtime error response. Runtime exception handlers define the actual error response format.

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

Historical Day 9 verification results:

- Total automated tests passed: 697.
- End-to-end integration tests passed: 20.

Integration tests exercise actual PDF generation, native document extraction, API ingestion, reconciliation, persistence and audit history using isolated temporary databases.

## Current Limitations

- Authentication and authorization are not implemented.
- Rate limiting is not implemented.
- Document processing, reconciliation and investigation requests are synchronous.
- PDF signature validation is not comprehensive malware detection.
- Upload limits are enforced during application-level file processing.
- Extraction supports established document layouts and product identifier conventions.
- Scanned-document OCR is not included in the default end-to-end integration suite.
- The API is intended for local development and MVP demonstration rather than unrestricted public deployment.

## Investigation API

Base URL: `/api/v1`

### Endpoints

| Method | Path | Description |
|---|---|---|
| POST | /investigations | Execute and persist an investigation |
| GET | /investigations | List investigations with filters |
| GET | /investigations/{investigation_id} | Retrieve an investigation |
| GET | /invoices/{invoice_id}/investigations | Retrieve invoice investigation history |
| POST | /investigations/{investigation_id}/reviews | Submit a human review |
| GET | /investigations/{investigation_id}/reviews | Retrieve review history |

### Create Investigation

POST `/api/v1/investigations`

Request:

```json
{
    "invoice_id": "INV-00028",
    "question": "Investigate reconciliation exceptions."
}
```

The question is optional. The invoice must exist, and a persisted reconciliation result is required for successful investigation.

HTTP 201 indicates that an investigation outcome was created and persisted. The investigation status determines whether the agent successfully completed its investigation.

### List Investigations

GET `/api/v1/investigations`

Optional query parameters:

| Parameter | Description |
|---|---|
| status | Filter by investigation status |
| review_status | Filter by human review status |
| limit | Page size, between 1 and 100; default 50 |
| offset | Number of records to skip; default 0 |

Example:

```text
GET /api/v1/investigations?status=COMPLETED&review_status=PENDING&limit=20&offset=0
```

Paginated responses contain items, total, limit, and offset.

### Retrieve Investigation

GET `/api/v1/investigations/{investigation_id}`

Returns the investigation status, validated report, reconciliation result reference, current review status, execution statistics, timestamps, and sanitized error message.

Raw provider responses, tool arguments, tool results, and internal execution traces are excluded.

### Retrieve Invoice Investigation History

GET `/api/v1/invoices/{invoice_id}/investigations`

Supports limit and offset pagination.

### Submit Human Review

POST `/api/v1/investigations/{investigation_id}/reviews`

Request:

```json
{
    "reviewer_id": "reviewer-001",
    "decision": "APPROVED",
    "comment": "Investigation evidence reviewed."
}
```

Permitted decisions are APPROVED and REJECTED.

Successful reviews return HTTP 201.

Failed investigations, repeated reviews, and approval attempts involving stale evidence return HTTP 409.

Approving an investigation does not authorize payment or modify the original reconciliation result.

### Retrieve Review History

GET `/api/v1/investigations/{investigation_id}/reviews`

Returns the recorded review audit history.

### HTTP Status Codes

| Code | Meaning |
|---|---|
| 200 | Successful retrieval |
| 201 | Investigation or review created |
| 404 | Invoice or investigation not found |
| 409 | Review conflict or stale evidence |
| 422 | Invalid request or query parameters |
| 500 | Unexpected internal service failure |

### Security Notice

The investigation API currently lacks authentication and role-based authorization. It is intended for local development and controlled testing.

Creating an investigation using the default OpenAI provider may incur API usage costs.

Repeated investigation submissions may create additional persisted outcomes and incur additional charges. Inspect persisted history before retrying a request with an uncertain outcome.
## Read-Only API Examples

The following requests retrieve existing records without executing
reconciliation or invoking an AI provider.

Start the backend before running these examples.

### Health Check

    Invoke-RestMethod -Uri "http://127.0.0.1:8000/health"

### List Invoices

    Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/invoices?limit=10&offset=0"

### Retrieve Reconciliation Summary

    Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/reconciliation/summary"

### List Latest Exception Results

    Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/reconciliation/results?status=EXCEPTION&limit=10"

### Retrieve Reconciliation Runs

    Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/reconciliation/runs?limit=10"

### List Investigations Awaiting Review

    Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/investigations?status=COMPLETED&review_status=PENDING"

## API Contract Reference

The running application exposes its generated OpenAPI specification
at /openapi.json.

Swagger UI provides interactive request and response schema inspection.

See [Setup and Reproducibility](SETUP.md) for startup instructions
and [Security Considerations](SECURITY.md) for deployment restrictions.


## Swagger UI Screenshots

The interactive OpenAPI documentation exposes 21 API operations.

![API overview](screenshots/06-api-1.png)

![Reconciliation and investigation endpoints](screenshots/06-api-2.png)
