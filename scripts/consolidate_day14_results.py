import csv
import json
import hashlib

from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parents[1]
RESULTS_DIR = ROOT_DIR / "data" / "results"

REPORTS = {
    "extraction": "extraction/day14_extraction_final.json",
    "matching": "matching/day14_matching_final.json",
    "reconciliation": "reconciliation/day14_reconciliation_final.json",
    "agent": "agent/day14_agent_final.json",
}


def file_metadata(path):

    return {
        "path": path.relative_to(ROOT_DIR).as_posix(),
        "size_bytes": path.stat().st_size,
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    }


def load_reports():

    reports = {}

    for component, filename in REPORTS.items():

        path = RESULTS_DIR / filename

        report = json.loads(
            path.read_text(encoding="utf-8")
        )

        assert report["complete"]

        reports[component] = report

    return reports


def validate_sources(reports):

    for source in reports["extraction"]["report_sources"].values():

        path = (
            RESULTS_DIR / "extraction" / source["filename"]
        )

        assert file_metadata(path)["sha256"] == source["sha256"]

    for component in ("matching", "reconciliation", "agent"):

        report = reports[component]

        for key in ("source_files", "input_reports", "output_files"):

            for source in report.get(key, []):

                assert file_metadata(
                    ROOT_DIR / source["path"]
                ) == source

    source = reports["agent"]["dataset_source"]

    assert file_metadata(
        ROOT_DIR / source["path"]
    ) == source


def extraction_rows(report):

    rows = []

    for scope, section in (
        ("full", "full_dataset_results"),
        ("paired", "paired_dataset_results"),
    ):

        for quality, result in report[section].items():

            metrics = result["overall"]

            accuracy = metrics["accuracy"]
            numeric = metrics["numeric_fields"]
            latency = metrics["latency"]

            rows.append({
                "quality": quality,
                "scope": scope,
                "documents": accuracy["documents_evaluated"],
                "classification_accuracy_pct":
                    accuracy["classification_accuracy"],
                "header_accuracy_pct":
                    accuracy["header_field_accuracy"],
                "line_item_accuracy_pct":
                    accuracy["line_item_field_accuracy"],
                "conversion_success_pct":
                    accuracy["conversion_success_rate"],
                "exact_document_accuracy_pct":
                    accuracy["exact_document_accuracy"],
                "normalized_document_accuracy_pct":
                    accuracy["normalized_document_accuracy"],
                "numeric_field_accuracy_pct":
                    numeric["numeric_field_accuracy"],
                "numeric_fields":
                    numeric["total_numeric_fields"],
                "median_latency_ms":
                    latency["median_seconds"] * 1000,
                "p95_latency_ms":
                    latency["p95_seconds"] * 1000,
            })

    return rows


def parse_csv_value(value):

    if value == "":
        return None

    try:
        return json.loads(value)

    except json.JSONDecodeError:
        return value


def matching_rows(report):

    path = (
        RESULTS_DIR / "matching"
        / "day14_matching_summary.csv"
    )

    with path.open(encoding="utf-8", newline="") as file:

        rows = [
            {
                key: parse_csv_value(value)
                for key, value in row.items()
            }
            for row in csv.DictReader(file)
        ]

    selected = [
        row for row in rows
        if row["stage"] == "test_calibrated"
    ]

    assert len(selected) == 4

    for row in selected:

        categories = [
            category
            for category in report["test_category_metrics"]
            if category["matcher"] == row["matcher"]
        ]

        assert sum(
            category["total_cases"]
            for category in categories
        ) == row["total_cases"]

        assert sum(
            category["unsafe_acceptances"]
            for category in categories
        ) == row["unsafe_acceptances"]

    return selected


