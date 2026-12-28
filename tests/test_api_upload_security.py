
import pytest

from PIL import Image

from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.main import create_app

from app.api.dependencies import (
    get_ingestion_service,
)

from app.api.utils import uploads

from app.api.utils.uploads import (
    validate_filename,
    validate_file_content,
)

import warnings

from io import BytesIO
from unittest.mock import Mock

from fastapi import HTTPException, UploadFile
from PIL import Image

from app.api.utils import uploads

from unittest.mock import MagicMock

@pytest.mark.parametrize(
    "filename",
    [
        "../invoice.pdf",
        "..\\invoice.pdf",
        "C:\\invoice.pdf",
        "invoice.pdf:stream",
        "CON.pdf",
        "NUL.png",
        "COM1.pdf",
        "LPT1.jpg",
        "invoice.pdf.",
        " invoice.pdf",
        "invoice.pdf ",
        "invoice?.pdf",
        "invoice\x00.pdf",
        "a" * 256 + ".pdf",
    ],
)
def test_unsafe_filenames(filename):

    with pytest.raises(HTTPException) as exc:

        validate_filename(filename)

    assert exc.value.status_code == 400


@pytest.mark.parametrize(
    "filename",
    [
        "invoice.pdf",
        "Invoice December.PDF",
        "receipt.png",
        "receipt.jpeg",
    ],
)
def test_safe_filenames(filename):

    assert validate_filename(filename) == filename


def test_pdf_signature(tmp_path):

    path = tmp_path / "invoice.pdf"

    path.write_bytes(
        b"%PDF-1.4\nmock document\n%%EOF"
    )

    validate_file_content(path)


@pytest.mark.parametrize(
    "filename",
    [
        "invoice.pdf",
        "receipt.png",
        "receipt.jpg",
    ],
)
def test_disguised_file_content(
    tmp_path,
    filename,
):

    path = tmp_path / filename

    path.write_bytes(
        b"This is not a supported document"
    )

    with pytest.raises(HTTPException) as exc:

        validate_file_content(path)

    assert exc.value.status_code == 415


@pytest.mark.parametrize(
    "extension,image_format",
    [
        ("png", "PNG"),
        ("jpg", "JPEG"),
        ("jpeg", "JPEG"),
    ],
)
def test_valid_images(
    tmp_path,
    extension,
    image_format,
):

    path = tmp_path / f"receipt.{extension}"

    with Image.new(
        "RGB",
        (20, 20),
        color="white",
    ) as image:

        image.save(
            path,
            format=image_format,
        )

    validate_file_content(path)


def test_corrupted_png(tmp_path):

    path = tmp_path / "receipt.png"

    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        b"corrupted content"
    )

    with pytest.raises(HTTPException) as exc:

        validate_file_content(path)

    assert exc.value.status_code == 400


def test_image_pixel_limit(
    tmp_path,
    monkeypatch,
):

    path = tmp_path / "receipt.png"

    with Image.new(
        "RGB",
        (20, 20),
    ) as image:

        image.save(path)

    monkeypatch.setattr(
        uploads,
        "MAX_IMAGE_PIXELS",
        100,
    )

    with pytest.raises(HTTPException) as exc:

        validate_file_content(path)

    assert exc.value.status_code == 413


def test_invalid_upload_never_reaches_service(
    tmp_path,
):

    app = create_app(
        db_path=tmp_path / "security.db"
    )

    class ForbiddenIngestionService:

        def ingest_and_persist(self, file_path):

            pytest.fail(
                "Invalid file reached ingestion service"
            )

    app.dependency_overrides[
        get_ingestion_service
    ] = lambda: ForbiddenIngestionService()

    with TestClient(app) as client:

        response = client.post(
            "/api/v1/documents/upload",
            files={
                "file": (
                    "invoice.pdf",
                    b"not a PDF",
                    "application/pdf",
                )
            },
        )

        assert response.status_code == 415

        assert (
            response.json()["error"]["code"]
            == "UNSUPPORTED_MEDIA_TYPE"
        )


def test_mismatched_image_extension(tmp_path):

    path = tmp_path / "receipt.png"

    with Image.new(
        "RGB",
        (20, 20),
    ) as image:

        image.save(
            path,
            format="JPEG",
        )

    with pytest.raises(HTTPException) as exc:

        validate_file_content(path)

    assert exc.value.status_code == 415

