# ReconFlow Demonstration Guide

## 1. Purpose

This guide demonstrates the invoice reconciliation,
exception investigation and human review workflows.

The demonstration uses synthetic financial documents,
persisted scripted investigation reports and simulated
review decisions. It does not require live LLM requests.

## 2. Prerequisites

- Python 3.11.9 and installed project dependencies.
- Initialized demonstration database.
- FastAPI backend and Streamlit dashboard.
- Completed reconciliation and investigation records.

See [Setup Guide](SETUP.md) for installation instructions.

## 3. Demonstration Database

Use the isolated local database:

`data/demo_day15.db`

Do not modify the primary application database during
the demonstration.

The demonstration database is excluded from version control.
Portable demonstration initialization remains a Day 16 task.

### Demonstration Scenarios

| Invoice | Exception | Investigation | Review |
| --- | --- | --- | --- |
| INV-00002 | Missing receipt | Completed | Pending |
| INV-00003 | Quantity mismatch | Completed | Approved |
| INV-00004 | Price mismatch | Completed | Rejected |

Use INV-00002 as the primary investigation example.

Use INV-00003 for reconciliation only until its
investigation freshness has been verified.

## 4. Start the Application

Activate the virtual environment from the project root.

```powershell
.\.venv\Scripts\Activate.ps1
```

Start the backend using the demonstration database.

```powershell
python -c "import uvicorn; from app.main import create_app; uvicorn.run(create_app(db_path='data/demo_day15.db'), host='127.0.0.1', port=8000)"
```

In a separate terminal, activate the environment and
start the dashboard.

```powershell
$env:RECONFLOW_API_BASE_URL = "http://127.0.0.1:8000"
python -m streamlit run dashboard/main.py --server.address 127.0.0.1
```

Application interfaces:

- Dashboard: http://127.0.0.1:8501
- Swagger UI: http://127.0.0.1:8000/docs
- Health endpoint: http://127.0.0.1:8000/health

The backend may still use the configured live provider
for new investigations. Do not initiate new investigations.

## 5. Demonstration Workflow

### 5.1 Dashboard Overview

Show the aggregate reconciliation results:

- Total invoices: 330
- Matched invoices: 120
- Exception invoices: 180
- Review required: 30
- Detected exceptions: 210
- Total synthetic invoice value: $4,982,985.47
- Known disputed amount: $1,121,867.41
- Invoices with unknown financial impact: 30

Disputed amounts represent synthetic financial exposure,
not realized savings.

![Dashboard overview](screenshots/01-overview.png)

### 5.2 Document Ingestion

Navigate to Documents and select Ingestion history.

Explain document extraction, schema validation,
file hashing, duplicate file detection and
existing-entity protection.

![Ingestion history](screenshots/02-document-ingestion.png)

### 5.3 Three-Way Reconciliation

Navigate to Reconciliation and select INV-00003.

Load the latest persisted result.

- Invoice total: $5,639.79
- Supported quantity: 32
- Billed quantity: 33
- Unsupported quantity: 1
- Disputed amount: $142.87

Explain how deterministic business rules calculate
financial discrepancies independently of the LLM.

![Reconciliation result](screenshots/03-reconciliation.png)

### 5.4 Exception Investigation

Navigate to Investigations and select Investigation history.

Open the completed investigation for INV-00002.

- Exception: Missing receipt
- Invoice total: $26,540.73
- Disputed amount: $26,540.73

Show the report, supporting evidence, recommendations
and uncertainties.

Explain scoped tool access, execution limits,
structured report validation and resolution policies.

Missing receipt evidence does not prove that physical
delivery never occurred.

![Investigation report](screenshots/04-investigation-report.png)

### 5.5 Human Review

Navigate to Human Review and select the pending investigation
for INV-00002.

Show the report and review decision controls.

Explain that review decisions are persisted and that
approval does not authorize payments.

Do not submit a decision during rehearsal.

![Review controls](screenshots/05-review-decision.png)

### 5.6 Architecture and Evaluation

Show the architecture diagrams, API documentation
and experimental results.

- [System architecture](architecture.md)
- [Agent architecture](AGENT_ARCHITECTURE.md)
- [Investigation workflow](INVESTIGATION_WORKFLOW.md)
- [REST API](API.md)
- [Benchmark tables](day14_benchmark_tables.md)
- [Experimental findings](day14_evaluation_findings.md)
- [Security limitations](SECURITY.md)

