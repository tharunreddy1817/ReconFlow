import argparse
from collections import Counter

from app.database.connection import get_connection

from app.reconciliation.engine import (
    reconcile_invoice,
    reconcile_all_invoices
)


def main():

    parser = argparse.ArgumentParser(
        description="Run ReconFlow reconciliation"
    )

    parser.add_argument(
        "--invoice-id",
        type=str,
        help="Reconcile a specific invoice"
    )

    args = parser.parse_args()

    conn = get_connection()

    try:

        if args.invoice_id:

            result = reconcile_invoice(
                conn,
                args.invoice_id
            )

            print(
                result.model_dump_json(indent=2)
            )

        else:

            results = reconcile_all_invoices(conn)

            status_counts = Counter()
            exception_counts = Counter()

            total_disputed = 0
            unknown_amounts = 0

            for result in results:

                status_counts[result.status.value] += 1

                for exception in result.exceptions:

                    exception_counts[
                        exception.exception_type.value
                    ] += 1

                if result.total_disputed_amount_cents is None:

                    unknown_amounts += 1

                else:

                    total_disputed += (
                        result.total_disputed_amount_cents
                    )

            print("\nRECONCILIATION SUMMARY")
            print("-" * 40)

            print("Total invoices:", len(results))

            print("\nStatus distribution:")

            for status, count in sorted(
                status_counts.items()
            ):
                print(f"{status}: {count}")

            print("\nException distribution:")

            for exception, count in sorted(
                exception_counts.items()
            ):
                print(f"{exception}: {count}")

            print(
                "\nAggregate known disputed amount: "
                f"${total_disputed / 100:,.2f}"
            )

            print(
                "Invoices with unknown financial impact:",
                unknown_amounts
            )

    finally:
        conn.close()


if __name__ == "__main__":
    main()