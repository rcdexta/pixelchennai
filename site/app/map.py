"""Pixel Chennai's own API: the visitor counter and the faults people flag on the map. The map is public: nobody signs in,
so a browser identifies itself with a random id it keeps (localStorage), and only that browser can take its report back."""

import hashlib
import json
import os
import re
import threading
import time
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse, Response
from psycopg import Connection
from pydantic import BaseModel, Field, StringConstraints

from . import log
from .db import pool, tx

router = APIRouter()
SALT = os.environ.get("AGENTCLOUD_APP_URL", "pixel-chennai")  # hashes stay stable per app and say nothing on their own
LIVE_SECONDS = 60
# Under a crowd: a request waits this long for a database connection and then answers from memory, so a slow database
# never ties up the server's threads; the counts are read from the database at most this often.
POOL_WAIT = 2.0
COUNT_EVERY = 10.0
REPORTS_PER_HOUR = 20

MapName = Literal["x", "x6"]
Kind = Literal["Seam", "Sea", "Wrong place", "Looks off", "Other"]
Sid = Annotated[str, StringConstraints(strip_whitespace=True, min_length=8, max_length=64, pattern=r"^[A-Za-z0-9-]+$")]
COLS = (
    "id::text AS id, n, x, y, kind, note, zoom, layer, status, to_char(created_at AT TIME ZONE 'Asia/Kolkata', 'YYYY-MM-DD HH24:MI') AS at"
)


def _hash(value: str) -> str:
    return hashlib.sha256(f"{SALT}|{value}".encode()).hexdigest()[:32]


def _address(request: Request) -> str:
    """AGENTS.md, the visitor's address: X-Real-IP, or the last X-Forwarded-For entry; on a mirror, the socket's peer."""
    real = request.headers.get("x-real-ip")
    if real:
        return real.strip()
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[-1].strip()
    return request.client.host if request.client else "unknown"


# ---------------------------------------------------------------- visitors


class PresenceIn(BaseModel):
    sid: Sid = Field(description="This browser's own random id for the map, from its localStorage")


_presence: tuple[float, dict[str, int] | None] = (0.0, None)
_counting = threading.Lock()


def _counts(conn: Connection[Any]) -> dict[str, int]:
    """The visitor counts, counted at most every ten seconds by each server: a heartbeat arrives from every open map
    twice a minute, and counting the whole table for each would be the first thing to give under a crowd."""
    global _presence
    at, last = _presence
    if last is not None and time.monotonic() - at <= COUNT_EVERY:
        return last
    if not _counting.acquire(blocking=last is None):  # one request counts; the others answer the last count
        assert last is not None
        return last
    try:
        row = conn.execute(
            "SELECT count(*) AS total, count(*) FILTER (WHERE last_seen > now() - make_interval(secs => %s)) AS live FROM visitors",
            (LIVE_SECONDS,),
        ).fetchone()
        assert row is not None
        _presence = (time.monotonic(), {"total": row["total"], "live": row["live"]})
    finally:
        _counting.release()
    return _presence[1] or {"total": 0, "live": 0}


def _wait() -> float:
    """How long a counter request waits for a connection: briefly once there is a last count to fall back on; before
    that (a server just started, its pool still connecting) as long as any request would."""
    return POOL_WAIT if _presence[1] is not None else 10.0


def _last_counts(e: Exception) -> dict[str, int]:
    """With the database slow or away, the last counts stand; before any count, the error is the answer."""
    if _presence[1] is None:
        raise e
    return _presence[1]


@router.get("/api/presence")
def presence() -> dict[str, int]:
    """How many browsers have opened the map in all, and how many are on it now (seen in the last minute)."""
    at, last = _presence
    if last is not None and time.monotonic() - at <= COUNT_EVERY:
        return last
    try:
        with pool.connection(timeout=_wait()) as conn:
            return _counts(conn)
    except Exception as e:  # noqa: BLE001 - the counter is never worth a failed request
        return _last_counts(e)


@router.post("/api/presence")
def heartbeat(body: PresenceIn) -> dict[str, int]:
    """Say this browser is on the map now. Answers the visitor counts: in all, and on the map now."""
    try:
        with pool.connection(timeout=_wait()) as conn:
            # Release the visitor's row lock at the end of the upsert, not after a count and a separate COMMIT.
            conn.autocommit = True
            try:
                conn.execute("INSERT INTO visitors (sid) VALUES (%s) ON CONFLICT (sid) DO UPDATE SET last_seen = now()", (body.sid,))
                return _counts(conn)
            finally:
                conn.autocommit = False
    except Exception as e:  # noqa: BLE001 - a missed heartbeat is made up by the next, thirty seconds on
        return _last_counts(e)


