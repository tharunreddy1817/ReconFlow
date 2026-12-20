# AI Invoice Reconciliation Agent

## Overview

An AI-powered accounts payable system designed to automate invoice reconciliation through three-way matching between purchase orders, goods receipt notes, and supplier invoices.

The system aims to detect financial discrepancies, investigate exceptions, and generate evidence-based recommendations for human review.

## Problem Statement

Organizations process large volumes of supplier invoices, often requiring manual verification against purchase orders and delivery records. This process can be time-consuming and prone to errors, resulting in incorrect payments, duplicate payments, and operational inefficiencies.

This project aims to reduce manual effort and improve the accuracy and transparency of invoice reconciliation.

## Planned Features

- Document ingestion from PDF, image, JSON, and CSV files.
- OCR and structured information extraction.
- Automated three-way matching.
- Exact, fuzzy, and semantic product matching.
- Quantity and price discrepancy detection.
- Missing goods receipt detection.
- Duplicate invoice detection.
- Unmatched product detection.
- AI-powered exception investigation.
- Evidence-based resolution recommendations.
- Human review and approval dashboard.
- Audit trails and performance evaluation.

## Planned Technology Stack

| Component | Technology |
|---|---|
| Programming Language | Python 3.11 |
| Database | SQLite |
| Data Validation | Pydantic |
| Synthetic Data | Faker |
| Data Processing | Pandas, NumPy |
| Document Processing | PyMuPDF, PaddleOCR |
| PDF Generation | ReportLab |
| Product Matching | RapidFuzz, Sentence Transformers |
| Backend | FastAPI |
| AI Agent | LLM API with tool calling |
| Frontend | Streamlit |
| Testing | Pytest |
| Evaluation | Scikit-learn |
| Version Control | Git, GitHub |

## Planned System Workflow

1. Upload purchase orders, goods receipts, and supplier invoices.
2. Extract and validate structured document information.
3. Identify corresponding products across documents.
4. Perform three-way matching and detect discrepancies.
5. Investigate exceptions using an AI agent.
6. Generate evidence-based recommendations.
7. Present recommendations for human review.
8. Record decisions and actions in an audit trail.

## Safety and Design Principles

- Human approval is required for financial decisions.
- The system does not execute real payments.
- AI investigation tools have read-only access to operational data.
- Recommendations must be supported by available evidence.
- Operational data and evaluation ground truth are maintained separately.

## Project Status

## Development Progress

ReconFlow is currently under active development.

- [x] Project foundation and environment setup
- [x] Entity schemas and data validation
- [x] Reconciliation business rules
- [x] Sample transaction generation
- [x] Synthetic dataset generation
- [x] SQLite database integration
- [x] Deterministic reconciliation engine
- [x] OCR and document extraction
- [ ] Fuzzy and semantic product matching
- [ ] FastAPI backend
- [ ] AI investigation agent
- [ ] Human review dashboard
- [ ] Automated testing and evaluation
- [ ] Deployment and final documentation

### Run Sample Data Generation

```bash
python -m scripts.create_samples
```

### Run Sample Validation

```bash
python -m scripts.validate_samples
```

## Project Goals

This project explores the practical application of artificial intelligence, natural language processing, backend engineering, database systems, and software testing to a real-world financial operations problem.

## Synthetic Dataset Generation

ReconFlow includes a reproducible synthetic data generation pipeline designed to simulate real-world accounts payable transactions and reconciliation exceptions.

### Dataset Overview

| Entity | Records |
|---|---:|
| Suppliers | 20 |
| Products | 100 |
| Purchase Orders | 300 |
| Goods Receipts | 270 |
| Invoices | 330 |
| Ground-Truth Labels | 300 |

### Reconciliation Scenarios

| Scenario | Count | Distribution |
|---|---:|---:|
| Valid Transactions | 120 | 40% |
| Quantity Mismatch | 45 | 15% |
| Price Mismatch | 45 | 15% |
| Missing Receipt | 30 | 10% |
| Duplicate Invoice | 30 | 10% |
| Unmatched Product | 30 | 10% |

### Product Description Variations

To simulate inconsistent product descriptions across business documents, the generator introduces:

- Abbreviations
- Synonym replacements
- Case variations
- Word reordering
- Formatting inconsistencies
- Minor spelling errors

Approximately 40% of invoice line-item descriptions are modified while preserving their underlying product identities and financial information.

### Generate Dataset

From the project root:

```bash
python -m scripts.generate_data
```

Generated transaction documents are stored in `data/synthetic/`, while expected reconciliation results and canonical product mappings are stored separately in `data/ground_truth/`.

The generator uses a fixed random seed to ensure reproducibility.

### Automated Testing

```bash
python -m pytest -v
```

Dataset tests cover:

- Document counts and scenario distribution
- Unique identifiers
- Referential integrity
- Financial calculations
- Discrepancy correctness
- Product description variations
- Ground-truth mappings
- Dataset reproducibility
- JSON schema validation

### Current Limitations

- Transactions use a simplified purchase order lifecycle.
- Each scenario contains at most one intentional discrepancy type.
- Partial deliveries, taxes and discounts are not yet modeled.
- Description variations are synthetically generated rather than extracted from real documents.
- Canonical identifiers and synthetic naming patterns must be excluded where appropriate during AI matching evaluation to prevent data leakage.

## Database and Persistence Layer

ReconFlow uses SQLite as its relational database to store suppliers, products, purchase orders, goods receipts and invoices.

### Database Features

- Eight relational tables with primary and foreign key constraints.
- Separate document headers and line items.
- Integer-based monetary storage to prevent floating-point precision errors.
- Transaction-based data ingestion with automatic rollback.
- Parameterized SQL queries.
- Indexed columns for efficient document retrieval.
- Support for missing product IDs and duplicate invoice numbers.
- Pydantic-based validation during insertion and retrieval.

