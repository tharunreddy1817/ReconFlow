# ReconFlow — AI Invoice Reconciliation Agent

**Intelligent accounts payable reconciliation using document processing, NLP-based product matching and deterministic financial validation.**

![Python](https://img.shields.io/badge/Python-3.11-blue)
![Database](https://img.shields.io/badge/Database-SQLite-blue)
![Tests](https://img.shields.io/badge/Tests-417%20Passing-brightgreen)
![Status](https://img.shields.io/badge/Status-In%20Development-orange)

## Overview

ReconFlow is an intelligent accounts payable system designed to automate three-way matching between purchase orders, goods receipts and supplier invoices.

It combines optical character recognition, structured information extraction, fuzzy matching, semantic embeddings and deterministic financial business rules to identify discrepancies and generate structured, evidence-based reconciliation results.

The project focuses on reducing manual reconciliation effort while preserving financial correctness, explainability and human oversight.

## Key Results

| Metric | Result |
|---|---:|
| Automated tests passing | 417 |
| Synthetic reconciliation scenarios | 300 |
| Invoices evaluated | 330 |
| Exception exact-set accuracy | 100% |
| Matching benchmark cases | 600 |
| Calibrated fuzzy matching precision | 100% |
| Calibrated fuzzy matching recall | 78.33% |
| Calibrated fuzzy matching F1 score | 87.85% |
| Observed unsafe fuzzy acceptances | 0 |
| Unexplained product mapping errors | 0 |

All reported performance metrics are based on controlled synthetic datasets and do not establish real-world production accuracy.

## Industry Problem

Organizations process large volumes of supplier invoices that must be verified against purchase orders and goods receipt records before payment.

Manual reconciliation creates several operational challenges:

- Inconsistent product descriptions across financial documents.
- Incorrect invoice quantities and prices.
- Missing delivery evidence.
- Duplicate invoices and potential duplicate payments.
- Unauthorized products.
- Time-consuming exception investigation.
- Limited visibility into reconciliation decisions.

ReconFlow addresses these problems through automated document understanding, product identity resolution and financial discrepancy detection.

## Core Features

### Document Processing

- Native PDF text extraction using PyMuPDF.
- OCR for scanned PDFs and images using PaddleOCR.
- Support for PDF, PNG, JPG, JPEG, TIFF and BMP documents.
- Page-level extraction results and OCR confidence scores.
- Synthetic native and scanned financial document generation.

### Structured Information Extraction

- Automatic financial document classification.
- Header and line-item extraction.
- Product description and monetary value normalization.
- Conversion into validated Pydantic financial entities.
- Stage-specific extraction failure reporting.

### Intelligent Product Matching

- Exact product identifier and normalized description matching.
- RapidFuzz-based lexical similarity.
- Semantic matching using pretrained sentence-transformer embeddings.
- Hybrid fuzzy-semantic matching.
- Configurable matching strategies and thresholds.
- Purchase order-scoped candidate selection.
- Ambiguity detection and conservative rejection.
- Matching confidence, candidate evidence and decision explanations.

### Financial Reconciliation

- Automated three-way matching.
- Partial delivery and cumulative billing support.
- Historical invoice quantity tracking.
- Duplicate invoice detection.
- Deterministic financial discrepancy calculations.
- Structured reconciliation exceptions.
- Supporting document evidence and recommended actions.
- Human review safeguards.

### Evaluation and Testing

- Reproducible synthetic financial datasets.
- Product-disjoint calibration and test datasets.
- Automated threshold and weight calibration.
- Matching performance and latency benchmarking.
- Unsafe acceptance analysis.
- Financial regression evaluation.
- Automated unit and integration testing.

## System Architecture

```mermaid
flowchart TD
    A[Native PDFs] --> D[PDF Extraction]
    B[Scanned PDFs and Images] --> E[OCR Extraction]
    D --> F[Structured Information Extraction]
    E --> F
    F --> G[Pydantic Validation]
    C[Structured JSON Transactions] --> G
    G --> H[SQLite Database]
    H --> I[PO Product Resolver]
    J[Matching Configuration] --> I
    I --> K[Exact and Approximate Matching]
    K --> L[Three-Way Reconciliation]
    H --> L
    L --> M[Financial Exceptions]
    L --> N[Matching Evidence]
    L --> O[Recommended Actions]
    M --> P[Structured Reconciliation Result]
    N --> P
    O --> P
```

The diagram represents the logical architecture of the implemented components. Processing stages currently operate through Python modules and command-line scripts.

For detailed component responsibilities and processing flows, see the [System Architecture](docs/architecture.md).

## Three-Way Matching

ReconFlow compares three financial documents:

| Document | Purpose |
|---|---|
| Purchase Order | Establishes authorized products, quantities and prices |
| Goods Receipt | Records products and quantities received |
| Supplier Invoice | Records products, quantities and prices billed |

The reconciliation engine detects five primary exception categories:

| Exception | Description |
|---|---|
| `QUANTITY_MISMATCH` | Invoice quantities exceed supported quantities |
| `PRICE_MISMATCH` | Invoice prices differ from authorized purchase order prices |
| `MISSING_RECEIPT` | Required goods receipt evidence is missing |
| `DUPLICATE_INVOICE` | An invoice is identified as a duplicate |
| `UNMATCHED_PRODUCT` | A product cannot be resolved or authorized against the purchase order |

Reconciliation results are classified as `MATCHED`, `EXCEPTION` or `REVIEW_REQUIRED`.

Financial calculations use integer cents to avoid floating-point precision errors.

See [Business Rules](docs/business_rules.md) for detailed discrepancy definitions.

## Product Matching

Product descriptions frequently differ across purchase orders, goods receipts and supplier invoices.

For example:

| Purchase Order Description | Invoice Description |
|---|---|
| Nova Network Adapter | Nova NIC |
| Test Product | Test Prodct |
| Orion Wireless Mouse | Wireless Mouse Orion |

ReconFlow implements four matching approaches.

| Approach | Implementation |
|---|---|
| Exact | Product identifiers and normalized descriptions |
| Fuzzy | Weighted character and token similarity using RapidFuzz |
| Semantic | Cosine similarity between sentence-transformer embeddings |
| Hybrid | Weighted fuzzy and semantic similarity with agreement checks |

The semantic matcher uses the pretrained `all-MiniLM-L6-v2` model.

All runtime strategies prioritize exact matching before attempting approximate matching where permitted.

### Matching Safety

Product matching is restricted to products authorized by the associated purchase order.

Additional safeguards include:

- Unauthorized explicit product identifier rejection.
- Unit-of-measure validation.
- Numerical attribute conflict detection.
- Minimum similarity thresholds.
- Candidate ambiguity margins.
- Hybrid matcher agreement checks.
- Manual review for uncertain decisions.

Similarity scores are not calibrated probabilities of correctness.

The system does not authorize or execute payments.

## Matching Evaluation

### Benchmark Dataset

The matching benchmark contains 600 synthetic cases across 12 evaluation categories.

| Dataset | Cases | Purpose |
|---|---:|---|
| Calibration | 240 | Threshold and weight selection |
| Held-out test | 360 | Matching performance evaluation |
| Total | 600 | Complete benchmark |

Calibration and test datasets use disjoint target product sets to reduce product-level data leakage.

Evaluation categories include exact identifiers, formatting variations, typographical errors, abbreviations, synonyms, word reordering, numerical conflicts, ambiguous descriptions, unauthorized identifiers and unrelated products.

### Held-Out Performance

| Matcher | Precision | Recall | F1 Score | Unsafe Acceptances |
|---|---:|---:|---:|---:|
| Exact | 100% | 31.25% | 47.62% | 0 |
| Fuzzy | 100% | 78.33% | 87.85% | 0 |
| Semantic | 99.52% | 85.83% | 92.17% | 1 |
| Hybrid | 100% | 78.75% | 88.11% | 0 |

![Matching Performance](docs/evaluation/figures/matching_performance.png)

### Calibration Improvements

Threshold and weight calibration substantially improved approximate matching recall.

| Matcher | Baseline Recall | Calibrated Recall | Improvement |
|---|---:|---:|---:|
| Fuzzy | 48.33% | 78.33% | +30.00 pp |
| Semantic | 63.75% | 85.83% | +22.08 pp |
| Hybrid | 56.25% | 78.75% | +22.50 pp |

![Calibration Improvement](docs/evaluation/figures/calibration_improvement.png)

### Production Strategy Selection

Calibrated fuzzy matching was selected as the default reconciliation strategy for the MVP.

Although semantic matching achieved higher recall, it produced one unsafe automatic product acceptance on the held-out benchmark.

Hybrid matching produced one additional correct match compared with fuzzy matching but required more manual reviews and substantially higher measured processing latency.

| Metric | Fuzzy | Hybrid |
|---|---:|---:|
| Correct automatic matches | 188 | 189 |
| Unsafe acceptances | 0 | 0 |
| Manual review rate | 30.00% | 36.67% |
| Average measured latency | 0.172 ms | 63.419 ms |

Latency measurements are specific to the benchmark implementation and development environment.

The production configuration prioritizes financial safety, computational efficiency and conservative automatic matching.

Exact-only and hybrid matching remain configurable alternatives. Standalone semantic matching is available for evaluation but is not enabled as an independent automatic reconciliation strategy.

See the [Product Matching Evaluation Report](docs/evaluation/product_matching_report.md) and [Matching Strategy Decision](docs/evaluation/matching_strategy_decision.md) for detailed methodology, error analysis and engineering trade-offs.

## Financial Reconciliation Evaluation

### Synthetic Transaction Dataset

ReconFlow includes a reproducible synthetic dataset representing common accounts payable scenarios.

| Entity | Records |
|---|---:|
| Suppliers | 20 |
| Products | 100 |
| Purchase Orders | 300 |
| Goods Receipts | 270 |
| Invoices | 330 |
| Ground-Truth Scenarios | 300 |

### Scenario Distribution

| Scenario | Count |
|---|---:|
| Valid Transactions | 120 |
| Quantity Mismatch | 45 |
| Price Mismatch | 45 |
| Missing Receipt | 30 |
| Duplicate Invoice | 30 |
| Unmatched Product | 30 |

### Financial Regression Results

The calibrated fuzzy production configuration preserved the expected financial reconciliation results.

| Metric | Result |
|---|---:|
| Correct reconciliation scenarios | 300/300 |
| Exception exact-set accuracy | 100% |
| Binary reconciliation status accuracy | 100% |
| Exception precision | 100% |
| Exception recall | 100% |
| Labelled product mappings | 972 |
| Correct product mappings | 942 |
| Canonical product mapping accuracy | 96.91% |
| Intentional unauthorized-product rejections | 30 |
| Unexplained incorrect mappings | 0 |
| Known disputed financial amount | $1,121,867.41 |
| Invoices with unknown financial impact | 30 |

The unresolved-mapping audit identified all 30 incorrect canonical mappings as intentional rejections of unauthorized product identifiers.

Canonical product identity and purchase order authorization are distinct concepts. A product may be correctly identified in the underlying catalog while still being unauthorized for a particular purchase order.

The disputed amount represents calculated discrepancies in synthetic transactions, not actual financial savings or independently verified monetary losses.

## Document Extraction Evaluation

The native PDF information extraction pipeline was evaluated using 900 generated financial documents.

| Metric | Result |
|---|---:|
| Documents evaluated | 900 |
| Document classification accuracy | 100.00% |
| Header field accuracy | 100.00% |
| Line-item field accuracy | 99.43% |
| Conversion success rate | 99.78% |
| Strict document accuracy | 96.00% |
| Average processing time | 9.7 ms |

These measurements represent the native PDF extraction baseline and should not be interpreted as scanned-document OCR performance.

See [Information Extraction Documentation](docs/information_extraction.md) for additional details.

## Technology Stack

| Component | Technology |
|---|---|
| Programming Language | Python 3.11 |
| Database | SQLite |
| Data Validation | Pydantic |
| Native PDF Processing | PyMuPDF |
| Optical Character Recognition | PaddleOCR, PaddlePaddle, PaddleX |
| Image Processing | Pillow, NumPy |
| Synthetic PDF Generation | ReportLab |
| Fuzzy Matching | RapidFuzz |
| Semantic Matching | Sentence Transformers, PyTorch |
| Numerical Operations | NumPy |
| Evaluation Visualization | Matplotlib |
| Automated Testing | Pytest |
| Version Control | Git, GitHub |

## Repository Structure

```text
ReconFlow/
├── app/
│   ├── database/
│   ├── document_processing/
│   ├── evaluation/
│   ├── information_extraction/
│   ├── matching/
│   ├── reconciliation/
│   └── schemas/
├── config/
│   └── matching/
├── data/
│   ├── evaluation/
│   ├── ground_truth/
│   ├── results/
│   ├── samples/
│   └── synthetic/
├── docs/
│   ├── architecture.md
│   ├── business_rules.md
│   ├── document_fields.md
│   ├── evaluation_baseline.md
│   ├── information_extraction.md
│   └── evaluation/
├── scripts/
├── tests/
├── requirements.txt
├── requirements-dev.txt
├── requirements-lock.txt
├── PROJECT_STATUS.md
└── README.md
```

Generated databases, financial documents, model caches and intermediate evaluation outputs are excluded from version control.

Selected evaluation reports, benchmark datasets and calibrated configurations are retained for reproducibility.

## Installation

### Prerequisites

- Python 3.11
- Git
- Internet access for initial dependency and pretrained model downloads

The current development environment uses Windows and PowerShell.

### 1. Clone the Repository

```powershell
git clone https://github.com/tharunreddy1817/ReconFlow.git
cd ReconFlow
```

### 2. Create a Virtual Environment

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### 3. Install Dependencies

For application usage:

```powershell
python -m pip install -r requirements.txt
```

For development, testing and evaluation:

```powershell
python -m pip install -r requirements-dev.txt
```

To install the recorded development environment package versions:

```powershell
python -m pip install -r requirements-lock.txt
```

### 4. Verify Dependencies

```powershell
python -m pip check
```

Pretrained OCR and semantic embedding models may be downloaded during their first initialization.

Model weights are not included in the repository.

## Quick Start

Run the following commands from the project root.

### 1. Generate Synthetic Transactions

```powershell
python -m scripts.generate_data
```

The repository already contains synthetic transactions and ground-truth labels. Regeneration is optional when using the committed dataset.

### 2. Initialize the Database

```powershell
python -m app.database.connection
```

### 3. Import Synthetic Transactions

```powershell
python -m scripts.import_data
```

### 4. Run Batch Reconciliation

```powershell
python -m scripts.run_reconciliation
```

Expected summary using the current production configuration and synthetic dataset:

```text
Total invoices: 330

MATCHED: 120
EXCEPTION: 180
REVIEW_REQUIRED: 30
```

### 5. Reconcile an Individual Invoice

```powershell
python -m scripts.run_reconciliation --invoice-id INV-00223
```

The individual reconciliation result includes structured financial exceptions, product matching evidence, validation issues and recommended actions.

## Document Processing

### Generate Native PDF Documents

```powershell
python -m scripts.generate_documents
```

### Generate Scanned Documents

```powershell
python -m scripts.generate_scanned_documents
```

Generated scanned datasets may require substantial local storage.

### Process a Financial Document

```powershell
python -m scripts.process_document data/documents/native/INV-00001.pdf
```

### Evaluate Information Extraction

```powershell
python -m scripts.evaluate_extraction
```

## Matching Configuration

Runtime matching behavior is controlled through:

`config/matching/production.json`

The default configuration uses calibrated fuzzy matching.

| Parameter | Value |
|---|---:|
| Strategy | FUZZY |
| Fuzzy match threshold | 0.75 |
| Fuzzy review threshold | 0.65 |
| Ambiguity margin | 0.05 |
| Top candidates | 5 |

The reconciliation CLI loads the production configuration automatically.

To provide an explicit configuration:

```powershell
python -m scripts.run_reconciliation --matching-config config/matching/production.json
```

Supported runtime strategies are `EXACT`, `FUZZY` and `HYBRID`.

## Reproduce Evaluation Results

Install the development dependencies before running evaluation workflows.

### Generate the Matching Benchmark

```powershell
python -m scripts.generate_matching_dataset
```

### Run Baseline Calibration Evaluation

```powershell
python -m scripts.evaluate_matching --split calibration --matcher all
```

### Calibrate Matching Parameters

```powershell
python -m scripts.calibrate_matching
```

### Run Held-Out Baseline Evaluation

```powershell
python -m scripts.evaluate_matching --split test --matcher all
```

### Evaluate Frozen Matching Configurations

```powershell
python -m scripts.evaluate_matching --split test --matcher fuzzy --config config/matching/fuzzy.json
```

```powershell
python -m scripts.evaluate_matching --split test --matcher semantic --config config/matching/semantic.json
```

```powershell
python -m scripts.evaluate_matching --split test --matcher hybrid --config config/matching/hybrid.json
```

### Analyze and Visualize Matching Results

```powershell
python -m scripts.analyze_matching_results
python -m scripts.visualize_matching_results
```

### Evaluate Financial Reconciliation

```powershell
python -m scripts.evaluate_reconciliation
```

### Audit Unresolved Product Mappings

```powershell
python -m scripts.audit_unresolved_mappings
```

Evaluation reports are generated under `data/results/`.

## Automated Testing

Run the complete test suite:

```powershell
python -m pytest tests -q
```

Current milestone:

```text
417 passed
```

The test suite covers:

- Financial entity validation.
- Synthetic dataset generation and integrity.
- Database persistence and retrieval.
- Deterministic reconciliation rules.
- Native PDF and OCR processing.
- Structured information extraction.
- Exact, fuzzy, semantic and hybrid matching.
- Matching safety mechanisms.
- Evaluation metrics and dataset separation.
- Production configuration loading and propagation.
- Financial reconciliation regression behavior.

## Safety and Design Principles

ReconFlow separates probabilistic product matching from deterministic financial validation.

- Matching candidates are restricted to authorized purchase order products.
- Uncertain matches are rejected or routed for manual review.
- Financial calculations use explicit business rules.
- Supporting evidence is retained in structured reconciliation results.
- Unknown financial impact is not silently represented as zero.
- Evaluation ground truth is maintained separately from operational data.
- The system does not autonomously authorize invoices or execute payments.

## Current Limitations

- Evaluation uses synthetic financial transactions and product descriptions.
- Real-world supplier document layouts require additional validation.
- Synthetic scenarios primarily contain one intentional discrepancy category.
- Taxes, discounts and more complex procurement workflows are not comprehensively modeled.
- OCR performance depends on document quality and computational resources.
- Similarity scores are not calibrated probabilities.
- Zero observed unsafe fuzzy matches does not guarantee zero future matching errors.
- The held-out matching benchmark was used for strategy selection, so further independent evaluation is required.
- Clean-environment and cross-platform dependency reproducibility have not been fully established.
- A unified upload interface, LLM investigation agent and persistent human approval workflow are not yet implemented.

## Development Roadmap

### Completed

- [x] Project foundation and entity schemas
- [x] Synthetic transaction generation
- [x] SQLite persistence layer
- [x] Deterministic three-way reconciliation
- [x] Native PDF and OCR processing
- [x] Structured information extraction
- [x] Exact, fuzzy, semantic and hybrid product matching
- [x] Matching benchmark dataset generation
- [x] Threshold and weight calibration
- [x] Matching performance and safety evaluation
- [x] Configurable production matching strategy
- [x] Financial regression evaluation
- [x] Automated testing and technical documentation

### Planned

- [ ] Evidence-based exception investigation agent
- [ ] AI-assisted resolution recommendations
- [ ] Persistent human review and approval workflow
- [ ] Reconciliation result and audit history persistence
- [ ] FastAPI backend
- [ ] Interactive reconciliation dashboard
- [ ] Continuous integration
- [ ] Independent real-world document evaluation
- [ ] Deployment

See [PROJECT_STATUS.md](PROJECT_STATUS.md) for milestone-level development progress.

## Technical Documentation

| Document | Description |
|---|---|
| [System Architecture](docs/architecture.md) | Component architecture and processing flows |
| [Business Rules](docs/business_rules.md) | Financial reconciliation rules |
| [Document Fields](docs/document_fields.md) | Financial document schemas and fields |
| [Baseline Evaluation](docs/evaluation_baseline.md) | Deterministic reconciliation baseline |
| [Information Extraction](docs/information_extraction.md) | Document extraction implementation and evaluation |
| [Product Matching Report](docs/evaluation/product_matching_report.md) | Matching experiments, metrics and error analysis |
| [Matching Strategy Decision](docs/evaluation/matching_strategy_decision.md) | Production strategy selection and engineering trade-offs |

---

ReconFlow is an actively developed portfolio and research-oriented software project exploring applied AI, natural language processing, document understanding, backend engineering and financial operations automation.

---

## Application Service Layer and Reliable Persistence

ReconFlow includes a reusable application service layer that integrates document ingestion, information extraction, product matching, deterministic reconciliation and database persistence.

### Reliable Document Ingestion

- SHA-256 file fingerprinting and idempotent ingestion.
- Duplicate file detection, including renamed copies.
- Canonical business entity comparison.
- Conflicting document detection without overwriting existing records.
- Atomic persistence of document headers and line items.
- Preservation of distinct duplicate supplier invoices for reconciliation.
- Failed ingestion tracking and retry support.
- Persistent ingestion audit history.

### Reconciliation Execution and History

- Read-only and persistent reconciliation workflows.
- Single-invoice and batch reconciliation.
- Persistent matching configurations and execution metadata.
- Historical reconciliation results.
- Line-level matching decisions and financial calculations.
- Structured exceptions and supporting evidence.
- Independent persistence of successful batch results.
- Recovery through repeated reconciliation when missing documents become available.

### Application Service Usage

**Document ingestion:**

```python
from app.services import IngestionService

service = IngestionService()

result = service.ingest_and_persist(
    "data/documents/native/PO-00001.pdf"
)

print(result.record.status)
print(result.record.entity_id)
```

**Invoice reconciliation and persistence:**

```python
from app.services import ReconciliationService

service = ReconciliationService()

service.reconcile_and_persist("INV-00028")

stored = service.get_latest_result("INV-00028")

print(stored.result.status)
print(stored.result.exceptions)
print(stored.result.total_disputed_amount_cents)
```

### Database Architecture

The SQLite persistence layer contains 13 application tables:

| Category | Tables |
|---|---:|
| Business entities and line items | 8 |
| Reconciliation execution and results | 4 |
| Document ingestion audit | 1 |
| **Total** | **13** |

The application services manage transaction boundaries, while database repositories handle persistence and retrieval.

### End-to-End Integration Testing

The system has been tested using actual generated native PDFs and isolated SQLite databases.

| Integration test category | Passed |
|---|---:|
| Database isolation | 1 |
| Native PDF ingestion | 3 |
| Duplicate upload prevention | 1 |
| Reconciliation and persistence | 4 |
| Exception detection | 5 |
| Exception persistence | 5 |
| Recovery workflows | 2 |
| **Total** | **21** |

### Latest Validation Results — Day 8

| Metric | Result |
|---|---:|
| Automated tests passed | 521 |
| New automated tests introduced | 104 |
| Ground-truth reconciliation scenarios | 300 |
| Invoices processed | 330 |
| Exception detection exact-match accuracy | 100% |
| Reconciliation status accuracy | 100% |
| Exception detection Micro F1 | 100% |
| Exception detection Macro F1 | 100% |
| Canonical product mapping accuracy | 96.91% |
| Foreign key violations | 0 |
| Database integrity check | Passed |

The 30 incorrect canonical product mappings correspond to previously audited intentional unauthorized product rejections.

All existing reconciliation baseline results were preserved after integrating the application service layer.

### Reconciliation Summary

| Invoice status | Count |
|---|---:|
| MATCHED | 120 |
| EXCEPTION | 180 |
| REVIEW_REQUIRED | 30 |
| **Total** | **330** |

| Exception category | Count |
|---|---:|
| Quantity mismatch | 45 |
| Price mismatch | 45 |
| Missing receipt | 30 |
| Duplicate invoice | 60 |
| Unmatched product | 30 |

- Aggregate known disputed amount: **$1,121,867.41**
- Invoices with unknown financial impact: **30**
- Production matching strategy: **FUZZY**

Exception counts represent invoice-level exception occurrences and are not necessarily mutually exclusive.

### Running Integration Tests

```bash
python -m pytest tests/test_end_to_end.py -v
```

Run the complete automated test suite:

```bash
python -m pytest -q
```

Verify reconciliation performance:

```bash
python -m scripts.evaluate_reconciliation
```

### Additional Technical Documentation

- [System Architecture](docs/architecture.md)
- [Application Service Layer](docs/service_layer.md)

### Current Limitations

- Evaluation results are based on synthetic business transactions.
- End-to-end integration coverage currently focuses on native PDFs.
- Automatic recovery of interrupted ingestion and reconciliation operations is not yet implemented.
- Business document version management is not yet implemented.
- Human approval workflows, REST API endpoints and AI investigation agents remain under development.

### Upcoming Development

The application service layer establishes the foundation for:

- FastAPI REST endpoints.
- Document upload and reconciliation APIs.
- Read-only AI investigation tools.
- Evidence-based exception investigation.
- Resolution recommendations and human approval workflows.
- Interactive reconciliation dashboards.

## REST API

ReconFlow exposes a FastAPI-based REST API for automated document ingestion, transaction retrieval, invoice reconciliation and audit history.

### Start the API

```powershell
python -m uvicorn app.main:app --reload
```

Access the interactive API documentation at:

http://127.0.0.1:8000/docs

### API Capabilities

- PDF and image document uploads.
- Automated information extraction and transaction persistence.
- Idempotent ingestion using SHA-256 fingerprints.
- Purchase order, goods receipt and invoice retrieval.
- Individual and batch invoice reconciliation.
- Persistent reconciliation results and execution history.
- Paginated ingestion and reconciliation audit records.
- Standardized error handling and upload security validation.

Detailed documentation: [ReconFlow REST API](docs/API.md)

## Application Architecture

```text
Client / Swagger UI
        |
        v
FastAPI REST API
        |
        v
Application Services
        |
        +--> Document Processing
        |         |
        |         v
        |    Information Extraction
        |
        +--> Intelligent Product Matching
        |
        +--> Three-Way Reconciliation Engine
        |
        v
Database Repositories
        |
        v
SQLite Persistence
```

## Testing and Validation

| Metric | Result |
|---|---:|
| Automated tests passed | 697 |
| End-to-end API integration tests | 20 |
| REST API endpoints | 11 |
| Supported discrepancy categories | 5 |

The integration suite validates real PDF ingestion, structured extraction, financial discrepancy detection, duplicate protection, transaction conflicts, audit history, application reinitialization and database isolation.

```powershell
python -m pytest -q
```

## AI Investigation Agent

ReconFlow includes a tool-calling investigation agent that retrieves financial evidence and assists with invoice reconciliation exception analysis.

### Capabilities

- Retrieve invoices, purchase orders and goods receipts.
- Inspect previous invoices and supplier transaction history.
- Retrieve persisted matching and reconciliation evidence.
- Access advisory reconciliation guidelines.
- Perform multi-step investigations through controlled tool calling.
- Record tool requests, evidence and execution metadata.
- Enforce investigation scope and configurable execution limits.

### Offline Investigation

Run an investigation without an API key:

```powershell
python -m scripts.run_agent_investigation --mode mock
```

### Live Investigation

Configure OPENAI_API_KEY in a local .env file and run:

```powershell
python -m scripts.run_agent_investigation --mode live --invoice-id YOUR_INVOICE_ID
```

Live execution requires separate API access. Only synthetic financial records should be used for development testing.

### Security

The agent uses registered read-only tools, strict argument validation, investigation scope enforcement and bounded execution.

Financial calculations remain controlled by the deterministic reconciliation engine. Generated recommendations are advisory and require human review.

See [Agent Architecture](docs/AGENT_ARCHITECTURE.md) for implementation details and current limitations.

## Structured AI Investigation and Human Review

ReconFlow extends deterministic invoice reconciliation with an AI-assisted investigation workflow that analyzes exceptions, retrieves supporting evidence, and recommends resolution actions for human approval.

### Key Features

- **Structured Investigation Reports:** Converts LLM responses into strictly validated Pydantic models containing findings, evidence references, recommendations, and uncertainties.
- **Evidence Validation:** Verifies that findings reference successful tool calls and match persisted reconciliation results.
- **Resolution Policies:** Restricts recommended actions according to the detected exception type.
- **Financial Integrity:** Preserves deterministic financial calculations and prevents AI-generated financial overrides.
- **Investigation Persistence:** Stores successful and failed investigations, structured reports, execution traces, and timestamps.
- **Human Review:** Supports approval and rejection with transactional audit history.
- **Stale Evidence Protection:** Prevents approval of investigations based on outdated reconciliation results.
- **Secure API Responses:** Excludes raw execution traces and sanitizes internal error messages.

### Investigation Workflow

```text
Reconciliation Result
        |
        v
Bounded AI Investigation Agent
        |
        v
Authorized Evidence Retrieval
        |
        v
Structured Investigation Draft
        |
        v
Evidence and Resolution Validation
        |
        v
Validated Investigation Report
        |
        v
Database Persistence
        |
        v
Human Review
   /         \
Approved    Rejected
```

### Investigation API

| Method | Endpoint | Description |
|---|---|---|
| POST | `/api/v1/investigations` | Execute an investigation |
| GET | `/api/v1/investigations` | List and filter investigations |
| GET | `/api/v1/investigations/{id}` | Retrieve an investigation |
| GET | `/api/v1/invoices/{id}/investigations` | Retrieve invoice investigation history |
| POST | `/api/v1/investigations/{id}/reviews` | Submit a human review |
| GET | `/api/v1/investigations/{id}/reviews` | Retrieve review audit history |

### Testing and Reliability

The investigation workflow is covered by unit, repository, service, API, security, and end-to-end integration tests.

End-to-end tests exercise the actual application pipeline using scripted LLM responses, enabling reproducible testing without external API dependencies.

Verified scenarios include:

- Successful exception investigations.
- Fabricated evidence and invalid recommendations.
- Unauthorized tool calls and cross-invoice access.
- Malformed provider responses and execution limits.
- Stale reconciliation evidence.
- Human review conflicts and transactional consistency.
- Financial record integrity.

### Design Principles

- Deterministic reconciliation remains the authoritative source of financial information.
- AI assists investigation and decision-making rather than executing financial transactions.
- Resolution recommendations require human review.
- Investigation approval does not authorize invoice payment.
- Evidence provenance, financial consistency, and auditability are enforced throughout the workflow.

### Current Limitations

ReconFlow is currently intended for controlled development and evaluation. Authentication, role-based authorization, comprehensive live LLM evaluation, and independent natural-language claim verification remain future improvements.

### Additional Documentation

- [Agent Architecture](docs/AGENT_ARCHITECTURE.md)
- [Investigation Workflow](docs/INVESTIGATION_WORKFLOW.md)
- [API Documentation](docs/API.md)

## Interactive Reconciliation Dashboard

ReconFlow includes a Streamlit-based dashboard that integrates document ingestion, financial reconciliation, AI-assisted exception investigation and human review into a unified application.

The dashboard communicates with the FastAPI backend through a reusable HTTP client, preserving separation between presentation, business logic and database persistence.

### Dashboard Workspaces

| Workspace | Capabilities |
|---|---|
| Overview | Operational metrics, financial summaries, reconciliation coverage and exception distributions |
| Documents | Document upload, ingestion outcomes, duplicate detection and ingestion history |
| Reconciliation | Individual and batch reconciliation, financial exceptions, matching evidence and execution history |
| AI Investigations | Exception investigation, validated reports, evidence references, recommendations and investigation history |
| Human Review | Pending review queues, approval, rejection and persistent audit history |

### Dashboard Architecture

```mermaid
flowchart TD
    A[Streamlit Dashboard] --> B[Reusable REST API Client]
    B --> C[FastAPI Backend]
    C --> D[Document Ingestion Service]
    C --> E[Reconciliation Service]
    C --> F[Investigation Service]
    D --> G[Document Processing and Extraction]
    E --> H[Product Matching and Financial Rules]
    F --> I[Bounded AI Investigation Agent]
    I --> J[Evidence and Resolution Validation]
    D --> K[Database Repositories]
    E --> K
    F --> K
    K --> L[SQLite Database]
```

The dashboard does not directly access the database or perform financial reconciliation calculations.

### Operational Analytics

The Overview workspace provides aggregate metrics calculated from persisted reconciliation results.

- Total, reconciled and unreconciled invoices.
- Reconciliation coverage.
- Matched, exception and review-required invoice counts.
- Aggregate invoice amounts.
- Known disputed financial amounts.
- Invoices with unknown financial impact.
- Exception category distributions.
- Investigation and pending review counts.
- Recent reconciliation execution history.

Analytics use the latest eligible reconciliation result for each invoice to prevent historical results from inflating aggregate metrics.

### Reconciliation Management

Users can execute reconciliation for individual invoices, selected invoice groups or the complete invoice dataset.

The dashboard displays:

- Reconciliation status and financial impact.
- Structured financial exceptions.
- Expected and actual financial values.
- Product matching decisions and confidence scores.
- Supporting purchase order, goods receipt and invoice references.
- Historical reconciliation results.
- Batch execution outcomes.

Batch reconciliation requires explicit user confirmation.

### AI-Assisted Investigation

Invoices containing exceptions or requiring manual review can be investigated through the dashboard.

The investigation interface presents:

- Current reconciliation context.
- Structured investigation summaries.
- Exception-specific findings.
- Supporting evidence references.
- Possible causes and uncertainties.
- Policy-constrained resolution recommendations.
- Tool execution and token usage statistics.
- Persistent investigation history.

Investigation reports are validated by the backend before being made available for human review.

### Human Review and Auditability

Completed investigations can be approved or rejected through a dedicated human review workspace.

The review workflow includes:

- Pending investigation queues.
- Structured report and evidence inspection.
- Reviewer identifiers and optional comments.
- Explicit submission confirmation.
- Persistent review decisions and timestamps.
- Review audit consistency checks.
- Stale evidence protection.
- Recovery controls for uncertain submission outcomes.

Approval represents acceptance of an investigation report and its advisory recommendations. It does not automatically execute corrective actions, modify financial records or authorize invoice payments.

### Additional REST API Endpoints

The dashboard is supported by additional paginated retrieval and analytics endpoints.

| Method | Endpoint | Description |
|---|---|---|
| GET | `/api/v1/invoices` | Retrieve invoice summaries |
| GET | `/api/v1/reconciliation/results` | Retrieve latest reconciliation results |
| GET | `/api/v1/reconciliation/runs` | Retrieve reconciliation execution history |
| GET | `/api/v1/reconciliation/summary` | Retrieve aggregate reconciliation metrics |

The application currently exposes 21 REST API endpoints.

### Running the Dashboard

Install the project dependencies:

```powershell
python -m pip install -r requirements.txt
```

Initialize and populate the database using the Quick Start instructions above.

Start the FastAPI backend in the first terminal:

```powershell
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Start the Streamlit dashboard in a second terminal:

```powershell
python -m streamlit run dashboard/main.py --server.address 127.0.0.1
```

| Application | URL |
|---|---|
| Streamlit Dashboard | http://127.0.0.1:8501 |
| FastAPI Documentation | http://127.0.0.1:8000/docs |
| Backend Health Endpoint | http://127.0.0.1:8000/health |

The backend URL can be configured through the `RECONFLOW_API_BASE_URL` environment variable.

Live AI investigations require valid provider credentials and available API credits.

### Dashboard Technology Stack

| Component | Technology |
|---|---|
| Interactive Dashboard | Streamlit |
| REST API | FastAPI |
| ASGI Server | Uvicorn |
| HTTP Communication | Requests |
| Data Presentation | Pandas |
| Visualization | Streamlit, Altair |
| Application Persistence | SQLite |
| UI Interaction Testing | Streamlit AppTest |
| API Integration Testing | FastAPI TestClient, HTTPX |
| Automated Testing | Pytest |

### End-to-End Testing

Dashboard integration tests exercise the complete application workflow using the real API client, FastAPI routes, application services, reconciliation engine, investigation pipeline and isolated SQLite databases.

Successful AI investigation tests use scripted provider responses to ensure deterministic and reproducible execution without external API dependencies.

Verified integration scenarios include document ingestion, duplicate protection, financial discrepancy detection, reconciliation history, validated investigations, human review, stale evidence rejection, mutation recovery and financial record integrity.

Run the dashboard integration tests:

```powershell
python -m pytest tests/test_dashboard_e2e.py -q
```

Run all dashboard tests:

```powershell
python -m pytest tests -k dashboard -q
```

Run the complete automated test suite:

```powershell
python -m pytest -q
```

### Latest Validation Results — Day 12

| Metric | Result |
|---|---:|
| Total automated tests passed | 1,599 |
| Backend tests passed | 1,154 |
| Dashboard unit and interaction tests passed | 352 |
| Dashboard end-to-end integration tests passed | 93 |
| REST API endpoints | 21 |
| Dashboard workspaces | 5 |
| Synthetic reconciliation scenarios | 300 |
| Invoices evaluated | 330 |
| Exception detection accuracy | 100.00% |
| Reconciliation status accuracy | 100.00% |
| Exception detection Micro F1 | 100.00% |
| Exception detection Macro F1 | 100.00% |
| Canonical product mapping accuracy | 96.91% |
| Foreign key violations | 0 |
| Database integrity check | Passed |

All financial reconciliation baseline metrics were preserved after dashboard integration.

Reported evaluation metrics are based on controlled synthetic datasets and should not be interpreted as real-world production accuracy.

### Reliability and Safety

- Centralized API communication and error handling.
- Configurable connection and operation timeouts.
- No automatic retry of financial or review mutation requests.
- Explicit confirmation for batch reconciliation and human review.
- Persistent backend state as the authoritative source of application data.
- Conservative handling of unknown financial impact.
- Immutable investigation reports and separate review audit records.
- Financial record integrity during AI investigation and human review.

### Current Limitations

The dashboard is intended for controlled local development and evaluation.

Live LLM investigation verification remains pending because of insufficient provider API credits. Successful investigation and review integration tests have been completed using scripted provider responses.

Authentication, role-based authorization, asynchronous background execution and production deployment remain future improvements.

### Additional Documentation

- [Dashboard Architecture](docs/dashboard_architecture.md)
- [Dashboard Usage](docs/dashboard_usage.md)
- [Project Development Progress](PROJECT_STATUS.md)

## Testing and Quality Assurance

ReconFlow includes automated unit, integration, security, concurrency and end-to-end tests covering its document processing pipeline, reconciliation engine, REST API, AI investigation agent, persistence layer and Streamlit dashboard.

### Latest Verified Results

| Metric | Result |
|---|---:|
| Automated tests passed | 2,094 |
| Statement coverage | 98.15% |
| Branch coverage | 95.02% |
| Combined coverage | 97.45% |
| Synthetic reconciliation scenarios | 300 |
| Exception detection accuracy | 100% |
| Reconciliation status accuracy | 100% |
| Product mapping accuracy | 96.91% |

Coverage was measured across the application and dashboard packages. Reconciliation accuracy was evaluated using synthetic ground-truth data.

### Running Tests

Install development dependencies:

```bash
python -m pip install -r requirements-dev.txt
```

Run the complete test suite:

```bash
python -m pytest -q
```

Run tests for a specific component:

```bash
python -m pytest tests/test_reconciliation.py -q
```

Rerun previously failed tests:

```bash
python -m pytest --lf -q
```

Generate a coverage report:

```bash
python -m pytest --cov --cov-report=term-missing --cov-report=html -q
```

Identify slow tests:

```bash
python -m pytest --durations=15 -q
```

Tests use temporary databases, generated document fixtures and mocked AI providers where appropriate to reduce dependence on development resources and external services.

### Continuous Integration

GitHub Actions is configured to execute automated regression tests, generate coverage reports and audit locked dependencies for known vulnerabilities.

### Security Considerations

ReconFlow implements document upload validation, scoped read-only agent tools, bounded agent execution, structured evidence validation, transactional persistence and human approval requirements.

The project remains a portfolio MVP and is not intended for unattended production financial processing.

The latest dependency audit identified an unresolved Pillow 13.0.0 vulnerability (CVE-2026-137940). No fixed version was reported at the time of auditing. Hosted CI verification remains pending.

## Experimental Evaluation

ReconFlow was evaluated using synthetic purchase orders, goods
receipts and supplier invoices.

### Document Extraction

| Document quality | Normalized accuracy | Numeric accuracy |
|---|---:|---:|
| Native | 100% | 100% |
| High-quality scan | 93.33% | 100% |
| Medium-quality scan | 36.67% | 37.29% |
| Low-quality scan | 10% | 12.29% |

The full native-document evaluation included 900 PDFs.
Scan-quality comparisons used 30 paired source documents.

![Extraction accuracy](docs/figures/day14/extraction_accuracy.png)

### Intelligent Product Matching

| Approach | Precision | Recall | F1 |
|---|---:|---:|---:|
| Exact | 100% | 31.25% | 47.62% |
| Fuzzy | 100% | 78.33% | 87.85% |
| Semantic | 99.52% | 85.83% | 92.17% |
| Hybrid | 100% | 78.75% | 88.11% |

Fuzzy matching remains the default production strategy due to
its favorable balance of accuracy, latency and observed safety.

### Three-Way Reconciliation

- Achieved 100% scenario accuracy across 300 original synthetic
  reconciliation scenarios involving 330 invoices.
- Hybrid matching improved varied-description mapping accuracy
  from 82.94% to 90.03% compared with fuzzy matching.
- No unsafe product acceptances or false clearances were
  observed in the reconciliation experiments.

![Reconciliation challenge](docs/figures/day14/reconciliation_challenge.png)

### AI Investigation Benchmark

| Approach | Completion rate | Weighted quality | Completion-adjusted quality |
|---|---:|---:|---:|
| Deterministic | 100% | 100% | 100% |
| Fixed-context LLM | 88.89% | 96.02% | 85.35% |
| Tool-calling agent | 77.78% | 96.23% | 74.85% |

The evaluation compared investigation quality, evidence grounding,
policy compliance, latency and estimated API costs.

Qualitative scores were obtained using AI-assisted rubric assessment,
not independent human evaluation.

![Agent quality](docs/figures/day14/agent_quality.png)

### Testing and Reliability

- **2,301 automated tests passed**
- **97.18% application coverage, including branch coverage**
- Verified database integrity and benchmark artifact integrity.
- Unit, integration, security, API and end-to-end testing.

### Detailed Evaluation

- [Experimental findings and limitations](docs/day14_evaluation_findings.md)
- [Benchmark comparison tables](docs/day14_benchmark_tables.md)
- [Agent evaluation rubric](docs/agent_evaluation_rubric.md)

These results describe performance on synthetic evaluation datasets,
not validated real-world production performance.
