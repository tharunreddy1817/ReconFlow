import argparse
import hashlib
import json
import platform
import sqlite3
import tempfile

from contextlib import closing
from pathlib import Path
from statistics import mean
from time import perf_counter

import numpy as np
from sentence_transformers import SentenceTransformer

from app.matching.config import (
    MatchingConfig,
    MatchingStrategy,
)

from app.reconciliation.engine import (
    reconcile_invoice,
    get_all_invoice_ids,
    get_transaction_bundle,
)

from app.evaluation.reconciliation_metrics import (
    calculate_mapping_safety_metrics,
    calculate_operational_metrics,
    calculate_financial_metrics,
    calculate_reconciliation_latency,
)

from scripts.evaluate_reconciliation import (
    load_ground_truth,
    evaluate_exception_detection,
    evaluate_reconciliation_status,
    evaluate_product_matching,
    calculate_metrics,
)


ROOT_DIR = Path(__file__).resolve().parents[1]

DB_PATH = ROOT_DIR / "data" / "reconflow.db"

CONFIG_DIR = ROOT_DIR / "config" / "matching"

GROUND_TRUTH_PATH = (
    ROOT_DIR
    / "data"
    / "ground_truth"
    / "reconciliation_labels.json"
)

OUTPUT_DIR = (
    ROOT_DIR / "data" / "results" / "reconciliation"
)

STRATEGY_CONFIGS = {
    "EXACT": "baseline.json",
    "FUZZY": "production.json",
    "HYBRID": "hybrid.json",
}


class _SentenceTransformerEmbeddingAdapter:

    def __init__(
        self,
        model: SentenceTransformer,
    ) -> None:
        self._model = model

    def encode(
        self,
        sentences: list[str],
        *,
        normalize_embeddings: bool,
        convert_to_numpy: bool,
        show_progress_bar: bool,
    ) -> np.ndarray:
        return np.asarray(
            self._model.encode(
                sentences,
                normalize_embeddings=normalize_embeddings,
                convert_to_numpy=convert_to_numpy,
                show_progress_bar=show_progress_bar,
            )
        )


def file_metadata(path: Path) -> dict:

    return {
        "path": path.relative_to(ROOT_DIR).as_posix(),
        "size_bytes": path.stat().st_size,
        "sha256": hashlib.sha256(
            path.read_bytes()
        ).hexdigest(),
    }


def capture_source_metadata() -> list[dict]:

    paths = [
        DB_PATH,
        GROUND_TRUTH_PATH,
        *sorted(CONFIG_DIR.glob("*.json")),
    ]

    return [
        file_metadata(path)
        for path in paths
    ]


def open_read_only(
    path: Path,
) -> sqlite3.Connection:

    conn = sqlite3.connect(
        f"{path.resolve().as_uri()}?mode=ro",
        uri=True,
    )

    conn.row_factory = sqlite3.Row

    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA query_only = ON")

    return conn


def create_database_snapshot(
    destination: Path,
) -> None:

    with closing(open_read_only(DB_PATH)) as source:

        with closing(
            sqlite3.connect(destination)
        ) as target:

            source.backup(target)


def validate_database(
    conn: sqlite3.Connection,
) -> dict:

    integrity = [
        row[0]
        for row in conn.execute(
            "PRAGMA integrity_check"
        )
    ]

    violations = [
        tuple(row)
        for row in conn.execute(
            "PRAGMA foreign_key_check"
        )
    ]

    if integrity != ["ok"]:
        raise RuntimeError(
            f"Database integrity failure: {integrity}"
        )

    if violations:
        raise RuntimeError(
            f"Foreign key violations: {violations}"
        )

    counts = {}

    for table in (
        "purchase_orders",
        "goods_receipts",
        "invoices",
    ):

        counts[table] = conn.execute(
            f"SELECT COUNT(*) FROM {table}"
        ).fetchone()[0]

    expected = {
        "purchase_orders": 300,
        "goods_receipts": 270,
        "invoices": 330,
    }

    if counts != expected:
        raise ValueError(
            f"Unexpected dataset counts: {counts}"
        )

    return {
        "integrity": "ok",
        "foreign_key_violations": 0,
        "table_counts": counts,
    }


