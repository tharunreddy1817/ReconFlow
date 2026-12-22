
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Generator

from fastapi import HTTPException, UploadFile

import re
from pathlib import PureWindowsPath

import warnings
from PIL import Image, UnidentifiedImageError

ALLOWED_EXTENSIONS = frozenset({
    ".pdf",
    ".png",
    ".jpg",
    ".jpeg",
})

MAX_UPLOAD_SIZE = 20 * 1024 * 1024
CHUNK_SIZE = 1024 * 1024

MAX_FILENAME_LENGTH = 255

WINDOWS_RESERVED_NAMES = frozenset({
    "CON",
    "PRN",
    "AUX",
    "NUL",
    "CONIN$",
    "CONOUT$",
    *[f"COM{i}" for i in range(1, 10)],
    *[f"LPT{i}" for i in range(1, 10)],
})

MAX_IMAGE_PIXELS = 25_000_000

def validate_filename(
    filename: str | None,
) -> str:

    if not filename or not filename.strip():

        raise HTTPException(
            status_code=400,
            detail="File name is required.",
        )

    if len(filename.encode("utf-8")) > MAX_FILENAME_LENGTH:

        raise HTTPException(
            status_code=400,
            detail="File name is too long.",
        )

    if filename in {".", ".."}:

        raise HTTPException(
            status_code=400,
            detail="Invalid file name.",
        )

    if filename != filename.strip():

        raise HTTPException(
            status_code=400,
            detail="Invalid file name.",
        )

    if filename.endswith("."):

        raise HTTPException(
            status_code=400,
            detail="Invalid file name.",
        )

    if re.search(
        r'[<>:"/\\|?*\x00-\x1f\x7f]',
        filename,
    ):

        raise HTTPException(
            status_code=400,
            detail="Unsafe file name.",
        )

    base_name = (
        filename.split(".", 1)[0]
        .rstrip(" ")
        .upper()
    )

    if (
        base_name in WINDOWS_RESERVED_NAMES
        or PureWindowsPath(filename).is_reserved()
    ):

        raise HTTPException(
            status_code=400,
            detail="Reserved file name.",
        )

    extension = Path(filename).suffix.lower()

    if extension not in ALLOWED_EXTENSIONS:

        raise HTTPException(
            status_code=415,
            detail="Unsupported file extension.",
        )

    return filename


@contextmanager
def temporary_upload(
    upload: UploadFile,
) -> Generator[Path, None, None]:

    try:
        filename = validate_filename(upload.filename)

        with TemporaryDirectory(
            prefix="reconflow_"
        ) as directory:

            file_path = Path(directory) / filename
            total_size = 0

            with file_path.open("wb") as destination:
                while True:
                    chunk = upload.file.read(CHUNK_SIZE)

                    if not chunk:
                        break

                    total_size += len(chunk)

                    if total_size > MAX_UPLOAD_SIZE:
                        raise HTTPException(
                            status_code=413,
                            detail="File exceeds the 20 MB limit.",
                        )

                    destination.write(chunk)

            if total_size == 0:
                raise HTTPException(
                    status_code=400,
                    detail="Uploaded file is empty.",
                )

            yield file_path

    finally:
        upload.file.close()


def validate_image_content(
    file_path: Path,
    expected_format: str,
) -> None:

    try:

        with warnings.catch_warnings():

            warnings.simplefilter(
                "error",
                Image.DecompressionBombWarning,
            )

            with Image.open(file_path) as image:

                if image.format != expected_format:

                    raise HTTPException(
                        status_code=415,
                        detail="Image format does not match extension.",
                    )

                width, height = image.size

                if width * height > MAX_IMAGE_PIXELS:

                    raise HTTPException(
                        status_code=413,
                        detail="Image dimensions are too large.",
                    )

                image.verify()

            # Reopen after verify() to check decoding.
            with Image.open(file_path) as image:

                image.load()

    except (
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ):

        raise HTTPException(
            status_code=413,
            detail="Image dimensions are too large.",
        ) from None

    except (
        UnidentifiedImageError,
        OSError,
        SyntaxError,
        ValueError,
    ):

        raise HTTPException(
            status_code=400,
            detail="Invalid or corrupted image.",
        ) from None


def validate_file_content(
    file_path: Path,
) -> None:

    extension = file_path.suffix.lower()

    with file_path.open("rb") as file:

        header = file.read(8)

    if extension == ".pdf":

        if not header.startswith(b"%PDF-"):

            raise HTTPException(
                status_code=415,
                detail="File content is not a PDF.",
            )

    elif extension == ".png":

        if not header.startswith(
            b"\x89PNG\r\n\x1a\n"
        ):

            raise HTTPException(
                status_code=415,
                detail="File content is not a PNG image.",
            )

        validate_image_content(
            file_path,
            expected_format="PNG",
        )

    elif extension in {".jpg", ".jpeg"}:

        if not header.startswith(
            b"\xff\xd8\xff"
        ):

            raise HTTPException(
                status_code=415,
                detail="File content is not a JPEG image.",
            )

        validate_image_content(
            file_path,
            expected_format="JPEG",
        )

    else:

        raise HTTPException(
            status_code=415,
            detail="Unsupported file type.",
        )

