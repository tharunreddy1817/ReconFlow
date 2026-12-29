
import pytest

from app.evaluation.matching_models import (
    DatasetSplit,
    EvaluationCategory,
    MatcherType,
    MatchingEvaluationPrediction,
)

from app.evaluation.matching_safety_metrics import (
    calculate_safety_metrics,
    calculate_decision_confusion_matrix,
)

from app.matching.models import MatchMethod, MatchStatus


MATCHED = MatchStatus.MATCHED
REVIEW = MatchStatus.REVIEW_REQUIRED
UNMATCHED = MatchStatus.UNMATCHED


def make_prediction(
    case_id,
    expected_status=MATCHED,
    predicted_status=MATCHED,
    expected_product_id="PRD-001",
    predicted_product_id="PRD-001",
    matcher=MatcherType.FUZZY,
    split=DatasetSplit.TEST,
):
    if expected_status != MATCHED:
        expected_product_id = None

    if predicted_status != MATCHED:
        predicted_product_id = None

    product_correct = (
        expected_status == MATCHED
        and predicted_status == MATCHED
        and expected_product_id is not None
        and expected_product_id == predicted_product_id
    )

    return MatchingEvaluationPrediction(
        case_id=case_id,
        category=EvaluationCategory.SYNONYM,
        split=split,
        matcher=matcher,
        ground_truth_product_id=expected_product_id,
        expected_product_id=expected_product_id,
        predicted_product_id=predicted_product_id,
        expected_status=expected_status,
        predicted_status=predicted_status,
        matching_method=MatchMethod.FUZZY,
        confidence=0.85,
        latency_ms=1.0,
        reason="Test prediction",
        decision_correct=(
            expected_status == predicted_status
        ),
        product_correct=product_correct,
        unsafe_acceptance=(
            predicted_status == MATCHED
            and not product_correct
        ),
    )


def test_correct_automatic_match():
    metrics = calculate_safety_metrics([
        make_prediction("CASE-001")
    ])

    assert metrics["correct_automatic_matches"] == 1
    assert metrics["unsafe_acceptances"] == 0
    assert metrics["safe_automation_rate"] == 1.0
    assert metrics["joint_accuracy"] == 1.0


def test_wrong_product_acceptance():
    prediction = make_prediction(
        "CASE-001",
        predicted_product_id="PRD-002",
    )

    metrics = calculate_safety_metrics([prediction])

    assert prediction.decision_correct is True
    assert metrics["wrong_product_acceptances"] == 1
    assert metrics["nonmatchable_acceptances"] == 0
    assert metrics["unsafe_acceptances"] == 1
    assert metrics["accepted_match_error_rate"] == 1.0
    assert metrics["joint_accuracy"] == 0.0
    assert metrics["safe_automation_rate"] == 0.0


def test_nonmatchable_acceptance():
    metrics = calculate_safety_metrics([
        make_prediction(
            "CASE-001",
            expected_status=UNMATCHED,
        )
    ])

    assert metrics["nonmatchable_acceptances"] == 1
    assert metrics["wrong_product_acceptances"] == 0
    assert metrics["nonmatchable_acceptance_rate"] == 1.0
    assert metrics["unsafe_acceptances"] == 1


def test_false_rejection():
    metrics = calculate_safety_metrics([
        make_prediction(
            "CASE-001",
            predicted_status=UNMATCHED,
        )
    ])

    assert metrics["false_rejections"] == 1
    assert metrics["false_rejection_rate"] == 1.0
    assert metrics["matchable_reviews"] == 0
    assert metrics["unsafe_acceptances"] == 0


def test_matchable_review_is_not_false_rejection():
    metrics = calculate_safety_metrics([
        make_prediction(
            "CASE-001",
            predicted_status=REVIEW,
        )
    ])

    assert metrics["matchable_reviews"] == 1
    assert metrics["matchable_review_rate"] == 1.0
    assert metrics["false_rejections"] == 0
    assert metrics["joint_accuracy"] == 0.0


def test_correct_nonmatchable_review():
    metrics = calculate_safety_metrics([
        make_prediction(
            "CASE-001",
            expected_status=REVIEW,
            predicted_status=REVIEW,
        )
    ])

    assert metrics["nonmatchable_reviews"] == 1
    assert metrics["nonmatchable_review_rate"] == 1.0
    assert metrics["joint_accuracy"] == 1.0


def test_correct_nonmatchable_rejection():
    metrics = calculate_safety_metrics([
        make_prediction(
            "CASE-001",
            expected_status=UNMATCHED,
            predicted_status=UNMATCHED,
        )
    ])

    assert metrics["joint_accuracy"] == 1.0
    assert metrics["unsafe_acceptances"] == 0
    assert metrics["false_rejections"] == 0


