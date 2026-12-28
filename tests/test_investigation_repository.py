import sqlite3

import pytest

from app.database.connection import (
    get_connection,
    initialize_database,
)

from app.database.investigation_repository import (
    insert_investigation,
    get_investigation,
    get_invoice_investigation_history,
    list_investigations,
    count_invoice_investigations,
    review_investigation,
    get_investigation_reviews,
    InvestigationRepositoryError,
    InvestigationNotFoundError,
    InvestigationReviewConflictError,
    StaleInvestigationError,
)

from app.database.reconciliation_repository import (
    get_latest_reconciliation_result,
)

from app.agent.models import (
    AgentExecution,
    AgentStatus,
    AgentStep,
    ToolResult,
    ToolExecutionStatus,
)

from app.agent.investigation_models import (
    InvestigationOutcome,
    InvestigationStatus,
)

from app.agent.report_models import (
    InvestigationDraft,
    InvestigationFinding,
    ResolutionRecommendation,
    ResolutionAction,
    EvidenceReference,
)

from app.agent.report_validator import (
    InvestigationReportValidator,
)

from app.schemas.investigation_persistence import (
    StoredInvestigation,
    InvestigationReviewRequest,
)

from app.schemas.reconciliation import ReviewStatus

from unittest.mock import Mock

from app.database import investigation_repository

from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

@pytest.fixture
def conn(
    tmp_path,
    agent_integration_db,
):

    db_path = tmp_path / "investigations.db"

    source = sqlite3.connect(agent_integration_db)

    destination = sqlite3.connect(db_path)

    try:

        source.backup(destination)

    finally:

        source.close()
        destination.close()

    initialize_database(db_path)

    connection = get_connection(db_path)

    try:

        yield connection

    finally:

        connection.rollback()
        connection.close()


@pytest.fixture
def snapshot(
    conn,
    agent_reconciled_invoice,
):

    result = get_latest_reconciliation_result(
        conn,
        agent_reconciled_invoice.invoice_id,
    )

    assert result is not None

    return result


@pytest.fixture
def record(snapshot):

    invoice_id = snapshot.result.invoice_id

    tool_result = ToolResult(
        call_id="call-001",

        tool_name="calculate_discrepancy",

        status=ToolExecutionStatus.SUCCESS,

        data={
            "source": (
                "deterministic_reconciliation_engine"
            ),

            "invoice_id": invoice_id,

            "reconciliation_evidence": (
                snapshot.model_dump(mode="json")
            ),
        },
    )

    findings = []

    recommendations = []

    for index, exception in enumerate(
        snapshot.result.exceptions
    ):

        evidence = EvidenceReference(
            call_id="call-001",
            description="Persisted reconciliation evidence",
        )

        findings.append(
            InvestigationFinding(
                exception_index=index,

                exception_type=exception.exception_type,

                explanation=exception.message,

                evidence=[evidence],
            )
        )

        recommendations.append(
            ResolutionRecommendation(
                exception_index=index,

                action=(
                    ResolutionAction.ESCALATE_FOR_REVIEW
                ),

                rationale="Human review required",

                evidence=[evidence.model_copy()],
            )
        )

    draft = InvestigationDraft(
        summary="Investigation completed",

        findings=findings,

        recommendations=recommendations,
    )

    report = InvestigationReportValidator(
        stored_result=snapshot,
        tool_results=[tool_result],
    ).validate(draft)

    execution = AgentExecution(
        invoice_id=invoice_id,

        status=AgentStatus.COMPLETED,

        final_response=draft.model_dump_json(),

        total_tool_calls=1,

        steps=[
            AgentStep(
                step_number=1,
                tool_results=[tool_result],
            )
        ],
    )

    outcome = InvestigationOutcome(
        invoice_id=invoice_id,

        status=InvestigationStatus.COMPLETED,

        execution=execution,

        report=report,
    )

    return StoredInvestigation(
        reconciliation_result_id=snapshot.result_id,

        outcome=outcome,

        review_status=ReviewStatus.PENDING,
    )


@pytest.fixture
def persisted(conn, record):

    conn.execute("BEGIN IMMEDIATE")

    insert_investigation(conn, record)

    conn.commit()

    return record


def test_insert_and_retrieve(conn, persisted):

    restored = get_investigation(
        conn,
        persisted.investigation_id,
    )

    assert restored == persisted


def test_missing_investigation(conn):

    assert get_investigation(
        conn,
        "missing-id",
    ) is None


def test_duplicate_investigation(conn, persisted):

    with pytest.raises(sqlite3.IntegrityError):

        insert_investigation(
            conn,
            persisted,
        )


