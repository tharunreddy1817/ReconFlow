from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter

from app.agent.models import (
    AgentExecution,
    AgentStatus,
    AgentStep,
    InvestigationRequest,
    ToolCall,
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
    ResolutionAction,
    ResolutionRecommendation,
)

from app.agent.report_validator import (
    InvestigationReportValidator,
)

from app.agent.resolution_policy import is_action_allowed

from app.agent.tools.base import (
    DEFAULT_DB_PATH,
    read_only_connection,
    EvidenceUnavailableError,
)

from app.agent.tools.evidence import get_matching_evidence

from app.database.reconciliation_repository import (
    get_latest_reconciliation_result,
)

from app.schemas.reconciliation import ExceptionType


RESOLUTION_RULES = {
    ExceptionType.QUANTITY_MISMATCH: (
        ResolutionAction.VERIFY_DELIVERY,
        "Verify delivered quantities against the purchase "
        "order, goods receipts and billed quantities.",
    ),

    ExceptionType.PRICE_MISMATCH: (
        ResolutionAction.VERIFY_AGREED_PRICE,
        "Verify the invoiced unit price against the "
        "authorized purchase order price.",
    ),

    ExceptionType.MISSING_RECEIPT: (
        ResolutionAction.REQUEST_GOODS_RECEIPT,
        "Obtain the missing goods receipt before "
        "confirming delivery.",
    ),

    ExceptionType.DUPLICATE_INVOICE: (
        ResolutionAction.REVIEW_DUPLICATE,
        "Compare related invoices to determine whether "
        "the invoice is a duplicate or legitimate correction.",
    ),

    ExceptionType.UNMATCHED_PRODUCT: (
        ResolutionAction.MANUAL_PRODUCT_MATCH,
        "Manually verify the invoiced product against "
        "authorized purchase order items.",
    ),
}


UNCERTAINTY_RULES = {
    ExceptionType.QUANTITY_MISMATCH:
        "The cause of the quantity discrepancy is not confirmed.",

    ExceptionType.PRICE_MISMATCH:
        "The reason for the price discrepancy is not confirmed.",

    ExceptionType.MISSING_RECEIPT:
        "Missing receipt evidence does not establish "
        "whether physical delivery occurred.",

    ExceptionType.DUPLICATE_INVOICE:
        "Whether the invoice represents an actual duplicate "
        "or a legitimate correction requires human verification.",

    ExceptionType.UNMATCHED_PRODUCT:
        "The intended authorized product cannot be "
        "confirmed from the current matching evidence.",
}

def build_finding(index, exception, reference):

    facts = [exception.message]

    fields = [
        ("Affected product", exception.product_id),
        ("Invoice item", exception.invoice_item_id),
        ("Expected value", exception.expected_value),
        ("Actual value", exception.actual_value),
        ("Difference", exception.difference),
        (
            "Exception disputed amount in cents",
            exception.disputed_amount_cents,
        ),
    ]

    for label, value in fields:

        if value is not None:
            facts.append(f"{label}: {value}")

    return InvestigationFinding(
        exception_index=index,
        exception_type=exception.exception_type,
        explanation="; ".join(facts),
        evidence=[reference],
        possible_causes=[],
    )


def build_recommendation(index, exception, reference):

    action, rationale = RESOLUTION_RULES.get(
        exception.exception_type,
        (
            ResolutionAction.ESCALATE_FOR_REVIEW,
            "Escalate the discrepancy for human investigation.",
        ),
    )

    if not is_action_allowed(
        exception.exception_type, action
    ):
        raise ValueError("Resolution action violates policy")

    return ResolutionRecommendation(
        exception_index=index,
        action=action,
        rationale=rationale,
        evidence=[reference],
        requires_human_approval=True,
    )


