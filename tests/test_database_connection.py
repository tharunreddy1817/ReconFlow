import sqlite3

from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock

import pytest

from app.database import connection
from app.database.connection import (
    get_connection,
    initialize_database,
)

from threading import Barrier

@pytest.fixture
def db_path(tmp_path):

    path = tmp_path / "connection_test.db"

    initialize_database(path)

    return path

def test_connection_configuration(db_path):

    with closing(get_connection(db_path)) as conn:

        assert conn.row_factory is sqlite3.Row

        assert conn.execute(
            "PRAGMA foreign_keys"
        ).fetchone()[0] == 1

        assert conn.execute(
            "PRAGMA read_uncommitted"
        ).fetchone()[0] == 0

        assert conn.execute(
            "PRAGMA busy_timeout"
        ).fetchone()[0] > 0

        assert not conn.in_transaction

def test_foreign_keys_on_independent_connections(
    db_path,
):

    with closing(get_connection(db_path)) as first:

        with closing(get_connection(db_path)) as second:

            for conn in [first, second]:

                assert conn.execute(
                    "PRAGMA foreign_keys"
                ).fetchone()[0] == 1

def test_repeated_initialization_preserves_data(
    db_path,
):

    with closing(get_connection(db_path)) as conn:

        with conn:

            conn.execute("""
                CREATE TABLE initialization_probe (
                    id INTEGER PRIMARY KEY,
                    value TEXT NOT NULL
                )
            """)

            conn.execute("""
                INSERT INTO initialization_probe
                VALUES (1, 'preserve me')
            """)

        original_tables = {
            row[0]
            for row in conn.execute("""
                SELECT name
                FROM sqlite_master
                WHERE type = 'table'
            """)
        }

    initialize_database(db_path)
    initialize_database(db_path)

    with closing(get_connection(db_path)) as conn:

        row = conn.execute("""
            SELECT value
            FROM initialization_probe
            WHERE id = 1
        """).fetchone()

        assert row["value"] == "preserve me"

        current_tables = {
            row[0]
            for row in conn.execute("""
                SELECT name
                FROM sqlite_master
                WHERE type = 'table'
            """)
        }

        assert current_tables == original_tables

        assert conn.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0] == "ok"

def test_initialization_closes_connection(
    tmp_path,
    monkeypatch,
):

    path = tmp_path / "initialization.db"

    conn = get_connection(path)

    monkeypatch.setattr(
        connection,
        "get_connection",
        Mock(return_value=conn),
    )

    initialize_database(path)

    with pytest.raises(sqlite3.ProgrammingError):

        conn.execute("SELECT 1")

@pytest.mark.parametrize(
    "failure_stage",
    ["schema_read", "schema_execution", "commit"],
)
def test_initialization_failure_closes_connection(
    tmp_path,
    monkeypatch,
    failure_stage,
):

    conn = Mock()
    schema_path = Mock()

    schema_path.read_text.return_value = "SELECT 1;"

    error = RuntimeError("Initialization failed")

    if failure_stage == "schema_read":

        schema_path.read_text.side_effect = error

    elif failure_stage == "schema_execution":

        conn.executescript.side_effect = error

    else:

        conn.commit.side_effect = error

    monkeypatch.setattr(
        connection,
        "get_connection",
        Mock(return_value=conn),
    )

    monkeypatch.setattr(
        connection,
        "SCHEMA_PATH",
        schema_path,
    )

    with pytest.raises(
        RuntimeError,
        match="Initialization failed",
    ):

        initialize_database(
            tmp_path / "failed.db"
        )

    conn.close.assert_called_once()

def test_uncommitted_changes_are_invisible(
    db_path,
):

    with closing(get_connection(db_path)) as writer:

        with writer:

            writer.execute("""
                CREATE TABLE isolation_probe (
                    id INTEGER PRIMARY KEY
                )
            """)

        with closing(get_connection(db_path)) as reader:

            writer.execute("BEGIN IMMEDIATE")

            writer.execute("""
                INSERT INTO isolation_probe
                VALUES (1)
            """)

            assert writer.execute("""
                SELECT COUNT(*)
                FROM isolation_probe
            """).fetchone()[0] == 1

            assert reader.execute("""
                SELECT COUNT(*)
                FROM isolation_probe
            """).fetchone()[0] == 0

            writer.commit()

            assert reader.execute("""
                SELECT COUNT(*)
                FROM isolation_probe
            """).fetchone()[0] == 1