def build_authorized_catalogs(
    conn: sqlite3.Connection,
    labels: list[dict],
) -> dict[str, set[str]]:

    catalogs = {}

    for label in labels:

        po_id = label["po_id"]

        bundle = get_transaction_bundle(
            conn,
            po_id,
        )

        if bundle is None:
            raise ValueError(
                f"Missing purchase order: {po_id}"
            )

        po = bundle["purchase_order"]

        catalogs[po_id] = {
            item.product_id
            for item in po.items
            if item.product_id is not None
        }

    return catalogs


def load_experiment_config(
    strategy: str,
) -> MatchingConfig:

    path = (
        CONFIG_DIR / STRATEGY_CONFIGS[strategy]
    )

    configuration = json.loads(
        path.read_text(encoding="utf-8")
    )

    configuration["strategy"] = (
        MatchingStrategy(strategy).value
    )

    return MatchingConfig.model_validate(
        configuration
    )


def summarize_exception_metrics(
    evaluation: dict,
) -> dict:

    categories = {}

    total_tp = 0
    total_fp = 0
    total_fn = 0

    for category, counts in (
        evaluation["statistics"].items()
    ):

        tp = counts["tp"]
        fp = counts["fp"]
        fn = counts["fn"]
        tn = counts["tn"]

        categories[category] = {
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "tn": tn,
            "support": tp + fn,
            **calculate_metrics(tp, fp, fn),
        }

        total_tp += tp
        total_fp += fp
        total_fn += fn

    micro = calculate_metrics(
        total_tp,
        total_fp,
        total_fn,
    )

    macro = {
        metric: mean(
            category[metric]
            for category in categories.values()
        )
        for metric in (
            "precision",
            "recall",
            "f1",
        )
    }

    return {
        "total_scenarios": evaluation["total"],
        "correct_scenarios": evaluation["correct"],
        "exact_match_accuracy": evaluation["accuracy"],

        "categories": categories,

        "micro": {
            "tp": total_tp,
            "fp": total_fp,
            "fn": total_fn,
            **micro,
        },

        "macro": macro,

        "incorrect_predictions": (
            evaluation["incorrect_predictions"]
        ),
    }


