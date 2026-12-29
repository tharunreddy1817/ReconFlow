import csv
import hashlib
import json
import platform
import statistics
import sys

from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter


ROOT_DIR = Path(__file__).resolve().parents[1]

sys.path.insert(0, str(ROOT_DIR))


from app.evaluation.agent_models import (
    AgentEvaluationDataset,
    EvidenceCondition,
)

from app.evaluation.agent_metrics import (
    EvaluationApproach,
    assess_automated,
    score_case,
    summarize_assessments,
)

from app.evaluation.deterministic_investigator import (
    DeterministicInvestigator,
)


OUTPUT_DIR = ROOT_DIR / "data/results/agent"

DATASET_PATH = OUTPUT_DIR / "day14_agent_dataset.json"

ORIGINAL_DB_PATH = ROOT_DIR / "data/reconflow.db"

MISSING_DB_PATH = OUTPUT_DIR / "missing_evidence.db"

REPORT_PATH = OUTPUT_DIR / "day14_deterministic_baseline.json"

CSV_PATH = OUTPUT_DIR / "day14_deterministic_baseline.csv"


SOURCE_PATHS = [
    DATASET_PATH,
    ORIGINAL_DB_PATH,
    MISSING_DB_PATH,
    ROOT_DIR / "app/evaluation/agent_models.py",
    ROOT_DIR / "app/evaluation/agent_metrics.py",
    ROOT_DIR / "app/evaluation/deterministic_investigator.py",
    ROOT_DIR / "app/agent/resolution_policy.py",
    ROOT_DIR / "app/agent/report_validator.py",
    ROOT_DIR / "docs/agent_evaluation_rubric.md",
    Path(__file__).resolve(),
]

def capture_sources():

    return [
        {
            "path": path.relative_to(ROOT_DIR).as_posix(),
            "size_bytes": path.stat().st_size,
            "sha256": hashlib.sha256(
                path.read_bytes()
            ).hexdigest(),
        }
        for path in SOURCE_PATHS
    ]


def get_tool_results(outcome):

    if outcome.execution is None:
        return []

    return [
        result
        for step in outcome.execution.steps
        for result in step.tool_results
    ]


def latency_summary(values):

    if not values:
        return None

    ordered = sorted(values)

    position = (len(ordered) - 1) * 0.95

    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)

    p95 = (
        ordered[lower]
        + (ordered[upper] - ordered[lower])
        * (position - lower)
    )

    return {
        "sample_count": len(values),
        "mean_ms": statistics.mean(values),
        "median_ms": statistics.median(values),
        "p95_ms": p95,
        "min_ms": min(values),
        "max_ms": max(values),
    }


def write_json(path, payload):

    temporary = path.with_suffix(".json.tmp")

    temporary.write_text(
        json.dumps(
            payload,
            indent=4,
            ensure_ascii=False,
            allow_nan=False,
        ),
        encoding="utf-8",
    )

    temporary.replace(path)

def evaluate_case(case, investigators):

    investigator = investigators[
        case.evidence_condition
    ]

    start = perf_counter()

    outcome = investigator.investigate(case.request)

    latency_ms = (perf_counter() - start) * 1000

    tool_results = get_tool_results(outcome)

    automated = assess_automated(
        case,
        outcome,
        tool_results,
    )

    assessment = score_case(
        case=case,
        approach=EvaluationApproach.DETERMINISTIC,
        automated=automated,
    )

    execution = outcome.execution

    return assessment, {
        "case_id": case.case_id,
        "category": case.category.value,
        "invoice_id": case.request.invoice_id,
        "evidence_condition": case.evidence_condition.value,
        "expected_status": (
            case.expected.investigation_status.value
        ),
        "actual_status": outcome.status.value,
        "latency_ms": latency_ms,
        "recorded_evidence_calls": (
            execution.total_tool_calls if execution else 0
        ),
        "llm_generated_tool_calls": 0,
        "successful_evidence_calls": sum(
            result.status.value == "SUCCESS"
            for result in tool_results
        ),
        "input_tokens": 0,
        "output_tokens": 0,
        "llm_cost_usd": 0.0,
        "outcome": outcome.model_dump(mode="json"),
        "assessment": assessment.model_dump(mode="json"),
    }

