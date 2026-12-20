from pathlib import Path
from typing import cast

import pymupdf

from app.schemas.extraction import (
    PageExtraction,
    DocumentExtraction
)


MIN_TEXT_CHARACTERS = 30

def validate_pdf(file_path: str | Path) -> Path:

    path = Path(file_path)

    if not path.exists():
        raise FileNotFoundError(
            f"File not found: {path}"
        )

    if not path.is_file():
        raise ValueError(
            f"Path is not a file: {path}"
        )

    if path.suffix.lower() != ".pdf":
        raise ValueError(
            f"Unsupported file format: {path.suffix}"
        )

    if path.stat().st_size == 0:
        raise ValueError(
            f"PDF file is empty: {path}"
        )

    return path

def extract_page(
    page: pymupdf.Page,
    page_number: int
) -> PageExtraction:

    text = cast(
        str,
        page.get_text(
            "text",
            sort=True
        )
    ).strip()

    character_count = len(
        "".join(text.split())
    )

    needs_ocr = (
        character_count < MIN_TEXT_CHARACTERS
    )

    return PageExtraction(
        page_number=page_number,
        text=text,
        character_count=character_count,
        extraction_method=(
            "native" if text else "none"
        ),
        needs_ocr=needs_ocr
    )

def extract_native_pdf(
    file_path: str | Path
) -> DocumentExtraction:

    path = validate_pdf(file_path)

    pages = []

    try:
        with pymupdf.open(path) as document:

            if not document.is_pdf:
                raise ValueError(
                    f"Invalid PDF format: {path}"
                )

            if document.needs_pass:
                raise ValueError(
                    f"Password-protected PDF: {path}"
                )

            if len(document) == 0:
                raise ValueError(
                    f"PDF contains no pages: {path}"
                )

            for page_index in range(len(document)):

                page_number = page_index + 1
                page = document.load_page(page_index)

                result = extract_page(
                    page,
                    page_number
                )

                pages.append(result)

    except pymupdf.FileDataError as error:

        raise ValueError(
            f"Unable to read PDF: {path}"
        ) from error

    full_text = "\n\n".join(
        page.text for page in pages
    ).strip()

    needs_ocr = any(
        page.needs_ocr for page in pages
    )

    return DocumentExtraction(
        file_name=path.name,
        file_path=str(path),
        page_count=len(pages),
        pages=pages,
        full_text=full_text,
        extraction_method=(
            "native" if full_text else "none"
        ),
        needs_ocr=needs_ocr
    )

