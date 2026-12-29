# ReconFlow Setup and Reproducibility

## 1. Environment

The development environment uses Windows PowerShell and Python 3.11.9.

Internet access is required for initial dependency installation
and pretrained model downloads.

## 2. Installation

From PowerShell:

    git clone https://github.com/tharunreddy1817/ReconFlow.git
    cd ReconFlow
    python -m venv .venv
    .\.venv\Scripts\Activate.ps1
    python -m pip install -r requirements-lock.txt
    python -m pip check

Dependency files:

| File | Purpose |
|---|---|
| requirements.txt | Project dependencies |
| requirements-dev.txt | Development, testing and evaluation dependencies |
| requirements-lock.txt | Pinned environment used by CI |

The locked dependency set is recommended for reproducing the
recorded development environment.

## 3. Database Initialization

The repository includes synthetic transaction datasets and
ground-truth reconciliation labels.

Initialize a fresh local database:

    python -m app.database.connection
    python -m scripts.import_data

Expected synthetic dataset:

| Entity | Count |
|---|---:|
| Suppliers | 20 |
| Products | 100 |
| Purchase orders | 300 |
| Goods receipts | 270 |
| Invoices | 330 |

To regenerate synthetic transactions, run the following before
importing data into a fresh database:

    python -m scripts.generate_data

Do not delete an existing database without backing up its
reconciliation, ingestion and investigation history.

## 4. Reconciliation

Run the synthetic dataset:

    python -m scripts.run_reconciliation

Run the reconciliation evaluation:

    python -m scripts.evaluate_reconciliation

The production matching configuration uses exact-first fuzzy
matching with calibrated thresholds.

## 5. Document Processing

Generate native PDF documents:

    python -m scripts.generate_documents

Generate scanned documents:

    python -m scripts.generate_scanned_documents

Process an example document:

    python -m scripts.process_document data/documents/native/INV-00001.pdf

PaddleOCR may download pretrained models during initial execution.
Semantic and hybrid matching may also require downloading the
all-MiniLM-L6-v2 embedding model.

Initial model loading and downloading may increase execution time.
Model caches are not bundled with the repository.

## 6. Backend and Dashboard

Terminal 1, with the virtual environment activated:

    python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

Terminal 2, with the virtual environment activated:

    python -m streamlit run dashboard/main.py --server.address 127.0.0.1

| Interface | URL |
|---|---|
| Dashboard | http://127.0.0.1:8501 |
| Swagger UI | http://127.0.0.1:8000/docs |
| Health endpoint | http://127.0.0.1:8000/health |

To configure an alternative backend URL in the dashboard terminal:

    $env:RECONFLOW_API_BASE_URL = "http://127.0.0.1:8000"

Keep both services bound to localhost for development.

## 7. Offline and Live AI Investigations

### Scripted Offline Execution

This CLI demonstrates scripted agent execution. It does not generate a persisted structured investigation report.

    python -m scripts.run_agent_investigation --mode mock

Mock execution uses scripted model responses and does not consume
paid API credits.

It demonstrates agent orchestration rather than independent
language model reasoning.

### Optional Live Execution

Create a local environment file if one does not already exist:

    Copy-Item .env.example .env

Configure OPENAI_API_KEY privately in that file.

Never commit or share provider credentials.

Run a live investigation only when API usage is authorized:

    python -m scripts.run_agent_investigation --mode live

The default agent configuration uses gpt-4.1-mini.

The dashboard's investigation action should be treated as a live
provider operation under the default configuration.

Mock CLI execution does not automatically configure the dashboard
or backend to use a mock provider.

Execution limits are not strict billing guarantees.

## 8. Evaluation Reproduction

### Document Extraction

    python -m scripts.evaluate_extraction

### Product Matching

    python -m scripts.generate_matching_dataset
    python -m scripts.evaluate_matching --split calibration --matcher all
    python -m scripts.calibrate_matching
    python -m scripts.evaluate_matching --split test --matcher all

### Financial Reconciliation

    python -m scripts.evaluate_reconciliation

### Existing Experimental Results

- [Benchmark tables](day14_benchmark_tables.md)
- [Experimental findings](day14_evaluation_findings.md)
- [Product matching evaluation](evaluation/product_matching_report.md)
- [Production strategy decision](evaluation/matching_strategy_decision.md)

The documented Day 14 results include live API experiments.
Reproducing those experiments requires separate API access,
budget approval and the original evaluation configuration.

Raw intermediate evaluation artifacts are not all tracked in Git.

## 9. Automated Testing

Run the regression suite:

    python -m pytest -q

Rerun previously failed tests:

    python -m pytest --lf -q

Generate coverage at major validation checkpoints:

    python -m pytest --cov --cov-report=term-missing --cov-report=html -q

Identify slow tests:

    python -m pytest --durations=15 -q

Use targeted tests during development. Benchmark parallel worker
counts before enabling parallel execution because OCR and embedding
models can increase memory consumption.

Automated tests use synthetic data and scripted providers.

## 10. Troubleshooting

| Problem | Recommended check |
|---|---|
| Missing dependencies | Activate the virtual environment and run pip check |
| Empty database | Initialize and import the synthetic dataset |
| Dashboard cannot connect | Verify the backend health endpoint |
| Slow first extraction | Check pretrained model downloads |
| Missing provider credentials | Use mock CLI execution or configure credentials privately |
| API credit exhaustion | Stop live requests and verify the provider account balance |
| Dependency audit failure | Review SECURITY.md and upstream advisories |

## 11. Reproducibility Limitations

- Benchmark latency depends on hardware and model caching.
- Live LLM responses may vary across repeated executions.
- Model availability and API pricing may change.
- The documented environment is Windows with Python 3.11.9.
- Clean-environment installation and cross-platform compatibility
  require separate validation.
- ReconFlow is a local portfolio application, not a production
  payment processing service.

See [Security Considerations](SECURITY.md).
