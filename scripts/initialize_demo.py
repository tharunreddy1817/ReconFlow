
import argparse
from pathlib import Path

from app.agent.models import InvestigationRequest
from app.agent.investigation_models import InvestigationStatus
from app.agent.tools.base import read_only_connection

from app.database.connection import DB_PATH

from app.schemas.reconciliation import (
    ExceptionType,
    ReviewStatus,
)
from app.schemas.reconciliation_persistence import (
    ReconciliationRunStatus,
)
from app.schemas.investigation_persistence import (
    InvestigationReviewRequest,
)

from app.services.reconciliation_service import ReconciliationService
from app.services.investigation_service import InvestigationService

from scripts.import_data import import_data


DEFAULT_DEMO_PATH = DB_PATH.parent / "demo_day16.db"

SCENARIOS = [
    ("INV-00002", ExceptionType.MISSING_RECEIPT, ReviewStatus.PENDING),
    ("INV-00003", ExceptionType.QUANTITY_MISMATCH, ReviewStatus.APPROVED),
    ("INV-00004", ExceptionType.PRICE_MISMATCH, ReviewStatus.REJECTED),
]


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def initialize_demo(db_path: str | Path = DEFAULT_DEMO_PATH) -> Path:

    db_path = Path(db_path).resolve()

    if db_path == DB_PATH.resolve():
        raise ValueError("Cannot use the primary database")

    db_path.parent.mkdir(parents=True, exist_ok=True)

    # Exclusive creation prevents overwriting existing databases.
    with db_path.open("xb"):
        pass

    try:
        import_data(db_path)

        reconciliation = ReconciliationService(db_path=db_path)

        require(
            reconciliation.matching_config.strategy.value == "FUZZY",
            "Demo requires FUZZY matching",
        )

        run = reconciliation.reconcile_all_and_persist()

        require(
            run.status == ReconciliationRunStatus.COMPLETED
            and run.total_invoices == 330
            and run.successful_invoices == 330
            and run.failed_invoices == 0,
            "Demo reconciliation failed",
        )

        investigations = InvestigationService(
            db_path=db_path,
            offline_demo=True,
        )

        for invoice_id, exception_type, review_status in SCENARIOS:

            snapshot = reconciliation.get_latest_result(invoice_id)

            if snapshot is None:
                raise RuntimeError(f"Missing reconciliation: {invoice_id}")

            require(
                any(
                    item.exception_type == exception_type
                    for item in snapshot.result.exceptions
                ),
                f"Unexpected exception: {invoice_id}",
            )

            record = investigations.investigate_invoice(
                InvestigationRequest(
                    invoice_id=invoice_id,
                    question="Investigate the reconciliation exceptions.",
                )
            )

            require(
                record.outcome.status == InvestigationStatus.COMPLETED,
                f"Investigation failed: {invoice_id}",
            )

            require(
                record.reconciliation_result_id == snapshot.result_id,
                f"Investigation evidence mismatch: {invoice_id}",
            )

            if review_status != ReviewStatus.PENDING:

                investigations.review_investigation(
                    record.investigation_id,
                    InvestigationReviewRequest(
                        reviewer_id="demo-reviewer",
                        decision=review_status,
                        comment="Simulated demonstration review.",
                    ),
                )

            persisted = investigations.get_investigation(
                record.investigation_id
            )

            require(
                persisted.review_status == review_status,
                f"Unexpected review status: {invoice_id}",
            )

            require(
                reconciliation.get_latest_result(invoice_id) == snapshot,
                f"Stale investigation: {invoice_id}",
            )

            print(f"{invoice_id}: COMPLETED / {review_status.value}")

        with read_only_connection(db_path) as conn:

            expected_counts = {
                "invoices": 330,
                "reconciliation_runs": 1,
                "reconciliation_results": 330,
                "investigations": 3,
                "investigation_reviews": 2,
            }

            for table, expected in expected_counts.items():

                count = conn.execute(
                    f"SELECT COUNT(*) FROM {table}"
                ).fetchone()[0]

                require(count == expected, f"Unexpected count: {table}")

            require(
                conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok",
                "Database integrity check failed",
            )

            require(
                not conn.execute("PRAGMA foreign_key_check").fetchall(),
                "Foreign key check failed",
            )

    except BaseException:
        db_path.unlink(missing_ok=True)
        raise

    return db_path


def main() -> int:

    parser = argparse.ArgumentParser(
        description="Initialize an isolated offline ReconFlow demo"
    )

    parser.add_argument(
        "--db-path",
        type=Path,
        default=DEFAULT_DEMO_PATH,
    )

    args = parser.parse_args()

    path = initialize_demo(args.db_path)

    print(f"\nDemo database initialized: {path}")
    print("Investigation mode: offline scripted")
    print("Integrity and freshness checks: PASSED")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