def test_invoice_history(conn, persisted):

    records = get_invoice_investigation_history(
        conn,
        persisted.outcome.invoice_id,
    )

    assert persisted in records


def test_count_investigations(conn, persisted):

    assert count_invoice_investigations(
        conn,
        persisted.outcome.invoice_id,
    ) == 1


def test_list_by_status(conn, persisted):

    records = list_investigations(
        conn,
        status=InvestigationStatus.COMPLETED,
    )

    assert persisted in records


def test_list_by_review_status(conn, persisted):

    records = list_investigations(
        conn,
        review_status=ReviewStatus.PENDING,
    )

    assert persisted in records


@pytest.mark.parametrize(
    "limit,offset",
    [
        (0, 0),
        (501, 0),
        (10, -1),
    ],
)
def test_invalid_pagination(conn, limit, offset):

    with pytest.raises(ValueError):

        list_investigations(
            conn,
            limit=limit,
            offset=offset,
        )


def test_pagination(conn, persisted):

    assert len(
        list_investigations(conn, limit=1)
    ) == 1

    assert list_investigations(
        conn,
        limit=1,
        offset=1,
    ) == []


def test_failed_investigation_persistence(
    conn,
    snapshot,
):

    record = StoredInvestigation(
        outcome=InvestigationOutcome(
            invoice_id=snapshot.result.invoice_id,

            status=InvestigationStatus.EXECUTION_FAILED,

            error_message="Provider failed",
        )
    )

    insert_investigation(conn, record)

    conn.commit()

    restored = get_investigation(
        conn,
        record.investigation_id,
    )

    assert restored == record

    assert restored is not None

    assert restored.review_status is None


def test_initial_review_must_be_pending(
    conn,
    record,
):

    record.review_status = ReviewStatus.APPROVED

    with pytest.raises(
        InvestigationRepositoryError,
        match="pending review",
    ):

        insert_investigation(conn, record)


def test_approve_investigation(conn, persisted):

    conn.execute("BEGIN IMMEDIATE")

    review = review_investigation(
        conn,

        persisted.investigation_id,

        InvestigationReviewRequest(
            reviewer_id="reviewer-001",

            decision=ReviewStatus.APPROVED,

            comment="Evidence verified",
        ),
    )

    conn.commit()

    restored = get_investigation(
        conn,
        persisted.investigation_id,
    )

    assert restored is not None

    assert restored.review_status == ReviewStatus.APPROVED

    assert review.decision == ReviewStatus.APPROVED

    assert restored.outcome is not None

    assert persisted.outcome is not None

    assert restored.outcome.report == (
        persisted.outcome.report
    )

    assert get_investigation_reviews(
        conn,
        persisted.investigation_id,
    ) == [review]


def test_reject_investigation(conn, persisted):

    conn.execute("BEGIN IMMEDIATE")

    review_investigation(
        conn,

        persisted.investigation_id,

        InvestigationReviewRequest(
            reviewer_id="reviewer-001",

            decision=ReviewStatus.REJECTED,

            comment="Additional evidence required",
        ),
    )

    conn.commit()

    restored = get_investigation(
        conn,
        persisted.investigation_id,
    )

    assert restored is not None
    assert restored.review_status == ReviewStatus.REJECTED


def test_repeated_review(conn, persisted):

    request = InvestigationReviewRequest(
        reviewer_id="reviewer-001",

        decision=ReviewStatus.APPROVED,
    )

    conn.execute("BEGIN IMMEDIATE")

    review_investigation(
        conn,
        persisted.investigation_id,
        request,
    )

    conn.commit()

    conn.execute("BEGIN IMMEDIATE")

    with pytest.raises(
        InvestigationReviewConflictError,
        match="already been reviewed",
    ):

        review_investigation(
            conn,
            persisted.investigation_id,
            request,
        )

    conn.rollback()


def test_review_missing_investigation(conn):

    conn.execute("BEGIN IMMEDIATE")

    with pytest.raises(
        InvestigationNotFoundError
    ):

        review_investigation(
            conn,

            "missing-id",

            InvestigationReviewRequest(
                reviewer_id="reviewer-001",

                decision=ReviewStatus.APPROVED,
            ),
        )


