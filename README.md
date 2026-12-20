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
- **Card that counts entities:** a key, several entities and the state to count (for example lights that are `on`).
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

The feed needs no login, so anything that can reach Home Assistant can read it. Share it only on a network you trust, for example with Tailscale Serve on that one path:

```
tailscale serve --bg --set-path /widget http://<home-assistant-ip>:8123/api/home_glance
```

The feed is then at `https://<machine>.<tailnet>.ts.net/widget/feed.json`, reachable only from your tailnet. Leave out anything you would not want readable on your local network.

## v0.4: display hints, sparklines and blocks

Each card can also carry `icon` (a Phosphor name), `min`/`max` (the meter's scale), `warn_above`/`warn_below`/`warn_not` (the feed sends `tone: "ok" | "warn"`, or `null` when there is no value), and `spark_days` (7 or 30: daily means from recorder statistics, `null` for a missing day). Set them with the `home_glance/save` websocket command; the panel keeps them when it saves.

Two optional blocks are set with `home_glance/save_blocks` and appear at the top level of the feed:

- `joel`: a sleep phase (`awake`/`nap`/`asleep`/`nanny`/`offline`), when it began (`null` when unknown, e.g. a state re-stamped by a restart), last night, the 7-night average and up to 7 nights, read from ring-buffer helpers. Entity ids live in the options, never in code.
- `house`: thermostat reading/goal/mode, outside, and rooms per floor, each with 24 hourly means (`h24`).

No entity id is ever sent in the feed. Tests: `python3 tests/test_blocks.py`.
