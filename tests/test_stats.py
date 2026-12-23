from datetime import date, datetime, timezone
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components" / "viaverde"))
from stats import build_points, fetch_from, last_day  # noqa: E402

DAILY = {date(2026, 12, 14): 2.25, date(2026, 12, 16): 3.75, date(2026, 12, 23): 9.0}
TODAY = date(2026, 12, 23)


def test_backfill_points_are_cumulative_and_skip_today():
    pts = build_points(DAILY, 0.0, TODAY)
    assert [p["sum"] for p in pts] == [2.25, 6.0]
    assert pts[0]["start"] == datetime(2026, 12, 14, 0, 0, tzinfo=timezone.utc)  # Lisbon winter = UTC
    assert all(p["start"].minute == 0 and p["start"].tzinfo for p in pts)


def test_summer_day_start_is_utc_shifted():
    pts = build_points({date(2026, 7, 1): 1.0}, 0.0, TODAY)
    assert pts[0]["start"] == datetime(2026, 6, 30, 23, 0, tzinfo=timezone.utc)


def test_incremental_continues_from_last_point_and_is_idempotent():
    stored = last_day(datetime(2026, 12, 14, 0, 0, tzinfo=timezone.utc))
    assert stored == date(2026, 12, 14)
    assert fetch_from(stored, TODAY) == date(2026, 12, 15)
    pts = build_points(DAILY, 2.25, TODAY, after=stored)
    assert [p["sum"] for p in pts] == [6.0]
    assert build_points(DAILY, 6.0, TODAY, after=date(2026, 12, 16)) == []  # nothing twice


def test_fetch_window():
    assert fetch_from(None, TODAY) == date(2025, 12, 23)
    assert fetch_from(date(2026, 12, 22), TODAY) is None  # only today left: incomplete
    assert last_day(datetime(2026, 12, 14, tzinfo=timezone.utc).timestamp()) == date(2026, 12, 14)
    assert last_day(None) is None
