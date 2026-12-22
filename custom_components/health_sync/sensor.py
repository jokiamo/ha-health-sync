"""Optional sensors; disabled by default to avoid exposing medical data in states."""
from homeassistant.components.sensor import SensorEntity
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from .const import DOMAIN, UPDATE
from .storage import METRICS


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities(HealthMetric(entry, metric, unit) for metric, unit in METRICS.items())


class HealthMetric(SensorEntity):
    _attr_should_poll = False
    _attr_has_entity_name = True
    _attr_entity_registry_enabled_default = False

    def __init__(self, entry, metric, unit):
        self.entry_id = entry.entry_id
        self.metric = metric
        self._attr_unique_id = entry.entry_id + "_" + metric
        self._attr_name = metric.replace("_", " ").capitalize()
        self._attr_native_unit_of_measurement = unit
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry.entry_id)}, name=entry.title, manufacturer="Jokiamo", model="Health Sync")

    async def async_added_to_hass(self):
        self.async_on_remove(async_dispatcher_connect(self.hass, UPDATE + self.entry_id, self.async_write_ha_state))

    @property
    def native_value(self):
        return self.hass.data[DOMAIN][self.entry_id]["latest"].get(self.metric, {}).get("value")

    @property
    def extra_state_attributes(self):
        return {"measurement_date": self.hass.data[DOMAIN][self.entry_id]["latest"].get(self.metric, {}).get("date")}