def test_connection_close_rolls_back(
    db_path,
):

    with closing(get_connection(db_path)) as conn:

        with conn:

            conn.execute("""
                CREATE TABLE rollback_probe (
                    id INTEGER PRIMARY KEY
                )
            """)

        conn.execute("""
            INSERT INTO rollback_probe
            VALUES (1)
        """)

        assert conn.in_transaction

    with closing(get_connection(db_path)) as conn:

        assert conn.execute("""
            SELECT COUNT(*)
            FROM rollback_probe
        """).fetchone()[0] == 0

def test_default_connection_rejects_cross_thread_access(
    db_path,
):

    with closing(get_connection(db_path)) as conn:

        def execute_query():

            return conn.execute(
                "SELECT 1"
            ).fetchone()[0]

        with ThreadPoolExecutor(
            max_workers=1
        ) as executor:

            future = executor.submit(execute_query)

            with pytest.raises(
                sqlite3.ProgrammingError
            ):

                future.result(timeout=5)

def test_explicit_cross_thread_access(
    db_path,
):

    with closing(
        get_connection(
            db_path,
            check_same_thread=False,
        )
    ) as conn:

        def execute_query():

            return conn.execute(
                "SELECT 1"
            ).fetchone()[0]

        with ThreadPoolExecutor(
            max_workers=1
        ) as executor:

            future = executor.submit(execute_query)

            assert future.result(timeout=5) == 1

def test_database_lock_contention_and_recovery(
    db_path,
):

    with closing(get_connection(db_path)) as first:

        with first:

            first.execute("""
                CREATE TABLE lock_probe (
                    id INTEGER PRIMARY KEY
                )
            """)

        with closing(get_connection(db_path)) as second:

            second.execute("PRAGMA busy_timeout = 50")

            first.execute("BEGIN IMMEDIATE")

            first.execute("""
                INSERT INTO lock_probe VALUES (1)
            """)

            with pytest.raises(
                sqlite3.OperationalError,
                match="database is locked",
            ):

                second.execute("BEGIN IMMEDIATE")

            assert not second.in_transaction

            first.commit()

            with second:

                second.execute("BEGIN IMMEDIATE")

                second.execute("""
                    INSERT INTO lock_probe VALUES (2)
                """)

            rows = second.execute("""
                SELECT id
                FROM lock_probe
                ORDER BY id
            """).fetchall()

            assert [row[0] for row in rows] == [1, 2]

            assert second.execute(
                "PRAGMA integrity_check"
            ).fetchone()[0] == "ok"

def test_concurrent_independent_transactions(
    db_path,
):

    with closing(get_connection(db_path)) as conn:

        with conn:

            conn.execute("""
                CREATE TABLE concurrent_probe (
                    id INTEGER PRIMARY KEY
                )
            """)

    barrier = Barrier(4)

    def write_record(record_id):

        with closing(get_connection(db_path)) as conn:

            barrier.wait(timeout=10)

            with conn:

                conn.execute("BEGIN IMMEDIATE")

                conn.execute(
                    "INSERT INTO concurrent_probe VALUES (?)",
                    (record_id,),
                )

        return record_id

    with ThreadPoolExecutor(max_workers=4) as executor:

        futures = [
            executor.submit(write_record, number)
            for number in range(1, 5)
        ]

        completed = [
            future.result(timeout=15)
            for future in futures
        ]

    assert sorted(completed) == [1, 2, 3, 4]

    with closing(get_connection(db_path)) as conn:

        rows = conn.execute("""
            SELECT id
            FROM concurrent_probe
            ORDER BY id
        """).fetchall()

        assert [row[0] for row in rows] == [1, 2, 3, 4]

        assert conn.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0] == "ok"