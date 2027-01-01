# Home Glance

A small Home Assistant integration that serves a JSON snapshot of entities you choose, for Home Screen widgets.

It starts empty. Nothing is set in YAML and no entity is built in: every card is added in the integration's options.

## Install

1. In HACS, add this repository as a custom repository (type: Integration) and download **Home Glance**.
2. Restart Home Assistant.
3. Settings → Devices & services → Add integration → **Home Glance**.

## Arrange cards: the Glance panel

Home Glance adds a **Glance** page to the sidebar (admins only). It draws your three widgets side by side with live values:

- **S / M / L** shows what each widget displays at that size: small holds 1 tile, medium 2, large a row of 3 chips over 4 tiles. Cards that don't fit wait, faded, under the widget.
- **Drag** a card between widgets, onto the shelf, or before another card. On a phone, tap a card and pick its widget in the sheet.
- **The shelf** holds cards that are on no widget (widget `Off`): kept, but not sent in the feed.
- **Tap a card** to edit its entity, attribute, subtract, label, widget, shape (**Tile** or **Chip**) and order. **+** adds a card.
- Nothing changes until you press **Save**.

## Add cards in Configure

The same cards can also be edited in Settings → Devices & services → Home Glance → **Configure**.

- **Card from one entity:** a key, an entity, and optionally an attribute (for example `current_temperature`) and a label.
- **Card that counts entities:** a key, several entities and the state to count (for example lights that are `on`). Entities that cannot be read are left out of both numbers; if none can be read, the card is sent as unavailable.
- **Edit a card** and **Remove cards** work the same way.

The key is the name the widget reads: lowercase letters, digits and `_`.

**Widget** (1, 2 or 3, or 0 for off) says which Home Glance widget shows the card. Stack the three widgets in an iOS Smart Stack to swipe between them. **Shape** is `tile` (a square with a drawing) or `chip` (a small pill in the large widget's top row).

## The feed

`GET /api/home_glance/feed.json`

```json
{
  "at": "2026-12-20T02:20:28+00:00",
  "cards": {
    "inside": { "label": "Inside", "value": 71.2, "unit": null, "available": true, "changed": "…", "page": 1, "shape": "chip" },
    "lights": { "label": "Lights", "value": 1, "of": 2, "available": true, "page": 1, "shape": "tile" }
  },
  "pages": { "1": ["inside", "lights"], "2": [], "3": [] }
}
```

Numeric states come back as numbers. Entity IDs are never included, and cards set to off are left out. Each page lists its cards in order; a widget shows its first chip-shaped cards in the top row and its tile-shaped cards below.

## Turn it on and off

- **Pause:** turn off the **Home Glance Feed** switch. The feed answers `503` with no data, and the switch keeps its state across restarts.
- **Stop:** disable the integration. The feed answers `404`.

## Security

The feed and the pictures have no login, because a widget has nowhere safe to keep one. Since v0.6.4 they answer **only the devices you list**, and nobody until you list one:

- The list is `devices` and `proxy` in the `lights` block (below), the same one the light buttons use.
- The request must arrive through the reverse proxy at `proxy`, on the same machine as Home Assistant, such as the Tailscale app's own HTTPS address. The proxy must replace `X-Forwarded-For`, as Tailscale Serve does.
- Everything else gets `403`: Home Assistant Cloud, the local network, and other devices on your tailnet.
- `home_glance/light_refusals` (admin) lists the last refusals and why.

**Upgrading from v0.6.3 or earlier:** list your devices first, or your widgets stop updating. A Tailscale Serve path on another machine no longer works. Whoever holds an unlocked listed device can read the feed.

## v0.4: display hints, sparklines and blocks

Each card can also carry `icon` (a Phosphor name), `min`/`max` (the meter's scale), `warn_above`/`warn_below`/`warn_not` (the feed sends `tone: "ok" | "warn"`, or `null` when there is no value), and `spark_days` (7 or 30: daily means from recorder statistics, `null` for a missing day). Set them with the `home_glance/save` websocket command; the panel keeps them when it saves.

Two optional blocks are set with `home_glance/save_blocks` and appear at the top level of the feed:

- the sleep block, under any name you choose (the feed sends it under the same name; it is the one with a `hatch`): a sleep phase (`awake`/`nap`/`asleep`/`unknown`/`offline`), when it began (`null` when unknown, e.g. a state re-stamped by a restart), last night, the 7-night average and up to 7 nights, read from ring-buffer helpers. Entity ids live in the options, never in code.
- `house`: thermostat reading/goal/mode, outside, and rooms per floor, each with 24 hourly means (`h24`).

No entity id is ever sent in the feed. Tests: `python3 tests/test_blocks.py`.

## v0.6: dinner, lake, vacuum, disks and light buttons

More optional blocks for `home_glance/save_blocks`. Each appears at the top level of the feed under its own name.

- `dinner` `{tonight, tomorrow}`: a dish and tomorrow's. If the sensor has an `svg` attribute, it is sent as plain shapes (`art`) a widget can draw. A `planned` attribute is sent as the count of dinners planned. A null `recipe` attribute marks an empty night, so its state is not taken for a dish.
- `lake` `{level, full}`: the level now, 30 daily means and 52 weekly means.
- `vacuum` `{area, minutes, filter, brush, side, battery, last}` and `disks` `[{l, e}]`.
- `lights` `{groups: [{k, l, e, season?}], devices, proxy}`: which groups are on. `season` is `["MM-DD", "MM-DD"]`; outside it the group is not sent.

- `pictures` `{name: "/media/...png"}`: serves up to 8 listed PNG or JPEG files at `/api/home_glance/picture/<name>`, to the listed devices only, shrunk to 640 px. Only files below `/media`. These are not in the feed.

`home_glance/save_card` `{card}` adds one card, or replaces the one with its key.

**Light buttons.** `POST /api/home_glance/lights` with `{"group": "<k>", "on": true}`, or `{"group": "all", "on": false}`, switches a listed group. It has no login, so it is strict:

- It is **off** until you turn on the **Light buttons** switch.
- The request must come through the reverse proxy whose address is `proxy` (such as Tailscale Serve on the same machine), from one address in `devices`. A header sent straight to Home Assistant's port is refused, and so is Home Assistant Cloud.
- Requests from web pages are refused. Only light groups in the list can be switched.
- Each press is written to the logbook. `home_glance/light_refusals` (admin) lists the last refusals and why.
- `proxy` must be a proxy that replaces `X-Forwarded-For`, as Tailscale Serve does. Do not list one that passes on what the caller sent. Whoever holds an unlocked listed device can press the buttons.

Tests: `python3 tests/test_blocks.py` and `python3 tests/test_v060.py`.
