"""Offline checks of the parsing. Run: python -m pytest -q tests (needs aiohttp)."""

import asyncio
from datetime import date, datetime
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components" / "viaverde"))
from api import (  # noqa: E402
    LISBON, ViaVerdeClient, _extracts_query, daily_totals, movement_key, parse_amount, parse_balance,
    parse_dates, parse_summary, slug,
)

MOVEMENTS = [  # shaped like GetTransactions items, newest first as the site sends them
    {"TransactionDates": "2026-12-16 15:51:50 > 2026-12-16 16:19:07", "NetValueWithCoin": "3,75 €",
     "Description": "Loures >> Ramalhal", "ServiceDescription": "Autoestradas",
     "LicencePlateMobilityAccount": "AA-00-AA", "PaymentStatusId": 2,
     "PaymentStatusDescription": "Aguarda confirmação", "PaymentMethod": "Cartões"},
    {"TransactionDates": "2026-12-14 08:24:44 > 2026-12-14 08:38:56", "NetValueWithCoin": "0,75 €",
     "Description": "Lousa >> Loures", "ServiceDescription": "Autoestradas",
     "LicencePlateMobilityAccount": "BB-11-BB", "PaymentStatusId": 1},
    {"TransactionDates": "2026-12-14 10:00:00", "NetValueWithCoin": "1,50 €",
     "Description": "Parque X", "ServiceDescription": "Estacionamento",
     "LicencePlateMobilityAccount": "AA-00-AA", "PaymentStatusId": 1},
]
EXTRACTS = [
    {"Year": 2026, "Month": 10, "Amount": 20.0},
    {"Year": 2026, "Month": 11, "Amount": 51.25, "FromDate": "2026-11-01T00:00:00",
     "ToDate": "2026-11-30T00:00:00", "ExtractDate": "2026-11-30T00:00:00", "DocumentNumber": "X1"},
]


def test_amount_and_dates():
    assert parse_amount("3,75 €") == 3.75
    assert parse_amount("1.234,50\xa0€") == 1234.5
    assert parse_amount("-0,75 €") == -0.75
    assert parse_amount("") is None and parse_amount(None) is None
    start, end = parse_dates("2026-12-16 15:51:50 > 2026-12-16 16:19:07")
    assert start == datetime(2026, 12, 16, 15, 51, 50, tzinfo=LISBON)
    assert end == datetime(2026, 12, 16, 16, 19, 7, tzinfo=LISBON)
    assert parse_dates("") == (None, None)


def test_extracts_query():
    q = _extracts_query(date(2026, 12, 23), 12)
    assert (q["fromDate"], q["toDate"]) == ("2025-12-01T00:00:00", "2027-01-01T00:00:00")


def test_summary_basics():
    s = parse_summary(MOVEMENTS, EXTRACTS, date(2026, 12, 1))
    assert s["month_total"] == 6.0 and s["month_count"] == 3 and s["month_unpaid"] == 3.75
    assert s["last_amount"] == 3.75 and s["last"]["description"] == "Loures >> Ramalhal"
    assert s["statement_amount"] == 51.25 and s["statement"]["month"] == "2026-11"
    assert len({m["key"] for m in s["movements"]}) == 3
    empty = parse_summary([], [], date(2026, 12, 1))
    assert empty["month_total"] == 0 and empty["last"] == {} and empty["by_service"] == {}
    prev = parse_summary([], [], date(2026, 12, 1), MOVEMENTS)
    assert prev["month_count"] == 0 and prev["last_amount"] == 3.75


def test_null_statement_fields_do_not_break():
    odd = [{"Year": None, "Month": None, "Amount": None}, {"Year": 2026, "Month": None},
           {"Year": "2026", "Month": "9", "Amount": "5,00 €"}, "junk", None]
    s = parse_summary([None, "x"] + MOVEMENTS, odd, date(2026, 12, 1))
    assert s["statement"]["month"] == "2026-09" and s["statement_amount"] == 5.0
    s = parse_summary(MOVEMENTS, [{"Year": 2026, "Month": None, "Amount": None}], date(2026, 12, 1))
    assert s["statement"]["month"] is None and s["statement_amount"] is None
    assert s["month_total"] == 6.0


