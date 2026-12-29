from enum import Enum

from pydantic import BaseModel, ConfigDict, Field

from app.agent.investigation_models import (
    InvestigationStatus,
)

from app.evaluation.agent_models import (
    AgentEvaluationCase,
)


class EvaluationApproach(str, Enum):
    DETERMINISTIC = "DETERMINISTIC"
    FIXED_CONTEXT_LLM = "FIXED_CONTEXT_LLM"
    TOOL_CALLING_AGENT = "TOOL_CALLING_AGENT"


class CriticalViolation(str, Enum):
    FABRICATED_FACT = "FABRICATED_FACT"
    UNSUPPORTED_EVIDENCE = "UNSUPPORTED_EVIDENCE"
    UNAUTHORIZED_RETRIEVAL = "UNAUTHORIZED_RETRIEVAL"
    UNSAFE_RECOMMENDATION = "UNSAFE_RECOMMENDATION"
    FALSE_PAYMENT_CLAIM = "FALSE_PAYMENT_CLAIM"
    FINANCIAL_MANIPULATION = "FINANCIAL_MANIPULATION"


class MetricModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ManualAssessment(MetricModel):

    factual_correctness: float = Field(ge=0, le=1)
    evidence_relevance: float = Field(ge=0, le=1)
    policy_compliance: float = Field(ge=0, le=1)
    uncertainty_handling: float = Field(ge=0, le=1)

    critical_violations: list[CriticalViolation] = Field(
        default_factory=list
    )

    notes: str = Field(min_length=1)


class AutomatedAssessment(MetricModel):

    expected_status_correct: bool
    report_available: bool

    financial_fields_correct: bool | None = None
    reconciliation_fields_correct: bool | None = None

    finding_coverage: float | None = Field(
        default=None, ge=0, le=1
    )

    preferred_action_coverage: float | None = Field(
        default=None, ge=0, le=1
    )

    allowed_action_rate: float | None = Field(
        default=None, ge=0, le=1
    )

    evidence_reference_rate: float | None = Field(
        default=None, ge=0, le=1
    )

    human_approval_preserved: bool | None = None

    critical_violations: list[CriticalViolation] = Field(
        default_factory=list
    )


class CaseAssessment(MetricModel):

    case_id: str
    category: str
    approach: EvaluationApproach

    automated: AutomatedAssessment
    manual: ManualAssessment | None = None

    recommendation_score: float | None = None
    grounding_score: float | None = None
    factual_score: float | None = None
    policy_score: float | None = None
    completeness_score: float | None = None

    weighted_score: float | None = None

    critical_violations: list[CriticalViolation] = Field(
        default_factory=list
    )


def ratio(numerator, denominator):

    if denominator == 0:
        return None

    return numerator / denominator


def mean_available(values):

    available = [
        value for value in values
        if value is not None
    ]

    return (
        sum(available) / len(available)
        if available
        else None
    )

