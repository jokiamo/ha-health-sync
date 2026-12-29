"""Home Assistant integration for the Health Sync iOS client."""
import asyncio
import io
import json
import logging
from pathlib import Path
import secrets
from aiohttp import web
from homeassistant.components import frontend, panel_custom, webhook
from homeassistant.components.http import HomeAssistantView, StaticPathConfig
from homeassistant.core import callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.dispatcher import async_dispatcher_send
from .const import DOMAIN, UPDATE
from .storage import METRICS, Store
from .config_flow import people

_LOGGER = logging.getLogger(__name__)
PLATFORMS = ["sensor"]
MAX_BYTES = 75000


async def async_setup(hass, config):
    hass.data.setdefault(DOMAIN, {})
    hass.http.register_view(ProfileView(hass))
    hass.http.register_view(ProfilesView(hass))
    await hass.http.async_register_static_paths([StaticPathConfig(
        "/health_sync/health-sync-card.js", str(Path(__file__).with_name("health-sync-card.js")), False)])
    return True


def _track_profile_name(hass, entry):
    """Keep default names in sync even when person loads after the sensors."""
    person = entry.data.get("person")
    if not person or not entry.data.get("owner_id"):
        return

    @callback
    def update_name(event=None):
        if entry.title != entry.data.get("auto_title", "Health Sync"):
            return
        state = hass.states.get(person)
        if state is None:
            return
        title = "Health Sync"
        if state.attributes.get("user_id") == entry.data["owner_id"]:
            title += " – " + state.name
        if entry.title == title:
            return
        hass.config_entries.async_update_entry(
            entry, title=title, data={**entry.data, "auto_title": title}
        )
        registry = dr.async_get(hass)
        device = next((item for item in dr.async_entries_for_config_entry(registry, entry.entry_id) if (DOMAIN, entry.entry_id) in item.identifiers), None)
        if device:
            registry.async_update_device(device.id, name=title)

    entry.async_on_unload(async_track_state_change_event(hass, [person], update_name))
    update_name()


async def async_setup_entry(hass, entry):
    _track_profile_name(hass, entry)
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
                state.pop("rejection", None)
                # The durable commit has succeeded. Secondary effects must not change its ACK.
                try:
                    state["latest"] = await hass.async_add_executor_job(store.latest)
                    async_dispatcher_send(hass, UPDATE + entry.entry_id)
                    if complete:
                        hass.bus.async_fire("health_sync_completed", {"entry_id": entry.entry_id, "sync_id": payload["sync_id"]})
                except Exception:
                    _LOGGER.warning("Health Sync post-commit update failed")
            return web.json_response(result, headers=headers)
        except (ValueError, KeyError, TypeError, OverflowError, AttributeError) as exc:
            # Never log payload, exception text, URL or identifiers.
            reasons = {"Invalid measurement range": "range", "Invalid or duplicate date": "date",
                       "Invalid measurement": "number", "Invalid steps": "count",
                       "Batch ID conflict": "id_conflict", "Batch index conflict": "index_conflict",
                       "Unknown metric": "schema", "Empty batch": "empty"}
            reason = reasons.get(str(exc), "format")
            if state.get("rejection") != reason:
                _LOGGER.warning("Health Sync batch rejected (%s)", reason)
                state["rejection"] = reason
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
    await ensure_panel(hass)
    entry.async_on_unload(entry.add_update_listener(_reload))
    return True


async def _reload(hass, entry):
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass, entry):
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    webhook.async_unregister(hass, entry.data["webhook_id"] + "-ack")
    hass.data[DOMAIN].pop(entry.entry_id, None)
    if not hass.data[DOMAIN]:
        path = hass.data.pop(PANEL_KEY, None)
        if path and hass.data.get(frontend.DATA_PANELS, {}).get(path[0]) is path[1]:
            frontend.async_remove_panel(hass, path[0])
    return True


PANEL_KEY = "health_sync_sidebar"


async def ensure_panel(hass):
    if PANEL_KEY in hass.data:
        return
    panels = hass.data.get(frontend.DATA_PANELS, {})
    for path in ("health-sync", "health-sync-family"):
        if path in panels:
            continue
        try:
            await panel_custom.async_register_panel(
                hass, path, "health-sync-panel", sidebar_title="Health Sync",
                sidebar_icon="mdi:heart-pulse", module_url="/health_sync/health-sync-card.js?v=020b6",
                embed_iframe=False, require_admin=False)
            hass.data[PANEL_KEY] = (path, hass.data[frontend.DATA_PANELS][path])
        except Exception:
            _LOGGER.exception("Health Sync sidebar unavailable")
        return
    _LOGGER.warning("Health Sync sidebar paths already in use")