def run_experiment(
    strategy: str,
    snapshot_path: Path,
    labels: list[dict],
    authorized_catalogs: dict[str, set[str]],
    invoice_ids: list[str],
) -> dict:

    config = load_experiment_config(strategy)

    print(f"\nRunning {strategy} reconciliation")

    print("=" * 70)

    model: _SentenceTransformerEmbeddingAdapter | None = None
    model_initialization_ms = 0.0

    if strategy == "HYBRID":

        print("Initializing shared embedding model...")

        start = perf_counter()

        model = _SentenceTransformerEmbeddingAdapter(
            SentenceTransformer(
                config.model_name,
                local_files_only=True,
            )
        )

        model_initialization_ms = (
            perf_counter() - start
        ) * 1000

        print(
            "Model initialization:",
            f"{model_initialization_ms:.2f} ms",
        )

    results = []
    latencies_ms = []

    with closing(
        open_read_only(snapshot_path)
    ) as conn:

        batch_start = perf_counter()

        for index, invoice_id in enumerate(
            invoice_ids,
            start=1,
        ):

            start = perf_counter()

            result = reconcile_invoice(
                conn=conn,
                invoice_id=invoice_id,
                matching_config=config,
                model=model,
            )

            elapsed_ms = (
                perf_counter() - start
            ) * 1000

            results.append(result)
            latencies_ms.append(elapsed_ms)

            if index % 50 == 0 or index == len(invoice_ids):

                print(
                    f"Processed {index}/{len(invoice_ids)}",
                    flush=True,
                )

        batch_wall_time_ms = (
            perf_counter() - batch_start
        ) * 1000

    exception_evaluation = (
        evaluate_exception_detection(
            labels,
            results,
        )
    )

    exception_metrics = (
        summarize_exception_metrics(
            exception_evaluation
        )
    )

    status_metrics = (
        evaluate_reconciliation_status(
            labels,
            results,
        )
    )

    product_metrics = (
        evaluate_product_matching(
            labels,
            results,
        )
    )

    safety_metrics = (
        calculate_mapping_safety_metrics(
            labels,
            results,
            authorized_catalogs,
        )
    )

    operational_metrics = (
        calculate_operational_metrics(
            labels,
            results,
        )
    )

    financial_metrics = (
        calculate_financial_metrics(results)
    )

    latency_metrics = (
        calculate_reconciliation_latency(
            latencies_ms
        )
    )

    if product_metrics["total"] != (
        safety_metrics["total_labelled_items"]
    ):
        raise ValueError(
            "Product mapping denominator mismatch."
        )

    if product_metrics["correct"] != (
        safety_metrics["canonical_correct"]
    ):
        raise ValueError(
            "Canonical mapping count mismatch."
        )

    report = {
        "strategy": strategy,

        "configuration_source": (
            STRATEGY_CONFIGS[strategy]
        ),

        "configuration": config.model_dump(
            mode="json"
        ),

        "exception_metrics": exception_metrics,
        "binary_status_metrics": status_metrics,
        "product_metrics": product_metrics,
        "mapping_safety_metrics": safety_metrics,
        "operational_metrics": operational_metrics,
        "financial_metrics": financial_metrics,

        "performance": {
            **latency_metrics,

            "model_initialization_ms": (
                model_initialization_ms
            ),

            "batch_wall_time_ms": (
                batch_wall_time_ms
            ),

            "initialization_and_batch_ms": (
                model_initialization_ms
                + batch_wall_time_ms
            ),
        },

        "invoice_latencies": [
            {
                "invoice_id": invoice_id,
                "latency_ms": latency,
            }
            for invoice_id, latency in zip(
                invoice_ids,
                latencies_ms,
                strict=True,
            )
        ],

        "predictions": [
            result.model_dump(mode="json")
            for result in results
        ],
    }

    print(
        "Scenario accuracy:",
        f"{exception_metrics['exact_match_accuracy']:.2%}",
    )

    print(
        "Micro F1:",
        f"{exception_metrics['micro']['f1']:.2%}",
    )

    print(
        "Authorized mapping accuracy:",
        f"{safety_metrics['authorized_mapping_accuracy']:.2%}",
    )

    print(
        "Unauthorized rejection rate:",
        f"{safety_metrics['unauthorized_rejection_rate']:.2%}",
    )

    print(
        "Unsafe acceptances:",
        safety_metrics["unsafe_acceptances"],
    )

    print(
        "False clearances:",
        operational_metrics["false_clearances"],
    )

    print(
        "P95 latency:",
        f"{latency_metrics['p95_latency_ms']:.4f} ms",
    )

    print(
        "Batch runtime:",
        f"{batch_wall_time_ms / 1000:.2f} seconds",
    )

    return report


def write_report(
    path: Path,
    report: dict,
) -> None:

    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    temporary_path = path.with_suffix(
        ".json.tmp"
    )

    temporary_path.write_text(
        json.dumps(
            report,
            indent=4,
            ensure_ascii=False,
            allow_nan=False,
        ),
        encoding="utf-8",
    )

    temporary_path.replace(path)


