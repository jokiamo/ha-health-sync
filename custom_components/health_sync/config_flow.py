"""One independent private profile per config entry."""
import secrets
from urllib.parse import urlsplit
import voluptuous as vol
from homeassistant import config_entries
from .const import DOMAIN


def valid_url(value):
    url = urlsplit(value)
    return url.scheme == "https" and url.hostname and not url.username and not url.password and not url.query and not url.fragment and url.path in ("", "/")


class HealthSyncConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            if not valid_url(user_input["external_url"]):
                errors["external_url"] = "invalid_url"
            else:
                return self.async_create_entry(title=user_input["name"], data={
                    **user_input, "external_url": user_input["external_url"].rstrip("/"),
                    "webhook_id": secrets.token_urlsafe(32),
                })
        return self.async_show_form(step_id="user", data_schema=vol.Schema({
            vol.Required("name", default="Health Sync"): str,
            vol.Required("external_url"): str,
        }), errors=errors)
