"""The page's live flights (web/public/flights.js): the worker's latest answer (run.py saves it in flights_live), and
whether anyone watches, which the worker asks every 10 s so it knows how often to save.

GET /api/flights reads the row at most once in CACHE_S per process, and answers from memory when the database is slow, so
a crowd costs one query in CACHE_S. ?sky=1 (a page with the planes off, asking only for the weather) does not count as
watching. GET /api/flights/watching touches no database: it says whether this process was asked
for flights in the last WATCH_S, so the worker's asking never wakes the database."""

import json
import time

from fastapi import APIRouter
from fastapi.responses import Response

from .. import log
from ..db import pool

router = APIRouter()
CACHE_S, WATCH_S, POOL_WAIT = 3.0, 150.0, 2.0
_last = {"read": 0.0, "asked": 0.0, "answer": '{"t0":0,"built":0,"ac":[]}'}


@router.get("/api/flights")
def flights(sky: bool = False) -> Response:
    """{"served": the server's clock, unix s, "answer": what to play (live.Live.answer)}; never cached by the browser"""
    now = time.time()
    if not sky:
        _last["asked"] = now
    if now - _last["read"] >= CACHE_S:
        _last["read"] = now
        try:
            with pool.connection(timeout=POOL_WAIT) as conn:
                row = conn.execute("SELECT answer FROM flights_live WHERE id = 1").fetchone()
            if row:
                _last["answer"] = row["answer"]
        except Exception as e:  # noqa: BLE001 - the last answer read is worth more than a failed request
            log.warn("flights: answered from memory", error=str(e))
    body = f'{{"served":{json.dumps(round(time.time(), 2))},"answer":{_last["answer"]}}}'
    return Response(body, media_type="application/json", headers={"Cache-Control": "no-store"})


@router.get("/api/flights/watching")
def watching() -> dict[str, bool]:
    return {"watching": time.time() - _last["asked"] < WATCH_S}
