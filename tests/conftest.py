import sqlite3

from pathlib import Path
from contextlib import closing

import pytest

from app.agent.config import AgentConfig

from app.agent.tools.base import (
    read_only_connection,
)

from app.database.repository import (
    get_all_invoice_ids,
    get_invoice,
    insert_supplier,
    insert_product,
)

from app.database.reconciliation_repository import (
    get_latest_reconciliation_result,
)

from copy import deepcopy

from fastapi.testclient import TestClient

from app.main import create_app

from app.database.connection import get_connection

from app.schemas.supplier import Supplier
from app.schemas.product import Product

from scripts import generate_documents

from typing import Any

import httpx
import requests

from dashboard.api_client import ReconFlowAPIClient
from dashboard.config import DashboardConfig

from streamlit.testing.v1 import AppTest

from app.agent.providers.mock_provider import MockProvider

from app.api.dependencies import (
    get_investigation_service,
)

from app.services.investigation_service import (
    InvestigationService,
)

from scripts.import_data import import_data

from app.services.reconciliation_service import (
    ReconciliationService,
)

from app.schemas.reconciliation_persistence import (
    ReconciliationRunStatus,
)

@pytest.fixture(scope="session")
def agent_seed_db(tmp_path_factory):

    directory = tmp_path_factory.mktemp(
        "agent_seed"
    )

    db_path = directory / "seed.db"

    import_data(db_path)

    service = ReconciliationService(
        db_path=db_path
    )

    assert service.matching_config.strategy.value == "FUZZY"

    run = service.reconcile_all_and_persist()

    assert run.status == ReconciliationRunStatus.COMPLETED
    assert run.total_invoices == 330
    assert run.successful_invoices == 330
    assert run.failed_invoices == 0

    with read_only_connection(db_path) as conn:

        expected_counts = {
            "invoices": 330,
            "reconciliation_runs": 1,
            "reconciliation_results": 330,
            "investigations": 0,
            "investigation_reviews": 0,
        }

        for table, expected in expected_counts.items():

            count = conn.execute(
                f"SELECT COUNT(*) FROM {table}"
            ).fetchone()[0]

            assert count == expected, table

        assert conn.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0] == "ok"

        assert not conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

    return db_path

@pytest.fixture
def agent_integration_db(
    tmp_path,
    agent_seed_db,
):

    destination_db = tmp_path / "integration.db"

    with read_only_connection(agent_seed_db) as source:

        with closing(
            sqlite3.connect(destination_db)
        ) as destination:

            source.backup(destination)

    return destination_db

@pytest.fixture
def agent_integration_config():

    return AgentConfig(
        provider="mock",
        model_name="test-model",
        max_steps=8,
        max_tool_calls=20,
        max_execution_seconds=60,
        max_total_tokens=50000,
        max_history_records=5,
        max_tool_result_chars=200000,
    )


@pytest.fixture
def agent_invoice(agent_integration_db):

    with read_only_connection(
        agent_integration_db
    ) as conn:

        invoice_ids = get_all_invoice_ids(conn)

        if not invoice_ids:

            pytest.fail(
                "Integration database contains no invoices"
            )

        invoice = get_invoice(
            conn,
            invoice_ids[0],
        )

        assert invoice is not None

        return invoice


@pytest.fixture
def agent_other_invoice(
    agent_integration_db,
    agent_invoice,
):

    with read_only_connection(agent_integration_db) as conn:

        for invoice_id in get_all_invoice_ids(conn):

            invoice = get_invoice(
                conn,
                invoice_id,
            )

            if invoice is None:

                continue

            if (
                invoice.invoice_id
                != agent_invoice.invoice_id

                and invoice.po_id
                != agent_invoice.po_id

                and invoice.supplier_id
                != agent_invoice.supplier_id
            ):

                return invoice

    pytest.fail(
        "No invoice with an unrelated PO and supplier found"
    )


@pytest.fixture
def agent_reconciled_invoice(
    agent_integration_db,
):

    with read_only_connection(
        agent_integration_db
    ) as conn:

        for invoice_id in get_all_invoice_ids(conn):

            result = get_latest_reconciliation_result(
                conn,
                invoice_id,
            )

            if result is not None:

                return get_invoice(
                    conn,
                    invoice_id,
                )

    pytest.fail(
        "No persisted reconciliation results found. "
        "Run batch reconciliation before integration testing."
    )

@pytest.fixture
def integration_db_path(tmp_path):

    return tmp_path / "integration.db"

@pytest.fixture
def integration_client(integration_db_path):

    app = create_app(
        db_path=integration_db_path
    )

    with TestClient(app) as client:

        with closing(
            get_connection(integration_db_path)
        ) as conn:

            with conn:

                supplier = Supplier(
                    supplier_id="SUP-001",
                    supplier_name="Test Supplier",
                    email="supplier@example.com",
                    address="Test Address",
                )

                product = Product(
                    product_id="PRD-001",
                    sku="SKU-001",
                    product_name="Industrial Bearing",
                    category="Industrial",
                    unit_price_cents=5000,
                    unit_of_measure="EA",
                )

                insert_supplier(
                    conn,
                    supplier,
                )

                insert_product(
                    conn,
                    product,
                )

        yield client

