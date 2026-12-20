import argparse
import json

from pathlib import Path

from app.information_extraction import (
    process_document,
    process_documents
)

from app.schemas.information_extraction import (
    ExtractionStatus
)


def main():

    parser = argparse.ArgumentParser(
        description="ReconFlow document extraction pipeline"
    )

    parser.add_argument(
        "path",
        help="Path to a document or directory"
    )

    parser.add_argument(
        "--output",
        default=None,
        help="Optional JSON output file"
    )

    args = parser.parse_args()

    path = Path(args.path)

    if path.is_dir():

        supported_extensions = {
            ".pdf",
            ".png",
            ".jpg",
            ".jpeg",
            ".tiff",
            ".tif",
            ".bmp"
        }

        files = sorted([
            file
            for file in path.iterdir()
            if file.is_file()
            and file.suffix.lower()
            in supported_extensions
        ])

        if not files:
            parser.error("No supported documents found")

        file_paths: list[str | Path] = []
        file_paths.extend(files)
        results = process_documents(file_paths)

    else:

        results = [process_document(path)]

    successful = 0
    failed = 0

    for result in results:

        print("\n" + "=" * 60)

        print(result.model_dump_json(indent=4))

        if result.status == ExtractionStatus.SUCCESS:

            successful += 1

        else:

            failed += 1

    print("\n" + "=" * 60)
    print("PROCESSING SUMMARY")
    print("=" * 60)

    print("Total documents:", len(results))
    print("Successful:", successful)
    print("Failed:", failed)

    if args.output:

        output_path = Path(args.output)

        output_path.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        data = [
            result.model_dump(mode="json")
            for result in results
        ]

        with open(
            output_path,
            "w",
            encoding="utf-8"
        ) as file:

            json.dump(data, file, indent=4)

        print("\nResults saved to:", output_path)

    return 1 if failed else 0


if __name__ == "__main__":

    raise SystemExit(main())