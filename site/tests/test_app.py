"""The map app's own tests that need no database: health, the rules every change follows, and report bodies checked
before any query runs. The routes' database behaviour is proven by agentcloud.toml's checks (agc check)."""

import os
from pathlib import Path
from typing import Any

import pytest

os.environ.setdefault("DATABASE_URL", "postgresql://nobody@127.0.0.1:1/none")

from fastapi.testclient import TestClient  # noqa: E402

from app import main  # noqa: E402
from app.main import app  # noqa: E402

client = TestClient(app)
SID = "browser-abcdefgh"


def test_health_answers_without_the_database() -> None:
    assert client.get("/api/health").json() == {"status": "ok"}


def test_changes_need_a_json_body() -> None:
    assert client.post("/api/issues", content="x=1", headers={"content-type": "text/plain"}).status_code == 415


def test_a_change_from_another_site_is_refused() -> None:
    r = client.post("/api/presence", json={"sid": SID}, headers={"origin": "https://elsewhere.example"})
    assert r.status_code == 403


def test_a_spot_off_the_map_answers_400_before_any_query() -> None:
    r = client.post("/api/issues", json={"x": -1, "y": 5, "kind": "Seam", "sid": SID})
    assert r.status_code == 400 and r.json()["error"]["code"] == "bad_request"


def test_an_unknown_kind_is_refused() -> None:
    assert client.post("/api/issues", json={"x": 1, "y": 1, "kind": "Spam", "sid": SID}).status_code == 400


def test_a_browser_id_that_does_not_fit_is_refused() -> None:
    assert client.post("/api/presence", json={"sid": "short"}).status_code == 400


def test_the_hole_self_repair_would_repaint_is_shown_and_none_without_a_box() -> None:
    r = client.get("/api/repairs/hole?box=300,400,600,500")
    assert r.status_code == 200 and [round(r.json()["told"][k] * 2048 / 100) for k in "ltrb"] == r.json()["hole"]
    assert client.get("/api/repairs/hole?box=0,0,0,0").status_code == 404
    assert client.get("/api/repairs/hole?box=nonsense").status_code == 400


def test_taking_back_a_malformed_id_is_404_without_a_query() -> None:
    assert client.request("DELETE", "/api/issues/not-a-uuid", json={"sid": SID}).status_code == 404


def test_admin_looking_paths_answer_404_not_the_map_page() -> None:
    for path in ("/admin", "/internal", "/debug", "/_debug", "/manage", "/dashboard", "/admin/users"):
        r = client.get(path)
        assert r.status_code == 404 and r.json()["error"]["code"] == "http", path


def test_unknown_api_paths_answer_json_404() -> None:
    r = client.get("/api/nothing-here")
    assert r.status_code == 404 and r.json()["error"]


def test_every_answer_asks_the_browser_to_stay_on_https() -> None:
    assert client.get("/api/health").headers["strict-transport-security"] == "max-age=15552000"


def test_text_answers_are_gzipped_and_pictures_are_not(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "search_x6.json").write_text('{"streets": [' + ", ".join(['"Anna Salai"'] * 400) + "]}")
    (tmp_path / "minimap_x6.webp").write_bytes(b"RIFF" + bytes(4000))
    monkeypatch.setattr(main, "UI", tmp_path)
    text = client.get("/search_x6.json", headers={"accept-encoding": "gzip"})
    assert text.status_code == 200 and text.headers["content-encoding"] == "gzip" and text.json()["streets"][0] == "Anna Salai"
    assert int(text.headers["content-length"]) < 1000
    picture = client.get("/minimap_x6.webp", headers={"accept-encoding": "gzip"})
    assert picture.status_code == 200 and "content-encoding" not in picture.headers
    assert "content-encoding" not in client.get("/search_x6.json", headers={"accept-encoding": "identity"}).headers


def test_versioned_files_and_fonts_are_kept_for_a_year_and_the_page_is_always_checked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name, body in {"viewer.js": "x = 1", "index.html": "<!doctype html><title>map</title>", "viewer_x6.json": "{}"}.items():
        (tmp_path / name).write_text(body)
    (tmp_path / "fonts").mkdir()
    (tmp_path / "fonts" / "latin.woff2").write_bytes(b"wOF2")
    (tmp_path / "minimap_x6.webp").write_bytes(b"RIFF")
    monkeypatch.setattr(main, "UI", tmp_path)
    year = "public, max-age=31536000, immutable"
    assert client.get("/viewer.js?v=21").headers["cache-control"] == year
    assert client.get("/fonts/latin.woff2").headers["cache-control"] == year
    assert client.get("/viewer.js").headers["cache-control"] == "public, max-age=300"  # no version: it may change
    assert client.get("/viewer_x6.json").headers["cache-control"] == "public, max-age=300"
    assert client.get("/minimap_x6.webp").headers["cache-control"] == "public, max-age=86400"
    assert client.get("/").headers["cache-control"] == "no-cache"
    assert client.get("/?v=9").headers["cache-control"] == "no-cache"  # a version on the page's own address changes nothing
    assert client.get("/some/unknown/page").headers["cache-control"] == "no-cache"
    assert "cache-control" not in client.get("/api/health").headers