class ProfilesView(HomeAssistantView):
    url = "/api/health_sync/profiles"
    name = "api:health_sync:profiles"
    requires_auth = True

    def __init__(self, hass):
        self.hass = hass

    async def get(self, request):
        user = request["hass_user"]
        rows = []
        for entry in self.hass.config_entries.async_entries(DOMAIN):
            if entry.entry_id not in self.hass.data[DOMAIN]:
                continue
            owner = user.id == entry.data.get("owner_id")
            if user.is_admin or owner or entry.data.get("shares", {}).get(user.id):
                title = entry.title
                if title == entry.data.get("auto_title"):
                    title = title.removeprefix("Health Sync – ")
                rows.append({"entry_id": entry.entry_id, "title": title,
                             "shared": not (owner or user.is_admin)})
        return web.json_response(rows, headers={"Cache-Control": "no-store, private"})


class ProfileView(HomeAssistantView):
    """Profile access controlled by authenticated account. Tokens and medical history never appear in diagnostics."""
    url = "/api/health_sync/{entry_id}/{action}"
    name = "api:health_sync:profile"
    requires_auth = True

    def __init__(self, hass):
        self.hass = hass

    def profile(self, request, entry_id, action):
        user = request["hass_user"]
        entry = self.hass.config_entries.async_get_entry(entry_id)
        if entry is None or entry.domain != DOMAIN or entry_id not in self.hass.data[DOMAIN]:
            raise web.HTTPNotFound()
        uid = getattr(user, "id", None)
        owner = uid and uid == entry.data.get("owner_id")
        if not user.is_admin and not (owner and action in ("history", "qr", "pairing", "export", "sharing")):
            if action != "history" or not uid or not entry.data.get("shares", {}).get(uid):
                raise web.HTTPForbidden()
        return entry, self.hass.data[DOMAIN][entry_id]

    async def get(self, request, entry_id, action):
        entry, state = self.profile(request, entry_id, action)
        headers = {"Cache-Control": "no-store, private", "X-Content-Type-Options": "nosniff"}
        user = request["hass_user"]
        uid = getattr(user, "id", None)
        owner = bool(uid and uid == entry.data.get("owner_id"))
        if action == "sharing" and owner:
            linked = await people(self.hass)
            return web.json_response({"people": {k: v for k, v in linked.items() if v != uid},
                                      "shares": entry.data.get("shares", {}), "metrics": list(METRICS)}, headers=headers)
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
                if not owner and not user.is_admin:
                    allowed = entry.data.get("shares", {}).get(uid, [])
                    rows = [dict(metric=k, **v) for k, v in state["latest"].items() if k in allowed]
                    return web.json_response({"records": rows, "shared": True, "units": METRICS}, headers=headers)
                rows = await self.hass.async_add_executor_job(state["store"].export)
            return web.json_response({"schema": 1, "records": rows, "owner": owner, "admin": user.is_admin, "units": METRICS}, headers=headers)
        raise web.HTTPNotFound()

    async def post(self, request, entry_id, action):
        entry, state = self.profile(request, entry_id, action)
        if action == "sharing":
            uid = request["hass_user"].id
            if not uid or uid != entry.data.get("owner_id"):
                raise web.HTTPForbidden()
            body = await request.json()
            if not isinstance(body, dict):
                raise web.HTTPBadRequest()
            target, metrics = body.get("user"), body.get("metrics")
            if not isinstance(target, str) or not target or target == uid or not isinstance(metrics, list) or not all(isinstance(m, str) and m in METRICS for m in metrics):
                raise web.HTTPBadRequest()
            if metrics and target not in (await people(self.hass)).values():
                raise web.HTTPBadRequest()
            shares = dict(entry.data.get("shares", {}))
            if metrics:
                shares[target] = sorted(set(metrics))
            else:
                shares.pop(target, None)
            self.hass.config_entries.async_update_entry(entry, data={**entry.data, "shares": shares})
            return web.json_response({"saved": True}, headers={"Cache-Control": "no-store"})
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
        entry, state = self.profile(request, entry_id, action)
        if not request["hass_user"].is_admin:
            raise web.HTTPForbidden()
        if action != "data" or request.headers.get("X-Health-Sync-Confirm") != entry_id:
            raise web.HTTPBadRequest()
        async with state["lock"]:
            await self.hass.async_add_executor_job(state["store"].delete_all)
            state["latest"] = {}
            async_dispatcher_send(self.hass, UPDATE + entry_id)
        return web.json_response({"deleted": True})
