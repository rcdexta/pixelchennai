"""Live flights without a database: the worker's saved picture restores exactly, what pages were given is never changed
by a later build, and the page's endpoints answer from memory."""

import json
import os
import re
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "postgresql://nobody@127.0.0.1:1/none")

from fastapi.testclient import TestClient  # noqa: E402

from app.flights import api, live  # noqa: E402
from app.main import app  # noqa: E402

T0 = 1796700000.0


def fix(t: float, lon: float, lat: float = 12.99, track: float = 270.0) -> dict:
    """one feed answer: a plane in the air east of the airport, heading west"""
    a = {"hex": "abc123", "flight": "TEST1", "t": "A320", "lat": lat, "lon": lon, "alt_baro": 3000, "gs": 200, "track": track}
    return {"aircraft": [{**a, "seen_pos": 0}]}


def fly(L: live.Live, t: float, n: int, lon: float, lat: float = 12.99, dlon: float = -0.0015, dlat: float = 0.0) -> None:
    for k in range(n):
        L.take(t + 5 * k, fix(t + 5 * k, lon + dlon * k, lat + dlat * k))


def test_a_restored_picture_builds_the_same_answer() -> None:
    L = live.Live()
    fly(L, T0, 40, 80.35)
    L.step(T0 + 200)
    L.published(T0 + 200)
    again = live.Live.restore(json.loads(json.dumps(L.state())))
    fly(L, T0 + 200, 4, 80.29)
    fly(again, T0 + 200, 4, 80.29)
    assert L.step(T0 + 215) == again.step(T0 + 215)


def test_what_pages_were_given_stays() -> None:
    L = live.Live()
    fly(L, T0, 40, 80.35)
    given = L.step(T0 + 200)
    L.published(T0 + 200)
    fly(L, T0 + 200, 6, 80.29, dlon=0.0, dlat=0.0015)  # it turns north
    later = L.step(T0 + 230)
    old = {T["k"]: T for T in given["ac"]}
    kept = 0
    for T in later["ac"]:
        if T["k"] in old:
            was = {round(f[0] + given["t0"], 1): f[1:3] for f in old[T["k"]]["fx"]}
            for f in T["fx"]:
                t = round(f[0] + later["t0"], 1)
                if t <= L.horizon and t in was:
                    assert f[1:3] == was[t]
                    kept += 1
    assert kept > 5


def test_an_unknown_picture_starts_empty() -> None:
    assert live.Live.restore({"v": 0}).tracks == {}


def test_watching_is_said_from_memory() -> None:
    client = TestClient(app)
    api._last["asked"] = 0.0
    assert client.get("/api/flights/watching").json() == {"watching": False}
    assert client.get("/api/flights?sky=1").status_code == 200  # the weather alone: no one watches yet
    assert client.get("/api/flights/watching").json() == {"watching": False}
    r = client.get("/api/flights")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert set(r.json()) == {"served", "answer"}
    assert client.get("/api/flights/watching").json() == {"watching": True}


def test_a_route_is_asked_once_and_shown_on_the_plane() -> None:
    L = live.Live()
    for k in range(40):
        f = fix(T0 + 5 * k, 80.35 - 0.0015 * k)
        f["aircraft"][0]["flight"] = "IGO123  "
        L.take(T0 + 5 * k, f)
    L.step(T0 + 200)
    assert L.wants_route(T0 + 200) == "IGO123"
    L.route("IGO123", ["DEL", "Delhi", "MAA", "Chennai"], T0 + 200)
    assert L.wants_route(T0 + 201) is None
    again = live.Live.restore(json.loads(json.dumps(L.state())))
    ac = again.step(T0 + 215)["ac"]
    assert ac and all(T["route"] == ["DEL", "Delhi", "MAA", "Chennai"] for T in ac)


