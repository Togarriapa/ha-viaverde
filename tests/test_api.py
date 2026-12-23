"""Offline checks of the parsing. Run: python tests/test_api.py (needs aiohttp)."""

import asyncio
from datetime import date, datetime
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components" / "viaverde"))
from api import (  # noqa: E402
    LISBON, ViaVerdeClient, _extracts_query, movement_key, parse_amount, parse_dates, parse_summary,
)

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

assert s["month_unpaid_count"] == 1 and [m["amount"] for m in s["movements"]] == [0.75, 3.75]
assert s["movements"][1]["plate"] == "AA-00-AA" and len({m["key"] for m in s["movements"]}) == 2
assert movement_key(movements[0]) == s["movements"][1]["key"]

empty = parse_summary([], [], date(2026, 12, 1))
assert empty["month_total"] == 0 and empty["last_amount"] is None and empty["last"] == {}
assert empty["statement_amount"] is None

# Empty month: the last movement falls back to the previous month, totals stay this month's.
prev = parse_summary([], [], date(2026, 12, 1), movements)
assert prev["month_total"] == 0 and prev["month_count"] == 0 and prev["movements"] == []
assert prev["last_amount"] == 3.75 and prev["last"]["description"] == "Loures >> Ramalhal"


class FakeClient(ViaVerdeClient):
    def __init__(self, this_month):
        super().__init__(None, "a@b.c", "x")
        self.this_month, self.calls = this_month, []

    async def _post(self, path, body, relogin=True):
        self.calls.append((path, body.get("fromDate"), body.get("toDate")))
        if path == "GetTransactions":
            rows = self.this_month if body["fromDate"].startswith("2026-12") else movements
            return {"Transactions": rows, "TotalRows": len(rows)}
        return {"Extracts": []}


now = datetime(2026, 12, 1, 0, 30, tzinfo=LISBON)
c = FakeClient([])
r = asyncio.run(c.fetch_summary(now))
assert r["last_amount"] == 3.75 and r["month_count"] == 0
tx = [x for x in c.calls if x[0] == "GetTransactions"]
assert len(tx) == 2 and tx[1][1:] == ("2026-11-01T00:00:00", "2026-11-30T23:59:59"), tx
c = FakeClient(movements)  # a month with movements costs no extra call
asyncio.run(c.fetch_summary(now))
assert len([x for x in c.calls if x[0] == "GetTransactions"]) == 1

print("ok")
