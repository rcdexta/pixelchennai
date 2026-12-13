"""Pixel Chennai: the public map (web/dist in production), its visitor counter and fault reports, and health, all on one port."""

import asyncio
import mimetypes
import os
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.gzip import GZipMiddleware
from starlette.types import Receive, Scope, Send

from . import log, memories, search
from .db import pool
from .flights.api import router as flights_router
from .map import patches, stop_reading
from .map import router as map_router
from .memories import router as memories_router
from .search import router as search_router
from .tile_proof import router as tile_proof_router

UI = Path("web/dist")
mimetypes.add_type("application/xml", ".dzi")  # the map's tile descriptors
mimetypes.add_type("image/webp", ".webp")  # the production image doesn't know these two, and answered octet-stream
mimetypes.add_type("font/woff2", ".woff2")


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    pool.open(wait=False)  # health answers at once; the pool connects in the background
    patches()  # the redrawn squares start loading now, so the first page already carries them
    memories.refresh()  # and the shown memories, so the first visitor to turn them on finds them ready
    search.warm()  # and the search proof agentcloud.toml's check asks for (app/search.py)
    yield
    stop_reading()  # a read still running finishes before its pool closes (a read of the memories isn't waited for)
    pool.close()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

ALREADY_COMPRESSED = (".webp", ".woff2", ".png", ".jpg", ".jpeg", ".gif", ".avif", ".ico")


class Gzip(GZipMiddleware):
    """gzip for what compresses (the search index goes from 850 KB to about 240 KB; also the page, scripts, styles and
    JSON answers of 1 KB or more). Pictures and fonts are compressed already, so they pass through untouched."""

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["path"].lower().endswith(ALREADY_COMPRESSED):
            await self.app(scope, receive, send)
        else:
            await super().__call__(scope, receive, send)


app.add_middleware(Gzip, minimum_size=1024, compresslevel=5)  # 5, not 9: a third of the processor time, a few percent larger


def _ours(request: Request) -> bool:
    """SEC-6: a change comes from this app's own pages. A browser says where a request came from (Origin, or
    Sec-Fetch-Site when it sends no Origin), and agent.cloud isn't a public suffix, so a sibling app's page is
    "same-site" and its requests carry this app's cookies. Anything from another origin is refused; a request with
    neither header (an agent, curl, a server) isn't a browser and passes on to the session check."""
    origin = request.headers.get("origin")
    if origin:
        parsed = urlsplit(origin)
        return bool(parsed.scheme and parsed.netloc) and parsed.netloc == request.headers.get("host", "")
    site = request.headers.get("sec-fetch-site")
    return site in (None, "same-origin", "none")


