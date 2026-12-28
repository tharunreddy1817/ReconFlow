from pathlib import Path
from functools import lru_cache

import numpy as np
import pymupdf

from PIL import Image, ImageOps
from paddleocr import PaddleOCR

from app.schemas.extraction import (
    TextRegion,
    PageExtraction,
    DocumentExtraction
)

from app.document_processing.pdf_extractor import (
    validate_pdf
)


OCR_DPI = 300

MIN_TEXT_CHARACTERS = 30

SUPPORTED_IMAGE_FORMATS = {
    ".png",
    ".jpg",
    ".jpeg",
    ".tiff",
    ".bmp"
}

@lru_cache(maxsize=1)
def get_ocr_engine():

    return PaddleOCR(
        lang="en",
        device="cpu",
        enable_mkldnn=False,
        text_detection_model_name="PP-OCRv5_mobile_det",
        text_recognition_model_name="PP-OCRv5_mobile_rec",
        use_doc_orientation_classify=False,
        use_doc_unwarping=False,
        use_textline_orientation=False,
        cpu_threads=4
    )

def validate_image(file_path: str | Path) -> Path:

    path = Path(file_path)

    if not path.exists():
        raise FileNotFoundError(
            f"File not found: {path}"
        )

    if not path.is_file():
        raise ValueError(
            f"Path is not a file: {path}"
        )

    if path.suffix.lower() not in SUPPORTED_IMAGE_FORMATS:
        raise ValueError(
            f"Unsupported image format: {path.suffix}"
        )

    if path.stat().st_size == 0:
        raise ValueError(
            f"Image file is empty: {path}"
        )

    return path


def load_image(file_path: str | Path) -> np.ndarray:

    path = validate_image(file_path)

    try:
        with Image.open(path) as image:

            image = ImageOps.exif_transpose(image)

            image = image.convert("RGB")

            return np.array(image)

    except OSError as error:

        raise ValueError(
            f"Unable to read image: {path}"
        ) from error

def extract_text_regions(
    image: np.ndarray
) -> list[TextRegion]:

    engine = get_ocr_engine()

    # PaddleOCR expects BGR for NumPy image input.
    image_bgr = np.ascontiguousarray(
        image[:, :, ::-1]
    )

    results = engine.predict(image_bgr)

    regions = []

    for result in results:

        data = result.json["res"]

        texts = data["rec_texts"]
        scores = data["rec_scores"]
        polygons = data["rec_polys"]

        if not (len(texts) == len(scores) == len(polygons)):

            raise ValueError(
                "Inconsistent OCR response: text, confidence "
                "and polygon counts do not match."
            )

        for text, score, polygon in zip(
            texts,
            scores,
            polygons
        ):

            text = str(text).strip()

            if not text:
                continue

            bounding_box = [
                [float(point[0]), float(point[1])]
                for point in polygon
            ]

            regions.append(
                TextRegion(
                    text=text,
                    confidence=float(score),
                    bounding_box=bounding_box
                )
            )

    return regions

def extract_ocr_page(
    image: np.ndarray,
    page_number: int
) -> PageExtraction:

    regions = extract_text_regions(image)

    text = "\n".join(
        region.text for region in regions
    )

    character_count = len(
        "".join(text.split())
    )

    confidence = (
        sum(
            region.confidence
            for region in regions
        ) / len(regions)
        if regions
        else None
    )

    return PageExtraction(
        page_number=page_number,
        text=text,
        character_count=character_count,
        extraction_method=(
            "ocr" if text else "none"
        ),
        needs_ocr=False,
        confidence=confidence,
        text_regions=regions
    )

def build_ocr_document_result(
    path: Path,
    pages: list[PageExtraction]
) -> DocumentExtraction:

    full_text = "\n\n".join(
        page.text for page in pages
    ).strip()

    regions = [
        region
        for page in pages
        for region in page.text_regions
    ]

    confidence = (
        sum(
            region.confidence
            for region in regions
        ) / len(regions)
        if regions
        else None
    )

    return DocumentExtraction(
        file_name=path.name,
        file_path=str(path),
        page_count=len(pages),
        pages=pages,
        full_text=full_text,
        extraction_method=(
            "ocr" if full_text else "none"
        ),
        needs_ocr=False,
        confidence=confidence
    )

def extract_ocr_image(
    file_path: str | Path
) -> DocumentExtraction:

    path = validate_image(file_path)

    image = load_image(path)

    page = extract_ocr_page(
        image,
        page_number=1
    )

    return build_ocr_document_result(
        path,
        [page]
    )

def extract_ocr_pdf(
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

            for page_number in range(1, len(document) + 1):

                page = document.load_page(page_number - 1)

                pixmap = page.get_pixmap(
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

                result = extract_ocr_page(
                    image,
                    page_number
                )

                pages.append(result)

    except pymupdf.FileDataError as error:

        raise ValueError(
            f"Unable to read PDF: {path}"
        ) from error

    return build_ocr_document_result(
        path,
        pages
    )