import json

import pytest

from pydantic import ValidationError

from app.agent.report_models import (
    EvidenceReference,
    InvestigationDraft,
    InvestigationFinding,
    InvestigationReport,
    ResolutionAction,
    ResolutionRecommendation,
)

from app.schemas.reconciliation import (
    ExceptionType,
    ReconciliationStatus,
    ReviewStatus,
)


@pytest.fixture
def evidence():

    return EvidenceReference(
        call_id="call-001",
        description="Persisted reconciliation evidence",
    )


@pytest.fixture
def finding(evidence):

    return InvestigationFinding(
        exception_index=0,
        exception_type=ExceptionType.PRICE_MISMATCH,
        explanation="Invoice price differs from PO price.",
        evidence=[evidence],
    )


@pytest.fixture
def recommendation(evidence):

    return ResolutionRecommendation(
        exception_index=0,
        action=ResolutionAction.REQUEST_CORRECTED_INVOICE,
        rationale="Verify the agreed purchase order price.",
        evidence=[evidence],
    )


@pytest.fixture
def draft(finding, recommendation):

    return InvestigationDraft(
        summary="Price discrepancy identified.",
        findings=[finding],
        recommendations=[recommendation],
    )


def test_valid_evidence_reference(evidence):

    assert evidence.call_id == "call-001"


def test_empty_evidence_reference():

    with pytest.raises(ValidationError):

        EvidenceReference(
            call_id="",
            description="Evidence",
        )


def test_whitespace_evidence_reference():

    with pytest.raises(ValidationError):

        EvidenceReference(
            call_id="   ",
            description="Evidence",
        )


def test_unexpected_field_rejected():

    with pytest.raises(ValidationError):

        EvidenceReference.model_validate(
            {
                "call_id": "call-001",
                "description": "Evidence",
                "unauthorized_field": True,
            }
        )


def test_valid_finding(finding):

    assert finding.exception_index == 0

    assert (
        finding.exception_type
        == ExceptionType.PRICE_MISMATCH
    )


def test_negative_exception_index(evidence):

    with pytest.raises(ValidationError):

        InvestigationFinding(
            exception_index=-1,
            exception_type=ExceptionType.PRICE_MISMATCH,
            explanation="Price mismatch",
            evidence=[evidence],
        )


def test_finding_requires_evidence():

    with pytest.raises(ValidationError):

        InvestigationFinding(
            exception_index=0,
            exception_type=ExceptionType.PRICE_MISMATCH,
            explanation="Price mismatch",
            evidence=[],
        )


def test_strict_exception_index(evidence):

    with pytest.raises(ValidationError):

        InvestigationFinding.model_validate(
            {
                "exception_index": "0",
                "exception_type": ExceptionType.PRICE_MISMATCH,
                "explanation": "Price mismatch",
                "evidence": [evidence],
            }
        )


def test_valid_recommendation(recommendation):

    assert recommendation.requires_human_approval is True


def test_recommendation_cannot_disable_approval(evidence):

    with pytest.raises(ValidationError):

        ResolutionRecommendation.model_validate(
            {
                "exception_index": 0,
                "action": ResolutionAction.HOLD_PAYMENT,
                "rationale": "Payment requires review.",
                "evidence": [evidence],
                "requires_human_approval": False,
            }
        )


def test_recommendation_requires_evidence():

    with pytest.raises(ValidationError):

        ResolutionRecommendation(
            exception_index=0,
            action=ResolutionAction.HOLD_PAYMENT,
            rationale="Payment requires review.",
            evidence=[],
        )


def test_invalid_resolution_action(evidence):

    payload = {
        "exception_index": 0,
        "action": "APPROVE_PAYMENT",
        "rationale": "Approve invoice",
        "evidence": [
            evidence.model_dump(mode="json")
        ],
    }

    with pytest.raises(ValidationError):

        ResolutionRecommendation.model_validate_json(
            json.dumps(payload)
        )


def test_valid_draft(draft):

    assert len(draft.findings) == 1

    assert len(draft.recommendations) == 1


def test_draft_cannot_supply_financial_amount():

    with pytest.raises(ValidationError):

        InvestigationDraft.model_validate(
            {
                "summary": "Investigation completed.",
                "total_disputed_amount_cents": 5000,
            }
        )


def test_draft_cannot_supply_review_status():

    with pytest.raises(ValidationError):

        InvestigationDraft.model_validate(
            {
                "summary": "Investigation completed.",
                "review_status": "APPROVED",
            }
        )


def test_draft_json_round_trip(draft):

    restored = InvestigationDraft.model_validate_json(
        draft.model_dump_json()
    )

    assert restored == draft


def test_valid_investigation_report(draft):

    report = InvestigationReport(
        invoice_id="INV-001",
        reconciliation_result_id="RESULT-001",
        reconciliation_status=ReconciliationStatus.EXCEPTION,
        invoice_total_cents=10000,
        total_disputed_amount_cents=2000,
        draft=draft,
    )

    assert report.review_status == ReviewStatus.PENDING

    assert report.requires_human_approval is True

    assert report.total_disputed_amount_cents == 2000


def test_unknown_financial_impact(draft):

    report = InvestigationReport(
        invoice_id="INV-001",
        reconciliation_result_id="RESULT-001",
        reconciliation_status=ReconciliationStatus.REVIEW_REQUIRED,
        invoice_total_cents=10000,
        total_disputed_amount_cents=None,
        draft=draft,
    )

    assert report.total_disputed_amount_cents is None


def test_negative_disputed_amount(draft):

    with pytest.raises(ValidationError):

        InvestigationReport(
            invoice_id="INV-001",
            reconciliation_result_id="RESULT-001",
            reconciliation_status=ReconciliationStatus.EXCEPTION,
            invoice_total_cents=10000,
            total_disputed_amount_cents=-100,
            draft=draft,
        )


def test_report_json_round_trip(draft):

    report = InvestigationReport(
        invoice_id="INV-001",
        reconciliation_result_id="RESULT-001",
        reconciliation_status=ReconciliationStatus.EXCEPTION,
        invoice_total_cents=10000,
        total_disputed_amount_cents=2000,
        draft=draft,
    )

    restored = InvestigationReport.model_validate_json(
        report.model_dump_json()
    )

    assert restored == report