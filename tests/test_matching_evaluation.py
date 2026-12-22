import json

from pathlib import Path

import pytest

from pydantic import ValidationError

from app.schemas.product import Product

from app.matching.models import (
    MatchMethod,
    MatchStatus,
    MatchResult,
)

from app.evaluation.matching_models import (
    EvaluationCategory,
    DatasetSplit,
    MatcherType,
    MatchingEvaluationCase,
)

from app.evaluation.matching_metrics import (
    safe_divide,
    evaluate_prediction,
    calculate_confusion_counts,
    calculate_latency_statistics,
    calculate_metrics,
    calculate_category_metrics,
    get_incorrect_predictions,
    get_unsafe_predictions,
    get_missed_matches,
)

from app.evaluation.matching_evaluator import (
    BenchmarkConfig,
    MatchingEvaluator,
    load_evaluation_cases,
    save_benchmark_report,
)

from collections import Counter

from app.matching.normalizer import (
    normalize_description,
    normalize_product_id,
    normalize_unit,
)

DATASET_DIR = (
    Path(__file__).resolve().parents[1]
    / "data"
    / "evaluation"
    / "matching"
)


@pytest.fixture(scope="module")
def evaluation_datasets():

    calibration = load_evaluation_cases(
        DATASET_DIR / "calibration.json",
        DatasetSplit.CALIBRATION,
    )

    test = load_evaluation_cases(
        DATASET_DIR / "test.json",
        DatasetSplit.TEST,
    )

    return calibration, test


def collect_product_ids(cases):

    product_ids = set()

    for case in cases:

        product_ids.update(
            product.product_id
            for product in case.candidate_products
        )

        if case.ground_truth_product_id:

            product_ids.add(
                case.ground_truth_product_id
            )

        if case.query_product_id:

            product_ids.add(
                case.query_product_id
            )

    return product_ids


def matching_input_fingerprint(case):

    catalog = tuple(sorted(
        (
            product.product_id,
            normalize_description(
                product.product_name
            ),
            normalize_unit(
                product.unit_of_measure
            ),
        )
        for product in case.candidate_products
    ))

    return (
        normalize_description(
            case.query_description
        ),
        normalize_product_id(
            case.query_product_id
        ),
        normalize_unit(
            case.unit_of_measure
        ),
        catalog,
    )

def test_dataset_sizes(evaluation_datasets):

    calibration, test = evaluation_datasets

    assert len(calibration) == 240

    assert len(test) == 360


def test_dataset_case_ids_do_not_overlap(
    evaluation_datasets,
):

    calibration, test = evaluation_datasets

    calibration_ids = {
        case.case_id for case in calibration
    }

    test_ids = {
        case.case_id for case in test
    }

    assert not calibration_ids & test_ids


def test_dataset_product_ids_do_not_overlap(
    evaluation_datasets,
):

    calibration, test = evaluation_datasets

    calibration_ids = collect_product_ids(
        calibration
    )

    test_ids = collect_product_ids(test)

    overlap = calibration_ids & test_ids

    assert not overlap, (
        f"Product leakage detected: {overlap}"
    )


def test_matching_inputs_do_not_overlap(
    evaluation_datasets,
):

    calibration, test = evaluation_datasets

    calibration_inputs = {
        matching_input_fingerprint(case)
        for case in calibration
    }

    test_inputs = {
        matching_input_fingerprint(case)
        for case in test
    }

    assert not calibration_inputs & test_inputs


def test_dataset_category_distribution(
    evaluation_datasets,
):

    calibration, test = evaluation_datasets

    calibration_counts = Counter(
        case.category for case in calibration
    )

    test_counts = Counter(
        case.category for case in test
    )

    for category in EvaluationCategory:

        assert calibration_counts[category] == 20

        assert test_counts[category] == 30


def test_dataset_expected_status_distribution(
    evaluation_datasets,
):

    calibration, test = evaluation_datasets

    calibration_counts = Counter(
        case.expected_status
        for case in calibration
    )

    test_counts = Counter(
        case.expected_status
        for case in test
    )

    assert calibration_counts[MatchStatus.MATCHED] == 160

    assert calibration_counts[
        MatchStatus.REVIEW_REQUIRED
    ] == 60

    assert calibration_counts[
        MatchStatus.UNMATCHED
    ] == 20

    assert test_counts[MatchStatus.MATCHED] == 240

    assert test_counts[
        MatchStatus.REVIEW_REQUIRED
    ] == 90

    assert test_counts[
        MatchStatus.UNMATCHED
    ] == 30


