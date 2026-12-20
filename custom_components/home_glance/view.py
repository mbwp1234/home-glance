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
    CONF_PAGE,
    CONF_SUBTRACT,
    DOMAIN,
    MAX_PAGES,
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
    value = _number(raw)
    subtract = card.get(CONF_SUBTRACT)
    if subtract is not None and isinstance(value, (int, float)) and not isinstance(value, bool):
        value = round(value - float(subtract), 2)
    return {
        "label": label or state.name,
        "value": value,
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

        cards: dict[str, Any] = {}
        pages: dict[str, list[str]] = {str(n): [] for n in range(1, MAX_PAGES + 1)}
        for card in entry.options.get(CONF_CARDS, []):
            key = card.get(CONF_KEY)
            if not key:
                continue
            page = min(MAX_PAGES, max(1, int(card.get(CONF_PAGE) or 1)))
            cards[key] = {**_card(hass, card), "page": page}
            pages[str(page)].append(key)
        # "pages" keeps the order set in the integration's options: widget N shows pages["N"].
        return self._no_store(self.json({"at": dt_util.utcnow().isoformat(), "cards": cards, "pages": pages}))

    @staticmethod
    def _no_store(response: web.Response) -> web.Response:
        response.headers["Cache-Control"] = "no-store"
        return response
