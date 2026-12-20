from enum import Enum

from pydantic import BaseModel, Field

from app.schemas.purchase_order import PurchaseOrder
from app.schemas.goods_receipt import GoodsReceipt
from app.schemas.invoice import Invoice


class ExtractionStatus(str, Enum):

    SUCCESS = "SUCCESS"
    FAILED = "FAILED"


class ExtractionStage(str, Enum):

    DOCUMENT_PROCESSING = "DOCUMENT_PROCESSING"
    CLASSIFICATION = "CLASSIFICATION"
    HEADER_EXTRACTION = "HEADER_EXTRACTION"
    LINE_ITEM_EXTRACTION = "LINE_ITEM_EXTRACTION"
    CONVERSION = "CONVERSION"
    COMPLETED = "COMPLETED"


class InformationExtractionResult(BaseModel):

    file_name: str

    file_path: str

    document_type: str | None = None

    status: ExtractionStatus

    stage: ExtractionStage

    extraction_method: str | None = None

    confidence: float | None = Field(
        default=None,
        ge=0,
        le=1
    )

    page_count: int | None = Field(
        default=None,
        ge=1
    )

    processing_time_seconds: float = Field(ge=0)

    document: PurchaseOrder | GoodsReceipt | Invoice | None = None

    error: str | None = None