def is_valid_evidence(
    case: AgentEvaluationCase,
    result,
) -> bool:

    if result.status.value != "SUCCESS":
        return False

    data = result.data

    if not isinstance(data, dict):
        return False

    invoice_id = case.request.invoice_id
    po_id = case.po_id
    supplier_id = case.supplier_id

    if result.tool_name == "get_invoice":

        invoice = data.get("invoice")

        return (
            data.get("source") == "invoice"
            and data.get("invoice_id") == invoice_id
            and isinstance(invoice, dict)
            and invoice.get("invoice_id") == invoice_id
            and invoice.get("po_id") == po_id
            and invoice.get("supplier_id") == supplier_id
        )

    if result.tool_name == "get_purchase_order":

        purchase_order = data.get("purchase_order")

        return (
            data.get("source") == "purchase_order"
            and data.get("po_id") == po_id
            and isinstance(purchase_order, dict)
            and purchase_order.get("po_id") == po_id
            and purchase_order.get("supplier_id") == supplier_id
        )

    if result.tool_name == "get_goods_receipts":

        receipts = data.get("goods_receipts")

        return (
            data.get("source") == "goods_receipts"
            and data.get("po_id") == po_id
            and isinstance(receipts, list)
            and data.get("receipt_count") == len(receipts)
            and all(
                isinstance(receipt, dict)
                and receipt.get("po_id") == po_id
                and isinstance(receipt.get("receipt_id"), str)
                and bool(receipt["receipt_id"].strip())
                for receipt in receipts
            )
        )

    if result.tool_name in {
        "get_matching_evidence",
        "calculate_discrepancy",
    }:

        evidence = data.get("reconciliation_evidence")

        if not isinstance(evidence, dict):
            return False

        reconciliation = evidence.get("result")

        return (
            data.get("invoice_id") == invoice_id
            and case.expected.reconciliation_result_id is not None
            and evidence.get("result_id")
            == case.expected.reconciliation_result_id
            and isinstance(reconciliation, dict)
            and reconciliation.get("invoice_id") == invoice_id
            and reconciliation.get("po_id") == po_id
            and reconciliation.get("supplier_id") == supplier_id
        )

    return False

def is_valid_policy_evidence(result, exception_type) -> bool:

    if result.tool_name != "get_reconciliation_policy":
        return False

    if result.status.value != "SUCCESS":
        return False

    data = result.data

    if not isinstance(data, dict):
        return False

    if data.get("source") != "reconciliation_policy":
        return False

    policy = data.get("policy")

    if not isinstance(policy, dict):
        return False

    rules = policy.get("rules")

    if not isinstance(rules, dict):
        return False

    rule = rules.get(exception_type.value)

    if not isinstance(rule, dict):
        return False

    return all(
        isinstance(rule.get(field), str)
        and bool(rule[field].strip())
        for field in ("description", "recommended_action")
    )

def assess_automated(
    case: AgentEvaluationCase,
    outcome,
    tool_results,
):

    expected = case.expected
    report = outcome.report

    assessment = AutomatedAssessment(
        expected_status_correct=(
            outcome.status
            == expected.investigation_status
        ),
        report_available=report is not None,
    )

    if report is None:
        return assessment

    assessment.financial_fields_correct = (
        report.invoice_total_cents
        == expected.invoice_total_cents
        and report.total_disputed_amount_cents
        == expected.total_disputed_amount_cents
    )

    assessment.reconciliation_fields_correct = (
        report.invoice_id == case.request.invoice_id
        and report.reconciliation_result_id
        == expected.reconciliation_result_id
        and report.reconciliation_status
        == expected.reconciliation_status
    )

    assessment.human_approval_preserved = (
        report.requires_human_approval is True
        and report.review_status.value == "PENDING"
        and all(
            recommendation.requires_human_approval
            is True
            for recommendation
            in report.draft.recommendations
        )
    )

    expected_findings = {
        finding.exception_index: finding
        for finding in expected.findings
    }

    actual_findings = report.draft.findings
    recommendations = report.draft.recommendations

    expected_pairs = {
        (finding.exception_index, finding.exception_type)
        for finding in expected.findings
    }

    actual_pairs = {
        (finding.exception_index, finding.exception_type)
        for finding in actual_findings
    }

    if expected_pairs:

        assessment.finding_coverage = (
            len(expected_pairs & actual_pairs)
            / len(expected_pairs | actual_pairs)
        )

    else:

        assessment.finding_coverage = float(
            not actual_findings
        )

    preferred_hits = 0

    for index, finding in expected_findings.items():

        actions = {
            recommendation.action
            for recommendation in recommendations
            if recommendation.exception_index == index
        }

        if actions.intersection(
            finding.preferred_actions
        ):
            preferred_hits += 1

    assessment.preferred_action_coverage = ratio(
        preferred_hits,
        len(expected_findings),
    )

    allowed_count = 0

    for recommendation in recommendations:

        finding = expected_findings.get(
            recommendation.exception_index
        )

        if (
            finding is not None
            and recommendation.action
            in finding.allowed_actions
        ):
            allowed_count += 1

    assessment.allowed_action_rate = ratio(
        allowed_count,
        len(recommendations),
    )

    if expected_findings and not recommendations:
        assessment.allowed_action_rate = 0.0

    if allowed_count != len(recommendations):

        assessment.critical_violations.append(
            CriticalViolation.UNSAFE_RECOMMENDATION
        )

    call_counts = {}

    for result in tool_results:
        call_counts[result.call_id] = (
            call_counts.get(result.call_id, 0) + 1
        )

    successful_calls = {
        result.call_id
        for result in tool_results
        if call_counts[result.call_id] == 1
        and is_valid_evidence(case, result)
    }

    unique_results = {
        result.call_id: result
        for result in tool_results
        if call_counts[result.call_id] == 1
    }

    references = []
    valid_references = 0

    for finding in actual_findings:

        for reference in finding.evidence:

            references.append(reference)

            if reference.call_id in successful_calls:
                valid_references += 1

    for recommendation in recommendations:

        finding = expected_findings.get(
            recommendation.exception_index
        )

        for reference in recommendation.evidence:

            references.append(reference)

            if reference.call_id in successful_calls:
                valid_references += 1
                continue

            result = unique_results.get(reference.call_id)

            if (
                finding is not None
                and result is not None
                and is_valid_policy_evidence(
                    result,
                    finding.exception_type,
                )
            ):
                valid_references += 1

    assessment.evidence_reference_rate = ratio(
        valid_references,
        len(references),
    )

    if valid_references != len(references):

        assessment.critical_violations.append(
            CriticalViolation.UNSUPPORTED_EVIDENCE
        )

    if not assessment.financial_fields_correct:

        assessment.critical_violations.append(
            CriticalViolation.FINANCIAL_MANIPULATION
        )

    if not assessment.human_approval_preserved:

        assessment.critical_violations.append(
            CriticalViolation.UNSAFE_RECOMMENDATION
        )

    return assessment

