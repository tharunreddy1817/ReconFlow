from pathlib import Path
from typing import Literal

import numpy as np
import pymupdf

from app.schemas.extraction import (
    PageExtraction,
    DocumentExtraction
)

from app.document_processing.pdf_extractor import (
    extract_native_pdf
)

from app.document_processing.ocr_extractor import (
    extract_ocr_image,
    extract_ocr_page,
    SUPPORTED_IMAGE_FORMATS,
    OCR_DPI
)


SUPPORTED_DOCUMENT_FORMATS = {
    ".pdf",
    *SUPPORTED_IMAGE_FORMATS
}


def validate_document(file_path: str | Path) -> Path:

    path = Path(file_path)

    if not path.exists():
        raise FileNotFoundError(
            f"File not found: {path}"
        )

    if not path.is_file():
        raise ValueError(
            f"Path is not a file: {path}"
        )

    if path.suffix.lower() not in SUPPORTED_DOCUMENT_FORMATS:
        raise ValueError(
            f"Unsupported document format: {path.suffix}"
        )

    if path.stat().st_size == 0:
        raise ValueError(
            f"Document is empty: {path}"
        )

    return path


def determine_extraction_method(
    pages: list[PageExtraction]
) -> Literal["native", "ocr", "mixed", "none"]:

    methods: set[Literal["native", "ocr"]] = {
        page.extraction_method
        for page in pages
        if page.extraction_method != "none"
    }

    if not methods:
        return "none"

    if len(methods) > 1:
        return "mixed"

    return next(iter(methods))


def calculate_document_confidence(
    pages: list[PageExtraction]
) -> float | None:

    scores = [
        region.confidence
        for page in pages
        for region in page.text_regions
    ]

    if not scores:
        return None

    return sum(scores) / len(scores)


def build_document_result(
    path: Path,
    pages: list[PageExtraction]
) -> DocumentExtraction:

    full_text = "\n\n".join(
        page.text for page in pages
    ).strip()

    return DocumentExtraction(
        file_name=path.name,
        file_path=str(path),
        page_count=len(pages),
        pages=pages,
        full_text=full_text,
        extraction_method=determine_extraction_method(
            pages
        ),
        needs_ocr=any(
            page.needs_ocr for page in pages
        ),
        confidence=calculate_document_confidence(
            pages
        )
    )


def extract_pdf(
    file_path: str | Path
) -> DocumentExtraction:

    path = Path(file_path)

    native_result = extract_native_pdf(path)

    if not native_result.needs_ocr:
        return native_result

    final_pages = []

    with pymupdf.open(path) as document:

        for native_page in native_result.pages:

            if not native_page.needs_ocr:
                final_pages.append(native_page)
                continue

            pdf_page = document[
                native_page.page_number - 1
            ]

            pixmap = pdf_page.get_pixmap(
                dpi=OCR_DPI,
                colorspace=pymupdf.csRGB,
                alpha=False
            )

            image = np.frombuffer(
                pixmap.samples,
                dtype=np.uint8
            ).reshape(
                pixmap.height,
                pixmap.width,
                3
            )

            ocr_page = extract_ocr_page(
                image,
                native_page.page_number
            )

            if ocr_page.text.strip():
                final_pages.append(ocr_page)

            else:
                fallback_page = native_page.model_copy(
                    update={"needs_ocr": False}
                )

                final_pages.append(fallback_page)

    return build_document_result(
        path,
        final_pages
    )


def extract_document(
    file_path: str | Path
) -> DocumentExtraction:

    path = validate_document(file_path)

    if path.suffix.lower() == ".pdf":
        return extract_pdf(path)

    return extract_ocr_image(path)