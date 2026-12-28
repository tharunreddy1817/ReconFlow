from datetime import datetime, timedelta, timezone

import pytest

from pydantic import ValidationError

from app.agent.models import (
    AgentExecution,
    AgentStatus,
)

from app.agent.investigation_models import (
    InvestigationOutcome,
    InvestigationStatus,
)

from app.agent.report_models import (
    InvestigationDraft,
    InvestigationReport,
)

from app.schemas.investigation_persistence import (
    StoredInvestigation,
    InvestigationReview,
)

from app.schemas.reconciliation import (
    ReconciliationStatus,
    ReviewStatus,
)


@pytest.fixture
def valid_report():

    return InvestigationReport(
        invoice_id="INV-001",
        reconciliation_result_id="RESULT-001",
        reconciliation_status=ReconciliationStatus.MATCHED,
        invoice_total_cents=10000,
        total_disputed_amount_cents=0,
        draft=InvestigationDraft(
            summary="No discrepancies detected.",
            findings=[],
            recommendations=[],
        ),
        review_status=ReviewStatus.PENDING,
        requires_human_approval=True,
    )


@pytest.fixture
def valid_execution():

    return AgentExecution(
        invoice_id="INV-001",
        status=AgentStatus.COMPLETED,
        final_response="Investigation completed.",
        completed_at=datetime.now(timezone.utc),
    )


@pytest.fixture
def valid_outcome(valid_report, valid_execution):

    return InvestigationOutcome(
        invoice_id="INV-001",
        status=InvestigationStatus.COMPLETED,
        execution=valid_execution,
        report=valid_report,
    )

@pytest.mark.parametrize(
    "invalid_field, expected_error",
    [
        (
            "execution_invoice",
            "Execution invoice ID mismatch",
        ),
        (
            "missing_report",
            "Completed investigation requires a report",
        ),
        (
            "missing_execution",
            "successful agent execution",
        ),
        (
            "failed_execution",
            "successful agent execution",
        ),
        (
            "report_invoice",
            "Report invoice ID mismatch",
        ),
        (
            "unexpected_error",
            "Completed investigation cannot contain an error",
        ),
        (
            "failed_with_report",
            "Failed investigation cannot contain a validated report",
        ),
        (
            "failed_without_error",
            "Failed investigation requires an error message",
        ),
    ],
)
def test_invalid_investigation_outcome(
    valid_outcome,
    invalid_field,
    expected_error,
):

    payload = valid_outcome.model_dump()

    if invalid_field == "execution_invoice":
        payload["execution"]["invoice_id"] = "INV-OTHER"

    elif invalid_field == "missing_report":
        payload["report"] = None

    elif invalid_field == "missing_execution":
        payload["execution"] = None

    elif invalid_field == "failed_execution":
        payload["execution"]["status"] = AgentStatus.FAILED

    elif invalid_field == "report_invoice":
        payload["report"]["invoice_id"] = "INV-OTHER"

    elif invalid_field == "unexpected_error":
        payload["error_message"] = "Unexpected error"

    elif invalid_field == "failed_with_report":
        payload["status"] = InvestigationStatus.EXECUTION_FAILED
        payload["error_message"] = "Execution failed"

    elif invalid_field == "failed_without_error":
        payload["status"] = InvestigationStatus.EXECUTION_FAILED
        payload["report"] = None

    with pytest.raises(
        ValidationError,
        match=expected_error,
    ):
        InvestigationOutcome.model_validate(payload)

@pytest.fixture
def valid_record(valid_outcome):

    return StoredInvestigation(
        investigation_id="INVESTIGATION-001",
        reconciliation_result_id="RESULT-001",
        outcome=valid_outcome,
        review_status=ReviewStatus.PENDING,
    )


@pytest.mark.parametrize(
    "invalid_field, expected_error",
    [
        (
            "naive_creation",
            "timestamps must be timezone-aware",
        ),
        (
            "naive_completion",
            "timestamps must be timezone-aware",
        ),
        (
            "invalid_timestamp_order",
            "Completion cannot precede creation",
        ),
        (
            "missing_review_status",
            "Completed investigation requires review status",
        ),
        (
            "incorrect_result_id",
            "Reconciliation result ID mismatch",
        ),
        (
            "failed_with_review",
            "Failed investigation cannot have review status",
        ),
    ],
)
def test_invalid_investigation_record(
    valid_record,
    invalid_field,
    expected_error,
):

    payload = valid_record.model_dump()

    if invalid_field == "naive_creation":
        payload["created_at"] = datetime.now()

    elif invalid_field == "naive_completion":
        payload["completed_at"] = datetime.now()

    elif invalid_field == "invalid_timestamp_order":
        payload["completed_at"] = (
            payload["created_at"]
            - timedelta(seconds=1)
        )

    elif invalid_field == "missing_review_status":
        payload["review_status"] = None

    elif invalid_field == "incorrect_result_id":
        payload["reconciliation_result_id"] = "RESULT-OTHER"

    elif invalid_field == "failed_with_review":
        payload["outcome"] = {
            "invoice_id": "INV-001",
            "status": InvestigationStatus.EXECUTION_FAILED,
            "error_message": "Execution failed",
        }

    with pytest.raises(
        ValidationError,
        match=expected_error,
    ):
        StoredInvestigation.model_validate(payload)

def test_completed_record_with_missing_report(
    valid_outcome,
):

    invalid_outcome = valid_outcome.model_copy(
        update={"report": None}
    )

    with pytest.raises(
        ValidationError,
        match="Completed investigation requires a report",
    ):
        StoredInvestigation(
            reconciliation_result_id="RESULT-001",
            outcome=invalid_outcome,
            review_status=ReviewStatus.PENDING,
        )


def test_original_report_cannot_be_preapproved(
    valid_outcome,
    valid_report,
):

    modified_report = valid_report.model_copy(
        update={
            "review_status": ReviewStatus.APPROVED
        }
    )

    modified_outcome = valid_outcome.model_copy(
        update={"report": modified_report}
    )

    with pytest.raises(
        ValidationError,
        match="Original investigation report must remain pending",
    ):
        StoredInvestigation(
            reconciliation_result_id="RESULT-001",
            outcome=modified_outcome,
            review_status=ReviewStatus.APPROVED,
        )

def test_review_requires_timezone_aware_timestamp():

    with pytest.raises(
        ValidationError,
        match="Review timestamp must be timezone-aware",
    ):
        InvestigationReview(
            investigation_id="INVESTIGATION-001",
            reviewer_id="REVIEWER-001",
            decision=ReviewStatus.APPROVED,
            reviewed_at=datetime.now(),
        )
