"""Home Glance: serves a small JSON snapshot of chosen entities for Home Screen widgets.

Nothing is configured in YAML. Cards are added in the integration's options, and the
feed can be paused with its switch or stopped by disabling the integration.
"""

from __future__ import annotations

import asyncio
from collections import deque
from dataclasses import dataclass, field
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.loader import async_get_integration

from homeassistant.util import dt as dt_util

from .const import DATA_STARTED, DATA_VIEW_REGISTERED, DATA_WS_REGISTERED, DOMAIN
from .lights import HomeGlanceLightsView
from .pictures import HomeGlancePictureView
from .panel import async_register_panel, async_remove_panel
from .view import HomeGlanceView
from .websocket import async_register as async_register_ws

PLATFORMS: list[Platform] = [Platform.SWITCH]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


@dataclass
class HomeGlanceData:
    """Runtime state of the feed."""

    paused: bool = False
    lights_on: bool = False  # the light buttons stay off until their switch is turned on
    refused: deque[dict[str, Any]] = field(default_factory=lambda: deque(maxlen=10))
    slow: dict[tuple, tuple[float, Any]] = field(default_factory=dict)  # recorder reads kept briefly: key -> (read at, answer)
    slow_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    failing: set[str] = field(default_factory=set)  # parts of the feed that failed last time, so each is logged once


type HomeGlanceConfigEntry = ConfigEntry[HomeGlanceData]


async def async_setup_entry(hass: HomeAssistant, entry: HomeGlanceConfigEntry) -> bool:
    """Set up Home Glance from a config entry."""
    entry.runtime_data = HomeGlanceData()
    # First load in this run is ~Home Assistant start: states restored then carry that last_changed.
    hass.data.setdefault(DATA_STARTED, dt_util.utcnow())

    # A view cannot be removed once registered, so it is registered once and
    # answers 404 whenever no Home Glance entry is loaded.
    if not hass.data.get(DATA_VIEW_REGISTERED):
        hass.http.register_view(HomeGlanceView())
        hass.http.register_view(HomeGlanceLightsView())
        hass.http.register_view(HomeGlancePictureView())
        hass.data[DATA_VIEW_REGISTERED] = True
    if not hass.data.get(DATA_WS_REGISTERED):
        async_register_ws(hass)
        hass.data[DATA_WS_REGISTERED] = True

    integration = await async_get_integration(hass, DOMAIN)
    await async_register_panel(hass, str(integration.version or "0"))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: HomeGlanceConfigEntry) -> bool:
    """Unload a config entry."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        async_remove_panel(hass)
    return unloaded
