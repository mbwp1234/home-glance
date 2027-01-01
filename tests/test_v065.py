"""Run: python3 tests/test_v065.py. Edits keep hidden fields, counts skip what cannot be read, one failure stays one failure, slow reads are kept briefly."""
import asyncio
from collections import deque
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace as NS
from unittest.mock import MagicMock

ROOT = Path(__file__).parents[1] / "custom_components/home_glance"
UTC = timezone.utc
fails = ran = 0


def check(label, cond):
    global fails, ran
    ran += 1
    if cond is not True:
        fails += 1
        print("FAIL", label)


class Response:
    def __init__(self, status=200, body=None, **_):
        self.status, self.body, self.headers = int(status), body, {}


class View:
    def json(self, body, status=200):
        return Response(status, body)

    def json_message(self, message, status=200):
        return Response(status, message)


class Flow:
    def __init_subclass__(cls, **_):
        pass

    def async_create_entry(self, data=None, **_):
        return data

    def async_show_form(self, **kw):
        return kw

    def add_suggested_values_to_schema(self, schema, values):
        return schema


class Marker(str):
    def __new__(cls, key, **_):
        return super().__new__(cls, key)


NOW = {"t": datetime(2026, 1, 15, 12, 30, tzinfo=UTC)}
CLOCK = {"t": 1000.0}
LOADED = object()
for name in ("aiohttp", "PIL", "voluptuous", "homeassistant", "homeassistant.components", "homeassistant.components.http", "homeassistant.config_entries",
             "homeassistant.components.recorder", "homeassistant.components.recorder.statistics", "homeassistant.core", "homeassistant.helpers",
             "homeassistant.helpers.network", "homeassistant.helpers.selector", "homeassistant.util", "homeassistant.util.dt"):
    sys.modules[name] = MagicMock()
sys.modules["voluptuous"].Schema = lambda d: NS(schema=d)
sys.modules["voluptuous"].Required = sys.modules["voluptuous"].Optional = Marker
sys.modules["aiohttp"].web = NS(Response=Response, StreamResponse=Response, Request=object)
sys.modules["homeassistant.components.http"].HomeAssistantView = View
sys.modules["homeassistant.components.http"].KEY_HASS = "hass"
sys.modules["homeassistant.config_entries"].ConfigEntryState = NS(LOADED=LOADED)
sys.modules["homeassistant.config_entries"].ConfigFlow = sys.modules["homeassistant.config_entries"].OptionsFlow = Flow
sys.modules["homeassistant.helpers.network"].is_cloud_connection = lambda hass: False
sys.modules["homeassistant.util"].dt = NS(
    utcnow=lambda: NOW["t"], now=lambda: NOW["t"], get_default_time_zone=lambda: UTC,
    start_of_local_day=lambda: NOW["t"].replace(hour=0, minute=0, second=0, microsecond=0),
    utc_from_timestamp=lambda t: datetime.fromtimestamp(t, UTC))
recorder = sys.modules["homeassistant.components.recorder"]
stats = sys.modules["homeassistant.components.recorder.statistics"]
pkg = ModuleType("home_glance")
pkg.__path__ = [str(ROOT)]
sys.modules["home_glance"] = pkg
from home_glance import blocks, config_flow, view  # noqa: E402

view.monotonic = lambda: CLOCK["t"]
view._LOGGER = MagicMock()


# ---- 1. Configure keeps what its form does not show
def edit(card, **typed):
    flow = config_flow.HomeGlanceOptionsFlow()
    flow.config_entry = NS(options={"cards": [card], "blocks": {"a": 1}})
    flow._editing = card["key"]
    step = flow.async_step_edit_count if card.get("kind") == "count" else flow.async_step_edit_entity
    return asyncio.run(step(typed))


FULL = {"key": "tank", "kind": "entity", "entity": "sensor.a", "label": "Tank", "icon": "drop", "min": 0, "max": 9, "warn_below": 2, "spark_days": 7}
out = edit(FULL, entity="sensor.b")
got = out["cards"][0]
check("an edit keeps icon, limits, warning and spark", {k: got.get(k) for k in ("icon", "min", "max", "warn_below", "spark_days")} == {"icon": "drop", "min": 0, "max": 9, "warn_below": 2, "spark_days": 7})
check("an edit takes the new entity", got["entity"] == "sensor.b")
check("a shown field left empty is cleared", "label" not in got)
check("an edit keeps key and kind", (got["key"], got["kind"]) == ("tank", "entity"))
check("an edit keeps the blocks", out["blocks"] == {"a": 1})
got = edit({"key": "n", "kind": "count", "entities": ["light.a"], "match": "on", "icon": "bulb"}, entities=["light.b"], match="off")["cards"][0]
check("a count edit keeps its icon and kind", (got["icon"], got["kind"], got["entities"], got["match"]) == ("bulb", "count", ["light.b"], "off"))


