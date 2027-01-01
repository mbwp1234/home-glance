"""Pure functions behind the feed's extra blocks. No Home Assistant imports, so they test with plain Python.

`get(entity_id)` returns (state, attributes, last_changed) or None.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

UNAVAILABLE = ("unavailable", "unknown")
DAYS = "MTWTFSS"  # Monday first, as datetime.weekday()

Getter = Callable[[str], "tuple[str, dict, datetime] | None"]


def num(raw: Any) -> float | None:
    """A number, or None. A missing reading never becomes 0."""
    if raw is None or isinstance(raw, bool):
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    return value if value == value else None  # NaN


def csv_ints(raw: Any) -> list[int]:
    """Ring-buffer text: keep only plain integers (the helper reads 'unknown' before its first write)."""
    return [int(p) for p in str(raw or "").split(",") if re.match(r"^[0-9]+$", p.strip() or "x")]


def tone(value: Any, card: dict[str, Any]) -> str | None:
    """'warn' or 'ok' from the card's rules; None when there is no value to judge."""
    rules = ("warn_above", "warn_below", "warn_not")
    if not any(card.get(r) not in (None, "", []) for r in rules):
        return None
    if value is None or value == "":
        return None
    n = num(value)
    above, below = num(card.get("warn_above")), num(card.get("warn_below"))
    if n is not None and above is not None and n > above:
        return "warn"
    if n is not None and below is not None and n < below:
        return "warn"
    allowed = card.get("warn_not")
    if allowed:
        names = allowed if isinstance(allowed, list) else str(allowed).split(",")
        names = [s.strip().lower() for s in names if s.strip()]
        if names and n is None and str(value).strip().lower() not in names:
            return "warn"
    return "ok"


def _local(dt: datetime, tz: timezone) -> datetime:
    return dt.astimezone(tz)


def _is_night_hour(hour: int) -> bool:
    return hour >= 18 or hour < 5


def hatch_spans(rows: list[tuple[str, datetime]], merge: timedelta = timedelta(minutes=20)) -> list[list]:
    """Playing runs from recorder rows (state, changed), oldest first; a gap under `merge` joins two runs.
    The same rule as the card's psNurserySessions merge_gap_min. An open run has end None.
    A restart writes a second row of the same state: it is not a change, so it neither ends nor starts a run."""
    out: list[list] = []
    for i, (state, at) in enumerate(rows):
        if state != "playing" or (i and rows[i - 1][0] == "playing"):
            continue
        end = next((t for st, t in rows[i + 1:] if st != "playing"), None)
        if out and out[-1][1] is not None and at - out[-1][1] < merge:
            out[-1][1] = end
        else:
            out.append([at, end])
    return out


# The card's settling rules (psNurserySessions): nap / night.
EXIT_WINDOW = {"nap": timedelta(minutes=25), "asleep": timedelta(minutes=30)}
SETTLE_MAX = {"nap": timedelta(minutes=30), "asleep": timedelta(minutes=60)}
DOOR_MIN = timedelta(seconds=2)


def door_opens(rows: list[tuple[str, datetime]]) -> list[tuple[datetime, datetime | None]]:
    """Door-open spans (from, to) from recorder rows, oldest first; to is None while it stands open.
    A closed flicker under 2 s is chatter (door_min_sec) and dropped."""
    out = []
    for i, (state, at) in enumerate(rows):
        if state != "on" or (i and rows[i - 1][0] == "on"):
            continue
        to = next((t for st, t in rows[i + 1:] if st != "on"), None)
        if to is not None and to - at < DOOR_MIN:
            continue
        out.append((at, to))
    return out


def settled_at(start: datetime, opens: list, kind: str) -> datetime | None:
    """When he was LEFT ALONE: the close of the last door visit that chains off the previous one's close
    within the exit window, capped by settle_max from the start. An open straddling the start counts,
    clamped to it. None while a chained visit still stands open: settling is in progress."""
    win, cap = EXIT_WINDOW[kind], SETTLE_MAX[kind]
    settled = quiet = start
    for frm, to in opens:
        if to is not None and to <= start:
            continue
        frm = max(frm, start)
        if frm - quiet > win or frm - start > cap:
            break
        if to is None:
            return None
        settled = quiet = to
    return settled