## 6. Thirty-Second Elevator Pitch

I built ReconFlow, an AI-powered invoice reconciliation
system that automates three-way matching between purchase
orders, goods receipts and supplier invoices.

It extracts information from PDFs and scanned documents,
intelligently matches products, and detects financial
discrepancies using deterministic business rules.

A tool-calling AI agent investigates exceptions, provides
evidence-based recommendations and routes them for human review.

I evaluated multiple matching strategies and agent
architectures, and the project passed over 2,300 automated
tests at its Day 14 checkpoint.

## 7. Ninety-Second Portfolio Demonstration

ReconFlow addresses a common accounts payable problem:
manually verifying whether suppliers have billed the
correct products, quantities and prices.

The system processes native PDFs and scanned documents,
extracts structured information and stores validated
records in SQLite.

The dashboard displays 330 reconciled synthetic invoices,
including 180 exception invoices and 30 requiring review.

For one invoice, the supplier billed 33 units, but only
32 were supported. The reconciliation engine calculates
a disputed amount of $142.87.

ReconFlow also includes a bounded AI investigation agent.
In the missing-receipt scenario, the investigation
identifies unavailable delivery evidence and recommends
obtaining the goods receipt before confirming delivery.

Financial calculations remain deterministic, while
investigation reports are validated against evidence
and resolution policies. A human reviewer can approve
or reject recommendations without authorizing payments.

The system uses Python, FastAPI, Streamlit, SQLite,
PaddleOCR and NLP-based product matching.

The project includes comparative benchmarks and over
2,300 passing automated tests at the Day 14 checkpoint.

This demonstration uses synthetic data and scripted
investigation responses rather than live LLM requests.

## 8. Technical Demonstration

Target duration: approximately four minutes and twenty seconds.

| Time | Screen | Discussion |
| --- | --- | --- |
| 0:00-0:20 | README | Industry problem and project objective |
| 0:20-0:45 | Overview | Reconciliation metrics and financial exposure |
| 0:45-1:10 | Documents | Extraction, validation and idempotency |
| 1:10-1:50 | Reconciliation | Three-way matching and financial calculations |
| 1:50-2:50 | Investigations | Tool calling, evidence and report validation |
| 2:50-3:20 | Human Review | Review decisions and auditability |
| 3:20-4:00 | Architecture and API | System design, benchmarks and testing |
| 4:00-4:20 | README | Limitations and conclusion |

### Technical Talking Points

- Purchase-order-scoped product matching.
- Exact, fuzzy, semantic and hybrid matching evaluation.
- Safety, accuracy and latency trade-offs.
- Integer-based deterministic financial calculations.
- Bounded, read-only investigation tools.
- Structured report and resolution policy validation.
- Human review and investigation freshness checks.
- Layered architecture with 21 REST API operations.
- Day 14 checkpoint: 2,301 passing tests and reported
  97.18% combined statement and branch coverage.
- Deterministic investigation baseline outperformed
  the LLM approaches on the current synthetic benchmark.

## 9. Recording Recommendations

| Setting | Recommendation |
| --- | --- |
| Resolution | 1920 x 1080 |
| Frame rate | 30 FPS |
| Recording software | OBS Studio |
| Browser zoom | 90-100% |
| Portfolio video | Approximately 90 seconds |
| Technical video | Approximately 4 minutes 20 seconds |
| Planned API expenditure | $0.00 |

## 10. Pre-Recording Checklist

- [ ] Verify demonstration database integrity.
- [ ] Verify investigation freshness.
- [ ] Confirm backend and dashboard connectivity.
- [ ] Confirm the pending investigation is available.
- [ ] Prevent unintended live provider requests.
- [ ] Verify screenshots and documentation links.
- [ ] Remove sensitive information from the recording.
- [ ] Disclose synthetic data and scripted responses.
- [ ] Rehearse the demonstration workflow.
- [ ] Record the final demonstration.

## 11. Limitations

ReconFlow is a locally running MVP, not a production
financial system.

The demonstration does not establish real-world accuracy,
financial savings or production readiness.

The evaluation primarily uses synthetic datasets.
Real-world document validation, improved OCR robustness,
authentication and deployment safeguards remain future work.

The demonstration shows persisted investigation reports,
not live LLM execution.

Historical test and coverage results will be reverified
during the final project checkpoint.
