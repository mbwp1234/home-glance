"""GET /api/home_glance/picture/<name>: a picture that an admin listed by name. No login: only the listed devices, like the feed."""

from __future__ import annotations

from functools import lru_cache
from http import HTTPStatus
import io
from pathlib import Path

from aiohttp import web
from PIL import Image

from homeassistant.components.http import HomeAssistantView
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant

from .const import CONF_BLOCKS, DOMAIN, PICTURE_URL
from .view import KEY_HASS, refused

MAX_BYTES = 4_000_000
MAX_SIDE = 640  # a widget has little memory, and draws a picture small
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


@lru_cache(maxsize=8)
def _shrink(path: Path, _changed: int) -> bytes:
    with Image.open(path) as im:
        im.thumbnail((MAX_SIDE, MAX_SIDE))
        out = io.BytesIO()
        im.convert("RGBA").save(out, "PNG", optimize=True)
    return out.getvalue()


def small(listed: str) -> bytes | None:
    """The listed picture as a small PNG. None if it is missing or no picture."""
    path = find(listed)
    try:
        return _shrink(path, path.stat().st_mtime_ns) if path else None
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return None


class HomeGlancePictureView(HomeAssistantView):
    """Only names in the `pictures` block answer. A name is never used as a path."""

    url = PICTURE_URL
    name = "api:home_glance:picture"
    requires_auth = False

    async def get(self, request: web.Request, key: str) -> web.StreamResponse:
        hass: HomeAssistant = request.app[KEY_HASS]
        entry = next((e for e in hass.config_entries.async_entries(DOMAIN) if e.state is ConfigEntryState.LOADED), None)
        if entry is not None and refused(hass, entry, request, "picture"):
            return web.Response(status=HTTPStatus.FORBIDDEN, headers={"Cache-Control": "no-store"})
        if entry is None or entry.runtime_data.paused:
            return web.Response(status=HTTPStatus.NOT_FOUND)
        listed = ((entry.options.get(CONF_BLOCKS) or {}).get("pictures") or {}).get(key)
        body = await hass.async_add_executor_job(small, listed) if listed else None
        if body is None:
            return web.Response(status=HTTPStatus.NOT_FOUND)
        return web.Response(body=body, content_type="image/png", headers={"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"})
