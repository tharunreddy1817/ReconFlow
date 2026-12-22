import sqlite3

from app.schemas.ingestion import (
    IngestionRecord,
    IngestionStatus,
)


def _row_to_record(
    row: sqlite3.Row,
) -> IngestionRecord:

    return IngestionRecord.model_validate(
        dict(row)
    )


def _validate_pagination(
    limit: int,
    offset: int,
) -> None:

    if not 1 <= limit <= 500:

        raise ValueError(
            "Limit must be between 1 and 500"
        )

    if offset < 0:

        raise ValueError(
            "Offset cannot be negative"
        )

def insert_ingestion_record(
    conn: sqlite3.Connection,
    record: IngestionRecord,
) -> None:

    record = IngestionRecord.model_validate(
        record.model_dump()
    )

    if record.status != IngestionStatus.PROCESSING:

        raise ValueError(
            "New ingestion records must have "
            "PROCESSING status"
        )

    conn.execute(
        """
        INSERT INTO document_ingestions (
            ingestion_id,
            file_name,
            file_hash,
            file_size_bytes,
            document_type,
            entity_id,
            status,
            extraction_method,
            extraction_confidence,
            extraction_stage,
            error_message,
            started_at,
            completed_at
        )
        VALUES (
            ?, ?, ?, ?, ?, ?, ?,
            ?, ?, ?, ?, ?, ?
        )
        """,
        (
            record.ingestion_id,
            record.file_name,
            record.file_hash,
            record.file_size_bytes,
            record.document_type,
            record.entity_id,
            record.status.value,
            record.extraction_method,
            record.extraction_confidence,
            record.extraction_stage,
            record.error_message,
            record.started_at.isoformat(),
            None,
        ),
    )

def get_ingestion_record(
    conn: sqlite3.Connection,
    ingestion_id: str,
) -> IngestionRecord | None:

    row = conn.execute(
        """
        SELECT *
        FROM document_ingestions
        WHERE ingestion_id = ?
        """,
        (ingestion_id,),
    ).fetchone()

    if row is None:

        return None

    return _row_to_record(row)

def update_ingestion_record(
    conn: sqlite3.Connection,
    record: IngestionRecord,
) -> None:

    record = IngestionRecord.model_validate(
        record.model_dump()
    )

    if record.status == IngestionStatus.PROCESSING:

        raise ValueError(
            "Updated ingestion records must have "
            "a terminal status"
        )

    existing = get_ingestion_record(
        conn,
        record.ingestion_id,
    )

    if existing is None:

        raise ValueError(
            f"Ingestion not found: "
            f"{record.ingestion_id}"
        )

    if existing.status != IngestionStatus.PROCESSING:

        raise ValueError(
            "Finished ingestion records "
            "cannot be modified"
        )

    if record.file_name != existing.file_name:

        raise ValueError(
            "File name cannot be modified"
        )

    if record.started_at != existing.started_at:

        raise ValueError(
            "Start timestamp cannot be modified"
        )

    if (
        existing.file_hash is not None
        and record.file_hash != existing.file_hash
    ):

        raise ValueError(
            "Existing file hash cannot be modified"
        )

    if (
        existing.file_size_bytes is not None
        and record.file_size_bytes
        != existing.file_size_bytes
    ):

        raise ValueError(
            "Existing file size cannot be modified"
        )

    cursor = conn.execute(
        """
        UPDATE document_ingestions
        SET
            file_hash = ?,
            file_size_bytes = ?,
            document_type = ?,
            entity_id = ?,
            status = ?,
            extraction_method = ?,
            extraction_confidence = ?,
            extraction_stage = ?,
            error_message = ?,
            completed_at = ?
        WHERE ingestion_id = ?
        AND status = 'PROCESSING'
        """,
        (
            record.file_hash,
            record.file_size_bytes,
            record.document_type,
            record.entity_id,
            record.status.value,
            record.extraction_method,
            record.extraction_confidence,
            record.extraction_stage,
            record.error_message,
            record.completed_at.isoformat() if record.completed_at else None,
            record.ingestion_id,
        ),
    )

    if cursor.rowcount != 1:

        raise ValueError(
            "Ingestion record could not be finalized"
        )

def get_successful_ingestion_by_hash(
    conn: sqlite3.Connection,
    file_hash: str,
) -> IngestionRecord | None:

    row = conn.execute(
        """
        SELECT *
        FROM document_ingestions
        WHERE file_hash = ?
        AND status IN (
            'INGESTED',
            'SKIPPED_EXISTING_ENTITY'
        )
        ORDER BY completed_at DESC, rowid DESC
        LIMIT 1
        """,
        (file_hash,),
    ).fetchone()

    if row is None:

        return None

    return _row_to_record(row)

def get_ingestions_by_hash(
    conn: sqlite3.Connection,
    file_hash: str,
    limit: int = 50,
    offset: int = 0,
) -> list[IngestionRecord]:

    _validate_pagination(limit, offset)

    rows = conn.execute(
        """
        SELECT *
        FROM document_ingestions
        WHERE file_hash = ?
        ORDER BY started_at DESC, rowid DESC
        LIMIT ? OFFSET ?
        """,
        (
            file_hash,
            limit,
            offset,
        ),
    ).fetchall()

    return [
        _row_to_record(row)
        for row in rows
    ]


def get_ingestions_by_entity(
    conn: sqlite3.Connection,
    document_type: str,
    entity_id: str,
    limit: int = 50,
    offset: int = 0,
) -> list[IngestionRecord]:

    _validate_pagination(limit, offset)

    rows = conn.execute(
        """
        SELECT *
        FROM document_ingestions
        WHERE document_type = ?
        AND entity_id = ?
        ORDER BY started_at DESC, rowid DESC
        LIMIT ? OFFSET ?
        """,
        (
            document_type,
            entity_id,
            limit,
            offset,
        ),
    ).fetchall()

    return [
        _row_to_record(row)
        for row in rows
    ]


def list_ingestions(
    conn: sqlite3.Connection,
    status: IngestionStatus | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[IngestionRecord]:

    _validate_pagination(limit, offset)

    if status is None:

        rows = conn.execute(
            """
            SELECT *
            FROM document_ingestions
            ORDER BY started_at DESC, rowid DESC
            LIMIT ? OFFSET ?
            """,
            (limit, offset),
        ).fetchall()

    else:

        status = IngestionStatus(status)

        rows = conn.execute(
            """
            SELECT *
            FROM document_ingestions
            WHERE status = ?
            ORDER BY started_at DESC, rowid DESC
            LIMIT ? OFFSET ?
            """,
            (
                status.value,
                limit,
                offset,
            ),
        ).fetchall()

    return [
        _row_to_record(row)
        for row in rows
    ]


def count_ingestions(
    conn: sqlite3.Connection,
    status: IngestionStatus | None = None,
) -> int:

    if status is None:

        row = conn.execute(
            """
            SELECT COUNT(*)
            FROM document_ingestions
            """
        ).fetchone()

    else:

        status = IngestionStatus(status)

        row = conn.execute(
            """
            SELECT COUNT(*)
            FROM document_ingestions
            WHERE status = ?
            """,
            (status.value,),
        ).fetchone()

    return int(row[0])
