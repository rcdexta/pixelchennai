"""Background work: jobs from the `jobs` table, claimed with a lease (AGENTS.md "Background work"). A job a dead worker
held runs again once its lease lapses, so every job is safe to run twice: emails carry a key that names the message,
and agent.cloud sends each key once. On SIGTERM the worker finishes the job in hand and exits.

With nothing to do it backs off (10 s, 20 s, 40 s … up to 10 minutes) and holds no database connection between polls, so
the database can go to sleep. A job a request queues doesn't wait for that: the web process runs it just after it
answers (JOB-5, jobs.py), and this loop is its backstop.

Run: python -m app.worker"""

import logging.config
import os
import signal
import sys
import threading
import time

import psycopg

from . import log, memories, redraw
from .env import required
from .flights import run as flights
from .jobs import CLAIM, connect, work
from .log import LOG_CONFIG

required("AGC_EMAIL_URL", "AGC_EMAIL_TOKEN")  # a missing one stops the worker at once, with its name
POLL_S = float(os.environ.get("WORKER_POLL_SECONDS", "10"))
IDLE_MAX_S = float(os.environ.get("WORKER_IDLE_MAX_SECONDS", "600"))
FLIGHTS_PRUNE_S = 3600
stopping = False


def stop(*_: object) -> None:
    global stopping
    stopping = True


def main() -> None:
    logging.config.dictConfig(LOG_CONFIG)
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    log.info("worker ready")
    # Memories are checked on their own thread, so a new one waits about a minute, never behind a repaint or the idle back-off.
    # Asking ready() once is enough: setting or changing GEMINI_API_KEY on a live app makes a new release (agc help secrets),
    # so the worker starts again with it.
    checker = threading.Thread(target=memories.watch, args=(lambda: stopping,), name="memories", daemon=True)
    if memories.ready():
        checker.start()
    # Live flights read their feed on a thread of their own all day, and save for pages as app/flights/run.py says.
    flying = threading.Thread(target=flights.watch, args=(lambda: stopping,), name="flights", daemon=True)
    if flights.ready():
        flying.start()
    wait = POLL_S
    flights_prune_at = time.monotonic()
    while not stopping:
        now = time.monotonic()
        if now >= flights_prune_at and os.environ.get("AGC_RUN") != "rehearsal":
            flights.prune_snapshot()
            flights_prune_at = now + FLIGHTS_PRUNE_S
        try:
            with connect() as conn:
                job = conn.execute(CLAIM).fetchone()
        except psycopg.Error as e:
            log.warn("couldn't claim a job", error=str(e))
            job = None
        if job:
            work(job)
            wait = POLL_S  # busy again: back to the short interval
            continue
        if redraw.ready():  # self-repair: the oldest report nobody has looked at (app/redraw.py)
            try:
                if redraw.step():
                    wait = POLL_S
                    continue
            except Exception as e:  # noqa: BLE001 - the loop must outlive one bad report
                log.error("self-repair step failed", exc=e)
        slept = 0.0
        while not stopping and slept < wait:  # in short steps, so SIGTERM is answered at once
            time.sleep(min(0.25, wait - slept))
            slept += 0.25
        wait = min(wait * 2, IDLE_MAX_S)
    if checker.is_alive():
        checker.join(timeout=20)  # a check in flight finishes; one the model is slow on is tried again next time
    if flying.is_alive():
        flying.join(timeout=15)  # it saves its picture and lets the next worker save at once
    log.info("worker stopped")
    sys.exit(0)


if __name__ == "__main__":
    main()
