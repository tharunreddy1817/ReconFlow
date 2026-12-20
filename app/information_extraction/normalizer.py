import re
import unicodedata


def normalize_text(text: str) -> str:

    text = unicodedata.normalize("NFKC", text)

    text = text.replace("\r\n", "\n")
    text = text.replace("\r", "\n")
    text = text.replace("\u00a0", " ")

    lines = [
        line.strip()
        for line in text.split("\n")
    ]

    text = "\n".join(lines)

    text = re.sub(r"\n{3,}", "\n\n", text)

    return text.strip()


def normalize_for_matching(text: str) -> str:

    text = normalize_text(text).lower()

    text = re.sub(r"\s+", " ", text)

    return text.strip()