### Initialize the Database

```bash
python -m app.database.connection
```

### Import Synthetic Data

```bash
python -m scripts.import_data
```

### Run Database Tests

```bash
python -m pytest tests/test_database.py -v
```

### Run All Tests

```bash
python -m pytest tests/ -v
```

The generated SQLite database is excluded from version control and can be recreated using the database initialization and data import scripts.

### Deterministic Reconciliation Engine

- Three-way matching between purchase orders, goods receipts,
  and supplier invoices.
- Exact product ID matching with ambiguity detection.
- Detection of five primary exception categories:
  - Quantity mismatch
  - Price mismatch
  - Missing receipt
  - Duplicate invoice
  - Unmatched product
- Partial delivery and cumulative billing support.
- Chronological transaction filtering.
- Duplicate invoice detection across purchase orders.
- Invoice arithmetic and unit-of-measure validation.
- Financial discrepancy calculations without double-counting.
- Structured reconciliation results with supporting evidence.
- Human review safeguards.
- Individual and batch reconciliation through a CLI.

## System Architecture

```mermaid
flowchart TD
    A[Structured Transaction Data] --> B[Pydantic Validation]
    B --> C[SQLite Database]
    C --> D[Database Repository]
    D --> E[Reconciliation Engine]
    E --> F[Exact Product Matcher]
    F --> G[Discrepancy Rules]
    G --> H[Financial Calculations]
    H --> I[Structured Reconciliation Result]
    I --> J[Human Review]
```

## Running Reconciliation

Run reconciliation across all stored invoices:

```bash
python -m scripts.run_reconciliation
```

Reconcile an individual invoice:

```bash
python -m scripts.run_reconciliation --invoice-id INV-00223
```

Run the deterministic baseline evaluation:

```bash
python -m scripts.evaluate_reconciliation
```

Run the automated test suite:

```bash
python -m pytest tests -q
```

## Deterministic Reconciliation Baseline

The initial reconciliation engine was evaluated using a
controlled synthetic development dataset.

| Metric | Result |
|---|---:|
| Purchase order scenarios | 300 |
| Invoices processed | 330 |
| Invoice line items | 972 |
| Exception exact-set accuracy | 100% |
| Reconciliation status accuracy | 100% |
| Micro precision | 100% |
| Micro recall | 100% |
| Micro F1-score | 1.00 |
| Macro F1-score | 1.00 |
| Canonical product mapping accuracy | 96.91% |
| Automated tests passed | 74/74 |

These results establish a deterministic baseline for future
OCR, fuzzy matching, semantic matching and AI investigation
capabilities.

The results are based on synthetic development data and
do not establish real-world generalization.

## Current Limitations

- Supports structured transaction data only.
- Product matching currently relies on exact product IDs.
- Missing or ambiguous product IDs require further review.
- Suspected duplicate invoices require human investigation.
- Synthetic scenarios primarily contain one intentional
  discrepancy.
- Product identification and PO authorization are not yet
  evaluated separately.
- Financial discrepancy amounts have not been independently
  validated across the entire dataset.
- No OCR, semantic matching or LLM investigation is currently
  implemented.
- No autonomous invoice approval or payment execution.

## Document Processing

ReconFlow supports automatic text extraction from native PDFs, scanned PDFs and image-based business documents.

### Supported Formats

- PDF
- PNG
- JPG / JPEG
- TIFF
- BMP

### Extraction Pipeline

1. Validate the input document.
2. Detect the document format.
3. Extract native PDF text when available.
4. Apply OCR to scanned pages and images.
5. Combine page-level extraction results.
6. Return standardized extraction objects with text, metadata and OCR confidence scores.

### Technologies

| Technology | Purpose |
|---|---|
| ReportLab | Synthetic PDF generation |
| PyMuPDF | Native text extraction and PDF rendering |
| Pillow | Image processing |
| NumPy | Image transformations |
| PaddleOCR | Optical character recognition |
| PaddlePaddle | Deep learning inference |
| Pydantic | Structured output validation |

### Generate Sample Documents

```bash
python scripts/generate_documents.py
python scripts/generate_scanned_documents.py
```

### Extract a Document

```python
from app.document_processing import extract_document

result = extract_document("path/to/document.pdf")

print(result.full_text)
print(result.extraction_method)
print(result.confidence)
```

### Run Document Processing Tests

```bash
python -m pytest tests/test_document_processing.py -v
```

OCR models are downloaded automatically during the first OCR execution. The current implementation uses lightweight PP-OCRv5 mobile models with CPU inference.

### Structured Information Extraction

ReconFlow converts native and scanned financial documents into validated transaction records using a modular information extraction pipeline.

- Weighted document type classification.
- Regular expression-based header extraction.
- Native PDF and OCR table reconstruction.
- Wrapped-description handling.
- Integer-based monetary representation.
- Pydantic transaction validation.
- Stage-specific error reporting.
- Batch document processing.
- Extraction accuracy evaluation.

### Document Processing

Process a financial document:

```bash
python -m scripts.process_document data/documents/native/INV-00001.pdf
```

Evaluate document extraction performance:

```bash
python -m scripts.evaluate_extraction
```

### Extraction Performance — Native PDF Baseline

| Metric | Result |
|---|---:|
| Documents evaluated | 900 |
| Classification accuracy | 100.00% |
| Header field accuracy | 100.00% |
| Line-item field accuracy | 99.43% |
| Conversion success rate | 99.78% |
| Strict document accuracy | 96.00% |
| Average processing time | 9.7 ms |

Results are measured using generated synthetic financial documents.

See [Information Extraction Documentation](docs/information_extraction.md) for implementation details, evaluation methodology and current limitations.

