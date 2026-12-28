import sqlite3

from contextlib import closing


def test_agent_database_investigations_are_empty(
    agent_integration_db,
):

    with closing(
        sqlite3.connect(agent_integration_db)
    ) as conn:

        investigations = conn.execute(
            "SELECT COUNT(*) FROM investigations"
        ).fetchone()[0]

        reviews = conn.execute(
            "SELECT COUNT(*) FROM investigation_reviews"
        ).fetchone()[0]

        invoices = conn.execute(
            "SELECT COUNT(*) FROM invoices"
        ).fetchone()[0]

        reconciliation_results = conn.execute(
            "SELECT COUNT(*) FROM reconciliation_results"
        ).fetchone()[0]

        assert investigations == 0

        assert reviews == 0

        assert invoices > 0

        assert reconciliation_results > 0

        assert not conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

def test_agent_database_path_isolation(
    agent_integration_db,
    agent_seed_db,
    tmp_path,
):

    assert agent_integration_db.is_file()

    assert (
        agent_integration_db.resolve()
        != agent_seed_db.resolve()
    )

    assert agent_integration_db.resolve().is_relative_to(
        tmp_path.resolve()
    )

def test_agent_database_mutation_does_not_affect_seed(
    agent_integration_db,
    agent_seed_db,
):

    with closing(
        sqlite3.connect(agent_integration_db)
    ) as conn:

        with conn:
            conn.execute("""
                CREATE TABLE isolation_probe (
                    id INTEGER PRIMARY KEY
                )
            """)

            conn.execute(
                "INSERT INTO isolation_probe VALUES (1)"
            )

        assert conn.execute(
            "SELECT COUNT(*) FROM isolation_probe"
        ).fetchone()[0] == 1

    with closing(
        sqlite3.connect(
            f"{agent_seed_db.resolve().as_uri()}?mode=ro",
            uri=True,
        )
    ) as conn:

        assert conn.execute("""
            SELECT name
            FROM sqlite_master
            WHERE type = 'table'
              AND name = 'isolation_probe'
        """).fetchone() is None

def test_agent_database_has_no_mutation_artifacts(
    agent_integration_db,
):

    with closing(
        sqlite3.connect(agent_integration_db)
    ) as conn:

        assert conn.execute("""
            SELECT name
            FROM sqlite_master
            WHERE type = 'table'
              AND name = 'isolation_probe'
        """).fetchone() is None

        assert conn.execute(
            "SELECT COUNT(*) FROM investigations"
        ).fetchone()[0] == 0

        assert conn.execute(
            "SELECT COUNT(*) FROM investigation_reviews"
        ).fetchone()[0] == 0

def test_agent_database_preserves_seed_records(
    agent_integration_db,
):

    expected_counts = {
        "suppliers": 20,
        "products": 100,
        "purchase_orders": 300,
        "goods_receipts": 270,
        "invoices": 330,
        "invoice_items": 972,
        "reconciliation_runs": 1,
        "reconciliation_results": 330,
        "investigations": 0,
        "investigation_reviews": 0,
    }

    with closing(
        sqlite3.connect(agent_integration_db)
    ) as conn:

        for table, expected in expected_counts.items():

            actual = conn.execute(
                f"SELECT COUNT(*) FROM {table}"
            ).fetchone()[0]

            assert actual == expected, table

        assert conn.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0] == "ok"

        assert not conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()
