"""Serwowanie aplikacji PWA pod /zakupy/ (pliki statyczne, bez danych)."""
from __future__ import annotations

from pathlib import Path

from aiohttp import web

from homeassistant.components.http import HomeAssistantView
from homeassistant.core import HomeAssistant

from .const import APP_URL, VERSION

WWW = Path(__file__).parent / "www"
TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".webmanifest": "application/manifest+json",
    ".png": "image/png",
    ".svg": "image/svg+xml",
}


def _read_files() -> dict[str, tuple[bytes, str]]:
    files: dict[str, tuple[bytes, str]] = {}
    for path in WWW.rglob("*"):
        if path.is_file() and path.suffix in TYPES:
            body = path.read_bytes()
            if path.suffix in (".html", ".js"):
                body = body.replace(b"__VERSION__", VERSION.encode())
            files[path.relative_to(WWW).as_posix()] = (body, TYPES[path.suffix])
    return files


class ZakupyRedirectView(HomeAssistantView):
    url = APP_URL
    name = "zakupy:redirect"
    requires_auth = False

    async def get(self, request: web.Request) -> web.Response:
        raise web.HTTPFound(f"{APP_URL}/")


class ZakupyAppView(HomeAssistantView):
    url = APP_URL + "/{path:.*}"
    name = "zakupy:app"
    requires_auth = False

    def __init__(self, files: dict[str, tuple[bytes, str]]) -> None:
        self._files = files

    async def get(self, request: web.Request, path: str) -> web.Response:
        found = self._files.get(path or "index.html")
        if found is None:
            raise web.HTTPNotFound
        body, ctype = found
        headers = {"Cache-Control": "no-cache"}
        if path == "sw.js":
            headers["Service-Worker-Allowed"] = f"{APP_URL}/"
        return web.Response(body=body, content_type=None, headers={**headers, "Content-Type": ctype})


async def async_register_views(hass: HomeAssistant) -> None:
    files = await hass.async_add_executor_job(_read_files)
    hass.http.register_view(ZakupyRedirectView())
    hass.http.register_view(ZakupyAppView(files))
