from collections import defaultdict
from statistics import mean, median

import numpy as np

from app.matching.models import (
    MatchResult,
    MatchStatus,
)

from app.evaluation.matching_models import (
    EvaluationCategory,
    MatcherType,
    MatchingEvaluationCase,
    MatchingEvaluationPrediction,
    MatchingEvaluationMetrics,
)

def safe_divide(
    numerator: float,
    denominator: float,
) -> float:

    if denominator == 0:
        return 0.0

    return numerator / denominator

def evaluate_prediction(
    case: MatchingEvaluationCase,
    result: MatchResult,
    matcher: MatcherType,
    latency_ms: float,
) -> MatchingEvaluationPrediction:

    expected_match = (
        case.expected_status == MatchStatus.MATCHED
    )

    predicted_match = (
        result.status == MatchStatus.MATCHED
    )

    predicted_product_id = (
        result.matched_product_id
        if predicted_match
        else None
    )

    decision_correct = (
        result.status == case.expected_status
    )

    product_correct = (
        expected_match
        and predicted_match
        and predicted_product_id is not None
        and predicted_product_id
        == case.expected_product_id
    )

    unsafe_acceptance = (
        predicted_match
        and not product_correct
    )

    return MatchingEvaluationPrediction(
        case_id=case.case_id,
        category=case.category,
        split=case.split,
        matcher=matcher,

        ground_truth_product_id=(
            case.ground_truth_product_id
        ),

        expected_product_id=(
            case.expected_product_id
        ),

        predicted_product_id=predicted_product_id,

        expected_status=case.expected_status,

        predicted_status=result.status,

        matching_method=result.method,

        confidence=result.confidence,

        latency_ms=latency_ms,

        reason=result.reason,

        decision_correct=decision_correct,

        product_correct=product_correct,

        unsafe_acceptance=unsafe_acceptance,
    )

def calculate_confusion_counts(
    predictions: list[MatchingEvaluationPrediction],
) -> tuple[int, int, int, int]:

    tp = 0
    fp = 0
    fn = 0
    tn = 0

    for prediction in predictions:

        expected_match = (
            prediction.expected_status
            == MatchStatus.MATCHED
        )

        predicted_match = (
            prediction.predicted_status
            == MatchStatus.MATCHED
        )

        if expected_match:

            if prediction.product_correct:

                tp += 1

            else:

                fn += 1

                if predicted_match:

                    fp += 1

        else:

            if predicted_match:

                fp += 1

            else:

                tn += 1

    return tp, fp, fn, tn

def calculate_latency_statistics(
    predictions: list[MatchingEvaluationPrediction],
) -> dict[str, float]:

    latencies = [
        prediction.latency_ms
        for prediction in predictions
    ]

    if not latencies:

        return {
            "average_latency_ms": 0.0,
            "median_latency_ms": 0.0,
            "p95_latency_ms": 0.0,
            "total_latency_ms": 0.0,
        }

    return {
        "average_latency_ms": float(
            mean(latencies)
        ),

        "median_latency_ms": float(
            median(latencies)
        ),

        "p95_latency_ms": float(
            np.percentile(latencies, 95)
        ),

        "total_latency_ms": float(
            sum(latencies)
        ),
    }