def test_failed_investigation_cannot_be_reviewed(
    conn,
    snapshot,
):

    record = StoredInvestigation(
        outcome=InvestigationOutcome(
            invoice_id=snapshot.result.invoice_id,

            status=InvestigationStatus.EXECUTION_FAILED,

            error_message="Provider failed",
        )
    )

    insert_investigation(conn, record)

    conn.commit()

    conn.execute("BEGIN IMMEDIATE")

    with pytest.raises(
        InvestigationReviewConflictError
    ):

        review_investigation(
            conn,

            str(record.investigation_id),

            InvestigationReviewRequest(
                reviewer_id="reviewer-001",

                decision=ReviewStatus.APPROVED,
            ),
        )


def test_review_transaction_rollback(
    conn,
    persisted,
):

    conn.execute("BEGIN IMMEDIATE")

    review_investigation(
        conn,

        persisted.investigation_id,

        InvestigationReviewRequest(
            reviewer_id="reviewer-001",

            decision=ReviewStatus.APPROVED,
        ),
    )

    conn.rollback()

    restored = get_investigation(
        conn,
        persisted.investigation_id,
    )

    assert restored is not None
    assert restored.review_status == ReviewStatus.PENDING

    assert get_investigation_reviews(
        conn,
        persisted.investigation_id,
    ) == []


def test_review_audit_failure_is_atomic(
    conn,
    persisted,
):

    conn.execute(
        """
        CREATE TRIGGER reject_review_insert
        BEFORE INSERT ON investigation_reviews
        BEGIN
            SELECT RAISE(
                ABORT,
                'Simulated audit insertion failure'
            );
        END
        """
    )

    conn.commit()

    conn.execute("BEGIN IMMEDIATE")

    with pytest.raises(sqlite3.IntegrityError):

        review_investigation(
            conn,

            persisted.investigation_id,

            InvestigationReviewRequest(
                reviewer_id="reviewer-001",

                decision=ReviewStatus.APPROVED,
            ),
        )

    # Even if the caller commits, the failed review
    # must not leave a partial status update.
    conn.commit()

    restored = get_investigation(
        conn,
        persisted.investigation_id,
    )

    assert restored is not None
    assert restored.review_status == ReviewStatus.PENDING

    assert get_investigation_reviews(
        conn,
        persisted.investigation_id,
    ) == []


def test_stale_investigation_approval(
    conn,
    persisted,
    monkeypatch,
    snapshot,
):

    newer = snapshot.model_copy(deep=True)

    newer.result_id = "new-result-id"

    monkeypatch.setattr(
        "app.database.investigation_repository."
        "get_latest_reconciliation_result",

        lambda *args: newer,
    )

    conn.execute("BEGIN IMMEDIATE")

    with pytest.raises(StaleInvestigationError):

        review_investigation(
            conn,

            persisted.investigation_id,

            InvestigationReviewRequest(
                reviewer_id="reviewer-001",

                decision=ReviewStatus.APPROVED,
            ),
        )


def test_review_requires_transaction(
    conn,
    persisted,
):

    with pytest.raises(
        InvestigationRepositoryError,
        match="active write transaction",
    ):

        review_investigation(
            conn,

            persisted.investigation_id,

            InvestigationReviewRequest(
                reviewer_id="reviewer-001",

                decision=ReviewStatus.APPROVED,
            ),
        )


def test_review_does_not_change_reconciliation(
    conn,
    persisted,
    snapshot,
):

    conn.execute("BEGIN IMMEDIATE")

    review_investigation(
        conn,

        persisted.investigation_id,

        InvestigationReviewRequest(
            reviewer_id="reviewer-001",

            decision=ReviewStatus.APPROVED,
        ),
    )

    conn.commit()

    latest = get_latest_reconciliation_result(
        conn,
        snapshot.result.invoice_id,
    )

    assert latest == snapshot


def test_database_integrity(conn, persisted):

    assert conn.execute(
        "PRAGMA foreign_key_check"
    ).fetchall() == []

    assert conn.execute(
        "PRAGMA integrity_check"
    ).fetchone()[0] == "ok"

@pytest.mark.parametrize(
    "latest_exists",
    [True, False],
)
def test_insert_stale_investigation(
    conn,
    record,
    snapshot,
    monkeypatch,
    latest_exists,
):

    latest = (
        snapshot.model_copy(
            update={"result_id": "different-result"}
        )
        if latest_exists
        else None
    )

    monkeypatch.setattr(
        investigation_repository,
        "get_latest_reconciliation_result",
        Mock(return_value=latest),
    )

    with pytest.raises(
        StaleInvestigationError,
        match="result is no longer current",
    ):

        with conn:

            conn.execute("BEGIN IMMEDIATE")

            insert_investigation(conn, record)

    assert conn.execute("""
        SELECT COUNT(*)
        FROM investigations
    """).fetchone()[0] == 0