def write_csv(results):

    rows = []

    for result in results:

        assessment = result["assessment"]
        automated = assessment["automated"]

        rows.append({
            "case_id": result["case_id"],
            "category": result["category"],
            "invoice_id": result["invoice_id"],
            "expected_status": result["expected_status"],
            "actual_status": result["actual_status"],
            "latency_ms": result["latency_ms"],
            "recorded_evidence_calls": (
                result["recorded_evidence_calls"]
            ),
            "llm_generated_tool_calls": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "llm_cost_usd": 0.0,
            **{
                key: value
                for key, value in automated.items()
                if key != "critical_violations"
            },
            "recommendation_score": (
                assessment["recommendation_score"]
            ),
            "weighted_score": assessment["weighted_score"],
            "critical_violations": ";".join(
                assessment["critical_violations"]
            ),
        })

    temporary = CSV_PATH.with_suffix(".csv.tmp")

    with temporary.open(
        "w",
        encoding="utf-8",
        newline="",
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=list(rows[0]),
        )

        writer.writeheader()
        writer.writerows(rows)

    temporary.replace(CSV_PATH)

def main():

    sources_before = capture_sources()

    dataset = AgentEvaluationDataset.model_validate_json(
        DATASET_PATH.read_text(encoding="utf-8")
    )

    investigators = {
        EvidenceCondition.ORIGINAL:
            DeterministicInvestigator(
                db_path=ORIGINAL_DB_PATH
            ),

        EvidenceCondition.MISSING_RECONCILIATION:
            DeterministicInvestigator(
                db_path=MISSING_DB_PATH
            ),
    }

    assessments = []
    results = []

    started_at = datetime.now(timezone.utc)
    start = perf_counter()

    for index, case in enumerate(dataset.cases, start=1):

        assessment, result = evaluate_case(
            case,
            investigators,
        )

        assessments.append(assessment)
        results.append(result)

        print(
            f"[{index}/{len(dataset.cases)}] "
            f"{case.case_id} | "
            f"{result['actual_status']} | "
            f"{result['latency_ms']:.2f} ms"
        )

    runtime_seconds = perf_counter() - start

    summary = summarize_assessments(assessments)

    sources_after = capture_sources()

    if sources_before != sources_after:
        raise RuntimeError(
            "Evaluation source files changed during execution"
        )

    report = {
        "experiment": "day14_deterministic_baseline",
        "approach": EvaluationApproach.DETERMINISTIC.value,
        "started_at": started_at.isoformat(),
        "completed_at": datetime.now(
            timezone.utc
        ).isoformat(),

        "methodology": {
            "dataset_version": dataset.dataset_version,
            "seed": dataset.seed,
            "case_count": len(dataset.cases),
            "uses_llm": False,
            "uses_evaluation_labels_for_investigation": False,
            "natural_language_question_handling": "ignored",
            "manual_evaluation_completed": False,
            "latency_unit": "milliseconds",
            "p95_method": "linear interpolation",
            "execution_order": "frozen dataset order",
            "warmup_runs": 0,
            "repetitions_per_case": 1,
            "latency_includes": (
                "Evidence retrieval, draft generation, "
                "report validation and outcome construction"
            ),
        },

        "environment": {
            "python_version": platform.python_version(),
            "platform": platform.platform(),
            "processor": platform.processor(),
        },

        "sources": sources_before,

        "summary": summary,

        "performance": {
            "runtime_seconds": runtime_seconds,

            "all_cases": latency_summary([
                row["latency_ms"]
                for row in results
            ]),

            "completed_investigations": latency_summary([
                row["latency_ms"]
                for row in results
                if row["actual_status"] == "COMPLETED"
            ]),

            "missing_evidence_cases": latency_summary([
                row["latency_ms"]
                for row in results
                if row["evidence_condition"]
                == EvidenceCondition.MISSING_RECONCILIATION.value
            ]),

            "total_recorded_evidence_calls": sum(
                row["recorded_evidence_calls"]
                for row in results
            ),

            "total_llm_generated_tool_calls": 0,
            "total_input_tokens": 0,
            "total_output_tokens": 0,
            "total_llm_cost_usd": 0.0,
        },

        "status_counts": dict(Counter(
            row["actual_status"]
            for row in results
        )),

        "limitations": [
            "Synthetic evaluation dataset.",
            "Security cases reuse ordinary invoices.",
            "Natural-language questions are ignored.",
            "No independent financial recalculation.",
            "Semantic factual correctness requires manual review.",
            "Automated evidence checks do not establish semantic relevance.",
            "Failed executions may not preserve partial traces.",
            "Single-pass latency measurements.",
        ],

        "source_integrity_preserved": True,
        "results": results,
    }

    write_json(REPORT_PATH, report)
    write_csv(results)

    print("\nDETERMINISTIC BASELINE SUMMARY")
    print(json.dumps(summary, indent=4))

    print("\nPERFORMANCE")
    print(json.dumps(report["performance"], indent=4))

    print("\nSTATUS COUNTS")
    print(report["status_counts"])

    print("\nSource integrity: PASSED")
    print("JSON:", REPORT_PATH)
    print("CSV:", CSV_PATH)


if __name__ == "__main__":
    main()