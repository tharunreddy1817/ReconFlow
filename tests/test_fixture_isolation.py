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