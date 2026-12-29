import argparse
import csv
import hashlib
import json
from pathlib import Path

from app.evaluation.extraction_metrics import (
    calculate_latency_metrics,
    calculate_failure_metrics,
    calculate_numeric_field_metrics,
    calculate_paired_comparison,
)

from scripts.evaluate_extraction import (
    load_ground_truth,
    resolve_document_id,
    summarize_results,
)


ROOT_DIR = Path(__file__).resolve().parents[1]

RESULTS_DIR = ROOT_DIR / "data" / "results" / "extraction"
SCANNED_DIR = ROOT_DIR / "data" / "documents" / "scanned"

REPORT_NAMES = {
    "native": "native_improved_evaluation.json",
    "high": "high_improved_evaluation.json",
    "medium": "medium_improved_evaluation.json",
    "low": "day14_low_evaluation.json",
}

QUALITY_ORDER = ("native", "high", "medium", "low")


def load_report(path: Path) -> dict:
    with path.open(encoding="utf-8") as file:
        report = json.load(file)

    if not report.get("results"):
        raise ValueError(f"Empty evaluation report: {path}")

    summary = report["summary"]

    if summary["documents_evaluated"] != len(report["results"]):
        raise ValueError(f"Inconsistent document count: {path}")

    if report["skipped_files"]:
        raise ValueError(f"Report contains skipped files: {path}")

    if summary["files_selected"] != len(report["results"]):
        raise ValueError(f"Incomplete evaluation report: {path}")

    return report


def index_results(results: list[dict]) -> dict:
    indexed = {}

    for result in results:
        document_id = resolve_document_id(
            Path(result["filename"])
        )

        if document_id in indexed:
            raise ValueError(
                f"Duplicate document ID: {document_id}"
            )

        indexed[document_id] = result

    return indexed


def get_paired_document_ids() -> set[str]:
    quality_ids = {}

    for quality in ("high", "medium", "low"):
        paths = sorted(
            (SCANNED_DIR / quality).glob("*.pdf")
        )

        ids = [
            resolve_document_id(path)
            for path in paths
        ]

        if len(ids) != len(set(ids)):
            raise ValueError(
                f"Duplicate IDs in {quality} dataset"
            )

        quality_ids[quality] = set(ids)

    expected = quality_ids["high"]

    if not expected:
        raise ValueError("Scanned dataset is empty")

    for quality, ids in quality_ids.items():
        if ids != expected:
            raise ValueError(
                f"Dataset alignment failed: {quality}"
            )

    return expected


def analyze_results(
    results: list[dict],
    ground_truth: dict,
) -> dict:
    return {
        "accuracy": summarize_results(results),
        "numeric_fields": calculate_numeric_field_metrics(
            results,
            ground_truth,
        ),
        "latency": calculate_latency_metrics(results),
        "failures": calculate_failure_metrics(results),
    }


def analyze_by_document_type(
    results: list[dict],
    ground_truth: dict,
) -> dict:
    document_types = sorted({
        result["expected_type"]
        for result in results
    })

    return {
        document_type: analyze_results(
            [
                result for result in results
                if result["expected_type"] == document_type
            ],
            ground_truth,
        )
        for document_type in document_types
    }


def build_comparisons(
    paired_results: dict,
) -> dict:
    comparisons = {}

    pairs = [
        ("native", "high"),
        ("high", "medium"),
        ("medium", "low"),
        ("native", "low"),
    ]

    for baseline, candidate in pairs:
        if (
            baseline not in paired_results
            or candidate not in paired_results
        ):
            continue

        name = f"{baseline}_vs_{candidate}"

        comparisons[name] = {
            metric: calculate_paired_comparison(
                paired_results[baseline],
                paired_results[candidate],
                metric=metric,
            )
            for metric in (
                "exact_match",
                "normalized_exact_match",
                "conversion_success",
            )
        }

    return comparisons


def analyze_historical_baseline() -> dict:
    baseline = load_report(
        RESULTS_DIR / "high_baseline_evaluation.json"
    )

    improved = load_report(
        RESULTS_DIR / "high_improved_sample_evaluation.json"
    )

    baseline_results = index_results(baseline["results"])
    improved_results = index_results(improved["results"])

    return {
        "description": (
            "Historical three-document development comparison"
        ),
        "comparisons": {
            metric: calculate_paired_comparison(
                baseline_results,
                improved_results,
                metric=metric,
            )
            for metric in (
                "exact_match",
                "conversion_success",
            )
        },
    }


def create_summary_row(
    quality: str,
    scope: str,
    metrics: dict,
) -> dict:
    accuracy = metrics["accuracy"]
    numeric = metrics["numeric_fields"]
    latency = metrics["latency"]

    return {
        "quality": quality,
        "scope": scope,
        "documents": accuracy["documents_evaluated"],
        "classification_accuracy": (
            accuracy["classification_accuracy"]
        ),
        "header_field_accuracy": (
            accuracy["header_field_accuracy"]
        ),
        "line_item_field_accuracy": (
            accuracy["line_item_field_accuracy"]
        ),
        "line_item_count_accuracy": (
            accuracy["line_item_count_accuracy"]
        ),
        "conversion_success_rate": (
            accuracy["conversion_success_rate"]
        ),
        "exact_document_accuracy": (
            accuracy["exact_document_accuracy"]
        ),
        "normalized_document_accuracy": (
            accuracy["normalized_document_accuracy"]
        ),
        "numeric_field_accuracy": (
            numeric["numeric_field_accuracy"]
        ),
        "total_numeric_fields": (
            numeric["total_numeric_fields"]
        ),
        "incorrect_numeric_fields": (
            numeric["incorrect_numeric_fields"]
        ),
        "mean_seconds": latency["mean_seconds"],
        "median_seconds": latency["median_seconds"],
        "p95_seconds": latency["p95_seconds"],
        "min_seconds": latency["min_seconds"],
        "max_seconds": latency["max_seconds"],
        "total_seconds": latency["total_seconds"],
        "documents_per_second": (
            latency["documents_per_second"]
        ),
        "strict_failures": (
            metrics["failures"]["strict_failures"]
        ),
        "normalized_failures": (
            metrics["failures"]["normalized_failures"]
        ),
    }


