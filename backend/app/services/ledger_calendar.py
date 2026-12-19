"""Seller statements use the same Colombo calendar as shop order filters."""

from datetime import date, datetime, timedelta, timezone
import re


# Match the existing order-service convention without requiring OS tzdata.
COLOMBO = timezone(timedelta(hours=5, minutes=30), name="Asia/Colombo")


def _iso_day(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def ledger_statement_fields(value):
    """Derive display/filter fields without rewriting the stored timestamp."""
    unknown = {"statementDate": None, "statementTime": None}
    if isinstance(value, datetime):
        timestamp = value
    elif isinstance(value, date):
        return {**unknown, "statementDate": value.isoformat()}
    elif isinstance(value, str):
        if day := _iso_day(value):
            # A calendar-only value does not prove a time.
            return {**unknown, "statementDate": day.isoformat()}
        try:
            timestamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return unknown
    else:
        return unknown

    if timestamp.tzinfo is None:
        # Legacy naive timestamps follow the same documented UTC storage
        # convention as seller order filters and ledger chronological sorting.
        timestamp = timestamp.replace(tzinfo=timezone.utc)
    try:
        local = timestamp.astimezone(COLOMBO)
    except (OverflowError, ValueError):
        return unknown
    return {"statementDate": local.date().isoformat(), "statementTime": local.strftime("%H:%M")}


def ledger_statement_window(date_from="", date_to=""):
    """Return a filter for [local start day, day after local end day)."""
    if not date_from and not date_to:
        return lambda _day: True
    start = _iso_day(date_from)
    end = _iso_day(date_to)
    if (date_from and start is None) or (date_to and end is None):
        return lambda _day: False
    first = start.toordinal() if start else 1
    # Ordinal arithmetic also handles a selected end date of 9999-12-31.
    stop = (end or date.max).toordinal() + 1

    def includes(value):
        day = _iso_day(value)
        return day is not None and first <= day.toordinal() < stop

    return includes
