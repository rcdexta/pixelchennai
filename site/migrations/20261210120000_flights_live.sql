-- Live flights (app/flights): one row, the worker's latest answer for pages and its saved picture. The worker writes it
-- once a minute while someone watches and once in 30 minutes otherwise (app/flights/run.py); GET /api/flights reads it.
-- runner: the worker that saves (one at a time; '' when it let go). state: its picture, zlib'd JSON, to restart from.
CREATE TABLE IF NOT EXISTS flights_live (
    id       int PRIMARY KEY CHECK (id = 1),
    built_at timestamptz NOT NULL,
    runner   text NOT NULL,
    answer   text NOT NULL,
    state    bytea,
    state_at timestamptz
);
