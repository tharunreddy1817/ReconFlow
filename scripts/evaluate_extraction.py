import argparse
import json

from pathlib import Path
from time import perf_counter
from collections import Counter

from app.document_processing.extractor import (
    extract_document,
    SUPPORTED_DOCUMENT_FORMATS
)

from app.information_extraction import (
    DocumentType,
    classify_document,
    extract_header,
    extract_line_items,
    convert_document
)


ROOT_DIR = Path(__file__).resolve().parents[1]

DATA_DIR = ROOT_DIR / "data" / "synthetic"

RESULTS_DIR = ROOT_DIR / "data" / "results" / "extraction"


DOCUMENT_CONFIG = {
    DocumentType.PURCHASE_ORDER: {
        "filename": "purchase_orders.json",
        "id_field": "po_id",
        "item_id_field": "po_item_id"
    },

    DocumentType.GOODS_RECEIPT: {
        "filename": "goods_receipts.json",
        "id_field": "receipt_id",
        "item_id_field": "receipt_item_id"
    },

    DocumentType.INVOICE: {
        "filename": "invoices.json",
        "id_field": "invoice_id",
        "item_id_field": "invoice_item_id"
    }
}


def load_ground_truth() -> dict:

    lookup = {}

    for document_type, config in DOCUMENT_CONFIG.items():

        path = DATA_DIR / config["filename"]

        with open(path, "r", encoding="utf-8") as file:
            records = json.load(file)

        for record in records:

            document_id = record[config["id_field"]]

            lookup[document_id] = {
                "document_type": document_type,
                "record": record
            }

    return lookup


def compare_fields(
    expected: dict,
    actual: dict
) -> dict:

    correct = 0
    differences = []

    for field, expected_value in expected.items():

        actual_value = actual.get(field)

        if field in actual and actual_value == expected_value:

            correct += 1

        else:

            differences.append({
                "field": field,
                "expected": expected_value,
                "actual": actual_value
            })

    return {
        "correct": correct,
        "total": len(expected),
        "differences": differences
    }


def compare_line_items(
    expected_items: list[dict],
    actual_items: list[dict],
    item_id_field: str
) -> dict:

    correct = 0
    total = 0
    differences = []

    for index, expected_item in enumerate(expected_items):

        expected = {
            key: value
            for key, value in expected_item.items()
            if key != item_id_field
        }

        actual = (
            actual_items[index]
            if index < len(actual_items)
            else {}
        )

        comparison = compare_fields(
            expected,
            actual
        )

        correct += comparison["correct"]
        total += comparison["total"]

        for difference in comparison["differences"]:

            differences.append({
                "item_index": index + 1,
                **difference
            })

    extra_items = actual_items[len(expected_items):]

    for index, item in enumerate(
        extra_items,
        start=len(expected_items) + 1
    ):

        total += len([
            key for key in item
            if key != item_id_field
        ])

        differences.append({
            "item_index": index,
            "field": "unexpected_item",
            "expected": None,
            "actual": item
        })

    return {
        "correct": correct,
        "total": total,
        "count_correct": (
            len(expected_items) == len(actual_items)
        ),
        "differences": differences
    }


def evaluate_document(
    path: Path,
    ground_truth: dict
) -> dict:

    expected_type = ground_truth["document_type"]
    expected_record = ground_truth["record"]

    config = DOCUMENT_CONFIG[expected_type]

    expected_header = {
        key: value
        for key, value in expected_record.items()
        if key != "items"
    }

    expected_items = expected_record["items"]

    actual_header = {}
    actual_items = []

    result = {
        "filename": path.name,
        "expected_type": expected_type.value,
        "predicted_type": None,
        "classification_correct": False,
        "conversion_success": False,
        "exact_match": False,
        "extraction_method": None,
        "error": None
    }

    start_time = perf_counter()

    try:

        document = extract_document(path)

        result["extraction_method"] = (
            document.extraction_method
        )

        predicted_type = classify_document(
            document.full_text
        )

        result["predicted_type"] = predicted_type.value

        result["classification_correct"] = (
            predicted_type == expected_type
        )

        header = extract_header(
            document.full_text,
            predicted_type
        )

        actual_header = {
            key: (
                value.isoformat()
                if hasattr(value, "isoformat")
                else value
            )
            for key, value in header.items()
        }

        actual_items = extract_line_items(
            document.full_text,
            predicted_type
        )

        structured = convert_document(
            predicted_type,
            header,
            actual_items
        )

        result["conversion_success"] = True

        structured_data = structured.model_dump(
            mode="json"
        )

        actual_header = {
            key: value
            for key, value in structured_data.items()
            if key != "items"
        }

        actual_items = structured_data["items"]

    except Exception as exc:

        result["error"] = (
            f"{type(exc).__name__}: {exc}"
        )

    header_comparison = compare_fields(
        expected_header,
        actual_header
    )

    item_comparison = compare_line_items(
        expected_items,
        actual_items,
        config["item_id_field"]
    )

    result["header_correct"] = (
        header_comparison["correct"]
    )

    result["header_total"] = (
        header_comparison["total"]
    )

    result["line_item_correct"] = (
        item_comparison["correct"]
    )

    result["line_item_total"] = (
        item_comparison["total"]
    )

    result["item_count_correct"] = (
        item_comparison["count_correct"]
    )

    result["header_differences"] = (
        header_comparison["differences"]
    )

    result["line_item_differences"] = (
        item_comparison["differences"]
    )

    result["exact_match"] = (
        result["classification_correct"]
        and result["conversion_success"]
        and not header_comparison["differences"]
        and not item_comparison["differences"]
        and item_comparison["count_correct"]
    )

    normalized_differences = [
        difference
        for difference in item_comparison["differences"]
        if not is_whitespace_only_difference(difference)
    ]

    whitespace_matches = (
        len(item_comparison["differences"])
        - len(normalized_differences)
    )

    result["normalized_line_item_correct"] = (
        result["line_item_correct"]
        + whitespace_matches
    )

    result["normalized_exact_match"] = (
        result["classification_correct"]
        and result["conversion_success"]
        and not header_comparison["differences"]
        and not normalized_differences
        and item_comparison["count_correct"]
    )

    result["processing_time_seconds"] = round(
        perf_counter() - start_time,
        4
    )

    return result