@pytest.mark.parametrize(
    "filename",
    [
        ".",
        "..",
        "invoice.pdf.",
        " invoice.pdf",
        "invoice.pdf ",
    ],
)
def test_invalid_filename_boundaries(filename):

    with pytest.raises(HTTPException) as exc:

        uploads.validate_filename(filename)

    assert exc.value.status_code == 400

def test_filename_exact_byte_limit():

    filename = "a" * 251 + ".pdf"

    assert len(filename.encode("utf-8")) == 255

    assert uploads.validate_filename(filename) == filename

@pytest.mark.parametrize(
    "filename, expected_bytes",
    [
        ("a" * 252 + ".pdf", 256),
        ("é" * 126 + ".pdf", 256),
    ],
)
def test_filename_exceeds_byte_limit(
    filename,
    expected_bytes,
):

    assert len(filename.encode("utf-8")) == expected_bytes

    with pytest.raises(HTTPException) as exc:

        uploads.validate_filename(filename)

    assert exc.value.status_code == 400

    assert exc.value.detail == "File name is too long."

def test_valid_unicode_filename():

    filename = "é" * 125 + ".pdf"

    assert len(filename.encode("utf-8")) == 254

    assert uploads.validate_filename(filename) == filename

@pytest.mark.parametrize(
    "exception_type",
    [
        Image.DecompressionBombWarning,
        Image.DecompressionBombError,
    ],
)
def test_decompression_bomb_rejected(
    tmp_path,
    monkeypatch,
    exception_type,
):

    path = tmp_path / "invoice.png"

    def reject_image(*args, **kwargs):

        raise exception_type(
            "Simulated oversized image"
        )

    monkeypatch.setattr(
        uploads.Image,
        "open",
        reject_image,
    )

    with pytest.raises(HTTPException) as exc:

        uploads.validate_image_content(
            path,
            expected_format="PNG",
        )

    assert exc.value.status_code == 413

    assert exc.value.detail == (
        "Image dimensions are too large."
    )

def test_decompression_warning_promoted_to_error(
    tmp_path,
    monkeypatch,
):

    path = tmp_path / "invoice.png"

    def warn_on_open(*args, **kwargs):

        warnings.warn(
            "Simulated decompression warning",
            Image.DecompressionBombWarning,
        )

        pytest.fail(
            "Decompression warning was not intercepted"
        )

    monkeypatch.setattr(
        uploads.Image,
        "open",
        warn_on_open,
    )

    with pytest.raises(HTTPException) as exc:

        uploads.validate_image_content(
            path,
            expected_format="PNG",
        )

    assert exc.value.status_code == 413

def test_content_validator_unsupported_extension(
    tmp_path,
):

    path = tmp_path / "invoice.txt"

    path.write_bytes(b"Unsupported document")

    with pytest.raises(HTTPException) as exc:

        uploads.validate_file_content(path)

    assert exc.value.status_code == 415

    assert exc.value.detail == "Unsupported file type."

def test_image_decoding_failure(
    tmp_path,
    monkeypatch,
):

    path = tmp_path / "invoice.png"

    verified_image = Mock()

    verified_image.format = "PNG"
    verified_image.size = (100, 100)

    decoded_image = Mock()

    decoded_image.load.side_effect = OSError(
        "Simulated decoding failure"
    )

    first_context = MagicMock()

    first_context.__enter__.return_value = (
        verified_image
    )

    second_context = MagicMock()

    second_context.__enter__.return_value = (
        decoded_image
    )

    open_image = Mock(
        side_effect=[
            first_context,
            second_context,
        ]
    )

    monkeypatch.setattr(
        uploads.Image,
        "open",
        open_image,
    )

    with pytest.raises(HTTPException) as exc:

        uploads.validate_image_content(
            path,
            expected_format="PNG",
        )

    assert exc.value.status_code == 400

    assert exc.value.detail == (
        "Invalid or corrupted image."
    )

    verified_image.verify.assert_called_once()

    decoded_image.load.assert_called_once()

    assert open_image.call_count == 2
