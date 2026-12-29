"""Isolated real Home Assistant bootstrap and synthetic ingestion. Never production."""
import asyncio
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import uuid

from homeassistant.bootstrap import async_from_config_dict
from homeassistant.core import HomeAssistant
from homeassistant.loader import async_setup
from aiohttp import web


class Body:
    def __init__(self, value): self.value = value
    async def iter_chunked(self, size):
        for offset in range(0, len(self.value), size):
            yield self.value[offset:offset+size]


async def main():
    with tempfile.TemporaryDirectory() as directory:
        Path(directory, 'custom_components').symlink_to(Path(__file__).parents[1] / 'custom_components')
        hass = HomeAssistant(directory)
        hass.config.skip_pip = True
        async_setup(hass)
        try:
            assert await async_from_config_dict({'http': {'server_host': '127.0.0.1', 'server_port': 18767}, 'health_sync': {}}, hass)
            await hass.auth.async_create_user("HA administrator")
            owner = await hass.auth.async_create_user("Owner")
            member = await hass.auth.async_create_user("Member")
            assert not owner.is_admin and not member.is_admin
            hass.states.async_set("person.owner", "home", {"user_id": owner.id})
            hass.states.async_set("person.member", "home", {"user_id": member.id})
            hass.config.external_url = 'https://ha.example.invalid'
            mgr = hass.config_entries.flow
            form = await mgr.async_init('health_sync', context={'source': 'user'})
            fields = form['data_schema']({'person': 'person.owner'})
            assert fields['external_url'] == hass.config.external_url
            assert 'person' not in form['data_schema']({})
            flow = await mgr.async_configure(form['flow_id'], {**fields, 'name': 'Synthetic profile'})
            assert flow['type'] == 'create_entry'
            await hass.async_block_till_done()
            entry = hass.config_entries.async_entries('health_sync')[0]
            assert entry.state.value == 'loaded'
            key = entry.data['webhook_id'] + '-ack'
            handler = hass.data['webhook'][key]['handler']
            payload = {'source': 'health_connect', 'sleep': [{'date':'2026-01-01','value':7}], 'sync_id': str(uuid.uuid4()), 'batch_id': str(uuid.uuid4()), 'batch_index': 1, 'batch_total': 1, 'final_batch': True, 'steps': [{'date': '2026-01-01', 'steps': 120}]}
            raw = json.dumps(payload).encode()
            request = SimpleNamespace(method='POST', content_length=len(raw), content=Body(raw))
            response = await handler(hass, key, request)
            assert response.status == 200 and json.loads(response.body)['committed']
            response = await handler(hass, key, request)
            assert json.loads(response.body)['duplicate']
            from custom_components.health_sync import ProfileView
            view = ProfileView(hass)
            try:
                await view.get({'hass_user': SimpleNamespace(is_admin=False)}, entry.entry_id, 'history')
                raise AssertionError('Non-admin access accepted')
            except web.HTTPForbidden:
                pass
            response = await view.get({'hass_user': SimpleNamespace(is_admin=True)}, entry.entry_id, 'history')
            assert len(json.loads(response.body)['records']) == 2
            from unittest.mock import AsyncMock
            class Grant(dict):
                pass
            grant = Grant(hass_user=owner)
            grant.json = AsyncMock(return_value={"user": member.id, "metrics": ["steps"]})
            assert (await view.get(grant, entry.entry_id, "pairing")).status == 200
            assert (await view.post(grant, entry.entry_id, "sharing")).status == 200
            await hass.async_block_till_done()
            guest = {"hass_user": member}
            # Person reassignment must not grant ownership to the new account.
            hass.states.async_set("person.owner", "home", {"user_id": member.id})
            assert (await view.get(grant, entry.entry_id, "export")).status == 200
            result = json.loads((await view.get(guest, entry.entry_id, "history")).body)
            assert result["shared"] and [r["metric"] for r in result["records"]] == ["steps"]
            for method, action in [(view.get,"qr"),(view.get,"export"),(view.get,"sharing"),(view.post,"revoke"),(view.post,"import_legacy"),(view.delete,"data")]:
                try:
                    await method(guest,entry.entry_id,action)
                    raise AssertionError(action)
                except web.HTTPForbidden:
                    pass
            grant.json.return_value["metrics"] = []
            await view.post(grant, entry.entry_id, "sharing")
            await hass.async_block_till_done()
            try:
                await view.get(guest,entry.entry_id,"history")
                raise AssertionError("Revocation failed")
            except web.HTTPForbidden:
                pass
            assert await hass.config_entries.async_unload(entry.entry_id)
            assert key not in hass.data['webhook']
            assert await hass.config_entries.async_setup(entry.entry_id)
            assert hass.data['health_sync'][entry.entry_id]['latest']['steps']['value'] == 120
            private = await hass.config_entries.flow.async_init('health_sync', context={'source': 'user'}, data={'name': 'Unassigned', 'external_url': 'https://ha.example.invalid'})
            await hass.async_block_till_done()
            other = private["result"]
            assert other.data["webhook_id"] != entry.data["webhook_id"]
            try:
                await view.get(grant, other.entry_id, 'history')
                raise AssertionError('Cross-profile read')
            except web.HTTPForbidden:
                pass
            assert not json.loads((await view.get({'hass_user': SimpleNamespace(is_admin=True)}, other.entry_id, 'history')).body)["records"]
            print('PASS: real HA bootstrap, config flow, load/unload, durable ACK, duplicate replay, owner access, filtered sharing and revocation, reload persistence')
        finally:
            await hass.async_stop(force=True)


if __name__ == '__main__': asyncio.run(main())
