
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
