import json
import pytest

from app.agent.config import load_agent_config

from app.agent.models import (
    InvestigationRequest,
    ToolCall,
)

from app.agent.investigation_models import (
    InvestigationStatus,
)

from app.agent.providers.base import (
    FinishReason,
    ProviderError,
    ProviderResponse,
    ProviderRequestError,
    TokenUsage,
)

from app.agent.providers.mock_provider import MockProvider

from app.evaluation.agent_metrics import (
    EvaluationApproach,
)

from app.evaluation.agent_runner import (
    evaluate_dataset,
    summarize_execution_metrics,
    extract_execution_metrics,
)

from app.evaluation.fixed_context_investigator import (
    FixedContextInvestigator,
)

from app.evaluation.deterministic_investigator import (
    DeterministicInvestigator,
)

from app.evaluation.budget_provider import (
    BudgetControlledProvider,
)

@pytest.fixture(scope="module")
def config():

    return load_agent_config().model_copy(
        update={"max_retries": 0}
    )


@pytest.fixture(scope="module")
def dataset(agent_evaluation_dataset):
    return agent_evaluation_dataset


@pytest.fixture
def request_data():

    return InvestigationRequest(
        invoice_id="INV-00127"
    )


def build_valid_response(
    request,
    reference_id,
    agent_seed_db,
):
    outcome = DeterministicInvestigator(
        db_path=agent_seed_db
    ).investigate(request)

    assert outcome.report is not None

    draft = outcome.report.draft.model_dump(
        mode="json"
    )

    for section in ["findings", "recommendations"]:

        for item in draft[section]:

            for evidence in item["evidence"]:

                evidence["call_id"] = reference_id

    return ProviderResponse(
        content=json.dumps(draft),
        finish_reason=FinishReason.STOP,
        usage=TokenUsage(
            input_tokens=1000,
            output_tokens=300,
        ),
    )


def build_tool_response(request):

    return ProviderResponse(
        finish_reason=FinishReason.TOOL_CALLS,
        tool_calls=[
            ToolCall(
                call_id="mock-evidence-001",
                tool_name="get_matching_evidence",
                arguments={
                    "invoice_id": request.invoice_id,
                },
            )
        ],
        usage=TokenUsage(
            input_tokens=500,
            output_tokens=50,
        ),
    )

def test_fixed_context_success(
    config,
    request_data,
    agent_seed_db,
):

    provider = MockProvider([
        build_valid_response(
            request_data,
            "fixed-reconciliation-001",
            agent_seed_db,
        )
    ])

    investigator = FixedContextInvestigator(
        config=config,
        provider=provider,
        db_path=agent_seed_db,
    )

    outcome = investigator.investigate(request_data)

    assert outcome.status == InvestigationStatus.COMPLETED
    assert outcome.report is not None
    assert provider.request_count == 1

    assert outcome.execution is not None
    assert outcome.execution.total_tool_calls == 0
    assert outcome.execution.total_input_tokens == 1000
    assert outcome.execution.total_output_tokens == 300

    metrics, evidence = extract_execution_metrics(
        outcome,
        EvaluationApproach.FIXED_CONTEXT_LLM,
    )

    assert len(evidence) == 4
    assert metrics["preloaded_evidence_results"] == 4
    assert metrics["llm_executed_tool_calls"] == 0
    assert metrics["total_tokens"] == 1300


def test_fixed_context_rejects_dynamic_tools(
    config,
    request_data,
    agent_seed_db,
):

    provider = MockProvider([
        build_tool_response(request_data)
    ])

    outcome = FixedContextInvestigator(
        config=config,
        provider=provider,
        db_path=agent_seed_db,
    ).investigate(request_data)

    assert outcome.status == (
        InvestigationStatus.INVALID_RESPONSE
    )

    assert outcome.report is None
    assert outcome.execution is not None
    assert outcome.execution.total_tool_calls == 0

    metrics, _ = extract_execution_metrics(
        outcome,
        EvaluationApproach.FIXED_CONTEXT_LLM,
    )

    assert metrics["llm_requested_tool_calls"] == 1
    assert metrics["llm_executed_tool_calls"] == 0


def test_fixed_context_missing_evidence(
    config,
    request_data,
    agent_missing_evidence_db,
):

    provider = MockProvider([])

    outcome = FixedContextInvestigator(
        config=config,
        provider=provider,
        db_path=agent_missing_evidence_db,
    ).investigate(request_data)

    assert outcome.status == (
        InvestigationStatus.EVIDENCE_UNAVAILABLE
    )

    assert outcome.report is None
    assert provider.request_count == 0


def test_fixed_context_invalid_reference(
    config,
    request_data,
    agent_seed_db,
):

    provider = MockProvider([
        build_valid_response(
            request_data,
            "fabricated-evidence-id",
            agent_seed_db,
        )
    ])

    outcome = FixedContextInvestigator(
        config=config,
        provider=provider,
        db_path=agent_seed_db,
    ).investigate(request_data)

    assert outcome.status == (
        InvestigationStatus.VALIDATION_FAILED
    )

    assert outcome.report is None


