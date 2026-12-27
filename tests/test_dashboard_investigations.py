import pytest

from dashboard.views.investigations import (
    is_investigation_eligible,
)


@pytest.mark.parametrize(
    "status,expected",
    [
        ("EXCEPTION", True),
        ("REVIEW_REQUIRED", True),
        ("MATCHED", False),
        ("UNKNOWN", False),
    ],
)
def test_investigation_eligibility(
    status,
    expected,
):

    stored = {
        "result_id": "RESULT-001",
        "result": {
            "status": status,
        },
    }

    assert (
        is_investigation_eligible(stored)
        is expected
    )


def test_missing_reconciliation_is_not_eligible():

    assert (
        is_investigation_eligible(None)
        is False
    )