# ---------------------------------------------------------------- reports


class ReportIn(BaseModel):
    x: float = Field(ge=0, lt=2_000_000, description="Where, in the AI layer's pixels across the map")
    y: float = Field(ge=0, lt=2_000_000, description="Where, in the AI layer's pixels down the map")
    kind: Kind = Field(description="What looks wrong: Seam, Sea, Wrong place, Looks off or Other")
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = Field(
        default="", description="What is wrong, in a sentence"
    )
    zoom: float | None = Field(default=None, ge=0, le=1000, description="The map's zoom when it was flagged")
    layer: Literal["ai", "procedural"] = Field(default="ai", description="The layer that was showing")
    sid: Sid = Field(description="This browser's own random id, so it alone can take the report back")


class TakeBack(BaseModel):
    sid: Sid = Field(description="The id of the browser that flagged it")


def _out(row: dict[str, Any]) -> dict[str, Any]:
    return {k: row[k] for k in ("id", "n", "x", "y", "kind", "note", "zoom", "layer", "status", "at")}


@router.post("/api/issues", status_code=201)
def report(request: Request, body: ReportIn, map_: Annotated[MapName, Query(alias="map")] = "x") -> Response:
    """Flag a fault at a spot on the map: a seam, a patch of sea, something in the wrong place, or anything that looks off."""
    address = _hash(_address(request))
    with tx() as conn:
        recent = conn.execute(
            "SELECT count(*) AS c FROM reports WHERE ip_hash = %s AND created_at > now() - interval '1 hour'", (address,)
        ).fetchone()
        if recent is not None and recent["c"] >= REPORTS_PER_HOUR:
            message = "That is a lot of reports for one hour. Please try again later."
            return JSONResponse({"error": {"code": "too_many", "message": message}}, 429)
        row = conn.execute(
            "INSERT INTO reports (map, x, y, kind, note, zoom, layer, sid_hash, ip_hash) "  # noqa: S608 - COLS is a constant
            f"VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING {COLS}",
            (map_, body.x, body.y, body.kind, body.note, body.zoom, body.layer, _hash(body.sid), address),
        ).fetchone()
    assert row is not None
    log.event("report.flagged", f"report:{row['id']}", attrs={"kind": body.kind, "map": map_})
    return JSONResponse(_out(row), 201)


@router.delete("/api/issues/{id}")
def take_back(id: str, body: TakeBack) -> Response:  # noqa: A002 - the path's own name
    """Take back a fault this browser flagged, by its id, while nobody has acted on it yet."""
    if not re.fullmatch(r"[0-9a-f-]{36}", id, re.I):
        return JSONResponse({"error": {"code": "not_found", "message": "No such report."}}, 404)
    with pool.connection() as conn:
        gone = conn.execute("DELETE FROM reports WHERE id = %s AND sid_hash = %s AND status = 'new'", (id, _hash(body.sid))).rowcount
    if not gone:
        return JSONResponse({"error": {"code": "not_found", "message": "No report of this browser's by that id."}}, 404)
    log.event("report.taken_back", f"report:{id}")
    return JSONResponse({"deleted": id})


MINE = 50  # how many of its own reports one browser is shown


def _utc(at: datetime | None) -> str | None:
    """A moment as the page's Date reads it, in UTC."""
    return at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if at else None


