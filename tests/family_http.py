"""Loopback HTTP test using real Home Assistant access tokens and synthetic profiles."""
import asyncio
import logging
from pathlib import Path
import tempfile
from uuid import uuid4

from aiohttp import ClientSession
from homeassistant.bootstrap import async_from_config_dict
from homeassistant.core import HomeAssistant
from homeassistant.loader import async_setup

ROOT = "http://127.0.0.1:18768"


async def exercise(hass, session):
    headers = {}
    users = {}
    for name in ("admin", "alpha", "beta", "guest"):
        user = await hass.auth.async_create_user(name)
        assert user.is_admin == (name == "admin")
        users[name] = user.id
        refresh = await hass.auth.async_create_refresh_token(user, client_id=ROOT)
        token = hass.auth.async_create_access_token(refresh)
        headers[name] = {"Authorization": "Bearer " + token}
        hass.states.async_set("person." + name, "home", {"user_id": user.id})

    entries = {}
    for name in ("alpha", "beta"):
        flow = await hass.config_entries.flow.async_init("health_sync", context={"source": "user"},
            data={"person": "person." + name, "name": name, "external_url": "https://example.invalid"})
        entries[name] = flow["result"].entry_id
    await hass.async_block_till_done()

    async def api(user, profile, action, status=200, body=None):
        path = f"/api/health_sync/{entries[profile]}/{action}"
        async with session.request("GET" if body is None else "POST", ROOT + path,
                                   headers=headers.get(user, {}), json=body) as response:
            assert response.status == status, (user, profile, action, response.status)
            if status == 200:
                if action == "qr":
                    assert (await response.read()).startswith(b"\x89PNG")
                else:
                    return await response.json()

    async def ingest(name, source, total):
        pair = await api(name, name, "pairing")
        url = ROOT + pair["endpoint"].removeprefix("https://example.invalid") + "-ack"
        data = dict(source=source, sync_id=str(uuid4()), batch_id=str(uuid4()), batch_index=1,
                    batch_total=1, final_batch=True, steps=[dict(date="2026-03-20", steps=10),
                    dict(date="2026-03-21", steps=total)], distance=[dict(date="2026-03-21", value=2.1)])
        for duplicate in (False, True):
            async with session.post(url, json=data) as response:
                assert response.status == 200
                result = await response.json()
                assert result["committed"] and result["batch_id"] == data["batch_id"]
                assert result.get("duplicate", False) == duplicate

    async def profiles(user):
        async with session.get(ROOT + "/api/health_sync/profiles", headers=headers[user]) as r:
            assert r.status == 200 and "no-store" in r.headers["Cache-Control"]
            return await r.json()

    assert hass.data["health_sync_sidebar"][1].sidebar_title == "Health Sync"
    assert await profiles("guest") == []
    assert len(await profiles("admin")) == 2
    assert await profiles("beta") == [dict(entry_id=entries["beta"], title="beta", shared=False)]
    await api(None, "alpha", "history", 401)
    await api("alpha", "alpha", "qr")
    await asyncio.gather(ingest("alpha", "apple_health", 4100), ingest("beta", "health_connect", 7200))
    for name, other, total in (("alpha","beta",4100), ("beta","alpha",7200)):
        rows = (await api(name, name, "history"))["records"]
        assert len(rows) == 3 and {r["value"] for r in rows if r["metric"] == "steps"} == {10,total}
        await api(name, other, "history", 403)
        assert (await api("admin", name, "export"))["records"] == rows
    print("PASS concurrent profiles, genuine HTTP auth, QR, ACK and duplicates")
    grant = {"user": users["beta"], "metrics": ["steps"]}
    await api("alpha", "alpha", "sharing", body=grant)
    await hass.async_block_till_done()
    await hass.config_entries.async_reload(entries["alpha"])
    assert dict(entry_id=entries["alpha"], title="alpha", shared=True) in await profiles("beta")
    result = await api("beta", "alpha", "history")
    assert result["records"] == [dict(metric="steps", date="2026-03-21", value=4100)]
    await api("guest", "alpha", "history", 403)
    for action in ("qr", "pairing", "export", "sharing"):
        await api("beta", "alpha", action, 403)
    await api("beta", "alpha", "sharing", 403, grant)
    await api("alpha", "alpha", "sharing", body={**grant, "metrics":[]})
    await hass.async_block_till_done()
    await api("beta", "alpha", "history", 403)
    assert len(await profiles("beta")) == 1
    print("PASS latest-only sharing, reload, third-party denial, revocation")

    old = await api("alpha", "alpha", "pairing")
    other = await api("beta", "beta", "pairing")
    await api("beta", "alpha", "revoke", 403, {})
    await api("admin", "alpha", "revoke", body={})
    await hass.async_block_till_done()
    current = await api("alpha", "alpha", "pairing")
    assert current != old
    assert other == await api("beta", "beta", "pairing")
    previous_url = ROOT + old["endpoint"].removeprefix("https://example.invalid") + "-ack"
    stale = dict(source="apple_health", sync_id=str(uuid4()), batch_id=str(uuid4()),
                 batch_index=1, batch_total=1, final_batch=True,
                 steps=[dict(date="2026-03-21", steps=9999)])
    async with session.post(previous_url, json=stale) as response:
        assert b"committed" not in await response.read()
    rows = (await api("alpha", "alpha", "history"))["records"]
    assert {r["value"] for r in rows if r["metric"] == "steps"} == {10,4100}
    await ingest("alpha","apple_health",4200)
    assert any(r["value"] == 4200 for r in (await api("alpha","alpha","history"))["records"])
    assert any(r["value"] == 7200 for r in (await api("beta","beta","history"))["records"])
    from homeassistant.helpers import device_registry as dr, entity_registry as er
    entry = hass.config_entries.async_get_entry(entries["alpha"])
    registry = dr.async_get(hass)
    def sensors():
        return {r.entity_id for r in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)}
    original = sensors()
    assert len(original) == 21
    hass.config_entries.async_update_entry(entry, title="Health Sync")
    assert await hass.config_entries.async_reload(entry.entry_id)
    device = registry.async_get_device(identifiers={("health_sync", entry.entry_id)})
    assert device.name == entry.title == "Health Sync – alpha", (device.name, entry.title)
    registry.async_update_device(device.id, name_by_user="Custom")
    hass.states.async_set("person.alpha", "home", {"user_id": entry.data["owner_id"], "friendly_name": "Alex"})
    await hass.async_block_till_done()
    assert entry.title == registry.async_get(device.id).name == "Health Sync – Alex"
    assert registry.async_get(device.id).name_by_user == "Custom"
    assert (await profiles("alpha"))[0]["title"] == "Alex"
    assert sensors() == original
    assert await api("alpha", "alpha", "pairing") == current
    print("PASS automatic naming, device override, stable sensors and pairing")
    for entry_id in entries.values():
        assert await hass.config_entries.async_unload(entry_id)
    assert "health_sync_sidebar" not in hass.data
    print("PASS revoked QR cannot write, new QR works, second profile unaffected")


async def main():
    logging.getLogger("aiohttp.access").disabled = True
    with tempfile.TemporaryDirectory() as directory:
        Path(directory, "custom_components").symlink_to(Path(__file__).resolve().parents[1] / "custom_components")
        hass = HomeAssistant(directory)
        hass.config.skip_pip = True
        async_setup(hass)
        try:
            assert await async_from_config_dict({"http":{"server_host":"127.0.0.1","server_port":18768},
                                               "health_sync":{}}, hass)
            await hass.async_start()
            await hass.async_block_till_done()
            async with ClientSession() as session:
                await exercise(hass, session)
        finally:
            await hass.async_stop(force=True)


if __name__ == "__main__":
    asyncio.run(main())
