"""One independent private profile per config entry."""
import secrets
from urllib.parse import urlsplit
import voluptuous as vol
from homeassistant import config_entries
from .const import DOMAIN


def valid_url(value):
    try:
        url = urlsplit(value)
        port = url.port
        return bool(url.scheme == "https" and url.hostname and not url.username and not url.password and not url.query and not url.fragment and url.path in ("", "/") and (port is None or 1 <= port <= 65535))
    except ValueError:
        return False


async def people(hass):
    users = {u.id for u in await hass.auth.async_get_users()
             if u.is_active and not u.system_generated}
    return {s.entity_id: s.attributes["user_id"] for s in hass.states.async_all("person")
            if s.attributes.get("user_id") in users}


class HealthSyncConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        errors = {}
        linked = await people(self.hass)
        origin = self.hass.config.external_url or ""
        defaults = {"default": origin.rstrip("/")} if valid_url(origin) else {}
        labels = {key: f"{self.hass.states.get(key).name} ({key})" for key in sorted(linked)}
        if user_input is not None:
            if not valid_url(user_input["external_url"]):
                errors["external_url"] = "invalid_url"
            elif "person" in user_input and user_input["person"] not in linked:
                errors["person"] = "invalid_person"
            else:
                return self.async_create_entry(title=user_input["name"], data={
                    "name": user_input["name"], "person": user_input.get("person"),
                    "owner_id": linked.get(user_input.get("person")), "external_url": user_input["external_url"].rstrip("/"),
                    "webhook_id": secrets.token_urlsafe(32),
                })
        return self.async_show_form(step_id="user", data_schema=vol.Schema({
            vol.Required("name", default="Health Sync"): str,
            vol.Required("external_url", **defaults): str,
            **({vol.Optional("person"): vol.In(labels)} if linked else {}),
        }), errors=errors)
