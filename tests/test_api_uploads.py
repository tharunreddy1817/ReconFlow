
from io import BytesIO

import pytest
from fastapi import HTTPException, UploadFile

from app.api.utils.uploads import (
    validate_filename,
    temporary_upload,
)

from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi import UploadFile

from app.api.utils import uploads

def make_upload(
    filename: str,
    content: bytes = b"sample content",
) -> UploadFile:
    return UploadFile(
        filename=filename,
        file=BytesIO(content),
    )


@pytest.mark.parametrize(
    "filename",
    [
        "invoice.pdf",
        "receipt.png",
        "purchase_order.jpg",
        "invoice.jpeg",
        "INVOICE.PDF",
    ],
)
def test_valid_filename(filename):
    assert validate_filename(filename) == filename


@pytest.mark.parametrize(
    "filename",
    [
        None,
        "",
        " ",
        "../invoice.pdf",
        "..\\invoice.pdf",
        "/invoice.pdf",
        "C:\\invoice.pdf",
    ],
)
def test_invalid_filename(filename):
    with pytest.raises(HTTPException) as exc:
        validate_filename(filename)

    assert exc.value.status_code == 400


@pytest.mark.parametrize(
    "filename",
    [
        "invoice.exe",
        "invoice.txt",
        "invoice.zip",
    ],
)
def test_unsupported_extension(filename):
    with pytest.raises(HTTPException) as exc:
        validate_filename(filename)

    assert exc.value.status_code == 415


def test_temporary_upload():
    upload = make_upload(
        "invoice.pdf",
        b"sample invoice",
    )

    with temporary_upload(upload) as path:
        assert path.exists()
        assert path.name == "invoice.pdf"
        assert path.read_bytes() == b"sample invoice"

    assert not path.exists()
    assert not path.parent.exists()
    assert upload.file.closed


def test_empty_upload():
    upload = make_upload("invoice.pdf", b"")

    with pytest.raises(HTTPException) as exc:
        with temporary_upload(upload):
            pass

    assert exc.value.status_code == 400
    assert upload.file.closed


def test_oversized_upload(monkeypatch):
    monkeypatch.setattr(
        "app.api.utils.uploads.MAX_UPLOAD_SIZE",
        10,
    )

    upload = make_upload(
        "invoice.pdf",
        b"x" * 11,
    )

    with pytest.raises(HTTPException) as exc:
        with temporary_upload(upload):
            pass

    assert exc.value.status_code == 413
    assert upload.file.closed


def test_exact_size_limit(monkeypatch):
    monkeypatch.setattr(
        "app.api.utils.uploads.MAX_UPLOAD_SIZE",
        10,
    )

    upload = make_upload(
        "invoice.pdf",
        b"x" * 10,
    )

    with temporary_upload(upload) as path:
        assert path.stat().st_size == 10


def test_cleanup_after_processing_failure():
    upload = make_upload("invoice.pdf")

    with pytest.raises(RuntimeError):
        with temporary_upload(upload) as path:
            assert path.exists()

            raise RuntimeError("Processing failed")

    assert not path.exists()
    assert not path.parent.exists()
    assert upload.file.closed

def test_cleanup_after_upload_read_failure(
    tmp_path,
    monkeypatch,
):

    class FailingStream(BytesIO):

        def __init__(self):

            super().__init__(b"%PDF-test")

            self.read_calls = 0

        def read(self, size=-1):

            self.read_calls += 1

            if self.read_calls > 1:

                raise OSError(
                    "Simulated upload read failure"
                )

            return super().read(size)

    directories = []

    def tracked_directory(*args, **kwargs):

        directory = TemporaryDirectory(
            *args,
            dir=tmp_path,
            **kwargs,
        )

        directories.append(
            Path(directory.name)
        )

        return directory

    monkeypatch.setattr(
        uploads,
        "TemporaryDirectory",
        tracked_directory,
    )

    stream = FailingStream()

    upload = UploadFile(
        file=stream,
        filename="invoice.pdf",
    )

    with pytest.raises(
        OSError,
        match="Simulated upload read failure",
    ):

        with uploads.temporary_upload(upload):

            pytest.fail(
                "Invalid upload reached processing"
            )

    assert stream.closed

    assert len(directories) == 1

    assert not directories[0].exists()

    assert list(tmp_path.iterdir()) == []

def test_stream_closed_after_filename_rejection():

    stream = BytesIO(b"%PDF-test")

    upload = UploadFile(
        file=stream,
        filename="../invoice.pdf",
    )

    with pytest.raises(HTTPException) as exc:

        with uploads.temporary_upload(upload):

            pytest.fail(
                "Unsafe filename reached processing"
            )

    assert exc.value.status_code == 400

    assert stream.closed
