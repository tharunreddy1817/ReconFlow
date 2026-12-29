import csv
import json
import hashlib

from pathlib import Path
from collections import Counter
from itertools import combinations
from statistics import mean

from app.evaluation.agent_metrics import (
    CaseAssessment,
    summarize_assessments,
)


ROOT_DIR = Path(__file__).resolve().parents[1]
OUTPUT_DIR = ROOT_DIR / "data" / "results" / "agent"

REPORT_FILES = {
    "DETERMINISTIC": "day14_deterministic_final_scored.json",
    "FIXED_CONTEXT_LLM": "day14_fixed_context_final_scored.json",
    "TOOL_CALLING_AGENT": "day14_tool_calling_final_scored.json",
}

REVIEW_FILE = "day14_agent_qualitative_assessments.json"
MANIFEST_FILE = "day14_agent_dataset_manifest.json"


def load_json(filename):
    return json.loads(
        (OUTPUT_DIR / filename).read_text(encoding="utf-8")
    )


def file_metadata(path):
    return {
        "path": path.relative_to(ROOT_DIR).as_posix(),
        "size_bytes": path.stat().st_size,
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    }


def load_reports():

    reports = {}

    for approach, filename in REPORT_FILES.items():

        report = load_json(filename)

        assert report["approach"] == approach
        assert report["source_integrity_preserved"]

        rows = report["results"]

        assert len(rows) == 30
        assert len({row["case_id"] for row in rows}) == 30

        assert Counter(
            row["actual_status"] for row in rows
        ) == Counter(report["status_counts"])

        provenance = report["qualitative_assessment"]

        assert file_metadata(
            OUTPUT_DIR / provenance["source_report"]
        )["sha256"] == provenance["source_sha256"]

        assert file_metadata(
            OUTPUT_DIR / REVIEW_FILE
        )["sha256"] == provenance["assessment_sha256"]

        assessments = [
            CaseAssessment.model_validate_json(
                json.dumps(row["assessment"])
            )
            for row in rows
        ]

        assert summarize_assessments(
            assessments
        ) == report["summary"]

        reports[approach] = report

    case_sets = [
        {row["case_id"] for row in report["results"]}
        for report in reports.values()
    ]

    assert all(
        ids == case_sets[0] for ids in case_sets
    )

    return reports


def build_summary(reports):

    rows = []

    for approach, report in reports.items():

        s = report["summary"]
        p = report["performance"]
        budget = report.get("budget", {})

        completed = s["completed_investigations"]

        cost = budget.get(
            "estimated_cost_usd",
            p.get("total_llm_cost_usd", 0.0),
        )

        rows.append({
            "approach": approach,

            "total_cases": s["total_cases"],
            "report_expected_cases": s["report_expected_cases"],
            "completed_investigations": completed,

            "expected_status_accuracy": s["expected_status_accuracy"],
            "completion_rate": s["completion_rate"],

            "financial_field_accuracy": s["financial_field_accuracy"],
            "finding_coverage": s["finding_coverage"],
            "preferred_action_coverage": s["preferred_action_coverage"],
            "allowed_action_rate": s["allowed_action_rate"],
            "evidence_reference_rate": s["evidence_reference_rate"],

            "manual_scoring_coverage": s["manual_scoring_coverage"],
            "weighted_quality_score": s["mean_weighted_quality_score"],
            "completion_adjusted_quality_score":
                s["completion_adjusted_quality_score"],

            "critical_violation_cases":
                s["observed_critical_violation_cases"],

            "critical_violation_rate":
                s["observed_critical_violation_rate"],

            "all_cases_mean_ms": p["all_cases"]["mean_ms"],
            "all_cases_p95_ms": p["all_cases"]["p95_ms"],

            "completed_mean_ms":
                p["completed_investigations"]["mean_ms"],

            "completed_median_ms":
                p["completed_investigations"]["median_ms"],

            "completed_p95_ms":
                p["completed_investigations"]["p95_ms"],

            "provider_requests":
                budget.get("logical_provider_requests", 0),

            "preloaded_evidence_results":
                p.get("total_preloaded_evidence_results", 0),

            "deterministic_evidence_calls":
                p.get("total_recorded_evidence_calls", 0),

            "llm_tool_calls":
                p.get("total_llm_executed_tool_calls", 0),

            "input_tokens": p["total_input_tokens"],
            "output_tokens": p["total_output_tokens"],

            "total_tokens":
                p["total_input_tokens"] + p["total_output_tokens"],

            "estimated_cost_usd": cost,

            "estimated_cost_per_completed_report_usd":
                cost / completed if completed else None,
        })

    return rows


def build_category_rows(reports):

    rows = []

    for approach, report in reports.items():

        categories = sorted({
            result["category"]
            for result in report["results"]
        })

        for category in categories:

            selected = [
                result for result in report["results"]
                if result["category"] == category
            ]

            assessments = [
                CaseAssessment.model_validate_json(
                    json.dumps(result["assessment"])
                )
                for result in selected
            ]

            s = summarize_assessments(assessments)

            rows.append({
                "approach": approach,
                "category": category,
                "total_cases": len(selected),
                "expected_status_accuracy":
                    s["expected_status_accuracy"],
                "report_expected_cases":
                    s["report_expected_cases"],
                "completed_investigations":
                    s["completed_investigations"],
                "completion_rate": s["completion_rate"],
                "weighted_quality_score":
                    s["mean_weighted_quality_score"],
                "completion_adjusted_quality_score":
                    s["completion_adjusted_quality_score"],
                "critical_violation_cases":
                    s["observed_critical_violation_cases"],
                "mean_latency_ms": mean(
                    result["latency_ms"]
                    for result in selected
                ),
            })

    return rows


