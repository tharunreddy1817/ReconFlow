# ReconFlow Dashboard Architecture

## 1. Overview

The ReconFlow dashboard is a Streamlit-based presentation layer for document ingestion, invoice reconciliation, AI-assisted exception investigation and human review.

The dashboard communicates with the FastAPI backend through a reusable HTTP client. Business logic and database access remain within the backend.

## 2. Architectural Layers

```text
Streamlit Dashboard
        |
ReconFlow API Client
        |
FastAPI REST API
        |
Application Services
        |
Domain Engines and Repositories
        |
SQLite Database
```

## 3. Dashboard Modules

| Module | Responsibility |
|---|---|
| main.py | Application initialization and workspace routing |
| config.py | API configuration and application constants |
| api_client.py | HTTP communication and response handling |
| exceptions.py | Dashboard-specific exception hierarchy |
| formatters.py | Currency, timestamp and status formatting |
| navigation.py | Cross-workspace navigation |
| components/ | Reusable presentation components |
| views/ | Individual application workspaces |

## 4. Application Workspaces

- Overview: operational metrics, financial summaries and exception distributions.
- Documents: document upload, ingestion results and ingestion history.
- Reconciliation: single and batch execution, latest results and historical runs.
- Investigations: AI investigation submission, validated reports and investigation history.
- Human Review: pending investigations, approval, rejection and review audit history.

## 5. State Management

Streamlit session state maintains workspace selection, selected records, pagination, filters and temporary operation results.

Persistent application state is retrieved from the backend. Session state is not the authoritative source of financial records or review decisions.

## 6. API Communication

The API client provides centralized HTTP communication, configurable timeouts, response validation and exception translation.

Mutation requests are not automatically retried. Uncertain outcomes require inspection of persisted records before another attempt.

## 7. Financial and Review Safety

Financial calculations and reconciliation decisions remain in the backend.

Human review records approval or rejection of investigation reports. Approval does not automatically execute recommendations, modify financial records, resolve reconciliation exceptions or authorize payments.

Original investigation reports remain immutable. Review decisions and audit records are persisted separately.

## 8. Testing Architecture

Dashboard testing includes unit tests, Streamlit interaction tests and end-to-end integration tests.

Integration tests connect the real dashboard API client to FastAPI using an in-process transport adapter and isolated SQLite databases.

AI investigation integration tests use a scripted provider while retaining the actual investigation, validation, persistence and review logic.

## 9. Current Limitations

- Reviewer identity is self-reported rather than authenticated.
- The dashboard is intended for local MVP usage.
- Live LLM evaluation remains pending.
- Long-running operations use synchronous request-response execution.
- Simulated transport failures do not reproduce every possible concurrent network failure.