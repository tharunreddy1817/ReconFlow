import sqlite3

from uuid import uuid4

from app.agent.models import AgentExecution

from app.agent.investigation_models import (
    InvestigationOutcome,
    InvestigationStatus,
)

from app.agent.report_models import InvestigationReport

from app.agent.report_validator import (
    InvestigationReportValidator,
)

from app.database.reconciliation_repository import (
    get_latest_reconciliation_result,
)

from app.schemas.investigation_persistence import (
    StoredInvestigation,
    InvestigationReview,
    InvestigationReviewRequest,
)

from app.schemas.reconciliation import ReviewStatus


class InvestigationRepositoryError(ValueError):
    pass


class InvestigationNotFoundError(
    InvestigationRepositoryError
):
    pass


class InvestigationReviewConflictError(
    InvestigationRepositoryError
):
    pass


class StaleInvestigationError(
    InvestigationRepositoryError
):
    pass


def _validate_pagination(
    limit: int,
    offset: int,
) -> None:

    if not 1 <= limit <= 500:

        raise ValueError(
            "limit must be between 1 and 500"
        )

    if offset < 0:

        raise ValueError(
            "offset must be non-negative"
        )


def _row_to_investigation(
    row: sqlite3.Row,
) -> StoredInvestigation:

    report = (
        InvestigationReport.model_validate_json(
            row["report_json"]
        )
        if row["report_json"] is not None
        else None
    )

    execution = (
        AgentExecution.model_validate_json(
            row["execution_json"]
        )
        if row["execution_json"] is not None
        else None
    )

    outcome = InvestigationOutcome(
        invoice_id=row["invoice_id"],
        status=InvestigationStatus(row["status"]),
        report=report,
        execution=execution,
        error_message=row["error_message"],
    )

    return StoredInvestigation(
        investigation_id=row["investigation_id"],

        reconciliation_result_id=(
            row["reconciliation_result_id"]
        ),

        question=row["question"],

        outcome=outcome,

        review_status=(
            ReviewStatus(row["review_status"])
            if row["review_status"] is not None
            else None
        ),

        created_at=row["created_at"],

        completed_at=row["completed_at"],
    )


