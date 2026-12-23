"""Small async client for the Via Verde customer area (www.viaverde.pt).

No Home Assistant imports, so it can be tested on its own. The calls are the ones the
"Extratos e Movimentos" page makes (read from its scripts, 2026-12): a form-post login
that sets a session cookie, then two JSON endpoints.
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime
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
        movements: list[dict[str, Any]] = []
        while True:
            page = await self._post("GetTransactions", {
                "contractList": [], "serviceTypeList": [], "paymentMethodList": [],
                "paymentStatusList": [], "identifiers": [], "licensePlateList": [],
                "maxRows": 100, "currentRow": len(movements) + 1,
                "fromDate": start.strftime("%Y-%m-%dT%H:%M:%S"),
                "toDate": now.strftime("%Y-%m-%dT%H:%M:%S"),
            })
            rows = page.get("Transactions") or []
            movements += rows
            if not rows or len(movements) >= (page.get("TotalRows") or 0):
                break
        extracts = await self._post("GetExtracts", _extracts_query(now.date(), 12))
        return parse_summary(movements, extracts.get("Extracts") or [], start.date())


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


def parse_summary(movements: list[dict[str, Any]], extracts: list[dict[str, Any]],
                  month: date) -> dict[str, Any]:
    rows = []
    for m in movements:
        started, ended = parse_dates(m.get("TransactionDates"))
        rows.append((ended or started, m, started))
    rows.sort(key=lambda r: r[0] or datetime.min.replace(tzinfo=LISBON))
    amounts = [parse_amount(m.get("NetValueWithCoin")) for _, m, _ in rows]

    last = rows[-1] if rows else None
    statement = max(extracts, key=lambda e: (e.get("Year") or 0, e.get("Month") or 0), default=None)
    return {
        "month": month,
        "month_total": round(sum(a for a in amounts if a is not None), 2),
        "month_count": len(rows),
        "month_unpaid": round(sum(
            a for a, (_, m, _) in zip(amounts, rows) if a is not None and m.get("PaymentStatusId") != 1
        ), 2),
        "last_amount": amounts[-1] if rows else None,
        "last": {
            "description": last[1].get("Description"),
            "service": last[1].get("ServiceDescription"),
            "plate": last[1].get("LicencePlateMobilityAccount"),
            "status": last[1].get("PaymentStatusDescription"),
            "payment_method": last[1].get("PaymentMethod"),
            "started": last[2],
            "ended": last[0],
        } if last else {},
        "statement_amount": statement.get("Amount") if statement else None,
        "statement": {
            "month": f"{statement.get('Year')}-{statement.get('Month'):02d}",
            "from": (statement.get("FromDate") or "")[:10] or None,
            "to": (statement.get("ToDate") or "")[:10] or None,
            "issued": (statement.get("ExtractDate") or "")[:10] or None,
            "document": statement.get("DocumentNumber"),
            "contract": statement.get("ContractNumber"),
        } if statement else {},
    }
