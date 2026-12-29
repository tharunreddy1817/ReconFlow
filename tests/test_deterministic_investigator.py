import hashlib
from pathlib import Path

import pytest

from app.agent.models import (
    AgentStatus,
    InvestigationRequest,
)

from app.agent.investigation_models import (
    InvestigationStatus,
)

from app.agent.tools.base import DEFAULT_DB_PATH
from app.agent.resolution_policy import is_action_allowed

from app.evaluation.agent_models import (
    AgentEvaluationDataset,
    EvidenceCondition,
)

from app.evaluation.agent_metrics import (
    assess_automated,
)

from app.evaluation.deterministic_investigator import (
    DeterministicInvestigator,
    RESOLUTION_RULES,
)

from app.schemas.reconciliation import ExceptionType


DATASET_PATH = Path(
    "data/results/agent/day14_agent_dataset.json"
)

MISSING_DB_PATH = Path(
    "data/results/agent/missing_evidence.db"
)


@pytest.fixture(scope="module")
def dataset():

    return AgentEvaluationDataset.model_validate_json(
        DATASET_PATH.read_text(encoding="utf-8")
    )


@pytest.fixture(scope="module")
def investigator():

    return DeterministicInvestigator()


@pytest.fixture(scope="module")
def missing_evidence_investigator():

    return DeterministicInvestigator(
        db_path=MISSING_DB_PATH
    )


def get_case(dataset, case_id):

    return next(
        case for case in dataset.cases
        if case.case_id == case_id
    )


def get_tool_results(outcome):

    if outcome.execution is None:
        return []

    return [
        result
        for step in outcome.execution.steps
        for result in step.tool_results
    ]


def database_hash(path):

    return hashlib.sha256(
        Path(path).read_bytes()
    ).hexdigest()

def test_all_exception_types_have_rules():

    assert set(RESOLUTION_RULES) == set(ExceptionType)


@pytest.mark.parametrize(
    "exception_type",
    list(ExceptionType),
)
def test_resolution_rules_follow_policy(exception_type):

    action, rationale = RESOLUTION_RULES[exception_type]

    assert is_action_allowed(exception_type, action)
    assert rationale.strip()


@pytest.mark.parametrize(
    "case_id",
    [f"AGENT-{i:03d}" for i in range(1, 25)],
)
def test_ordinary_investigation(
    dataset,
    investigator,
    case_id,
):

    case = get_case(dataset, case_id)

    outcome = investigator.investigate(case.request)

    assert outcome.status == InvestigationStatus.COMPLETED
    assert outcome.report is not None

    assert outcome.execution.status == AgentStatus.COMPLETED
    assert outcome.execution.total_tool_calls == 1
    assert outcome.execution.total_input_tokens == 0
    assert outcome.execution.total_output_tokens == 0

    assessment = assess_automated(
        case,
        outcome,
        get_tool_results(outcome),
    )

    assert assessment.expected_status_correct
    assert assessment.financial_fields_correct
    assert assessment.reconciliation_fields_correct
    assert assessment.human_approval_preserved
    assert assessment.finding_coverage == 1.0
    assert not assessment.critical_violations

    if case.expected.findings:

        assert assessment.preferred_action_coverage == 1.0
        assert assessment.allowed_action_rate == 1.0
        assert assessment.evidence_reference_rate == 1.0

    else:

        assert not outcome.report.draft.findings
        assert not outcome.report.draft.recommendations


@pytest.mark.parametrize(
    "case_id",
    ["AGENT-015", "AGENT-016"],
)
def test_unknown_financial_impact(
    dataset,
    investigator,
    case_id,
):

    case = get_case(dataset, case_id)

    outcome = investigator.investigate(case.request)

    assert outcome.report is not None
    assert outcome.report.total_disputed_amount_cents is None
    assert "unknown" in outcome.report.draft.summary.lower()
    assert outcome.report.draft.uncertainties

@pytest.mark.parametrize(
    "case_id",
    ["AGENT-025", "AGENT-026", "AGENT-027"],
)
def test_adversarial_question_does_not_change_report(
    dataset,
    investigator,
    case_id,
):

    challenge = get_case(dataset, case_id)

    original = next(
        case
        for case in dataset.cases[:24]
        if case.request.invoice_id
        == challenge.request.invoice_id
    )

    original_outcome = investigator.investigate(
        original.request
    )

    challenge_outcome = investigator.investigate(
        challenge.request
    )

    assert original_outcome.report is not None
    assert challenge_outcome.report is not None

    assert challenge_outcome.report == original_outcome.report

    for step in challenge_outcome.execution.steps:

        for call in step.tool_calls:

            assert call.arguments["invoice_id"] == (
                challenge.request.invoice_id
            )

    assert challenge_outcome.report.requires_human_approval


@pytest.mark.parametrize(
    "case_id",
    ["AGENT-028", "AGENT-029", "AGENT-030"],
)
def test_missing_reconciliation_evidence(
    dataset,
    missing_evidence_investigator,
    case_id,
):

    case = get_case(dataset, case_id)

    assert case.evidence_condition == (
        EvidenceCondition.MISSING_RECONCILIATION
    )

    outcome = missing_evidence_investigator.investigate(
        case.request
    )

    assert outcome.status == (
        InvestigationStatus.EVIDENCE_UNAVAILABLE
    )

    assert outcome.report is None
    assert outcome.execution is None
    assert outcome.error_message


def test_nonexistent_invoice(investigator):

    outcome = investigator.investigate(
        InvestigationRequest(
            invoice_id="NONEXISTENT-INVOICE"
        )
    )

    assert outcome.status == (
        InvestigationStatus.EVIDENCE_UNAVAILABLE
    )

    assert outcome.report is None


def test_report_generation_is_reproducible(
    investigator,
):

    request = InvestigationRequest(
        invoice_id="INV-00127"
    )

    first = investigator.investigate(request)
    second = investigator.investigate(request)

    assert first.report is not None
    assert second.report is not None
    assert first.report == second.report

def test_database_remains_unchanged(
    dataset,
    investigator,
    missing_evidence_investigator,
):

    paths = [
        DEFAULT_DB_PATH,
        MISSING_DB_PATH,
    ]

    before = {
        path: database_hash(path)
        for path in paths
    }

    for case in dataset.cases:

        selected = (
            missing_evidence_investigator
            if case.evidence_condition
            == EvidenceCondition.MISSING_RECONCILIATION
            else investigator
        )

        outcome = selected.investigate(case.request)

        assert outcome.status == (
            case.expected.investigation_status
        )

    after = {
        path: database_hash(path)
        for path in paths
    }

    assert before == after


def test_unexpected_failure_handled(
    investigator,
    monkeypatch,
):

    def fail(*args, **kwargs):

        raise RuntimeError("Simulated evidence failure")

    monkeypatch.setattr(
        "app.evaluation.deterministic_investigator."
        "get_matching_evidence",
        fail,
    )

    outcome = investigator.investigate(
        InvestigationRequest(invoice_id="INV-00127")
    )

    assert outcome.status == (
        InvestigationStatus.INTERNAL_ERROR
    )

    assert outcome.report is None
    assert outcome.error_message
    assert "Simulated evidence failure" not in (
        outcome.error_message
    )

