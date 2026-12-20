"""Home Glance: serves a small JSON snapshot of chosen entities for Home Screen widgets.

Nothing is configured in YAML. Cards are added in the integration's options, and the
feed can be paused with its switch or stopped by disabling the integration.
"""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv

from .const import DATA_VIEW_REGISTERED, DOMAIN
from .view import HomeGlanceView

PLATFORMS: list[Platform] = [Platform.SWITCH]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


@dataclass
class HomeGlanceData:
    """Runtime state of the feed."""

    paused: bool = False


type HomeGlanceConfigEntry = ConfigEntry[HomeGlanceData]


async def async_setup_entry(hass: HomeAssistant, entry: HomeGlanceConfigEntry) -> bool:
    """Set up Home Glance from a config entry."""
    entry.runtime_data = HomeGlanceData()

    # A view cannot be removed once registered, so it is registered once and
    # answers 404 whenever no Home Glance entry is loaded.
    if not hass.data.get(DATA_VIEW_REGISTERED):
        hass.http.register_view(HomeGlanceView())
        hass.data[DATA_VIEW_REGISTERED] = True

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: HomeGlanceConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