def calculate_metrics(
    predictions: list[MatchingEvaluationPrediction],
    matcher: MatcherType,
) -> MatchingEvaluationMetrics:

    if any(
        prediction.matcher != matcher
        for prediction in predictions
    ):

        raise ValueError(
            "Predictions contain inconsistent matcher types."
        )

    total_cases = len(predictions)

    matchable_cases = sum(
        prediction.expected_status
        == MatchStatus.MATCHED
        for prediction in predictions
    )

    nonmatchable_cases = (
        total_cases - matchable_cases
    )

    tp, fp, fn, tn = calculate_confusion_counts(
        predictions
    )

    correct_decisions = sum(
        prediction.decision_correct
        for prediction in predictions
    )

    automatic_matches = sum(
        prediction.predicted_status
        == MatchStatus.MATCHED
        for prediction in predictions
    )

    manual_reviews = sum(
        prediction.predicted_status
        == MatchStatus.REVIEW_REQUIRED
        for prediction in predictions
    )

    unmatched_cases = sum(
        prediction.predicted_status
        == MatchStatus.UNMATCHED
        for prediction in predictions
    )

    unsafe_acceptances = sum(
        prediction.unsafe_acceptance
        for prediction in predictions
    )

    nonmatchable_acceptances = sum(
        prediction.predicted_status
        == MatchStatus.MATCHED
        and prediction.expected_status
        != MatchStatus.MATCHED
        for prediction in predictions
    )

    precision = safe_divide(
        tp,
        tp + fp,
    )

    recall = safe_divide(
        tp,
        tp + fn,
    )

    f1_score = safe_divide(
        2 * precision * recall,
        precision + recall,
    )

    product_accuracy = safe_divide(
        tp,
        matchable_cases,
    )

    decision_accuracy = safe_divide(
        correct_decisions,
        total_cases,
    )

    false_acceptance_rate = safe_divide(
        nonmatchable_acceptances,
        nonmatchable_cases,
    )

    manual_review_rate = safe_divide(
        manual_reviews,
        total_cases,
    )

    automation_rate = safe_divide(
        automatic_matches,
        total_cases,
    )

    latency = calculate_latency_statistics(
        predictions
    )

    return MatchingEvaluationMetrics(
        matcher=matcher,

        total_cases=total_cases,

        matchable_cases=matchable_cases,

        nonmatchable_cases=nonmatchable_cases,

        true_positives=tp,

        false_positives=fp,

        false_negatives=fn,

        true_negatives=tn,

        correct_decisions=correct_decisions,

        automatic_matches=automatic_matches,

        manual_reviews=manual_reviews,

        unmatched_cases=unmatched_cases,

        unsafe_acceptances=unsafe_acceptances,

        product_accuracy=product_accuracy,

        decision_accuracy=decision_accuracy,

        precision=precision,

        recall=recall,

        f1_score=f1_score,

        false_acceptance_rate=false_acceptance_rate,

        manual_review_rate=manual_review_rate,

        automation_rate=automation_rate,

        average_latency_ms=(
            latency["average_latency_ms"]
        ),

        median_latency_ms=(
            latency["median_latency_ms"]
        ),

        p95_latency_ms=(
            latency["p95_latency_ms"]
        ),

        total_latency_ms=(
            latency["total_latency_ms"]
        ),
    )

def calculate_category_metrics(
    predictions: list[MatchingEvaluationPrediction],
    matcher: MatcherType,
) -> dict[
    EvaluationCategory,
    MatchingEvaluationMetrics,
]:

    grouped = defaultdict(list)

    for prediction in predictions:

        grouped[prediction.category].append(
            prediction
        )

    results = {}

    for category in EvaluationCategory:

        category_predictions = grouped.get(
            category,
            [],
        )

        if not category_predictions:
            continue

        results[category] = calculate_metrics(
            predictions=category_predictions,
            matcher=matcher,
        )

    return results

def get_incorrect_predictions(
    predictions: list[MatchingEvaluationPrediction],
) -> list[MatchingEvaluationPrediction]:

    incorrect = []

    for prediction in predictions:

        expected_match = (
            prediction.expected_status
            == MatchStatus.MATCHED
        )

        if not prediction.decision_correct:

            incorrect.append(prediction)

        elif (
            expected_match
            and not prediction.product_correct
        ):

            incorrect.append(prediction)

    return incorrect

def get_unsafe_predictions(
    predictions: list[MatchingEvaluationPrediction],
) -> list[MatchingEvaluationPrediction]:

    return [
        prediction
        for prediction in predictions
        if prediction.unsafe_acceptance
    ]

def get_missed_matches(
    predictions: list[MatchingEvaluationPrediction],
) -> list[MatchingEvaluationPrediction]:

    return [
        prediction
        for prediction in predictions
        if (
            prediction.expected_status
            == MatchStatus.MATCHED

            and not prediction.product_correct
        )
    ]

