import sqlite3

from unittest.mock import Mock

import pytest

from app.agent.models import (
    AgentExecution,
    AgentStatus,
    AgentStep,
    InvestigationRequest,
    ToolResult,
    ToolExecutionStatus,
)

from app.agent.investigation_models import (
    InvestigationOutcome,
    InvestigationStatus,
)

from app.agent.report_models import (
    EvidenceReference,
    InvestigationDraft,
    InvestigationFinding,
    ResolutionRecommendation,
    ResolutionAction,
)

from app.agent.report_validator import (
    InvestigationReportValidator,
)

from app.database.connection import (
    get_connection,
    initialize_database,
)

from app.database.reconciliation_repository import (
    get_latest_reconciliation_result,
)

from app.database.investigation_repository import (
    InvestigationNotFoundError,
    InvestigationReviewConflictError,
    StaleInvestigationError,
)

from app.schemas.investigation_persistence import (
    InvestigationReviewRequest,
)

from app.schemas.reconciliation import ReviewStatus

from app.services.investigation_service import (
    InvestigationService,
    InvestigationInvoiceNotFoundError,
    InvestigationServiceError,
)


@pytest.fixture
def db_path(
    tmp_path,
    agent_integration_db,
):

    path = tmp_path / "service.db"

    source = sqlite3.connect(agent_integration_db)

    destination = sqlite3.connect(path)

    try:

        source.backup(destination)

    finally:

        source.close()
        destination.close()

    initialize_database(path)

    return path


@pytest.fixture
def snapshot(
    db_path,
    agent_reconciled_invoice,
):

    conn = get_connection(db_path)

    try:

        result = get_latest_reconciliation_result(
            conn,
            agent_reconciled_invoice.invoice_id,
        )

        assert result is not None

        return result

    finally:

        conn.close()


@pytest.fixture
def request_data(snapshot):

    return InvestigationRequest(
        invoice_id=snapshot.result.invoice_id,

        question="Investigate invoice discrepancies",
    )


