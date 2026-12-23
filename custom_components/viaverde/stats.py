"""Pure helpers for the long-term spend statistic (no Home Assistant imports)."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

LISBON = ZoneInfo("Europe/Lisbon")
BACKFILL_DAYS = 365


def last_day(last_start: datetime | float | int | None) -> date | None:
    """The Lisbon day of the newest stored point (recorder gives a datetime or epoch seconds)."""
    if last_start is None:
        return None
    if not isinstance(last_start, datetime):
        last_start = datetime.fromtimestamp(float(last_start), timezone.utc)
    return last_start.astimezone(LISBON).date()


def fetch_from(stored_day: date | None, today: date) -> date | None:
    """First day to fetch, or None when there is no complete day left to add."""
    start = today - timedelta(days=BACKFILL_DAYS) if stored_day is None else stored_day + timedelta(days=1)
    return start if start < today else None


def build_points(daily: dict[date, float], base_sum: float, today: date,
                 after: date | None = None) -> list[dict]:
    """Cumulative daily points. Only complete days (before today) newer than `after`, so
    running it again with the stored last point adds nothing twice."""
    points, total = [], base_sum
    for day in sorted(daily):
        if day >= today or (after is not None and day <= after):
            continue
        total = round(total + daily[day], 2)
        start = datetime(day.year, day.month, day.day, tzinfo=LISBON).astimezone(timezone.utc)
        points.append({"start": start, "state": total, "sum": total})
    return points
