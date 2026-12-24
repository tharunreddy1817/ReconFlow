import argparse
import json

from pathlib import Path

from app.agent.config import load_agent_config

from app.agent.executor import AgentExecutor

from app.agent.models import (
    AgentStatus,
    InvestigationRequest,
    ToolCall,
)

from app.agent.providers import (
    FinishReason,
    MockProvider,
    ProviderResponse,
)

from app.agent.tools.base import (
    DEFAULT_DB_PATH,
    read_only_connection,
)

from app.database.repository import (
    get_all_invoice_ids,
)


def build_mock_provider(
    invoice_id: str,
) -> MockProvider:

    return MockProvider([

        ProviderResponse(
            finish_reason=FinishReason.TOOL_CALLS,

            tool_calls=[
                ToolCall(
                    call_id="mock-call-001",

                    tool_name="get_invoice",

                    arguments={
                        "invoice_id": invoice_id
                    },
                )
            ],
        ),

        ProviderResponse(
            finish_reason=FinishReason.TOOL_CALLS,

            tool_calls=[
                ToolCall(
                    call_id="mock-call-002",

                    tool_name="get_matching_evidence",

                    arguments={
                        "invoice_id": invoice_id
                    },
                )
            ],
        ),

        ProviderResponse(
            finish_reason=FinishReason.STOP,

            content=(
                "Mock investigation execution completed. "
                "This is a scripted test response, not "
                "an AI-generated financial analysis. "
                "Inspect the recorded tool results "
                "to verify retrieved evidence."
            ),
        ),

    ])


def resolve_invoice_id(
    invoice_id: str | None,
    db_path: Path,
) -> str:

    if invoice_id:

        return invoice_id

    with read_only_connection(db_path) as conn:

        invoice_ids = get_all_invoice_ids(conn)

    if not invoice_ids:

        raise ValueError(
            "No invoices available for investigation"
        )

    return invoice_ids[0]


def main() -> int:

    parser = argparse.ArgumentParser(
        description=(
            "Run a ReconFlow invoice investigation"
        )
    )

    parser.add_argument(
        "--invoice-id",
        default=None,
    )

    parser.add_argument(
        "--question",
        default=None,
    )

    parser.add_argument(
        "--mode",
        choices=["mock", "live"],
        default="mock",
    )

    parser.add_argument(
        "--db-path",
        type=Path,
        default=DEFAULT_DB_PATH,
    )

    parser.add_argument(
        "--output",
        type=Path,
        default=None,
    )

    args = parser.parse_args()

    config = load_agent_config()

    invoice_id = resolve_invoice_id(
        args.invoice_id,
        args.db_path,
    )

    provider = None

    if args.mode == "mock":

        provider = build_mock_provider(
            invoice_id
        )

    executor = AgentExecutor(
        config=config,
        provider=provider,
        db_path=args.db_path,
    )

    request = InvestigationRequest(
        invoice_id=invoice_id,
        question=args.question,
    )

    print("=" * 60)
    print("RECONFLOW AGENT INVESTIGATION")
    print("=" * 60)

    print("Mode:", args.mode)
    print("Invoice:", invoice_id)

    result = executor.investigate(request)

    print("\nEXECUTION SUMMARY")
    print("Execution ID:", result.execution_id)
    print("Status:", result.status.value)
    print("Steps:", len(result.steps))
    print("Tool calls:", result.total_tool_calls)
    print("Input tokens:", result.total_input_tokens)
    print("Output tokens:", result.total_output_tokens)

    print("\nINVESTIGATION TRACE")

    for step in result.steps:

        print(f"\nStep {step.step_number}")

        for call in step.tool_calls:

            print("Requested:", call.tool_name)

        for tool_result in step.tool_results:

            print(
                "Result:",
                tool_result.tool_name,
                tool_result.status.value,
            )

            if tool_result.error_message:

                print(
                    "Error:",
                    tool_result.error_message,
                )

    if result.final_response:

        print("\nFINAL RESPONSE")
        print(result.final_response)

    if result.error_message:

        print("\nEXECUTION ERROR")
        print(result.error_message)

    if args.output:

        args.output.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        payload = result.model_dump(
            mode="json"
        )

        payload["execution_mode"] = args.mode

        with args.output.open(
            "w",
            encoding="utf-8",
        ) as file:

            json.dump(
                payload,
                file,
                indent=2,
                ensure_ascii=False,
            )

        print("\nSaved result:", args.output)

    return (
        0
        if result.status == AgentStatus.COMPLETED
        else 1
    )


if __name__ == "__main__":

    raise SystemExit(main())