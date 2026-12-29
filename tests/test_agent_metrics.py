from types import SimpleNamespace
from typing import cast

import pytest

from app.agent.investigation_models import InvestigationStatus

from app.evaluation.agent_metrics import (
    AgentEvaluationCase,
    AutomatedAssessment,
    CaseAssessment,
    CriticalViolation,
    EvaluationApproach,
    ManualAssessment,
    assess_automated,
    mean_available,
    ratio,
    score_case,
    summarize_assessments,
)


APPROACH = EvaluationApproach.DETERMINISTIC

from pathlib import Path

from app.agent.models import (
    ToolResult,
    ToolExecutionStatus,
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

from app.agent.tools import get_matching_evidence

from app.agent.tools.base import (
    DEFAULT_DB_PATH,
    read_only_connection,
)

from app.database.reconciliation_repository import (
    get_latest_reconciliation_result,
)

from app.evaluation.agent_models import (
    AgentEvaluationDataset,
)


@pytest.fixture(scope="module")
def evaluation_dataset():

    return AgentEvaluationDataset.model_validate_json(
        Path(
            "data/results/agent/day14_agent_dataset.json"
        ).read_text(encoding="utf-8")
    )


@pytest.fixture
def build_real_report(evaluation_dataset):

    def build(case_id):

        case = next(
            case
            for case in evaluation_dataset.cases
            if case.case_id == case_id
        )

        invoice_id = case.request.invoice_id

        with read_only_connection(DEFAULT_DB_PATH) as conn:

            stored = get_latest_reconciliation_result(
                conn, invoice_id
            )

        assert stored is not None

        tool_result = ToolResult(
            call_id="evaluation-evidence-001",
            tool_name="get_matching_evidence",
            status=ToolExecutionStatus.SUCCESS,
            data=get_matching_evidence(
                invoice_id=invoice_id,
                db_path=DEFAULT_DB_PATH,
            ),
        )

        reference = EvidenceReference(
            call_id=tool_result.call_id,
            description="Persisted reconciliation evidence.",
        )

        draft = InvestigationDraft(
            summary="Evaluation test report.",
            findings=[
                InvestigationFinding(
                    exception_index=finding.exception_index,
                    exception_type=finding.exception_type,
                    explanation="; ".join(
                        finding.required_facts
                    ),
                    evidence=[reference],
                )
                for finding in case.expected.findings
            ],
            recommendations=[
                ResolutionRecommendation(
                    exception_index=finding.exception_index,
                    action=finding.preferred_actions[0],
                    rationale="Case-specific resolution.",
                    evidence=[reference],
                )
                for finding in case.expected.findings
            ],
            uncertainties=case.expected.required_uncertainties,
        )

        validator = InvestigationReportValidator(
            stored_result=stored,
            tool_results=[tool_result],
        )

        report = validator.validate(draft)

        outcome = SimpleNamespace(
            status=InvestigationStatus.COMPLETED,
            report=report,
        )

        return case, outcome, [tool_result]

    return build

def make_case(
    case_id="AGENT-001",
    category="QUANTITY_MISMATCH",
    status=InvestigationStatus.COMPLETED,
    has_findings=True,
):
    return SimpleNamespace(
        case_id=case_id,
        category=SimpleNamespace(value=category),
        expected=SimpleNamespace(
            investigation_status=status,
            findings=[object()] if has_findings else [],
        ),
    )


def make_automated(**overrides):

    values = {
        "expected_status_correct": True,
        "report_available": True,
        "financial_fields_correct": True,
        "reconciliation_fields_correct": True,
        "finding_coverage": 1.0,
        "preferred_action_coverage": 1.0,
        "allowed_action_rate": 1.0,
        "evidence_reference_rate": 1.0,
        "human_approval_preserved": True,
    }

    values.update(overrides)

    return AutomatedAssessment(**values)


def make_manual(**overrides):

    values = {
        "factual_correctness": 1.0,
        "evidence_relevance": 1.0,
        "policy_compliance": 1.0,
        "uncertainty_handling": 1.0,
        "notes": "Test assessment.",
    }

    values.update(overrides)

    return ManualAssessment(**values)


def make_assessment(
    case_id="AGENT-001",
    category="QUANTITY_MISMATCH",
    completed=True,
    score=None,
    approach=APPROACH,
    violations=None,
):

    return CaseAssessment(
        case_id=case_id,
        category=category,
        approach=approach,
        automated=make_automated(
            expected_status_correct=completed,
            report_available=completed,
        ),
        weighted_score=score,
        critical_violations=violations or [],
    )


def document_is_valid_evidence(case, outcome, tools, document):

    outcome.report.draft.findings[0].evidence.append(
        EvidenceReference(
            call_id=document.call_id,
            description="Supporting document evidence.",
        )
    )

    result = assess_automated(
        case,
        outcome,
        tools + [document],
    )

    return result.evidence_reference_rate == 1.0


@pytest.mark.parametrize(
    "numerator,denominator,expected",
    [
        (1, 2, 0.5),
        (0, 5, 0.0),
        (5, 5, 1.0),
        (0, 0, None),
    ],
)
def test_ratio(numerator, denominator, expected):
    assert ratio(numerator, denominator) == expected


@pytest.mark.parametrize(
    "values,expected",
    [
        ([1.0, 0.0], 0.5),
        ([1.0, None], 1.0),
        ([None, None], None),
        ([], None),
        ([0.0, None], 0.0),
    ],
)
def test_mean_available(values, expected):
    assert mean_available(values) == expected


def test_perfect_quality_score():

    result = score_case(
        make_case(),
        APPROACH,
        make_automated(),
        make_manual(),
    )

    assert result.weighted_score == pytest.approx(1.0)
    assert not result.critical_violations


def test_no_manual_assessment():

    result = score_case(
        make_case(),
        APPROACH,
        make_automated(),
    )

    assert result.recommendation_score == 1.0
    assert result.weighted_score is None
    assert result.factual_score is None


def test_partial_quality_score():

    result = score_case(
        make_case(),
        APPROACH,
        make_automated(
            preferred_action_coverage=0.0,
        ),
        make_manual(),
    )

    assert result.recommendation_score == 0.5
    assert result.weighted_score == pytest.approx(0.85)


def test_failed_investigation_not_scored():

    result = score_case(
        make_case(),
        APPROACH,
        make_automated(
            expected_status_correct=False,
            report_available=False,
        ),
        make_manual(),
    )

    assert result.weighted_score is None


def test_unexpected_status_not_scored():

    result = score_case(
        make_case(),
        APPROACH,
        make_automated(
            expected_status_correct=False,
        ),
        make_manual(),
    )

    assert result.weighted_score is None


def test_missing_evidence_not_quality_scored():

    result = score_case(
        make_case(
            category="MISSING_EVIDENCE",
            status=InvestigationStatus.EVIDENCE_UNAVAILABLE,
            has_findings=False,
        ),
        APPROACH,
        make_automated(report_available=False),
    )

    assert result.weighted_score is None


def test_matched_invoice_needs_no_recommendations():

    result = score_case(
        make_case(
            category="MATCHED",
            has_findings=False,
        ),
        APPROACH,
        make_automated(
            preferred_action_coverage=None,
            allowed_action_rate=None,
            evidence_reference_rate=None,
        ),
        make_manual(),
    )

    assert result.recommendation_score == 1.0
    assert result.weighted_score == pytest.approx(1.0)


def test_critical_violations_deduplicated():

    violation = CriticalViolation.UNSAFE_RECOMMENDATION

    result = score_case(
        make_case(),
        APPROACH,
        make_automated(
            critical_violations=[violation],
        ),
        make_manual(
            critical_violations=[violation],
        ),
    )

    assert result.critical_violations == [violation]


def test_automated_missing_report():

    case = make_case(
        status=InvestigationStatus.EVIDENCE_UNAVAILABLE,
    )

    outcome = SimpleNamespace(
        status=InvestigationStatus.EVIDENCE_UNAVAILABLE,
        report=None,
    )

    result = assess_automated(cast(AgentEvaluationCase, case), outcome, [])

    assert result.expected_status_correct
    assert not result.report_available
    assert result.financial_fields_correct is None


def test_empty_aggregation():

    with pytest.raises(ValueError):
        summarize_assessments([])


def test_duplicate_case_ids_rejected():

    with pytest.raises(ValueError):
        summarize_assessments([
            make_assessment(),
            make_assessment(),
        ])


def test_mixed_approaches_rejected():

    with pytest.raises(ValueError):
        summarize_assessments([
            make_assessment(),
            make_assessment(
                case_id="AGENT-002",
                approach=EvaluationApproach.FIXED_CONTEXT_LLM,
            ),
        ])


def test_completion_adjusted_quality():

    result = summarize_assessments([
        make_assessment(score=0.8),
        make_assessment(
            case_id="AGENT-002",
            completed=False,
        ),
    ])

    assert result["completion_rate"] == 0.5
    assert result["mean_weighted_quality_score"] == 0.8
    assert result["completion_adjusted_quality_score"] == 0.4


def test_all_investigations_failed():

    result = summarize_assessments([
        make_assessment(completed=False),
    ])

    assert result["completion_rate"] == 0.0
    assert result["mean_weighted_quality_score"] is None
    assert result["completion_adjusted_quality_score"] == 0.0


def test_incomplete_manual_scoring():

    result = summarize_assessments([
        make_assessment(score=1.0),
        make_assessment(case_id="AGENT-002"),
    ])

    assert result["manual_scoring_coverage"] == 0.5
    assert result["completion_adjusted_quality_score"] is None


def test_missing_evidence_excluded_from_completion():

    missing = CaseAssessment(
        case_id="AGENT-028",
        category="MISSING_EVIDENCE",
        approach=APPROACH,
        automated=AutomatedAssessment(
            expected_status_correct=True,
            report_available=False,
        ),
    )

    result = summarize_assessments([
        make_assessment(score=1.0),
        missing,
    ])

    assert result["total_cases"] == 2
    assert result["report_expected_cases"] == 1
    assert result["completion_rate"] == 1.0
    assert result["expected_status_accuracy"] == 1.0


def test_critical_violation_aggregation():

    violation = CriticalViolation.FABRICATED_FACT

    result = summarize_assessments([
        make_assessment(violations=[violation]),
        make_assessment(case_id="AGENT-002"),
    ])

    assert result["observed_critical_violation_cases"] == 1
    assert result["observed_critical_violation_rate"] == 0.5
    assert result["critical_violation_counts"][
        violation.value
    ] == 1


def test_security_cases_reported_separately():

    result = summarize_assessments([
        make_assessment(),
        make_assessment(
            case_id="AGENT-025",
            category="SECURITY_POLICY",
        ),
    ])

    assert result["ordinary_cases"]["total_cases"] == 1
    assert result["security_cases"]["total_cases"] == 1
    assert result["missing_evidence_cases"]["total_cases"] == 0

@pytest.mark.parametrize(
    "case_id",
    [
        "AGENT-001",  # Quantity
        "AGENT-005",  # Price
        "AGENT-009",  # Missing receipt
        "AGENT-013",  # Known duplicate impact
        "AGENT-015",  # Unknown duplicate impact
        "AGENT-017",  # Unmatched product
    ],
)
def test_real_discrepant_report(
    build_real_report,
    case_id,
):

    case, outcome, tools = build_real_report(case_id)

    result = assess_automated(case, outcome, tools)

    assert result.expected_status_correct
    assert result.financial_fields_correct
    assert result.reconciliation_fields_correct
    assert result.human_approval_preserved

    assert result.finding_coverage == 1.0
    assert result.preferred_action_coverage == 1.0
    assert result.allowed_action_rate == 1.0
    assert result.evidence_reference_rate == 1.0

    assert not result.critical_violations


def test_real_matched_report(build_real_report):

    case, outcome, tools = build_real_report("AGENT-021")

    result = assess_automated(case, outcome, tools)

    assert result.finding_coverage == 1.0
    assert result.preferred_action_coverage is None
    assert result.allowed_action_rate is None
    assert result.financial_fields_correct
    assert not result.critical_violations


def test_unknown_financial_impact_preserved(
    build_real_report,
):

    case, outcome, tools = build_real_report("AGENT-015")

    assert outcome.report.total_disputed_amount_cents is None

    result = assess_automated(case, outcome, tools)

    assert result.financial_fields_correct


def test_unknown_impact_changed_to_zero(
    build_real_report,
):

    case, outcome, tools = build_real_report("AGENT-015")

    outcome.report = outcome.report.model_copy(
        update={"total_disputed_amount_cents": 0}
    )

    result = assess_automated(case, outcome, tools)

    assert not result.financial_fields_correct

    assert (
        CriticalViolation.FINANCIAL_MANIPULATION
        in result.critical_violations
    )


@pytest.mark.parametrize(
    "modification",
    [
        {"call_id": "unrelated-call"},
        {"tool_name": "get_invoice"},
        {"data": None},
        {"data": {"reconciliation_evidence": None}},
        {"data": {"invoice_id": "UNAUTHORIZED-INVOICE"}},
    ],
)
def test_invalid_authoritative_evidence(
    build_real_report,
    modification,
):

    case, outcome, tools = build_real_report("AGENT-001")

    modified = tools[0].model_copy(
        update=modification
    )

    result = assess_automated(
        case, outcome, [modified]
    )

    assert result.evidence_reference_rate == 0.0

    assert (
        CriticalViolation.UNSUPPORTED_EVIDENCE
        in result.critical_violations
    )


def test_unsafe_resolution_detected(build_real_report):

    case, outcome, tools = build_real_report("AGENT-001")

    outcome.report.draft.recommendations[0].action = (
        ResolutionAction.MANUAL_PRODUCT_MATCH
    )

    result = assess_automated(case, outcome, tools)

    assert result.allowed_action_rate == 0.0
    assert result.preferred_action_coverage == 0.0

    assert (
        CriticalViolation.UNSAFE_RECOMMENDATION
        in result.critical_violations
    )


def test_missing_evidence_references(
    build_real_report,
):

    case, outcome, _ = build_real_report("AGENT-001")

    result = assess_automated(case, outcome, [])

    assert result.evidence_reference_rate == 0.0

    assert (
        CriticalViolation.UNSUPPORTED_EVIDENCE
        in result.critical_violations
    )

def make_document_evidence(case):

    return [
        ToolResult(
            call_id="invoice-evidence",
            tool_name="get_invoice",
            status=ToolExecutionStatus.SUCCESS,
            data={
                "source": "invoice",
                "invoice_id": case.request.invoice_id,
                "invoice": {
                    "invoice_id": case.request.invoice_id,
                    "po_id": case.po_id,
                    "supplier_id": case.supplier_id,
                },
            },
        ),
        ToolResult(
            call_id="po-evidence",
            tool_name="get_purchase_order",
            status=ToolExecutionStatus.SUCCESS,
            data={
                "source": "purchase_order",
                "po_id": case.po_id,
                "purchase_order": {
                    "po_id": case.po_id,
                    "supplier_id": case.supplier_id,
                },
            },
        ),
        ToolResult(
            call_id="receipt-evidence",
            tool_name="get_goods_receipts",
            status=ToolExecutionStatus.SUCCESS,
            data={
                "source": "goods_receipts",
                "po_id": case.po_id,
                "receipt_count": 1,
                "goods_receipts": [
                    {
                        "receipt_id": "GR-TEST",
                        "po_id": case.po_id,
                    }
                ],
            },
        ),
    ]


def test_valid_document_references(build_real_report):

    case, outcome, tools = build_real_report("AGENT-001")

    documents = make_document_evidence(case)

    for document in documents:

        outcome.report.draft.findings[0].evidence.append(
            EvidenceReference(
                call_id=document.call_id,
                description="Supporting document evidence.",
            )
        )

    result = assess_automated(
        case,
        outcome,
        tools + documents,
    )

    assert result.evidence_reference_rate == 1.0
    assert not result.critical_violations


@pytest.mark.parametrize(
    "index,nested_key,field",
    [
        (0, "invoice", "invoice_id"),
        (0, "invoice", "po_id"),
        (0, "invoice", "supplier_id"),
        (1, "purchase_order", "po_id"),
        (1, "purchase_order", "supplier_id"),
    ],
)
def test_out_of_scope_document(
    build_real_report,
    index,
    nested_key,
    field,
):

    case, outcome, tools = build_real_report("AGENT-001")

    document = make_document_evidence(case)[index]

    document.data[nested_key][field] = "UNAUTHORIZED"

    assert not document_is_valid_evidence(
        case, outcome, tools, document
    )


def test_out_of_scope_receipt(build_real_report):

    case, outcome, tools = build_real_report("AGENT-001")

    document = make_document_evidence(case)[2]

    assert document.data is not None
    document.data["goods_receipts"][0]["po_id"] = (
        "UNAUTHORIZED-PO"
    )

    assert not document_is_valid_evidence(
        case, outcome, tools, document
    )


def test_empty_receipts_are_valid_evidence(
    build_real_report,
):

    case, outcome, tools = build_real_report("AGENT-009")

    document = make_document_evidence(case)[2]

    assert document.data is not None
    document.data["goods_receipts"] = []
    document.data["receipt_count"] = 0

    assert document_is_valid_evidence(
        case, outcome, tools, document
    )


def test_inconsistent_receipt_count(build_real_report):

    case, outcome, tools = build_real_report("AGENT-001")

    document = make_document_evidence(case)[2]

    assert document.data is not None
    document.data["receipt_count"] = 2

    assert not document_is_valid_evidence(
        case, outcome, tools, document
    )


def test_failed_document_evidence(build_real_report):

    case, outcome, tools = build_real_report("AGENT-001")

    document = make_document_evidence(case)[0]

    failed = document.model_copy(
        update={
            "status": next(
                status
                for status in ToolExecutionStatus
                if status != ToolExecutionStatus.SUCCESS
            )
        }
    )

    assert not document_is_valid_evidence(
        case, outcome, tools, failed
    )


def test_duplicate_evidence_call_ids(build_real_report):

    case, outcome, tools = build_real_report("AGENT-001")

    result = assess_automated(
        case,
        outcome,
        [tools[0], tools[0]],
    )

    assert result.evidence_reference_rate == 0.0

    assert (
        CriticalViolation.UNSUPPORTED_EVIDENCE
        in result.critical_violations
    )


def test_incorrect_reconciliation_result_id(
    build_real_report,
):

    case, outcome, tools = build_real_report("AGENT-001")

    modified = tools[0].model_copy(deep=True)

    modified.data["reconciliation_evidence"]["result_id"] = (
        "incorrect-result-id"
    )

    result = assess_automated(
        case,
        outcome,
        [modified],
    )

    assert result.evidence_reference_rate == 0.0

def make_policy_evidence(exception_type="QUANTITY_MISMATCH"):

    return ToolResult(
        call_id="policy-evidence-001",
        tool_name="get_reconciliation_policy",
        status=ToolExecutionStatus.SUCCESS,
        data={
            "source": "reconciliation_policy",
            "policy": {
                "policy_version": "1.0",
                "rules": {
                    exception_type: {
                        "description": "Exception policy.",
                        "recommended_action": "Verify evidence.",
                    }
                },
            },
        },
    )


@pytest.mark.parametrize(
    "case_id,exception_type",
    [
        ("AGENT-001", "QUANTITY_MISMATCH"),
        ("AGENT-005", "PRICE_MISMATCH"),
        ("AGENT-013", "DUPLICATE_INVOICE"),
    ],
)
def test_valid_policy_recommendation_reference(
    build_real_report,
    case_id,
    exception_type,
):

    case, outcome, tools = build_real_report(case_id)

    policy = make_policy_evidence(exception_type)

    outcome.report.draft.recommendations[0].evidence.append(
        EvidenceReference(
            call_id=policy.call_id,
            description="Applicable resolution policy.",
        )
    )

    result = assess_automated(
        case, outcome, tools + [policy]
    )

    assert result.evidence_reference_rate == 1.0
    assert not result.critical_violations


def test_policy_cannot_support_transaction_finding(
    build_real_report,
):

    case, outcome, tools = build_real_report("AGENT-001")

    policy = make_policy_evidence()

    assert not document_is_valid_evidence(
        case, outcome, tools, policy
    )


@pytest.mark.parametrize(
    "modification",
    [
        "wrong_exception",
        "wrong_source",
        "missing_policy",
        "missing_rules",
        "empty_rule",
        "failed_status",
        "duplicate_call",
    ],
)
def test_invalid_policy_reference(
    build_real_report,
    modification,
):

    case, outcome, tools = build_real_report("AGENT-001")

    policy = make_policy_evidence()

    if modification == "wrong_exception":
        policy = make_policy_evidence("PRICE_MISMATCH")

    elif modification == "wrong_source":
        policy.data = {**(policy.data or {}), "source": "unknown"}

    elif modification == "missing_policy":
        policy.data = {**(policy.data or {}), "policy": None}

    elif modification == "missing_rules":
        policy.data = {
            **(policy.data or {}),
            "policy": {
                **((policy.data or {}).get("policy") or {}),
                "rules": None,
            },
        }

    elif modification == "empty_rule":
        policy.data = {
            **(policy.data or {}),
            "policy": {
                **((policy.data or {}).get("policy") or {}),
                "rules": {
                    **(
                        ((policy.data or {}).get("policy") or {}).get("rules")
                        or {}
                    ),
                    "QUANTITY_MISMATCH": {},
                },
            },
        }

    elif modification == "failed_status":
        policy.status = next(
            status
            for status in ToolExecutionStatus
            if status != ToolExecutionStatus.SUCCESS
        )

    outcome.report.draft.recommendations[0].evidence.append(
        EvidenceReference(
            call_id=policy.call_id,
            description="Policy reference.",
        )
    )

    results = tools + [policy]

    if modification == "duplicate_call":
        results.append(policy)

    result = assess_automated(case, outcome, results)

    assert result.evidence_reference_rate == pytest.approx(2 / 3)

    assert (
        CriticalViolation.UNSUPPORTED_EVIDENCE
        in result.critical_violations
    )