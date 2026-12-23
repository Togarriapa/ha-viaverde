"""Set up Via Verde with the customer-area email and password."""

from __future__ import annotations

from typing import Any

import aiohttp
import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME

from .api import ApiError, AuthError, ViaVerdeClient
from .const import DOMAIN

SCHEMA = vol.Schema({vol.Required(CONF_USERNAME): str, vol.Required(CONF_PASSWORD): str})


class ViaVerdeConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            user_input[CONF_USERNAME] = user_input[CONF_USERNAME].strip().lower()
            await self.async_set_unique_id(user_input[CONF_USERNAME])
            self._abort_if_unique_id_configured()
            # A throwaway session with its own cookie jar, just to test the login.
            async with aiohttp.ClientSession() as session:
                client = ViaVerdeClient(
                    session, user_input[CONF_USERNAME], user_input[CONF_PASSWORD]
                )
                try:
                    await client.login()
                except AuthError:
                    errors["base"] = "invalid_auth"
                except ApiError:
                    errors["base"] = "cannot_connect"
            if not errors:
                return self.async_create_entry(title="Via Verde", data=user_input)
        return self.async_show_form(step_id="user", data_schema=SCHEMA, errors=errors)
