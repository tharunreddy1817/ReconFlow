from datetime import datetime, timezone


def format_currency(
    amount_cents: int | None,
    currency: str = "USD",
) -> str:

    if amount_cents is None:
        return "Unknown"

    sign = "-" if amount_cents < 0 else ""

    dollars, cents = divmod(
        abs(amount_cents),
        100,
    )

    amount = f"{dollars:,}.{cents:02d}"

    if currency == "USD":
        return f"{sign}${amount}"

    return f"{sign}{currency} {amount}"


def format_timestamp(
    value: str | datetime | None,
) -> str:

    if value is None:
        return "—"

    if isinstance(value, str):

        try:

            value = datetime.fromisoformat(
                value.replace("Z", "+00:00")
            )

        except ValueError:

            return "Invalid timestamp"

    if value.tzinfo is None:
        return "Invalid timestamp"

    return value.astimezone(
        timezone.utc
    ).strftime(
        "%Y-%m-%d %H:%M:%S UTC"
    )


def format_status(
    status: str | None,
) -> str:

    if not status:
        return "Unknown"

    return status.replace("_", " ").title()


def format_confidence(
    confidence: float | None,
) -> str:

    if confidence is None:
        return "Unknown"

    if not 0 <= confidence <= 1:
        return "Invalid confidence"

    return f"{confidence:.2%}"


def format_duration(
    seconds: float | None,
) -> str:

    if seconds is None:
        return "Unknown"

    if seconds < 0:
        return "Invalid duration"

    return f"{seconds:.2f} s"