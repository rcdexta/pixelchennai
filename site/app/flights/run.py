"""Live flights in the worker (worker.py starts watch() on a thread of its own).

The feed is read every POLL_S and built (live.py) every live.EVERY s, in memory. What a build answers is saved for pages
(the flights_live table, served by api.py) once in live.PUBLISH s while someone watches, and once in IDLE_S otherwise, so the
database can sleep while nobody does (rc's choice, 10 Dec 2026). Whether someone watches is asked of the web process every
ASK_S (GET /api/flights/watching on AGENTCLOUD_APP_URL): it answers from memory, so asking never wakes the database.
Without that address (a test, or a laptop with no mirror) every minute counts as watched.

The picture is saved with the answer (at most once in STATE_S, and when the worker stops), so a restart, as at each
release, goes on where the last one stopped. Two workers both read the feed, but one saves: the one that saved last,
till it stops (it lets go on SIGTERM) or has not saved for TAKEOVER_S.

The feed is adsb.fi's open data (opendata.adsb.fi: free for personal and non-commercial use, at most 1 request a second),
40 nautical miles round the airport; the weather, aviationweather.gov's METAR for VOMM every 10 minutes (QNH, for heights);
each flight's route, adsbdb.com's open data, one flight in ROUTE_S at most, kept a week (a page shows it on the plane's card)."""

import json
import math
import os
import socket
import time
import uuid
import zlib
from collections.abc import Callable

import httpx
import psycopg

from .. import log
from ..jobs import connect
from . import live

FEED = "https://opendata.adsb.fi/api/v2/lat/12.99/lon/80.17/dist/40"
METAR = "https://aviationweather.gov/api/data/metar?ids=VOMM&format=json"
ROUTE = "https://api.adsbdb.com/v0/callsign/"  # adsbdb.com's open data: where a flight comes from and goes to
UA = "pixel-map-flights/1.0"  # no person's name or address goes in it
POLL_S, METAR_S, ASK_S, IDLE_S, STATE_S, TAKEOVER_S, ROUTE_S = 5.0, 600.0, 10.0, 1800.0, 300.0, 150.0, 5.0
QUIET_S = 600.0  # s between two log lines about the same failing call

SAVE = """
INSERT INTO flights_live (id, built_at, runner, answer, state, state_at)
VALUES (1, to_timestamp(%(built)s), %(me)s, %(answer)s, %(state)s, CASE WHEN %(state)s::bytea IS NULL THEN NULL ELSE now() END)
ON CONFLICT (id) DO UPDATE SET built_at = EXCLUDED.built_at, runner = EXCLUDED.runner, answer = EXCLUDED.answer,
       state = COALESCE(EXCLUDED.state, flights_live.state), state_at = COALESCE(EXCLUDED.state_at, flights_live.state_at)
 WHERE flights_live.runner = EXCLUDED.runner OR flights_live.runner = ''
    OR flights_live.built_at < now() - make_interval(secs => %(takeover)s)
RETURNING id"""