def write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        raise ValueError("No CSV rows provided")

    with path.open(
        "w",
        newline="",
        encoding="utf-8",
    ) as file:
        writer = csv.DictWriter(
            file,
            fieldnames=list(rows[0].keys()),
        )

        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(
        description="Consolidate extraction evaluation results"
    )

    parser.add_argument(
        "--allow-missing-low",
        action="store_true",
        help="Generate preliminary results before low OCR evaluation",
    )

    args = parser.parse_args()

    ground_truth = load_ground_truth()
    paired_ids = get_paired_document_ids()

    full_results = {}
    paired_results = {}
    report_sources = {}

    for quality in QUALITY_ORDER:
        path = RESULTS_DIR / REPORT_NAMES[quality]

        if not path.exists():
            if quality == "low" and args.allow_missing_low:
                print("Low-quality evaluation pending.")
                continue

            raise FileNotFoundError(path)

        report = load_report(path)
        indexed = index_results(report["results"])

        if not paired_ids <= indexed.keys():
            raise ValueError(
                f"Missing paired documents: {quality}"
            )

        if quality != "native" and indexed.keys() != paired_ids:
            raise ValueError(
                f"Unexpected scanned documents: {quality}"
            )

        unknown_ids = indexed.keys() - ground_truth.keys()

        if unknown_ids:
            raise ValueError(
                f"Unknown ground-truth IDs: {unknown_ids}"
            )

        full_results[quality] = indexed

        paired_results[quality] = {
            document_id: indexed[document_id]
            for document_id in sorted(paired_ids)
        }

        report_sources[quality] = {
            "filename": path.name,
            "sha256": hashlib.sha256(
                path.read_bytes()
            ).hexdigest(),
            "documents": len(indexed),
            "source": (
                "day14_experiment"
                if quality == "low"
                else "historical_evaluation"
            ),
        }

    output = {
        "experiment": "document_extraction_evaluation",
        "complete": "low" in full_results,
        "dataset": {
            "paired_document_count": len(paired_ids),
            "paired_document_ids": sorted(paired_ids),
            "available_quality_levels": list(full_results),
        },
        "methodology": {
            "comparison": "paired_document_quality_comparison",
            "latency_percentile_method": "nearest_rank",
            "numeric_accuracy": (
                "Correct expected numeric fields divided by "
                "total expected numeric fields"
            ),
            "normalization": "description_whitespace_only",
            "limitations": [
                "Synthetic single-page scanned documents",
                "Historical environment not fully verified",
                "Multiple scan degradation parameters vary",
                "OCR initialization not measured separately",
                "Line items compared by positional index",
                "Field metrics may include partial extraction",
                "Numeric metrics reconstructed from differences",
                "Throughput excludes unmeasured overhead",
            ],
        },
        "report_sources": report_sources,
        "full_dataset_results": {},
        "paired_dataset_results": {},
        "paired_comparisons": build_comparisons(
            paired_results
        ),
        "historical_baseline": analyze_historical_baseline(),
    }

    rows = []

    for quality in full_results:
        full = list(full_results[quality].values())
        paired = list(paired_results[quality].values())

        full_metrics = analyze_results(full, ground_truth)
        paired_metrics = analyze_results(paired, ground_truth)

        output["full_dataset_results"][quality] = {
            "overall": full_metrics,
            "by_document_type": analyze_by_document_type(
                full,
                ground_truth,
            ),
        }

        output["paired_dataset_results"][quality] = {
            "overall": paired_metrics,
            "by_document_type": analyze_by_document_type(
                paired,
                ground_truth,
            ),
        }

        rows.append(
            create_summary_row(
                quality,
                "full",
                full_metrics,
            )
        )

        rows.append(
            create_summary_row(
                quality,
                "paired",
                paired_metrics,
            )
        )

    suffix = (
        "final"
        if output["complete"]
        else "preliminary"
    )

    json_path = (
        RESULTS_DIR / f"day14_extraction_{suffix}.json"
    )

    csv_path = (
        RESULTS_DIR / f"day14_extraction_{suffix}.csv"
    )

    json_path.write_text(
        json.dumps(output, indent=4, allow_nan=False),
        encoding="utf-8",
    )

    write_csv(csv_path, rows)

    print("\nEXTRACTION EVALUATION SUMMARY")
    print("=" * 60)

    for row in rows:
        print(
            f"{row['quality']:8} "
            f"{row['scope']:8} "
            f"n={row['documents']:3} | "
            f"Exact={row['exact_document_accuracy']:.2f}% | "
            f"Normalized="
            f"{row['normalized_document_accuracy']:.2f}% | "
            f"Numeric={row['numeric_field_accuracy']:.2f}% | "
            f"P95={row['p95_seconds']:.4f}s"
        )

    print("\nEvaluation complete:", output["complete"])
    print("JSON:", json_path)
    print("CSV:", csv_path)


if __name__ == "__main__":
    main()