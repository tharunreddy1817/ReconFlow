from unittest.mock import Mock

import pytest

from pydantic import ValidationError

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

from app.agent.investigator import (
    StructuredInvestigator,
)

from app.agent.report_models import (
    EvidenceReference,
    InvestigationDraft,
    InvestigationFinding,
    ResolutionAction,
    ResolutionRecommendation,
)

from app.schemas.reconciliation import (
    ExceptionType,
    ReconciliationException,
    ReconciliationResult,
    ReconciliationStatus,
    ReviewStatus,
)

from app.schemas.reconciliation_persistence import (
    StoredReconciliationResult,
)


@pytest.fixture
def request_data():

    return InvestigationRequest(
        invoice_id="INV-001"
    )


@pytest.fixture
def snapshot():

    return StoredReconciliationResult(
        result_id="RESULT-001",
        run_id="RUN-001",

        result=ReconciliationResult(
            invoice_id="INV-001",
            po_id="PO-001",
            supplier_id="SUP-001",

            status=ReconciliationStatus.EXCEPTION,

            exceptions=[
                ReconciliationException(
                    exception_type=(
                        ExceptionType.PRICE_MISMATCH
                    ),
                    message="Price mismatch",
                    disputed_amount_cents=2000,
                )
            ],

            invoice_total_cents=12000,

            total_disputed_amount_cents=2000,
        ),
    )


@pytest.fixture
def draft():

    evidence = EvidenceReference(
        call_id="call-001",
        description="Persisted price mismatch",
    )

    return InvestigationDraft(
        summary="Price discrepancy identified.",

        findings=[
            InvestigationFinding(
                exception_index=0,

                exception_type=(
                    ExceptionType.PRICE_MISMATCH
                ),

                explanation="Invoice price differs.",

                evidence=[evidence],
            )
        ],

        recommendations=[
            ResolutionRecommendation(
                exception_index=0,

                action=(
                    ResolutionAction
                    .REQUEST_CORRECTED_INVOICE
                ),

                rationale="Correct invoice pricing.",

                evidence=[evidence.model_copy()],
            )
        ],
    )


@pytest.fixture
def execution(snapshot, draft):

    result = ToolResult(
        call_id="call-001",
        tool_name="calculate_discrepancy",
        status=ToolExecutionStatus.SUCCESS,

        data={
            "source": (
                "deterministic_reconciliation_engine"
            ),

            "invoice_id": "INV-001",

            "reconciliation_evidence": (
                snapshot.model_dump(mode="json")
            ),
        },
    )

    return AgentExecution(
        invoice_id="INV-001",

        status=AgentStatus.COMPLETED,

        final_response=draft.model_dump_json(),

        total_tool_calls=1,

        steps=[
            AgentStep(
                step_number=1,
                tool_results=[result],
            )
        ],
    )


@pytest.fixture
def investigator(
    monkeypatch,
    snapshot,
    execution,
):

    instance = StructuredInvestigator()

    monkeypatch.setattr(
        instance,
        "_load_snapshot",
        Mock(return_value=snapshot),
    )

    monkeypatch.setattr(
        instance,
        "_executor",
        Mock(),
    )

    setattr(
        instance._executor.investigate,
        "return_value",
        execution,
    )

    return instance


def test_successful_investigation(
    investigator,
    request_data,
):

    outcome = investigator.investigate(
        request_data
    )

    assert (
        outcome.status
        == InvestigationStatus.COMPLETED
    )

    assert outcome.report is not None

    assert outcome.execution is not None

    assert outcome.error_message is None

    assert (
        outcome.report.total_disputed_amount_cents
        == 2000
    )

    assert (
        outcome.report.review_status
        == ReviewStatus.PENDING
    )


def test_structured_mode_enabled(
    investigator,
    request_data,
):

    investigator.investigate(request_data)

    investigator._executor.investigate.assert_called_once_with(
        request_data,
        structured=True,
    )


def test_missing_reconciliation(
    investigator,
    request_data,
):

    investigator._load_snapshot.return_value = None

    outcome = investigator.investigate(
        request_data
    )

    assert (
        outcome.status
        == InvestigationStatus.EVIDENCE_UNAVAILABLE
    )

    assert outcome.report is None

    assert outcome.execution is None

    investigator._executor.investigate.assert_not_called()


