# Via Verde for Home Assistant

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/Togarriapa/ha-viaverde/main/custom_components/viaverde/brand/dark_logo.png">
  <img src="https://raw.githubusercontent.com/Togarriapa/ha-viaverde/main/custom_components/viaverde/brand/logo.png" alt="Via Verde logo" height="96">
</picture>

[![Add to my Home Assistant](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=Togarriapa&repository=ha-viaverde&category=integration)

[![Buy Me a Coffee](https://img.shields.io/badge/Buy%20me%20a%20coffee-togarriapa-FFDD00?logo=buymeacoffee&logoColor=black)](https://buymeacoffee.com/togarriapa)

Unofficial custom integration that reads your [Via Verde](https://www.viaverde.pt) (Portugal) customer area and shows it as sensors:

| Sensor | What it shows |
|---|---|
| Spent this month | Total in € of this month's movements (tolls, parking, fuel…), with the count and the amount not paid yet as attributes |
| Last movement | Amount in € of the newest movement; description (e.g. `Loures >> Ramalhal`), service, plate, payment status and times as attributes |
| Last movement time | When the newest movement ended |
| Latest statement | Amount in € of the newest monthly statement, with its month, period, issue date and document number |
| Via Verde balance | Partner credit balance ("Saldo atual") read from the *Saldo Via Verde* page; unknown if the page or its format changes. Fetched at most every 6 hours |
| Spent on *service* | One sensor per service type seen this month (Autoestradas, Estacionamento, Combustível, Carregamentos...), in €, with the movement count. Created automatically when a new type appears |
| Spent with *plate* | One sensor per licence plate seen this month, in €, with the count and the last movement's description, date and amount. Created automatically |

It also adds:

- **Unpaid movements** (binary sensor): on when this month has movements whose payment status is not "paid" (`PaymentStatusId` other than 1). Attributes: `unpaid_amount`, `unpaid_count`.
- **Movement** (event, type `new_movement`): fires once for each new movement, with `amount`, `date`, `description`, `service` and `plate` (when present). The movements already announced are stored, so a restart does not repeat them, and movements made while Home Assistant was down are announced when it comes back. Nothing fires the very first time. A movement is identified by its entry time, entry/exit points, service and plate, so it is not announced again when its amount or status changes.
- **Long-term statistic** `viaverde:spend_<entry id>` (EUR, running sum): daily spend, for the Energy-style statistics graphs. The first run backfills the last 12 months, later runs add the complete days since the last stored point. The current day is added once it ends.

When this month has no movements yet (e.g. the 1st), the "last movement" sensors show last month's last movement.

It refreshes every 2 hours.

## Install

**HACS:** click **Add to my Home Assistant** above (or add `https://github.com/Togarriapa/ha-viaverde` as a custom repository, type *Integration*), install **Via Verde**, restart Home Assistant.

**By hand:** copy `custom_components/viaverde` into your Home Assistant `config/custom_components/` folder and restart.

Then: *Settings → Devices & services → Add integration → Via Verde*, and log in with the same email and password as viaverde.pt.

## How it works and its limits

- It logs in like the website (`/DesktopModules/UserLogin/Api.ashx`, no reCAPTCHA) and reads the JSON behind the *Extratos e Movimentos* page (`GetTransactions`, `GetExtracts`). It is not an official API and can change without notice.
- The page's module ids are fixed in the code (`ModuleId 4185`, `TabId 204`). If Via Verde rebuilds that page, updates fail until they are updated.
- Accounts that must accept new terms or change their password first (the website shows a screen for it) fail to set up; log in on the website once, then retry.
- A changed password triggers Home Assistant's re-authentication prompt (enter the new password; the email stays).
- Reconfigure (*Settings → Devices & services → Via Verde → Reconfigure*) changes the email or password. The entities keep their ids even if the email changes.
- Download diagnostics hides the email, password, plates, contract and document numbers.
- Your password is stored in Home Assistant's config entry, like any other integration login.

## Test

```
python -m pytest -q tests
```

Checks the parsing, grouping, statistics and date logic offline (needs `aiohttp` and `pytest`).

## Support

If this integration saves you time, you can [buy me a coffee](https://buymeacoffee.com/togarriapa). Thank you!

## License

MIT, see [LICENSE](LICENSE).
