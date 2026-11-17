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


def test_www_goes_to_the_bare_domain_keeping_the_path_and_query() -> None:
    r = client.get("/?lat=13.05&lng=80.27", headers={"host": "www.pixelchennai.com"}, follow_redirects=False)
    assert r.status_code == 301
    assert r.headers["location"] == "https://pixelchennai.com/?lat=13.05&lng=80.27"