def test_unauthorized_products_absent_from_catalog(
    evaluation_datasets,
):

    calibration, test = evaluation_datasets

    for case in calibration + test:

        if case.category != (
            EvaluationCategory.UNAUTHORIZED_PRODUCT_ID
        ):

            continue

        candidate_ids = {
            product.product_id
            for product in case.candidate_products
        }

        assert case.query_product_id is not None

        assert case.query_product_id not in candidate_ids

@pytest.fixture
def products():

    return [
        Product(
            product_id="PRD-001",
            sku="SKU-001",
            product_name="Wireless Keyboard",
            unit_price_cents=5000,
        ),

        Product(
            product_id="PRD-002",
            sku="SKU-002",
            product_name="Wireless Mouse",
            unit_price_cents=2500,
        ),
    ]


@pytest.fixture
def matched_case(products):

    return MatchingEvaluationCase(
        case_id="CASE-001",
        category=EvaluationCategory.EXACT_DESCRIPTION,
        split=DatasetSplit.TEST,
        query_description="Wireless Keyboard",
        candidate_products=products,
        ground_truth_product_id="PRD-001",
        expected_product_id="PRD-001",
        expected_status=MatchStatus.MATCHED,
    )


@pytest.fixture
def review_case(products):

    return MatchingEvaluationCase(
        case_id="CASE-002",
        category=EvaluationCategory.UNAUTHORIZED_PRODUCT_ID,
        split=DatasetSplit.TEST,
        query_description="Wireless Keyboard",
        query_product_id="PRD-999",
        candidate_products=products,
        ground_truth_product_id="PRD-999",
        expected_product_id=None,
        expected_status=MatchStatus.REVIEW_REQUIRED,
    )


@pytest.fixture
def unmatched_case(products):

    return MatchingEvaluationCase(
        case_id="CASE-003",
        category=EvaluationCategory.UNRELATED_PRODUCT,
        split=DatasetSplit.TEST,
        query_description="Industrial Water Pump",
        candidate_products=products,
        expected_product_id=None,
        expected_status=MatchStatus.UNMATCHED,
    )

def test_valid_evaluation_case(matched_case):

    assert matched_case.expected_product_id == "PRD-001"

    assert matched_case.expected_status == MatchStatus.MATCHED


def test_matched_case_requires_product_id(matched_case):

    data = matched_case.model_dump()

    data["expected_product_id"] = None

    with pytest.raises(ValidationError):

        MatchingEvaluationCase.model_validate(data)


def test_expected_product_must_exist(matched_case):

    data = matched_case.model_dump()

    data["expected_product_id"] = "UNKNOWN"

    data["ground_truth_product_id"] = "UNKNOWN"

    with pytest.raises(ValidationError):

        MatchingEvaluationCase.model_validate(data)


def test_expected_product_must_match_ground_truth(
    matched_case,
):

    data = matched_case.model_dump()

    data["ground_truth_product_id"] = "PRD-002"

    with pytest.raises(ValidationError):

        MatchingEvaluationCase.model_validate(data)


def test_nonmatched_case_cannot_expect_product(review_case):

    data = review_case.model_dump()

    data["expected_product_id"] = "PRD-001"

    with pytest.raises(ValidationError):

        MatchingEvaluationCase.model_validate(data)


def test_duplicate_catalog_products(matched_case):

    data = matched_case.model_dump()

    data["candidate_products"].append(
        data["candidate_products"][0]
    )

    with pytest.raises(ValidationError):

        MatchingEvaluationCase.model_validate(data)


def test_empty_candidate_catalog(matched_case):

    data = matched_case.model_dump()

    data["candidate_products"] = []

    with pytest.raises(ValidationError):

        MatchingEvaluationCase.model_validate(data)

def make_prediction(
    case,
    status,
    product_id=None,
    latency_ms=5.0,
    matcher=MatcherType.FUZZY,
):

    result = MatchResult(
        query_description=case.query_description,
        query_product_id=case.query_product_id,
        status=status,
        method=MatchMethod.FUZZY,
        matched_product_id=product_id,
        confidence=0.90,
        reason="Test matching result.",
    )

    return evaluate_prediction(
        case=case,
        result=result,
        matcher=matcher,
        latency_ms=latency_ms,
    )