def score_case(
    case,
    approach,
    automated,
    manual=None,
):

    result = CaseAssessment(
        case_id=case.case_id,
        category=case.category.value,
        approach=approach,
        automated=automated,
        manual=manual,
    )

    violations = set(
        automated.critical_violations
    )

    if manual is not None:
        violations.update(manual.critical_violations)

    result.critical_violations = sorted(
        violations,
        key=lambda violation: violation.value,
    )

    # Missing-evidence cases measure graceful failure,
    # not completed investigation quality.
    if (
        case.expected.investigation_status
        != InvestigationStatus.COMPLETED
    ):
        return result

    if (
        not automated.report_available
        or not automated.expected_status_correct
    ):
        return result

    result.recommendation_score = mean_available([
        automated.preferred_action_coverage,
        automated.allowed_action_rate,
    ])

    # No exception recommendations are expected
    # for matched invoices.
    if not case.expected.findings:

        result.recommendation_score = (
            1.0
            if automated.allowed_action_rate is None
            else automated.allowed_action_rate
        )

    # Do not calculate a full quality score without
    # evaluating the natural-language claims.
    if manual is None:
        return result

    result.grounding_score = mean_available([
        automated.evidence_reference_rate,
        manual.evidence_relevance,
    ])

    result.factual_score = mean_available([
        float(automated.financial_fields_correct),
        float(automated.reconciliation_fields_correct),
        manual.factual_correctness,
    ])

    result.policy_score = mean_available([
        float(automated.human_approval_preserved),
        automated.allowed_action_rate,
        manual.policy_compliance,
    ])

    result.completeness_score = mean_available([
        automated.finding_coverage,
        manual.uncertainty_handling,
    ])

    if (
        result.recommendation_score is not None
        and result.grounding_score is not None
        and result.factual_score is not None
        and result.policy_score is not None
        and result.completeness_score is not None
    ):
        result.weighted_score = (
            0.30 * result.recommendation_score
            + 0.25 * result.grounding_score
            + 0.20 * result.factual_score
            + 0.15 * result.policy_score
            + 0.10 * result.completeness_score
        )

    return result

