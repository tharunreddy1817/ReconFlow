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
- [ ] Synthetic dataset generation
- [ ] SQLite database integration
- [ ] Deterministic reconciliation engine
- [ ] OCR and document extraction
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