from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any, cast

import pytest

from app.agent.models import (
    AgentExecution,
    AgentStatus,
)

from app.agent.investigation_models import (
    InvestigationOutcome,
    InvestigationStatus,
)

from app.api.investigation_schemas import (
    InvestigationResponse,
)

@pytest.mark.parametrize(
    "elapsed_seconds, expected_duration",
    [
        (None, None),
        (0, 0.0),
        (5, 5.0),
        (-5, 0.0),
    ],
)
def test_investigation_execution_duration(
    elapsed_seconds,
    expected_duration,
):

    started_at = datetime.now(timezone.utc)

    completed_at = (
        None
        if elapsed_seconds is None
        else started_at + timedelta(
            seconds=elapsed_seconds
        )
    )

    execution = AgentExecution(
        invoice_id="INV-TEST",
        status=AgentStatus.FAILED,
        started_at=started_at,
        completed_at=completed_at,
        total_tool_calls=2,
        total_input_tokens=100,
        total_output_tokens=50,
        error_message="Private execution error",
    )

    outcome = InvestigationOutcome(
        invoice_id="INV-TEST",
        status=InvestigationStatus.EXECUTION_FAILED,
        execution=execution,
        error_message="Private investigation error",
    )

    record = SimpleNamespace(
        investigation_id="INVESTIGATION-TEST",
        reconciliation_result_id=None,
        outcome=outcome,
        review_status=None,
        created_at=started_at,
        completed_at=started_at,
    )

    response = InvestigationResponse.from_record(
        cast(Any, record)
    )

    summary = response.execution_summary

    assert summary is not None

    assert summary.duration_seconds == expected_duration

    assert summary.total_tool_calls == 2
    assert summary.total_input_tokens == 100
    assert summary.total_output_tokens == 50
    assert summary.total_tokens == 150

    assert response.error_message == (
        "Investigation execution failed."
    )

    assert "Private" not in response.model_dump_json()