def percentage(correct: int, total: int) -> float:

    if total == 0:
        return 0.0

    return round(correct / total * 100, 2)


def summarize_results(results: list[dict]) -> dict:

    total = len(results)

    if total == 0:
        raise ValueError("No documents evaluated")

    return {
        "documents_evaluated": total,

        "classification_accuracy": percentage(
            sum(r["classification_correct"] for r in results),
            total
        ),

        "header_field_accuracy": percentage(
            sum(r["header_correct"] for r in results),
            sum(r["header_total"] for r in results)
        ),

        "line_item_field_accuracy": percentage(
            sum(r["line_item_correct"] for r in results),
            sum(r["line_item_total"] for r in results)
        ),

        "line_item_count_accuracy": percentage(
            sum(r["item_count_correct"] for r in results),
            total
        ),

        "conversion_success_rate": percentage(
            sum(r["conversion_success"] for r in results),
            total
        ),

        "exact_document_accuracy": percentage(
            sum(r["exact_match"] for r in results),
            total
        ),

        "average_processing_time_seconds": round(
            sum(
                r["processing_time_seconds"]
                for r in results
            ) / total,
            4
        ),

        "failed_documents": sum(
            not r["exact_match"]
            for r in results
        ),

        "extraction_methods": dict(
            Counter(
                r["extraction_method"]
                for r in results
            )
        ),

        "normalized_line_item_accuracy": percentage(
            sum(
                r["normalized_line_item_correct"]
                for r in results
            ),
            sum(
                r["line_item_total"]
                for r in results
            )
        ),

        "normalized_document_accuracy": percentage(
            sum(
                r["normalized_exact_match"]
                for r in results
            ),
            total
        ),
    }

def resolve_document_id(path: Path) -> str:

    document_id = path.stem

    for quality in ("high", "medium", "low"):

        suffix = f"_{quality}"

        if document_id.endswith(suffix):

            return document_id[:-len(suffix)]

    return document_id

def is_whitespace_only_difference(
    difference: dict
) -> bool:

    expected = difference["expected"]
    actual = difference["actual"]

    return (
        difference["field"] == "description"
        and isinstance(expected, str)
        and isinstance(actual, str)
        and " ".join(expected.split())
        == " ".join(actual.split())
    )

def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--directory",
        default="data/documents/native"
    )

    parser.add_argument(
        "--limit",
        type=int,
        default=None
    )

    parser.add_argument(
        "--name",
        default="native"
    )

    args = parser.parse_args()

    directory = Path(args.directory)

    ground_truth = load_ground_truth()

    paths = sorted([
        path
        for path in directory.iterdir()
        if path.is_file()
        and path.suffix.lower() == ".pdf"
    ])

    if args.limit is not None:
        paths = paths[:args.limit]

    results = []
    skipped = []

    for index, path in enumerate(paths, start=1):

        document_id = resolve_document_id(path)

        if document_id not in ground_truth:

            skipped.append(path.name)
            continue

        result = evaluate_document(
            path,
            ground_truth[document_id]
        )

        results.append(result)

        status = (
            "PASS"
            if result["exact_match"]
            else "FAIL"
        )

        print(
            f"[{index}/{len(paths)}] "
            f"{path.name}: {status}"
        )

    if not results:

        print("No matching documents evaluated.")
        print("Skipped files:", skipped[:10])
        return

    summary = summarize_results(results)

    summary["files_selected"] = len(paths)
    summary["skipped_files"] = len(skipped)

    summary["evaluation_coverage"] = percentage(
        len(results),
        len(paths)
    )

    RESULTS_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    output_path = (
        RESULTS_DIR / f"{args.name}_evaluation.json"
    )

    report = {
        "summary": summary,
        "by_document_type": {},
        "skipped_files": skipped,
        "results": results
    }

    for document_type in DOCUMENT_CONFIG:

        subset = [
            result
            for result in results
            if result["expected_type"]
            == document_type.value
        ]

        if subset:

            report["by_document_type"][
                document_type.value
            ] = summarize_results(subset)

    with open(
        output_path,
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            report,
            file,
            indent=4
        )

    print("\n" + "=" * 60)
    print("EXTRACTION EVALUATION SUMMARY")
    print("=" * 60)

    print(json.dumps(summary, indent=4))

    print("\nResults saved to:", output_path)


if __name__ == "__main__":
    main()