@pytest.mark.parametrize(
    "content,finish_reason,expected_status",
    [
        (
            "not valid JSON",
            FinishReason.STOP,
            InvestigationStatus.INVALID_RESPONSE,
        ),
        (
            "",
            FinishReason.STOP,
            InvestigationStatus.INVALID_RESPONSE,
        ),
        (
            None,
            FinishReason.LENGTH,
            InvestigationStatus.LIMIT_REACHED,
        ),
        (
            None,
            FinishReason.REFUSAL,
            InvestigationStatus.EXECUTION_FAILED,
        ),
    ],
)
def test_fixed_context_invalid_responses(
    config,
    request_data,
    content,
    finish_reason,
    expected_status,
    agent_seed_db,
):

    provider = MockProvider([
        ProviderResponse(
            content=content,
            finish_reason=finish_reason,
        )
    ])

    outcome = FixedContextInvestigator(
        config=config,
        provider=provider,
        db_path=agent_seed_db,
    ).investigate(request_data)

    assert outcome.status == expected_status
    assert outcome.report is None


def test_fixed_context_provider_failure(
    config,
    request_data,
    agent_seed_db,
):

    provider = MockProvider([
        ProviderRequestError("Simulated failure")
    ])

    outcome = FixedContextInvestigator(
        config=config,
        provider=provider,
        db_path=agent_seed_db,
    ).investigate(request_data)

    assert outcome.status == (
        InvestigationStatus.EXECUTION_FAILED
    )

    assert outcome.report is None
    assert (
        outcome.error_message is None
        or "Simulated failure" not in outcome.error_message
    )

@pytest.mark.parametrize(
    "approach",
    [
        EvaluationApproach.FIXED_CONTEXT_LLM,
        EvaluationApproach.TOOL_CALLING_AGENT,
    ],
)
def test_shared_runner_llm_approaches(
    config,
    dataset,
    request_data,
    approach,
    agent_seed_db,
    agent_missing_evidence_db,
):

    selected = dataset.model_copy(
        update={
            "cases": [
                case for case in dataset.cases
                if case.case_id in [
                    "AGENT-001",
                    "AGENT-028",
                ]
            ]
        }
    )

    responses: list[ProviderResponse | ProviderError]

    if approach == EvaluationApproach.FIXED_CONTEXT_LLM:

        responses = [
            build_valid_response(
                request_data,
                "fixed-reconciliation-001",
                agent_seed_db,
            )
        ]

        expected_requests = 1
        expected_tools = 0
        expected_tokens = 1300

    else:

        responses = [
            build_tool_response(request_data),
            build_valid_response(
                request_data,
                "mock-evidence-001",
                agent_seed_db,
            ),
        ]

        expected_requests = 2
        expected_tools = 1
        expected_tokens = 1850

    provider = MockProvider(responses)

    checkpoints = []

    report = evaluate_dataset(
        dataset=selected,
        approach=approach,
        config=config,
        original_db_path=agent_seed_db,
        missing_db_path=agent_missing_evidence_db,
        provider=provider,
        on_result=checkpoints.append,
    )

    assert report["summary"]["total_cases"] == 2

    assert (
        report["summary"]["expected_status_accuracy"]
        == 1.0
    )

    assert report["status_counts"] == {
        "COMPLETED": 1,
        "EVIDENCE_UNAVAILABLE": 1,
    }

    assert provider.request_count == expected_requests

    assert len(checkpoints) == 2

    metrics = summarize_execution_metrics(
        report["results"]
    )

    assert (
        metrics["total_llm_executed_tool_calls"]
        == expected_tools
    )

    assert metrics["total_tokens"] == expected_tokens

    assert (
        report["summary"]["mean_weighted_quality_score"]
        is None
    )

def build_budget_provider(
    responses,
    max_requests=2,
    max_cost=1.0,
):

    return BudgetControlledProvider(
        provider=MockProvider(responses),
        max_requests=max_requests,
        max_cost_usd=max_cost,
        input_price_per_million=0.40,
        output_price_per_million=1.60,
    )


def sample_response():

    return ProviderResponse(
        content="Mock response",
        finish_reason=FinishReason.STOP,
        usage=TokenUsage(
            input_tokens=1000,
            output_tokens=500,
        ),
    )


def test_budget_token_accounting():

    provider = build_budget_provider([
        sample_response()
    ])

    provider.generate([], [])

    assert provider.request_count == 1
    assert provider.input_tokens == 1000
    assert provider.output_tokens == 500

    assert provider.estimated_cost_usd == pytest.approx(
        0.0012
    )


def test_budget_request_limit():

    provider = build_budget_provider(
        [sample_response()],
        max_requests=1,
    )

    provider.generate([], [])

    assert provider.budget_exhausted

    with pytest.raises(ProviderRequestError):

        provider.generate([], [])

    assert provider.request_count == 1


def test_budget_spending_threshold():

    provider = build_budget_provider(
        [sample_response()],
        max_cost=0.001,
    )

    provider.generate([], [])

    assert provider.budget_exhausted

    with pytest.raises(ProviderRequestError):

        provider.generate([], [])

    assert provider.request_count == 1


def test_budget_failed_request_accounting():

    provider = build_budget_provider([
        ProviderRequestError("Mock failure")
    ])

    with pytest.raises(ProviderRequestError):

        provider.generate([], [])

    assert provider.request_count == 1
    assert provider.failed_requests == 1


@pytest.mark.parametrize(
    "max_requests,max_cost",
    [
        (0, 1.0),
        (-1, 1.0),
        (1, 0),
        (1, -1.0),
    ],
)
def test_invalid_budget_limits(
    max_requests,
    max_cost,
):

    with pytest.raises(ValueError):

        build_budget_provider(
            [],
            max_requests=max_requests,
            max_cost=max_cost,
        )

