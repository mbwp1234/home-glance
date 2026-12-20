"""The JSON feed."""

from __future__ import annotations

from http import HTTPStatus
from typing import Any

from aiohttp import web

from homeassistant.components.http import HomeAssistantView
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .const import (
    CONF_ATTRIBUTE,
    CONF_CARDS,
    CONF_ENTITIES,
    CONF_ENTITY,
    CONF_KEY,
    CONF_KIND,
    CONF_LABEL,
    CONF_MATCH,
    DOMAIN,
    FEED_URL,
    KIND_COUNT,
)

try:  # Home Assistant 2024.3 and later
    from homeassistant.helpers.http import KEY_HASS
except ImportError:  # pragma: no cover
    KEY_HASS = "hass"

UNAVAILABLE = ("unavailable", "unknown")


def _number(raw: Any) -> Any:
    """Turn numeric text into a number; leave everything else as it is."""
    if isinstance(raw, bool) or raw is None:
        return raw
    if isinstance(raw, (int, float)):
        return raw
    try:
        value = float(str(raw))
    except ValueError:
        return raw
    return int(value) if value.is_integer() and "." not in str(raw) else value


def _card(hass: HomeAssistant, card: dict[str, Any]) -> dict[str, Any]:
    """One card's values. Entity IDs are never sent."""
    label = card.get(CONF_LABEL) or ""

    if card.get(CONF_KIND) == KIND_COUNT:
        entities = card.get(CONF_ENTITIES) or []
        match = str(card.get(CONF_MATCH) or "on")
        states = [hass.states.get(e) for e in entities]
        count = sum(1 for s in states if s is not None and s.state == match)
        return {"label": label, "value": count, "of": len(entities), "available": True}

    state = hass.states.get(card.get(CONF_ENTITY, ""))
    if state is None:
        return {"label": label, "value": None, "available": False}

    attribute = card.get(CONF_ATTRIBUTE)
    raw = state.attributes.get(attribute) if attribute else state.state
    return {
        "label": label or state.name,
        "value": _number(raw),
        "unit": None if attribute else state.attributes.get("unit_of_measurement"),
        "available": state.state not in UNAVAILABLE,
        "changed": state.last_changed.isoformat(),
    }


class HomeGlanceView(HomeAssistantView):
    """GET the snapshot. No login: share it only on networks you trust."""

    url = FEED_URL
    name = "api:home_glance:feed"
    requires_auth = False

    async def get(self, request: web.Request) -> web.Response:
        """Answer with the current snapshot."""
        hass: HomeAssistant = request.app[KEY_HASS]
        entries = [
            e for e in hass.config_entries.async_entries(DOMAIN)
            if e.state is ConfigEntryState.LOADED
        ]
        if not entries:
            return self._no_store(self.json_message("Home Glance is not running", HTTPStatus.NOT_FOUND))

        entry = entries[0]
        if entry.runtime_data.paused:
            return self._no_store(self.json_message("Home Glance feed is paused", HTTPStatus.SERVICE_UNAVAILABLE))

        cards = {
            card[CONF_KEY]: _card(hass, card)
            for card in entry.options.get(CONF_CARDS, [])
            if card.get(CONF_KEY)
        }
        return self._no_store(self.json({"at": dt_util.utcnow().isoformat(), "cards": cards}))

    @staticmethod
    def _no_store(response: web.Response) -> web.Response:
        response.headers["Cache-Control"] = "no-store"
        return response
