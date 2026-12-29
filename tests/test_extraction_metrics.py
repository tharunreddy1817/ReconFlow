import pytest

from app.evaluation.extraction_metrics import (
    calculate_latency_metrics,
    categorize_failure,
    calculate_failure_metrics,
    calculate_numeric_field_metrics,
    calculate_paired_comparison,
    is_numeric,
)


def make_result(**overrides):
    result = {
        "filename": "INV-001.pdf",
        "classification_correct": True,
        "conversion_success": True,
        "exact_match": True,
        "normalized_exact_match": True,
        "item_count_correct": True,
        "header_differences": [],
        "line_item_differences": [],
        "processing_time_seconds": 1.0,
        "error": None,
    }

    result.update(overrides)
    return result


# Latency metrics


def test_latency_metrics():
    results = [
        make_result(processing_time_seconds=value)
        for value in [1, 2, 3, 4, 5]
    ]

    metrics = calculate_latency_metrics(results)

    assert metrics["sample_count"] == 5
    assert metrics["mean_seconds"] == 3
    assert metrics["median_seconds"] == 3
    assert metrics["p95_seconds"] == 5
    assert metrics["min_seconds"] == 1
    assert metrics["max_seconds"] == 5
    assert metrics["total_seconds"] == 15
    assert metrics["documents_per_second"] == pytest.approx(
        0.3333
    )


def test_latency_single_document():
    metrics = calculate_latency_metrics([
        make_result(processing_time_seconds=2.5)
    ])

    assert metrics["mean_seconds"] == 2.5
    assert metrics["median_seconds"] == 2.5
    assert metrics["p95_seconds"] == 2.5


def test_latency_empty_results():
    with pytest.raises(ValueError):
        calculate_latency_metrics([])


def test_latency_negative_time():
    with pytest.raises(ValueError):
        calculate_latency_metrics([
            make_result(processing_time_seconds=-1)
        ])


def test_latency_zero_processing_time():
    metrics = calculate_latency_metrics([
        make_result(processing_time_seconds=0)
    ])

    assert metrics["documents_per_second"] is None


# Failure categorization


@pytest.mark.parametrize(
    "overrides, expected",
    [
        ({}, "SUCCESS"),
        (
            {
                "exact_match": False,
            },
            "WHITESPACE_ONLY",
        ),
        (
            {
                "classification_correct": False,
            },
            "CLASSIFICATION_FAILURE",
        ),
        (
            {
                "conversion_success": False,
            },
            "STRUCTURED_EXTRACTION_FAILURE",
        ),
        (
            {
                "header_differences": [
                    {"field": "supplier_id"}
                ],
            },
            "HEADER_MISMATCH",
        ),
        (
            {
                "item_count_correct": False,
            },
            "LINE_ITEM_COUNT_MISMATCH",
        ),
        (
            {
                "line_item_differences": [
                    {"field": "quantity_billed"}
                ],
            },
            "LINE_ITEM_FIELD_MISMATCH",
        ),
        ({}, "OTHER_FAILURE"),
    ],
)
def test_categorize_failure(overrides, expected):
    if expected == "SUCCESS":
        result = make_result()

    elif expected == "WHITESPACE_ONLY":
        result = make_result(**overrides)

    else:
        result = make_result(
            exact_match=False,
            normalized_exact_match=False,
            **overrides,
        )

    assert categorize_failure(result) == expected


def test_failure_metrics():
    results = [
        make_result(),
        make_result(exact_match=False),
        make_result(
            exact_match=False,
            normalized_exact_match=False,
            conversion_success=False,
            error="Missing OCR product description",
            line_item_differences=[
                {"field": "description"}
            ],
        ),
    ]

    metrics = calculate_failure_metrics(results)

    assert metrics["documents_evaluated"] == 3
    assert metrics["strict_failures"] == 2
    assert metrics["normalized_failures"] == 1

    assert metrics["outcome_distribution"] == {
        "SUCCESS": 1,
        "WHITESPACE_ONLY": 1,
        "STRUCTURED_EXTRACTION_FAILURE": 1,
    }

    assert metrics["recorded_errors"] == {
        "Missing OCR product description": 1,
    }

    assert metrics["mismatched_fields"] == {
        "line_item.description": 1,
    }


def test_failure_metrics_empty():
    with pytest.raises(ValueError):
        calculate_failure_metrics([])


# Numeric field metrics