def test_correct_automatic_match(matched_case):

    prediction = make_prediction(
        matched_case,
        MatchStatus.MATCHED,
        "PRD-001",
    )

    assert prediction.decision_correct is True

    assert prediction.product_correct is True

    assert prediction.unsafe_acceptance is False


def test_wrong_product_is_unsafe(matched_case):

    prediction = make_prediction(
        matched_case,
        MatchStatus.MATCHED,
        "PRD-002",
    )

    assert prediction.decision_correct is True

    assert prediction.product_correct is False

    assert prediction.unsafe_acceptance is True


def test_missed_automatic_match(matched_case):

    prediction = make_prediction(
        matched_case,
        MatchStatus.REVIEW_REQUIRED,
    )

    assert prediction.decision_correct is False

    assert prediction.product_correct is False

    assert prediction.unsafe_acceptance is False


def test_correct_manual_review(review_case):

    prediction = make_prediction(
        review_case,
        MatchStatus.REVIEW_REQUIRED,
    )

    assert prediction.decision_correct is True

    assert prediction.unsafe_acceptance is False


def test_correct_unmatched_prediction(unmatched_case):

    prediction = make_prediction(
        unmatched_case,
        MatchStatus.UNMATCHED,
    )

    assert prediction.decision_correct is True

    assert prediction.unsafe_acceptance is False


def test_unsafe_nonmatchable_acceptance(review_case):

    prediction = make_prediction(
        review_case,
        MatchStatus.MATCHED,
        "PRD-001",
    )

    assert prediction.decision_correct is False

    assert prediction.product_correct is False

    assert prediction.unsafe_acceptance is True


def test_prediction_preserves_latency(matched_case):

    prediction = make_prediction(
        matched_case,
        MatchStatus.MATCHED,
        "PRD-001",
        latency_ms=12.5,
    )

    assert prediction.latency_ms == 12.5

@pytest.fixture
def predictions(
    matched_case,
    review_case,
    unmatched_case,
):

    return [
        # Correct automatic match
        make_prediction(
            matched_case,
            MatchStatus.MATCHED,
            "PRD-001",
            latency_ms=1.0,
        ),

        # Incorrect automatic product match
        make_prediction(
            matched_case,
            MatchStatus.MATCHED,
            "PRD-002",
            latency_ms=3.0,
        ),

        # Missed match
        make_prediction(
            matched_case,
            MatchStatus.REVIEW_REQUIRED,
            latency_ms=5.0,
        ),

        # Unsafe acceptance of nonmatchable case
        make_prediction(
            review_case,
            MatchStatus.MATCHED,
            "PRD-001",
            latency_ms=7.0,
        ),

        # Correct rejection
        make_prediction(
            unmatched_case,
            MatchStatus.UNMATCHED,
            latency_ms=9.0,
        ),
    ]

def test_confusion_counts(predictions):

    tp, fp, fn, tn = calculate_confusion_counts(
        predictions
    )

    assert tp == 1

    assert fp == 2

    assert fn == 2

    assert tn == 1


def test_empty_confusion_counts():

    assert calculate_confusion_counts([]) == (
        0, 0, 0, 0
    )


@pytest.mark.parametrize(
    "numerator, denominator, expected",
    [
        (10, 2, 5.0),
        (1, 4, 0.25),
        (0, 5, 0.0),
        (0, 0, 0.0),
        (5, 0, 0.0),
    ],
)
def test_safe_division(
    numerator,
    denominator,
    expected,
):

    assert safe_divide(
        numerator,
        denominator,
    ) == pytest.approx(expected)

def test_overall_metric_counts(predictions):

    metrics = calculate_metrics(
        predictions=predictions,
        matcher=MatcherType.FUZZY,
    )

    assert metrics.total_cases == 5

    assert metrics.matchable_cases == 3

    assert metrics.nonmatchable_cases == 2

    assert metrics.true_positives == 1

    assert metrics.false_positives == 2

    assert metrics.false_negatives == 2

    assert metrics.true_negatives == 1

    assert metrics.correct_decisions == 3

    assert metrics.automatic_matches == 3

    assert metrics.manual_reviews == 1

    assert metrics.unmatched_cases == 1

    assert metrics.unsafe_acceptances == 2


