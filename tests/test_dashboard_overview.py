import pytest

from dashboard.views.overview import (
    calculate_reconciliation_coverage,
)


@pytest.mark.parametrize(
    "total,reconciled,expected",
    [
        (330, 330, 100.0),
        (100, 50, 50.0),
        (100, 0, 0.0),
        (200, 150, 75.0),
        (3, 1, 100 / 3),
        (0, 0, None),
    ],
)
def test_reconciliation_coverage(
    total,
    reconciled,
    expected,
):

    result = calculate_reconciliation_coverage(
        total,
        reconciled,
    )

    if expected is None:

        assert result is None

    else:

        assert result == pytest.approx(expected)