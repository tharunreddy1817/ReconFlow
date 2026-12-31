import pytest

from fastapi import HTTPException
from PIL import Image

from app.api.utils.uploads import (
    validate_filename,
    validate_file_content,
)


@pytest.mark.parametrize("extension", [".tif", ".tiff"])
def test_tiff_extension_rejected(extension):

    with pytest.raises(HTTPException) as error:
        validate_filename(f"document{extension}")

    assert error.value.status_code == 415


@pytest.mark.parametrize(
    "extension",
    [".png", ".jpg", ".jpeg", ".pdf"],
)
def test_renamed_tiff_rejected(tmp_path, extension):

    path = tmp_path / f"document{extension}"

    Image.new("RGB", (2, 2)).save(path, format="TIFF")

    with pytest.raises(HTTPException) as error:
        validate_file_content(path)

    assert error.value.status_code == 415