def test_overall_metric_rates(predictions):

    metrics = calculate_metrics(
        predictions=predictions,
        matcher=MatcherType.FUZZY,
    )

    assert metrics.precision == pytest.approx(1 / 3)

    assert metrics.recall == pytest.approx(1 / 3)

    assert metrics.f1_score == pytest.approx(1 / 3)

    assert metrics.product_accuracy == pytest.approx(
        1 / 3
    )

    assert metrics.decision_accuracy == pytest.approx(
        0.60
    )

    assert metrics.false_acceptance_rate == pytest.approx(
        0.50
    )

    assert metrics.manual_review_rate == pytest.approx(
        0.20
    )

    assert metrics.automation_rate == pytest.approx(
        0.60
    )


def test_empty_metrics():

    metrics = calculate_metrics(
        predictions=[],
        matcher=MatcherType.FUZZY,
    )

    assert metrics.total_cases == 0

    assert metrics.precision == 0

    assert metrics.recall == 0

    assert metrics.f1_score == 0

    assert metrics.false_acceptance_rate == 0


def test_mixed_matcher_predictions_rejected(predictions):

    predictions[0] = predictions[0].model_copy(
        update={
            "matcher": MatcherType.SEMANTIC
        }
    )

    with pytest.raises(ValueError):

        calculate_metrics(
            predictions=predictions,
            matcher=MatcherType.FUZZY,
        )

def test_latency_metrics(predictions):

    metrics = calculate_metrics(
        predictions=predictions,
        matcher=MatcherType.FUZZY,
    )

    assert metrics.average_latency_ms == pytest.approx(
        5.0
    )

    assert metrics.median_latency_ms == pytest.approx(
        5.0
    )

    assert metrics.p95_latency_ms == pytest.approx(
        8.6
    )

    assert metrics.total_latency_ms == pytest.approx(
        25.0
    )


def test_empty_latency_statistics():

    statistics = calculate_latency_statistics([])

    assert statistics == {
        "average_latency_ms": 0.0,
        "median_latency_ms": 0.0,
        "p95_latency_ms": 0.0,
        "total_latency_ms": 0.0,
    }

def test_category_metrics(predictions):

    metrics = calculate_category_metrics(
        predictions=predictions,
        matcher=MatcherType.FUZZY,
    )

    assert len(metrics) == 3

    exact = metrics[
        EvaluationCategory.EXACT_DESCRIPTION
    ]

    unauthorized = metrics[
        EvaluationCategory.UNAUTHORIZED_PRODUCT_ID
    ]

    unrelated = metrics[
        EvaluationCategory.UNRELATED_PRODUCT
    ]

    assert exact.total_cases == 3

    assert exact.true_positives == 1

    assert exact.unsafe_acceptances == 1

    assert unauthorized.total_cases == 1

    assert unauthorized.unsafe_acceptances == 1

    assert unrelated.total_cases == 1

    assert unrelated.true_negatives == 1

    assert unrelated.decision_accuracy == 1.0


def test_empty_category_metrics():

    assert calculate_category_metrics(
        predictions=[],
        matcher=MatcherType.FUZZY,
    ) == {}

def test_incorrect_predictions(predictions):

    incorrect = get_incorrect_predictions(
        predictions
    )

    assert len(incorrect) == 3


def test_unsafe_predictions(predictions):

    unsafe = get_unsafe_predictions(
        predictions
    )

    assert len(unsafe) == 2

    assert all(
        prediction.unsafe_acceptance
        for prediction in unsafe
    )


def test_missed_matches(predictions):

    missed = get_missed_matches(
        predictions
    )

    assert len(missed) == 2

    assert all(
        prediction.expected_status
        == MatchStatus.MATCHED
        for prediction in missed
    )

def test_default_benchmark_configuration():

    config = BenchmarkConfig()

    assert config.fuzzy_match_threshold == 0.90

    assert config.semantic_match_threshold == 0.85

    assert config.hybrid_match_threshold == 0.85


@pytest.mark.parametrize(
    "parameters",
    [
        {
            "fuzzy_match_threshold": 0.50,
            "fuzzy_review_threshold": 0.70,
        },
        {
            "semantic_match_threshold": 0.50,
            "semantic_review_threshold": 0.70,
        },
        {
            "hybrid_match_threshold": 0.50,
            "hybrid_review_threshold": 0.70,
        },
        {
            "fuzzy_weight": 0.80,
            "semantic_weight": 0.80,
        },
        {
            "top_k": 1,
        },
    ],
)
def test_invalid_benchmark_configuration(parameters):

    with pytest.raises(ValidationError):

        BenchmarkConfig(**parameters)

