-- Self-repair: what became of each report the map looked at by itself (app/redraw.py). A report is inspected, and when it
-- shows a real fault in the art the area is redrawn and its tiles replaced. The page reads the redrawn rows to ask for
-- those tiles afresh, so the rows are kept.
CREATE TABLE redraws (
  id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  n          bigint GENERATED ALWAYS AS IDENTITY UNIQUE,
  report_id  uuid NOT NULL UNIQUE REFERENCES reports(id) ON DELETE CASCADE,
  x0         integer NOT NULL,   -- the square that was looked at, in AI-layer pixels
  y0         integer NOT NULL,
  x1         integer NOT NULL,
  y1         integer NOT NULL,
  status     text NOT NULL DEFAULT 'working' CHECK (status IN ('working', 'redrawn', 'no_fault', 'skipped', 'failed')),
  what       text NOT NULL DEFAULT '' CHECK (length(what) <= 1000),   -- what was seen, or why nothing was done
  created_at timestamptz NOT NULL DEFAULT now(),
  done_at    timestamptz
);
CREATE INDEX redraws_status ON redraws (status, n);
COMMENT ON TABLE redraws IS 'agc:kept: one row per report the map inspected; the page reads the redrawn ones to refresh their tiles';
