"""Run: python3 tests/test_access.py. Who may read the feed and the pictures, asked of the real views on a stub Home Assistant."""
import asyncio
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace as NS
from unittest.mock import MagicMock

ROOT = Path(__file__).parents[1] / "custom_components/home_glance"
fails = ran = 0


def check(label, cond):
    global fails, ran
    ran += 1
    if cond is not True:
        fails += 1
        print("FAIL", label)


class Response:
    def __init__(self, status=200, body=None, headers=None, content_type=None):
        self.status, self.body, self.headers = int(status), body, dict(headers or {})


class View:
    def json(self, body, status=200):
        return Response(status, body)

    def json_message(self, message, status=200):
        return Response(status, message)


CLOUD = {"on": False}
LOADED = object()
for name in ("aiohttp", "PIL", "homeassistant", "homeassistant.components", "homeassistant.components.http", "homeassistant.config_entries",
             "homeassistant.core", "homeassistant.helpers", "homeassistant.helpers.network", "homeassistant.util", "homeassistant.util.dt"):
    sys.modules[name] = MagicMock()
sys.modules["aiohttp"].web = NS(Response=Response, StreamResponse=Response, Request=object)
sys.modules["homeassistant.components.http"].HomeAssistantView = View
sys.modules["homeassistant.components.http"].KEY_HASS = "hass"
sys.modules["homeassistant.config_entries"].ConfigEntryState = NS(LOADED=LOADED)
sys.modules["homeassistant.helpers.network"].is_cloud_connection = lambda hass: CLOUD["on"]
sys.modules["homeassistant.util"].dt.utcnow().isoformat.return_value = "now"
pkg = ModuleType("home_glance")
pkg.__path__ = [str(ROOT)]
sys.modules["home_glance"] = pkg
from home_glance import blocks, pictures, view  # noqa: E402

pictures.small = lambda listed: b"png"


class Headers(dict):
    """As aiohttp's: a header sent twice is a list here, and get() answers its first value."""

    def getall(self, key, default=()):
        v = super().get(key)
        return default if v is None else v if isinstance(v, list) else [v]

    def get(self, key, default=None):
        return (self.getall(key) or [default])[0]


PHONE, OTHER, PROXY = "100.64.0.1", "100.64.0.2", "127.0.0.1"
LIST = {"groups": [], "devices": [PHONE, "fd00::1"], "proxy": PROXY}


def ask(lights=LIST, peer=PROXY, forwarded=PHONE, cloud=False, paused=False):
    """[feed, picture] as answered by the real views, and the refusals they kept."""
    CLOUD["on"] = cloud
    data = NS(paused=paused, lights_on=True, refused=[], slow={}, slow_lock=asyncio.Lock(), failing=set())
    entry = NS(state=LOADED, runtime_data=data, options={"cards": [], "blocks": {"pictures": {"car": "/media/car.png"}, **({"lights": lights} if lights else {})}})

    async def job(fn, *a):
        return fn(*a)
    hass = NS(config_entries=NS(async_entries=lambda d: [entry]), async_add_executor_job=job, data={}, states=MagicMock())
    request = NS(app={"hass": hass, view.KEY_HASS: hass}, headers=Headers({} if forwarded is None else {"X-Forwarded-For": forwarded}),
                 transport=NS(get_extra_info=lambda k: (peer, 1)) if peer else None)
    blocks_lights, blocks.lights = blocks.lights, lambda *a: {}
    try:
        return [asyncio.run(view.HomeGlanceView().get(request)), asyncio.run(pictures.HomeGlancePictureView().get(request, "car"))], data.refused
    finally:
        blocks.lights = blocks_lights


both, kept = ask()
check("the listed phone reads the feed", both[0].status == 200 and "cards" in both[0].body)
check("the listed phone reads a picture", both[1].status == 200 and both[1].body == b"png")
check("nothing kept for the phone", kept == [])
check("the phone's IPv6 address reads too", [r.status for r in ask(forwarded="fd00::1")[0]] == [200, 200])
check("the phone sees a paused feed as paused", [r.status for r in ask(paused=True)[0]] == [503, 404])

for label, why, kw in (
    ("cloud, though it arrives from this machine", "cloud", {"cloud": True}),
    ("another tailnet device", "device", {"forwarded": OTHER}),
    ("the local network", "not through the proxy", {"peer": "192.0.2.9", "forwarded": None}),
    ("the local network with a forged header", "not through the proxy", {"peer": "192.0.2.9"}),
    ("the phone's address without the proxy", "not through the proxy", {"peer": PHONE}),
    ("no forwarded address", "device", {"forwarded": None}),
    ("two forwarded headers", "device", {"forwarded": [PHONE, OTHER]}),
    ("a forwarded chain", "device", {"forwarded": f"{PHONE}, {OTHER}"}),
    ("no socket", "not through the proxy", {"peer": None}),
    ("no list at all", "not set up", {"lights": None}),
    ("an empty device list", "not set up", {"lights": {**LIST, "devices": []}}),
    ("no proxy listed", "not set up", {"lights": {"devices": [PHONE]}}),
    ("a paused feed, to a stranger", "device", {"forwarded": OTHER, "paused": True}),
):
    both, kept = ask(**kw)
    check(f"{label}: feed refused", both[0].status == 403 and both[0].body == "Not allowed")
    check(f"{label}: picture refused", both[1].status == 403 and both[1].body is None)
    check(f"{label}: both kept as {why}", [(k["what"], k["why"]) for k in kept] == [("feed", why), ("picture", why)])
    check(f"{label}: never cached", all(r.headers.get("Cache-Control") == "no-store" for r in both))

print("failed" if fails else "ok", fails, "of", ran)
sys.exit(1 if fails or ran < 50 else 0)
