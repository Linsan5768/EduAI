from datetime import datetime, timezone
from typing import Optional


def utc_now_naive() -> datetime:
    """
    Return the current UTC time as a naive datetime.

    The existing PostgreSQL schema uses TIMESTAMP WITHOUT TIME ZONE,
    so database writes remain compatible with the current schema.
    """
    return datetime.now(timezone.utc).replace(
        tzinfo=None
    )


def serialize_utc_datetime(
    value: Optional[datetime],
) -> Optional[str]:
    """
    Serialize database datetimes as explicit UTC ISO-8601 timestamps.

    Existing database timestamps are naive but are defined by this
    application as UTC.
    """
    if value is None:
        return None

    if value.tzinfo is None:
        value = value.replace(
            tzinfo=timezone.utc
        )
    else:
        value = value.astimezone(
            timezone.utc
        )

    return value.isoformat().replace(
        "+00:00",
        "Z",
    )
