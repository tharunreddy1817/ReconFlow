
from typing import Annotated

from fastapi import (
    APIRouter,
    HTTPException,
    Query,
)

from app.api.dependencies import DatabaseDependency
from app.api.schemas import PaginatedResponse

from app.database.ingestion_repository import (
    count_ingestions,
    get_ingestion_record,
    list_ingestions,
)

from app.schemas.ingestion import (
    IngestionRecord,
    IngestionStatus,
)


router = APIRouter(
    prefix="/ingestions",
    tags=["Ingestions"],
)


@router.get(
    "",
    response_model=PaginatedResponse[IngestionRecord],
)
def list_ingestion_records(
    conn: DatabaseDependency,
    status: IngestionStatus | None = None,
    limit: Annotated[
        int,
        Query(ge=1, le=100),
    ] = 50,
    offset: Annotated[
        int,
        Query(ge=0),
    ] = 0,
) -> PaginatedResponse[IngestionRecord]:

    # Keep count and page queries in one read snapshot.
    conn.execute("BEGIN")

    try:

        total = count_ingestions(
            conn,
            status=status,
        )

        records = list_ingestions(
            conn,
            status=status,
            limit=limit,
            offset=offset,
        )

    finally:

        conn.rollback()

    return PaginatedResponse[IngestionRecord](
        items=[
            sanitize_ingestion_record(record)
            for record in records
        ],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{ingestion_id}",
    response_model=IngestionRecord,
)
def retrieve_ingestion_record(
    ingestion_id: str,
    conn: DatabaseDependency,
) -> IngestionRecord:

    record = get_ingestion_record(
        conn,
        ingestion_id,
    )

    if record is None:

        raise HTTPException(
            status_code=404,
            detail=(
                f"Ingestion record not found: "
                f"{ingestion_id}"
            ),
        )

    return sanitize_ingestion_record(record)

def sanitize_ingestion_record(
    record: IngestionRecord,
) -> IngestionRecord:

    if record.status == IngestionStatus.FAILED:

        return record.model_copy(
            update={
                "error_message": "Document processing failed."
            }
        )

    if record.status == IngestionStatus.CONFLICT:

        return record.model_copy(
            update={
                "error_message": (
                    "Document conflicts with an existing record."
                )
            }
        )

    return record