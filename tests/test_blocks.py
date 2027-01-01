"""Plain-Python checks of blocks.py: python3 tests/test_blocks.py"""
import importlib.util, sys
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

spec = importlib.util.spec_from_file_location("blocks", "custom_components/home_glance/blocks.py")
b = importlib.util.module_from_spec(spec); spec.loader.exec_module(b)
TZ = ZoneInfo("America/New_York")
NOW = datetime(2026, 12, 20, 13, 32, tzinfo=timezone.utc)  # Sun 08:32 local
CFG = {k: f"x.{k}" for k in ("hatch", "night_started", "asleep_history", "wakeups_history", "avg_asleep", "manual", "away_days", "nursery")}
fails = 0
def check(label, cond):
    global fails
    ok = bool(cond)
    fails += not ok
    print(("ok   " if ok else "FAIL ") + label)

def world(**over):
    s = {"hatch": ("idle", {}, NOW - timedelta(minutes=72)), "night_started": ("1969-12-31 19:00:00", {}, NOW),
         "asleep_history": ("668,648,658,724,711,679,713", {}, NOW), "wakeups_history": ("2,1,3,2,2,3,3", {}, NOW),
         "avg_asleep": ("686", {}, NOW), "manual": ("29937152~60~p", {}, NOW), "away_days": ("20261216", {}, NOW), "nursery": ("70.52", {}, NOW)}
    s.update(over)
    return lambda eid: s.get(eid.split(".", 1)[1])