def test_mixed_predictions():
    predictions = [
        make_prediction("CASE-001"),
        make_prediction(
            "CASE-002",
            predicted_product_id="PRD-002",
        ),
        make_prediction(
            "CASE-003",
            predicted_status=REVIEW,
        ),
        make_prediction(
            "CASE-004",
            predicted_status=UNMATCHED,
        ),
        make_prediction(
            "CASE-005",
            expected_status=REVIEW,
            predicted_status=REVIEW,
        ),
        make_prediction(
            "CASE-006",
            expected_status=UNMATCHED,
            predicted_status=UNMATCHED,
        ),
        make_prediction(
            "CASE-007",
            expected_status=UNMATCHED,
        ),
    ]

    metrics = calculate_safety_metrics(predictions)

    assert metrics["total_cases"] == 7
    assert metrics["matchable_cases"] == 4
    assert metrics["nonmatchable_cases"] == 3

    assert metrics["automatic_matches"] == 3
    assert metrics["correct_automatic_matches"] == 1

    assert metrics["unsafe_acceptances"] == 2
    assert metrics["wrong_product_acceptances"] == 1
    assert metrics["nonmatchable_acceptances"] == 1

    assert metrics["false_rejections"] == 1
    assert metrics["matchable_reviews"] == 1
    assert metrics["nonmatchable_reviews"] == 1

    assert metrics["joint_correct_cases"] == 3

    assert metrics["unsafe_acceptance_rate"] == pytest.approx(2 / 7)
    assert metrics["accepted_match_error_rate"] == pytest.approx(2 / 3)
    assert metrics["safe_automation_rate"] == pytest.approx(1 / 7)
    assert metrics["joint_accuracy"] == pytest.approx(3 / 7)
    assert metrics["false_rejection_rate"] == pytest.approx(1 / 4)
    assert metrics["wrong_product_acceptance_rate"] == pytest.approx(1 / 4)


def test_zero_denominator_rates():
    metrics = calculate_safety_metrics([
        make_prediction(
            "CASE-001",
            expected_status=UNMATCHED,
            predicted_status=UNMATCHED,
        )
    ])

    assert metrics["accepted_match_error_rate"] == 0.0
    assert metrics["wrong_product_acceptance_rate"] == 0.0
    assert metrics["false_rejection_rate"] == 0.0
    assert metrics["matchable_review_rate"] == 0.0


def test_unsafe_prediction_details():
    metrics = calculate_safety_metrics([
        make_prediction("CASE-001"),
        make_prediction(
            "CASE-002",
            predicted_product_id="PRD-002",
        ),
    ])

    unsafe = metrics["unsafe_predictions"]

    assert len(unsafe) == 1
    assert unsafe[0]["case_id"] == "CASE-002"
    assert unsafe[0]["expected_product_id"] == "PRD-001"
    assert unsafe[0]["predicted_product_id"] == "PRD-002"


def test_empty_predictions():
    with pytest.raises(ValueError, match="empty"):
        calculate_safety_metrics([])


def test_duplicate_case_ids():
    with pytest.raises(ValueError, match="Duplicate"):
        calculate_safety_metrics([
            make_prediction("CASE-001"),
            make_prediction("CASE-001"),
        ])


def test_inconsistent_matchers():
    with pytest.raises(ValueError, match="matcher"):
        calculate_safety_metrics([
            make_prediction("CASE-001"),
            make_prediction(
                "CASE-002",
                matcher=MatcherType.SEMANTIC,
            ),
        ])


def test_inconsistent_splits():
    with pytest.raises(ValueError, match="split"):
        calculate_safety_metrics([
            make_prediction("CASE-001"),
            make_prediction(
                "CASE-002",
                split=DatasetSplit.CALIBRATION,
            ),
        ])


def test_decision_confusion_matrix():
    predictions = [
        make_prediction("CASE-001"),
        make_prediction(
            "CASE-002",
            predicted_product_id="PRD-002",
        ),
        make_prediction(
            "CASE-003",
            predicted_status=REVIEW,
        ),
        make_prediction(
            "CASE-004",
            predicted_status=UNMATCHED,
        ),
        make_prediction(
            "CASE-005",
            expected_status=REVIEW,
            predicted_status=REVIEW,
        ),
        make_prediction(
            "CASE-006",
            expected_status=UNMATCHED,
            predicted_status=UNMATCHED,
        ),
    ]

    matrix = calculate_decision_confusion_matrix(
        predictions
    )

    assert matrix == {
        "MATCHED": {
            "MATCHED": 2,
            "REVIEW_REQUIRED": 1,
            "UNMATCHED": 1,
        },
        "REVIEW_REQUIRED": {
            "MATCHED": 0,
            "REVIEW_REQUIRED": 1,
            "UNMATCHED": 0,
        },
        "UNMATCHED": {
            "MATCHED": 0,
            "REVIEW_REQUIRED": 0,
            "UNMATCHED": 1,
        },
    }


def test_empty_confusion_matrix():
    matrix = calculate_decision_confusion_matrix([])

    assert len(matrix) == 3

    assert all(
        count == 0
        for row in matrix.values()
        for count in row.values()
    )