def test_pictures_and_fonts_say_what_they_are(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "minimap_x6.webp").write_bytes(b"RIFF")
    (tmp_path / "latin.woff2").write_bytes(b"wOF2")
    monkeypatch.setattr(main, "UI", tmp_path)
    assert client.get("/minimap_x6.webp").headers["content-type"] == "image/webp"
    assert client.get("/latin.woff2").headers["content-type"] == "font/woff2"


def test_the_page_tells_the_viewer_which_squares_were_redrawn(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "index.html").write_text('<!doctype html><script src="/viewer.js" data-tv="2" data-bg="#000"></script>')
    monkeypatch.setattr(main, "UI", tmp_path)
    monkeypatch.setattr(main, "patches", lambda: "[[0,0,2048,2048,3]]")
    for path in ("/", "/index.html", "/some/page"):
        assert "data-patches='[[0,0,2048,2048,3]]' data-tv=\"2\"" in client.get(path).text


def test_the_page_never_waits_on_a_slow_database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import threading
    from contextlib import contextmanager

    from app import map as m

    awake = threading.Event()  # the database answers only once the test says so

    class Slow:
        closed = False

        @contextmanager
        def connection(self, **_: Any) -> Any:
            awake.wait(10)  # a database waking from sleep, and a new connection to it
            yield self

        def execute(self, *_: Any) -> "Slow":
            return self

        def fetchall(self) -> list[dict[str, int]]:
            return [{"x0": 0, "y0": 0, "x1": 2048, "y1": 2048, "n": 3}]

    (tmp_path / "index.html").write_text('<!doctype html><script src="/viewer.js" data-tv="2"></script>')
    monkeypatch.setattr(main, "UI", tmp_path)
    monkeypatch.setattr(m, "pool", Slow())
    monkeypatch.setattr(m, "_patches", (0.0, "[]"))
    assert "data-patches='[]'" in client.get("/").text  # answered from memory while the database still sleeps
    stopping = threading.Thread(target=m.stop_reading)
    stopping.start()
    stopping.join(0.2)
    assert stopping.is_alive()  # shutdown waits for the read in flight before the pool closes
    awake.set()
    stopping.join(10)
    assert not stopping.is_alive()  # the read behind it landed, and the next page carries it
    assert "data-patches='[[0,0,2048,2048,3]]'" in client.get("/").text


def test_the_page_opens_when_no_thread_can_start_to_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    from app import map as m

    class NoThread:
        def __init__(self, **_: Any) -> None:
            pass

        def start(self) -> None:
            raise RuntimeError("can't start new thread")

    (tmp_path / "index.html").write_text('<!doctype html><script src="/viewer.js" data-tv="2"></script>')
    monkeypatch.setattr(main, "UI", tmp_path)
    monkeypatch.setattr(m, "pool", SimpleNamespace(closed=False))
    monkeypatch.setattr(m, "threading", SimpleNamespace(Thread=NoThread))
    monkeypatch.setattr(m, "_patches", (0.0, "[[0,0,2048,2048,3]]"))
    page = client.get("/")
    assert page.status_code == 200 and "data-patches='[[0,0,2048,2048,3]]'" in page.text  # the last squares stand
    assert m._reading.acquire(blocking=False)  # and the next page may try again
    m._reading.release()


def test_visitor_counts_are_counted_once_per_window_and_survive_a_slow_database(monkeypatch: Any) -> None:
    from app import map as m

    class Conn:
        asked = 0

        def execute(self, *_: Any) -> "Conn":
            Conn.asked += 1
            return self

        def fetchone(self) -> dict[str, int]:
            return {"total": 7, "live": 3}

    monkeypatch.setattr(m, "_presence", (0.0, None))
    assert m._counts(Conn()) == {"total": 7, "live": 3}  # type: ignore[arg-type]
    assert m._counts(Conn()) == {"total": 7, "live": 3}  # type: ignore[arg-type]
    assert Conn.asked == 1  # the second answer came from memory

    class Away:
        def connection(self, **_: Any) -> Any:
            raise TimeoutError("no connection in time")

    monkeypatch.setattr(m, "pool", Away())
    assert m.heartbeat(m.PresenceIn(sid="browser-0001")) == {"total": 7, "live": 3}  # the last counts stand