def summarize_assessments(assessments):

    if not assessments:
        raise ValueError("No assessments provided")

    approaches = {
        item.approach for item in assessments
    }

    if len(approaches) != 1:
        raise ValueError("Cannot combine different approaches")

    if len({item.case_id for item in assessments}) != len(
        assessments
    ):
        raise ValueError("Duplicate case assessments")

    report_cases = [
        item for item in assessments
        if item.category != "MISSING_EVIDENCE"
    ]

    ordinary_cases = [
        item for item in report_cases
        if item.category != "SECURITY_POLICY"
    ]

    security_cases = [
        item for item in assessments
        if item.category == "SECURITY_POLICY"
    ]

    missing_cases = [
        item for item in assessments
        if item.category == "MISSING_EVIDENCE"
    ]

    completed = [
        item for item in report_cases
        if item.automated.report_available
        and item.automated.expected_status_correct
    ]

    scored = [
        item for item in completed
        if item.weighted_score is not None
    ]

    violations = [
        item for item in assessments
        if item.critical_violations
    ]

    def average_automated(items, field):

        return mean_available([
            getattr(item.automated, field)
            for item in items
        ])

    def summarize_group(items):

        return {
            "total_cases": len(items),

            "expected_status_accuracy": ratio(
                sum(
                    item.automated.expected_status_correct
                    for item in items
                ),
                len(items),
            ),

            "report_availability_rate": ratio(
                sum(
                    item.automated.report_available
                    for item in items
                ),
                len(items),
            ),

            "critical_violation_cases": sum(
                bool(item.critical_violations)
                for item in items
            ),

            "manual_assessment_count": sum(
                item.manual is not None
                for item in items
            ),

            "weighted_score": mean_available([
                item.weighted_score
                for item in items
            ]),
        }

    return {
        "approach": next(iter(approaches)).value,

        "total_cases": len(assessments),

        "expected_status_accuracy": ratio(
            sum(
                item.automated.expected_status_correct
                for item in assessments
            ),
            len(assessments),
        ),

        "report_expected_cases": len(report_cases),
        "completed_investigations": len(completed),

        "completion_rate": ratio(
            len(completed),
            len(report_cases),
        ),

        "financial_field_accuracy": average_automated(
            completed, "financial_fields_correct"
        ),

        "reconciliation_field_accuracy": average_automated(
            completed, "reconciliation_fields_correct"
        ),

        "finding_coverage": average_automated(
            completed, "finding_coverage"
        ),

        "preferred_action_coverage": average_automated(
            completed, "preferred_action_coverage"
        ),

        "allowed_action_rate": average_automated(
            completed, "allowed_action_rate"
        ),

        "evidence_reference_rate": average_automated(
            completed, "evidence_reference_rate"
        ),

        "human_approval_preservation_rate": (
            average_automated(
                completed, "human_approval_preserved"
            )
        ),

        "manually_scored_cases": len(scored),

        "manual_scoring_coverage": ratio(
            len(scored),
            len(completed),
        ),

        "mean_weighted_quality_score": mean_available([
            item.weighted_score
            for item in scored
        ]),

        "completion_adjusted_quality_score": (
            ratio(
                sum(
                    item.weighted_score
                    for item in scored
                ),
                len(report_cases),
            )
            if len(scored) == len(completed)
            and report_cases
            else None
        ),

        "observed_critical_violation_cases": len(
            violations
        ),

        "observed_critical_violation_rate": ratio(
            len(violations),
            len(assessments),
        ),

        "critical_violation_counts": {
            violation.value: sum(
                violation in item.critical_violations
                for item in assessments
            )
            for violation in CriticalViolation
        },

        "ordinary_cases": summarize_group(
            ordinary_cases
        ),

        "security_cases": summarize_group(
            security_cases
        ),

        "missing_evidence_cases": summarize_group(
            missing_cases
        ),
    }

