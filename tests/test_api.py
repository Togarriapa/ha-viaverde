"""Offline checks of the parsing. Run: python tests/test_api.py (needs aiohttp)."""

from datetime import date, datetime
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components" / "viaverde"))
from api import LISBON, _extracts_query, parse_amount, parse_dates, parse_summary  # noqa: E402

assert parse_amount("3,75 €") == 3.75
assert parse_amount("1.234,50\xa0€") == 1234.5
assert parse_amount("-0,75 €") == -0.75
assert parse_amount("") is None and parse_amount(None) is None

start, end = parse_dates("2026-12-16 15:51:50 > 2026-12-16 16:19:07")
assert start == datetime(2026, 12, 16, 15, 51, 50, tzinfo=LISBON)
assert end == datetime(2026, 12, 16, 16, 19, 7, tzinfo=LISBON)
assert parse_dates("2026-12-01 09:00:00") == (datetime(2026, 12, 1, 9, tzinfo=LISBON),) * 2
assert parse_dates("") == (None, None)

q = _extracts_query(date(2026, 12, 23), 12)
assert (q["fromDate"], q["toDate"]) == ("2025-12-01T00:00:00", "2027-01-01T00:00:00")
q = _extracts_query(date(2026, 3, 5), 1)
assert (q["fromDate"], q["toDate"]) == ("2026-02-01T00:00:00", "2026-04-01T00:00:00")

movements = [  # shaped like GetTransactions items, newest first as the site sends them
    {"TransactionDates": "2026-12-16 15:51:50 > 2026-12-16 16:19:07", "NetValueWithCoin": "3,75 €",
     "Description": "Loures >> Ramalhal", "ServiceDescription": "Autoestradas",
     "LicencePlateMobilityAccount": "AA-00-AA", "PaymentStatusId": 2,
     "PaymentStatusDescription": "Aguarda confirmação", "PaymentMethod": "Cartões"},
    {"TransactionDates": "2026-12-14 08:24:44 > 2026-12-14 08:38:56", "NetValueWithCoin": "0,75 €",
     "PaymentStatusId": 1},
]
extracts = [
    {"Year": 2026, "Month": 10, "Amount": 20.0},
    {"Year": 2026, "Month": 11, "Amount": 51.25, "FromDate": "2026-11-01T00:00:00",
     "ToDate": "2026-11-30T00:00:00", "ExtractDate": "2026-11-30T00:00:00", "DocumentNumber": "X1"},
]
s = parse_summary(movements, extracts, date(2026, 12, 1))
assert s["month_total"] == 4.5 and s["month_count"] == 2 and s["month_unpaid"] == 3.75
assert s["last_amount"] == 3.75 and s["last"]["description"] == "Loures >> Ramalhal"
assert s["last"]["ended"] == datetime(2026, 12, 16, 16, 19, 7, tzinfo=LISBON)
assert s["statement_amount"] == 51.25 and s["statement"]["month"] == "2026-11"
assert s["statement"]["issued"] == "2026-11-30"

empty = parse_summary([], [], date(2026, 12, 1))
assert empty["month_total"] == 0 and empty["last_amount"] is None and empty["last"] == {}
assert empty["statement_amount"] is None

print("ok")