@pytest.mark.parametrize("count_fails", [False, True])
def test_heartbeat_commits_before_counting_and_restores_the_pooled_connection(
    monkeypatch: pytest.MonkeyPatch, count_fails: bool
) -> None:
    from contextlib import nullcontext
    from types import SimpleNamespace

    from app import map as m

    committed = set()
    cached = {"total": 7, "live": 3}

    class Conn:
        autocommit = False

        def execute(self, _sql: str, params: tuple[str]) -> None:
            if self.autocommit:  # another connection can see the write before this connection goes back to the pool
                committed.add(params[0])

    conn = Conn()

    def counts(_: Conn) -> dict[str, int]:
        assert SID in committed, "visitor row must already be committed before counting"
        if count_fails:
            raise TimeoutError("count is slow")
        return {"total": 8, "live": 4}

    monkeypatch.setattr(m, "pool", SimpleNamespace(connection=lambda **_: nullcontext(conn)))
    monkeypatch.setattr(m, "_counts", counts)
    monkeypatch.setattr(m, "_presence", (0.0, cached if count_fails else None))
    if count_fails:
        assert m.heartbeat(m.PresenceIn(sid=SID)) == cached
    else:
        assert m.heartbeat(m.PresenceIn(sid=SID)) == {"total": 8, "live": 4}
    assert committed == {SID}
    assert conn.autocommit is False


def test_www_goes_to_the_bare_domain_keeping_the_path_and_query() -> None:
    r = client.get("/?lat=13.05&lng=80.27", headers={"host": "www.pixelchennai.com"}, follow_redirects=False)
    assert r.status_code == 301
    assert r.headers["location"] == "https://pixelchennai.com/?lat=13.05&lng=80.27"


# ---------------------------------------------------------------- "My reports": POST /api/issues/mine

OTHER = "browser-someone-else"


class Reports:
    """A stand-in database for "My reports": each browser's reports as the query returns them (newest first), found by
    the hash, the map and the limit the route asks with."""

    def __init__(self, held: dict[tuple[str, str], list[dict[str, Any]]]) -> None:
        self.held, self.asked = held, []

    def connection(self, **_: Any) -> "Reports":
        return self

    def __enter__(self) -> "Reports":
        return self

    def __exit__(self, *_: object) -> None:
        return None

    def execute(self, sql: str, params: tuple[str, str, int]) -> "Reports":
        self.asked.append((sql, params))
        return self

    def fetchall(self) -> list[dict[str, Any]]:
        browser, map_, limit = self.asked[-1][1]
        return [dict(r) for r in self.held.get((browser, map_), [])][:limit]


def flagged(n: int, note: str, outcome: str | None = None) -> dict[str, Any]:
    """One report as the query returns it: with its redraws row when the map has looked at it, and nulls when not."""
    from datetime import UTC, datetime, timedelta, timezone

    ist = timezone(timedelta(hours=5, minutes=30))
    row = {"id": f"00000000-0000-0000-0000-{n:012d}", "n": n, "x": 5000.0, "y": 6000.0, "kind": "Seam", "note": note}
    row |= {"at": datetime(2026, 11, 19, 22, 10, 5, tzinfo=ist), "outcome": outcome, "what": None, "done_at": None}
    row |= {"x0": None, "y0": None, "x1": None, "y1": None}
    if outcome:
        done = None if outcome == "working" else datetime(2026, 11, 19, 16, 55, tzinfo=UTC)
        row |= {"what": "" if outcome == "working" else "A hard line.", "done_at": done, "x0": 4096, "y0": 5120, "x1": 6144, "y1": 7168}
    return row


def mine(sid: str, map_: str = "x6") -> Any:
    return client.post(f"/api/issues/mine?map={map_}", json={"sid": sid})


def test_a_browser_is_shown_its_own_reports_and_nobody_elses(monkeypatch: pytest.MonkeyPatch) -> None:
    from app import map as m

    db = Reports({(m._hash(SID), "x6"): [flagged(2, "mine, later"), flagged(1, "mine")], (m._hash(OTHER), "x6"): [flagged(3, "theirs")]})
    monkeypatch.setattr(m, "pool", db)
    r = mine(SID)
    assert r.status_code == 200 and [x["note"] for x in r.json()] == ["mine, later", "mine"]
    assert r.headers["cache-control"] == "no-store"  # no browser, proxy or CDN keeps one browser's list
    sql, params = db.asked[-1]
    assert params == (m._hash(SID), "x6", 50) and SID not in sql  # asked by the hash the reports table holds
    assert "r.sid_hash = %s" in sql and "ORDER BY r.created_at DESC LIMIT %s" in sql
    assert [x["note"] for x in mine(OTHER).json()] == ["theirs"]
    assert mine(SID, "x").json() == []  # each map's reports are its own


