from pathlib import Path
from time import perf_counter

from app.document_processing.extractor import (
    extract_document
)

from app.information_extraction.classifier import (
    DocumentType,
    classify_document
)

from app.information_extraction.header_extractor import (
    extract_header
)

from app.information_extraction.line_item_extractor import (
    extract_line_items
)

from app.information_extraction.converter import (
    convert_document
)

from app.schemas.information_extraction import (
    ExtractionStatus,
    ExtractionStage,
    InformationExtractionResult
)


def process_document(
    file_path: str | Path
) -> InformationExtractionResult:

    path = Path(file_path)

    start_time = perf_counter()

    stage = ExtractionStage.DOCUMENT_PROCESSING

    document_type = None
    extraction_method = None
    confidence = None
    page_count = None

    try:

        # Step 1: Extract document text

        extracted = extract_document(path)

        extraction_method = extracted.extraction_method
        confidence = extracted.confidence
        page_count = extracted.page_count

        # Step 2: Classify document

        stage = ExtractionStage.CLASSIFICATION

        document_type = classify_document(
            extracted.full_text
        )

        if document_type == DocumentType.UNKNOWN:

            raise ValueError(
                "Unable to classify document"
            )

        # Step 3: Extract header fields

        stage = ExtractionStage.HEADER_EXTRACTION

        header = extract_header(
            extracted.full_text,
            document_type
        )

        # Step 4: Extract line items

        stage = ExtractionStage.LINE_ITEM_EXTRACTION

        items = extract_line_items(
            extracted.full_text,
            document_type
        )

        # Step 5: Convert and validate

        stage = ExtractionStage.CONVERSION

        structured_document = convert_document(
            document_type,
            header,
            items
        )

        # Step 6: Return successful result

        return InformationExtractionResult(
            file_name=path.name,
            file_path=str(path),
            document_type=document_type.value,
            status=ExtractionStatus.SUCCESS,
            stage=ExtractionStage.COMPLETED,
            extraction_method=extraction_method,
            confidence=confidence,
            page_count=page_count,
            processing_time_seconds=round(
                perf_counter() - start_time,
                4
            ),
            document=structured_document
        )

    except Exception as exc:

        return InformationExtractionResult(
            file_name=path.name,
            file_path=str(path),
            document_type=(
                document_type.value
                if document_type is not None
                else None
            ),
            status=ExtractionStatus.FAILED,
            stage=stage,
            extraction_method=extraction_method,
            confidence=confidence,
            page_count=page_count,
            processing_time_seconds=round(
                perf_counter() - start_time,
                4
            ),
            error=f"{type(exc).__name__}: {exc}"
        )

def process_documents(
    file_paths: list[str | Path]
) -> list[InformationExtractionResult]:

    results = []

    for file_path in file_paths:

        result = process_document(file_path)

        results.append(result)

    return results