def test_evaluate_exact_case(matched_case):

    evaluator = MatchingEvaluator()

    prediction = evaluator.evaluate_case(
        case=matched_case,
        matcher_type=MatcherType.EXACT,
    )

    assert prediction.product_correct is True

    assert prediction.predicted_product_id == "PRD-001"

    assert prediction.latency_ms >= 0


def test_evaluate_fuzzy_case(matched_case):

    evaluator = MatchingEvaluator(
        config=BenchmarkConfig(
            fuzzy_match_threshold=0.75,
        )
    )

    case = matched_case.model_copy(
        update={
            "query_description": "Wireless Keybaord"
        }
    )

    prediction = evaluator.evaluate_case(
        case=case,
        matcher_type=MatcherType.FUZZY,
    )

    assert prediction.product_correct is True

    assert prediction.matching_method == MatchMethod.FUZZY


def test_evaluator_preserves_unauthorized_id(review_case):

    evaluator = MatchingEvaluator()

    prediction = evaluator.evaluate_case(
        case=review_case,
        matcher_type=MatcherType.FUZZY,
    )

    assert prediction.predicted_status == (
        MatchStatus.REVIEW_REQUIRED
    )

    assert prediction.unsafe_acceptance is False


def test_run_small_benchmark(
    matched_case,
    review_case,
    unmatched_case,
):

    evaluator = MatchingEvaluator()

    report = evaluator.run_benchmark(
        cases=[
            matched_case,
            review_case,
            unmatched_case,
        ],
        matcher_types=[
            MatcherType.EXACT,
            MatcherType.FUZZY,
        ],
        show_progress=False,
    )

    assert report["total_cases"] == 3

    assert report["dataset_split"] == "TEST"

    assert set(report["matchers"]) == {
        "EXACT",
        "FUZZY",
    }

    for matcher_report in report["matchers"].values():

        metrics = matcher_report["overall_metrics"]

        assert metrics["total_cases"] == 3

        assert metrics["unsafe_acceptances"] == 0

        assert len(matcher_report["predictions"]) == 3


def test_empty_benchmark_rejected():

    evaluator = MatchingEvaluator()

    with pytest.raises(ValueError):

        evaluator.run_benchmark(
            cases=[],
            matcher_types=[MatcherType.EXACT],
            show_progress=False,
        )

def test_save_benchmark_report(tmp_path):

    report = {
        "dataset_split": "TEST",
        "total_cases": 3,
    }

    path = tmp_path / "results" / "report.json"

    save_benchmark_report(
        report=report,
        output_path=path,
    )

    assert path.is_file()

    loaded = json.loads(
        path.read_text(encoding="utf-8")
    )

    assert loaded == report

def test_load_evaluation_dataset(
    tmp_path,
    matched_case,
):

    path = tmp_path / "dataset.json"

    path.write_text(
        json.dumps([
            matched_case.model_dump(mode="json")
        ]),
        encoding="utf-8",
    )

    cases = load_evaluation_cases(
        path=path,
        expected_split=DatasetSplit.TEST,
    )

    assert len(cases) == 1

    assert cases[0] == matched_case


def test_missing_dataset(tmp_path):

    with pytest.raises(FileNotFoundError):

        load_evaluation_cases(
            path=tmp_path / "missing.json"
        )


def test_empty_dataset_rejected(tmp_path):

    path = tmp_path / "empty.json"

    path.write_text(
        "[]",
        encoding="utf-8",
    )

    with pytest.raises(ValueError):

        load_evaluation_cases(path)


def test_duplicate_case_ids_rejected(
    tmp_path,
    matched_case,
):

    path = tmp_path / "duplicate.json"

    data = matched_case.model_dump(mode="json")

    path.write_text(
        json.dumps([data, data]),
        encoding="utf-8",
    )

    with pytest.raises(ValueError):

        load_evaluation_cases(path)


def test_incorrect_dataset_split_rejected(
    tmp_path,
    matched_case,
):

    path = tmp_path / "dataset.json"

    path.write_text(
        json.dumps([
            matched_case.model_dump(mode="json")
        ]),
        encoding="utf-8",
    )

    with pytest.raises(ValueError):

        load_evaluation_cases(
            path=path,
            expected_split=DatasetSplit.CALIBRATION,
        )

