from datetime import datetime, timezone

import pytest

from dashboard.formatters import (
    format_currency,
    format_timestamp,
    format_status,
    format_confidence,
    format_duration,
)


@pytest.mark.parametrize(
    "amount,expected",
    [
        (0, "$0.00"),
        (1, "$0.01"),
        (100, "$1.00"),
        (123456, "$1,234.56"),
        (-123456, "-$1,234.56"),
        (None, "Unknown"),
        (112186741, "$1,121,867.41"),
        (9007199254740993, "$90,071,992,547,409.93"),
    ],
)
def test_format_currency(amount, expected):

    assert format_currency(amount) == expected


def test_non_usd_currency():

    assert format_currency(
        123456,
        "EUR",
    ) == "EUR 1,234.56"


@pytest.mark.parametrize(
    "value,expected",
    [
        ("MATCHED", "Matched"),
        ("REVIEW_REQUIRED", "Review Required"),
        ("QUANTITY_MISMATCH", "Quantity Mismatch"),
        ("", "Unknown"),
        (None, "Unknown"),
    ],
)
def test_format_status(value, expected):

    assert format_status(value) == expected


@pytest.mark.parametrize(
    "value,expected",
    [
        (0.0, "0.00%"),
        (1.0, "100.00%"),
        (0.990176, "99.02%"),
        (None, "Unknown"),
        (-0.1, "Invalid confidence"),
        (1.1, "Invalid confidence"),
    ],
)
def test_format_confidence(value, expected):

    assert format_confidence(value) == expected


@pytest.mark.parametrize(
    "value,expected",
    [
        (0, "0.00 s"),
        (27.765, "27.77 s"),
        (None, "Unknown"),
        (-1, "Invalid duration"),
    ],
)
def test_format_duration(value, expected):

    assert format_duration(value) == expected


@pytest.mark.parametrize(
    "value,expected",
    [
        (
            "2026-12-26T17:00:00Z",
            "2026-12-26 17:00:00 UTC",
        ),
        (
            "2026-12-26T10:00:00-07:00",
            "2026-12-26 17:00:00 UTC",
        ),
        (
            datetime(
                2026, 12, 26, 17,
                tzinfo=timezone.utc,
            ),
            "2026-12-26 17:00:00 UTC",
        ),
        (None, "—"),
        ("invalid", "Invalid timestamp"),
        (
            "2026-12-26T17:00:00",
            "Invalid timestamp",
        ),
    ],
)
def test_format_timestamp(value, expected):

    assert format_timestamp(value) == expected