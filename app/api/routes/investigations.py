from typing import Annotated

from fastapi import (
    APIRouter,
    HTTPException,
    Path,
    Query,
)

from app.api.dependencies import (
    InvestigationServiceDependency,
)

from app.api.schemas import (
    PaginatedResponse,
    ErrorResponse,
)

from app.api.investigation_schemas import (
    InvestigationResponse,
)

from app.agent.models import InvestigationRequest

from app.agent.investigation_models import (
    InvestigationStatus,
)

from app.agent.report_validator import (
    InvestigationValidationError,
)

from app.database.investigation_repository import (
    InvestigationNotFoundError,
    InvestigationReviewConflictError,
    StaleInvestigationError,
)

from app.services.investigation_service import (
    InvestigationInvoiceNotFoundError,
)

from app.schemas.investigation_persistence import (
    InvestigationReview,
    InvestigationReviewRequest,
)

from app.schemas.reconciliation import ReviewStatus


router = APIRouter(
    tags=["Investigations"],
)


RecordID = Annotated[
    str,
    Path(min_length=1, max_length=128),
]


PageLimit = Annotated[
    int,
    Query(ge=1, le=100),
]


PageOffset = Annotated[
    int,
    Query(ge=0),
]


# ------------------------------------------
# Create investigation
# ------------------------------------------

@router.post(
    "/investigations",
    response_model=InvestigationResponse,
    status_code=201,
    responses={
        404: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
    },
)
def create_investigation(
    request: InvestigationRequest,
    service: InvestigationServiceDependency,
) -> InvestigationResponse:

    try:

        record = service.investigate_invoice(
            request
        )

    except InvestigationInvoiceNotFoundError:

        raise HTTPException(
            status_code=404,
            detail="Invoice not found.",
        ) from None

    return InvestigationResponse.from_record(
        record
    )


# ------------------------------------------
# List investigations
# ------------------------------------------

@router.get(
    "/investigations",
    response_model=PaginatedResponse[
        InvestigationResponse
    ],
)
def retrieve_investigations(
    service: InvestigationServiceDependency,

    status: InvestigationStatus | None = None,

    review_status: ReviewStatus | None = None,

    limit: PageLimit = 50,

    offset: PageOffset = 0,
) -> PaginatedResponse[InvestigationResponse]:

    records, total = service.get_investigation_page(
        status=status,
        review_status=review_status,
        limit=limit,
        offset=offset,
    )

    return PaginatedResponse[
        InvestigationResponse
    ](
        items=[
            InvestigationResponse.from_record(record)
            for record in records
        ],

        total=total,

        limit=limit,

        offset=offset,
    )


# ------------------------------------------
# Retrieve individual investigation
# ------------------------------------------

@router.get(
    "/investigations/{investigation_id}",
    response_model=InvestigationResponse,
    responses={
        404: {"model": ErrorResponse},
    },
)
def retrieve_investigation(
    investigation_id: RecordID,
    service: InvestigationServiceDependency,
) -> InvestigationResponse:

    try:

        record = service.get_investigation(
            investigation_id
        )

    except InvestigationNotFoundError:

        raise HTTPException(
            status_code=404,
            detail="Investigation not found.",
        ) from None

    return InvestigationResponse.from_record(
        record
    )


# ------------------------------------------
# Invoice investigation history
# ------------------------------------------

@router.get(
    "/invoices/{invoice_id}/investigations",
    response_model=PaginatedResponse[
        InvestigationResponse
    ],
    responses={
        404: {"model": ErrorResponse},
    },
)
def retrieve_invoice_investigations(
    invoice_id: RecordID,

    service: InvestigationServiceDependency,

    limit: PageLimit = 50,

    offset: PageOffset = 0,
) -> PaginatedResponse[InvestigationResponse]:

    try:

        records, total = (
            service.get_invoice_investigation_page(
                invoice_id,
                limit=limit,
                offset=offset,
            )
        )

    except InvestigationInvoiceNotFoundError:

        raise HTTPException(
            status_code=404,
            detail="Invoice not found.",
        ) from None

    return PaginatedResponse[
        InvestigationResponse
    ](
        items=[
            InvestigationResponse.from_record(record)
            for record in records
        ],

        total=total,

        limit=limit,

        offset=offset,
    )


# ------------------------------------------
# Submit human review
# ------------------------------------------

@router.post(
    "/investigations/{investigation_id}/reviews",
    response_model=InvestigationReview,
    status_code=201,
    responses={
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
)
def submit_investigation_review(
    investigation_id: RecordID,

    request: InvestigationReviewRequest,

    service: InvestigationServiceDependency,
) -> InvestigationReview:

    try:

        return service.review_investigation(
            investigation_id,
            request,
        )

    except InvestigationNotFoundError:

        raise HTTPException(
            status_code=404,
            detail="Investigation not found.",
        ) from None

    except InvestigationReviewConflictError:

        raise HTTPException(
            status_code=409,
            detail=(
                "Investigation cannot be reviewed "
                "in its current state."
            ),
        ) from None

    except (
        StaleInvestigationError,
        InvestigationValidationError,
    ):

        raise HTTPException(
            status_code=409,
            detail=(
                "Investigation evidence is no longer "
                "current or valid."
            ),
        ) from None


# ------------------------------------------
# Retrieve human review history
# ------------------------------------------

@router.get(
    "/investigations/{investigation_id}/reviews",
    response_model=list[InvestigationReview],
    responses={
        404: {"model": ErrorResponse},
    },
)
def retrieve_investigation_reviews(
    investigation_id: RecordID,

    service: InvestigationServiceDependency,
) -> list[InvestigationReview]:

    try:

        return service.get_investigation_reviews(
            investigation_id
        )

    except InvestigationNotFoundError:

        raise HTTPException(
            status_code=404,
            detail="Investigation not found.",
        ) from None