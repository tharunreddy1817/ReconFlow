from typing import Literal

from pydantic import BaseModel, Field


class TextRegion(BaseModel):

    text: str

    confidence: float = Field(ge=0, le=1)

    bounding_box: list[list[float]] = Field(
        min_length=4,
        max_length=4
    )


class PageExtraction(BaseModel):

    page_number: int = Field(ge=1)

    text: str

    character_count: int = Field(ge=0)

    extraction_method: Literal[
        "native", "ocr", "none"
    ]

    needs_ocr: bool = False

    confidence: float | None = Field(
        default=None,
        ge=0,
        le=1
    )

    text_regions: list[TextRegion] = Field(
        default_factory=list
    )


class DocumentExtraction(BaseModel):

    file_name: str

    file_path: str

    page_count: int = Field(ge=1)

    pages: list[PageExtraction]

    full_text: str

    extraction_method: Literal[
        "native", "ocr", "mixed", "none"
    ]

    needs_ocr: bool = False

    confidence: float | None = Field(
        default=None,
        ge=0,
        le=1
    )