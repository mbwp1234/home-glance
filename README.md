# Home Glance

A small Home Assistant integration that serves a JSON snapshot of entities you choose, for Home Screen widgets.

It starts empty. Nothing is set in YAML and no entity is built in: every card is added in the integration's options.

## Install

1. In HACS, add this repository as a custom repository (type: Integration) and download **Home Glance**.
2. Restart Home Assistant.
3. Settings → Devices & services → Add integration → **Home Glance**.

## Add cards

Settings → Devices & services → Home Glance → **Configure**.

- **Card from one entity:** a key, an entity, and optionally an attribute (for example `current_temperature`) and a label.
- **Card that counts entities:** a key, several entities and the state to count (for example lights that are `on`).
- **Edit a card** and **Remove cards** work the same way.

The key is the name the widget reads: lowercase letters, digits and `_`.

**Widget page** (1, 2 or 3) says which Home Glance widget shows the card. Stack the three widgets in an iOS Smart Stack to swipe between them. Cards show in the order you add them; each widget size shows as many as fit.

## The feed

`GET /api/home_glance/feed.json`

```json
{
  "at": "2026-12-20T02:20:28+00:00",
  "cards": {
    "inside": { "label": "Inside", "value": 71.2, "unit": null, "available": true, "changed": "…" },
    "lights": { "label": "Lights", "value": 1, "of": 2, "available": true }
  },
  "pages": { "1": ["inside", "lights"], "2": [], "3": [] }
}
```

Numeric states come back as numbers. Entity IDs are never included.

## Turn it on and off

- **Pause:** turn off the **Home Glance Feed** switch. The feed answers `503` with no data, and the switch keeps its state across restarts.
- **Stop:** disable the integration. The feed answers `404`.

## Security

The feed needs no login, so anything that can reach Home Assistant can read it. Share it only on a network you trust, for example with Tailscale Serve on that one path:

```
tailscale serve --bg --set-path /widget http://<home-assistant-ip>:8123/api/home_glance
```

The feed is then at `https://<machine>.<tailnet>.ts.net/widget/feed.json`, reachable only from your tailnet. Leave out anything you would not want readable on your local network.
