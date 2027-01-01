"""Run: python3 tests/test_v060.py"""
from datetime import date, datetime, timezone
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parents[1] / "custom_components/home_glance"))
import blocks  # noqa: E402
import svgart  # noqa: E402

fails = 0


def check(label, cond):
    global fails
    cond = cond() if callable(cond) else cond
    if not cond:
        fails += 1
        print("FAIL", label)


class Headers(dict):
    def getall(self, key, default=()):
        v = self.get(key)
        return default if v is None else v if isinstance(v, list) else [v]


NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)
W = {}
get = lambda e: (*W[e], NOW) if e in W else None  # noqa: E731

# --- the lock
CFG = {"groups": [{"k": "den", "l": "Den", "e": "light.den"}, {"k": "tree", "l": "Tree", "e": "light.tree", "season": ["11-20", "01-10"]}],
       "devices": ["100.64.0.1"], "proxy": "127.0.0.1"}
GOOD = Headers({"X-Forwarded-For": "100.64.0.1", "Content-Type": "application/json"})
ref = blocks.light_refusal
check("the listed device may", ref(CFG, True, "127.0.0.1", GOOD, False) is None)
check("switch off refuses", ref(CFG, False, "127.0.0.1", GOOD, False) == "off")
check("another device refused", ref(CFG, True, "127.0.0.1", Headers({**GOOD, "X-Forwarded-For": "100.64.0.2"}), False) == "device")
check("forged header from the LAN refused", ref(CFG, True, "192.0.2.9", GOOD, False) == "not through the proxy")
check("the device's own address without the proxy refused", ref(CFG, True, "100.64.0.1", GOOD, False) == "not through the proxy")
check("cloud refused though it arrives from this machine", ref(CFG, True, "127.0.0.1", GOOD, True) == "cloud")
check("no header refused", ref(CFG, True, "127.0.0.1", Headers({"Content-Type": "application/json"}), False) == "device")
check("two headers refused", ref(CFG, True, "127.0.0.1", Headers({**GOOD, "X-Forwarded-For": ["100.64.0.1", "x"]}), False) == "device")
check("a header chain refused", ref(CFG, True, "127.0.0.1", Headers({**GOOD, "X-Forwarded-For": "100.64.0.1, 100.64.0.2"}), False) == "device")
check("a web page refused", ref(CFG, True, "127.0.0.1", Headers({**GOOD, "Origin": "https://example.com"}), False) == "browser")
check("a form post refused", ref(CFG, True, "127.0.0.1", Headers({**GOOD, "Content-Type": "text/plain"}), False) == "content type")
for missing in ("devices", "proxy", "groups"):
    check(f"no {missing} refuses", ref({k: v for k, v in CFG.items() if k != missing}, True, "127.0.0.1", GOOD, False) == "not set up")
check("no peer refused", ref(CFG, True, None, GOOD, False) == "not through the proxy")

D, J = date(2026, 12, 23), date(2026, 7, 1)
order = blocks.light_order
check("one group on", order(CFG, {"group": "den", "on": True}, D) == (["light.den"], True))
check("all off", order(CFG, {"group": "all", "on": False}, D) == (["light.den", "light.tree"], False))
check("all ON refused", order(CFG, {"group": "all", "on": True}, D) is None)
check("out of season is not a group", order(CFG, {"group": "tree", "on": True}, J) is None)
for bad in ({"group": "light.den", "on": True}, {"group": "den"}, {"group": "den", "on": "on"}, {"group": "den", "on": 1}, {"group": "den", "on": True, "entity_id": "lock.x"}, [], None, {"group": ["den"], "on": True}):
    check(f"bad order {bad}", order(CFG, bad, D) is None)

# --- season and states
check("season over New Year", [blocks.in_season(["11-20", "01-10"], d) for d in (date(2026, 11, 19), date(2026, 11, 20), date(2027, 1, 10), date(2027, 1, 11))] == [False, True, True, False])
W["light.den"] = ("unavailable", {})
g = blocks.lights(get, CFG, J, False)
check("a silent group is None, not off", g["groups"] == [{"k": "den", "l": "Den", "on": None}] and g["control"] is False)