@app.middleware("http")
async def guard(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
    # Changes need a JSON body. Apps on agent.cloud share a site, so a neighbour's page could post a plain form here
    # with this app's cookies; a JSON body would need a CORS preflight, which this app never grants. OAuth's token and
    # revoke requests are forms by their standard, and read no cookie: only the code, verifier or token they carry count.
    # An agent's own client may say where it runs (claude.ai does) on the paths that read no cookie (AMCP-2).
    unsafe = request.method not in ("GET", "HEAD", "OPTIONS")
    host = request.headers.get("host", "")
    if host.startswith("www.") and not unsafe:  # the map lives at the bare domain: one address, one visitor id per browser
        query = f"?{request.url.query}" if request.url.query else ""
        response: Response = RedirectResponse(f"https://{host[4:]}{request.url.path}{query}", 301)
    elif unsafe and not _ours(request):
        response = JSONResponse({"error": {"code": "cross_origin", "message": "Changes come from this app\u2019s own pages."}}, 403)
    elif unsafe and not request.headers.get("content-type", "").startswith("application/json"):
        refusal = {"code": "json_required", "message": "Send a JSON body (Content-Type: application/json)."}
        response = JSONResponse({"error": refusal}, 415)
    else:
        try:
            response = await call_next(request)
        except Exception as e:  # noqa: BLE001 - logged once here, with its stack in a field, and answered without it
            route = request.scope.get("route")
            log.error("request failed", exc=e, method=request.method, path=getattr(route, "path", "?"))
            response = JSONResponse({"error": {"code": "internal", "message": "Something went wrong."}}, 500)
    response.headers["X-Content-Type-Options"] = "nosniff"
    # A browser that has opened the map once comes back over HTTPS on its own for half a year, whatever link it was given:
    # agent.cloud's port 80 answers 404 with no redirect (agc-feedback#382). Browsers ignore this header over plain HTTP.
    response.headers["Strict-Transport-Security"] = "max-age=15552000"
    if response.headers.get("content-type", "").startswith("text/html"):
        response.headers["Content-Security-Policy"] = "frame-ancestors 'none'"
    cache = _cache_for(request, response)
    if cache:
        response.headers["Cache-Control"] = cache
    return response


YEAR = "public, max-age=31536000, immutable"
PICTURES = (".webp", ".png", ".ico", ".svg", ".jpg", ".jpeg")


def _cache_for(request: Request, response: Response) -> str | None:
    """How long a browser may keep one of the map's own files. A file asked for with ?v=N never changes under that address
    (the page bumps N when it does), and nor does a font, so both are kept for a year and repeat visits skip them. The page
    itself is checked every time, so a new release shows at once. The API's answers are left alone."""
    path = request.url.path
    if request.method not in ("GET", "HEAD") or response.status_code != 200 or path == "/api" or path.startswith("/api/"):
        return None
    if response.headers.get("content-type", "").startswith("text/html"):
        return "no-cache"  # also every unknown path, which answers the page
    if "v" in request.query_params or path.endswith(".woff2"):
        return YEAR
    if path.endswith(PICTURES):
        return "public, max-age=86400"  # place pictures, the locator, icons: a day
    return "public, max-age=300"  # the map's data and tile descriptors: five minutes


# Health answers as soon as the server can serve, without touching the database: agent.cloud asks every 2 seconds.
@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


# The map's own API: the visitor counter and the faults people flag (app/map.py). The map is public: nobody signs in.
app.include_router(map_router)
app.include_router(memories_router)  # memories pinned to the map (app/memories.py)
app.include_router(search_router)  # the page's own search, run on the server for its check (app/search.py)
app.include_router(tile_proof_router)
app.include_router(flights_router)  # live flights over the airport (app/flights)


# Only for agent.cloud's conformance suite: an error and a slow request, to prove logging and graceful shutdown.
if os.environ.get("AGENTCLOUD_CONFORMANCE") == "1":

    @app.get("/api/debug/error")
    def debug_error() -> None:
        raise RuntimeError("a deliberate failure, for the conformance suite")

    @app.get("/api/debug/slow")
    async def debug_slow(ms: int = 0) -> dict[str, bool]:
        log.info("slow request started")
        await asyncio.sleep(min(ms, 10_000) / 1000)
        return {"ok": True}


@app.exception_handler(StarletteHTTPException)
async def http_error(_: Request, e: StarletteHTTPException) -> Response:
    return JSONResponse({"error": {"code": "http", "message": str(e.detail)}}, e.status_code)


@app.exception_handler(RequestValidationError)
async def bad_request(_: Request, e: RequestValidationError) -> Response:
    # A body that isn't JSON or doesn't fit its model: 400 in this app's error shape, naming the first problem.
    first = next(iter(e.errors()), None)
    if first is None:
        return JSONResponse({"error": {"code": "bad_request", "message": "The request isn't valid."}}, 400)
    field = "" if first["type"] == "json_invalid" else ".".join(str(p) for p in first["loc"][1:])
    return JSONResponse({"error": {"code": "bad_request", "message": f"{field}: {first['msg']}" if field else first["msg"]}}, 400)


# The UI: its built files, and any other path is a page of it (it routes on the client).
if (UI / "assets").is_dir():  # the map page bundles no scripts, so a build may make no assets folder
    app.mount("/assets", StaticFiles(directory=UI / "assets"), name="assets")


# Admin-looking paths: the map has no page there, so a scanner's /admin gets 404, never the map page (admin-route-answers).
NOT_PAGES = {"admin", "internal", "debug", "_debug", "manage", "dashboard"}


@app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)  # the viewer asks HEAD first for the AI layer
def page(path: str) -> Response:
    if path.startswith("api/") or path == "api":
        raise HTTPException(404, "No such API route.")
    if path.split("/", 1)[0] in NOT_PAGES:
        raise HTTPException(404, "Nothing here.")
    file = UI / path
    if path and path != "index.html" and file.is_file() and UI.resolve() in file.resolve().parents:
        return FileResponse(file)
    if not (UI / "index.html").is_file():
        return JSONResponse({"error": {"code": "no_ui", "message": "The UI isn't built: run npm run build."}}, 404)
    # The page carries the squares self-repair has redrawn, so the viewer asks for the tiles under them afresh.
    html = (UI / "index.html").read_text(encoding="utf-8")
    return Response(html.replace(' data-tv="', f" data-patches='{patches()}' data-tv=\"", 1), media_type="text/html")
