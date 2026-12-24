import sqlite3

from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from pydantic import BaseModel


PROJECT_ROOT = Path(__file__).resolve().parents[3]

DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "reconflow.db"


class ToolError(Exception):
    pass


class RecordNotFoundError(ToolError):
    pass


class EvidenceUnavailableError(ToolError):
    pass


@contextmanager
def read_only_connection(
    db_path: str | Path = DEFAULT_DB_PATH,
) -> Iterator[sqlite3.Connection]:

    path = Path(db_path).resolve()

    if not path.is_file():
        raise FileNotFoundError(
            f"Database not found: {path}"
        )

    conn = sqlite3.connect(
        f"{path.as_uri()}?mode=ro",
        uri=True,
    )

    try:
        conn.row_factory = sqlite3.Row

        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA query_only = ON")

        yield conn

    finally:
        conn.close()


def serialize_record(record: Any) -> Any:

    if isinstance(record, BaseModel):
        return record.model_dump(mode="json")

    if isinstance(record, list):
        return [
            serialize_record(item)
            for item in record
        ]

    if isinstance(record, dict):
        return {
            key: serialize_record(value)
            for key, value in record.items()
        }

    return record


def require_record(
    record: Any,
    record_type: str,
    record_id: str,
) -> Any:

    if record is None:
        raise RecordNotFoundError(
            f"{record_type} not found: {record_id}"
        )

    return record