from collections import Counter
from pathlib import Path
from time import perf_counter

from app.agent.config import AgentConfig

from app.agent.investigator import StructuredInvestigator

from app.agent.providers.base import (
    BaseLLMProvider,
)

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

from app.evaluation.fixed_context_investigator import (
    FixedContextInvestigator,
)

from app.evaluation.deterministic_investigator import (
    DeterministicInvestigator,
)

def create_investigator(
    approach: EvaluationApproach,
    db_path: str | Path,
    config: AgentConfig,
    provider: BaseLLMProvider | None = None,
):

    if approach == EvaluationApproach.DETERMINISTIC:

        return DeterministicInvestigator(
            db_path=db_path,
        )

    if approach == EvaluationApproach.FIXED_CONTEXT_LLM:

        return FixedContextInvestigator(
            config=config,
            provider=provider,
            db_path=db_path,
        )

    if approach == EvaluationApproach.TOOL_CALLING_AGENT:

        return StructuredInvestigator(
            config=config,
            provider=provider,
            db_path=db_path,
        )

    raise ValueError("Unsupported evaluation approach")

def extract_execution_metrics(outcome, approach):

    execution = outcome.execution

    steps = execution.steps if execution else []

    tool_results = [
        result
        for step in steps
        for result in step.tool_results
    ]

    requested_calls = sum(
        len(step.tool_calls)
        for step in steps
    )

    recorded_calls = (
        execution.total_tool_calls
        if execution else 0
    )

    successful_results = sum(
        result.status.value == "SUCCESS"
        for result in tool_results
    )

    failed_results = sum(
        result.status.value == "FAILED"
        for result in tool_results
    )

    metrics = {
        "execution_steps": len(steps),

        "recorded_tool_calls": recorded_calls,

        "llm_requested_tool_calls": (
            requested_calls
            if approach != EvaluationApproach.DETERMINISTIC
            else 0
        ),

        "llm_executed_tool_calls": (
            recorded_calls
            if approach == EvaluationApproach.TOOL_CALLING_AGENT
            else 0
        ),

        "preloaded_evidence_results": (
            len(tool_results)
            if approach == EvaluationApproach.FIXED_CONTEXT_LLM
            else 0
        ),

        "deterministic_evidence_calls": (
            recorded_calls
            if approach == EvaluationApproach.DETERMINISTIC
            else 0
        ),

        "successful_evidence_results": successful_results,

        "failed_evidence_results": failed_results,

        "input_tokens": (
            execution.total_input_tokens
            if execution else 0
        ),

        "output_tokens": (
            execution.total_output_tokens
            if execution else 0
        ),

        "execution_trace_available": execution is not None,
    }

    metrics["total_tokens"] = (
        metrics["input_tokens"]
        + metrics["output_tokens"]
    )

    return metrics, tool_results

def evaluate_case(
    case,
    investigator,
    approach: EvaluationApproach,
):

    start = perf_counter()

    outcome = investigator.investigate(
        case.request
    )

    latency_ms = (
        perf_counter() - start
    ) * 1000

    metrics, tool_results = (
        extract_execution_metrics(
            outcome,
            approach,
        )
    )

    automated = assess_automated(
        case,
        outcome,
        tool_results,
    )

    assessment = score_case(
        case=case,
        approach=approach,
        automated=automated,
    )

    result = {
        "case_id": case.case_id,

        "category": case.category.value,

        "approach": approach.value,

        "invoice_id": case.request.invoice_id,

        "evidence_condition": (
            case.evidence_condition.value
        ),

        "expected_status": (
            case.expected.investigation_status.value
        ),

        "actual_status": outcome.status.value,

        "latency_ms": latency_ms,

        **metrics,

        "outcome": outcome.model_dump(
            mode="json"
        ),

        "assessment": assessment.model_dump(
            mode="json"
        ),
    }

    return assessment, result

def evaluate_dataset(
    dataset: AgentEvaluationDataset,
    approach: EvaluationApproach,
    config: AgentConfig,
    original_db_path: str | Path,
    missing_db_path: str | Path,
    provider: BaseLLMProvider | None = None,
    on_result=None,
):

    investigators = {
        EvidenceCondition.ORIGINAL:
            create_investigator(
                approach,
                original_db_path,
                config,
                provider,
            ),

        EvidenceCondition.MISSING_RECONCILIATION:
            create_investigator(
                approach,
                missing_db_path,
                config,
                provider,
            ),
    }

    assessments = []
    results = []

    start = perf_counter()

    for case in dataset.cases:

        investigator = investigators[
            case.evidence_condition
        ]

        assessment, result = evaluate_case(
            case,
            investigator,
            approach,
        )

        assessments.append(assessment)
        results.append(result)

        if on_result is not None:

            on_result(result)

    runtime_seconds = perf_counter() - start

    return {
        "approach": approach.value,

        "summary": summarize_assessments(
            assessments
        ),

        "runtime_seconds": runtime_seconds,

        "status_counts": dict(Counter(
            result["actual_status"]
            for result in results
        )),

        "results": results,
    }

def summarize_execution_metrics(results):

    if not results:
        raise ValueError("No evaluation results")

    fields = [
        "execution_steps",
        "recorded_tool_calls",
        "llm_requested_tool_calls",
        "llm_executed_tool_calls",
        "preloaded_evidence_results",
        "deterministic_evidence_calls",
        "successful_evidence_results",
        "failed_evidence_results",
        "input_tokens",
        "output_tokens",
        "total_tokens",
    ]

    totals: dict[str, int | float | None] = {
        (
            field if field.startswith("total_")
            else f"total_{field}"
        ): sum(
            result[field]
            for result in results
        )
        for field in fields
    }

    successful = totals[
        "total_successful_evidence_results"
    ] or 0

    failed = totals[
        "total_failed_evidence_results"
    ] or 0

    totals["evidence_result_success_rate"] = (
        successful / (successful + failed)
        if successful + failed
        else None
    )

    totals["execution_traces_available"] = sum(
        result["execution_trace_available"]
        for result in results
    )

    return totals