def manual_sessions(raw: Any, tz) -> list[dict[str, Any]]:
    """The hand-logged sessions, in store order: `start~dur[~n|p][~w<off>+<awake>.<off>+...][~c<n>[+]]` joined by `|`,
    start in epoch minutes, dur in minutes or `a` while running, the later fields read by prefix.
    `wakes` is None when nobody noted any: not known is not zero."""
    out = []
    for part in str(raw or "").split("|"):
        bits = part.split("~")
        if len(bits) < 2 or not bits[0].isdigit() or not (bits[1] == "a" or bits[1].isdigit()):
            continue
        start = datetime.fromtimestamp(int(bits[0]) * 60, timezone.utc)
        night = "n" in bits[2:] or ("p" not in bits[2:] and _is_night_hour(_local(start, tz).hour))
        wakes, up = None, 0
        for f in bits[2:]:
            if f[:1] == "c" and f[1:].rstrip("+").isdigit() and wakes is None:
                wakes = int(f[1:].rstrip("+"))
            elif f[:1] == "w" and f[1:]:
                seen = f[1:].split(".")
                wakes = len(seen)
                up = sum(int(x.split("+")[1]) for x in seen if "+" in x and x.split("+")[1].isdigit())
        out.append({"start": start, "end": None if bits[1] == "a" else start + timedelta(minutes=int(bits[1])),
                    "night": night, "wakes": wakes, "up": up})
    return out


NIGHT_MIN = timedelta(hours=3)         # the morning recap's floor for a night