class Worker:
    def __init__(self) -> None:
        self.me = f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:6]}"
        self.http = httpx.Client(timeout=4.0, headers={"User-Agent": UA})
        self.url = os.environ.get("AGENTCLOUD_APP_URL", "").rstrip("/")
        self.L = live.Live()
        self.watched = not self.url
        self.saved = self.state_saved = -math.inf
        self.said: dict[str, float] = {}

    def say(self, what: str, **kw: object) -> None:
        """one warning per QUIET_S for the same thing"""
        if time.time() - self.said.get(what, -math.inf) >= QUIET_S:
            self.said[what] = time.time()
            log.warn(what, **kw)

    def restore(self) -> None:
        try:
            with connect() as conn:
                row = conn.execute("SELECT state, extract(epoch FROM state_at) AS at FROM flights_live WHERE id = 1").fetchone()
        except psycopg.Error as e:
            self.say("flights: couldn't read the saved picture", error=str(e))
            return
        if row and row["state"] and time.time() - float(row["at"]) < live.KEEP:
            self.L = live.Live.restore(json.loads(zlib.decompress(row["state"])))
            log.info("flights: picture restored", aircraft=len(self.L.tracks))

    def poll(self, now: float) -> None:
        try:
            r = self.http.get(FEED)
            r.raise_for_status()
            self.L.take(now, r.json())
        except (httpx.HTTPError, ValueError) as e:
            self.say("flights: the feed didn't answer", error=str(e))

    def weather(self) -> None:
        try:
            r = self.http.get(METAR)
            r.raise_for_status()
            for m in r.json()[:1]:
                self.L.weather(m)
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as e:
            self.say("flights: no weather report", error=str(e))

    def look_up(self, now: float) -> bool:
        """one flight's route, for the card a page shows when a plane is clicked; False when the service didn't answer"""
        cs = self.L.wants_route(now)
        if not cs:
            return True
        try:
            r = self.http.get(ROUTE + cs)
            if r.status_code == 404:  # a callsign it doesn't know
                self.L.route(cs, None, now)
                return True
            r.raise_for_status()
            o, d = (r.json()["response"]["flightroute"][k] for k in ("origin", "destination"))
            self.L.route(cs, [o["iata_code"], o["municipality"], d["iata_code"], d["municipality"]], now)
            return True
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as e:
            self.say("flights: no route", error=str(e))
            return False

    def ask(self) -> None:
        if not self.url:
            return
        try:
            r = self.http.get(self.url + "/api/flights/watching", timeout=3.0)
            r.raise_for_status()
            self.watched = bool(r.json().get("watching"))
        except (httpx.HTTPError, ValueError, AttributeError) as e:
            self.say("flights: couldn't ask whether anyone watches", error=str(e))

    def save(self, answer: dict, now: float, state: bool) -> bool:
        body = {
            "built": answer["built"],
            "me": self.me,
            "answer": json.dumps(answer, separators=(",", ":")),
            "state": zlib.compress(json.dumps(self.L.state(), separators=(",", ":")).encode(), 6) if state else None,
            "takeover": TAKEOVER_S,
        }
        try:
            with connect() as conn:
                ok = conn.execute(SAVE, body).fetchone() is not None
        except psycopg.Error as e:
            self.say("flights: couldn't save", error=str(e))
            return False
        if ok:
            self.saved = now
            self.state_saved = now if state else self.state_saved
        return ok

    def let_go(self) -> None:
        """on SIGTERM: the picture saved, and the next worker free to save at once"""
        if self.saved == -math.inf:
            return
        try:
            with connect() as conn:
                conn.execute(
                    "UPDATE flights_live SET runner = '', state = %s, state_at = now() WHERE id = 1 AND runner = %s",
                    (zlib.compress(json.dumps(self.L.state(), separators=(",", ":")).encode(), 6), self.me),
                )
        except psycopg.Error as e:
            log.warn("flights: couldn't save the picture on the way out", error=str(e))

    def run(self, stopping: Callable[[], bool]) -> None:
        self.restore()
        due = {"poll": 0.0, "metar": 0.0, "ask": 0.0, "route": 0.0, "build": time.time() + live.EVERY}
        while not stopping():
            now = time.time()
            if now >= due["metar"]:
                self.weather()
                due["metar"] = now + METAR_S
            if now >= due["ask"]:
                self.ask()
                due["ask"] = now + ASK_S
            if now >= due["poll"]:
                self.poll(now)
                due["poll"] = now + POLL_S
            if now >= due["route"]:
                due["route"] = now + (ROUTE_S if self.look_up(now) else 60.0)  # a service that fails is left alone a minute
            if now >= due["build"]:
                due["build"] += live.EVERY * max(1, math.ceil((now - due["build"]) / live.EVERY))
                try:
                    answer = self.L.step(now)
                except Exception as e:  # noqa: BLE001 - one bad build must not stop the flights; the next one starts afresh
                    self.say("flights: a build failed", error=repr(e))
                    continue
                if now >= self.saved + (live.PUBLISH if self.watched else IDLE_S) - 1:
                    if self.save(answer, now, state=now >= self.state_saved + (STATE_S if self.watched else 0)) and self.watched:
                        self.L.published(now)
            time.sleep(max(0.05, min(due.values()) - time.time()))
        self.let_go()


def prune_snapshot() -> None:
    """Keep only the latest snapshot, and expire it after 24 hours without a publish."""
    try:
        with connect() as conn:
            conn.execute("DELETE FROM flights_live WHERE built_at < now() - interval '24 hours'")
    except psycopg.Error as e:
        log.warn("flights: couldn't expire the saved snapshot", error=str(e))


def ready() -> bool:
    """FLIGHTS_LIVE=0 turns live flights off (the page then shows none)"""
    return os.environ.get("FLIGHTS_LIVE", "1") != "0"


def watch(stopping: Callable[[], bool]) -> None:
    Worker().run(stopping)
