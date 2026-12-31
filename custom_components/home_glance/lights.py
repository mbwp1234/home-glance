"""POST /api/home_glance/lights: switch one of the listed light groups. Off until its switch is turned on.

There is no login, so blocks.light_refusal() decides: one listed device, through the reverse proxy on this machine.
"""

from __future__ import annotations

import asyncio
from http import HTTPStatus
import logging

from aiohttp import web

from homeassistant.components.http import HomeAssistantView
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers.network import is_cloud_connection
from homeassistant.util import dt as dt_util

from . import blocks
from .const import CONF_BLOCKS, DOMAIN, LIGHTS_URL
from .view import KEY_HASS, _getter

_LOGGER = logging.getLogger(__name__)
MAX_BODY = 200


class HomeGlanceLightsView(HomeAssistantView):
    """Switch a listed light group, then answer with what the lights really are."""

    url = LIGHTS_URL
    name = "api:home_glance:lights"
    requires_auth = False

    async def post(self, request: web.Request) -> web.Response:
        hass: HomeAssistant = request.app[KEY_HASS]
        entry = next((e for e in hass.config_entries.async_entries(DOMAIN) if e.state is ConfigEntryState.LOADED), None)
        if entry is None:
            return self.json_message("Not available", HTTPStatus.FORBIDDEN)
        data = entry.runtime_data
        cfg = (entry.options.get(CONF_BLOCKS) or {}).get("lights")
        peername = request.transport.get_extra_info("peername") if request.transport else None
        peer = peername[0] if peername else None
        why = blocks.light_refusal(cfg, data.lights_on and not data.paused, peer, request.headers, is_cloud_connection(hass))
        if why:
            data.refused.append({"at": dt_util.utcnow().isoformat(), "what": "lights", "why": why, "peer": peer,
                                 "device": request.headers.get("X-Forwarded-For", "")[:60]})
            _LOGGER.info("Light request refused: %s", why)
            return self.json_message("Not allowed", HTTPStatus.FORBIDDEN)
        if (request.content_length or 0) > MAX_BODY:
            return self.json_message("Too long", HTTPStatus.BAD_REQUEST)
        try:
            body = await request.json()
        except (ValueError, UnicodeDecodeError):
            body = None
        today = dt_util.now().date()
        order = blocks.light_order(cfg, body, today)
        if order is None:
            return self.json_message("Unknown group", HTTPStatus.BAD_REQUEST)
        entities, on = order
        ok = True
        try:
            async with asyncio.timeout(8):
                await hass.services.async_call("light", "turn_on" if on else "turn_off", {"entity_id": entities}, blocking=True)
        except Exception:  # noqa: BLE001 - whatever failed, the answer below is the real state
            _LOGGER.exception("Light group did not switch")
            ok = False
        want = "on" if on else "off"
        for _ in range(10):  # a group reports a moment after its members do
            if all((s := hass.states.get(e)) is not None and s.state == want for e in entities):
                break
            await asyncio.sleep(0.2)
        else:
            ok = False
        if hass.services.has_service("logbook", "log"):
            await hass.services.async_call("logbook", "log", {
                "name": "Home Glance widget", "message": f"turned {body['group']} {want}" + ("" if ok else " (not confirmed)"),
                "entity_id": entities[0], "domain": "light"})
        response = self.json({"ok": ok, "lights": blocks.lights(_getter(hass), cfg, today, True)})
        response.headers["Cache-Control"] = "no-store"
        return response