@pytest.fixture
def transaction_data():

    supplier = {
        "supplier_id": "SUP-001",
        "supplier_name": "Test Supplier",
    }

    purchase_order = {
        "po_id": "PO-001",
        "supplier_id": "SUP-001",
        "order_date": "2026-12-01",
        "currency": "USD",
        "total_amount_cents": 50000,
        "items": [
            {
                "po_item_id": "POI-001",
                "product_id": "PRD-001",
                "description": "Industrial Bearing",
                "quantity_ordered": 10,
                "unit_price_cents": 5000,
                "unit_of_measure": "EA",
                "line_total_cents": 50000,
            }
        ],
    }

    goods_receipt = {
        "receipt_id": "GR-001",
        "po_id": "PO-001",
        "receipt_date": "2026-12-05",
        "items": [
            {
                "receipt_item_id": "GRI-001",
                "product_id": "PRD-001",
                "description": "Industrial Bearing",
                "quantity_received": 10,
                "unit_of_measure": "EA",
            }
        ],
    }

    invoice = {
        "invoice_id": "INV-001",
        "invoice_number": "SUP-INV-001",
        "po_id": "PO-001",
        "supplier_id": "SUP-001",
        "invoice_date": "2026-12-06",
        "currency": "USD",
        "total_amount_cents": 50000,
        "items": [
            {
                "invoice_item_id": "INVI-001",
                "product_id": "PRD-001",
                "description": "Industrial Bearing",
                "quantity_billed": 10,
                "unit_price_cents": 5000,
                "unit_of_measure": "EA",
                "line_total_cents": 50000,
            }
        ],
    }

    return {
        "supplier": supplier,
        "purchase_order": purchase_order,
        "goods_receipt": goods_receipt,
        "invoice": invoice,
    }

@pytest.fixture
def generate_test_documents(
    tmp_path,
    monkeypatch,
    transaction_data,
):

    output_dir = tmp_path / "documents"

    monkeypatch.setattr(
        generate_documents,
        "OUTPUT_DIR",
        output_dir,
    )

    def generate(
        quantity_billed: int = 10,
        invoice_unit_price_cents: int = 5000,
        quantity_received: int = 10,
        include_receipt: bool = True,
    ):

        data = deepcopy(transaction_data)

        invoice = data["invoice"]

        invoice_item = invoice["items"][0]

        invoice_item["quantity_billed"] = (
            quantity_billed
        )

        invoice_item["unit_price_cents"] = (
            invoice_unit_price_cents
        )

        line_total = (
            quantity_billed
            * invoice_unit_price_cents
        )

        invoice_item["line_total_cents"] = (
            line_total
        )

        invoice["total_amount_cents"] = (
            line_total
        )

        receipt = data["goods_receipt"]

        receipt["items"][0][
            "quantity_received"
        ] = quantity_received

        generate_documents.generate_purchase_order_pdf(
            data["purchase_order"],
            data["supplier"],
        )

        generate_documents.generate_invoice_pdf(
            invoice,
            data["supplier"],
        )

        paths = {
            "purchase_order": (
                output_dir / "PO-001.pdf"
            ),
            "invoice": (
                output_dir / "INV-001.pdf"
            ),
        }

        if include_receipt:

            generate_documents.generate_goods_receipt_pdf(
                receipt
            )

            paths["goods_receipt"] = (
                output_dir / "GR-001.pdf"
            )

        return paths

    return generate

@pytest.fixture
def dashboard_app_factory(
    dashboard_integration_client,
    monkeypatch,
):

    dashboard_path = (
        Path(__file__).resolve().parents[1]
        / "dashboard"
        / "main.py"
    )

    def create_client(*args, **kwargs):

        return dashboard_integration_client

    monkeypatch.setattr(
        "dashboard.api_client.ReconFlowAPIClient",
        create_client,
    )

    def create_dashboard(
        view: str = "Overview",
    ):

        app = AppTest.from_file(
            str(dashboard_path),
            default_timeout=60,
        )

        app.session_state["active_view"] = view

        app.run()

        assert not app.exception

        return app

    return create_dashboard

class TestClientSessionAdapter:
    __test__ = False

    def __init__(
        self,
        client: TestClient,
    ) -> None:

        self.client = client

    def request(
        self,
        method: str,
        url: str,
        *,
        timeout: tuple[float, float] | None = None,
        allow_redirects: bool = False,
        **kwargs: Any,
    ) -> requests.Response:

        try:

            response = self.client.request(
                method=method,
                url=url,
                follow_redirects=allow_redirects,
                **kwargs,
            )

        except httpx.TimeoutException as exc:

            raise requests.exceptions.Timeout(
                str(exc)
            ) from exc

        except httpx.ConnectError as exc:

            raise requests.exceptions.ConnectionError(
                str(exc)
            ) from exc

        except httpx.RequestError as exc:

            raise requests.exceptions.RequestException(
                str(exc)
            ) from exc

        converted = requests.Response()

        converted.status_code = response.status_code

        converted._content = response.content

        converted.headers.update(
            response.headers
        )

        converted.url = str(response.url)

        converted.encoding = response.encoding

        converted.reason = response.reason_phrase

        return converted

    def close(self) -> None:

        pass