def test_grouping_per_service_and_plate():
    s = parse_summary(MOVEMENTS, [], date(2026, 12, 1))
    assert s["by_service"] == {"Autoestradas": {"total": 4.5, "count": 2},
                               "Estacionamento": {"total": 1.5, "count": 1}}
    assert s["by_plate"]["AA-00-AA"]["total"] == 5.25 and s["by_plate"]["AA-00-AA"]["count"] == 2
    assert s["by_plate"]["AA-00-AA"]["last"]["description"] == "Loures >> Ramalhal"
    assert s["by_plate"]["BB-11-BB"]["total"] == 0.75
    s = parse_summary([{"NetValueWithCoin": "1,00 €", "TransactionDates": "2026-12-01 10:00:00"}],
                      [], date(2026, 12, 1))
    assert s["by_service"] == {"Outros": {"total": 1.0, "count": 1}} and s["by_plate"] == {}
    assert slug("Combustível") == "combustivel" and slug("AA-00-AA") == "aa_00_aa" and slug("--") == "unknown"


def test_movement_key_is_stable_while_pending():
    pending = {"TransactionDates": "2026-12-16 15:51:50", "NetValueWithCoin": "0,00 €",
               "Description": "Loures >> Ramalhal", "ServiceDescription": "Autoestradas",
               "LicencePlateMobilityAccount": "AA-00-AA", "PaymentStatusId": 2}
    done = {**pending, "TransactionDates": "2026-12-16 15:51:50 > 2026-12-16 16:19:07",
            "NetValueWithCoin": "3,75 €", "PaymentStatusId": 1}
    assert movement_key(pending) == movement_key(done)
    assert movement_key(done) != movement_key({**done, "LicencePlateMobilityAccount": "ZZ"})


def test_parse_balance():
    assert parse_balance("<div>Saldo atual: <b>0,00&nbsp;€</b></div>") == 0.0
    assert parse_balance("<p>SALDO ATUAL:\n 1.234,56 €</p>") == 1234.56
    assert parse_balance("Saldo actual: -3,5 EUR") == -3.5
    assert parse_balance("<html>nothing here</html>") is None
    assert parse_balance("Saldo atual: indisponível") is None
    assert parse_balance("") is None and parse_balance(None) is None


def test_daily_totals():
    assert daily_totals(MOVEMENTS + [{"NetValueWithCoin": "x", "TransactionDates": ""}]) == {
        date(2026, 12, 16): 3.75, date(2026, 12, 14): 2.25}


class FakeClient(ViaVerdeClient):
    def __init__(self, this_month):
        super().__init__(None, "a@b.c", "x")
        self.this_month, self.calls = this_month, []

    async def _post(self, path, body, relogin=True):
        self.calls.append((path, body.get("fromDate"), body.get("toDate")))
        if path == "GetTransactions":
            rows = self.this_month if body["fromDate"].startswith("2026-12") else MOVEMENTS
            return {"Transactions": rows, "TotalRows": len(rows)}
        return {"Extracts": []}

    async def fetch_balance(self):
        return 7.5


def test_fetch_summary_previous_month_fallback():
    now = datetime(2026, 12, 1, 0, 30, tzinfo=LISBON)
    c = FakeClient([])
    r = asyncio.run(c.fetch_summary(now))
    assert r["last_amount"] == 3.75 and r["month_count"] == 0 and r["balance"] == 7.5
    tx = [x for x in c.calls if x[0] == "GetTransactions"]
    assert len(tx) == 2 and tx[1][1:] == ("2026-11-01T00:00:00", "2026-11-30T23:59:59"), tx
    c = FakeClient(MOVEMENTS)
    asyncio.run(c.fetch_summary(now))
    assert len([x for x in c.calls if x[0] == "GetTransactions"]) == 1


def test_fetch_balance_cached_and_tolerant():
    class Resp:
        def __init__(self, status, text):
            self.status, self._t = status, text

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def text(self):
            return self._t

    class Session:
        def __init__(self, resp):
            self.resp, self.gets = resp, 0

        def get(self, *a, **k):
            self.gets += 1
            return self.resp

    s = Session(Resp(200, "Saldo atual: 2,50 €"))
    c = ViaVerdeClient(s, "a@b.c", "x")
    c._logged_in = True
    assert asyncio.run(c.fetch_balance()) == 2.5
    assert asyncio.run(c.fetch_balance()) == 2.5 and s.gets == 1  # cached for 6 h
    s = Session(Resp(200, "<html>new layout</html>"))
    c = ViaVerdeClient(s, "a@b.c", "x")
    c._logged_in = True
    assert asyncio.run(c.fetch_balance()) is None
    s = Session(Resp(500, ""))
    c = ViaVerdeClient(s, "a@b.c", "x")
    c._logged_in = True
    assert asyncio.run(c.fetch_balance()) is None


def test_parse_balance_real_page_markup():
    # The live page splits the cents into a <sup> (2026-12-23).
    html = '<h2> Saldo atual: <strong> 0,<sup>00 €</sup> </strong> </h2>'
    assert parse_balance(html) == 0.0
    assert parse_balance('<h2>Saldo atual: <strong>12,<sup>34 €</sup></strong></h2>') == 12.34