# --- numbers
check("missing vacuum numbers are None", set(blocks.vacuum(get, {"area": "sensor.x"}).values()) == {None})
W["sensor.b"] = ("0", {})
check("a zero stays a zero", blocks.vacuum(get, {"battery": "sensor.b"})["battery"] == 0)
W["sensor.d"] = ("91.8", {"free_size": "612 GB", "total_size": "7.3 TB"})
check("disk", blocks.disks(get, [{"l": "Disk 1", "e": "sensor.d"}, {"l": "Gone", "e": "sensor.q"}]) == [
    {"l": "Disk 1", "pct": 91.8, "free": "612 GB", "total": "7.3 TB"}, {"l": "Gone", "pct": None, "free": None, "total": None}])
check("weekly means end on the newest day", blocks.weekly([9] * 3 + [1] * 7 + [None] * 7 + [2, None, 4, 3, 3, 3, 3]) == [1, None, 3])
check("weekly of nothing", blocks.weekly(None) == [])
W["sensor.l"] = ("794.784", {})
lk = blocks.lake(get, {"level": "sensor.l", "full": 795}, None)
check("lake without history", lk == {"now": 794.78, "full": 795.0, "month": [], "year": []})
W["sensor.t"] = ("unknown", {"svg": "<svg/>"})
dn = blocks.dinner(get, {"tonight": "sensor.t"}, lambda s: 1 / 0)
check("no dinner draws nothing", dn["name"] is None and dn["art"] is None and dn["tomorrow"]["name"] is None)
check("no planned count is None, not 0", dn["planned"] is None)
W["sensor.t"] = ("Nothing planned", {"recipe": None, "planned": 3})
W["sensor.m"] = ("Nothing planned", {"recipe": None})
dn = blocks.dinner(get, {"tonight": "sensor.t", "tomorrow": "sensor.m"}, lambda s: 1 / 0)
check("an empty night has no dish", dn["name"] is None and dn["art"] is None and dn["planned"] == 3 and dn["tomorrow"]["name"] is None)
W["sensor.t"] = ("Nothing planned", {"recipe": None, "planned": 0})
check("no dinners planned is 0", blocks.dinner(get, {"tonight": "sensor.t"}, lambda s: 1 / 0)["planned"] == 0)
W["sensor.t"] = ("Tacos", {"recipe": "tacos", "svg": "x", "planned": 4})
W["sensor.m"] = ("Soup", {})
dn = blocks.dinner(get, {"tonight": "sensor.t", "tomorrow": "sensor.m"}, lambda s: "drawn")
check("a dish keeps its name", dn["name"] == "Tacos" and dn["art"] == "drawn" and dn["tomorrow"]["name"] == "Soup")

# --- drawings
s = svgart.shapes
C = {"a": "#111111"}
one = s('<svg viewBox="0 0 100 50"><g transform="translate(50 25) scale(2)" fill="var(--a)"><rect x="-5" y="-5" width="10" height="10"/></g></svg>', C)
check("group transform and var", one == [{"f": "#111111", "d": [["M", .4, .3], ["L", .6, .3], ["L", .6, .7], ["L", .4, .7], ["Z"]]}])
p = svgart.path("m10 10 h5 v5 l-5 0z m1 1 a2 2 0 011 1")
check("relative, implicit and packed arc flags", [x[0] for x in p[:6]] == ["M", "L", "L", "L", "Z", "M"] and p[5][1:] == [11, 11] and abs(p[-1][-1] - 12) < 1e-9)
half = svgart.path("M0 0 A5 5 0 0 1 10 0")
check("half circle passes over its top", len(half) == 3 and abs(half[1][5] - 5) < 1e-6 and abs(half[1][6] + 5) < 1e-6)
check("smooth curve reflects", svgart.path("M0 0 C1 1 2 2 3 3 S5 5 6 6")[2][1:3] == [4, 4])
check("steam and defs skipped, none is no fill", s('<svg viewBox="0 0 9 9"><defs><rect width="9" height="9"/></defs><path class="a-steam" d="M0 0L9 9"/><path d="M0 0L9 9" fill="none" stroke="#fff"/></svg>', {}) == [{"s": "#fff", "w": round(1 / 9, 4), "d": [["M", 0, 0], ["L", 1, 1]]}])
for bad in (None, 5, "", "<html/>", '<svg viewBox="0 0 0 0"></svg>', "<svg", '<!DOCTYPE x><svg viewBox="0 0 1 1"/>', '<svg viewBox="0 0 1 1"><!DOCTYPE></svg>', '<svg viewBox="0 0 9 9"/>'):
    check(f"no drawing from {str(bad)[:20]!r}", s(bad, {}) is None)

print("failed" if fails else "ok", fails)
sys.exit(1 if fails else 0)
