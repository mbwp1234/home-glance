"""The switches: one pauses the feed, one allows the light buttons."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import HomeGlanceConfigEntry
from .const import DOMAIN


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HomeGlanceConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add the feed switch."""
    async_add_entities([HomeGlanceFeedSwitch(entry), HomeGlanceLightsSwitch(entry)])


class HomeGlanceFeedSwitch(SwitchEntity, RestoreEntity):
    """On: the feed answers. Off: it answers 503 with no data."""

    _attr_has_entity_name = True
    _attr_translation_key = "feed"
    _attr_icon = "mdi:widgets"

    def __init__(self, entry: HomeGlanceConfigEntry) -> None:
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_feed"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name="Home Glance",
            entry_type=DeviceEntryType.SERVICE,
        )

    async def async_added_to_hass(self) -> None:
        """Keep the last on/off state across restarts."""
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        self._entry.runtime_data.paused = last is not None and last.state == "off"

    @property
    def is_on(self) -> bool:
        return not self._entry.runtime_data.paused

    async def async_turn_on(self, **kwargs: Any) -> None:
        self._entry.runtime_data.paused = False
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        self._entry.runtime_data.paused = True
        self.async_write_ha_state()


class HomeGlanceLightsSwitch(SwitchEntity, RestoreEntity):
    """On: the listed devices may switch the listed light groups. Off, as it starts: nobody may."""

    _attr_has_entity_name = True
    _attr_translation_key = "lights"
    _attr_icon = "mdi:lightbulb-group"

    def __init__(self, entry: HomeGlanceConfigEntry) -> None:
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_lights"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry.entry_id)}, name="Home Glance", entry_type=DeviceEntryType.SERVICE)

    async def async_added_to_hass(self) -> None:
        """Keep the last state across restarts; with none, stay off."""
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        self._entry.runtime_data.lights_on = last is not None and last.state == "on"

    @property
    def is_on(self) -> bool:
        return self._entry.runtime_data.lights_on

    async def async_turn_on(self, **kwargs: Any) -> None:
        self._entry.runtime_data.lights_on = True
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        self._entry.runtime_data.lights_on = False
        self.async_write_ha_state()
