
from typing import Annotated

from fastapi import (
    APIRouter,
    File,
    Response,
    UploadFile,
)

from app.api.dependencies import IngestionServiceDependency
from app.api.utils.uploads import (
    temporary_upload,
    validate_file_content,
)

from app.schemas.ingestion import (
    IngestionResult,
    IngestionStatus,
)

router = APIRouter(
    prefix="/documents",
    tags=["Documents"],
)


@router.post(
    "/upload",
    response_model=IngestionResult,
    status_code=201,
    responses={
        200: {"description": "Document already ingested"},
        400: {"description": "Invalid upload"},
        409: {"description": "Document conflict"},
        413: {"description": "File too large"},
        415: {"description": "Unsupported file type"},
        422: {"description": "Document processing failed"},
        500: {"description": "Internal processing failure"},
    },
)

def upload_document(
    response: Response,
    service: IngestionServiceDependency,
    file: Annotated[UploadFile, File()],
) -> IngestionResult:

    with temporary_upload(file) as file_path:

        validate_file_content(file_path)

        result = service.ingest_and_persist(
            file_path
        )

    status_codes = {
        IngestionStatus.INGESTED: 201,
        IngestionStatus.SKIPPED_DUPLICATE_FILE: 200,
        IngestionStatus.SKIPPED_EXISTING_ENTITY: 200,
        IngestionStatus.CONFLICT: 409,
        IngestionStatus.FAILED: 500,
    }

    response.status_code = status_codes.get(
        result.record.status,
        500,
    )

    if result.record.status in {
        IngestionStatus.FAILED,
        IngestionStatus.CONFLICT,
    }:

        message = (
            "Document conflicts with an existing record."
            if result.record.status
            == IngestionStatus.CONFLICT
            else "Document processing failed."
        )

        safe_record = result.record.model_copy(
            update={
                "error_message": message,
            }
        )

        return result.model_copy(
            update={
                "record": safe_record,
                "extraction_result": None,
            }
        )

    return result
