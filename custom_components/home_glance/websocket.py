"""Websocket commands for the Home Glance panel: read the cards and save them back."""

from __future__ import annotations

from ipaddress import ip_address
import re
from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback

from .const import (
    CONF_BLOCKS,
    CONF_ICON,
    CONF_MAX,
    CONF_MIN,
    CONF_SPARK,
    CONF_WARN_ABOVE,
    CONF_WARN_BELOW,
    CONF_WARN_NOT,
    SPARK_DAYS,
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
from .blocks import FEED_KEYS, NAMED_BLOCKS, VACUUM_NUMBERS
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
        CONF_ICON: card.get(CONF_ICON, ""),
        CONF_MIN: card.get(CONF_MIN),
        CONF_MAX: card.get(CONF_MAX),
        CONF_WARN_ABOVE: card.get(CONF_WARN_ABOVE),
        CONF_WARN_BELOW: card.get(CONF_WARN_BELOW),
        CONF_WARN_NOT: card.get(CONF_WARN_NOT, ""),
        CONF_SPARK: card.get(CONF_SPARK, 0),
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
    icon = str(raw.get(CONF_ICON) or "").strip().lower()
    if icon:
        if not re.match(r"^[a-z0-9-]{1,32}$", icon):
            raise CardError(f"Card '{key}': icon must be a Phosphor icon name")
        card[CONF_ICON] = icon
    for field in (CONF_MIN, CONF_MAX, CONF_WARN_ABOVE, CONF_WARN_BELOW):
        if raw.get(field) not in (None, ""):
            try:
                card[field] = float(raw[field])
            except (TypeError, ValueError) as err:
                raise CardError(f"Card '{key}': {field} must be a number") from err
    warn_not = raw.get(CONF_WARN_NOT)
    if isinstance(warn_not, list):
        warn_not = ",".join(str(s) for s in warn_not)
    if str(warn_not or "").strip():
        card[CONF_WARN_NOT] = str(warn_not).strip()
    try:
        spark = int(raw.get(CONF_SPARK) or 0)
    except (TypeError, ValueError) as err:
        raise CardError(f"Card '{key}': spark_days must be 0, 7 or 30") from err
    if spark not in SPARK_DAYS:
        raise CardError(f"Card '{key}': spark_days must be 0, 7 or 30")
    if spark:
        card[CONF_SPARK] = spark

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
        "blocks": entry.options.get(CONF_BLOCKS) or {},
    })


SLEEP_KEYS = ("hatch", "night_started", "asleep_history", "wakeups_history", "avg_asleep", "manual", "away_days", "nursery", "door")
ENTITY = vol.Match(r"^[a-z_]+\.[a-z0-9_]+$")
def ADDRESS(raw: Any) -> str:  # noqa: N802 - used as a voluptuous type
    """One IP address, never a range."""
    try:
        return str(ip_address(str(raw)))
    except ValueError as err:
        raise vol.Invalid("not an IP address") from err


SLEEP_SCHEMA = vol.Schema({vol.Required("hatch"): ENTITY, **{vol.Optional(k): ENTITY for k in SLEEP_KEYS if k != "hatch"}})
BLOCKS_SCHEMA = vol.Schema({
    vol.Optional("house"): vol.Any(None, vol.Schema({
        vol.Optional("climate"): ENTITY,
        vol.Optional("outside"): ENTITY,
        vol.Required("floors"): vol.All([vol.All([{vol.Required("l"): vol.All(str, vol.Length(1, 10)), vol.Required("e"): ENTITY}], vol.Length(1, 4))], vol.Length(1, 3)),
    })),
    vol.Optional("dinner"): vol.Any(None, vol.Schema({vol.Required("tonight"): ENTITY, vol.Optional("tomorrow"): ENTITY})),
    vol.Optional("lake"): vol.Any(None, vol.Schema({vol.Required("level"): ENTITY, vol.Required("full"): vol.Coerce(float)})),
    vol.Optional("vacuum"): vol.Any(None, vol.Schema({vol.Optional(k): ENTITY for k in (*VACUUM_NUMBERS, "last")})),
    vol.Optional("disks"): vol.Any(None, vol.All([{vol.Required("l"): vol.All(str, vol.Length(1, 12)), vol.Required("e"): ENTITY}], vol.Length(1, 8))),
    vol.Optional("pictures"): vol.Any(None, vol.All({vol.Match(KEY_PATTERN): vol.Match(r"^/media/(?!.*\.\.)[\w ./-]+\.(png|jpe?g)$")}, vol.Length(1, 8))),
    vol.Optional("lights"): vol.Any(None, vol.Schema({
        vol.Required("groups"): vol.All([{
            vol.Required("k"): vol.All(vol.Match(KEY_PATTERN), vol.NotIn(["all"])),
            vol.Required("l"): vol.All(str, vol.Length(1, 12)),
            vol.Required("e"): vol.Match(r"^light\.[a-z0-9_]+$"),
            vol.Optional("season"): vol.All([vol.Match(r"^(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])$")], vol.Length(2, 2)),
        }], vol.Length(1, 6)),
        # who may read the feed and pictures, and press: the devices' addresses, and the address the reverse proxy connects from
        vol.Optional("devices"): vol.All([ADDRESS], vol.Length(0, 4)),
        vol.Optional("proxy"): ADDRESS,
    })),
})


