import json
import sqlite3

from collections import Counter
from contextlib import closing
from pathlib import Path

from app.matching.normalizer import normalize_product_id

from scripts.evaluate_reconciliation import (
    load_ground_truth,
)

from scripts.evaluate_reconciliation_ablation import (
    ROOT_DIR,
    capture_source_metadata,
    create_database_snapshot,
    open_read_only,
    validate_database,
    build_authorized_catalogs,
    file_metadata,
    write_report,
)


OUTPUT_DIR = (
    ROOT_DIR
    / "data"
    / "results"
    / "reconciliation"
    / "challenge"
)

CONDITIONS = {
    "CLEAN_DESCRIPTION": "clean_description.db",
    "VARIED_DESCRIPTION": "varied_description.db",
}


def build_challenge_manifest(
    conn: sqlite3.Connection,
    labels: list[dict],
) -> dict:

    catalogs = build_authorized_catalogs(
        conn,
        labels,
    )

    records = []
    excluded = []
    seen = set()

    for label in labels:

        po_id = label["po_id"]

        authorized = {
            normalize_product_id(product_id)
            for product_id in catalogs[po_id]
        }

        mappings = {
            (
                mapping["invoice_id"],
                mapping["invoice_item_id"],
            ): mapping["canonical_product_id"]
            for mapping in label["product_mappings"]
        }

        for variation in label["description_variations"]:

            key = (
                variation["invoice_id"],
                variation["invoice_item_id"],
            )

            if key in seen:
                raise ValueError(
                    f"Duplicate variation: {key}"
                )

            seen.add(key)

            canonical_id = normalize_product_id(
                mappings[key]
            )

            row = conn.execute(
                """
                SELECT *
                FROM invoice_items
                WHERE invoice_id = ?
                  AND invoice_item_id = ?
                """,
                key,
            ).fetchone()

            if row is None:
                raise ValueError(
                    f"Missing invoice item: {key}"
                )

            if normalize_product_id(
                variation["product_id"]
            ) != canonical_id:

                raise ValueError(
                    f"Variation label mismatch: {key}"
                )

            if row["description"] != (
                variation["modified_description"]
            ):

                raise ValueError(
                    f"Description mismatch: {key}"
                )

            record = {
                **variation,
                "po_id": po_id,
                "discrepancy_type": label["discrepancy_type"],
                "canonical_product_id": canonical_id,
                "original_product_id": row["product_id"],
                "quantity_billed": row["quantity_billed"],
                "unit_price_cents": row["unit_price_cents"],
                "line_total_cents": row["line_total_cents"],
                "unit_of_measure": row["unit_of_measure"],
            }

            if canonical_id not in authorized:

                excluded.append({
                    **record,
                    "reason": "UNAUTHORIZED_PRODUCT",
                })

                continue

            if normalize_product_id(
                row["product_id"]
            ) != canonical_id:

                excluded.append({
                    **record,
                    "reason": "NO_VALID_ORIGINAL_ID",
                })

                continue

            records.append(record)

    if not records:
        raise ValueError(
            "No eligible challenge items."
        )

    return {
        "total_variations": len(seen),
        "eligible_items": len(records),
        "excluded_items": len(excluded),

        "affected_invoices": len({
            record["invoice_id"]
            for record in records
        }),

        "affected_scenarios": len({
            record["po_id"]
            for record in records
        }),

        "variation_distribution": dict(
            Counter(
                record["variation_type"]
                for record in records
            )
        ),

        "discrepancy_distribution": dict(
            Counter(
                record["discrepancy_type"]
                for record in records
            )
        ),

        "exclusion_distribution": dict(
            Counter(
                record["reason"]
                for record in excluded
            )
        ),

        "records": records,
        "excluded_records": excluded,
    }


def apply_condition(
    database_path: Path,
    condition: str,
    records: list[dict],
) -> None:

    with closing(
        sqlite3.connect(database_path)
    ) as conn:

        conn.execute("PRAGMA foreign_keys = ON")

        with conn:

            for record in records:

                description = (
                    record["original_description"]
                    if condition == "CLEAN_DESCRIPTION"
                    else record["modified_description"]
                )

                cursor = conn.execute(
                    """
                    UPDATE invoice_items
                    SET product_id = NULL,
                        description = ?
                    WHERE invoice_id = ?
                      AND invoice_item_id = ?
                      AND product_id = ?
                      AND description = ?
                    """,
                    (
                        description,
                        record["invoice_id"],
                        record["invoice_item_id"],
                        record["original_product_id"],
                        record["modified_description"],
                    ),
                )

                if cursor.rowcount != 1:

                    raise RuntimeError(
                        "Unexpected mutation count: "
                        + record["invoice_item_id"]
                    )


