import argparse
import hashlib
import json
import math
import sys

from datetime import datetime, timezone
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parents[1]

sys.path.insert(0, str(ROOT_DIR))


from app.agent.config import load_agent_config

from app.agent.providers.factory import create_provider

from app.evaluation.agent_models import (
    AgentEvaluationDataset,
)

from app.evaluation.agent_metrics import (
    EvaluationApproach,
)

from app.evaluation.agent_runner import (
    evaluate_dataset,
    summarize_execution_metrics,
)

from app.evaluation.budget_provider import (
    BudgetControlledProvider,
)

from scripts.evaluate_deterministic_agent import (
    latency_summary,
    write_json,
)


OUTPUT_DIR = ROOT_DIR / "data/results/agent"

DATASET_PATH = OUTPUT_DIR / "day14_agent_dataset.json"

ORIGINAL_DB_PATH = ROOT_DIR / "data/reconflow.db"

MISSING_DB_PATH = OUTPUT_DIR / "missing_evidence.db"

CONFIG_PATH = ROOT_DIR / "config/agent/default.json"


def parse_args():

    parser = argparse.ArgumentParser(
        description="ReconFlow LLM investigation evaluation"
    )

    parser.add_argument(
        "--approach",
        required=True,
        choices=["fixed-context", "tool-calling"],
    )

    parser.add_argument(
        "--live",
        action="store_true",
    )

    parser.add_argument(
        "--confirm-live",
        action="store_true",
    )

    parser.add_argument(
        "--max-requests",
        type=int,
        default=250,
    )

    parser.add_argument(
        "--max-cost-usd",
        type=float,
    )

    parser.add_argument(
        "--input-price",
        type=float,
    )

    parser.add_argument(
        "--output-price",
        type=float,
    )

    parser.add_argument(
        "--case-id",
        action="append",
    )

    return parser.parse_args()


def capture_sources():

    paths = [
        DATASET_PATH,
        ORIGINAL_DB_PATH,
        MISSING_DB_PATH,
        CONFIG_PATH,
    ]

    paths.extend(
        sorted(
            (ROOT_DIR / "app/agent").rglob("*.py")
        )
    )

    paths.extend(
        sorted(
            (ROOT_DIR / "app/evaluation").glob("*.py")
        )
    )

    paths.append(Path(__file__).resolve())

    return [
        {
            "path": path.relative_to(ROOT_DIR).as_posix(),
            "sha256": hashlib.sha256(
                path.read_bytes()
            ).hexdigest(),
            "size_bytes": path.stat().st_size,
        }
        for path in paths
    ]


def select_dataset(dataset, case_ids):

    if not case_ids:
        return dataset

    if len(case_ids) != len(set(case_ids)):
        raise ValueError("Duplicate requested case IDs")

    selected = [
        case
        for case in dataset.cases
        if case.case_id in case_ids
    ]

    if len(selected) != len(case_ids):
        raise ValueError("Unknown evaluation case ID")

    return dataset.model_copy(
        update={"cases": selected}
    )

def validate_live_arguments(args):

    if not args.confirm_live:

        raise SystemExit(
            "Live execution requires --confirm-live"
        )

    if args.max_requests <= 0:

        raise SystemExit(
            "Maximum requests must be positive"
        )

    if (
        args.max_cost_usd is None
        or not math.isfinite(args.max_cost_usd)
        or args.max_cost_usd <= 0
    ):

        raise SystemExit(
            "A positive spending threshold is required"
        )

    for price in [
        args.input_price,
        args.output_price,
    ]:

        if (
            price is None
            or not math.isfinite(price)
            or price <= 0
        ):

            raise SystemExit(
                "Valid input and output token prices "
                "are required"
            )


