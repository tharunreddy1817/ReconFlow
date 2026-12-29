
from collections import Counter

from app.evaluation.matching_metrics import safe_divide
from app.evaluation.matching_models import (
    MatchingEvaluationPrediction,
)
from app.matching.models import MatchStatus


def calculate_safety_metrics(
    predictions: list[MatchingEvaluationPrediction],
) -> dict:

    if not predictions:
        raise ValueError("Predictions cannot be empty.")

    case_ids = [prediction.case_id for prediction in predictions]

    if len(case_ids) != len(set(case_ids)):
        raise ValueError("Duplicate prediction case IDs.")

    if len({prediction.matcher for prediction in predictions}) != 1:
        raise ValueError("Inconsistent matcher types.")

    if len({prediction.split for prediction in predictions}) != 1:
        raise ValueError("Inconsistent dataset splits.")

    total = len(predictions)

    matchable = [
        prediction
        for prediction in predictions
        if prediction.expected_status == MatchStatus.MATCHED
    ]

    nonmatchable = [
        prediction
        for prediction in predictions
        if prediction.expected_status != MatchStatus.MATCHED
    ]

    accepted = [
        prediction
        for prediction in predictions
        if prediction.predicted_status == MatchStatus.MATCHED
    ]

    correct_matches = sum(
        prediction.product_correct
        for prediction in accepted
    )

    unsafe = [
        prediction
        for prediction in accepted
        if not prediction.product_correct
    ]

    wrong_product_acceptances = sum(
        prediction.predicted_status == MatchStatus.MATCHED
        and not prediction.product_correct
        for prediction in matchable
    )

    nonmatchable_acceptances = sum(
        prediction.predicted_status == MatchStatus.MATCHED
        for prediction in nonmatchable
    )

    false_rejections = sum(
        prediction.predicted_status == MatchStatus.UNMATCHED
        for prediction in matchable
    )

    matchable_reviews = sum(
        prediction.predicted_status
        == MatchStatus.REVIEW_REQUIRED
        for prediction in matchable
    )

    nonmatchable_reviews = sum(
        prediction.predicted_status
        == MatchStatus.REVIEW_REQUIRED
        for prediction in nonmatchable
    )

    joint_correct = sum(
        prediction.decision_correct
        and (
            prediction.expected_status != MatchStatus.MATCHED
            or prediction.product_correct
        )
        for prediction in predictions
    )

    return {
        "total_cases": total,
        "matchable_cases": len(matchable),
        "nonmatchable_cases": len(nonmatchable),
        "automatic_matches": len(accepted),
        "correct_automatic_matches": correct_matches,
        "unsafe_acceptances": len(unsafe),
        "wrong_product_acceptances": wrong_product_acceptances,
        "nonmatchable_acceptances": nonmatchable_acceptances,
        "false_rejections": false_rejections,
        "matchable_reviews": matchable_reviews,
        "nonmatchable_reviews": nonmatchable_reviews,
        "joint_correct_cases": joint_correct,

        "unsafe_acceptance_rate": safe_divide(
            len(unsafe), total
        ),
        "accepted_match_error_rate": safe_divide(
            len(unsafe), len(accepted)
        ),
        "wrong_product_acceptance_rate": safe_divide(
            wrong_product_acceptances, len(matchable)
        ),
        "nonmatchable_acceptance_rate": safe_divide(
            nonmatchable_acceptances, len(nonmatchable)
        ),
        "false_rejection_rate": safe_divide(
            false_rejections, len(matchable)
        ),
        "matchable_review_rate": safe_divide(
            matchable_reviews, len(matchable)
        ),
        "nonmatchable_review_rate": safe_divide(
            nonmatchable_reviews, len(nonmatchable)
        ),
        "safe_automation_rate": safe_divide(
            correct_matches, total
        ),
        "joint_accuracy": safe_divide(
            joint_correct, total
        ),

        "unsafe_predictions": [
            prediction.model_dump(mode="json")
            for prediction in unsafe
        ],
    }


def calculate_decision_confusion_matrix(
    predictions: list[MatchingEvaluationPrediction],
) -> dict:

    statuses = [
        MatchStatus.MATCHED,
        MatchStatus.REVIEW_REQUIRED,
        MatchStatus.UNMATCHED,
    ]

    counts = Counter(
        (
            prediction.expected_status,
            prediction.predicted_status,
        )
        for prediction in predictions
    )

    return {
        expected.value: {
            predicted.value: counts[(expected, predicted)]
            for predicted in statuses
        }
        for expected in statuses
    }
