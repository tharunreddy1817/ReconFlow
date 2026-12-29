from collections import Counter
from math import ceil
from statistics import mean, median


def calculate_latency_metrics(results: list[dict]) -> dict:
    """Calculate latency statistics from per-document results."""

    if not results:
        raise ValueError("No extraction results provided")

    times = sorted(
        float(result["processing_time_seconds"])
        for result in results
    )

    if any(value < 0 for value in times):
        raise ValueError("Processing time cannot be negative")

    total_time = sum(times)
    p95_index = ceil(0.95 * len(times)) - 1

    return {
        "sample_count": len(times),
        "mean_seconds": round(mean(times), 4),
        "median_seconds": round(median(times), 4),
        "p95_seconds": round(times[p95_index], 4),
        "min_seconds": round(times[0], 4),
        "max_seconds": round(times[-1], 4),
        "total_seconds": round(total_time, 4),
        "documents_per_second": (
            round(len(times) / total_time, 4)
            if total_time > 0
            else None
        ),
    }


def categorize_failure(result: dict) -> str:
    """Assign one primary outcome category to a document."""

    if result["exact_match"]:
        return "SUCCESS"

    if result["normalized_exact_match"]:
        return "WHITESPACE_ONLY"

    if not result["classification_correct"]:
        return "CLASSIFICATION_FAILURE"

    if not result["conversion_success"]:
        return "STRUCTURED_EXTRACTION_FAILURE"

    if result["header_differences"]:
        return "HEADER_MISMATCH"

    if not result["item_count_correct"]:
        return "LINE_ITEM_COUNT_MISMATCH"

    if result["line_item_differences"]:
        return "LINE_ITEM_FIELD_MISMATCH"

    return "OTHER_FAILURE"


def calculate_failure_metrics(results: list[dict]) -> dict:
    """Summarize primary outcomes and recorded errors."""

    if not results:
        raise ValueError("No extraction results provided")

    outcomes = Counter()
    errors = Counter()
    mismatched_fields = Counter()

    for result in results:
        outcomes[categorize_failure(result)] += 1

        if result.get("error"):
            errors[result["error"]] += 1

        for difference in result["header_differences"]:
            mismatched_fields[
                f"header.{difference['field']}"
            ] += 1

        for difference in result["line_item_differences"]:
            mismatched_fields[
                f"line_item.{difference['field']}"
            ] += 1

    return {
        "documents_evaluated": len(results),
        "strict_failures": sum(
            not result["exact_match"]
            for result in results
        ),
        "normalized_failures": sum(
            not result["normalized_exact_match"]
            for result in results
        ),
        "outcome_distribution": dict(outcomes),
        "recorded_errors": dict(errors),
        "mismatched_fields": dict(mismatched_fields),
    }

def is_numeric(value) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
    )


def calculate_numeric_field_metrics(
    results: list[dict],
    ground_truth: dict,
) -> dict:
    """Measure expected numeric fields using ground truth."""

    if not results:
        raise ValueError("No extraction results provided")

    totals = Counter()
    incorrect = Counter()

    for result in results:
        document_id = result["filename"].rsplit(".", 1)[0]

        for quality in ("high", "medium", "low"):
            suffix = f"_{quality}"

            if document_id.endswith(suffix):
                document_id = document_id[:-len(suffix)]
                break

        record = ground_truth[document_id]["record"]

        header_errors = {
            difference["field"]
            for difference in result["header_differences"]
        }

        item_errors = {
            (difference["item_index"], difference["field"])
            for difference in result["line_item_differences"]
        }

        for field, value in record.items():
            if not is_numeric(value):
                continue

            key = f"header.{field}"
            totals[key] += 1

            if field in header_errors:
                incorrect[key] += 1

        for index, item in enumerate(record["items"], start=1):
            for field, value in item.items():
                if not is_numeric(value):
                    continue

                key = f"line_item.{field}"
                totals[key] += 1

                if (index, field) in item_errors:
                    incorrect[key] += 1

    total = sum(totals.values())
    incorrect_total = sum(incorrect.values())
    correct = total - incorrect_total

    return {
        "total_numeric_fields": total,
        "correct_numeric_fields": correct,
        "incorrect_numeric_fields": incorrect_total,
        "numeric_field_accuracy": (
            round(correct / total * 100, 2)
            if total
            else None
        ),
        "by_field": {
            field: {
                "total": count,
                "correct": count - incorrect[field],
                "incorrect": incorrect[field],
                "accuracy": round(
                    (count - incorrect[field]) / count * 100,
                    2,
                ),
            }
            for field, count in sorted(totals.items())
        },
    }

def calculate_paired_comparison(
    baseline: dict[str, dict],
    candidate: dict[str, dict],
    metric: str = "normalized_exact_match",
) -> dict:
    """Compare outcomes for identical underlying documents."""

    if not baseline or not candidate:
        raise ValueError("Comparison datasets cannot be empty")

    if baseline.keys() != candidate.keys():
        raise ValueError(
            "Paired comparison requires identical document IDs"
        )

    outcomes = Counter()

    for document_id in sorted(baseline):
        baseline_correct = baseline[document_id][metric]
        candidate_correct = candidate[document_id][metric]

        if baseline_correct and candidate_correct:
            outcomes["both_correct"] += 1

        elif baseline_correct and not candidate_correct:
            outcomes["regressed"] += 1

        elif not baseline_correct and candidate_correct:
            outcomes["improved"] += 1

        else:
            outcomes["both_incorrect"] += 1

    total = len(baseline)

    baseline_correct = (
        outcomes["both_correct"] + outcomes["regressed"]
    )

    candidate_correct = (
        outcomes["both_correct"] + outcomes["improved"]
    )

    return {
        "metric": metric,
        "documents_compared": total,
        "both_correct": outcomes["both_correct"],
        "both_incorrect": outcomes["both_incorrect"],
        "improved": outcomes["improved"],
        "regressed": outcomes["regressed"],
        "baseline_accuracy": round(
            baseline_correct / total * 100, 2
        ),
        "candidate_accuracy": round(
            candidate_correct / total * 100, 2
        ),
        "accuracy_change_percentage_points": round(
            (candidate_correct - baseline_correct)
            / total * 100,
            2,
        ),
    }