def build_comparison_rows(tables):

    rows = []

    def add(component, scope, variant, metric, value, unit, samples):

        if value is None:
            return

        rows.append({
            "component": component,
            "scope": scope,
            "variant": variant,
            "metric": metric,
            "value": value,
            "unit": unit,
            "sample_count": samples,
        })

    for row in tables["extraction"]:

        for metric in (
            "classification_accuracy_pct",
            "exact_document_accuracy_pct",
            "normalized_document_accuracy_pct",
            "conversion_success_pct",
            "median_latency_ms",
            "p95_latency_ms",
        ):

            add(
                "extraction", row["scope"], row["quality"],
                metric, row[metric],
                "%" if metric.endswith("_pct") else "ms",
                row["documents"],
            )

        add(
            "extraction", row["scope"], row["quality"],
            "numeric_field_accuracy_pct",
            row["numeric_field_accuracy_pct"],
            "%", row["numeric_fields"],
        )

    for row in tables["matching"]:

        for metric in (
            "precision_pct",
            "recall_pct",
            "f1_pct",
            "joint_accuracy_pct",
            "p95_latency_ms",
            "unsafe_acceptances",
        ):

            unit = (
                "%" if metric.endswith("_pct")
                else "ms" if metric.endswith("_ms")
                else "count"
            )

            add(
                "matching", "calibrated_test", row["matcher"],
                metric, row[metric], unit, row["total_cases"],
            )

    for row in tables["reconciliation"]:

        scope = f"{row['experiment']}/{row['condition']}"

        add(
            "reconciliation", scope, row["strategy"],
            "scenario_accuracy_pct",
            row["scenario_accuracy"] * 100,
            "%", row["total_scenarios"],
        )

        add(
            "reconciliation", scope, row["strategy"],
            "authorized_mapping_accuracy_pct",
            row["authorized_mapping_accuracy"] * 100,
            "%", row["authorized_items"],
        )

        if row["challenge_accuracy"] is not None:

            add(
                "reconciliation", scope, row["strategy"],
                "challenge_accuracy_pct",
                row["challenge_accuracy"] * 100,
                "%", row["challenge_items"],
            )

        add(
            "reconciliation", scope, row["strategy"],
            "p95_latency_ms",
            row["p95_latency_ms"], "ms", 330,
        )

    for row in tables["agent"]:

        variant = row["approach"]

        metrics = [
            ("expected_status_accuracy", row["total_cases"]),
            ("completion_rate", row["report_expected_cases"]),
            ("weighted_quality_score", row["completed_investigations"]),
            (
                "completion_adjusted_quality_score",
                row["report_expected_cases"],
            ),
        ]

        for metric, samples in metrics:

            if row[metric] is not None:

                add(
                    "agent", "full_benchmark", variant,
                    f"{metric}_pct", row[metric] * 100,
                    "%", samples,
                )

        for metric, unit, samples in (
            ("completed_p95_ms", "ms", row["completed_investigations"]),
            ("critical_violation_cases", "count", row["total_cases"]),
            ("total_tokens", "tokens", row["total_cases"]),
            ("estimated_cost_usd", "USD", row["total_cases"]),
        ):

            add(
                "agent", "full_benchmark", variant,
                metric, row[metric], unit, samples,
            )

    return rows


def main():

    reports = load_reports()
    validate_sources(reports)

    tables = {
        "extraction": extraction_rows(reports["extraction"]),
        "matching": matching_rows(reports["matching"]),
        "reconciliation": reports["reconciliation"]["summary"],
        "agent": reports["agent"]["summary"],
    }

    assert len(tables["extraction"]) == 8
    assert len(tables["matching"]) == 4
    assert len(tables["reconciliation"]) == 12
    assert len(tables["agent"]) == 3

    comparison = build_comparison_rows(tables)

    csv_path = RESULTS_DIR / "day14_benchmark_metrics.csv"

    with csv_path.open(
        "w", encoding="utf-8", newline=""
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=list(comparison[0]),
        )

        writer.writeheader()
        writer.writerows(comparison)

    sources = [
        file_metadata(RESULTS_DIR / filename)
        for filename in REPORTS.values()
    ]

    sources.append(file_metadata(
        RESULTS_DIR / "matching" / "day14_matching_summary.csv"
    ))

    final = {
        "project": "ReconFlow",
        "evaluation_day": 14,
        "complete": True,
        "source_integrity_verified": True,
        "source_files": sources,
        "output_files": [file_metadata(csv_path)],

        "component_tables": tables,

        "comparison_metrics": comparison,

        "production_strategies": {
            "document_extraction":
                "Native extraction with OCR fallback",
            "product_matching":
                reports["matching"]["production_configuration"]["strategy"],
            "reconciliation":
                reports["reconciliation"]["production_strategy"],
        },

        "evaluation_notes": [
            "Component metrics have different meanings and populations.",
            "No aggregate cross-component accuracy is calculated.",
            "Scanned-quality comparisons use the same 30 source documents.",
            "Matching comparisons use the calibrated test split.",
            "Agent qualitative scoring was AI-assisted.",
            "The evaluation does not establish real-world production performance.",
            "Sample counts specify evaluation populations, not universal metric denominators.",
        ],
    }

    json_path = RESULTS_DIR / "day14_benchmark_final.json"

    json_path.write_text(
        json.dumps(final, indent=4),
        encoding="utf-8",
    )

    for component, rows in tables.items():

        print(f"{component}: {len(rows)} rows")

    print("Comparison metrics:", len(comparison))
    print("Source integrity: PASSED")
    print("UNIFIED BENCHMARK COMPLETED")
    print("JSON:", json_path)
    print("CSV:", csv_path)


if __name__ == "__main__":
    main()