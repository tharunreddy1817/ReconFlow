import sqlite3
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]

DB_PATH = PROJECT_ROOT / "data" / "reconflow.db"
SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"


def get_connection(
    db_path=DB_PATH,
    *,
    check_same_thread: bool = True,
) -> sqlite3.Connection:

    conn = sqlite3.connect(
        db_path,
        check_same_thread=check_same_thread,
    )

    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")

    return conn


def initialize_database(db_path=DB_PATH) -> None:
    conn = get_connection(db_path)

    try:
        schema = SCHEMA_PATH.read_text(encoding="utf-8")
        conn.executescript(schema)
        conn.commit()

    finally:
        conn.close()


if __name__ == "__main__":
    initialize_database()
    print(f"Database initialized successfully: {DB_PATH}")