def test_execution_failure(
    investigator,
    request_data,
    execution,
):

    execution.status = AgentStatus.FAILED

    execution.error_message = "Provider failed"

    outcome = investigator.investigate(
        request_data
    )

    assert (
        outcome.status
        == InvestigationStatus.EXECUTION_FAILED
    )

    assert outcome.report is None

    assert outcome.execution == execution


def test_execution_limit(
    investigator,
    request_data,
    execution,
):

    execution.status = AgentStatus.LIMIT_REACHED

    execution.error_message = "Tool limit reached"

    outcome = investigator.investigate(
        request_data
    )

    assert (
        outcome.status
        == InvestigationStatus.LIMIT_REACHED
    )

    assert outcome.report is None


def test_empty_response(
    investigator,
    request_data,
    execution,
):

    execution.final_response = None

    outcome = investigator.investigate(
        request_data
    )

    assert (
        outcome.status
        == InvestigationStatus.INVALID_RESPONSE
    )


@pytest.mark.parametrize(
    "response",
    [
        "Not JSON",
        "{}",
        "[]",
        '{"summary": 123}',
        '{"summary": "Test", "review_status": "APPROVED"}',
    ],
)
def test_invalid_json_response(
    investigator,
    request_data,
    execution,
    response,
):

    execution.final_response = response

    outcome = investigator.investigate(
        request_data
    )

    assert (
        outcome.status
        == InvestigationStatus.INVALID_RESPONSE
    )

    assert outcome.report is None


def test_fabricated_evidence(
    investigator,
    request_data,
    execution,
    draft,
):

    draft.findings[0].evidence[0].call_id = (
        "fabricated-call"
    )

    execution.final_response = (
        draft.model_dump_json()
    )

    outcome = investigator.investigate(
        request_data
    )

    assert (
        outcome.status
        == InvestigationStatus.VALIDATION_FAILED
    )

    assert outcome.report is None


def test_inappropriate_recommendation(
    investigator,
    request_data,
    execution,
    draft,
):

    draft.recommendations[0].action = (
        ResolutionAction.MANUAL_PRODUCT_MATCH
    )

    execution.final_response = (
        draft.model_dump_json()
    )

    outcome = investigator.investigate(
        request_data
    )

    assert (
        outcome.status
        == InvestigationStatus.VALIDATION_FAILED
    )


def test_missing_tool_evidence(
    investigator,
    request_data,
    execution,
):

    execution.steps.clear()

    outcome = investigator.investigate(
        request_data
    )

    assert (
        outcome.status
        == InvestigationStatus.VALIDATION_FAILED
    )


def test_reconciliation_changed(
    investigator,
    request_data,
    snapshot,
):

    newer_snapshot = snapshot.model_copy(
        deep=True
    )

    newer_snapshot.result_id = "RESULT-002"

    investigator._load_snapshot.side_effect = [
        snapshot,
        newer_snapshot,
    ]

    outcome = investigator.investigate(
        request_data
    )

    assert (
        outcome.status
        == InvestigationStatus.VALIDATION_FAILED
    )

    assert outcome.report is None


def test_internal_error_is_sanitized(
    investigator,
    request_data,
):

    investigator._load_snapshot.side_effect = (
        RuntimeError("Sensitive internal details")
    )

    outcome = investigator.investigate(
        request_data
    )

    assert (
        outcome.status
        == InvestigationStatus.INTERNAL_ERROR
    )

    assert (
        "Sensitive internal details"
        not in outcome.error_message
    )


def test_completed_outcome_requires_report():

    with pytest.raises(ValidationError):

        InvestigationOutcome(
            invoice_id="INV-001",
            status=InvestigationStatus.COMPLETED,
        )


def test_failed_outcome_requires_error():

    with pytest.raises(ValidationError):

        InvestigationOutcome(
            invoice_id="INV-001",
            status=InvestigationStatus.EXECUTION_FAILED,
        )


def test_outcome_json_round_trip(
    investigator,
    request_data,
):

    outcome = investigator.investigate(
        request_data
    )

    restored = InvestigationOutcome.model_validate_json(
        outcome.model_dump_json()
    )

    assert restored == outcome