def clean_blocks(raw: dict[str, Any], saved: dict[str, Any]) -> dict[str, Any]:
    """The saved blocks with the new ones laid over them. Any other name holds the sleep block, of which there is one."""
    new = BLOCKS_SCHEMA({k: v for k, v in raw.items() if k in NAMED_BLOCKS})
    for key, value in raw.items():
        if key in NAMED_BLOCKS:
            continue
        if key in FEED_KEYS:
            raise vol.Invalid(f"{key} is a name the feed uses")
        vol.Match(KEY_PATTERN)(key)
        new[key] = SLEEP_SCHEMA(value) if value is not None else None
    merged = {k: v for k, v in {**saved, **new}.items() if v}
    if sum(k not in NAMED_BLOCKS for k in merged) > 1:
        raise vol.Invalid("only one sleep block is allowed")
    return merged


@websocket_api.websocket_command({vol.Required("type"): "home_glance/light_refusals"})
@websocket_api.require_admin
@callback
def ws_light_refusals(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The last requests (feed, picture or lights) that were refused, and why. Kept in memory only."""
    entry = _entry(hass)
    connection.send_result(msg["id"], {"on": bool(entry and entry.runtime_data.lights_on), "refused": list(entry.runtime_data.refused) if entry else []})


@websocket_api.websocket_command({vol.Required("type"): "home_glance/save_blocks", vol.Required("blocks"): dict})
@websocket_api.require_admin
@callback
def ws_save_blocks(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Replace the extra blocks. A block set to null is removed."""
    entry = _entry(hass)
    if entry is None:
        connection.send_error(msg["id"], "not_loaded", "Home Glance is not running")
        return
    try:
        merged = clean_blocks(msg["blocks"], entry.options.get(CONF_BLOCKS) or {})
    except vol.Invalid as err:
        connection.send_error(msg["id"], "invalid_blocks", str(err))
        return
    hass.config_entries.async_update_entry(entry, options={**entry.options, CONF_BLOCKS: merged})
    connection.send_result(msg["id"], {"blocks": merged})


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


@websocket_api.websocket_command({vol.Required("type"): "home_glance/save_card", vol.Required("card"): dict})
@websocket_api.require_admin
@callback
def ws_save_card(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Add one card, or replace the card that has its key. The other cards stay as they are."""
    entry = _entry(hass)
    if entry is None:
        connection.send_error(msg["id"], "not_loaded", "Home Glance is not running")
        return
    old = [_for_panel(c) for c in entry.options.get(CONF_CARDS, [])]
    key = msg["card"].get("key")
    new = [msg["card"] if c["key"] == key else c for c in old]
    if not any(c["key"] == key for c in old):
        new.append(msg["card"])
    try:
        cards = clean_cards(new)
    except CardError as err:
        connection.send_error(msg["id"], "invalid_card", str(err))
        return
    hass.config_entries.async_update_entry(entry, options={**entry.options, CONF_CARDS: cards})
    connection.send_result(msg["id"], {"count": len(cards)})


@callback
def async_register(hass: HomeAssistant) -> None:
    """Register the commands. Called once per run."""
    websocket_api.async_register_command(hass, ws_config)
    websocket_api.async_register_command(hass, ws_save)
    websocket_api.async_register_command(hass, ws_save_card)
    websocket_api.async_register_command(hass, ws_save_blocks)
    websocket_api.async_register_command(hass, ws_light_refusals)