def build_deterministic_draft(stored_result, call_id):

    result = stored_result.result

    findings = []
    recommendations = []
    uncertainties = []

    for index, exception in enumerate(result.exceptions):

        reference = EvidenceReference(
            call_id=call_id,
            description=(
                f"Persisted reconciliation result "
                f"{stored_result.result_id}, "
                f"exception index {index}."
            ),
        )

        findings.append(
            build_finding(index, exception, reference)
        )

        recommendations.append(
            build_recommendation(
                index, exception, reference
            )
        )

        uncertainty = UNCERTAINTY_RULES.get(
            exception.exception_type
        )

        if uncertainty and uncertainty not in uncertainties:
            uncertainties.append(uncertainty)

    disputed = result.total_disputed_amount_cents

    if disputed is None:

        financial_summary = (
            "The total disputed amount is unknown "
            "and must not be treated as zero."
        )

        uncertainties.append(
            "The total financial impact cannot currently "
            "be determined."
        )

    else:

        financial_summary = (
            f"Total disputed amount: {disputed} cents."
        )

    if result.exceptions:

        summary = (
            f"Invoice {result.invoice_id} has "
            f"{len(result.exceptions)} recorded "
            f"reconciliation exception(s). "
            f"Status: {result.status.value}. "
        )

    else:

        summary = (
            f"No reconciliation exceptions were recorded "
            f"for invoice {result.invoice_id}. "
            f"Status: {result.status.value}. "
        )

    summary += (
        f"Invoice total: {result.invoice_total_cents} cents. "
        f"{financial_summary} "
        "Human approval is required. "
        "No payment or financial record modification "
        "has been performed."
    )

    return InvestigationDraft(
        summary=summary,
        findings=findings,
        recommendations=recommendations,
        uncertainties=uncertainties,
    )

class DeterministicInvestigator:

    def __init__(
        self,
        db_path: str | Path = DEFAULT_DB_PATH,
    ):

        self._db_path = Path(db_path).resolve()

    def investigate(
        self,
        request: InvestigationRequest,
    ) -> InvestigationOutcome:

        started_at = datetime.now(timezone.utc)

        invoice_id = request.invoice_id

        try:

            with read_only_connection(self._db_path) as conn:

                stored = get_latest_reconciliation_result(
                    conn, invoice_id
                )

            if stored is None:

                return InvestigationOutcome(
                    invoice_id=invoice_id,
                    status=(
                        InvestigationStatus.EVIDENCE_UNAVAILABLE
                    ),
                    error_message=(
                        "Persisted reconciliation evidence "
                        "is unavailable."
                    ),
                )

            call = ToolCall(
                call_id="deterministic-evidence-001",
                tool_name="get_matching_evidence",
                arguments={"invoice_id": invoice_id},
            )

            start = perf_counter()

            evidence = get_matching_evidence(
                invoice_id=invoice_id,
                db_path=self._db_path,
            )

            tool_result = ToolResult(
                call_id=call.call_id,
                tool_name=call.tool_name,
                status=ToolExecutionStatus.SUCCESS,
                data=evidence,
                duration_ms=(
                    (perf_counter() - start) * 1000
                ),
            )

            draft = build_deterministic_draft(
                stored,
                call.call_id,
            )

            validator = InvestigationReportValidator(
                stored_result=stored,
                tool_results=[tool_result],
            )

            report = validator.validate(draft)

            with read_only_connection(self._db_path) as conn:

                latest = get_latest_reconciliation_result(
                    conn, invoice_id
                )

            if latest != stored:

                return InvestigationOutcome(
                    invoice_id=invoice_id,
                    status=InvestigationStatus.VALIDATION_FAILED,
                    error_message=(
                        "Reconciliation evidence changed "
                        "during investigation."
                    ),
                )

            execution = AgentExecution(
                invoice_id=invoice_id,
                status=AgentStatus.COMPLETED,
                steps=[
                    AgentStep(
                        step_number=1,
                        tool_calls=[call],
                        tool_results=[tool_result],
                    )
                ],
                final_response=draft.model_dump_json(),
                total_tool_calls=1,
                total_input_tokens=0,
                total_output_tokens=0,
                started_at=started_at,
                completed_at=datetime.now(timezone.utc),
            )

            return InvestigationOutcome(
                invoice_id=invoice_id,
                status=InvestigationStatus.COMPLETED,
                execution=execution,
                report=report,
            )

        except EvidenceUnavailableError:

            return InvestigationOutcome(
                invoice_id=invoice_id,
                status=InvestigationStatus.EVIDENCE_UNAVAILABLE,
                error_message=(
                    "Required reconciliation evidence "
                    "is unavailable."
                ),
            )

        except Exception:

            return InvestigationOutcome(
                invoice_id=invoice_id,
                status=InvestigationStatus.INTERNAL_ERROR,
                error_message=(
                    "Deterministic investigation failed."
                ),
            )