import re
import unicodedata

PRODUCT_ABBREVIATIONS: dict[str, str] = {
    "nic": "network adapter",
    "network interface card": "network adapter",
    "ssd": "solid state drive",
    "hdd": "hard disk drive",
    "cpu": "central processing unit",
    "gpu": "graphics processing unit",
    "psu": "power supply unit",
    "ram": "random access memory",
}

def normalize_description(description: str) -> str:
    text = unicodedata.normalize("NFKC", description)

    text = text.casefold()

    text = re.sub(r"[^\w\s.+/%-]", " ", text)

    text = re.sub(r"\s+", " ", text)

    return text.strip()


def normalize_product_id(
    product_id: str | None
) -> str | None:

    if product_id is None:
        return None

    normalized = product_id.strip()

    return normalized or None


def normalize_unit(unit: str) -> str:
    return unit.strip().upper()

def normalize_product_aliases(
    description: str,
) -> str:

    normalized = normalize_description(
        description
    )

    # Treat underscores as word separators.
    normalized = normalized.replace("_", " ")

    # Process longer aliases first.
    aliases = sorted(
        PRODUCT_ABBREVIATIONS,
        key=len,
        reverse=True,
    )

    for abbreviation in aliases:

        pattern = (
            r"\b"
            + re.escape(abbreviation)
            + r"\b"
        )

        normalized = re.sub(
            pattern,
            PRODUCT_ABBREVIATIONS[abbreviation],
            normalized,
        )

    return " ".join(normalized.split())