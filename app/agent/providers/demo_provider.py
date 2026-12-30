from pathlib import Path

from app.agent.models import InvestigationRequest, ToolCall

from app.agent.providers.base import (
    FinishReason,
    ProviderResponse,
    ProviderRequestError,
)

from app.agent.providers.mock_provider import MockProvider
from app.agent.tools.base import read_only_connection

from app.database.reconciliation_repository import (
    get_latest_reconciliation_result,
)

from app.evaluation.deterministic_investigator import (
    build_deterministic_draft,
)


def build_demo_provider(
    request: InvestigationRequest,
    db_path: str | Path,
) -> MockProvider:

    call_id = "demo-evidence-001"

    with read_only_connection(db_path) as conn:
        stored = get_latest_reconciliation_result(
            conn,
            request.invoice_id,
        )

    if stored is None:
        return MockProvider([
            ProviderRequestError(
                "Demo reconciliation evidence unavailable."
            )
        ])

    draft = build_deterministic_draft(
        stored,
        call_id,
    )

    draft.summary = (
        "Offline demo — scripted deterministic report. "
        + draft.summary
    )

    return MockProvider([
        ProviderResponse(
            finish_reason=FinishReason.TOOL_CALLS,
            tool_calls=[
                ToolCall(
                    call_id=call_id,
                    tool_name="get_matching_evidence",
                    arguments={
                        "invoice_id": request.invoice_id,
                    },
                )
            ],
        ),
        ProviderResponse(
            finish_reason=FinishReason.STOP,
            content=draft.model_dump_json(),
        ),
    ])