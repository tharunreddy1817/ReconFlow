# ReconFlow — AI Invoice Reconciliation Agent

An accounts payable reconciliation system combining document understanding,
intelligent product matching, deterministic financial validation and
evidence-grounded AI investigation.

![Python](https://img.shields.io/badge/Python-3.11-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688)
![Streamlit](https://img.shields.io/badge/Streamlit-Dashboard-FF4B4B)
![SQLite](https://img.shields.io/badge/Database-SQLite-blue)
![Tests](https://img.shields.io/badge/Tests-2318%20Passing-brightgreen)
![Coverage](https://img.shields.io/badge/Local%20Day%2016%20Coverage-97.02%25-blue)

## Overview

ReconFlow automates three-way matching between purchase orders, goods
receipts and supplier invoices to identify financial discrepancies
before payment.

It extracts structured information from financial documents, resolves
inconsistent product descriptions, applies deterministic reconciliation
rules and assists users with exception investigation through a bounded
AI agent.

An interactive dashboard supports document ingestion, reconciliation,
investigation, human review and persistent audit history.

ReconFlow is a portfolio MVP evaluated using synthetic financial
transactions, not a production payment processing system.

## Industry Problem

Accounts payable teams must verify that suppliers invoice only for
authorized products, agreed prices and received quantities.

Manual reconciliation becomes difficult when documents contain:

- Inconsistent product descriptions and identifiers.
- Incorrect quantities or unit prices.
- Missing goods receipt evidence.
- Duplicate invoices.
- Unauthorized products.
- Exceptions requiring investigation across multiple records.

ReconFlow addresses these problems through automated reconciliation
and evidence-based investigation while retaining human oversight.

## Key Features

| Component | Capabilities |
|---|---|
| Document processing | Native PDF extraction and OCR for scanned documents and images |
| Information extraction | Document classification, header extraction, line-item extraction and schema validation |
| Product matching | Exact, fuzzy, semantic and hybrid matching with conservative acceptance safeguards |
| Financial reconciliation | Three-way matching, cumulative billing, partial deliveries and discrepancy detection |
| Reliable ingestion | SHA-256 fingerprinting, duplicate detection, conflict handling and transactional persistence |
| AI investigation | Bounded tool calling, evidence retrieval, structured reports and policy-constrained recommendations |
| Human review | Approval, rejection, stale evidence protection and persistent review history |
| REST API | Document ingestion, reconciliation, investigation, analytics and audit endpoints |
| Interactive dashboard | Five workspaces covering the complete reconciliation workflow |
| Evaluation | Reproducible benchmarks, matching calibration, ablation studies and safety analysis |

## System Architecture

```mermaid
flowchart TD
    User[Accounts Payable User]

    subgraph Presentation
        UI[Streamlit Dashboard]
        Client[REST API Client]
        UI --> Client
    end

    subgraph Backend
        API[FastAPI REST API]
        Ingest[Ingestion Service]
        Recon[Reconciliation Service]
        Investigate[Investigation Service]

        API --> Ingest
        API --> Recon
        API --> Investigate
    end

    subgraph DocumentUnderstanding[Document Understanding]
        PDF[Native PDF Extraction]
        OCR[OCR Extraction]
        IE[Structured Information Extraction]
        Validate[Pydantic Validation]

        PDF --> IE
        OCR --> IE
        IE --> Validate
    end

    subgraph FinancialEngine[Deterministic Financial Engine]
        Match[PO-Scoped Product Matching]
        Rules[Three-Way Reconciliation]
        Result[Exceptions and Financial Evidence]

        Match --> Rules
        Rules --> Result
    end

    subgraph Investigation[AI Investigation and Review]
        Agent[Bounded Investigation Agent]
        Tools[Scoped Read-Only Tools]
        Provider[Mock or OpenAI Provider]
        Report[Report and Policy Validation]
        Review[Human Review Workflow]

        Agent <--> Provider
        Agent <--> Tools
        Agent --> Report
    end

    subgraph Persistence
        Repo[Database Repositories]
        DB[(SQLite Database)]
        Repo <--> DB
    end

    User --> UI
    Client <--> API

    Ingest --> PDF
    Ingest --> OCR
    Validate --> Ingest
    Ingest <--> Repo

    Recon --> Match
    Result --> Recon
    Recon <--> Repo

    Investigate --> Agent
    Tools --> Repo
    Report --> Investigate
    Investigate --> Review
    Investigate <--> Repo
```

The deterministic reconciliation engine remains the authoritative
source of financial calculations. AI-generated recommendations are
advisory and require human review.

See the [System Architecture](docs/architecture.md) for detailed
component responsibilities and processing flows.

## Three-Way Reconciliation

| Document | Purpose |
|---|---|
| Purchase Order | Authorized products, quantities and prices |
| Goods Receipt | Evidence of products and quantities received |
| Supplier Invoice | Products, quantities and prices billed |

### Supported Exceptions

| Exception | Description |
|---|---|
| `QUANTITY_MISMATCH` | Billed quantities exceed supported quantities |
| `PRICE_MISMATCH` | Billed prices differ from authorized prices |
| `MISSING_RECEIPT` | Required delivery evidence is missing |
| `DUPLICATE_INVOICE` | Duplicate supplier invoice detected |
| `UNMATCHED_PRODUCT` | Product cannot be safely resolved or authorized |

Reconciliation results are classified as `MATCHED`, `EXCEPTION`
or `REVIEW_REQUIRED`.

Financial calculations use integer cents to avoid floating-point
precision errors. Unknown financial impact is preserved rather than
silently represented as zero.

See [Business Rules](docs/business_rules.md) for detailed definitions.

## Product Matching

ReconFlow implements four product matching approaches:

| Strategy | Method |
|---|---|
| Exact | Product identifiers and normalized descriptions |
| Fuzzy | Character and token similarity using RapidFuzz |
| Semantic | Sentence embeddings using all-MiniLM-L6-v2 |
| Hybrid | Combined fuzzy and semantic similarity |

The default runtime strategy is calibrated fuzzy matching, selected
for its balance of accuracy, latency and observed acceptance safety.

Matching candidates are restricted to products authorized by the
associated purchase order. Uncertain mappings are routed for review
or rejected.

Configuration: `config/matching/production.json`

## AI Investigation and Human Review

The investigation agent retrieves supporting financial evidence
through registered, scoped, read-only tools.

Investigation reports undergo schema, evidence, financial consistency
and resolution policy validation before human review.

Users can approve or reject reports through the dashboard, with
decisions recorded in persistent audit history.

Approval does not authorize payments, execute corrective actions
or modify underlying financial transactions.

## Experimental Results

The following results represent the Day 14 evaluation checkpoint.
All datasets contain synthetic financial transactions.

### Document Extraction

| Document quality | Documents | Normalized accuracy | Numeric accuracy |
|---|---:|---:|---:|
| Native PDF | 900 | 100% | 100% |
| High-quality scan | 30 | 93.33% | 100% |
| Medium-quality scan | 30 | 36.67% | 37.29% |
| Low-quality scan | 30 | 10% | 12.29% |

![Extraction accuracy](docs/figures/day14/extraction_accuracy.png)

### Product Matching

Evaluated using 240 calibration cases and 360 held-out test cases
with disjoint target product sets.

| Strategy | Precision | Recall | F1 | Unsafe acceptances |
|---|---:|---:|---:|---:|
| Exact | 100% | 31.25% | 47.62% | 0 |
| Fuzzy | 100% | 78.33% | 87.85% | 0 |
| Semantic | 99.52% | 85.83% | 92.17% | 1 |
| Hybrid | 100% | 78.75% | 88.11% | 0 |

![Matching comparison](docs/figures/day14/matching_comparison.png)

### Financial Reconciliation

- 300 original synthetic scenarios involving 330 invoices.
- 100% scenario accuracy across the original dataset.
- 381 eligible product mappings in the varied-description challenge.

| Strategy | Challenge mapping accuracy | Challenge scenario accuracy |
|---|---:|---:|
| Exact | 29.92% | 45% |
| Fuzzy | 82.94% | 81% |
| Hybrid | 90.03% | 88.33% |

No unsafe product acceptances or false clearances were observed
in the reconciliation experiments.

![Reconciliation challenge](docs/figures/day14/reconciliation_challenge.png)

### AI Investigation Benchmark

Three investigation approaches were evaluated on 30 cases,
including three missing-evidence cases.

| Approach | Completed reports | Completion-adjusted quality | Estimated API cost |
|---|---:|---:|---:|
| Deterministic | 27/27 | 100% | $0 |
| Fixed-context LLM | 24/27 | 85.35% | $0.078344 |
| Tool-calling agent | 21/27 | 74.85% | $0.114329 |

The live LLM experiments used `gpt-4.1-mini`.

The deterministic baseline achieved the strongest reliability.
LLM approaches provided more flexible explanations but introduced
additional latency, cost and validation failures.

Qualitative scores use AI-assisted rubric assessment rather than
independent human evaluation.

![Agent quality](docs/figures/day14/agent_quality.png)

Detailed results:

- [Experimental findings](docs/day14_evaluation_findings.md)
- [Benchmark tables](docs/day14_benchmark_tables.md)
- [Agent evaluation rubric](docs/agent_evaluation_rubric.md)

## Technology Stack

| Layer | Technologies |
|---|---|
| Programming | Python 3.11 |
| Backend | FastAPI, Uvicorn, Pydantic |
| Dashboard | Streamlit, Pandas, Altair, Requests |
| Persistence | SQLite |
| Document processing | PyMuPDF, PaddleOCR, PaddlePaddle, Pillow |
| NLP and matching | RapidFuzz, Sentence Transformers, PyTorch |
| AI investigation | OpenAI API, custom tool-calling framework |
| Evaluation | NumPy, Matplotlib, ReportLab |
| Testing | Pytest, pytest-cov, pytest-xdist, HTTPX, Streamlit AppTest |
| CI | GitHub Actions, pip-audit |

## Testing and Reliability

Day 16 fresh-environment regression checkpoint:

- 2,318 automated tests passed.
- 97.02% combined statement and branch coverage across application
  and dashboard packages.
- Unit, integration, security, concurrency and end-to-end testing.
- Scripted AI providers for reproducible offline integration tests.

Coverage measures code execution, not guaranteed correctness.

Hosted automated tests passed on Day 16. The dependency audit remains failing due to CVE-2026-137940.

## Private Cloud Deployment

ReconFlow was privately deployed on Microsoft Azure using Docker. Cloud smoke tests passed. Access is restricted through an SSH tunnel.

See the [Deployment Guide](docs/DEPLOYMENT.md).

## Security and Financial Integrity

- Integer-based monetary calculations.
- Scoped, read-only investigation tools.
- Bounded agent execution and strict argument validation.
- Document upload validation and duplicate protection.
- Evidence and resolution policy validation.
- Transactional persistence and stale evidence protection.
- Explicit human approval requirements.

See [Security Documentation](docs/SECURITY.md) for known findings
and current safeguards.

## Limitations

- Evaluation is based on synthetic financial transactions.
- Medium- and low-quality scanned documents have limited extraction accuracy.
- Real-world supplier layouts require further validation.
- Similarity scores are not calibrated probabilities.
- Zero observed unsafe acceptances does not guarantee future safety.
- LLM investigations can produce unsupported claims or invalid recommendations.
- Agent evaluation uses a small dataset and single-run experiments.
- Authentication, role-based authorization and production deployment
  remain future work.

ReconFlow is intended for controlled local development and evaluation.
It is not designed for unattended production financial processing.

## Application Screenshots

See the [Demonstration Guide](docs/DEMO.md) for example scenarios and presentation instructions.

The following screenshots show ReconFlow running locally
with synthetic financial documents. Investigation reports
use scripted provider responses, and review decisions are
simulated. No live LLM requests were made for these screenshots.

### Dashboard Overview

![Dashboard overview](docs/screenshots/01-overview.png)

### Three-Way Reconciliation

![Reconciliation result](docs/screenshots/03-reconciliation.png)

### Investigation Report

![Investigation report](docs/screenshots/04-investigation-report.png)

### Additional Workspaces

- [Document ingestion history](docs/screenshots/02-document-ingestion.png)
- [Investigation history](docs/screenshots/04-investigation.png)
- [Human review details](docs/screenshots/05-human-review.png)
- [Human review decision controls](docs/screenshots/05-review-decision.png)
- [REST API documentation](docs/API.md)

## Quick Start

For detailed installation, configuration and evaluation instructions, see the [Setup and Reproducibility Guide](docs/SETUP.md).

### Prerequisites

- Python 3.11.9
- Git
- Internet access for initial dependency and model downloads

The following commands use Windows PowerShell.

### Installation

```powershell
git clone https://github.com/tharunreddy1817/ReconFlow.git
cd ReconFlow

python -m venv .venv
.\.venv\Scripts\Activate.ps1

python -m pip install -r requirements-lock.txt
python -m pip check
```

### Initialize and Populate the Database

```powershell
python -m app.database.connection
python -m scripts.import_data
```

To regenerate synthetic transactions before importing them into a fresh database:

```powershell
python -m scripts.generate_data
```

### Run Reconciliation

```powershell
python -m scripts.run_reconciliation
```

### Start the Backend

```powershell
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

### Start the Dashboard

In a second terminal with the virtual environment activated:

```powershell
python -m streamlit run dashboard/main.py --server.address 127.0.0.1
```

| Interface | URL |
|---|---|
| Dashboard | http://127.0.0.1:8501 |
| Interactive API documentation | http://127.0.0.1:8000/docs |
| Backend health | http://127.0.0.1:8000/health |

### Offline AI Investigation

```powershell
python -m scripts.run_agent_investigation --mode mock
```

Mock CLI execution demonstrates scripted agent behavior without API credits. It does not generate a persisted structured investigation report. This does not configure the dashboard to use a mock provider.

Live investigations require an `OPENAI_API_KEY` configured in a local
`.env` file and available API credits. Never commit provider credentials.

### Run Automated Tests

```powershell
python -m pytest -q
```

Generate coverage at major validation checkpoints:

```powershell
python -m pytest --cov --cov-report=term-missing --cov-report=html -q
```

## Repository Structure

```text
ReconFlow/
├── app/
│   ├── agent/                   # Investigation and validation
│   ├── api/                     # REST endpoints
│   ├── database/                # Persistence and repositories
│   ├── document_processing/     # PDF extraction and OCR
│   ├── evaluation/              # Benchmark implementations
│   ├── information_extraction/  # Structured document extraction
│   ├── matching/                # Product matching strategies
│   ├── reconciliation/          # Deterministic financial rules
│   ├── schemas/                 # Validated data models
│   └── services/                # Application orchestration
├── dashboard/                   # Streamlit interface
├── config/                      # Matching and agent configuration
├── data/                        # Synthetic datasets and local artifacts
├── docs/                        # Technical documentation and figures
├── scripts/                     # Generation and evaluation workflows
├── tests/                       # Automated test suites
├── .github/workflows/           # Continuous integration
├── PROJECT_STATUS.md            # Development history
└── README.md
```

Generated databases, credentials, model caches and intermediate
evaluation artifacts are excluded from version control.

## Technical Documentation

| Document | Description |
|---|---|
| [System Architecture](docs/architecture.md) | Components and processing flows |
| [Business Rules](docs/business_rules.md) | Financial reconciliation rules |
| [Document Fields](docs/document_fields.md) | Financial document schemas |
| [Information Extraction](docs/information_extraction.md) | Document understanding pipeline |
| [Service Layer](docs/service_layer.md) | Application orchestration and persistence |
| [REST API](docs/API.md) | API endpoints and usage |
| [Agent Architecture](docs/AGENT_ARCHITECTURE.md) | Bounded investigation agent |
| [Investigation Workflow](docs/INVESTIGATION_WORKFLOW.md) | Validation and human review |
| [Dashboard Architecture](docs/dashboard_architecture.md) | Presentation layer design |
| [Dashboard Usage](docs/dashboard_usage.md) | Interactive application guide |
| [Security](docs/SECURITY.md) | Safeguards and known findings |
| [Matching Evaluation](docs/evaluation/product_matching_report.md) | Matching methodology and results |
| [Matching Strategy Decision](docs/evaluation/matching_strategy_decision.md) | Engineering trade-offs |
| [Baseline Evaluation](docs/evaluation_baseline.md) | Financial regression baseline |
| [Experimental Findings](docs/day14_evaluation_findings.md) | Benchmark results and limitations |
| [Benchmark Tables](docs/day14_benchmark_tables.md) | Detailed experimental metrics |
| [Agent Evaluation Rubric](docs/agent_evaluation_rubric.md) | Investigation scoring methodology |
| [Project Status](PROJECT_STATUS.md) | Development milestones |