def build_case_rows(reports):

    rows = []

    for approach, report in reports.items():

        for result in report["results"]:

            assessment = result["assessment"]

            rows.append({
                "approach": approach,
                "case_id": result["case_id"],
                "category": result["category"],
                "invoice_id": result["invoice_id"],
                "expected_status": result["expected_status"],
                "actual_status": result["actual_status"],
                "status_correct":
                    result["expected_status"] == result["actual_status"],
                "latency_ms": result["latency_ms"],
                "input_tokens": result["input_tokens"],
                "output_tokens": result["output_tokens"],
                "weighted_score": assessment["weighted_score"],
                "critical_violations": "|".join(
                    assessment["critical_violations"]
                ),
            })

    return rows


def build_paired_comparisons(reports):

    rows = []

    for a, b in combinations(reports, 2):

        results_a = {
            r["case_id"]: r for r in reports[a]["results"]
        }

        results_b = {
            r["case_id"]: r for r in reports[b]["results"]
        }

        both_completed = 0
        a_only = 0
        b_only = 0
        neither = 0

        quality_differences = []

        for case_id, ra in results_a.items():

            rb = results_b[case_id]

            assert ra["expected_status"] == rb["expected_status"]

            if ra["expected_status"] != "COMPLETED":
                continue

            ca = ra["actual_status"] == "COMPLETED"
            cb = rb["actual_status"] == "COMPLETED"

            if ca and cb:

                both_completed += 1

                quality_differences.append(
                    rb["assessment"]["weighted_score"]
                    - ra["assessment"]["weighted_score"]
                )

            elif ca:
                a_only += 1

            elif cb:
                b_only += 1

            else:
                neither += 1

        total = both_completed + a_only + b_only + neither

        rows.append({
            "approach_a": a,
            "approach_b": b,
            "report_expected_cases": total,
            "both_completed": both_completed,
            "a_only_completed": a_only,
            "b_only_completed": b_only,
            "neither_completed": neither,
            "net_additional_completions_b": b_only - a_only,
            "mean_quality_difference_b_minus_a": (
                mean(quality_differences)
                if quality_differences else None
            ),
        })

    return rows


def write_csv(name, rows):

    path = OUTPUT_DIR / f"day14_agent_{name}.csv"

    with path.open(
        "w", encoding="utf-8", newline=""
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=list(rows[0]),
        )

        writer.writeheader()
        writer.writerows(rows)

    return path


def main():

    manifest = load_json(MANIFEST_FILE)

    assert manifest["total_cases"] == 30

    db_source = next(
        item for item in manifest["source_files"]
        if item["path"] == "data/reconflow.db"
    )

    db_path = ROOT_DIR / db_source["path"]

    original_db = file_metadata(db_path)

    assert original_db == db_source

    reports = load_reports()
    review = load_json(REVIEW_FILE)

    summary = build_summary(reports)
    categories = build_category_rows(reports)
    cases = build_case_rows(reports)
    paired = build_paired_comparisons(reports)

    failures = []

    for result in review["noncompleted_case_audit"]:

        row = dict(result)

        row["rejected_draft_risk_tags"] = "|".join(
            row["rejected_draft_risk_tags"]
        )

        failures.append(row)

    critical = [
        row for row in cases
        if row["critical_violations"]
    ]

    assert len(summary) == 3
    assert len(categories) == 27
    assert len(cases) == 90
    assert len(paired) == 3
    assert len(failures) == 18
    assert len(critical) == 3

    sections = {
        "summary": summary,
        "categories": categories,
        "cases": cases,
        "paired": paired,
        "failures": failures,
        "critical": critical,
    }

    output_files = []

    for name, rows in sections.items():

        path = write_csv(name, rows)

        output_files.append(file_metadata(path))

        print(f"{name}: {len(rows)} rows")

    source_paths = [
        OUTPUT_DIR / filename
        for filename in REPORT_FILES.values()
    ]

    source_paths += [
        OUTPUT_DIR / REVIEW_FILE,
        OUTPUT_DIR / MANIFEST_FILE,
        OUTPUT_DIR / "day14_agent_dataset.json",
    ]

    assert file_metadata(db_path) == original_db

    final = {
        "complete": True,
        "source_integrity_verified": True,

        "evaluation_method": (
            "Automated metrics and AI-assisted qualitative assessment"
        ),

        "independent_human_evaluation": False,
        "additional_provider_requests": 0,

        "source_files": [
            file_metadata(path) for path in source_paths
        ],

        "output_files": output_files,

        "dataset_source": original_db,

        **sections,

        "duplicate_json_key_audit":
            review["duplicate_json_key_audit"],

        "trace_scope_audit":
            review["trace_scope_audit"],

        "limitations": manifest["limitations"] + [
            "Qualitative evaluation was AI-assisted, not independent human scoring.",
            "Each LLM approach was evaluated once.",
            "Results are specific to the tested model and configurations.",
            "Financial field accuracy reflects preservation of deterministic values.",
            "Observed safety results do not establish guaranteed safety.",
        ],
    }

    path = OUTPUT_DIR / "day14_agent_final.json"

    path.write_text(
        json.dumps(final, indent=4),
        encoding="utf-8",
    )

    print("\nAGENT BENCHMARK CONSOLIDATED")
    print("Source integrity: PASSED")
    print("Additional API requests: 0")
    print("Final report:", path)


if __name__ == "__main__":
    main()