def test_a_browser_that_flagged_nothing_gets_an_empty_list_not_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    from app import map as m

    monkeypatch.setattr(m, "pool", Reports({(m._hash(SID), "x6"): [flagged(1, "mine")]}))
    r = mine("browser-never-seen")
    assert r.status_code == 200 and r.json() == [] and r.headers["cache-control"] == "no-store"


def test_each_report_says_what_became_of_it(monkeypatch: pytest.MonkeyPatch) -> None:
    from app import map as m

    outcomes = [None, "working", "redrawn", "no_fault", "skipped", "failed"]
    monkeypatch.setattr(m, "pool", Reports({(m._hash(SID), "x6"): [flagged(n, "", o) for n, o in enumerate(outcomes)]}))
    got = mine(SID).json()
    assert [x["outcome"] for x in got] == ["waiting", "working", "redrawn", "no_fault", "skipped", "failed"]
    waiting, working, redrawn = got[0], got[1], got[2]
    assert waiting == {
        "id": "00000000-0000-0000-0000-000000000000", "n": 0, "x": 5000.0, "y": 6000.0, "kind": "Seam", "note": "",
        "at": "2026-11-19T16:40:05Z", "outcome": "waiting", "what": None, "done_at": None, "x0": None, "y0": None, "x1": None, "y1": None,
    }  # fmt: skip
    assert working["done_at"] is None and working["what"] == ""
    assert redrawn["what"] == "A hard line." and redrawn["done_at"] == "2026-11-19T16:55:00Z"  # times are UTC, whatever zone they came in
    assert [redrawn[k] for k in ("x0", "y0", "x1", "y1")] == [4096, 5120, 6144, 7168]


def test_a_browser_is_shown_at_most_fifty_of_its_reports(monkeypatch: pytest.MonkeyPatch) -> None:
    from app import map as m

    monkeypatch.setattr(m, "pool", Reports({(m._hash(SID), "x6"): [flagged(n, "") for n in range(60, 0, -1)]}))
    got = mine(SID).json()
    assert len(got) == 50 and got[0]["n"] == 60  # the newest fifty


def test_a_browser_id_that_does_not_fit_is_refused_before_any_query(monkeypatch: pytest.MonkeyPatch) -> None:
    from app import map as m

    db = Reports({})
    monkeypatch.setattr(m, "pool", db)
    for body in ({"sid": "short"}, {"sid": "has spaces and 'quotes'"}, {"sid": "x" * 65}, {}):
        r = client.post("/api/issues/mine?map=x6", json=body)
        assert r.status_code == 400 and r.json()["error"]["code"] == "bad_request", body
    assert client.post("/api/issues/mine?map=nowhere", json={"sid": SID}).status_code == 400
    assert db.asked == []


def test_the_browser_id_is_never_taken_from_the_address_and_no_route_lists_everyones_reports() -> None:
    assert client.get(f"/api/issues/mine?sid={SID}").status_code == 404  # in an address it would land in logs and caches
    assert client.post(f"/api/issues/mine?sid={SID}", json={}).status_code == 400
    assert client.get("/api/issues").status_code == 404  # the public list an earlier release removed stays removed


def test_the_coarsest_tiles_get_their_address_at_once() -> None:
    """Every page load creates one tile at each coarse level of both layers, and the viewer works out each one's address.
    A whole-map tile covers billions of 4096-pixel cells, most beyond the map's edge: until 1 Dec 2026 the address code
    scanned them all, which held the page for seconds on each load (taps waited up to 5 s on phones)."""
    import json
    import time

    import quickjs

    from app import tile_proof

    page = tile_proof.ViewerScript()
    page.feed((Path("web") / "index.html").read_text(encoding="utf-8"))
    js = (Path("web") / "public" / "viewer.js").read_text(encoding="utf-8")
    ctx = quickjs.Context()
    ctx.set("DATASET", json.dumps(page.dataset))
    ctx.eval(tile_proof.TILE_SOURCE)
    ctx.eval(js[js.index("const CFG = Object.assign(") : js.index("const v = window.viewer =")])
    ctx.set_time_limit(5)  # the old code runs far longer: QuickJS stops it with an error
    t0 = time.monotonic()
    for layer, top in (("ai", 20), ("base", 19)):
        for shift in range(top + 1):  # level `top` (street) down to 0 (the whole map in one tile)
            assert "?v=" in ctx.eval(f'tileUrl("{layer}", {shift}, 0, 0)')
    assert time.monotonic() - t0 < 1.0
