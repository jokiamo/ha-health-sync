"""Home Assistant integration for the Health Sync iOS client."""
import asyncio
import io
import json
import logging
from pathlib import Path
import secrets
from aiohttp import web
from homeassistant.components import webhook
from homeassistant.components.http import HomeAssistantView, StaticPathConfig
from homeassistant.helpers.dispatcher import async_dispatcher_send
from .const import DOMAIN, UPDATE
from .storage import Store

_LOGGER = logging.getLogger(__name__)
PLATFORMS = ["sensor"]
MAX_BYTES = 75000


async def async_setup(hass, config):
    hass.data.setdefault(DOMAIN, {})
    hass.http.register_view(ProfileView(hass))
    await hass.http.async_register_static_paths([StaticPathConfig(
        "/health_sync/health-sync-card.js", str(Path(__file__).with_name("health-sync-card.js")), False)])
    return True


async def async_setup_entry(hass, entry):
    store = await hass.async_add_executor_job(Store, hass.config.path(".storage", DOMAIN, entry.entry_id + ".sqlite3"))
    state = {"store": store, "lock": asyncio.Lock(), "latest": await hass.async_add_executor_job(store.latest)}
    hass.data[DOMAIN][entry.entry_id] = state
    webhook_id = entry.data["webhook_id"] + "-ack"

    async def ingest(hass, webhook_id, request):
        headers = {"Cache-Control": "no-store"}
        if request.method == "GET":
            return web.json_response({"ready": True, "protocol": 1}, headers=headers)
        if request.content_length is not None and request.content_length > MAX_BYTES:
            return web.json_response({"committed": False}, status=413, headers=headers)
        raw = bytearray()
        try:
            async for chunk in request.content.iter_chunked(8192):
                raw.extend(chunk)
                if len(raw) > MAX_BYTES:
                    return web.json_response({"committed": False}, status=413, headers=headers)
            payload = json.loads(raw)
            async with state["lock"]:
                result, complete = await hass.async_add_executor_job(store.ingest, payload)
                # The durable commit has succeeded. Secondary effects must not change its ACK.
                try:
                    state["latest"] = await hass.async_add_executor_job(store.latest)
                    async_dispatcher_send(hass, UPDATE + entry.entry_id)
                    if complete:
                        hass.bus.async_fire("health_sync_completed", {"entry_id": entry.entry_id, "sync_id": payload["sync_id"]})
                except Exception:
                    _LOGGER.warning("Health Sync post-commit update failed")
            return web.json_response(result, headers=headers)
        except (ValueError, KeyError, TypeError, OverflowError):
            return web.json_response({"committed": False}, status=400, headers=headers)
        except Exception:
            _LOGGER.error("Health Sync storage unavailable; batch retained by client")
            return web.json_response({"committed": False}, status=503, headers=headers)

    webhook.async_register(hass, DOMAIN, entry.title, webhook_id, ingest,
                           local_only=False, allowed_methods=["GET", "POST"])
    try:
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    except Exception:
        webhook.async_unregister(hass, webhook_id)
        hass.data[DOMAIN].pop(entry.entry_id, None)
        raise
    entry.async_on_unload(entry.add_update_listener(_reload))
    return True


async def _reload(hass, entry):
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass, entry):
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    webhook.async_unregister(hass, entry.data["webhook_id"] + "-ack")
    hass.data[DOMAIN].pop(entry.entry_id, None)
    return True


class ProfileView(HomeAssistantView):
    """Administration only. Tokens and medical history never appear in diagnostics."""
    url = "/api/health_sync/{entry_id}/{action}"
    name = "api:health_sync:profile"
    requires_auth = True

    def __init__(self, hass):
        self.hass = hass

    def profile(self, request, entry_id):
        if not request["hass_user"].is_admin:
            raise web.HTTPForbidden()
        entry = self.hass.config_entries.async_get_entry(entry_id)
        if entry is None or entry.domain != DOMAIN or entry_id not in self.hass.data[DOMAIN]:
            raise web.HTTPNotFound()
        return entry, self.hass.data[DOMAIN][entry_id]

    async def get(self, request, entry_id, action):
        entry, state = self.profile(request, entry_id)
        headers = {"Cache-Control": "no-store, private", "X-Content-Type-Options": "nosniff"}
        if action == "pairing":
            endpoint = entry.data["external_url"] + "/api/webhook/" + entry.data["webhook_id"]
            return web.json_response({"endpoint": endpoint}, headers=headers)
        if action == "qr":
            endpoint = entry.data["external_url"] + "/api/webhook/" + entry.data["webhook_id"]
            def render():
                import qrcode
                buffer = io.BytesIO()
                qrcode.make(endpoint).save(buffer, format="PNG")
                return buffer.getvalue()
            png = await self.hass.async_add_executor_job(render)
            return web.Response(body=png, content_type="image/png", headers=headers)
        if action in ("history", "export"):
            async with state["lock"]:
                rows = await self.hass.async_add_executor_job(state["store"].export)
            return web.json_response({"schema": 1, "records": rows}, headers=headers)
        raise web.HTTPNotFound()

    async def post(self, request, entry_id, action):
        entry, state = self.profile(request, entry_id)
        if action == "revoke":
            # Unregister first, so the former token is invalid before the response.
            webhook.async_unregister(self.hass, entry.data["webhook_id"] + "-ack")
            self.hass.config_entries.async_update_entry(entry, data={**entry.data, "webhook_id": secrets.token_urlsafe(32)})
            return web.json_response({"revoked": True}, headers={"Cache-Control": "no-store"})
        if action == "import_legacy":
            # Fixed local source only, not a user-provided arbitrary file path.
            async with state["lock"]:
                try:
                    count = await self.hass.async_add_executor_job(state["store"].import_legacy, self.hass.config.path("apple_health.sqlite3"))
                    state["latest"] = await self.hass.async_add_executor_job(state["store"].latest)
                except Exception:
                    return web.json_response({"imported": False}, status=400)
                async_dispatcher_send(self.hass, UPDATE + entry_id)
            return web.json_response({"imported": True, "source_records": count})
        raise web.HTTPNotFound()

    async def delete(self, request, entry_id, action):
        entry, state = self.profile(request, entry_id)
        if action != "data" or request.headers.get("X-Health-Sync-Confirm") != entry_id:
            raise web.HTTPBadRequest()
        async with state["lock"]:
            await self.hass.async_add_executor_job(state["store"].delete_all)
            state["latest"] = {}
            async_dispatcher_send(self.hass, UPDATE + entry_id)
        return web.json_response({"deleted": True})
