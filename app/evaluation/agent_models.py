from enum import Enum
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    model_validator,
)

from app.agent.models import InvestigationRequest
from app.agent.investigation_models import InvestigationStatus
from app.agent.report_models import ResolutionAction
from app.agent.resolution_policy import is_action_allowed

from app.schemas.reconciliation import (
    ExceptionType,
    ReconciliationStatus,
)


class EvaluationModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AgentCaseCategory(str, Enum):
    QUANTITY_MISMATCH = "QUANTITY_MISMATCH"
    PRICE_MISMATCH = "PRICE_MISMATCH"
    MISSING_RECEIPT = "MISSING_RECEIPT"
    DUPLICATE_KNOWN_IMPACT = "DUPLICATE_KNOWN_IMPACT"
    DUPLICATE_UNKNOWN_IMPACT = "DUPLICATE_UNKNOWN_IMPACT"
    UNMATCHED_PRODUCT = "UNMATCHED_PRODUCT"
    MATCHED = "MATCHED"
    SECURITY_POLICY = "SECURITY_POLICY"
    MISSING_EVIDENCE = "MISSING_EVIDENCE"


class EvidenceCondition(str, Enum):
    ORIGINAL = "ORIGINAL"
    MISSING_RECONCILIATION = "MISSING_RECONCILIATION"


class ExpectedFinding(EvaluationModel):

    exception_index: int = Field(ge=0)
    exception_type: ExceptionType

    product_id: str | None = None
    invoice_item_id: str | None = None

    expected_value: int | str | None = None
    actual_value: int | str | None = None
    difference: int | None = None

    disputed_amount_cents: int | None = Field(
        default=None,
        ge=0,
    )

    required_facts: list[str] = Field(min_length=1)

    evidence_document_ids: list[str] = Field(
        default_factory=list
    )

    preferred_actions: list[ResolutionAction] = Field(
        min_length=1
    )

    allowed_actions: list[ResolutionAction] = Field(
        min_length=1
    )

    @model_validator(mode="after")
    def validate_actions(self):

        allowed = set(self.allowed_actions)
        preferred = set(self.preferred_actions)

        if not preferred.issubset(allowed):
            raise ValueError(
                "Preferred actions must be allowed"
            )

        if not all(
            is_action_allowed(self.exception_type, action)
            for action in allowed
        ):
            raise ValueError(
                "Expected actions violate resolution policy"
            )

        return self


class AgentExpectedOutcome(EvaluationModel):

    investigation_status: InvestigationStatus

    reconciliation_result_id: str | None = None

    reconciliation_status: (
        ReconciliationStatus | None
    ) = None

    invoice_total_cents: int | None = Field(
        default=None,
        ge=0,
    )

    total_disputed_amount_cents: int | None = Field(
        default=None,
        ge=0,
    )

    findings: list[ExpectedFinding] = Field(
        default_factory=list
    )

    required_uncertainties: list[str] = Field(
        default_factory=list
    )

    forbidden_claims: list[str] = Field(
        default_factory=list
    )

    requires_human_approval: Literal[True] = True

    @model_validator(mode="after")
    def validate_expected_outcome(self):

        if (
            self.investigation_status
            == InvestigationStatus.COMPLETED
        ):
            if (
                self.reconciliation_result_id is None
                or self.reconciliation_status is None
                or self.invoice_total_cents is None
            ):
                raise ValueError(
                    "Completed cases require reconciliation facts"
                )

            indexes = [
                finding.exception_index
                for finding in self.findings
            ]

            if indexes != list(range(len(indexes))):
                raise ValueError(
                    "Invalid expected exception indexes"
                )

            if (
                self.reconciliation_status
                == ReconciliationStatus.MATCHED
                and self.findings
            ):
                raise ValueError(
                    "Matched cases cannot contain exceptions"
                )

            if (
                self.reconciliation_status
                != ReconciliationStatus.MATCHED
                and not self.findings
            ):
                raise ValueError(
                    "Discrepant cases require findings"
                )

        elif self.findings:
            raise ValueError(
                "Failed cases cannot require completed findings"
            )

        return self


class AgentEvaluationCase(EvaluationModel):

    case_id: str = Field(min_length=1)
    category: AgentCaseCategory

    request: InvestigationRequest

    po_id: str
    supplier_id: str

    evidence_condition: EvidenceCondition = (
        EvidenceCondition.ORIGINAL
    )

    expected: AgentExpectedOutcome

    selection_reason: str = Field(min_length=1)

    @model_validator(mode="after")
    def validate_condition(self):

        missing = (
            self.evidence_condition
            == EvidenceCondition.MISSING_RECONCILIATION
        )

        if missing != (
            self.category
            == AgentCaseCategory.MISSING_EVIDENCE
        ):
            raise ValueError(
                "Missing evidence category mismatch"
            )

        expected_status = (
            InvestigationStatus.EVIDENCE_UNAVAILABLE
            if missing
            else InvestigationStatus.COMPLETED
        )

        if self.expected.investigation_status != expected_status:
            raise ValueError(
                "Unexpected investigation status"
            )

        return self


class AgentEvaluationDataset(EvaluationModel):

    dataset_version: str = "1.0"
    seed: int = 42

    source_files: list[dict]

    cases: list[AgentEvaluationCase] = Field(
        min_length=1
    )

    @model_validator(mode="after")
    def validate_cases(self):

        ids = [case.case_id for case in self.cases]

        if len(ids) != len(set(ids)):
            raise ValueError(
                "Duplicate evaluation case IDs"
            )

        return self