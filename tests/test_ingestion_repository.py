from contextlib import closing
from datetime import datetime, timezone

import pytest

from app.database.connection import (
    get_connection,
    initialize_database,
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
    IngestionStatus,
)

from datetime import timedelta

@pytest.fixture
def conn(tmp_path):

    db_path = tmp_path / "test.db"

    initialize_database(db_path)

    with closing(get_connection(db_path)) as connection:

        yield connection


def make_record(**kwargs):

    return IngestionRecord.model_validate({
        "file_name": "invoice.pdf",
        "file_hash": "a" * 64,
        "file_size_bytes": 1024,
        **kwargs,
    })


def finalize(record, status, **kwargs):

    return IngestionRecord.model_validate({
        **record.model_dump(),
        **kwargs,
        "status": status,
        "completed_at": datetime.now(timezone.utc),
    })


def successful_record(record):

    return finalize(
        record,
        IngestionStatus.INGESTED,
        document_type="INVOICE",
        entity_id="INV-TEST",
    )


def test_insert_and_retrieve(conn):

    record = make_record()

    with conn:

        insert_ingestion_record(conn, record)

    assert get_ingestion_record(
        conn,
        record.ingestion_id,
    ) == record


def test_missing_record(conn):

    assert get_ingestion_record(
        conn,
        "NONEXISTENT",
    ) is None


def test_reject_terminal_insert(conn):

    record = successful_record(
        make_record()
    )

    with pytest.raises(ValueError):

        insert_ingestion_record(conn, record)


def test_finalize_record(conn):

    record = make_record()

    finished = successful_record(record)

    with conn:

        insert_ingestion_record(conn, record)
        update_ingestion_record(conn, finished)

    assert get_ingestion_record(
        conn,
        record.ingestion_id,
    ) == finished


def test_reject_processing_update(conn):

    record = make_record()

    with conn:

        insert_ingestion_record(conn, record)

    with pytest.raises(ValueError):

        update_ingestion_record(conn, record)


def test_reject_missing_record_update(conn):

    record = successful_record(
        make_record()
    )

    with pytest.raises(ValueError):

        update_ingestion_record(conn, record)


def test_terminal_record_is_immutable(conn):

    record = make_record()

    finished = successful_record(record)

    with conn:

        insert_ingestion_record(conn, record)
        update_ingestion_record(conn, finished)

    with pytest.raises(ValueError):

        update_ingestion_record(conn, finished)


@pytest.mark.parametrize(
    "field,value",
    [
        ("file_name", "different.pdf"),
        ("file_hash", "b" * 64),
        ("file_size_bytes", 2048),
    ],
)
def test_reject_metadata_modification(
    conn,
    field,
    value,
):

    record = make_record()

    with conn:

        insert_ingestion_record(conn, record)

    modified = finalize(
        record,
        IngestionStatus.INGESTED,
        document_type="INVOICE",
        entity_id="INV-TEST",
        **{field: value},
    )

    with pytest.raises(ValueError):

        update_ingestion_record(conn, modified)


def test_failed_file_remains_retryable(conn):

    record = make_record()

    failed = finalize(
        record,
        IngestionStatus.FAILED,
        error_message="Extraction failed",
    )

    with conn:

        insert_ingestion_record(conn, record)
        update_ingestion_record(conn, failed)

    assert record.file_hash is not None

    assert get_successful_ingestion_by_hash(
        conn,
        record.file_hash,
    ) is None


def test_successful_hash_lookup(conn):

    record = make_record()

    finished = successful_record(record)

    with conn:

        insert_ingestion_record(conn, record)
        update_ingestion_record(conn, finished)

    assert record.file_hash is not None

    assert get_successful_ingestion_by_hash(
        conn,
        record.file_hash,
    ) == finished


def test_duplicate_skip_not_canonical(conn):

    first = make_record()

    successful = successful_record(first)

    second = make_record()

    skipped = finalize(
        second,
        IngestionStatus.SKIPPED_DUPLICATE_FILE,
        document_type="INVOICE",
        entity_id="INV-TEST",
    )

    with conn:

        insert_ingestion_record(conn, first)
        update_ingestion_record(conn, successful)

        insert_ingestion_record(conn, second)
        update_ingestion_record(conn, skipped)

    assert first.file_hash is not None
    assert get_successful_ingestion_by_hash(
        conn,
        first.file_hash,
    ) == successful


def test_history_and_pagination(conn):

    first = make_record()

    second = make_record()

    successful = successful_record(first)

    failed = finalize(
        second,
        IngestionStatus.FAILED,
        error_message="Simulated failure",
    )

    with conn:

        insert_ingestion_record(conn, first)
        update_ingestion_record(conn, successful)

        insert_ingestion_record(conn, second)
        update_ingestion_record(conn, failed)

    file_hash = first.file_hash
    assert file_hash is not None
    assert get_ingestions_by_hash(
        conn,
        file_hash,
    ) == [failed, successful]

    assert get_ingestions_by_entity(
        conn,
        "INVOICE",
        "INV-TEST",
    ) == [successful]

    assert list_ingestions(
        conn,
        status=IngestionStatus.FAILED,
    ) == [failed]

    assert list_ingestions(
        conn,
        limit=1,
        offset=1,
    ) == [successful]


@pytest.mark.parametrize(
    "limit,offset",
    [
        (0, 0),
        (501, 0),
        (10, -1),
    ],
)
def test_invalid_pagination(
    conn,
    limit,
    offset,
):

    with pytest.raises(ValueError):

        list_ingestions(
            conn,
            limit=limit,
            offset=offset,
        )


def test_transaction_rollback(conn):

    record = make_record()

    with pytest.raises(RuntimeError):

        with conn:

            insert_ingestion_record(conn, record)

            raise RuntimeError(
                "Simulated failure"
            )

    assert get_ingestion_record(
        conn,
        record.ingestion_id,
    ) is None

def test_reject_modified_start_timestamp(conn):

    record = make_record()

    with conn:
        insert_ingestion_record(conn, record)

    updated = finalize(
        record,
        IngestionStatus.INGESTED,
        document_type="INVOICE",
        entity_id="INV-TEST",
        started_at=record.started_at - timedelta(seconds=1),
    )

    with pytest.raises(
        ValueError,
        match="Start timestamp cannot be modified",
    ):

        with conn:
            update_ingestion_record(conn, updated)

    assert get_ingestion_record(
        conn,
        record.ingestion_id,
    ) == record

def test_ingestion_finalization_zero_rows(conn):

    record = make_record()

    with conn:
        insert_ingestion_record(conn, record)

    conn.execute("""
        CREATE TEMP TRIGGER ignore_ingestion_update
        BEFORE UPDATE ON document_ingestions
        BEGIN
            SELECT RAISE(IGNORE);
        END;
    """)

    updated = successful_record(record)

    with pytest.raises(
        ValueError,
        match="Ingestion record could not be finalized",
    ):

        with conn:
            update_ingestion_record(conn, updated)

    assert get_ingestion_record(
        conn,
        record.ingestion_id,
    ) == record