# ---- a small house to ask the real feed about
class House:
    def __init__(self, states, cards=(), extra=None):
        self.live = {k: NS(state=v, name=k, attributes={}, last_changed=NOW["t"] - timedelta(hours=1), last_updated=NOW["t"]) for k, v in states.items()}
        self.data = NS(paused=False, lights_on=True, refused=deque(maxlen=10), slow={}, slow_lock=asyncio.Lock(), failing=set())
        lights = {"groups": [], "devices": ["100.64.0.1"], "proxy": "127.0.0.1"}
        self.entry = NS(state=LOADED, runtime_data=self.data, options={"cards": list(cards), "blocks": {"lights": lights, **(extra or {})}})
        self.hass = NS(config_entries=NS(async_entries=lambda d: [self.entry]), data={}, states=NS(get=self.live.get))

    async def one(self, peer="127.0.0.1"):
        headers = MagicMock()
        headers.getall = lambda k, d=(): ["100.64.0.1"] if k == "X-Forwarded-For" else d
        headers.get = lambda k, d=None: "100.64.0.1" if k == "X-Forwarded-For" else d
        return await view.HomeGlanceView().get(NS(app={"hass": self.hass}, headers=headers, transport=NS(get_extra_info=lambda k: (peer, 1))))

    def ask(self, **kw):
        return asyncio.run(self.one(**kw))


READS = {"rows": 0, "means": 0}
ROWS, MEANS = {"v": []}, {"v": {}}


def rows_read(hass, start, end, eid, **_):
    READS["rows"] += 1
    if isinstance(ROWS["v"], Exception):
        raise ROWS["v"]
    return {eid: ROWS["v"]}


def means_read(hass, start, end, ids, *_):
    READS["means"] += 1
    if isinstance(MEANS["v"], Exception):
        raise MEANS["v"]
    return {i: [{"start": end - timedelta(hours=1 if _[0] == "hour" else 24), "mean": MEANS["v"]}] for i in ids} if MEANS["v"] != {} else {}


async def job(fn, *a):
    await asyncio.sleep(0)
    return fn(*a)

recorder.get_instance = lambda hass: NS(async_add_executor_job=job)
recorder.history.state_changes_during_period = rows_read
stats.statistics_during_period = means_read


def fresh():
    READS.update(rows=0, means=0)


# ---- 2. counts
def count(*states, match="on"):
    ids = {f"light.{i}": s for i, s in enumerate(states) if s is not None}
    card = {"key": "n", "kind": "count", "entities": [f"light.{i}" for i in range(len(states))], "match": match, "page": 1}
    c = House(ids, [card]).ask().body["cards"]["n"]
    return c["value"], c["of"], c["available"]


check("counts what is on", count("on", "off", "on") == (2, 3, True))
check("all off is a real zero", count("off", "off") == (0, 2, True))
check("none readable is not a zero", count("unavailable", "unknown", None) == (None, None, False))
check("one unreadable is left out of both numbers", count("on", "off", "unavailable") == (1, 2, True))
check("counting the unavailable still works", count("unavailable", "on", match="unavailable") == (1, 2, True))


# ---- 3. one failure stays one failure
CARDS = [{"key": "good", "entity": "sensor.a", "page": 1}, {"key": "bad", "entity": "sensor.b", "label": "Bad", "page": 1}]
NAMES = ("sleep", "house", "dinner", "lake", "vacuum", "disks", "lights")
EXTRA = {"sleep": {"hatch": "media_player.x"}, "house": {"x": 1}, "dinner": {"x": 1}, "lake": {"level": "sensor.l"}, "vacuum": {"x": 1}, "disks": {"x": 1}}


def boom(*a, **k):
    raise ValueError("broken")


real = {n: getattr(blocks, n) for n in NAMES}
for n in NAMES:
    setattr(blocks, n, lambda *a, _n=n, **k: {"name": _n})
for n in NAMES:
    good = getattr(blocks, n)
    setattr(blocks, n, boom)
    view._LOGGER.reset_mock()
    home = House({"sensor.a": "5", "sensor.b": "6"}, CARDS, EXTRA)
    r = home.ask()
    check(f"{n} failing leaves the rest", r.status == 200 and [x for x in NAMES if x in r.body] == [x for x in NAMES if x != n] and len(r.body["cards"]) == 2)
    home.ask()
    check(f"{n} failing is logged once", view._LOGGER.exception.call_count == 1)
    setattr(blocks, n, good)
    check(f"{n} comes back", n in home.ask().body and home.data.failing == set())
    setattr(blocks, n, boom)
    home.ask()
    check(f"{n} failing again is logged again", view._LOGGER.exception.call_count == 2)
    setattr(blocks, n, good)