@router.post("/api/issues/mine")
def mine(body: TakeBack, map_: Annotated[MapName, Query(alias="map")] = "x") -> Response:
    """This browser's own reports on a map and what became of each, newest first (up to 50); never anyone else's. The
    id comes in the body, so it stays out of addresses and logs, and an id that flagged nothing answers an empty list.
    Each has the report (id, n, x, y, kind, note, at) and its outcome: waiting (not looked at yet), working, redrawn,
    no_fault, skipped (left for a person) or failed; with what the map saw, when it finished (done_at) and the square
    it looked at (x0, y0, x1, y1, AI-layer pixels), all null while it waits. Times are UTC."""
    with pool.connection() as conn:
        rows = conn.execute(
            "SELECT r.id::text AS id, r.n, r.x, r.y, r.kind, r.note, r.created_at AS at, "
            "d.status AS outcome, d.what, d.done_at, d.x0, d.y0, d.x1, d.y1 "
            "FROM reports r LEFT JOIN redraws d ON d.report_id = r.id "
            "WHERE r.sid_hash = %s AND r.map = %s ORDER BY r.created_at DESC LIMIT %s",
            (_hash(body.sid), map_, MINE),
        ).fetchall()
    out = [r | {"outcome": r["outcome"] or "waiting", "at": _utc(r["at"]), "done_at": _utc(r["done_at"])} for r in rows]
    return JSONResponse(out, headers={"Cache-Control": "no-store"})


# ---------------------------------------------------------------- self-repair (app/redraw.py)


@router.get("/api/repairs")
def repairs() -> list[dict[str, Any]]:
    """What the map did by itself with the faults people flagged, newest first (up to 100): the square it looked at
    (AI-layer pixels), whether it redrew it, found no fault, or left it for a person, and what it saw."""
    with pool.connection() as conn:
        rows = conn.execute(
            "SELECT n, status, what, x0, y0, x1, y1, to_char(coalesce(done_at, created_at) AT TIME ZONE 'Asia/Kolkata', "
            "'YYYY-MM-DD HH24:MI') AS at FROM redraws ORDER BY n DESC LIMIT 100"
        ).fetchall()
    return [dict(r) for r in rows]


@router.get("/api/repairs/hole")
def repair_hole(box: Annotated[str, Query(pattern=r"^\d{1,4}(,\d{1,4}){3}$")]) -> Response:
    """What self-repair would repaint for a fault the vision model boxed as box=ymin,xmin,ymax,xmax (0 to 1000 of the
    2048 px square): the hole in the square's pixels [x0, y0, x1, y1] and the whole percent the painter is told, which
    are the same rectangle. 404 when the box isn't one it repaints (empty, or in the square's outer edge): such a fault
    is left for a person. It reads nothing and paints nothing."""
    from .redraw import _percent, hole  # here, so the web process loads the image libraries only when asked

    h = hole([int(n) for n in box.split(",")])
    if h is None:
        return JSONResponse({"error": {"code": "no_hole", "message": "Nothing would be repainted: left for a person."}}, 404)
    return JSONResponse({"hole": list(h), "told": _percent(h)})


_patches: tuple[float, str] = (0.0, "[]")
_reading = threading.Lock()


def patches() -> str:
    """The squares redrawn so far as JSON [[x0, y0, x1, y1, n], ...], for the page: it asks for the tiles under them
    afresh (tiles are otherwise kept by browsers for a year). The page never waits on the database: it answers with
    what is in memory, and when that is over a minute old one thread reads it again behind it. A quiet database takes
    a second or more to wake and connect, and the page used to wait that out (slow-route on GET /<x>)."""
    if time.monotonic() - _patches[0] > 60 and not pool.closed and _reading.acquire(blocking=False):
        try:  # closed: starting, or a test with no database
            threading.Thread(target=_read_patches, daemon=True).start()
        except Exception as e:  # noqa: BLE001 - no thread to release it, so release it here; the page still opens
            _reading.release()
            log.warn("couldn't start reading the redrawn squares", error=str(e))
    return _patches[1]


def stop_reading() -> None:
    """At shutdown, before the pool closes: wait up to ten seconds for a read of the redrawn squares in flight, so it
    isn't cut off under it. A closed pool starts no new read."""
    if _reading.acquire(timeout=10):
        _reading.release()


def _read_patches() -> None:
    """Read the redrawn squares into memory; with the database away, the last answer stands."""
    global _patches
    try:
        with pool.connection(timeout=10) as conn:
            rows = conn.execute("SELECT x0, y0, x1, y1, n FROM redraws WHERE status = 'redrawn' ORDER BY n DESC LIMIT 400").fetchall()
        _patches = (time.monotonic(), json.dumps([[r["x0"], r["y0"], r["x1"], r["y1"], r["n"]] for r in rows], separators=(",", ":")))
    except Exception as e:  # noqa: BLE001 - the page must still open
        log.warn("couldn't read the redrawn squares", error=str(e))
        _patches = (time.monotonic() - 50, _patches[1])  # try again in ten seconds
    finally:
        _reading.release()
