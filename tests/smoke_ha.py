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
            flow = await hass.config_entries.flow.async_init('health_sync', context={'source': 'user'}, data={'name': 'Synthetic profile', 'external_url': 'https://ha.example.invalid'})
            assert flow['type'] == 'create_entry'
            await hass.async_block_till_done()
            entry = hass.config_entries.async_entries('health_sync')[0]
            assert entry.state.value == 'loaded'
            key = entry.data['webhook_id'] + '-ack'
            handler = hass.data['webhook'][key]['handler']
            payload = {'source': 'apple_health', 'sync_id': str(uuid.uuid4()), 'batch_id': str(uuid.uuid4()), 'batch_index': 1, 'batch_total': 1, 'final_batch': True, 'steps': [{'date': '2026-01-01', 'steps': 120}]}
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
            assert json.loads(response.body)['records'][0]['value'] == 120
            assert await hass.config_entries.async_unload(entry.entry_id)
            assert key not in hass.data['webhook']
            assert await hass.config_entries.async_setup(entry.entry_id)
            assert hass.data['health_sync'][entry.entry_id]['latest']['steps']['value'] == 120
            print('PASS: real HA bootstrap, config flow, load/unload, durable ACK, duplicate replay, admin-only history, reload persistence')
        finally:
            await hass.async_stop(force=True)


if __name__ == '__main__': asyncio.run(main())