def main():

    parser = argparse.ArgumentParser(
        description=(
            "Controlled reconciliation matching ablation."
        )
    )

    parser.add_argument(
        "--strategies",
        nargs="+",
        choices=list(STRATEGY_CONFIGS),
        default=list(STRATEGY_CONFIGS),
    )

    args = parser.parse_args()

    strategies = args.strategies

    if len(strategies) != len(set(strategies)):
        parser.error("Repeated matching strategies.")

    source_metadata = capture_source_metadata()

    labels = load_ground_truth()

    if len(labels) != 300:
        raise ValueError(
            "Expected exactly 300 labeled scenarios."
        )

    mapping_count = sum(
        len(label["product_mappings"])
        for label in labels
    )

    if mapping_count != 972:
        raise ValueError(
            "Expected exactly 972 labeled product mappings."
        )

    report = {
        "experiment": "RECONCILIATION_MATCHING_ABLATION",

        "complete": False,

        "dataset": {
            "scenarios": len(labels),
            "labelled_product_mappings": mapping_count,
        },

        "environment": {
            "platform": platform.platform(),
            "processor": platform.processor(),
            "python_version": platform.python_version(),
        },

        "source_files": source_metadata,

        "requested_strategies": strategies,

        "results": {},

        "methodology": {
            "database": "Temporary read-only snapshot",
            "execution": "Sequential per-invoice reconciliation",
            "strategy_order": strategies,
            "p95_method": "Nearest rank",
            "rate_units": "Fraction",
            "financial_units": "Integer cents",
            "shared_hybrid_model": True,
            "embedding_cache": "Local model files only",
            "repetitions_per_strategy": 1,
            "financial_ground_truth_validated": False,
            "status_evaluation": "Binary matched/nonmatched",
            "semantic_only_supported": False,
        },
    }

    output_name = (
        "day14_reconciliation_ablation.json"
        if set(strategies) == set(STRATEGY_CONFIGS)
        else (
            "day14_reconciliation_ablation_"
            + "_".join(strategies).lower()
            + ".json"
        )
    )

    output_path = OUTPUT_DIR / output_name

    with tempfile.TemporaryDirectory(
        prefix="reconflow_ablation_"
    ) as directory:

        snapshot_path = (
            Path(directory) / "evaluation.db"
        )

        create_database_snapshot(
            snapshot_path
        )

        with closing(
            open_read_only(snapshot_path)
        ) as conn:

            report["database_validation"] = (
                validate_database(conn)
            )

            authorized_catalogs = (
                build_authorized_catalogs(
                    conn,
                    labels,
                )
            )

            invoice_ids = sorted(
                get_all_invoice_ids(conn)
            )

        if len(invoice_ids) != 330:
            raise ValueError(
                "Expected exactly 330 invoices."
            )

        if len(set(invoice_ids)) != len(invoice_ids):
            raise ValueError(
                "Repeated invoice identifiers."
            )

        report["dataset"]["invoices"] = (
            len(invoice_ids)
        )

        snapshot_hash = hashlib.sha256(
            snapshot_path.read_bytes()
        ).hexdigest()

        report["snapshot_sha256"] = snapshot_hash

        for strategy in strategies:

            report["results"][strategy] = (
                run_experiment(
                    strategy,
                    snapshot_path,
                    labels,
                    authorized_catalogs,
                    invoice_ids,
                )
            )

            current_snapshot_hash = hashlib.sha256(
                snapshot_path.read_bytes()
            ).hexdigest()

            if current_snapshot_hash != snapshot_hash:
                raise RuntimeError(
                    "Experimental database was modified."
                )

            if capture_source_metadata() != source_metadata:
                raise RuntimeError(
                    "Original source files were modified."
                )

            # Save completed strategies as a checkpoint.
            write_report(output_path, report)

    report["source_integrity_verified"] = True

    report["complete"] = True

    write_report(output_path, report)

    print("\nABLATION EXPERIMENT COMPLETE")

    print("=" * 70)

    for strategy, result in report["results"].items():

        accuracy = result["exception_metrics"][
            "exact_match_accuracy"
        ]

        safety = result["mapping_safety_metrics"]

        latency = result["performance"][
            "p95_latency_ms"
        ]

        print(
            f"{strategy:<8}"
            f" | Accuracy={accuracy:.2%}"
            f" | Unsafe={safety['unsafe_acceptances']}"
            f" | P95={latency:.4f} ms"
        )

    print("\nSource integrity: PASSED")
    print("Report:", output_path)


if __name__ == "__main__":

    main()
