"""The JSON feed."""

from __future__ import annotations

from http import HTTPStatus
from datetime import timedelta
from functools import lru_cache
import logging
from time import monotonic
from typing import Any, Awaitable, Callable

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
SLOW_SECONDS = 300  # how long a recorder read is kept: the widgets refresh together, and each read covers up to a year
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
        states = [s.state for s in map(hass.states.get, entities) if s is not None]
        # An entity that cannot be read is neither on nor off, so it is left out of both numbers.
        read = [s for s in states if s == match or s not in UNAVAILABLE]
        if not read:
            return {"label": label, "value": None, "of": None, "available": False}
        return {"label": label, "value": read.count(match), "of": len(read), "available": True}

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


async def _kept(data: Any, key: tuple, read: Callable[[], Awaitable[Any]], good: Callable[[Any], bool]) -> Any:
    """A recorder read, kept for SLOW_SECONDS. Only a `good` answer is kept, so a failure is tried again next time."""
    async with data.slow_lock:  # widgets refresh together: the second waits for the first one's answer
        now = monotonic()
        for old in [k for k, (at, _) in data.slow.items() if now - at >= SLOW_SECONDS]:
            del data.slow[old]
        if key in data.slow:
            return data.slow[key][1]
        answer = await read()
        if good(answer):
            data.slow[key] = (now, answer)
        return answer


async def _hatch_rows(hass: HomeAssistant, data: Any, eid: str, hours: int = 24) -> list | None:
    """The Hatch's recorded states over the last hours, oldest first, as (state, last_changed). None when the recorder cannot say."""
    live = hass.states.get(eid)
    changed = live.last_changed if live else None

    async def read() -> list | None:
        try:
            from homeassistant.components.recorder import get_instance, history

            end = dt_util.utcnow()
            start = end - timedelta(hours=hours)

            def _read():
                got = history.state_changes_during_period(hass, start, end, eid, no_attributes=True, include_start_time_state=True)
                return [(st.state, st.last_changed) for st in got.get(eid, [])]

            return await get_instance(hass).async_add_executor_job(_read) or None
        except Exception:  # noqa: BLE001 - a history failure must never take the feed down: fall back to the live state
            return None

    def caught_up(rows: list | None) -> bool:
        # The recorder writes seconds late. Rows without the newest change must not be kept, or a nap just started would be missed.
        return bool(rows) and changed is not None and rows[-1][1] >= changed - timedelta(seconds=1)

    # `changed` is in the key: any new state reads the history again.
    return await _kept(data, ("rows", eid, hours, changed), read, caught_up)


async def _means(hass: HomeAssistant, data: Any, ids: list[str], hours: int, period: str, digits: int = 1) -> dict[str, list[Any]]:
    """Recorder statistics means, oldest first, one slot per period; None where the recorder has no row."""
    if not ids:
        return {}
    step = timedelta(hours=1 if period == "hour" else 24)
    end = dt_util.utcnow().replace(minute=0, second=0, microsecond=0)
    if period == "day":
        end = dt_util.start_of_local_day()
    start = end - timedelta(hours=hours)

    async def read() -> dict[str, list[Any]]:
        try:
            from homeassistant.components.recorder import get_instance
            from homeassistant.components.recorder.statistics import statistics_during_period

            rows = await get_instance(hass).async_add_executor_job(
                statistics_during_period, hass, start, end, set(ids), period, None, {"mean"}
            )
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
        except Exception:  # noqa: BLE001 - a recorder failure must not take the feed down
            return {}

    # `end` is in the key: a new hour or day reads again.
    return await _kept(data, ("means", tuple(ids), hours, period, digits, end), read, lambda out: any(out.values()))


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