def test_insert_inconsistent_report(
    conn,
    record,
    monkeypatch,
):

    validator = Mock()

    validator.validate.return_value = None

    monkeypatch.setattr(
        investigation_repository,
        "InvestigationReportValidator",
        Mock(return_value=validator),
    )

    with pytest.raises(
        InvestigationRepositoryError,
        match="Stored report does not match",
    ):

        with conn:

            conn.execute("BEGIN IMMEDIATE")

            insert_investigation(conn, record)

    validator.validate.assert_called_once()

    assert conn.execute("""
        SELECT COUNT(*)
        FROM investigations
    """).fetchone()[0] == 0

def test_approval_rejects_changed_evidence(
    conn,
    persisted,
    monkeypatch,
):

    validator = Mock()

    validator.validate.return_value = None

    monkeypatch.setattr(
        investigation_repository,
        "InvestigationReportValidator",
        Mock(return_value=validator),
    )

    request = InvestigationReviewRequest(
        reviewer_id="reviewer-001",
        decision=ReviewStatus.APPROVED,
        comment="Reviewed evidence",
    )

    with pytest.raises(
        StaleInvestigationError,
        match="Investigation evidence has changed",
    ):

        with conn:

            conn.execute("BEGIN IMMEDIATE")

            review_investigation(
                conn,
                persisted.investigation_id,
                request,
            )

    current = get_investigation(
        conn,
        persisted.investigation_id,
    )

    assert current is not None
    assert current.review_status == ReviewStatus.PENDING

    assert conn.execute("""
        SELECT COUNT(*)
        FROM investigation_reviews
    """).fetchone()[0] == 0

def test_review_update_zero_rows(
    conn,
    persisted,
):

    conn.execute("""
        CREATE TEMP TRIGGER ignore_review_update
        BEFORE UPDATE ON investigations
        BEGIN
            SELECT RAISE(IGNORE);
        END;
    """)

    request = InvestigationReviewRequest(
        reviewer_id="reviewer-001",
        decision=ReviewStatus.APPROVED,
        comment="Reviewed evidence",
    )

    with pytest.raises(
        InvestigationReviewConflictError,
        match="Investigation review conflict",
    ):

        with conn:

            conn.execute("BEGIN IMMEDIATE")

            review_investigation(
                conn,
                persisted.investigation_id,
                request,
            )

    current = get_investigation(
        conn,
        persisted.investigation_id,
    )

    assert current is not None
    assert current.review_status == ReviewStatus.PENDING

    assert conn.execute("""
        SELECT COUNT(*)
        FROM investigation_reviews
    """).fetchone()[0] == 0

def test_concurrent_investigation_reviews(
    conn,
    persisted,
):

    db_path = conn.execute(
        "PRAGMA database_list"
    ).fetchone()[2]

    investigation_id = persisted.investigation_id

    barrier = Barrier(2)

    def submit_review(reviewer_id, decision):

        request = InvestigationReviewRequest(
            reviewer_id=reviewer_id,
            decision=decision,
            comment="Concurrent review test",
        )

        with closing(get_connection(db_path)) as worker:

            barrier.wait(timeout=10)

            try:

                with worker:

                    worker.execute("BEGIN IMMEDIATE")

                    review_investigation(
                        worker,
                        investigation_id,
                        request,
                    )

                return "SUCCESS", decision

            except InvestigationReviewConflictError:

                return "CONFLICT", decision

    with ThreadPoolExecutor(max_workers=2) as executor:

        first = executor.submit(
            submit_review,
            "reviewer-001",
            ReviewStatus.APPROVED,
        )

        second = executor.submit(
            submit_review,
            "reviewer-002",
            ReviewStatus.REJECTED,
        )

        outcomes = [
            first.result(timeout=15),
            second.result(timeout=15),
        ]

    assert sorted(
        status for status, _ in outcomes
    ) == ["CONFLICT", "SUCCESS"]

    winning_decision = next(
        decision
        for status, decision in outcomes
        if status == "SUCCESS"
    )

    current = get_investigation(
        conn,
        investigation_id,
    )

    assert current is not None
    assert current.review_status == winning_decision

    reviews = get_investigation_reviews(
        conn,
        investigation_id,
    )

    assert len(reviews) == 1

    assert reviews[0].decision == winning_decision

    assert conn.execute(
        "PRAGMA foreign_key_check"
    ).fetchall() == []

    assert conn.execute(
        "PRAGMA integrity_check"
    ).fetchone()[0] == "ok"