def main():

    args = parse_args()

    approach = {
        "fixed-context":
            EvaluationApproach.FIXED_CONTEXT_LLM,

        "tool-calling":
            EvaluationApproach.TOOL_CALLING_AGENT,

    }[args.approach]

    config = load_agent_config(CONFIG_PATH)

    # Disable automatic retries for evaluation cost control.
    # Production configuration remains unchanged.

    config = config.model_copy(
        update={"max_retries": 0}
    )

    dataset = AgentEvaluationDataset.model_validate_json(
        DATASET_PATH.read_text(encoding="utf-8")
    )

    dataset = select_dataset(
        dataset,
        args.case_id,
    )

    print("Approach:", approach.value)
    print("Model:", config.model_name)
    print("Cases:", len(dataset.cases))
    print("Max steps:", config.max_steps)
    print("Max output tokens:", config.max_output_tokens)
    print("Provider retries:", config.max_retries)

    if not args.live:

        print("\nDRY RUN")
        print("Live API requests: 0")
        return

    validate_live_arguments(args)

    sources_before = capture_sources()

    provider = BudgetControlledProvider(
        provider=create_provider(config),
        max_requests=args.max_requests,
        max_cost_usd=args.max_cost_usd,
        input_price_per_million=args.input_price,
        output_price_per_million=args.output_price,
    )

    run_id = datetime.now(timezone.utc).strftime(
        "%Y%m%dT%H%M%S%fZ"
    )

    output_prefix = (
        f"day14_{args.approach}_{run_id}"
    )

    checkpoint_path = (
        OUTPUT_DIR / f"{output_prefix}.jsonl"
    )

    report_path = (
        OUTPUT_DIR / f"{output_prefix}.json"
    )

    started_at = datetime.now(timezone.utc)

    def checkpoint(result):

        record = {
            "result": result,
            "budget": provider.summary(),
        }

        with checkpoint_path.open(
            "a",
            encoding="utf-8",
        ) as file:

            file.write(
                json.dumps(
                    record,
                    ensure_ascii=False,
                    allow_nan=False,
                ) + "\n"
            )

        print(
            result["case_id"],
            result["actual_status"],
            f"{result['latency_ms']:.2f} ms",
            f"${provider.estimated_cost_usd:.6f}",
        )

    report = evaluate_dataset(
        dataset=dataset,
        approach=approach,
        config=config,
        original_db_path=ORIGINAL_DB_PATH,
        missing_db_path=MISSING_DB_PATH,
        provider=provider,
        on_result=checkpoint,
    )

    report["run_id"] = run_id
    report["execution_mode"] = "live"

    report["started_at"] = started_at.isoformat()

    report["completed_at"] = (
        datetime.now(timezone.utc).isoformat()
    )

    report["configuration"] = config.model_dump(
        mode="json"
    )

    report["case_ids"] = [
        case.case_id
        for case in dataset.cases
    ]

    report["full_dataset"] = args.case_id is None

    report["sources"] = sources_before

    report["source_integrity_preserved"] = (
        sources_before == capture_sources()
    )

    report["performance"] = {
        "all_cases": latency_summary([
            row["latency_ms"]
            for row in report["results"]
        ]),
        "completed_investigations": latency_summary([
            row["latency_ms"]
            for row in report["results"]
            if row["actual_status"] == "COMPLETED"
        ]),
        **summarize_execution_metrics(
            report["results"]
        ),
    }

    report["budget"] = provider.summary()

    report["pricing"] = {
        "input_usd_per_million": args.input_price,
        "output_usd_per_million": args.output_price,
        "cost_type": "estimated_from_reported_usage",
    }

    report["manual_evaluation_completed"] = False

    write_json(report_path, report)

    print("\nEVALUATION SUMMARY")
    print(json.dumps(report["summary"], indent=4))

    print("\nBUDGET SUMMARY")
    print(json.dumps(report["budget"], indent=4))

    print("\nReport:", report_path)
    print("Checkpoint:", checkpoint_path)

    if not report["source_integrity_preserved"]:

        raise RuntimeError(
            "Evaluation sources changed during execution"
        )


if __name__ == "__main__":
    main()