async def _guarded(data: Any, name: str, build: Callable[[], Awaitable[Any]]) -> Any:
    """One part of the feed. None when it fails, so the rest still answers; logged once, until it works again."""
    try:
        out = await build()
    except Exception:  # noqa: BLE001 - whatever is wrong with one part must not take the feed down
        if name not in data.failing:
            data.failing.add(name)
            _LOGGER.exception("%s failed and is missing from the feed", name)
        return None
    data.failing.discard(name)
    return out


async def _sent_card(hass: HomeAssistant, data: Any, card: dict[str, Any]) -> dict[str, Any]:
    """One card as sent, with its daily means when it has a spark."""
    out = {**_card(hass, card), **_extras(card)}
    days = card.get(CONF_SPARK) or 0
    if days and card.get(CONF_ENTITY):
        spark = (await _means(hass, data, [card[CONF_ENTITY]], days * 24, "day")).get(card[CONF_ENTITY])
        if spark and card.get(CONF_SUBTRACT) is not None:
            spark = [None if x is None else round(x - float(card[CONF_SUBTRACT]), 2) for x in spark]
        if spark:
            out["spark"] = spark
    return out


def _block_builders(hass: HomeAssistant, data: Any, extra: dict[str, Any]) -> dict[str, Callable[[], Awaitable[Any]]]:
    """How each extra block is made."""
    get = _getter(hass)

    sleep_name = blocks.sleep_key(extra)

    async def sleep():
        # 8 days: the awake timer needs the last stop, the naps view the week
        cfg = extra[sleep_name]
        rows = await _hatch_rows(hass, data, cfg["hatch"], 8 * 24) if cfg.get("hatch") else None
        door = await _hatch_rows(hass, data, cfg["door"], 8 * 24) if cfg.get("door") else None
        return blocks.sleep(get, cfg, dt_util.utcnow(), dt_util.get_default_time_zone(), hass.data.get(DATA_STARTED), rows, door)

    async def house():
        cfg = extra["house"]
        ids = [r.get("e") for f in cfg.get("floors") or [] for r in f if r.get("e")]
        if cfg.get("outside"):
            ids.append(cfg["outside"])
        return blocks.house(get, cfg, await _means(hass, data, ids, 24, "hour"))

    async def dinner():
        return blocks.dinner(get, extra["dinner"], lambda svg: _dish(svg) if isinstance(svg, str) else None)

    async def lake():
        level = extra["lake"]["level"]
        return blocks.lake(get, extra["lake"], (await _means(hass, data, [level], 364 * 24, "day", 2)).get(level))

    async def vacuum():
        return blocks.vacuum(get, extra["vacuum"])

    async def disks():
        return blocks.disks(get, extra["disks"])

    async def lights():
        return blocks.lights(get, extra["lights"], dt_util.now().date(), data.lights_on)

    made = {sleep_name: sleep} if sleep_name else {}
    return {**made, "house": house, "dinner": dinner, "lake": lake, "vacuum": vacuum, "disks": disks, "lights": lights}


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
        data = entry.runtime_data
        if data.paused:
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
            sent = await _guarded(data, f"Card {key}", lambda c=card: _sent_card(hass, data, c))
            if sent is None:  # keeps its place, and reads as missing
                sent = {"label": card.get(CONF_LABEL) or "", "value": None, "available": False}
            cards[key] = {**sent, "page": page, "shape": shape}
            pages[str(page)].append(key)
        # "pages" keeps the order set in the integration's options: widget N shows pages["N"].
        body: dict[str, Any] = {"at": dt_util.utcnow().isoformat(), "cards": cards, "pages": pages}
        extra = entry.options.get(CONF_BLOCKS) or {}
        for name, build in _block_builders(hass, data, extra).items():
            if extra.get(name):
                block = await _guarded(data, f"Block {name}", build)
                if block is not None:  # a block that failed is left out: never sent as zeros
                    body[name] = block
        return self._no_store(self.json(body))

    @staticmethod
    def _no_store(response: web.Response) -> web.Response:
        response.headers["Cache-Control"] = "no-store"
        return response
