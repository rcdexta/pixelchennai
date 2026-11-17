"""Memories: what a visitor may pin, how the worker checks a pending memory (with a stand-in for the vision model), that
nothing is shown without the model's key, and that the shown list is read from the database at most once a minute. The
routes' database behaviour is proven by agentcloud.toml's checks (agc check)."""

import os
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any

import pytest

os.environ.setdefault("DATABASE_URL", "postgresql://nobody@127.0.0.1:1/none")

from fastapi.testclient import TestClient  # noqa: E402

from app import memories as M  # noqa: E402
from app.main import app  # noqa: E402

client = TestClient(app)
REAL_ASK = M._ask
SID = "browser-abcdefgh"
KIND = "My grandfather took me to Marina beach every Sunday evening for sundal."
ABUSIVE = "The people of this street are filthy idiots and should be thrown out."
PHONE = "Best idli in Mylapore, call Ravi on 98400 12345 for orders."


class Conn:
    """A stand-in database: the pending memories, and every write the step makes."""

    def __init__(self, pending: list[dict[str, Any]]) -> None:
        self.pending, self.writes, self.reads = pending, [], 0

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> "Conn":
        if sql.startswith("UPDATE"):
            self.writes.append(params)
        else:
            self.reads += 1
        self.sql = sql
        return self

    def fetchone(self) -> dict[str, Any] | None:
        return self.pending.pop(0) if self.pending else None

    def fetchall(self) -> list[dict[str, Any]]:
        return [{"id": "a", "x": 1.0, "y": 2.0, "text": KIND, "name": "", "year": None}]


def landed() -> None:
    """Wait for the read behind the answer to land."""
    assert M._listing.acquire(timeout=5)
    M._listing.release()


def stand_in(monkeypatch: pytest.MonkeyPatch, pending: list[str]) -> tuple[Conn, list[str]]:
    """Point the step at a stand-in database holding these memories, and at a stand-in model that refuses abuse."""
    conn = Conn([{"id": f"m{i}", "text": text, "name": "", "year": 1990} for i, text in enumerate(pending)])
    asked: list[str] = []

    @contextmanager
    def connect() -> Iterator[Conn]:
        yield conn

    def model(prompt: str) -> dict[str, Any]:
        asked.append(prompt)
        bad = "idiots" in prompt
        return {"show": not bad, "reason": "It insults the people of a street." if bad else "A fond memory."}

    monkeypatch.setattr(M.jobs, "connect", connect)
    monkeypatch.setattr(M, "_ask", model)
    return conn, asked


def test_a_kind_memory_is_shown(monkeypatch: pytest.MonkeyPatch) -> None:
    conn, asked = stand_in(monkeypatch, [KIND])
    assert M.step() is True and not M.step()
    assert conn.writes == [("shown", "", "m0")] and KIND in asked[0]


def test_an_abusive_memory_is_refused_with_the_reason(monkeypatch: pytest.MonkeyPatch) -> None:
    conn, _ = stand_in(monkeypatch, [ABUSIVE])
    assert M.step()
    assert conn.writes == [("refused", "It insults the people of a street.", "m0")]


def test_a_phone_number_email_or_link_is_refused_before_the_model_is_asked(monkeypatch: pytest.MonkeyPatch) -> None:
    others = ["Write to me at ravi.k@example.com about the old tram.", "Photos of the 1985 floods at www.example.org/floods"]
    conn, asked = stand_in(monkeypatch, [PHONE, *others])
    while M.step():
        pass
    assert [w[0] for w in conn.writes] == ["refused"] * 3
    assert [w[1] for w in conn.writes] == ["It has a phone number.", "It has an email address.", "It has a link."]
    assert asked == []


def test_years_and_door_numbers_are_not_phone_numbers(monkeypatch: pytest.MonkeyPatch) -> None:
    conn, asked = stand_in(monkeypatch, ["From 1985-1990 we lived at No. 12, near the tank. Mylapore.In 1991 we moved."])
    M.step()
    assert conn.writes[0][0] == "shown" and len(asked) == 1


def test_nothing_is_checked_or_shown_without_the_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert not M.ready()  # the worker never starts checking
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    assert M.ready()
    monkeypatch.setenv("AGC_RUN", "rehearsal")
    assert not M.ready()  # nor in a rehearsal, which holds production's key
    monkeypatch.delenv("GEMINI_API_KEY")
    conn, _ = stand_in(monkeypatch, [KIND])
    monkeypatch.setattr(M, "_ask", REAL_ASK)
    with pytest.raises(KeyError):  # stepped anyway, the model can't be asked, and the memory stays pending
        M.step()
    assert conn.writes == []


def test_the_shown_list_is_read_at_most_once_a_minute_and_only_shown_ones(monkeypatch: pytest.MonkeyPatch) -> None:
    conn = Conn([])

    class Pool:
        @contextmanager
        def connection(self, **_: Any) -> Iterator[Conn]:
            yield conn

    monkeypatch.setattr(M, "pool", Pool())
    monkeypatch.setattr(M, "_shown", (0.0, None))
    for _ in range(5):
        r = client.get("/api/memories")
        assert r.status_code == 200 and r.json()[0]["text"] == KIND
    assert conn.reads == 1 and "WHERE status = 'shown'" in conn.sql