def insert_investigation(
    conn: sqlite3.Connection,
    record: StoredInvestigation,
) -> None:

    record = StoredInvestigation.model_validate_json(
        record.model_dump_json()
    )

    outcome = record.outcome

    if (
        outcome.status
        == InvestigationStatus.COMPLETED
    ):

        if record.review_status != ReviewStatus.PENDING:

            raise InvestigationRepositoryError(
                "New completed investigations "
                "must have pending review status"
            )

        latest = get_latest_reconciliation_result(
            conn,
            outcome.invoice_id,
        )

        if (
            latest is None
            or latest.result_id
            != record.reconciliation_result_id
        ):

            raise StaleInvestigationError(
                "Investigation reconciliation "
                "result is no longer current"
            )

        if (
            outcome.execution is None
            or outcome.report is None
        ):

            raise InvestigationRepositoryError(
                "Completed investigations must include "
                "a report and execution"
            )

        tool_results = [
            result
            for step in outcome.execution.steps
            for result in step.tool_results
        ]

        validated_report = (
            InvestigationReportValidator(
                stored_result=latest,
                tool_results=tool_results,
            ).validate(outcome.report.draft)
        )

        if validated_report != outcome.report:

            raise InvestigationRepositoryError(
                "Stored report does not match "
                "validated investigation report"
            )

    conn.execute(
        """
        INSERT INTO investigations (
            investigation_id,
            invoice_id,
            reconciliation_result_id,
            question,
            status,
            report_json,
            execution_json,
            review_status,
            error_message,
            created_at,
            completed_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            record.investigation_id,

            outcome.invoice_id,

            record.reconciliation_result_id,

            record.question,

            outcome.status.value,

            (
                outcome.report.model_dump_json()
                if outcome.report is not None
                else None
            ),

            (
                outcome.execution.model_dump_json()
                if outcome.execution is not None
                else None
            ),

            (
                record.review_status.value
                if record.review_status is not None
                else None
            ),

            outcome.error_message,

            record.created_at.isoformat(),

            record.completed_at.isoformat(),
        ),
    )


def get_investigation(
    conn: sqlite3.Connection,
    investigation_id: str,
) -> StoredInvestigation | None:

    row = conn.execute(
        """
        SELECT *
        FROM investigations
        WHERE investigation_id = ?
        """,
        (investigation_id,),
    ).fetchone()

    if row is None:

        return None

    return _row_to_investigation(row)


def get_invoice_investigation_history(
    conn: sqlite3.Connection,
    invoice_id: str,
    limit: int = 50,
    offset: int = 0,
) -> list[StoredInvestigation]:

    _validate_pagination(limit, offset)

    rows = conn.execute(
        """
        SELECT *
        FROM investigations
        WHERE invoice_id = ?
        ORDER BY created_at DESC, rowid DESC
        LIMIT ? OFFSET ?
        """,
        (invoice_id, limit, offset),
    ).fetchall()

    return [
        _row_to_investigation(row)
        for row in rows
    ]


def list_investigations(
    conn: sqlite3.Connection,
    status: InvestigationStatus | None = None,
    review_status: ReviewStatus | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[StoredInvestigation]:

    _validate_pagination(limit, offset)

    conditions = []

    parameters = []

    if status is not None:

        conditions.append("status = ?")

        parameters.append(status.value)

    if review_status is not None:

        conditions.append("review_status = ?")

        parameters.append(review_status.value)

    query = "SELECT * FROM investigations"

    if conditions:

        query += " WHERE " + " AND ".join(conditions)

    query += (
        " ORDER BY created_at DESC, rowid DESC"
        " LIMIT ? OFFSET ?"
    )

    parameters.extend([limit, offset])

    rows = conn.execute(
        query,
        parameters,
    ).fetchall()

    return [
        _row_to_investigation(row)
        for row in rows
    ]


def count_invoice_investigations(
    conn: sqlite3.Connection,
    invoice_id: str,
) -> int:

    return conn.execute(
        """
        SELECT COUNT(*)
        FROM investigations
        WHERE invoice_id = ?
        """,
        (invoice_id,),
    ).fetchone()[0]

def review_investigation(
    conn: sqlite3.Connection,
    investigation_id: str,
    request: InvestigationReviewRequest,
) -> InvestigationReview:

    request = InvestigationReviewRequest.model_validate(
        request.model_dump()
    )

    if not conn.in_transaction:

        raise InvestigationRepositoryError(
            "Review requires an active write transaction"
        )

    savepoint = "review_" + uuid4().hex

    conn.execute(f"SAVEPOINT {savepoint}")

    try:

        record = get_investigation(
            conn,
            investigation_id,
        )

        if record is None:

            raise InvestigationNotFoundError(
                "Investigation not found"
            )

        if (
            record.outcome.status
            != InvestigationStatus.COMPLETED
        ):

            raise InvestigationReviewConflictError(
                "Only completed investigations "
                "can be reviewed"
            )

        if record.review_status != ReviewStatus.PENDING:

            raise InvestigationReviewConflictError(
                "Investigation has already been reviewed"
            )

        if request.decision == ReviewStatus.APPROVED:

            if (
                record.outcome.report is None
                or record.outcome.execution is None
            ):

                raise StaleInvestigationError(
                    "Completed investigation is missing its report or execution"
                )

            latest = get_latest_reconciliation_result(
                conn,
                record.outcome.invoice_id,
            )

            if (
                latest is None
                or latest.result_id
                != record.reconciliation_result_id
            ):

                raise StaleInvestigationError(
                    "Cannot approve a stale investigation"
                )

            tool_results = [
                result
                for step in record.outcome.execution.steps
                for result in step.tool_results
            ]

            validated_report = (
                InvestigationReportValidator(
                    stored_result=latest,
                    tool_results=tool_results,
                ).validate(record.outcome.report.draft)
            )

            if validated_report != record.outcome.report:

                raise StaleInvestigationError(
                    "Investigation evidence has changed"
                )

        review = InvestigationReview(
            investigation_id=investigation_id,

            reviewer_id=request.reviewer_id,

            decision=request.decision,

            comment=request.comment,
        )

        cursor = conn.execute(
            """
            UPDATE investigations
            SET review_status = ?
            WHERE investigation_id = ?
            AND status = 'COMPLETED'
            AND review_status = 'PENDING'
            """,
            (
                review.decision.value,
                investigation_id,
            ),
        )

        if cursor.rowcount != 1:

            raise InvestigationReviewConflictError(
                "Investigation review conflict"
            )

        conn.execute(
            """
            INSERT INTO investigation_reviews (
                review_id,
                investigation_id,
                reviewer_id,
                previous_status,
                decision,
                comment,
                reviewed_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                review.review_id,

                review.investigation_id,

                review.reviewer_id,

                review.previous_status.value,

                review.decision.value,

                review.comment,

                review.reviewed_at.isoformat(),
            ),
        )

        conn.execute(f"RELEASE SAVEPOINT {savepoint}")

        return review

    except Exception:

        conn.execute(
            f"ROLLBACK TO SAVEPOINT {savepoint}"
        )

        conn.execute(
            f"RELEASE SAVEPOINT {savepoint}"
        )

        raise


def get_investigation_reviews(
    conn: sqlite3.Connection,
    investigation_id: str,
) -> list[InvestigationReview]:

    rows = conn.execute(
        """
        SELECT *
        FROM investigation_reviews
        WHERE investigation_id = ?
        ORDER BY reviewed_at ASC, rowid ASC
        """,
        (investigation_id,),
    ).fetchall()

    return [
        InvestigationReview.model_validate(
            dict(row)
        )
        for row in rows
    ]

def count_investigations(
    conn: sqlite3.Connection,
    status: InvestigationStatus | None = None,
    review_status: ReviewStatus | None = None,
) -> int:

    conditions = []

    parameters = []

    if status is not None:

        conditions.append("status = ?")

        parameters.append(status.value)

    if review_status is not None:

        conditions.append("review_status = ?")

        parameters.append(review_status.value)

    query = "SELECT COUNT(*) FROM investigations"

    if conditions:

        query += " WHERE " + " AND ".join(conditions)

    return int(
        conn.execute(
            query,
            parameters,
        ).fetchone()[0]
    )