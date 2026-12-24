"""GET /api/home_glance/picture/<name>: a picture that an admin listed by name. No login, like the feed."""

from __future__ import annotations

from http import HTTPStatus
from pathlib import Path

from aiohttp import web

from homeassistant.components.http import HomeAssistantView
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant

from .const import CONF_BLOCKS, DOMAIN, PICTURE_URL
from .view import KEY_HASS

MAX_BYTES = 2_000_000
HEADS = (b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff")


def find(listed: str, base: Path = Path("/media")) -> Path | None:
    """The file, if it really is a small PNG or JPEG that lies below /media (links followed)."""
    try:
        path = Path(listed).resolve(strict=True)
        if not path.is_relative_to(base.resolve()) or not path.is_file() or path.stat().st_size > MAX_BYTES:
            return None
        with path.open("rb") as f:
            return path if f.read(8).startswith(HEADS) else None
    except OSError:
        return None


class HomeGlancePictureView(HomeAssistantView):
    """Only names in the `pictures` block answer. A name is never used as a path."""

    url = PICTURE_URL
    name = "api:home_glance:picture"
    requires_auth = False

    async def get(self, request: web.Request, key: str) -> web.StreamResponse:
        hass: HomeAssistant = request.app[KEY_HASS]
        entry = next((e for e in hass.config_entries.async_entries(DOMAIN) if e.state is ConfigEntryState.LOADED), None)
        if entry is None or entry.runtime_data.paused:
            return web.Response(status=HTTPStatus.NOT_FOUND)
        listed = ((entry.options.get(CONF_BLOCKS) or {}).get("pictures") or {}).get(key)
        path = await hass.async_add_executor_job(find, listed) if listed else None
        if path is None:
            return web.Response(status=HTTPStatus.NOT_FOUND)
        return web.FileResponse(path, headers={"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"})
