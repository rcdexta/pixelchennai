"""DATA-8: the pool keeps idle connections 60 s, in production and on a mirror (AGENTCLOUD_MIRROR set) alike, holds none
at its minimum, opens at most 10, and sheds idle ones one per minute. Each case loads app.db in its own process, with
that environment, and reads the pool it made. No database is involved: the pool is made with open=False, so it connects
only once the app opens it, and the address below is a fake nobody answers on. The last test needs a real database and
skips without one: it ends a pooled connection under the pool and asks for one again."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def pool_of(**env: str) -> dict[str, float]:
    base = {k: v for k, v in os.environ.items() if k not in ("AGENTCLOUD_MIRROR", "AGC_RUN")}
    r = subprocess.run(
        [
            sys.executable,
            "-c",
            "import json; from app.db import pool; print(json.dumps({'idle': pool.max_idle, 'max': pool.max_size, 'min': pool.min_size}))",
        ],
        cwd=ROOT,
        env={**base, "DATABASE_URL": "postgresql://test@127.0.0.1:9/test", **env},
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout.strip())


def test_data_8_idle_connections_stay_60_s_in_production_rehearsals_and_on_a_mirror() -> None:
    # A request within a minute of the last reuses a connection: no new NAT translation and TLS handshake in production,
    # no ~1.7 s connect from a laptop on a mirror.
    want = {"idle": 60, "max": 10, "min": 0}
    assert pool_of(AGC_RUN="live") == want
    assert pool_of(AGC_RUN="rehearsal") == want
    assert pool_of(AGENTCLOUD_MIRROR="dev") == want


def test_data_8_a_quiet_app_sheds_every_connection_so_its_database_can_sleep() -> None:
    # psycopg_pool closes at most one idle connection per max_idle, so a full pool drains in about (max_size + 1) * max_idle:
    # 11 minutes for 10 connections. min_size 0 is what lets it reach none, after which Neon suspends in 5 minutes.
    pool = pool_of(AGC_RUN="live")
    assert pool["min"] == 0
    assert (pool["max"] + 1) * pool["idle"] <= 11 * 60


STALE = """
import time, psycopg
from app.db import DATABASE_URL, pool
try:
    psycopg.connect(DATABASE_URL, connect_timeout=10).close()
except psycopg.OperationalError:
    print('no database'); raise SystemExit(0)
pool.open(wait=True, timeout=30)
with pool.connection() as conn:
    pid = conn.execute('SELECT pg_backend_pid() AS pid').fetchone()['pid']  # not conn.info's: a proxy may stand between
# The database ends the idle pooled connection, as it did on crew-10 (AdminShutdown).
with psycopg.connect(DATABASE_URL, autocommit=True) as admin:
    assert admin.execute('SELECT pg_terminate_backend(%s)', (pid,)).fetchone()[0]
    for _ in range(50):
        if not admin.execute('SELECT 1 FROM pg_stat_activity WHERE pid = %s', (pid,)).fetchone():
            break
        time.sleep(0.1)
with pool.connection() as conn:
    print(conn.execute('SELECT 1 AS one').fetchone()['one'])
pool.close()
"""


def test_a_connection_the_database_ended_never_fails_a_request() -> None:
    # Needs a real database: run it on a mirror with `agc exec --name <mirror> uv run pytest tests/test_db.py`. Without one
    # (plain `uv run pytest`), the script says so and the test skips.
    if not os.environ.get("DATABASE_URL"):
        pytest.skip("no database: run it with agc exec on a mirror")
    r = subprocess.run([sys.executable, "-c", STALE], cwd=ROOT, capture_output=True, text=True, timeout=120)  # noqa: S603 - our own script
    assert r.returncode == 0, r.stderr[-2000:]
    if r.stdout.strip() == "no database":
        pytest.skip("no database answered at DATABASE_URL")
    assert r.stdout.strip() == "1"