def test_a_list_at_its_cap_is_logged(monkeypatch: pytest.MonkeyPatch) -> None:
    class Pool:
        @contextmanager
        def connection(self, **_: Any) -> Iterator[Conn]:
            yield Conn([])

    warned: list[str] = []
    monkeypatch.setattr(M, "pool", Pool())
    monkeypatch.setattr(M, "_shown", (0.0, None))
    monkeypatch.setattr(M, "LIST_MAX", 1)
    monkeypatch.setattr(M.log, "warn", lambda msg, **_: warned.append(msg))
    assert client.get("/api/memories").status_code == 200
    assert warned and "cap" in warned[0]


@pytest.mark.parametrize(
    "body",
    [
        {"text": ""},
        {"text": "x" * 281},
        {"text": "ok", "name": "n" * 41},
        {"text": "ok", "year": 1899},
        {"text": "ok", "year": datetime.now(UTC).year + 1},
        {"text": "ok", "x": -1},
    ],
)
def test_a_memory_that_does_not_fit_is_refused_before_any_query(body: dict[str, Any]) -> None:
    r = client.post("/api/memories", json={"x": 1000, "y": 2000, "sid": SID, **body})
    assert r.status_code == 400 and r.json()["error"]["code"] == "bad_request"


def test_a_malformed_id_is_404_without_a_query() -> None:
    assert client.request("DELETE", "/api/memories/nope", json={"sid": SID}).status_code == 404
    assert client.post("/api/memories/nope/flags", json={"sid": SID}).status_code == 404


def test_the_shown_list_never_waits_on_a_slow_database(monkeypatch: pytest.MonkeyPatch) -> None:
    import threading

    awake = threading.Event()  # the database answers only once the test says so
    conn = Conn([])

    class Slow:
        closed = False

        @contextmanager
        def connection(self, **_: Any) -> Iterator[Conn]:
            awake.wait(5)  # a database waking from sleep, and a new connection to it
            yield conn

    old = [{"id": "b", "x": 3.0, "y": 4.0, "text": "An older memory.", "name": "", "year": None}]
    monkeypatch.setattr(M, "pool", Slow())
    monkeypatch.setattr(M, "_shown", (0.0, old))  # a list read over a minute ago
    started = time.monotonic()
    assert client.get("/api/memories").json() == old  # answered from memory while the database still sleeps
    assert time.monotonic() - started < 1
    assert M._listing.locked()  # the read behind it is in flight
    awake.set()
    landed()
    assert client.get("/api/memories").json()[0]["text"] == KIND  # the read landed, and the next answer carries it
    assert conn.reads == 1


def test_a_hidden_or_taken_back_memory_leaves_the_list_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(M, "_shown", (time.monotonic(), [{"id": "a"}, {"id": "b"}]))
    monkeypatch.setattr(M, "_gone", set())
    M._forget("a")
    assert M._shown == (0.0, [{"id": "b"}])


def test_a_read_in_flight_never_brings_back_a_memory_hidden_meanwhile(monkeypatch: pytest.MonkeyPatch) -> None:
    import threading

    awake = threading.Event()
    conn = Conn([])  # its read answers memory "a": the snapshot taken before "a" was hidden

    class Slow:
        closed = False

        @contextmanager
        def connection(self, **_: Any) -> Iterator[Conn]:
            awake.wait(5)
            yield conn

    monkeypatch.setattr(M, "pool", Slow())
    monkeypatch.setattr(M, "_gone", set())
    monkeypatch.setattr(M, "_shown", (0.0, [{"id": "a"}]))
    client.get("/api/memories")  # starts a read behind the answer, which waits on the database
    M._forget("a")  # three browsers hide "a" while that read is in flight
    awake.set()
    landed()
    assert M._shown[1] == [] and client.get("/api/memories").json() == []


def test_how_the_list_is_held_is_not_served(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(M, "_shown", (time.monotonic(), [{"id": "a"}]))
    assert client.get("/api/memories/held").status_code == 404


def test_shutdown_never_waits_on_a_read_of_the_memories(monkeypatch: pytest.MonkeyPatch) -> None:
    import asyncio
    import threading

    from app import main

    awake = threading.Event()

    class Slow:
        closed = False

        @contextmanager
        def connection(self, **_: Any) -> Iterator[Conn]:
            awake.wait(5)  # a read that takes its time
            yield Conn([])

    class Pool:
        closed = False

        def open(self, **_: Any) -> None: ...

        def close(self) -> None: ...

    monkeypatch.setattr(main, "pool", Pool())
    monkeypatch.setattr(main, "patches", lambda: "[]")
    monkeypatch.setattr(main, "stop_reading", lambda: None)
    monkeypatch.setattr(M, "pool", Slow())
    monkeypatch.setattr(M, "_shown", (0.0, [{"id": "b"}]))  # a list over a minute old: startup reads it again

    async def start_and_stop() -> None:
        async with main.lifespan(main.app):
            pass

    started = time.monotonic()
    asyncio.run(start_and_stop())
    took = time.monotonic() - started
    reading = M._listing.locked()
    awake.set()
    landed()
    assert reading and took < 1  # the read was still in flight, and shutdown went on without it