def validate_mutations(
    original_path: Path,
    challenge_path: Path,
    condition: str,
    records: list[dict],
) -> dict:

    expected = {
        record["invoice_item_id"]: record
        for record in records
    }

    with closing(
        open_read_only(original_path)
    ) as original:

        with closing(
            open_read_only(challenge_path)
        ) as challenge:

            validation = validate_database(challenge)

            tables = [
                row[0]
                for row in original.execute(
                    """
                    SELECT name
                    FROM sqlite_master
                    WHERE type = 'table'
                      AND name NOT LIKE 'sqlite_%'
                    """
                )
            ]

            modified = set()

            for table in tables:

                quoted_table = (
                    '"' + table.replace('"', '""') + '"'
                )

                original_rows = [
                    tuple(row)
                    for row in original.execute(
                        f"SELECT * FROM {quoted_table}"
                    )
                ]

                challenge_rows = [
                    tuple(row)
                    for row in challenge.execute(
                        f"SELECT * FROM {quoted_table}"
                    )
                ]

                if table != "invoice_items":

                    if Counter(original_rows) != Counter(
                        challenge_rows
                    ):

                        raise RuntimeError(
                            f"Unexpected table mutation: {table}"
                        )

                    continue

                original_items = {
                    row["invoice_item_id"]: dict(row)
                    for row in original.execute(
                        "SELECT * FROM invoice_items"
                    )
                }

                challenge_items = {
                    row["invoice_item_id"]: dict(row)
                    for row in challenge.execute(
                        "SELECT * FROM invoice_items"
                    )
                }

                if set(original_items) != set(challenge_items):

                    raise RuntimeError(
                        "Invoice item coverage changed."
                    )

                for item_id, original_item in (
                    original_items.items()
                ):

                    expected_item = original_item.copy()

                    if item_id in expected:

                        record = expected[item_id]

                        expected_item["product_id"] = None

                        expected_item["description"] = (
                            record["original_description"]
                            if condition == "CLEAN_DESCRIPTION"
                            else record["modified_description"]
                        )

                        modified.add(item_id)

                    if challenge_items[item_id] != expected_item:

                        raise RuntimeError(
                            f"Unexpected item mutation: {item_id}"
                        )

            if modified != set(expected):

                raise RuntimeError(
                    "Challenge mutation coverage mismatch."
                )

    return {
        **validation,
        "modified_items": len(modified),
        "financial_fields_unchanged": True,
        "other_tables_unchanged": True,
        "mutation_validation_passed": True,
    }


def main():

    source_metadata = capture_source_metadata()

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    original_path = OUTPUT_DIR / "control.db"

    manifest_path = OUTPUT_DIR / "manifest.json"

    database_paths = {
        condition: OUTPUT_DIR / filename
        for condition, filename in CONDITIONS.items()
    }

    for path in [
        original_path,
        manifest_path,
        *database_paths.values(),
    ]:

        if path.exists():

            raise FileExistsError(
                f"Challenge artifact already exists: {path}"
            )

    create_database_snapshot(original_path)

    labels = load_ground_truth()

    with closing(
        open_read_only(original_path)
    ) as conn:

        validate_database(conn)

        manifest = build_challenge_manifest(
            conn,
            labels,
        )

    manifest["complete"] = False
    manifest["source_files"] = source_metadata
    manifest["conditions"] = {}

    manifest["control"] = file_metadata(
        original_path
    )

    for condition, database_path in (
        database_paths.items()
    ):

        print(f"Generating {condition}...")

        with closing(
            open_read_only(original_path)
        ) as source:

            with closing(
                sqlite3.connect(database_path)
            ) as target:

                source.backup(target)

        apply_condition(
            database_path,
            condition,
            manifest["records"],
        )

        validation = validate_mutations(
            original_path,
            database_path,
            condition,
            manifest["records"],
        )

        manifest["conditions"][condition] = {
            "database": file_metadata(database_path),
            "validation": validation,
        }

    if capture_source_metadata() != source_metadata:

        raise RuntimeError(
            "Original source files were modified."
        )

    manifest["source_integrity_verified"] = True
    manifest["complete"] = True

    write_report(
        manifest_path,
        manifest,
    )

    print("\nCHALLENGE DATASET GENERATED")
    print("=" * 60)

    for key, value in manifest.items():

        if key not in (
            "records",
            "excluded_records",
            "source_files",
            "conditions",
            "control",
        ):

            print(f"{key}: {value}")

    print("\nManifest:", manifest_path)


if __name__ == "__main__":

    main()
