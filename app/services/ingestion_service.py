from contextlib import closing
from pathlib import Path
import json

from app.database.connection import (
    DB_PATH,
    get_connection,
)

from app.database.repository import (
    insert_purchase_order,
    insert_goods_receipt,
    insert_invoice,
)

from app.information_extraction.pipeline import (
    process_document,
)

from app.schemas.information_extraction import (
    ExtractionStatus,
    InformationExtractionResult,
)

from app.schemas.purchase_order import PurchaseOrder
from app.schemas.goods_receipt import GoodsReceipt
from app.schemas.invoice import Invoice

import hashlib
import sqlite3

from datetime import datetime, timezone
from tempfile import TemporaryDirectory

from app.database.repository import (
    get_purchase_order,
    get_goods_receipt,
    get_invoice,
)

from app.database.ingestion_repository import (
    insert_ingestion_record,
    update_ingestion_record,
    get_ingestion_record,
    get_successful_ingestion_by_hash,
    get_ingestions_by_hash,
    get_ingestions_by_entity,
    list_ingestions,
)

from app.schemas.ingestion import (
    IngestionRecord,
    IngestionResult,
    IngestionStatus,
)

class IngestionService:

    def __init__(
        self,
        db_path: str | Path = DB_PATH,
    ):

        self.db_path = Path(db_path)

    def ingest_document(
        self,
        file_path: str | Path,
    ) -> InformationExtractionResult:

        result = process_document(file_path)

        if result.status != ExtractionStatus.SUCCESS:
            return result

        document = result.document

        if document is None:
            raise ValueError(
                "Successful extraction returned no document"
            )

        with closing(
            get_connection(Path(self.db_path))
        ) as conn:

            with conn:

                if isinstance(document, PurchaseOrder):

                    insert_purchase_order(
                        conn,
                        document,
                    )

                elif isinstance(document, GoodsReceipt):

                    insert_goods_receipt(
                        conn,
                        document,
                    )

                elif isinstance(document, Invoice):

                    insert_invoice(
                        conn,
                        document,
                    )

                else:

                    raise TypeError(
                        "Unsupported document type"
                    )

        return result

    @staticmethod
    def _snapshot_and_fingerprint(
        source_path: Path,
        snapshot_path: Path,
    ) -> tuple[str, int]:

        hasher = hashlib.sha256()

        size = 0

        with source_path.open("rb") as source:

            with snapshot_path.open("wb") as target:

                for chunk in iter(
                    lambda: source.read(65536),
                    b"",
                ):

                    hasher.update(chunk)

                    target.write(chunk)

                    size += len(chunk)

        return hasher.hexdigest(), size

    @staticmethod
    def _get_entity_identity(
        document,
    ) -> tuple[str, str]:

        if isinstance(document, PurchaseOrder):

            return "PURCHASE_ORDER", document.po_id

        if isinstance(document, GoodsReceipt):

            return "GOODS_RECEIPT", document.receipt_id

        if isinstance(document, Invoice):

            return "INVOICE", document.invoice_id

        raise TypeError(
            "Unsupported document type"
        )

    @staticmethod
    def _get_existing_entity(
        conn: sqlite3.Connection,
        document_type: str,
        entity_id: str,
    ):

        if document_type == "PURCHASE_ORDER":

            return get_purchase_order(
                conn,
                entity_id,
            )

        if document_type == "GOODS_RECEIPT":

            return get_goods_receipt(
                conn,
                entity_id,
            )

        if document_type == "INVOICE":

            return get_invoice(
                conn,
                entity_id,
            )

        raise ValueError(
            f"Unsupported document type: "
            f"{document_type}"
        )

    @staticmethod
    def _insert_entity(
        conn: sqlite3.Connection,
        document,
    ) -> None:

        if isinstance(document, PurchaseOrder):

            insert_purchase_order(
                conn,
                document,
            )

        elif isinstance(document, GoodsReceipt):

            insert_goods_receipt(
                conn,
                document,
            )

        elif isinstance(document, Invoice):

            insert_invoice(
                conn,
                document,
            )

        else:

            raise TypeError(
                "Unsupported document type"
            )

    @staticmethod
    def _canonical_document(
        document,
    ) -> dict:

        data = document.model_dump(
            mode="json"
        )

        item_id_fields = {
            PurchaseOrder: "po_item_id",
            GoodsReceipt: "receipt_item_id",
            Invoice: "invoice_item_id",
        }

        item_id_field = item_id_fields[
            type(document)
        ]

        canonical_items = []

        for item in data["items"]:

            canonical_item = {
                key: value
                for key, value in item.items()
                if key != item_id_field
            }

            canonical_items.append(
                canonical_item
            )

        data["items"] = sorted(
            canonical_items,
            key=lambda item: json.dumps(
                item,
                sort_keys=True,
                ensure_ascii=False,
            ),
        )

        return data


    @classmethod
    def _documents_equal(
        cls,
        first,
        second,
    ) -> bool:

        if type(first) is not type(second):

            return False

        return (
            cls._canonical_document(first)
            == cls._canonical_document(second)
        )

    @staticmethod
    def _finalize_record(
        record: IngestionRecord,
        status: IngestionStatus,
        **updates,
    ) -> IngestionRecord:

        return IngestionRecord.model_validate({
            **record.model_dump(),
            **updates,
            "status": status,
            "completed_at": datetime.now(
                timezone.utc
            ),
        })

    def _find_existing_file(
        self,
        conn: sqlite3.Connection,
        file_hash: str,
    ) -> IngestionRecord | None:

        previous = get_successful_ingestion_by_hash(
            conn,
            file_hash,
        )

        if previous is None:

            return None

        if previous.document_type is None:

            return None

        if previous.entity_id is None:

            return None

        entity = self._get_existing_entity(
            conn,
            previous.document_type,
            previous.entity_id,
        )

        if entity is None:

            return None

        return previous

    def _duplicate_record(
        self,
        record: IngestionRecord,
        previous: IngestionRecord,
    ) -> IngestionRecord:

        return self._finalize_record(
            record,
            IngestionStatus.SKIPPED_DUPLICATE_FILE,
            document_type=previous.document_type,
            entity_id=previous.entity_id,
        )

    def _record_failure(
        self,
        record: IngestionRecord,
        error_message: str,
        extraction_result=None,
    ) -> IngestionResult:

        failed = self._finalize_record(
            record,
            IngestionStatus.FAILED,
            error_message=error_message,
        )

        with closing(
            get_connection(Path(self.db_path))
        ) as conn:

            with conn:

                update_ingestion_record(
                    conn,
                    failed,
                )

        return IngestionResult(
            record=failed,
            extraction_result=extraction_result,
        )

    def ingest_and_persist(
        self,
        file_path: str | Path,
    ) -> IngestionResult:

        file_path = Path(file_path)

        record = IngestionRecord(
            file_name=file_path.name or str(file_path),
        )

        extraction_result = None

        # Create persistent ingestion attempt.
        with closing(
            get_connection(Path(self.db_path))
        ) as conn:

            with conn:

                insert_ingestion_record(
                    conn,
                    record,
                )

        try:

            with TemporaryDirectory() as directory:

                snapshot_path = (
                    Path(directory)
                    / file_path.name
                )

                # Step 1: Snapshot and fingerprint.
                file_hash, file_size = (
                    self._snapshot_and_fingerprint(
                        file_path,
                        snapshot_path,
                    )
                )

                record = IngestionRecord.model_validate({
                    **record.model_dump(),
                    "file_hash": file_hash,
                    "file_size_bytes": file_size,
                })

                # Step 2: Early duplicate detection.
                with closing(
                    get_connection(Path(self.db_path))
                ) as conn:

                    with conn:

                        conn.execute("BEGIN IMMEDIATE")

                        previous = self._find_existing_file(
                            conn,
                            file_hash,
                        )

                        if previous is not None:

                            skipped = self._duplicate_record(
                                record,
                                previous,
                            )

                            update_ingestion_record(
                                conn,
                                skipped,
                            )

                            return IngestionResult(
                                record=skipped,
                            )

                # Step 3: Extract structured information.
                extraction_result = process_document(
                    snapshot_path
                )

                # Preserve original upload path.
                extraction_result = (
                    InformationExtractionResult.model_validate({
                        **extraction_result.model_dump(),
                        "file_name": file_path.name,
                        "file_path": str(file_path),
                    })
                )

                record = IngestionRecord.model_validate({
                    **record.model_dump(),
                    "document_type": (
                        extraction_result.document_type
                    ),
                    "extraction_method": (
                        extraction_result.extraction_method
                    ),
                    "extraction_confidence": (
                        extraction_result.confidence
                    ),
                    "extraction_stage": (
                        extraction_result.stage.value
                    ),
                })

                # Step 4: Handle extraction failure.
                if (
                    extraction_result.status
                    != ExtractionStatus.SUCCESS
                ):

                    return self._record_failure(
                        record,
                        extraction_result.error
                        or "Document extraction failed",
                        extraction_result,
                    )

                document = extraction_result.document

                if document is None:

                    raise ValueError(
                        "Successful extraction returned "
                        "no document"
                    )

                # Step 5: Determine business identity.
                document_type, entity_id = (
                    self._get_entity_identity(
                        document
                    )
                )

                record = IngestionRecord.model_validate({
                    **record.model_dump(),
                    "document_type": document_type,
                    "entity_id": entity_id,
                })

                # Step 6: Atomic business persistence.
                with closing(
                    get_connection(Path(self.db_path))
                ) as conn:

                    with conn:

                        conn.execute("BEGIN IMMEDIATE")

                        # Recheck fingerprint after extraction.
                        previous = self._find_existing_file(
                            conn,
                            file_hash,
                        )

                        if previous is not None:

                            finalized = self._duplicate_record(
                                record,
                                previous,
                            )

                        else:

                            existing = (
                                self._get_existing_entity(
                                    conn,
                                    document_type,
                                    entity_id,
                                )
                            )

                            if existing is None:

                                self._insert_entity(
                                    conn,
                                    document,
                                )

                                finalized = (
                                    self._finalize_record(
                                        record,
                                        IngestionStatus.INGESTED,
                                    )
                                )

                            elif self._documents_equal(
                                existing,
                                document,
                            ):

                                finalized = (
                                    self._finalize_record(
                                        record,
                                        IngestionStatus
                                        .SKIPPED_EXISTING_ENTITY,
                                    )
                                )

                            else:

                                finalized = (
                                    self._finalize_record(
                                        record,
                                        IngestionStatus.CONFLICT,
                                        error_message=(
                                            f"Existing {document_type} "
                                            f"{entity_id} contains "
                                            "different structured data"
                                        ),
                                    )
                                )

                        update_ingestion_record(
                            conn,
                            finalized,
                        )

                return IngestionResult(
                    record=finalized,
                    extraction_result=extraction_result,
                )

        except (
            OSError,
            ValueError,
            TypeError,
            RuntimeError,
            sqlite3.Error,
        ) as exc:

            return self._record_failure(
                record,
                f"{type(exc).__name__}: {exc}",
                extraction_result,
            )

    def get_ingestion(
        self,
        ingestion_id: str,
    ) -> IngestionRecord | None:

        with closing(
            get_connection(self.db_path)
        ) as conn:

            return get_ingestion_record(
                conn,
                ingestion_id,
            )


    def get_file_history(
        self,
        file_hash: str,
        limit: int = 50,
        offset: int = 0,
    ) -> list[IngestionRecord]:

        with closing(
            get_connection(self.db_path)
        ) as conn:

            return get_ingestions_by_hash(
                conn,
                file_hash,
                limit=limit,
                offset=offset,
            )


    def get_entity_history(
        self,
        document_type: str,
        entity_id: str,
        limit: int = 50,
        offset: int = 0,
    ) -> list[IngestionRecord]:

        with closing(
            get_connection(self.db_path)
        ) as conn:

            return get_ingestions_by_entity(
                conn,
                document_type,
                entity_id,
                limit=limit,
                offset=offset,
            )


    def list_ingestions(
        self,
        status: IngestionStatus | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[IngestionRecord]:

        with closing(
            get_connection(self.db_path)
        ) as conn:

            return list_ingestions(
                conn,
                status=status,
                limit=limit,
                offset=offset,
            )

    