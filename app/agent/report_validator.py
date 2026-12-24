from collections.abc import Iterable

from app.agent.models import (
    ToolResult,
    ToolExecutionStatus,
)

from app.agent.report_models import (
    EvidenceReference,
    InvestigationDraft,
    InvestigationReport,
)

from app.agent.resolution_policy import (
    is_action_allowed,
)

from app.schemas.reconciliation import ReviewStatus

from app.schemas.reconciliation_persistence import (
    StoredReconciliationResult,
)


AUTHORITATIVE_EVIDENCE_TOOLS = frozenset({
    "get_matching_evidence",
    "calculate_discrepancy",
})


class InvestigationValidationError(ValueError):
    pass


class InvestigationReportValidator:

    def __init__(
        self,
        stored_result: StoredReconciliationResult,
        tool_results: Iterable[ToolResult],
    ):

        self._stored_result = stored_result
        self._result = stored_result.result

        self._tool_results: dict[str, ToolResult] = {}

        for tool_result in tool_results:

            if tool_result.call_id in self._tool_results:

                raise InvestigationValidationError(
                    "Duplicate tool result identifier"
                )

            self._tool_results[
                tool_result.call_id
            ] = tool_result

    def _get_exception(
        self,
        exception_index: int,
    ):

        if not (
            0 <= exception_index
            < len(self._result.exceptions)
        ):

            raise InvestigationValidationError(
                f"Invalid exception index: "
                f"{exception_index}"
            )

        return self._result.exceptions[
            exception_index
        ]

    def _validate_snapshot(
        self,
        tool_result: ToolResult,
    ) -> None:

        data = tool_result.data

        if not isinstance(data, dict):

            raise InvestigationValidationError(
                "Missing reconciliation evidence"
            )

        if (
            data.get("invoice_id")
            != self._result.invoice_id
        ):

            raise InvestigationValidationError(
                "Evidence belongs to another invoice"
            )

        expected = self._stored_result.model_dump(
            mode="json"
        )

        actual = data.get(
            "reconciliation_evidence"
        )

        if actual != expected:

            raise InvestigationValidationError(
                "Reconciliation evidence does not "
                "match the authorized snapshot"
            )

    def _validate_evidence(
        self,
        references: list[EvidenceReference],
        require_authoritative: bool = True,
    ) -> None:

        seen_ids: set[str] = set()

        has_authoritative_evidence = False

        for reference in references:

            call_id = reference.call_id

            if call_id in seen_ids:

                raise InvestigationValidationError(
                    f"Duplicate evidence reference: "
                    f"{call_id}"
                )

            seen_ids.add(call_id)

            tool_result = self._tool_results.get(
                call_id
            )

            if tool_result is None:

                raise InvestigationValidationError(
                    f"Unknown evidence reference: "
                    f"{call_id}"
                )

            if (
                tool_result.status
                != ToolExecutionStatus.SUCCESS
            ):

                raise InvestigationValidationError(
                    f"Evidence references a failed "
                    f"tool call: {call_id}"
                )

            if not isinstance(
                tool_result.data,
                dict,
            ):

                raise InvestigationValidationError(
                    f"Evidence contains no valid "
                    f"data: {call_id}"
                )

            if (
                tool_result.tool_name
                in AUTHORITATIVE_EVIDENCE_TOOLS
            ):

                self._validate_snapshot(
                    tool_result
                )

                has_authoritative_evidence = True

        if (
            require_authoritative
            and not has_authoritative_evidence
        ):

            raise InvestigationValidationError(
                "Authoritative reconciliation "
                "evidence is required"
            )

    def _validate_findings(
        self,
        draft: InvestigationDraft,
    ) -> set[int]:

        covered_exceptions: set[int] = set()

        for finding in draft.findings:

            exception = self._get_exception(
                finding.exception_index
            )

            if (
                finding.exception_index
                in covered_exceptions
            ):

                raise InvestigationValidationError(
                    "Duplicate finding for exception "
                    f"{finding.exception_index}"
                )

            if (
                finding.exception_type
                != exception.exception_type
            ):

                raise InvestigationValidationError(
                    "Finding exception type does not "
                    "match reconciliation result"
                )

            self._validate_evidence(
                finding.evidence
            )

            covered_exceptions.add(
                finding.exception_index
            )

        return covered_exceptions

    def _validate_recommendations(
        self,
        draft: InvestigationDraft,
        finding_indexes: set[int],
    ) -> set[int]:

        covered_exceptions: set[int] = set()

        seen_actions = set()

        for recommendation in draft.recommendations:

            index = recommendation.exception_index

            exception = self._get_exception(index)

            if index not in finding_indexes:

                raise InvestigationValidationError(
                    "Recommendation has no "
                    "corresponding finding"
                )

            if not is_action_allowed(
                exception.exception_type,
                recommendation.action,
            ):

                raise InvestigationValidationError(
                    "Resolution action is not allowed "
                    "for this exception type"
                )

            action_key = (
                index,
                recommendation.action,
            )

            if action_key in seen_actions:

                raise InvestigationValidationError(
                    "Duplicate resolution recommendation"
                )

            seen_actions.add(action_key)

            self._validate_evidence(
                recommendation.evidence
            )

            covered_exceptions.add(index)

        return covered_exceptions

    def _validate_coverage(
        self,
        finding_indexes: set[int],
        recommendation_indexes: set[int],
    ) -> None:

        expected_indexes = set(
            range(len(self._result.exceptions))
        )

        if finding_indexes != expected_indexes:

            raise InvestigationValidationError(
                "Investigation does not cover "
                "all reconciliation exceptions"
            )

        if recommendation_indexes != expected_indexes:

            raise InvestigationValidationError(
                "Recommendations do not cover "
                "all reconciliation exceptions"
            )

    def validate(
        self,
        draft: InvestigationDraft,
    ) -> InvestigationReport:

        # Revalidate in case a model was mutated
        # after its initial construction.
        draft = InvestigationDraft.model_validate_json(
            draft.model_dump_json()
        )

        # Require at least one successful authoritative
        # tool result, even when there are no exceptions.
        authoritative_results = [
            result
            for result in self._tool_results.values()
            if (
                result.tool_name
                in AUTHORITATIVE_EVIDENCE_TOOLS
                and result.status
                == ToolExecutionStatus.SUCCESS
            )
        ]

        if not authoritative_results:

            raise InvestigationValidationError(
                "No successful authoritative "
                "reconciliation evidence"
            )

        for result in authoritative_results:

            self._validate_snapshot(result)

        finding_indexes = self._validate_findings(
            draft
        )

        recommendation_indexes = (
            self._validate_recommendations(
                draft,
                finding_indexes,
            )
        )

        self._validate_coverage(
            finding_indexes,
            recommendation_indexes,
        )

        return InvestigationReport(
            invoice_id=self._result.invoice_id,

            reconciliation_result_id=(
                self._stored_result.result_id
            ),

            reconciliation_status=(
                self._result.status
            ),

            invoice_total_cents=(
                self._result.invoice_total_cents
            ),

            total_disputed_amount_cents=(
                self._result.total_disputed_amount_cents
            ),

            draft=draft,

            review_status=ReviewStatus.PENDING,

            requires_human_approval=True,
        )