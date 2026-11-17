"""One pool for the process. DATABASE_URL is used exactly as given: it carries sslmode=verify-full, and libpq checks the
database's certificate against the system's CAs (agent.cloud sets PGSSLROOTCERT=system). Never set a host, password or
TLS option of your own."""

from collections.abc import Iterator
from contextlib import contextmanager

import psycopg
from psycopg.rows import DictRow, dict_row
from psycopg_pool import ConnectionPool

from .env import required

DATABASE_URL = required("DATABASE_URL")["DATABASE_URL"]

# Opened in the background: the app starts serving (and answering health) even while the database wakes up.
# DATA-8: idle connections stay about 60 s, here and on a mirror, so a request within a minute of the last reuses one
# instead of opening a new connection: in production that's a new NAT translation and TLS handshake each time, and on a
# mirror (agc up, from a laptop through agc's proxy) about 1.7 s. min_size 0, so a quiet app sheds them all and its database
# can still sleep (Neon suspends a compute 5 minutes after its last connection closes). psycopg_pool closes at most one
# idle connection per max_idle: one or two close within 2 or 3 minutes, and a full pool of 10 within about 11.
# Meanwhile the database may end one that sat idle (psycopg's AdminShutdown, "terminating connection due to administrator
# command"), so each is checked with an empty query before it's handed out: a dead one is thrown away and another taken,
# and no request fails on it. The check is one round trip on a connection the request was about to use anyway.
pool: ConnectionPool[psycopg.Connection[DictRow]] = ConnectionPool(
    DATABASE_URL,
    min_size=0,
    max_size=10,
    timeout=5,  # a request waits five seconds for a connection, not psycopg's thirty: under a crowd, fail fast
    max_waiting=40,  # and no more than a thread pool's worth of requests wait at all
    max_idle=60,
    open=False,
    kwargs={"row_factory": dict_row},
    check=ConnectionPool[psycopg.Connection[DictRow]].check_connection,
)


@contextmanager
def tx() -> Iterator[psycopg.Connection[DictRow]]:
    """Everything written inside lands together, or nothing does."""
    with pool.connection() as conn, conn.transaction():
        yield conn
