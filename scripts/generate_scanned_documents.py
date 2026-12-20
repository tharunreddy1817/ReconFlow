import json
import random
from pathlib import Path

import pymupdf
import numpy as np

from PIL import Image, ImageFilter, ImageEnhance


ROOT_DIR = Path(__file__).resolve().parents[1]

NATIVE_DIR = ROOT_DIR / "data" / "documents" / "native"
SCANNED_DIR = ROOT_DIR / "data" / "documents" / "scanned"

SEED = 42
SAMPLES_PER_TYPE = 10

random.seed(SEED)
rng = np.random.default_rng(SEED)


QUALITY_SETTINGS = {
    "high": {
        "dpi": 300,
        "rotation": 0,
        "blur": 0,
        "noise": 0,
        "contrast": 1.0
    },
    "medium": {
        "dpi": 200,
        "rotation": 1.5,
        "blur": 0.5,
        "noise": 5,
        "contrast": 0.9
    },
    "low": {
        "dpi": 150,
        "rotation": 3,
        "blur": 1.0,
        "noise": 12,
        "contrast": 0.75
    }
}

def pdf_to_images(pdf_path, dpi):

    images = []

    with pymupdf.open(pdf_path) as document:

        for page in document:

            pixmap = page.get_pixmap(
                dpi=dpi,
                colorspace=pymupdf.csRGB,
                alpha=False
            )

            image = Image.frombytes(
                "RGB",
                (pixmap.width, pixmap.height),
                pixmap.samples
            )

            images.append(image)

    return images

def add_noise(image, noise_level):

    if noise_level == 0:
        return image

    image_array = np.array(image, dtype=np.float32)

    noise = rng.normal(
        loc=0,
        scale=noise_level,
        size=image_array.shape
    )

    noisy_array = image_array + noise

    noisy_array = np.clip(
        noisy_array,
        0,
        255
    ).astype(np.uint8)

    return Image.fromarray(noisy_array)

def simulate_scan(image, quality):

    settings = QUALITY_SETTINGS[quality]

    image = image.convert("L")

    if settings["rotation"] > 0:

        angle = random.uniform(
            -settings["rotation"],
            settings["rotation"]
        )

        image = image.rotate(
            angle,
            resample=Image.Resampling.BICUBIC,
            expand=True,
            fillcolor=255
        )

    if settings["blur"] > 0:

        image = image.filter(
            ImageFilter.GaussianBlur(
                radius=settings["blur"]
            )
        )

    enhancer = ImageEnhance.Contrast(image)

    image = enhancer.enhance(
        settings["contrast"]
    )

    image = add_noise(
        image,
        settings["noise"]
    )

    return image.convert("RGB")

def generate_scanned_document(pdf_path, quality):

    settings = QUALITY_SETTINGS[quality]

    images = pdf_to_images(
        pdf_path,
        settings["dpi"]
    )

    processed_images = [
        simulate_scan(image, quality)
        for image in images
    ]

    if not processed_images:
        raise ValueError(f"No pages found in {pdf_path}")

    output_dir = SCANNED_DIR / quality

    output_dir.mkdir(
        parents=True,
        exist_ok=True
    )

    filename = f"{pdf_path.stem}_{quality}"

    scanned_pdf_path = output_dir / f"{filename}.pdf"

    processed_images[0].save(
        scanned_pdf_path,
        "PDF",
        resolution=settings["dpi"],
        save_all=True,
        append_images=processed_images[1:]
    )

    image_paths = []

    for page_number, image in enumerate(
        processed_images, start=1
    ):

        image_path = output_dir / (
            f"{filename}_page_{page_number}.png"
        )

        image.save(image_path)

        image_paths.append(
            str(image_path.relative_to(ROOT_DIR))
        )

    return {
        "source_pdf": str(
            pdf_path.relative_to(ROOT_DIR)
        ),
        "quality": quality,
        "dpi": settings["dpi"],
        "scanned_pdf": str(
            scanned_pdf_path.relative_to(ROOT_DIR)
        ),
        "image_paths": image_paths,
        "page_count": len(processed_images)
    }

def main():

    SCANNED_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    document_groups = {
        "purchase_order": sorted(
            NATIVE_DIR.glob("PO*.pdf")
        ),
        "goods_receipt": sorted(
            NATIVE_DIR.glob("GR*.pdf")
        ),
        "invoice": sorted(
            NATIVE_DIR.glob("INV*.pdf")
        )
    }

    manifest = []

    for document_type, files in document_groups.items():

        if not files:
            raise ValueError(
                f"No PDFs found for {document_type}"
            )

        selected_files = random.sample(
            files,
            min(SAMPLES_PER_TYPE, len(files))
        )

        print(f"\nProcessing {document_type}...")

        for pdf_path in selected_files:

            for quality in QUALITY_SETTINGS:

                record = generate_scanned_document(
                    pdf_path,
                    quality
                )

                record["document_type"] = document_type

                manifest.append(record)

        print(
            f"Processed {len(selected_files)} "
            "source documents."
        )

    manifest_path = SCANNED_DIR / "manifest.json"

    with open(
        manifest_path, "w", encoding="utf-8"
    ) as file:

        json.dump(manifest, file, indent=4)

    print("\nScanned document generation completed.")
    print(f"Scanned PDFs: {len(manifest)}")

    print(
        "PNG Images:",
        sum(len(r["image_paths"]) for r in manifest)
    )

    print(f"Manifest: {manifest_path}")


if __name__ == "__main__":
    main()