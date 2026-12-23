"""Small async client for the Via Verde customer area (www.viaverde.pt).

No Home Assistant imports, so it can be tested on its own. The calls are the ones the
"Extratos e Movimentos" page makes (read from its scripts, 2026-12): a form-post login
that sets a session cookie, then two JSON endpoints.
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta
import html as htmllib
import re
import time
import unicodedata
from typing import Any
from zoneinfo import ZoneInfo

import aiohttp

SITE = "https://www.viaverde.pt"
LOGIN_URL = f"{SITE}/DesktopModules/UserLogin/Api.ashx?returnurl="
DATA_URL = f"{SITE}/particulares/DesktopModules/MVC/Transactions/Default"
# shortcut: DNN module and page ids copied from the Extratos e Movimentos page (2026-12);
# if Via Verde rebuilds that page, read them from its "DnnModule-<id>" class instead.
DATA_HEADERS = {"ModuleId": "4185", "TabId": "204", "X-Requested-With": "XMLHttpRequest"}
LOGIN_HEADERS = {"ModuleId": "0", "TabId": "204", "X-Requested-With": "XMLHttpRequest"}
# Login statuses the site's own script shows as errors; anything else means logged in.
LOGIN_ERRORS = {0: "unknown error", 1: "wrong email or password", 6: "password change required",
                10: "secondary account", 17: "account blocked"}
TIMEOUT = aiohttp.ClientTimeout(total=30)
LISBON = ZoneInfo("Europe/Lisbon")
BALANCE_URL = f"{SITE}/particulares/minha-via-verde/saldo-via-verde"
BALANCE_EVERY = 6 * 3600  # seconds between balance page fetches
# "Saldo atual: 0,00 €" once the page's tags are stripped; tolerant of case, spacing, "actual".
BALANCE_RE = re.compile(r"saldo\s+ac?tual\s*:?\s*(-?\d[\d.\s\u00a0]*(?:,\s*\d+)?)\s*(?:€|eur\b)", re.I)


class ApiError(Exception):
    """Via Verde could not be reached or answered with an error."""


class AuthError(ApiError):
    """Login was refused."""


class ViaVerdeClient:
    """Logs in with the account email and password, then reads movements and statements.

    The session needs its own cookie jar: Via Verde keeps the login in a cookie.
    """

    def __init__(self, session: aiohttp.ClientSession, email: str, password: str) -> None:
        self._session = session
        self._email = email.strip().lower()  # the website lowercases it too
        self._password = password
        self._logged_in = False
        self._balance: float | None = None
        self._balance_at: float | None = None

    async def login(self) -> None:
        form = {"action": "login", "username": self._email, "password": self._password,
                "rememberMe": "true", "lang": "pt-PT", "forceVVS": "false", "savedUrl": ""}
        try:
            async with self._session.post(
                LOGIN_URL, data=form, headers=LOGIN_HEADERS, timeout=TIMEOUT
            ) as resp:
                if resp.status != 200:
                    raise ApiError(f"login: HTTP {resp.status}")
                body = await resp.json(content_type=None) or {}
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as err:
            raise ApiError(f"login: {err}") from err
        status = body.get("Status")
        if status in LOGIN_ERRORS:
            raise AuthError(f"login refused: {LOGIN_ERRORS[status]}")
        self._logged_in = True
        # The status alone doesn't prove it: a data call does (401 without a session).
        await self._post("GetExtracts", _extracts_query(date.today(), 1), relogin=False)

    async def _post(self, path: str, body: dict[str, Any], relogin: bool = True) -> dict[str, Any]:
        if not self._logged_in:
            await self.login()
        try:
            async with self._session.post(
                f"{DATA_URL}/{path}", json=body, headers=DATA_HEADERS, timeout=TIMEOUT
            ) as resp:
                if resp.status == 401:
                    self._logged_in = False
                    if not relogin:
                        raise AuthError(f"{path}: not logged in")
                    return await self._post(path, body, relogin=False)  # session expired
                if resp.status != 200:
                    raise ApiError(f"{path}: HTTP {resp.status}")
                data = await resp.json(content_type=None) or {}
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as err:
            raise ApiError(f"{path}: {err}") from err
        if data.get("IsError"):
            raise ApiError(f"{path}: Via Verde reported an error")
        return data

    async def fetch_summary(self, now: datetime | None = None) -> dict[str, Any]:
        """This month's movements and the latest statement."""
        now = now or datetime.now(LISBON)
        start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        movements = await self._movements(start, now)
        previous: list[dict[str, Any]] = []
        if not movements:  # 1st of the month: show last month's last movement instead of unknown
            prev_start = (start - timedelta(days=1)).replace(day=1)
            previous = await self._movements(prev_start, start - timedelta(seconds=1))
        extracts = await self._post("GetExtracts", _extracts_query(now.date(), 12))
        summary = parse_summary(movements, extracts.get("Extracts") or [], start.date(), previous)
        summary["balance"] = await self.fetch_balance()
        return summary

    async def fetch_balance(self) -> float | None:
        """Partner credit balance, at most every 6 h. Unknown (None) if the page is unreadable."""
        now = time.monotonic()
        if self._balance_at is not None and now - self._balance_at < BALANCE_EVERY:
            return self._balance
        self._balance_at = now  # also after a failure, so a broken page is not hit every refresh
        try:
            if not self._logged_in:
                await self.login()
            async with self._session.get(BALANCE_URL, timeout=TIMEOUT) as resp:
                self._balance = parse_balance(await resp.text()) if resp.status == 200 else None
        except (ApiError, aiohttp.ClientError, asyncio.TimeoutError, ValueError):
            self._balance = None
        return self._balance

    async def fetch_daily(self, start: date, now: datetime | None = None) -> dict[date, float]:
        """Spend per day from `start` (00:00) until now, for the long-term statistics."""
        now = now or datetime.now(LISBON)
        first = datetime(start.year, start.month, start.day)
        return daily_totals(await self._movements(first, now))

    async def _movements(self, start: datetime, end: datetime) -> list[dict[str, Any]]:
        movements: list[dict[str, Any]] = []
        while True:
            page = await self._post("GetTransactions", {
                "contractList": [], "serviceTypeList": [], "paymentMethodList": [],
                "paymentStatusList": [], "identifiers": [], "licensePlateList": [],
                "maxRows": 100, "currentRow": len(movements) + 1,
                "fromDate": start.strftime("%Y-%m-%dT%H:%M:%S"),
                "toDate": end.strftime("%Y-%m-%dT%H:%M:%S"),
            })
            rows = page.get("Transactions") or []
            movements += rows
            if not rows or len(movements) >= (page.get("TotalRows") or 0):
                return movements


