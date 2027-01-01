"""What home_glance/save_blocks accepts. Needs voluptuous: pip install voluptuous, then python3 tests/test_save_blocks.py"""
import importlib
import pathlib
import sys
import types
from unittest.mock import MagicMock

import voluptuous as vol

for name in ("homeassistant", "homeassistant.components", "homeassistant.config_entries", "homeassistant.core"):
    sys.modules[name] = MagicMock()
HERE = pathlib.Path(__file__).resolve().parent.parent / "custom_components" / "home_glance"
pkg = types.ModuleType("home_glance")
pkg.__path__ = [str(HERE)]
sys.modules["home_glance"] = pkg
sys.modules["home_glance.view"] = MagicMock()
ws = importlib.import_module("home_glance.websocket")

bad = 0


def check(label, ok):
    global bad
    bad += not ok
    print("ok  " if ok else "FAIL", label)


def refused(raw, saved=None):
    try:
        ws.clean_blocks(raw, saved or {})
    except vol.Invalid:
        return True
    return False


SLEEP = {"hatch": "media_player.h", "door": "binary_sensor.d"}
LAKE = {"level": "sensor.l", "full": 795}
check("any name holds the sleep block", ws.clean_blocks({"baby": SLEEP}, {}) == {"baby": SLEEP})
check("saving another block keeps it", ws.clean_blocks({"lake": LAKE}, {"baby": SLEEP})["baby"] == SLEEP)
check("null removes it", ws.clean_blocks({"baby": None}, {"baby": SLEEP, "lake": LAKE}) == {"lake": LAKE})
check("renaming in one call", ws.clean_blocks({"baby": None, "kid": SLEEP}, {"baby": SLEEP}) == {"kid": SLEEP})
check("a second sleep block is refused", refused({"kid": SLEEP}, {"baby": SLEEP}))
check("a sleep block needs its hatch", refused({"baby": {"door": "binary_sensor.d"}}))
check("an unknown entity key is refused", refused({"baby": {**SLEEP, "x": "sensor.x"}}))
check("a name the feed uses is refused", refused({"cards": SLEEP}))
check("a malformed name is refused", refused({"Not a key": SLEEP}))
check("a named block keeps its own rules", refused({"lake": {"level": "sensor.l"}}))
sys.exit(1 if bad else 0)