j = b.sleep(world(), CFG, NOW, TZ, None)
check("awake, timer from hatch stop", j["phase"] == "awake" and j["since"].startswith("2026-12-20T12:20"))
check("last night + avg", j["last"] == 713 and j["avg"] == 686)
check("letters end on Sunday morning", "".join(n["d"] for n in j["nights"]) == "MTWTFSS")
check("wakeups aligned", [n["w"] for n in j["nights"]] == [2, 1, 3, 2, 2, 3, 3])
check("nursery 1dp", j["nursery"] == 70.5)
j = b.sleep(world(), CFG, NOW, TZ, NOW - timedelta(minutes=72, seconds=30))
check("restart re-stamp -> no timer", j["phase"] == "awake" and j["since"] is None)
j = b.sleep(world(hatch=("idle", {}, NOW - timedelta(seconds=40))), CFG, NOW, TZ, NOW - timedelta(seconds=50))
check("idle just after restart is awake, not a dropout", j["phase"] == "awake" and j["since"] is None)
H = lambda *r: [(st, NOW - timedelta(minutes=m)) for st, m in r]
# restart re-stamped the live state; the recorder still says the Hatch stopped 178 min ago
rows = H(("playing", 900), ("idle", 178), ("idle", 120))
j = b.sleep(world(hatch=("idle", {}, NOW - timedelta(minutes=120))), CFG, NOW, TZ, NOW - timedelta(minutes=120, seconds=20), rows)
check("awake timer from recorder across a restart", j["phase"] == "awake" and j["since"] == (NOW - timedelta(minutes=178)).isoformat())
# a 5-minute dropout inside a nap does not end it
rows = H(("playing", 100), ("idle", 60), ("playing", 55), ("idle", 30))
check("dropout merged into the nap", b.hatch_spans(rows) == [[NOW - timedelta(minutes=100), NOW - timedelta(minutes=30)]])
j = b.sleep(world(hatch=("idle", {}, NOW - timedelta(minutes=30))), CFG, NOW, TZ, None, rows)
check("awake from the merged end", j["since"] == (NOW - timedelta(minutes=30)).isoformat())
# nap running: since is the run's start, not a re-stamp
rows = H(("idle", 300), ("playing", 40), ("playing", 10))
j = b.sleep(world(hatch=("playing", {}, NOW - timedelta(minutes=10))), CFG, NOW, TZ, NOW - timedelta(minutes=10, seconds=5), rows)
check("nap timer from recorder start", j["phase"] == "nap" and j["since"] == (NOW - timedelta(minutes=40)).isoformat())
# Today's nap: door shut 10:04:35, Hatch on 10:04:41, a trip 10:17:11-10:17:18 → he was left at 10:17:18
T0 = NOW - timedelta(minutes=60)
hrows = [("idle", T0 - timedelta(minutes=30)), ("playing", T0)]
drows = [("on", T0 - timedelta(minutes=9)), ("off", T0 - timedelta(seconds=6)), ("on", T0 + timedelta(minutes=12, seconds=30)), ("off", T0 + timedelta(minutes=12, seconds=37))]
j = b.sleep(world(hatch=("playing", {}, T0)), CFG, NOW, TZ, None, hrows, drows)
check("nap timer from the last settling exit", j["phase"] == "nap" and j["since"] == (T0 + timedelta(minutes=12, seconds=37)).isoformat())
# a visit 40 min in is a wake-up, not settling: the timer stays at the first exit
d2 = drows + [("on", T0 + timedelta(minutes=40)), ("off", T0 + timedelta(minutes=41))]
check("a later visit is not settling", b.settled_at(T0, b.door_opens(d2), "nap") == T0 + timedelta(minutes=12, seconds=37))
# someone still in the room: settling, no timer
check("open door in the chain = settling", b.settled_at(T0, b.door_opens(drows[:3]), "nap") is None)
# a 1 s flicker is chatter
check("door chatter dropped", b.door_opens([("on", T0), ("off", T0 + timedelta(seconds=1))]) == [])
# no door rows: the Hatch start, as before
j = b.sleep(world(hatch=("playing", {}, T0)), CFG, NOW, TZ, None, hrows, None)
check("no door history: Hatch start", j["since"] == T0.isoformat())
# naps: NOW is 08:32 local, so the naps run at N2 = 13:32; a nap this morning 10:04-10:58, settled 10:17
L = lambda h, m, dd=0: (NOW.astimezone(TZ).replace(hour=h, minute=m, second=0, microsecond=0) - timedelta(days=dd)).astimezone(timezone.utc)
hr = [("idle", L(6, 0, 3)), ("playing", L(10, 4)), ("idle", L(10, 58)), ("playing", L(19, 0, 1)), ("idle", L(6, 30))]
dr = [("on", L(10, 17)), ("off", L(10, 17) + timedelta(seconds=7))]
N2 = NOW + timedelta(hours=5)
nb = b.naps_by_day(hr, b.door_opens(dr), "", set(), N2, TZ)
check("naps: 7 days, today last", len(nb) == 7 and nb[-1]["naps"] == [[10 * 60 + 4, 40]])
check("naps: the night is not a nap", all(not d["naps"] for d in nb[:-1]))
# a hand-logged nap yesterday 14:00 for 60, and an away day with nothing
mk = int(L(14, 0, 1).timestamp() // 60)
away_key = (NOW.astimezone(TZ) - timedelta(days=2)).strftime("%Y%m%d")
nb = b.naps_by_day(hr, b.door_opens(dr), f"{mk}~60~p", {away_key}, N2, TZ)
check("naps: logged nap counts", nb[-2]["naps"] == [[14 * 60, 60]])
check("naps: a day with no record is null, not empty", nb[-3]["naps"] is None and nb[-4]["naps"] == [])
check("naps: the feed never says why", all(set(d) == {"d", "naps"} for d in nb))
j = b.sleep(world(hatch=("unavailable", {}, NOW)), CFG, NOW, TZ, None)
check("offline", j["phase"] == "offline" and j["since"] is None)
bed = (NOW - timedelta(hours=2)).astimezone(TZ).strftime("%Y-%m-%d %H:%M:%S")
j = b.sleep(world(hatch=("playing", {}, NOW - timedelta(hours=2)), night_started=(bed, {}, NOW)), CFG, NOW, TZ, None)
check("asleep from bedtime", j["phase"] == "asleep" and j["since"] is not None)
j = b.sleep(world(hatch=("playing", {}, NOW - timedelta(minutes=20))), CFG, NOW, TZ, None)
check("nap without bedtime", j["phase"] == "nap")
j = b.sleep(world(away_days=("20261220", {}, NOW)), CFG, NOW, TZ, None)
check("day with no record: unknown, no timer", j["phase"] == "unknown" and j["since"] is None and j["naps"][-1]["naps"] is None)
check("no word in the feed says who had him", not any(w in repr(j).lower() for w in ("nanny", "away")))
j = b.sleep(world(asleep_history=("unknown", {}, NOW), avg_asleep=("unknown", {}, NOW)), CFG, NOW, TZ, None)
check("unknown buffers -> null, never 0", j["last"] is None and j["avg"] is None and j["nights"] == [])
start = int((NOW - timedelta(minutes=30)).timestamp() // 60)
j = b.sleep(world(manual=(f"{start}~a~p", {}, NOW)), CFG, NOW, TZ, None)
check("running logged nap", j["phase"] == "nap")
check("tone warn above", b.tone(87.5, {"warn_above": 85}) == "warn")
check("tone ok", b.tone(41, {"warn_above": 80}) == "ok")
check("tone state allow-list", b.tone("error", {"warn_not": "docked,charging"}) == "warn" and b.tone("docked", {"warn_not": "docked,charging"}) == "ok")
check("tone none without rules or value", b.tone(5, {}) is None and b.tone(None, {"warn_above": 1}) is None)
g = world()
h = b.house(lambda e: {"c.t": ("heat", {"current_temperature": 70, "temperature": 71}, NOW), "s.o": ("38.84", {}, NOW), "s.a": ("unavailable", {}, NOW)}.get(e),
            {"climate": "c.t", "outside": "s.o", "floors": [[{"l": "Bed", "e": "s.a"}]]}, {"s.o": [1.0, None]})
check("house: inside/goal/mode/outside", h["inside"] == 70 and h["goal"] == 71 and h["mode"] == "heat" and h["outside"] == 38.8)
check("house: unavailable room -> null", h["floors"][0][0]["t"] is None and h["outside_h24"] == [1.0, None])
# --- hand-logged sleep: a week with the Hatch, then two nights away (invented values) ---
def loc(d, h, m=0): return datetime(2026, 12, d, h, m, tzinfo=TZ).astimezone(timezone.utc)
def tok(a, z, *f): return "~".join([str(int(a.timestamp() // 60)), str(int((z - a).total_seconds() // 60)), *f])
HN = [("idle", loc(11, 12))]
for d in range(12, 18): HN += [("playing", loc(d, 19)), ("idle", loc(d + 1, 7))]   # nights ending Sun 13 .. Fri 18
BUF = dict(asleep_history=("601,602,603,604,605,606", {}, loc(18, 7, 2)), wakeups_history=("1,2,3,4,5,6", {}, loc(18, 7, 2)), hatch=("idle", {}, loc(18, 7)))
TWO = tok(loc(18, 21), loc(19, 7), "n", "c2") + "|" + tok(loc(19, 11), loc(19, 12), "p") + "|" + tok(loc(19, 19), loc(20, 7), "n", "w60+20.300+")
j = b.sleep(world(**BUF, manual=(TWO, {}, NOW), away_days=("20261219", {}, NOW)), CFG, NOW, TZ, None, HN)
check("awake since the logged night ended", j["phase"] == "awake" and j["since"] == loc(20, 7).isoformat())
check("logged nights sit on their own mornings", [(n["d"], n["m"], n["w"]) for n in j["nights"]] ==
      [("M", 602, 2), ("T", 603, 3), ("W", 604, 4), ("T", 605, 5), ("F", 606, 6), ("S", 600, 2), ("S", 700, 2)])
check("last and avg count them", j["last"] == 700 and j["avg"] == round((602 + 603 + 604 + 605 + 606 + 600 + 700) / 7))
j = b.sleep(world(**BUF, manual=(TWO, {}, NOW)), CFG, NOW, TZ, None, None)
check("no recorder: the buffer counts back past the logged mornings", "".join(n["d"] for n in j["nights"]) == "MTWTFSS" and j["nights"][4]["m"] == 606 and j["last"] == 700)
j = b.sleep(world(**BUF, manual=("", {}, NOW)), CFG, NOW, TZ, None, HN)
check("nights nobody logged leave their mornings out", "".join(n["d"] for n in j["nights"]) == "MTWTF" and j["last"] == 606 and j["avg"] == 686)
j = b.sleep(world(**BUF, manual=(tok(loc(17, 20), loc(18, 6), "n"), {}, NOW)), CFG, NOW, TZ, None, HN)
check("a logged night supersedes the Hatch night it overlaps, wakes unknown", [(n["m"], n["w"]) for n in j["nights"]][-2:] == [(605, 5), (600, None)] and j["since"] == loc(18, 6).isoformat())
j = b.sleep(world(manual=(tok(loc(20, 7, 40), loc(20, 8, 10), "p"), {}, NOW)), CFG, NOW, TZ, None)
check("a finished logged nap restarts the timer", j["since"] == loc(20, 8, 10).isoformat())
j = b.sleep(world(manual=(tok(loc(20, 8), loc(20, 9), "p"), {}, NOW)), CFG, NOW, TZ, None)
check("a logged end still ahead does not", j["since"] == (NOW - timedelta(minutes=72)).isoformat())
j = b.sleep(world(**BUF, manual=(TWO, {}, NOW), away_days=("20261220", {}, NOW)), CFG, NOW, TZ, None, HN)
check("away day with a logged night this morning: timer runs", j["phase"] == "awake" and j["since"] == loc(20, 7).isoformat())
two = loc(20, 2)
j = b.sleep(world(**BUF, manual=(TWO.rsplit("|", 1)[0] + f"|{int(loc(19, 19).timestamp() // 60)}~a~n", {}, NOW)), CFG, two, TZ, None, HN)
check("during a logged night the newest morning is the one before it", j["phase"] == "asleep" and j["nights"][-1] == {"m": 600, "w": 2, "d": "S"} and len(j["nights"]) == 7)
j = b.sleep(world(**{**BUF, "asleep_history": ("601,602,603,604,605", {}, loc(17, 7, 2)), "wakeups_history": ("1,2,3,4,5", {}, NOW)}, manual=("", {}, NOW)), CFG, loc(18, 7, 1), TZ, None, HN)
check("a night the recap has not written yet does not shift the rest", j["nights"][-1] == {"m": 605, "w": 5, "d": "T"})
sys.exit(1 if fails else 0)
