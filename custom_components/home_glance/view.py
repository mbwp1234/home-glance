"""The JSON feed."""

from __future__ import annotations

from http import HTTPStatus
from datetime import timedelta
from functools import lru_cache
import logging
from typing import Any

from aiohttp import web

from homeassistant.components.http import HomeAssistantView
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers.network import is_cloud_connection
from homeassistant.util import dt as dt_util

from . import blocks, svgart
from .const import (
    CONF_BLOCKS,
    CONF_ICON,
    CONF_MAX,
    CONF_MIN,
    CONF_SPARK,
    DATA_STARTED,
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
    MAX_PAGES,
    PAGE_OFF,
    SHAPE_TILE,
    SHAPES,
    FEED_URL,
    KIND_COUNT,
)

_LOGGER = logging.getLogger(__name__)

try:  # Home Assistant 2024.3 and later
    from homeassistant.helpers.http import KEY_HASS
except ImportError:  # pragma: no cover
    KEY_HASS = "hass"

UNAVAILABLE = ("unavailable", "unknown")
DISH_COLORS = {"*": "#f08a3c", "flame": "#f08a3c", "panel": "#fffaf2", "ink": "#2b2320", "muted": "#8a7f78", "h4": "#ef8f7c"}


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
    available = state.state not in UNAVAILABLE
    return {
        "label": label or state.name,
        "value": value,
        "unit": None if attribute else state.attributes.get("unit_of_measurement"),
        "available": available,
        "changed": state.last_changed.isoformat(),
        "tone": blocks.tone(value if available else None, card),
    }


def _extras(card: dict[str, Any]) -> dict[str, Any]:
    """Display hints set in the panel: sent only when set."""
    out: dict[str, Any] = {}
    if card.get(CONF_ICON):
        out["icon"] = str(card[CONF_ICON])
    for k in (CONF_MIN, CONF_MAX):
        if card.get(k) is not None:
            out[k] = card[k]
    return out


async def _hatch_rows(hass: HomeAssistant, eid: str, hours: int = 24) -> list | None:
    """The Hatch's recorded states over the last hours, oldest first, as (state, last_changed). None when the recorder cannot say."""
    try:
        from homeassistant.components.recorder import get_instance, history

        end = dt_util.utcnow()
        start = end - timedelta(hours=hours)

        def _read():
            got = history.state_changes_during_period(hass, start, end, eid, no_attributes=True, include_start_time_state=True)
            return [(st.state, st.last_changed) for st in got.get(eid, [])]

        rows = await get_instance(hass).async_add_executor_job(_read)
        return rows or None
    except Exception:  # a history failure must never take the feed down: fall back to the live state
        return None


