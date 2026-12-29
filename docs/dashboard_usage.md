# ReconFlow Dashboard Usage

## 1. Prerequisites

- Python 3.11
- Installed project dependencies
- Initialized ReconFlow database
- Configured AI provider credentials for live investigations

## 2. Installation

From the project root, create and activate a virtual environment:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-lock.txt
```

Initialize and populate the database using the [Setup and Reproducibility Guide](SETUP.md).

Configure provider credentials using the project's environment configuration. Never commit API keys.

## 3. Start the Backend

```powershell
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

API documentation:

http://127.0.0.1:8000/docs

Health endpoint:

http://127.0.0.1:8000/health

## 4. Start the Dashboard

In a separate terminal with the virtual environment activated:

```powershell
python -m streamlit run dashboard/main.py --server.address 127.0.0.1
```

Open:

http://127.0.0.1:8501

The default backend URL is http://127.0.0.1:8000.

An alternative backend URL can be configured using the RECONFLOW_API_BASE_URL environment variable.

## 5. Document Ingestion

Open the Documents workspace and upload a supported PDF, PNG or JPEG document.

The maximum supported upload size is 20 MiB.

Inspect the ingestion status, extracted entity identifier and ingestion history.

Repeated files and existing entities are handled by the backend's duplicate protection mechanisms.

## 6. Invoice Reconciliation

Open the Reconciliation workspace.

Select an invoice to load its latest reconciliation result or explicitly execute reconciliation.

Inspect reconciliation status, financial impact, exceptions, product matching information and supporting document evidence.

Batch reconciliation supports selected invoices or all invoices and requires explicit confirmation.

## 7. AI Investigation

Under the default provider configuration, submitting an investigation may consume paid API credits. Mock CLI execution does not change the dashboard provider configuration.

Select an eligible invoice with reconciliation exceptions or a review-required status.

Review the current reconciliation context, optionally enter an investigation question and submit the investigation.

Completed reports contain findings, evidence references, recommendations and uncertainties.

Failed investigations are recorded and displayed with public error messages.

## 8. Human Review

Open the Human Review workspace to inspect completed investigations awaiting approval.

Review the report and supporting evidence, provide a reviewer identifier, select approval or rejection and explicitly confirm the submission.

Review history contains persisted decisions and audit information.

Approval does not initiate payment or execute recommendations.

## 9. Failure Recovery

If the backend becomes unavailable, restore the backend and use Refresh connection.

If a mutation request times out, inspect the relevant history or latest persisted state before submitting another request.

For uncertain human review outcomes, the dashboard blocks immediate resubmission and requires explicit recovery acknowledgement when another attempt is eligible.

## 10. Running Tests

```powershell
python -m pytest tests/test_dashboard_e2e.py -q
python -m pytest tests -k dashboard -q
python -m pytest -q
```