def _extracts_query(today: date, months: int) -> dict[str, Any]:
    """Statements from `months` months back up to the end of this month."""
    first = today.replace(day=1)
    back = first.month - months
    start = date(first.year + (back - 1) // 12, (back - 1) % 12 + 1, 1)
    end = date(first.year + first.month // 12, first.month % 12 + 1, 1)  # as the page asks
    return {"pageSize": 24, "currentRow": 1, "contractList": [],
            "fromDate": f"{start.isoformat()}T00:00:00", "toDate": f"{end.isoformat()}T00:00:00"}


def parse_amount(text: Any) -> float | None:
    """'3,75 €' / '1.234,50 €' / '-0,75 €' -> float."""
    if text is None:
        return None
    if isinstance(text, (int, float)):
        return float(text)
    cleaned = str(text).replace("€", "").replace("\xa0", "").strip().replace(".", "").replace(",", ".")
    try:
        return float(cleaned)
    except ValueError:
        return None


def parse_dates(text: Any) -> tuple[datetime | None, datetime | None]:
    """'2026-12-16 15:51:50 > 2026-12-16 16:19:07' -> (entry, exit), Lisbon time."""
    parts = [p.strip() for p in str(text or "").split(">") if p.strip()]
    times = []
    for part in parts:
        try:
            times.append(datetime.strptime(part, "%Y-%m-%d %H:%M:%S").replace(tzinfo=LISBON))
        except ValueError:
            times.append(None)
    if not times:
        return None, None
    return times[0], times[-1]


def _sorted_rows(movements: list[dict[str, Any]]) -> list[tuple[Any, dict[str, Any], Any]]:
    rows = []
    for m in movements:
        started, ended = parse_dates(m.get("TransactionDates"))
        rows.append((ended or started, m, started))
    rows.sort(key=lambda r: r[0] or datetime.min.replace(tzinfo=LISBON))
    return rows


def parse_balance(page: str) -> float | None:
    """'... Saldo atual: 0,00 € ...' (HTML or text) -> 0.0; None if not found."""
    text = re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", " ", page or "")))
    found = BALANCE_RE.search(text)
    return parse_amount(re.sub(r"\s", "", found.group(1))) if found else None


def slug(text: str) -> str:
    """'Combustível' -> 'combustivel', 'AA-00-AA' -> 'aa_00_aa' (for unique ids)."""
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", plain.lower()).strip("_") or "unknown"


def movement_key(m: dict[str, Any]) -> str:
    """Stable id of a movement. Only fields that do not change while a trip is pending:
    entry/exit points (Description), entry time, service and plate; not amount or status."""
    started = str(m.get("TransactionDates") or "").split(">")[0].strip()
    return "|".join([started] + [str(m.get(f) or "").strip() for f in (
        "Description", "ServiceDescription", "LicencePlateMobilityAccount")])


def daily_totals(movements: list[dict[str, Any]]) -> dict[date, float]:
    """Spend per Lisbon day (the movement's end time, else its start)."""
    daily: dict[date, float] = {}
    for when, m, _ in _sorted_rows([m for m in movements if isinstance(m, dict)]):
        amount = parse_amount(m.get("NetValueWithCoin"))
        if when is not None and amount is not None:
            daily[when.date()] = round(daily.get(when.date(), 0.0) + amount, 2)
    return daily


def _int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def parse_summary(movements: list[dict[str, Any]], extracts: list[dict[str, Any]],
                  month: date, previous: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """`previous` (last month's movements) only feeds the "last movement" fields, and only
    when this month has none."""
    movements = [m for m in movements if isinstance(m, dict)]
    extracts = [e for e in extracts if isinstance(e, dict)]
    rows = _sorted_rows(movements)
    amounts = [parse_amount(m.get("NetValueWithCoin")) for _, m, _ in rows]
    unpaid = [(a, m) for a, (_, m, _) in zip(amounts, rows) if m.get("PaymentStatusId") != 1]

    by_service: dict[str, dict[str, Any]] = {}
    by_plate: dict[str, dict[str, Any]] = {}
    for a, (when, m, _) in zip(amounts, rows):  # oldest first, so the last write is the latest
        service = str(m.get("ServiceDescription") or "").strip() or "Outros"
        entry = by_service.setdefault(service, {"total": 0.0, "count": 0})
        entry["total"] = round(entry["total"] + (a or 0.0), 2)
        entry["count"] += 1
        plate = str(m.get("LicencePlateMobilityAccount") or "").strip()
        if plate:
            entry = by_plate.setdefault(plate, {"total": 0.0, "count": 0})
            entry["total"] = round(entry["total"] + (a or 0.0), 2)
            entry["count"] += 1
            entry["last"] = {"description": m.get("Description"), "amount": a,
                             "date": when.isoformat() if when else None}

    last_rows = rows or _sorted_rows([m for m in (previous or []) if isinstance(m, dict)])
    last = last_rows[-1] if last_rows else None
    last_amount = parse_amount(last[1].get("NetValueWithCoin")) if last else None
    statement = max(extracts, key=lambda e: (_int(e.get("Year")) or 0, _int(e.get("Month")) or 0),
                    default=None)
    year, mon = (_int(statement.get("Year")), _int(statement.get("Month"))) if statement else (None, None)
    return {
        "month": month,
        "month_total": round(sum(a for a in amounts if a is not None), 2),
        "month_count": len(rows),
        "month_unpaid": round(sum(a for a, _ in unpaid if a is not None), 2),
        "month_unpaid_count": len(unpaid),
        "by_service": by_service,
        "by_plate": by_plate,
        "balance": None,
        "movements": [{
            "key": movement_key(r[1]),
            "amount": a,
            "date": r[0].isoformat() if r[0] else None,
            "description": r[1].get("Description"),
            "service": r[1].get("ServiceDescription"),
            "plate": r[1].get("LicencePlateMobilityAccount"),
        } for a, r in zip(amounts, rows)],
        "last_amount": last_amount,
        "last": {
            "description": last[1].get("Description"),
            "service": last[1].get("ServiceDescription"),
            "plate": last[1].get("LicencePlateMobilityAccount"),
            "status": last[1].get("PaymentStatusDescription"),
            "payment_method": last[1].get("PaymentMethod"),
            "started": last[2],
            "ended": last[0],
        } if last else {},
        "statement_amount": parse_amount(statement.get("Amount")) if statement else None,
        "statement": {
            "month": f"{year}-{mon:02d}" if year is not None and mon is not None else None,
            "from": str(statement.get("FromDate") or "")[:10] or None,
            "to": str(statement.get("ToDate") or "")[:10] or None,
            "issued": str(statement.get("ExtractDate") or "")[:10] or None,
            "document": statement.get("DocumentNumber"),
            "contract": statement.get("ContractNumber"),
        } if statement else {},
    }