def night_rows(asleep: list[int], wakes: list[int], written: datetime | None, spans: list, covered: bool,
               logged: list[dict[str, Any]], anchor: Any, tz) -> list[dict[str, Any]]:
    """The nights of the last 7 mornings up to `anchor`, oldest first, as {date, m, w}. A morning nobody recorded is absent.

    The recap appends one buffer entry per Hatch night and none for a hand-logged one, so an entry's place in the buffer
    is not its date. The Hatch's own history dates them, paired from the newest back. Without that history they count
    back from `anchor` over the mornings no hand-logged night holds. A hand-logged night supersedes a Hatch night it overlaps."""
    by_hand = [x for x in logged if x["night"] and x["end"] is not None]
    # A night the recap has not written yet has no entry to pair with.
    ended = [(a, z) for a, z in spans if z is not None and z - a >= NIGHT_MIN and _is_night_hour(_local(a, tz).hour)
             and (written is None or z <= written)]
    taken = {_local(x["end"], tz).date() for x in by_hand}
    rows = []
    day = anchor
    for i in range(1, len(asleep) + 1):
        w = wakes[-i] if i <= len(wakes) else None  # both buffers end on the same night
        if ended or covered:
            if i > len(ended):
                break
            a, z = ended[-i]
            if any(x["start"] < z and x["end"] > a for x in by_hand):
                continue
            date = _local(z, tz).date()
        else:
            while day in taken:
                day -= timedelta(days=1)
            date, day = day, day - timedelta(days=1)
        rows.append({"date": date, "m": asleep[-i], "w": w})
    for x in by_hand:
        m = int((x["end"] - x["start"]).total_seconds() // 60) - x["up"]
        rows.append({"date": _local(x["end"], tz).date(), "m": max(0, m), "w": x["wakes"], "hand": True})
    rows = [r for r in rows if anchor - timedelta(days=7) < r["date"] <= anchor]
    return sorted(rows, key=lambda r: r["date"])[-7:]


NAP_MERGE = timedelta(minutes=5)       # the card's nap merge_gap_min
NAP_MIN = timedelta(minutes=8)         # nap min_session_min


def naps_by_day(rows: list | None, opens: list | None, manual: str, away: set[str], now: datetime, tz, days: int = 7) -> list[dict[str, Any]]:
    """The last `days` days, oldest first, today last: each day's naps as [start minute of the day, asleep minutes].
    A nap is a Hatch session starting between 05:00 and 18:00 (the card's night_after_hour), runs joined across a
    gap under 5 min, dropped under 8 min unless still running; asleep runs from when they left him (settled_at).
    A hand-logged nap (`start~dur~p`, start in epoch minutes, dur `a` while running) supersedes a Hatch nap it overlaps.
    A day nobody kept a record of has `naps: None`, never an empty list: none is not zero. The feed does not say why."""
    today = _local(now, tz).date()
    first = today - timedelta(days=days - 1)
    found: list[tuple[datetime, datetime | None, datetime | None]] = []  # start, settled, end
    for start, end in (hatch_spans(sorted(rows, key=lambda r: r[1]), NAP_MERGE) if rows else []):
        loc = _local(start, tz)
        if _is_night_hour(loc.hour) or loc.date() < first:
            continue
        if end is not None and end - start < NAP_MIN:
            continue
        settled = settled_at(start, opens, "nap") if opens is not None else start
        found.append((start, settled, end))
    logged = [(x["start"], x["start"], x["end"]) for x in manual_sessions(manual, tz)
              if not x["night"] and _local(x["start"], tz).date() >= first]
    for ls, _x, le in logged:
        found = [f for f in found if not (f[0] < (le or now) and (f[2] or now) > ls)]
    out = []
    for i in range(days):
        d = first + timedelta(days=i)
        key = d.strftime("%Y%m%d")
        items = []
        for start, settled, end in sorted(found + logged):
            loc = _local(start, tz)
            if loc.date() != d:
                continue
            asleep = None if settled is None else max(0, int(((end or now) - settled).total_seconds() // 60))
            items.append([loc.hour * 60 + loc.minute, asleep])
        out.append({"d": DAYS[d.weekday()], "naps": None if key in away and not items else items})
    return out


NAMED_BLOCKS = ("house", "dinner", "lake", "vacuum", "disks", "lights", "pictures")
FEED_KEYS = ("at", "cards", "pages")


def sleep_key(extra: dict[str, Any]) -> str | None:
    """The name the sleep block is saved and sent under. The options choose it, so the code names nobody."""
    return next((k for k, v in extra.items() if k not in NAMED_BLOCKS and k not in FEED_KEYS and isinstance(v, dict) and v.get("hatch")), None)


def sleep(get: Getter, cfg: dict[str, str], now: datetime, tz, started_at: datetime | None, history: list | None = None, door: list | None = None) -> dict[str, Any]:
    """Phase, timer start, last night, average and the last 7 nights. Rules: the ios-widgets-v2 handoff, section 3.2."""

    def st(key: str):
        eid = cfg.get(key)
        return get(eid) if eid else None

    def iso(dt: datetime | None) -> str | None:
        return dt.astimezone(timezone.utc).isoformat() if dt else None

    today = _local(now, tz)

    # Bedtime of the current night, trusted only while sane.
    bedtime = None
    ns = st("night_started")
    if ns and ns[0] not in UNAVAILABLE:
        try:
            b = datetime.fromisoformat(ns[0])
            b = b.replace(tzinfo=tz) if b.tzinfo is None else b
            if b.year > 1990 and b <= now and now - b < timedelta(hours=16):
                bedtime = b
        except ValueError:
            bedtime = None

    phase, since = "awake", None

    # (1) A hand-logged session still running.
    running = None
    man = st("manual")
    logged = manual_sessions(man[0], tz) if man and man[0] not in UNAVAILABLE else []
    for x in logged:
        if x["end"] is None:
            running = ("asleep" if x["night"] else "nap", x["start"])
    finished = [x for x in logged if x["end"] is not None and x["end"] <= now]
    # Sleep logged today, a night that ended this morning included, says who had him: the timer may run.
    logged_today = any(_local(t, tz).date() == today.date() for x in logged for t in (x["start"], x["end"]) if t and t <= now)

    away = st("away_days")
    unrecorded = bool(away and today.strftime("%Y%m%d") in str(away[0]).split("|"))
    hatch = st("hatch")
    spans = hatch_spans(history) if history else []

    if running:
        phase, since = running
    elif unrecorded and not logged_today:
        phase, since = "unknown", None
    elif hatch is None or hatch[0] in UNAVAILABLE:
        phase, since = "offline", None
    else:
        state, _attrs, changed = hatch
        restamped = started_at is not None and abs((changed - started_at).total_seconds()) < 180
        # idle for under 2 min is a dropout, unless that "change" is only the restart re-stamp
        playing = state == "playing" or (not restamped and (now - changed) < timedelta(minutes=2))
        # The recorder knows when the Hatch really stopped or started, also across a restart; the live state only knows its last stamp.
        open_start = spans[-1][0] if spans and spans[-1][1] is None else None
        # A Hatch run overlapped by a hand-logged session played to an empty room: the log supersedes it.
        last_end = next((e for a, e in reversed(spans) if e is not None and not any(x["start"] < e and x["end"] > a for x in finished)), None)
        opens = door_opens(door) if door else None
        if playing and bedtime:
            phase, since = "asleep", bedtime
        elif playing:
            phase, since = "nap", open_start or (None if restamped else changed)
        if playing and since is not None and opens is not None:
            # The dashboard's timer runs from when they left him, not from the Hatch: same here.
            since = settled_at(since, opens, phase)
        if not playing:
            # He woke when the Hatch stopped or when a hand-logged sleep ended, whichever came last. With no word on the
            # Hatch there is no telling which that is.
            stopped = last_end or (None if spans or restamped else changed)
            ends = [x["end"] for x in finished]
            phase, since = "awake", max([stopped, *ends]) if stopped else max(ends, default=None) if spans or history else None

    asleep_hist = csv_ints(st("asleep_history")[0] if st("asleep_history") else "")[-7:]
    wake_hist = csv_ints(st("wakeups_history")[0] if st("wakeups_history") else "")[-7:]
    # The newest morning there can be: today's, or, during a running night, the one before it started.
    anchor = today.date()
    if phase == "asleep":
        began = running[1] if running else bedtime
        anchor = (_local(began, tz) - timedelta(hours=5)).date()
    covered = bool(history) and history[0][1] <= now - timedelta(days=7)
    hist = st("asleep_history")
    rows = night_rows(asleep_hist, wake_hist, hist[2] if hist else None, spans, covered, finished, anchor, tz)
    nights = [{"m": r["m"], "w": r["w"], "d": DAYS[r["date"].weekday()]} for r in rows]

    avg = st("avg_asleep")
    usual = num(avg[0]) if avg else None
    if any(r.get("hand") for r in rows):  # the sensor averages the Hatch's nights only
        usual = sum(r["m"] for r in rows) / len(rows)
    nursery = st("nursery")
    nv = num(nursery[0]) if nursery else None
    return {
        "phase": phase,
        "since": iso(since),
        "last": rows[-1]["m"] if rows else None,
        "avg": int(round(usual)) if usual is not None else None,
        "nights": nights,
        "nursery": round(nv, 1) if nv is not None else None,
        "naps": naps_by_day(history, door_opens(door) if door else None, man[0] if man and man[0] not in UNAVAILABLE else "",
                            set(str(away[0]).split("|")) if away and away[0] not in UNAVAILABLE else set(), now, tz),
    }


def house(get: Getter, cfg: dict[str, Any], h24: dict[str, list[float | None]]) -> dict[str, Any]:
    """Thermostat, outside, and each room per floor with its last 24 hourly means."""

    def val(eid: str | None, attr: str | None = None) -> float | None:
        s = get(eid) if eid else None
        if s is None or s[0] in UNAVAILABLE:
            return None
        return num(s[1].get(attr) if attr else s[0])

    climate = cfg.get("climate")
    cs = get(climate) if climate else None
    out_id = cfg.get("outside")
    out = val(out_id)
    floors = []
    for floor in cfg.get("floors") or []:
        row = []
        for room in floor:
            t = val(room.get("e"))
            row.append({"l": str(room.get("l", ""))[:10], "t": round(t, 1) if t is not None else None, "h24": h24.get(room.get("e"))})
        floors.append(row)
    inside = val(climate, "current_temperature")
    goal = val(climate, "temperature")
    return {
        "inside": inside,
        "goal": goal,
        "mode": cs[0] if cs and cs[0] not in UNAVAILABLE else None,
        "outside": round(out, 1) if out is not None else None,
        "outside_h24": h24.get(out_id) if out_id else None,
        "floors": floors,
    }


# --- 0.6.0: dinner, lake, vacuum, disks, lights ---------------------------------------------------

def _state(get: Getter, eid: str | None) -> str | None:
    s = get(eid) if eid else None
    return None if s is None or s[0] in UNAVAILABLE or s[0] == "" else s[0]


def _attrs(get: Getter, eid: str | None) -> dict[str, Any]:
    s = get(eid) if eid else None
    return s[1] if s else {}


def _text(raw: Any, limit: int = 80) -> str | None:
    return str(raw)[:limit] if raw not in (None, "", *UNAVAILABLE) else None


def _dish(get: Getter, eid: str | None, attrs: dict[str, Any]) -> str | None:
    """The dish's name. An empty night has words for a state ("Nothing planned") and a null `recipe`: that is no dish."""
    if "recipe" in attrs and not attrs["recipe"]:
        return None
    return _text(_state(get, eid))


def dinner(get: Getter, cfg: dict[str, Any], art: Callable[[Any], Any]) -> dict[str, Any]:
    """Tonight's dish with its drawing, and tomorrow's. `art` turns the sensor's SVG into shapes, or None."""
    a, b = _attrs(get, cfg.get("tonight")), _attrs(get, cfg.get("tomorrow"))
    name = _dish(get, cfg.get("tonight"), a)
    return {
        "name": name,
        "short": _text(a.get("short")),
        "time": _text(a.get("time"), 20),
        "cooked": a.get("cooked") is True,
        "planned": num(a.get("planned")),
        "art": art(a.get("svg")) if name else None,
        "tomorrow": {"name": _dish(get, cfg.get("tomorrow"), b), "short": _text(b.get("short")), "time": _text(b.get("time"), 20)},
    }


def weekly(series: list[Any] | None) -> list[float | None]:
    """Means of whole weeks, oldest first, ending with the newest day. A week with no reading stays None."""
    out: list[float | None] = []
    days = list(series or [])
    for end in range(len(days), 6, -7):
        got = [x for x in days[end - 7:end] if x is not None]
        out.append(round(sum(got) / len(got), 2) if got else None)
    return out[::-1]


def lake(get: Getter, cfg: dict[str, Any], daily: list[Any] | None) -> dict[str, Any]:
    """The level now, and its daily means for a month and weekly means for a year."""
    now = num(_state(get, cfg.get("level")))
    return {"now": round(now, 2) if now is not None else None, "full": num(cfg.get("full")),
            "month": list(daily or [])[-30:], "year": weekly(daily)}


def vacuum(get: Getter, cfg: dict[str, Any]) -> dict[str, Any]:
    """Numbers of the vacuum's page. Each is None when its sensor says nothing."""
    out: dict[str, Any] = {k: num(_state(get, cfg.get(k))) for k in VACUUM_NUMBERS}
    out["last"] = _state(get, cfg.get("last"))
    return out


VACUUM_NUMBERS = ("area", "minutes", "filter", "brush", "side", "battery")


def disks(get: Getter, cfg: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each disk's percent used, with the free and total size the server reports."""
    out = []
    for d in cfg:
        a, pct = _attrs(get, d.get("e")), num(_state(get, d.get("e")))
        out.append({"l": d.get("l"), "pct": round(pct, 1) if pct is not None else None,
                    "free": _text(a.get("free_size"), 16), "total": _text(a.get("total_size"), 16)})
    return out


def in_season(season: Any, today: Any) -> bool:
    """`season` is ["MM-DD", "MM-DD"], both days included; it may run over New Year. None: all year."""
    if not season:
        return True
    a, b, now = season[0], season[1], today.strftime("%m-%d")
    return a <= now <= b if a <= b else now >= a or now <= b


def lights(get: Getter, cfg: dict[str, Any], today: Any, control: bool) -> dict[str, Any]:
    """The light groups that are in season. `on` is None when the group does not answer."""
    groups = []
    for g in cfg.get("groups") or []:
        if not in_season(g.get("season"), today):
            continue
        s = _state(get, g.get("e"))
        groups.append({"k": g["k"], "l": g["l"], "on": s == "on" if s in ("on", "off") else None, **({"season": True} if g.get("season") else {})})
    return {"groups": groups, "control": control}


def read_refusal(cfg: dict[str, Any] | None, peer: str | None, headers: Any, cloud: bool) -> str | None:
    """Why this request may not read the feed or a picture, or None when it may. `cfg` is the `lights` block.

    `peer` is the address of the socket itself, never one from a header. Only the reverse proxy on this machine may
    speak for a device, since anyone who reaches the port directly could write any header. Tailscale Serve sets
    X-Forwarded-For itself and drops what the caller sent. Nothing listed means nobody may.
    """
    if not cfg or not cfg.get("devices") or not cfg.get("proxy"):
        return "not set up"
    if cloud:
        return "cloud"
    if peer != cfg["proxy"]:
        return "not through the proxy"
    seen = headers.getall("X-Forwarded-For", [])
    if len(seen) != 1 or seen[0].strip() not in cfg["devices"]:
        return "device"
    return None


def light_refusal(cfg: dict[str, Any] | None, enabled: bool, peer: str | None, headers: Any, cloud: bool) -> str | None:
    """Why this request may not switch a light, or None when it may: read_refusal(), and stricter."""
    if not enabled:
        return "off"
    if not cfg or not cfg.get("groups"):
        return "not set up"
    if why := read_refusal(cfg, peer, headers, cloud):
        return why
    # A web page open on the right device must not be able to send this either.
    if any(h in headers for h in ("Origin", "Sec-Fetch-Site", "Sec-Fetch-Mode")):
        return "browser"
    if headers.get("Content-Type", "").split(";")[0].strip().lower() != "application/json":
        return "content type"
    return None


def light_order(cfg: dict[str, Any], body: Any, today: Any) -> tuple[list[str], bool] | None:
    """(entities, on) of a well-formed order: one known group on or off, or all of them off. Else None."""
    if not isinstance(body, dict) or set(body) != {"group", "on"} or not isinstance(body["on"], bool) or not isinstance(body["group"], str):
        return None
    shown = [g for g in cfg.get("groups") or [] if in_season(g.get("season"), today)]
    if body["group"] == "all":
        return ([g["e"] for g in shown], False) if shown and not body["on"] else None
    hit = [g["e"] for g in shown if g["k"] == body["group"]]
    return (hit, body["on"]) if hit else None