def test_a_callsign_sent_empty_is_no_callsign() -> None:
    L = live.Live()
    for k in range(40):
        a = fix(T0 + 5 * k, 80.35 - 0.0015 * k)
        a["aircraft"][0]["flight"] = "@@@@@@@@"
        L.take(T0 + 5 * k, a)
    ac = L.step(T0 + 250)["ac"]
    assert ac and all("cs" not in o for o in ac)
    assert L.wants_route(T0 + 250) is None


def test_a_plane_on_the_ground_landed_or_is_leaving() -> None:
    def f(t: float, gs: float, ground: int = 1) -> list:
        return [t, 0, 0, 0 if ground else 300, gs, 0.0, ground]

    landed = [f(0, 140, 0), f(30, 120), f(60, 15), f(90, 12)]
    assert live.way(landed, 90, None) == "arr"
    leaving = [f(0, 0), f(200, 0), f(400, 0), f(430, 6), f(460, 12)]
    assert live.way(leaving, 460, None) == "dep"
    took_off = [f(0, 8), f(30, 10), f(60, 150, 0)]
    assert live.way(took_off, 30, None) == "dep"
    pushed_back = [f(0, 2), f(30, 8)]
    assert live.way(pushed_back, 30, None) == "dep"
    seen_moving = [f(0, 10), f(30, 12)]
    assert live.way(seen_moving, 30, None) == ""
    assert live.way(seen_moving, 30, ["DEL", "New Delhi", "MAA", "Chennai"]) == "arr"
    assert live.way(seen_moving, 30, ["MAA", "Chennai", "HYD", "Hyderabad"]) == "dep"


def test_a_plane_first_seen_taxiing_is_known_by_where_it_goes() -> None:
    R = live._runways()
    r = R[int(live.np.argmin(live._metres(R[:, 0] - live.TERMINALS[0], R[:, 1] - live.TERMINALS[1])))]
    on = lambda u: (r[0] + (live.TERMINALS[0] - r[0]) * u, r[1] + (live.TERMINALS[1] - r[1]) * u)  # noqa: E731
    run = lambda u0, u1: [[k * 30.0, *on(u0 + (u1 - u0) * k / 3), 0, 12, 0.0, 1] for k in range(4)]  # noqa: E731
    assert live.way(run(0.05, 0.6), 30, None) == "arr"  # from the runway to the terminals
    assert live.way(run(0.6, 0.05), 30, None) == "dep"
    assert live.way(run(0.3, 0.3), 30, None) == ""  # standing about: unknown
    assert live.way(run(0.05, 0.6), 30, ["MAA", "Chennai", "HYD", "Hyderabad"]) == "arr"  # where it went beats the route


def test_a_route_that_misses_chennai_is_not_shown_on_a_plane_at_chennai() -> None:
    L = live.Live()
    for k in range(40):
        over = fix(T0 + 5 * k, 80.35 - 0.0015 * k)["aircraft"][0]
        at = {**over, "hex": "def456", "flight": "IGO456", "lat": 12.9825, "lon": 80.1636, "alt_baro": "ground", "gs": 0}
        at["true_heading"] = 90
        L.take(T0 + 5 * k, {"aircraft": [{**over, "flight": "IGO123"}, at]})
    for cs in ("IGO123", "IGO456"):
        L.route(cs, ["DED", "Dehradun", "LKO", "Lucknow"], T0)
    ac = {o["cs"]: o for o in L.step(T0 + 250)["ac"]}
    assert ac["IGO123"]["route"] == ["DED", "Dehradun", "LKO", "Lucknow"]  # flying over: any route may be its own
    assert "route" not in ac["IGO456"]


def test_the_page_preloads_the_flights_script_it_runs() -> None:
    """The sky shows from the first picture: the page preloads flights.js, and the preload is the script viewer.js adds (one download)."""
    page = (Path(__file__).resolve().parent.parent / "web" / "index.html").read_text(encoding="utf-8")
    run = re.search(r'data-flights="([^"]+)"', page)
    assert run and f'<link rel="preload" href="{run[1]}" as="script"' in page