@pytest.fixture
def outcome(snapshot):

    invoice_id = snapshot.result.invoice_id

    evidence = EvidenceReference(
        call_id="call-001",

        description="Persisted reconciliation evidence",
    )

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

        findings.append(
            InvestigationFinding(
                exception_index=index,

                exception_type=exception.exception_type,

                explanation=exception.message,

                evidence=[evidence.model_copy()],
            )
        )

        recommendations.append(
            ResolutionRecommendation(
                exception_index=index,

                action=(
                    ResolutionAction
                    .ESCALATE_FOR_REVIEW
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

    return InvestigationOutcome(
        invoice_id=invoice_id,

        status=InvestigationStatus.COMPLETED,

        report=report,

        execution=execution,
    )


@pytest.fixture
def service(
    db_path,
    outcome,
    monkeypatch,
):

    instance = InvestigationService(
        db_path=db_path
    )

    investigator = Mock()

    investigator.investigate.return_value = outcome

    monkeypatch.setattr(
        instance,
        "_investigator",
        investigator,
    )

    return instance


@pytest.fixture
def persisted(
    service,
    request_data,
):

    return service.investigate_invoice(
        request_data
    )


def test_successful_investigation(
    service,
    request_data,
):

    record = service.investigate_invoice(
        request_data
    )

    assert (
        record.outcome.status
        == InvestigationStatus.COMPLETED
    )

    assert record.review_status == ReviewStatus.PENDING

    assert record.question == request_data.question

    assert record.outcome.report is not None

    assert (
        service.get_investigation(
            record.investigation_id
        )
        == record
    )


def test_investigator_called_once(
    service,
    request_data,
):

    service.investigate_invoice(request_data)

    service._investigator.investigate.assert_called_once_with(
        request_data
    )


def test_missing_invoice(service):

    with pytest.raises(
        InvestigationInvoiceNotFoundError
    ):

        service.investigate_invoice(
            InvestigationRequest(
                invoice_id="nonexistent-invoice"
            )
        )

    service._investigator.investigate.assert_not_called()


@pytest.mark.parametrize(
    "status",
    [
        InvestigationStatus.EVIDENCE_UNAVAILABLE,
        InvestigationStatus.EXECUTION_FAILED,
        InvestigationStatus.LIMIT_REACHED,
        InvestigationStatus.INVALID_RESPONSE,
        InvestigationStatus.VALIDATION_FAILED,
        InvestigationStatus.INTERNAL_ERROR,
    ],
)
def test_failed_outcome_persisted(
    service,
    request_data,
    status,
):

    service._investigator.investigate.return_value = (
        InvestigationOutcome(
            invoice_id=request_data.invoice_id,

            status=status,

            error_message="Investigation failed",
        )
    )

    record = service.investigate_invoice(
        request_data
    )

    assert record.outcome.status == status

    assert record.review_status is None

    assert record.outcome.report is None

    assert (
        service.get_investigation(
            record.investigation_id
        )
        == record
    )


def test_stale_result_persisted_as_failure(
    service,
    request_data,
    monkeypatch,
):

    from app.database.investigation_repository import (
        insert_investigation as real_insert,
    )

    calls = 0

    def simulated_insert(conn, record):

        nonlocal calls

        calls += 1

        if calls == 1:

            raise StaleInvestigationError(
                "Reconciliation changed"
            )

        return real_insert(conn, record)

    monkeypatch.setattr(
        "app.services.investigation_service."
        "insert_investigation",

        simulated_insert,
    )

    record = service.investigate_invoice(
        request_data
    )

    assert calls == 2

    assert (
        record.outcome.status
        == InvestigationStatus.VALIDATION_FAILED
    )

    assert record.outcome.report is None

    assert record.outcome.execution is not None

    assert record.review_status is None

    assert (
        service.get_investigation(
            record.investigation_id
        )
        == record
    )


def test_mismatched_outcome_invoice(
    service,
    request_data,
):

    service._investigator.investigate.return_value = (
        InvestigationOutcome(
            invoice_id="different-invoice",

            status=InvestigationStatus.EXECUTION_FAILED,

            error_message="Failed",
        )
    )

    with pytest.raises(
        InvestigationServiceError,
        match="invoice ID mismatch",
    ):

        service.investigate_invoice(
            request_data
        )


def test_missing_investigation(service):

    with pytest.raises(
        InvestigationNotFoundError
    ):

        service.get_investigation(
            "missing-investigation"
        )


def test_invoice_history(
    service,
    persisted,
):

    history = service.get_invoice_history(
        persisted.outcome.invoice_id
    )

    assert persisted in history


def test_missing_invoice_history(service):

    with pytest.raises(
        InvestigationInvoiceNotFoundError
    ):

        service.get_invoice_history(
            "missing-invoice"
        )


def test_count_investigations(
    service,
    persisted,
):

    assert (
        service.count_invoice_investigations(
            persisted.outcome.invoice_id
        )
        == 1
    )


def test_list_investigations(
    service,
    persisted,
):

    records = service.list_investigations()

    assert persisted in records


def test_list_filtered_status(
    service,
    persisted,
):

    records = service.list_investigations(
        status=InvestigationStatus.COMPLETED,

        review_status=ReviewStatus.PENDING,
    )

    assert persisted in records


def test_list_nonmatching_status(
    service,
    persisted,
):

    records = service.list_investigations(
        status=InvestigationStatus.EXECUTION_FAILED
    )

    assert records == []


@pytest.mark.parametrize(
    "limit,offset",
    [
        (0, 0),
        (501, 0),
        (10, -1),
    ],
)
def test_invalid_pagination(
    service,
    limit,
    offset,
):

    with pytest.raises(ValueError):

        service.list_investigations(
            limit=limit,

            offset=offset,
        )


@pytest.mark.parametrize(
    "decision",
    [
        ReviewStatus.APPROVED,
        ReviewStatus.REJECTED,
    ],
)
def test_review_investigation(
    service,
    persisted,
    decision,
):

    review = service.review_investigation(
        persisted.investigation_id,

        InvestigationReviewRequest(
            reviewer_id="reviewer-001",

            decision=decision,

            comment="Review completed",
        ),
    )

    restored = service.get_investigation(
        persisted.investigation_id
    )

    assert restored.review_status == decision

    assert review.decision == decision

    assert restored.outcome.report == (
        persisted.outcome.report
    )

    assert service.get_investigation_reviews(
        persisted.investigation_id
    ) == [review]


def test_repeated_review(
    service,
    persisted,
):

    request = InvestigationReviewRequest(
        reviewer_id="reviewer-001",

        decision=ReviewStatus.APPROVED,
    )

    service.review_investigation(
        persisted.investigation_id,

        request,
    )

    with pytest.raises(
        InvestigationReviewConflictError
    ):

        service.review_investigation(
            persisted.investigation_id,

            request,
        )


def test_empty_review_history(
    service,
    persisted,
):

    assert service.get_investigation_reviews(
        persisted.investigation_id
    ) == []


def test_missing_review_history(service):

    with pytest.raises(
        InvestigationNotFoundError
    ):

        service.get_investigation_reviews(
            "missing-investigation"
        )


def test_review_failure_rolls_back(
    service,
    persisted,
    monkeypatch,
):

    def failing_review(
        conn,
        investigation_id,
        request,
    ):

        conn.execute(
            """
            UPDATE investigations
            SET review_status = 'APPROVED'
            WHERE investigation_id = ?
            """,
            (investigation_id,),
        )

        raise RuntimeError(
            "Simulated repository failure"
        )

    monkeypatch.setattr(
        "app.services.investigation_service."
        "review_investigation",

        failing_review,
    )

    with pytest.raises(RuntimeError):

        service.review_investigation(
            persisted.investigation_id,

            InvestigationReviewRequest(
                reviewer_id="reviewer-001",

                decision=ReviewStatus.APPROVED,
            ),
        )

    restored = service.get_investigation(
        persisted.investigation_id
    )

    assert restored.review_status == ReviewStatus.PENDING


def test_persistence_failure_rolls_back(
    service,
    request_data,
    monkeypatch,
):

    from app.database.investigation_repository import (
        insert_investigation as real_insert,
    )

    def failing_insert(conn, record):

        real_insert(conn, record)

        raise RuntimeError(
            "Simulated persistence failure"
        )

    monkeypatch.setattr(
        "app.services.investigation_service."
        "insert_investigation",

        failing_insert,
    )

    with pytest.raises(RuntimeError):

        service.investigate_invoice(
            request_data
        )

    assert (
        service.count_invoice_investigations(
            request_data.invoice_id
        )
        == 0
    )


def test_no_write_lock_during_investigation(
    service,
    db_path,
    request_data,
    outcome,
):

    def investigate(request):

        conn = get_connection(db_path)

        try:

            conn.execute("PRAGMA busy_timeout = 100")

            conn.execute("BEGIN IMMEDIATE")

            conn.rollback()

        finally:

            conn.close()

        return outcome

    service._investigator.investigate.side_effect = (
        investigate
    )

    record = service.investigate_invoice(
        request_data
    )

    assert (
        record.outcome.status
        == InvestigationStatus.COMPLETED
    )

def test_successful_retry_after_failed_investigation(
    service,
    request_data,
    outcome,
):

    failed_outcome = InvestigationOutcome(
        invoice_id=request_data.invoice_id,
        status=InvestigationStatus.EXECUTION_FAILED,
        error_message="Simulated provider failure",
    )

    service._investigator.investigate.side_effect = [
        failed_outcome,
        outcome,
    ]

    failed = service.investigate_invoice(request_data)
    successful = service.investigate_invoice(request_data)

    assert failed.investigation_id != (
        successful.investigation_id
    )

    assert failed.outcome.status == (
        InvestigationStatus.EXECUTION_FAILED
    )

    assert failed.outcome.report is None
    assert failed.review_status is None

    assert successful.outcome.status == (
        InvestigationStatus.COMPLETED
    )

    assert successful.outcome.report is not None
    assert successful.review_status == ReviewStatus.PENDING

    assert service.get_investigation(
        failed.investigation_id
    ) == failed

    assert service.get_investigation(
        successful.investigation_id
    ) == successful

    assert service.count_invoice_investigations(
        request_data.invoice_id
    ) == 2

@pytest.mark.parametrize(
    "decision",
    [
        ReviewStatus.APPROVED,
        ReviewStatus.REJECTED,
    ],
)
def test_failed_investigation_cannot_be_reviewed(
    service,
    request_data,
    decision,
):

    service._investigator.investigate.return_value = (
        InvestigationOutcome(
            invoice_id=request_data.invoice_id,
            status=InvestigationStatus.EXECUTION_FAILED,
            error_message="Simulated provider failure",
        )
    )

    record = service.investigate_invoice(request_data)

    review_request = InvestigationReviewRequest(
        reviewer_id="REVIEWER-001",
        decision=decision,
    )

    with pytest.raises(InvestigationReviewConflictError):

        service.review_investigation(
            record.investigation_id,
            review_request,
        )

    persisted = service.get_investigation(
        record.investigation_id
    )

    assert persisted == record
    assert persisted.review_status is None
    assert persisted.outcome.report is None

    assert service.get_investigation_reviews(
        record.investigation_id
    ) == []

@pytest.mark.parametrize(
    "failure_status",
    [
        InvestigationStatus.EVIDENCE_UNAVAILABLE,
        InvestigationStatus.EXECUTION_FAILED,
        InvestigationStatus.LIMIT_REACHED,
        InvestigationStatus.INVALID_RESPONSE,
        InvestigationStatus.VALIDATION_FAILED,
        InvestigationStatus.INTERNAL_ERROR,
    ],
)
def test_repeated_investigation_failures_preserve_evidence(
    service,
    request_data,
    snapshot,
    db_path,
    failure_status,
):

    service._investigator.investigate.return_value = (
        InvestigationOutcome(
            invoice_id=request_data.invoice_id,
            status=failure_status,
            error_message="Simulated investigation failure",
        )
    )

    first = service.investigate_invoice(request_data)
    second = service.investigate_invoice(request_data)

    assert first.investigation_id != second.investigation_id

    for record in [first, second]:

        assert record.outcome.status == failure_status
        assert record.outcome.report is None
        assert record.review_status is None

        assert service.get_investigation(
            record.investigation_id
        ) == record

    assert service.count_invoice_investigations(
        request_data.invoice_id
    ) == 2

    conn = get_connection(db_path)

    try:

        latest = get_latest_reconciliation_result(
            conn,
            request_data.invoice_id,
        )

        assert latest == snapshot

        assert conn.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0] == "ok"

        assert conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall() == []

        assert conn.execute(
            "SELECT COUNT(*) FROM investigation_reviews"
        ).fetchone()[0] == 0

    finally:

        conn.close()
