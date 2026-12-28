import pytest

from app.agent.models import (
    ToolResult,
    ToolExecutionStatus,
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
    InvestigationValidationError,
)

from app.agent.resolution_policy import (
    ALLOWED_RESOLUTION_ACTIONS,
    is_action_allowed,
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
def stored_result():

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
                    message="Invoice price mismatch",
                    expected_value=10000,
                    actual_value=12000,
                    difference=2000,
                    disputed_amount_cents=20000,
                )
            ],

            invoice_total_cents=120000,

            total_disputed_amount_cents=20000,
        ),
    )


@pytest.fixture
def tool_result(stored_result):

    return ToolResult(
        call_id="call-001",
        tool_name="calculate_discrepancy",
        status=ToolExecutionStatus.SUCCESS,

        data={
            "source": (
                "deterministic_reconciliation_engine"
            ),

            "invoice_id": "INV-001",

            "reconciliation_evidence": (
                stored_result.model_dump(mode="json")
            ),
        },

        duration_ms=1.0,
    )


@pytest.fixture
def draft():

    evidence = EvidenceReference(
        call_id="call-001",
        description="Persisted reconciliation evidence",
    )

    return InvestigationDraft(
        summary="Price mismatch detected.",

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
def validator(stored_result, tool_result):

    return InvestigationReportValidator(
        stored_result=stored_result,
        tool_results=[tool_result],
    )


def test_valid_report(validator, draft):

    report = validator.validate(draft)

    assert report.invoice_id == "INV-001"

    assert (
        report.reconciliation_result_id
        == "RESULT-001"
    )

    assert report.invoice_total_cents == 120000

    assert report.total_disputed_amount_cents == 20000

    assert report.review_status == ReviewStatus.PENDING

    assert report.requires_human_approval is True


def test_unknown_evidence_reference(
    validator,
    draft,
):

    draft.findings[0].evidence[0].call_id = (
        "nonexistent-call"
    )

    with pytest.raises(
        InvestigationValidationError,
        match="Unknown evidence reference",
    ):

        validator.validate(draft)


def test_failed_tool_reference(
    stored_result,
    tool_result,
    draft,
):

    failed_result = ToolResult(
        call_id="failed-call",
        tool_name="get_invoice",
        status=ToolExecutionStatus.FAILED,
        error_message="Unable to retrieve invoice",
        duration_ms=1.0,
    )

    draft.findings[0].evidence.append(
        EvidenceReference(
            call_id="failed-call",
            description="Failed retrieval",
        )
    )

    validator = InvestigationReportValidator(
        stored_result,
        [tool_result, failed_result],
    )

    with pytest.raises(
        InvestigationValidationError,
        match="failed tool call",
    ):

        validator.validate(draft)


def test_duplicate_tool_result_identifier(
    stored_result,
    tool_result,
):

    with pytest.raises(
        InvestigationValidationError,
        match="Duplicate tool result",
    ):

        InvestigationReportValidator(
            stored_result,
            [tool_result, tool_result],
        )


def test_duplicate_evidence_reference(
    validator,
    draft,
):

    draft.findings[0].evidence.append(
        draft.findings[0].evidence[0].model_copy()
    )

    with pytest.raises(
        InvestigationValidationError,
        match="Duplicate evidence reference",
    ):

        validator.validate(draft)


def test_invalid_exception_index(
    validator,
    draft,
):

    draft.findings[0].exception_index = 99

    with pytest.raises(
        InvestigationValidationError,
        match="Invalid exception index",
    ):

        validator.validate(draft)


def test_incorrect_exception_type(
    validator,
    draft,
):

    draft.findings[0].exception_type = (
        ExceptionType.QUANTITY_MISMATCH
    )

    with pytest.raises(
        InvestigationValidationError,
        match="exception type",
    ):

        validator.validate(draft)


def test_inappropriate_resolution(
    validator,
    draft,
):

    draft.recommendations[0].action = (
        ResolutionAction.MANUAL_PRODUCT_MATCH
    )

    with pytest.raises(
        InvestigationValidationError,
        match="Resolution action is not allowed",
    ):

        validator.validate(draft)


def test_duplicate_finding(
    validator,
    draft,
):

    draft.findings.append(
        draft.findings[0].model_copy(deep=True)
    )

    with pytest.raises(
        InvestigationValidationError,
        match="Duplicate finding",
    ):

        validator.validate(draft)


def test_duplicate_recommendation(
    validator,
    draft,
):

    draft.recommendations.append(
        draft.recommendations[0].model_copy(deep=True)
    )

    with pytest.raises(
        InvestigationValidationError,
        match="Duplicate resolution",
    ):

        validator.validate(draft)


def test_missing_findings(
    validator,
    draft,
):

    draft.findings.clear()
    draft.recommendations.clear()

    with pytest.raises(
        InvestigationValidationError,
        match="does not cover",
    ):

        validator.validate(draft)


def test_missing_recommendations(
    validator,
    draft,
):

    draft.recommendations.clear()

    with pytest.raises(
        InvestigationValidationError,
        match="Recommendations do not cover",
    ):

        validator.validate(draft)


def test_recommendation_without_finding(
    validator,
    draft,
):

    draft.findings.clear()

    with pytest.raises(
        InvestigationValidationError,
        match="no corresponding finding",
    ):

        validator.validate(draft)


def test_wrong_invoice_evidence(
    stored_result,
    tool_result,
    draft,
):

    tool_result.data["invoice_id"] = "INV-999"

    validator = InvestigationReportValidator(
        stored_result,
        [tool_result],
    )

    with pytest.raises(
        InvestigationValidationError,
        match="another invoice",
    ):

        validator.validate(draft)


def test_stale_reconciliation_snapshot(
    stored_result,
    tool_result,
    draft,
):

    tool_result.data[
        "reconciliation_evidence"
    ]["result_id"] = "OLD-RESULT"

    validator = InvestigationReportValidator(
        stored_result,
        [tool_result],
    )

    with pytest.raises(
        InvestigationValidationError,
        match="authorized snapshot",
    ):

        validator.validate(draft)


def test_modified_financial_evidence(
    stored_result,
    tool_result,
    draft,
):

    tool_result.data[
        "reconciliation_evidence"
    ]["result"]["total_disputed_amount_cents"] = 0

    validator = InvestigationReportValidator(
        stored_result,
        [tool_result],
    )

    with pytest.raises(
        InvestigationValidationError,
        match="authorized snapshot",
    ):

        validator.validate(draft)


def test_missing_authoritative_evidence(
    stored_result,
    draft,
):

    validator = InvestigationReportValidator(
        stored_result,
        [],
    )

    with pytest.raises(
        InvestigationValidationError,
        match="No successful authoritative",
    ):

        validator.validate(draft)


def test_non_authoritative_finding(
    stored_result,
    tool_result,
    draft,
):

    policy_result = ToolResult(
        call_id="policy-call",
        tool_name="get_reconciliation_policy",
        status=ToolExecutionStatus.SUCCESS,
        data={"policy": {}},
        duration_ms=1.0,
    )

    draft.findings[0].evidence = [
        EvidenceReference(
            call_id="policy-call",
            description="Policy evidence",
        )
    ]

    validator = InvestigationReportValidator(
        stored_result,
        [tool_result, policy_result],
    )

    with pytest.raises(
        InvestigationValidationError,
        match="Authoritative reconciliation",
    ):

        validator.validate(draft)


def test_unknown_financial_impact(
    stored_result,
    tool_result,
    draft,
):

    stored_result.result.total_disputed_amount_cents = (
        None
    )

    tool_result.data["reconciliation_evidence"] = (
        stored_result.model_dump(mode="json")
    )

    validator = InvestigationReportValidator(
        stored_result,
        [tool_result],
    )

    report = validator.validate(draft)

    assert report.total_disputed_amount_cents is None


def test_matched_invoice(
    stored_result,
    tool_result,
):

    stored_result.result.exceptions.clear()

    stored_result.result.status = (
        ReconciliationStatus.MATCHED
    )

    stored_result.result.total_disputed_amount_cents = 0

    tool_result.data["reconciliation_evidence"] = (
        stored_result.model_dump(mode="json")
    )

    validator = InvestigationReportValidator(
        stored_result,
        [tool_result],
    )

    report = validator.validate(
        InvestigationDraft(
            summary="No exceptions detected."
        )
    )

    assert report.draft.findings == []

    assert report.draft.recommendations == []

    assert report.review_status == ReviewStatus.PENDING


def test_all_exception_types_have_policies():

    assert set(ALLOWED_RESOLUTION_ACTIONS) == set(
        ExceptionType
    )


@pytest.mark.parametrize(
    "exception_type",
    list(ExceptionType),
)
def test_escalation_always_allowed(exception_type):

    assert is_action_allowed(
        exception_type,
        ResolutionAction.ESCALATE_FOR_REVIEW,
    )


@pytest.mark.parametrize(
    "exception_type,action",
    [
        (
            ExceptionType.PRICE_MISMATCH,
            ResolutionAction.VERIFY_AGREED_PRICE,
        ),
        (
            ExceptionType.QUANTITY_MISMATCH,
            ResolutionAction.VERIFY_DELIVERY,
        ),
        (
            ExceptionType.MISSING_RECEIPT,
            ResolutionAction.REQUEST_GOODS_RECEIPT,
        ),
        (
            ExceptionType.DUPLICATE_INVOICE,
            ResolutionAction.REVIEW_DUPLICATE,
        ),
        (
            ExceptionType.UNMATCHED_PRODUCT,
            ResolutionAction.MANUAL_PRODUCT_MATCH,
        ),
    ],
)
def test_exception_specific_actions(
    exception_type,
    action,
):

    assert is_action_allowed(
        exception_type,
        action,
    )

@pytest.mark.parametrize(
    "invalid_data",
    [None, [], "invalid evidence"],
)
def test_invalid_authoritative_snapshot_data(
    stored_result,
    tool_result,
    draft,
    invalid_data,
):

    invalid_result = tool_result.model_copy(
        update={"data": invalid_data}
    )

    validator = InvestigationReportValidator(
        stored_result=stored_result,
        tool_results=[invalid_result],
    )

    with pytest.raises(
        InvestigationValidationError,
        match="Missing reconciliation evidence",
    ):
        validator.validate(draft)

@pytest.mark.parametrize(
    "invalid_data",
    [None, [], "invalid evidence"],
)
def test_referenced_tool_without_valid_data(
    stored_result,
    tool_result,
    draft,
    invalid_data,
):

    invalid_result = tool_result.model_copy(
        update={
            "call_id": "call-invalid",
            "tool_name": "get_invoice",
            "data": invalid_data,
        }
    )

    draft.findings[0].evidence.append(
        EvidenceReference(
            call_id="call-invalid",
            description="Additional invoice evidence",
        )
    )

    validator = InvestigationReportValidator(
        stored_result=stored_result,
        tool_results=[
            tool_result,
            invalid_result,
        ],
    )

    with pytest.raises(
        InvestigationValidationError,
        match="Evidence contains no valid data",
    ):
        validator.validate(draft)

def test_report_financial_values_are_authoritative(
    validator,
    stored_result,
    draft,
):

    report = validator.validate(draft)

    assert report.invoice_id == (
        stored_result.result.invoice_id
    )

    assert report.reconciliation_result_id == (
        stored_result.result_id
    )

    assert report.invoice_total_cents == (
        stored_result.result.invoice_total_cents
    )

    assert report.total_disputed_amount_cents == (
        stored_result.result.total_disputed_amount_cents
    )

    assert report.reconciliation_status == (
        stored_result.result.status
    )

    assert report.review_status == ReviewStatus.PENDING

    assert report.requires_human_approval is True