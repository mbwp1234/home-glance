"""Websocket commands for the Home Glance panel: read the cards and save them back."""

from __future__ import annotations

import re
from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback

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
    CONF_SHAPE,
    CONF_SUBTRACT,
    DOMAIN,
    KEY_PATTERN,
    KIND_COUNT,
    KIND_ENTITY,
    MAX_PAGES,
    PAGE_OFF,
    SHAPE_TILE,
    SHAPES,
)
from .view import card_page


def _entry(hass: HomeAssistant):
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is ConfigEntryState.LOADED:
            return entry
    return None


def _for_panel(card: dict[str, Any]) -> dict[str, Any]:
    """One stored card as the panel edits it: every field present."""
    kind = KIND_COUNT if card.get(CONF_KIND) == KIND_COUNT else KIND_ENTITY
    return {
        CONF_KEY: card.get(CONF_KEY, ""),
        CONF_KIND: kind,
        CONF_ENTITY: card.get(CONF_ENTITY, ""),
        CONF_ENTITIES: list(card.get(CONF_ENTITIES) or []),
        CONF_MATCH: card.get(CONF_MATCH, "on"),
        CONF_ATTRIBUTE: card.get(CONF_ATTRIBUTE, ""),
        CONF_SUBTRACT: card.get(CONF_SUBTRACT),
        CONF_LABEL: card.get(CONF_LABEL, ""),
        CONF_PAGE: card_page(card),
        CONF_SHAPE: card.get(CONF_SHAPE) if card.get(CONF_SHAPE) in SHAPES else SHAPE_TILE,
    }


class CardError(ValueError):
    """A card the panel sent cannot be saved."""


def _clean_card(raw: Any, seen: set[str]) -> dict[str, Any]:
    """Check one card from the panel and return it as stored. Empty optional fields are dropped."""
    if not isinstance(raw, dict):
        raise CardError("A card is not an object")
    key = str(raw.get(CONF_KEY, "")).strip().lower()
    if not re.match(KEY_PATTERN, key):
        raise CardError(f"Key '{key}': use 1 to 32 lowercase letters, digits or _")
    if key in seen:
        raise CardError(f"Key '{key}' is used twice")
    seen.add(key)

    kind = raw.get(CONF_KIND, KIND_ENTITY)
    if kind not in (KIND_ENTITY, KIND_COUNT):
        raise CardError(f"Card '{key}': unknown kind")
    try:
        page = int(raw.get(CONF_PAGE, 1))
    except (TypeError, ValueError) as err:
        raise CardError(f"Card '{key}': widget must be 0 to {MAX_PAGES}") from err
    if not PAGE_OFF <= page <= MAX_PAGES:
        raise CardError(f"Card '{key}': widget must be 0 to {MAX_PAGES}")
    shape = raw.get(CONF_SHAPE, SHAPE_TILE)
    if shape not in SHAPES:
        raise CardError(f"Card '{key}': shape must be tile or chip")

    card: dict[str, Any] = {CONF_KEY: key, CONF_KIND: kind, CONF_PAGE: page, CONF_SHAPE: shape}
    label = str(raw.get(CONF_LABEL) or "").strip()
    if label:
        card[CONF_LABEL] = label

    if kind == KIND_COUNT:
        entities = [str(e).strip() for e in (raw.get(CONF_ENTITIES) or []) if str(e).strip()]
        if not entities:
            raise CardError(f"Card '{key}': choose at least one entity to count")
        card[CONF_ENTITIES] = entities
        card[CONF_MATCH] = str(raw.get(CONF_MATCH) or "on").strip() or "on"
        return card

    entity = str(raw.get(CONF_ENTITY) or "").strip()
    if not entity:
        raise CardError(f"Card '{key}': choose an entity")
    card[CONF_ENTITY] = entity
    attribute = str(raw.get(CONF_ATTRIBUTE) or "").strip()
    if attribute:
        card[CONF_ATTRIBUTE] = attribute
    subtract = raw.get(CONF_SUBTRACT)
    if subtract not in (None, ""):
        try:
            card[CONF_SUBTRACT] = float(subtract)
        except (TypeError, ValueError) as err:
            raise CardError(f"Card '{key}': subtract must be a number") from err
    return card


def clean_cards(raw_cards: Any) -> list[dict[str, Any]]:
    """Check every card from the panel. The list order is the order on each widget."""
    if not isinstance(raw_cards, list):
        raise CardError("Cards must be a list")
    seen: set[str] = set()
    return [_clean_card(raw, seen) for raw in raw_cards]


@websocket_api.websocket_command({vol.Required("type"): "home_glance/config"})
@websocket_api.require_admin
@callback
def ws_config(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Send the cards in their saved order."""
    entry = _entry(hass)
    if entry is None:
        connection.send_error(msg["id"], "not_loaded", "Home Glance is not running")
        return
    connection.send_result(msg["id"], {
        "cards": [_for_panel(c) for c in entry.options.get(CONF_CARDS, []) if c.get(CONF_KEY)],
        "pages": MAX_PAGES,
        "feed_paused": entry.runtime_data.paused,
    })


@websocket_api.websocket_command({vol.Required("type"): "home_glance/save", vol.Required("cards"): list})
@websocket_api.require_admin
@callback
def ws_save(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Replace the cards. Nothing is saved if any card is invalid."""
    entry = _entry(hass)
    if entry is None:
        connection.send_error(msg["id"], "not_loaded", "Home Glance is not running")
        return
    try:
        cards = clean_cards(msg["cards"])
    except CardError as err:
        connection.send_error(msg["id"], "invalid_card", str(err))
        return
    hass.config_entries.async_update_entry(entry, options={**entry.options, CONF_CARDS: cards})
    connection.send_result(msg["id"], {"cards": [_for_panel(c) for c in cards]})


@callback
def async_register(hass: HomeAssistant) -> None:
    """Register the commands. Called once per run."""
    websocket_api.async_register_command(hass, ws_config)
    websocket_api.async_register_command(hass, ws_save)