extras = view._extras
view._extras = lambda card: boom() if card["key"] == "bad" else extras(card)
r = House({"sensor.a": "5", "sensor.b": "6"}, CARDS).ask()
check("a failing card reads as missing, in its place", r.body["cards"]["bad"] == {"label": "Bad", "value": None, "available": False, "page": 1, "shape": "tile"} and r.body["pages"]["1"] == ["good", "bad"])
check("the other card is untouched", r.body["cards"]["good"]["available"] is True)
view._extras = extras
SPARK = [{"key": "s", "entity": "sensor.a", "page": 1, "spark_days": 7}]
for bad in (ValueError("down"), "not a number"):
    MEANS["v"] = bad
    c = House({"sensor.a": "5"}, SPARK).ask().body["cards"]["s"]
    check(f"a failed spark keeps the value ({bad})", c["available"] is True and c["value"] is not None and "spark" not in c)


# ---- 4. slow reads
MEANS["v"] = 4.0
home = House({"sensor.a": "5"}, SPARK)
fresh()
first = home.ask().body["cards"]["s"]
home.live["sensor.a"].state = "8"
second = home.ask().body["cards"]["s"]
check("daily means are read once", READS["means"] == 1 and first["spark"] == second["spark"])
check("the live value is never kept", first["value"] != second["value"])
CLOCK["t"] += view.SLOW_SECONDS - 1
home.ask()
check("still kept just before the limit", READS["means"] == 1)
CLOCK["t"] += 1
home.ask()
check("read again at the limit", READS["means"] == 2 and len(home.data.slow) == 1)
NOW["t"] += timedelta(days=1)
home.ask()
check("a new day reads again", READS["means"] == 3)
home = House({"sensor.a": "5"}, SPARK)
MEANS["v"] = ValueError("down")
fresh()
home.ask()
MEANS["v"] = {}
home.ask()
MEANS["v"] = 4.0
check("neither a failure nor an empty answer is kept", "spark" in home.ask().body["cards"]["s"] and READS["means"] == 3)
home = House({"sensor.a": "5"}, SPARK)
fresh()


async def together():
    home.data.slow_lock = asyncio.Lock()
    return await asyncio.gather(*(home.one() for _ in range(5)))


asyncio.run(together())
check("five widgets at once read once", READS["means"] == 1)
seen = []
blocks.house = lambda get, cfg, m: seen.append(m) or {}
home = House({"sensor.o": "5"}, (), {"house": {"outside": "sensor.o"}})
fresh()
home.ask(), home.ask()
NOW["t"] += timedelta(hours=1)
home.ask()
check("a new hour reads the house again", READS["means"] == 2)

given = []
blocks.sleep = lambda get, cfg, now, tz, started, rows, door: given.append(rows) or {}
home = House({"media_player.h": "idle"}, (), {"baby": {"hatch": "media_player.h"}})
hatch = home.live["media_player.h"]
ROWS["v"] = [NS(state="idle", last_changed=hatch.last_changed)]
fresh()
home.ask(), home.ask()
check("the nap history is read once while nothing changes", READS["rows"] == 1)
check("the sleep block is sent under the name the options give it", "baby" in home.ask().body and "sleep" not in home.ask().body)
hatch.state, hatch.last_changed = "playing", NOW["t"]
home.ask(), home.ask()
check("a nap just started reads again, and late rows are not kept", READS["rows"] == 3)
ROWS["v"] = ROWS["v"] + [NS(state="playing", last_changed=NOW["t"])]
home.ask(), home.ask()
check("kept once the recorder has caught up", READS["rows"] == 4 and given[-1][-1][0] == "playing")
ROWS["v"] = ValueError("down")
hatch.last_changed = NOW["t"] + timedelta(minutes=1)
home.ask(), home.ask()
check("a failed history is tried again", READS["rows"] == 6 and given[-1] is None)
check("a refused reader stays refused with everything kept", home.ask(peer="192.0.2.9").status == 403)
home.data.paused = True
check("a paused feed answers paused with everything kept", home.ask().status == 503)

for n, f in real.items():
    setattr(blocks, n, f)
print(f"{ran - fails} of {ran} passed")
sys.exit(1 if fails else 0)