@pytest.fixture
def ground_truth():
    return {
        "INV-001": {
            "record": {
                "invoice_id": "INV-001",
                "total_amount_cents": 1000,
                "items": [
                    {
                        "description": "Office Chair",
                        "quantity_billed": 2,
                        "unit_price_cents": 500,
                        "line_total_cents": 1000,
                    }
                ],
            }
        }
    }


@pytest.mark.parametrize(
    "value, expected",
    [
        (1, True),
        (1.5, True),
        (0, True),
        (True, False),
        (False, False),
        ("100", False),
        (None, False),
    ],
)
def test_is_numeric(value, expected):
    assert is_numeric(value) == expected


def test_numeric_fields_all_correct(ground_truth):
    metrics = calculate_numeric_field_metrics(
        [make_result()],
        ground_truth,
    )

    assert metrics["total_numeric_fields"] == 4
    assert metrics["correct_numeric_fields"] == 4
    assert metrics["incorrect_numeric_fields"] == 0
    assert metrics["numeric_field_accuracy"] == 100


def test_numeric_field_mismatch(ground_truth):
    result = make_result(
        exact_match=False,
        normalized_exact_match=False,
        line_item_differences=[
            {
                "item_index": 1,
                "field": "quantity_billed",
                "expected": 2,
                "actual": 3,
            }
        ],
    )

    metrics = calculate_numeric_field_metrics(
        [result],
        ground_truth,
    )

    assert metrics["total_numeric_fields"] == 4
    assert metrics["correct_numeric_fields"] == 3
    assert metrics["incorrect_numeric_fields"] == 1
    assert metrics["numeric_field_accuracy"] == 75


def test_numeric_missing_field(ground_truth):
    result = make_result(
        exact_match=False,
        normalized_exact_match=False,
        conversion_success=False,
        header_differences=[
            {
                "field": "total_amount_cents",
                "expected": 1000,
                "actual": None,
            }
        ],
    )

    metrics = calculate_numeric_field_metrics(
        [result],
        ground_truth,
    )

    assert metrics["incorrect_numeric_fields"] == 1
    assert metrics["numeric_field_accuracy"] == 75


@pytest.mark.parametrize(
    "quality",
    ["high", "medium", "low"],
)
def test_numeric_scanned_document_id(
    ground_truth,
    quality,
):
    result = make_result(
        filename=f"INV-001_{quality}.pdf"
    )

    metrics = calculate_numeric_field_metrics(
        [result],
        ground_truth,
    )

    assert metrics["numeric_field_accuracy"] == 100


def test_numeric_empty_results(ground_truth):
    with pytest.raises(ValueError):
        calculate_numeric_field_metrics(
            [],
            ground_truth,
        )


# Paired comparison metrics


def test_paired_comparison_all_outcomes():
    baseline = {
        "A": {"normalized_exact_match": True},
        "B": {"normalized_exact_match": True},
        "C": {"normalized_exact_match": False},
        "D": {"normalized_exact_match": False},
    }

    candidate = {
        "A": {"normalized_exact_match": True},
        "B": {"normalized_exact_match": False},
        "C": {"normalized_exact_match": True},
        "D": {"normalized_exact_match": False},
    }

    metrics = calculate_paired_comparison(
        baseline,
        candidate,
    )

    assert metrics["documents_compared"] == 4
    assert metrics["both_correct"] == 1
    assert metrics["both_incorrect"] == 1
    assert metrics["improved"] == 1
    assert metrics["regressed"] == 1
    assert metrics["baseline_accuracy"] == 50
    assert metrics["candidate_accuracy"] == 50
    assert metrics["accuracy_change_percentage_points"] == 0


def test_paired_accuracy_regression():
    baseline = {
        "A": {"exact_match": True},
        "B": {"exact_match": True},
    }

    candidate = {
        "A": {"exact_match": True},
        "B": {"exact_match": False},
    }

    metrics = calculate_paired_comparison(
        baseline,
        candidate,
        metric="exact_match",
    )

    assert metrics["baseline_accuracy"] == 100
    assert metrics["candidate_accuracy"] == 50
    assert metrics["regressed"] == 1
    assert metrics["accuracy_change_percentage_points"] == -50


def test_paired_different_document_ids():
    with pytest.raises(ValueError):
        calculate_paired_comparison(
            {"A": {"exact_match": True}},
            {"B": {"exact_match": True}},
        )


def test_paired_empty_datasets():
    with pytest.raises(ValueError):
        calculate_paired_comparison({}, {})