async def _means(hass: HomeAssistant, ids: list[str], hours: int, period: str, digits: int = 1) -> dict[str, list[Any]]:
    """Recorder statistics means, oldest first, one slot per period; None where the recorder has no row."""
    if not ids:
        return {}
    from homeassistant.components.recorder import get_instance
    from homeassistant.components.recorder.statistics import statistics_during_period

    step = timedelta(hours=1 if period == "hour" else 24)
    end = dt_util.utcnow().replace(minute=0, second=0, microsecond=0)
    if period == "day":
        end = dt_util.start_of_local_day()
    start = end - timedelta(hours=hours)
    try:
        rows = await get_instance(hass).async_add_executor_job(
            statistics_during_period, hass, start, end, set(ids), period, None, {"mean"}
        )
    except Exception:  # noqa: BLE001 - a recorder failure must not take the feed down
        return {}
    out: dict[str, list[Any]] = {}
    slots = int(hours * 3600 // step.total_seconds())
    for eid in ids:
        series: list[Any] = [None] * slots
        for row in rows.get(eid, []):
            t = row.get("start")
            t = dt_util.utc_from_timestamp(t) if isinstance(t, (int, float)) else t
            i = int((t - start).total_seconds() // step.total_seconds())
            if 0 <= i < slots and row.get("mean") is not None:
                series[i] = round(float(row["mean"]), digits)
        out[eid] = series if any(x is not None for x in series) else None
    return out


@lru_cache(maxsize=4)
def _dish(svg: str) -> list[dict[str, Any]] | None:
    return svgart.shapes(svg, DISH_COLORS)


def _getter(hass: HomeAssistant):
    def get(eid: str):
        s = hass.states.get(eid)
        return (s.state, dict(s.attributes), s.last_changed) if s else None
    return get


def card_page(card: dict[str, Any]) -> int:
    """The widget a card is on: 1-3, or 0 for Off. A card saved before pages existed is on 1."""
    raw = card.get(CONF_PAGE)
    if raw is None:
        return 1
    try:
        page = int(raw)
    except (TypeError, ValueError):
        return 1
    return page if PAGE_OFF <= page <= MAX_PAGES else 1


def refused(hass: HomeAssistant, entry: Any, request: web.Request, what: str) -> bool:
    """True when this request may not read. There is no login, so blocks.read_refusal() decides; the reason is kept."""
    peername = request.transport.get_extra_info("peername") if request.transport else None
    peer = peername[0] if peername else None
    cfg = (entry.options.get(CONF_BLOCKS) or {}).get("lights")
    why = blocks.read_refusal(cfg, peer, request.headers, is_cloud_connection(hass))
    if why:
        entry.runtime_data.refused.append({"at": dt_util.utcnow().isoformat(), "what": what, "why": why, "peer": peer,
                                           "device": request.headers.get("X-Forwarded-For", "")[:60]})
        _LOGGER.info("%s request refused: %s", what, why)
    return why is not None


class HomeGlanceView(HomeAssistantView):
    """GET the snapshot. No login, so only the listed devices are answered."""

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
        if refused(hass, entry, request, "feed"):
            return self._no_store(self.json_message("Not allowed", HTTPStatus.FORBIDDEN))
        if entry.runtime_data.paused:
            return self._no_store(self.json_message("Home Glance feed is paused", HTTPStatus.SERVICE_UNAVAILABLE))

        cards: dict[str, Any] = {}
        pages: dict[str, list[str]] = {str(n): [] for n in range(1, MAX_PAGES + 1)}
        for card in entry.options.get(CONF_CARDS, []):
            key = card.get(CONF_KEY)
            if not key:
                continue
            page = card_page(card)
            if page == PAGE_OFF:
                continue  # configured but on no widget: not sent
            shape = card.get(CONF_SHAPE) if card.get(CONF_SHAPE) in SHAPES else SHAPE_TILE
            cards[key] = {**_card(hass, card), **_extras(card), "page": page, "shape": shape}
            pages[str(page)].append(key)
            days = card.get(CONF_SPARK) or 0
            if days and card.get(CONF_ENTITY):
                spark = (await _means(hass, [card[CONF_ENTITY]], days * 24, "day")).get(card[CONF_ENTITY])
                if spark and card.get(CONF_SUBTRACT) is not None:
                    spark = [None if x is None else round(x - float(card[CONF_SUBTRACT]), 2) for x in spark]
                if spark:
                    cards[key]["spark"] = spark
        # "pages" keeps the order set in the integration's options: widget N shows pages["N"].
        body: dict[str, Any] = {"at": dt_util.utcnow().isoformat(), "cards": cards, "pages": pages}
        extra = entry.options.get(CONF_BLOCKS) or {}
        get = _getter(hass)
        tz = dt_util.get_default_time_zone()
        if extra.get("baby"):
            # 8 days: the awake timer needs the last stop, the naps view the week
            rows = await _hatch_rows(hass, extra["baby"]["hatch"], 8 * 24) if extra["baby"].get("hatch") else None
            door = await _hatch_rows(hass, extra["baby"]["door"], 8 * 24) if extra["baby"].get("door") else None
            body["baby"] = blocks.baby(get, extra["baby"], dt_util.utcnow(), tz, hass.data.get(DATA_STARTED), rows, door)
        if extra.get("house"):
            cfg = extra["house"]
            ids = [r.get("e") for f in cfg.get("floors") or [] for r in f if r.get("e")]
            if cfg.get("outside"):
                ids.append(cfg["outside"])
            body["house"] = blocks.house(get, cfg, await _means(hass, ids, 24, "hour"))
        if extra.get("dinner"):
            body["dinner"] = blocks.dinner(get, extra["dinner"], lambda svg: _dish(svg) if isinstance(svg, str) else None)
        if extra.get("lake"):
            level = extra["lake"]["level"]
            body["lake"] = blocks.lake(get, extra["lake"], (await _means(hass, [level], 364 * 24, "day", 2)).get(level))
        if extra.get("vacuum"):
            body["vacuum"] = blocks.vacuum(get, extra["vacuum"])
        if extra.get("disks"):
            body["disks"] = blocks.disks(get, extra["disks"])
        if extra.get("lights"):
            body["lights"] = blocks.lights(get, extra["lights"], dt_util.now().date(), entry.runtime_data.lights_on)
        return self._no_store(self.json(body))

    @staticmethod
    def _no_store(response: web.Response) -> web.Response:
        response.headers["Cache-Control"] = "no-store"
        return response