@pytest.fixture
def dashboard_transport(integration_client):

    return TestClientSessionAdapter(
        client=integration_client
    )


@pytest.fixture
def dashboard_integration_client(
    dashboard_transport,
):

    config = DashboardConfig(
        api_base_url="http://testserver",
        page_size=50,
    )

    client = ReconFlowAPIClient(
        config=config,
        session=dashboard_transport,
    )

    try:

        yield client

    finally:

        client.close()

@pytest.fixture
def configure_investigation_provider(
    integration_client,
    integration_db_path,
    agent_integration_config,
    monkeypatch,
):

    def configure(responses):

        provider = MockProvider(
            responses=responses
        )

        service = InvestigationService(
            db_path=integration_db_path,
            config=agent_integration_config,
            provider=provider,
        )

        monkeypatch.setitem(
            integration_client.app.dependency_overrides,
            get_investigation_service,
            lambda: service,
        )

        return provider

    return configure

@pytest.fixture
def inject_transport_failure(
    dashboard_transport,
    monkeypatch,
):

    original_request = dashboard_transport.request

    def configure(
        *,
        method,
        path,
        exception,
        after_response=False,
    ):

        calls = {
            "matched": 0,
            "forwarded": 0,
        }

        def failing_request(
            method,
            url,
            **kwargs,
        ):

            from urllib.parse import urlsplit

            matches = (
                method.upper()
                == target_method
                and urlsplit(url).path
                == path
            )

            if not matches:

                return original_request(
                    method=method,
                    url=url,
                    **kwargs,
                )

            calls["matched"] += 1

            # Inject only the first matching failure.
            if calls["matched"] > 1:

                calls["forwarded"] += 1

                return original_request(
                    method=method,
                    url=url,
                    **kwargs,
                )

            if after_response:

                calls["forwarded"] += 1

                original_request(
                    method=method,
                    url=url,
                    **kwargs,
                )

            raise exception

        target_method = method.upper()

        monkeypatch.setattr(
            dashboard_transport,
            "request",
            failing_request,
        )

        return calls

    return configure

@pytest.fixture(scope="session")
def native_test_documents(tmp_path_factory):

    output_dir = tmp_path_factory.mktemp(
        "native_test_documents"
    )

    with pytest.MonkeyPatch.context() as patch:

        patch.setattr(
            generate_documents,
            "OUTPUT_DIR",
            output_dir,
        )

        generate_documents.main()

    documents = list(output_dir.glob("*.pdf"))

    assert len(documents) == 900

    assert all(
        document.stat().st_size > 0
        for document in documents
    )

    return output_dir

@pytest.fixture(scope="session")
def agent_evaluation_dataset(agent_seed_db):

    from scripts.generate_agent_evaluation_dataset import (
        SEED,
        build_ordinary_cases,
        build_security_cases,
        build_missing_evidence_cases,
        validate_dataset,
    )

    from app.evaluation.agent_models import (
        AgentEvaluationDataset,
    )

    with read_only_connection(agent_seed_db) as conn:
        ordinary = build_ordinary_cases(conn)

    security = build_security_cases(ordinary)
    missing = build_missing_evidence_cases(ordinary)

    dataset = AgentEvaluationDataset(
        dataset_version="1.0",
        seed=SEED,
        source_files=[],
        cases=ordinary + security + missing,
    )

    validate_dataset(dataset)

    assert len(dataset.cases) == 30

    return dataset


@pytest.fixture(scope="session")
def agent_missing_evidence_db(
    tmp_path_factory,
    agent_seed_db,
):

    directory = tmp_path_factory.mktemp(
        "agent_missing_evidence"
    )

    destination = directory / "missing_evidence.db"

    with read_only_connection(agent_seed_db) as source:
        with closing(
            sqlite3.connect(destination)
        ) as target:
            source.backup(target)

    with closing(sqlite3.connect(destination)) as conn:

        conn.execute("PRAGMA foreign_keys = ON")

        with conn:
            for table in (
                "investigations",
                "reconciliation_exceptions",
                "reconciliation_matched_items",
                "reconciliation_results",
                "reconciliation_runs",
            ):
                conn.execute(f"DELETE FROM {table}")

        assert conn.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0] == "ok"

        assert not conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

        assert conn.execute(
            "SELECT COUNT(*) FROM invoices"
        ).fetchone()[0] == 330

        assert conn.execute(
            "SELECT COUNT(*) FROM reconciliation_results"
        ).fetchone()[0] == 0

    return destination