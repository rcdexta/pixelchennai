-- agentcloud: no-transaction
-- "My reports" (POST /api/issues/mine, app/map.py): a browser asks for its own reports, newest first, and what became of
-- each. This index finds them by the browser's hash without reading the whole table. It only adds: no row or column
-- changes. Built CONCURRENTLY, so nobody's report waits on it while it builds.
CREATE INDEX CONCURRENTLY IF NOT EXISTS reports_sid_created ON reports (sid_hash, created_at DESC);
