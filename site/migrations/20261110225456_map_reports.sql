-- Pixel Chennai: who has opened the map (for the visitor counter) and the faults people flag on it.

-- One row per browser that opened the map. The browser makes up its own id (localStorage), so there is nothing
-- personal here; the total visitors count is the number of rows, so they are kept.
CREATE TABLE visitors (
  sid        text PRIMARY KEY CHECK (length(sid) BETWEEN 8 AND 64),
  first_seen timestamptz NOT NULL DEFAULT now(),
  last_seen  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX visitors_last_seen ON visitors (last_seen);
COMMENT ON TABLE visitors IS 'agc:kept: one row per browser that opened the map; the visitor counter is their count';

-- A fault someone flagged on the map: where (x, y in AI-layer pixels of that map), what kind, and a note.
-- sid_hash lets the browser that made a report take it back; ip_hash limits how fast one address can report.
CREATE TABLE reports (
  id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  n          bigint GENERATED ALWAYS AS IDENTITY UNIQUE,
  map        text NOT NULL DEFAULT 'x' CHECK (map IN ('x', 'x6')),
  x          double precision NOT NULL CHECK (x >= 0 AND x < 2000000),
  y          double precision NOT NULL CHECK (y >= 0 AND y < 2000000),
  kind       text NOT NULL CHECK (kind IN ('Seam', 'Sea', 'Wrong place', 'Looks off', 'Other')),
  note       text NOT NULL DEFAULT '' CHECK (length(note) <= 500),
  zoom       double precision,
  layer      text NOT NULL DEFAULT 'ai' CHECK (layer IN ('ai', 'procedural')),
  status     text NOT NULL DEFAULT 'new' CHECK (status IN ('new', 'filed', 'fixed', 'dismissed')),
  work_item  integer,
  sid_hash   text NOT NULL,
  ip_hash    text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX reports_map_created ON reports (map, created_at DESC);
CREATE INDEX reports_ip_recent ON reports (ip_hash, created_at);
CREATE INDEX reports_status ON reports (status) WHERE status = 'new';
COMMENT ON TABLE reports IS 'agc:kept: the record of every map fault people flagged and what became of it';
