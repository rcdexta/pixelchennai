-- Memories: a visitor pins a memory to a spot on the map (x, y in AI-layer pixels of the map the site shows). It is shown
-- only once the worker has checked it (app/memories.py): 'pending' until then, 'shown' or 'refused' (with the reason)
-- after, and 'hidden' once three different browsers have flagged it. sid_hash lets the browser that pinned it take it
-- back; ip_hash limits how fast one address can pin.
CREATE TABLE memories (
  id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  n          bigint GENERATED ALWAYS AS IDENTITY UNIQUE,
  x          double precision NOT NULL CHECK (x >= 0 AND x < 2000000),
  y          double precision NOT NULL CHECK (y >= 0 AND y < 2000000),
  text       text NOT NULL CHECK (length(text) <= 280),
  name       text NOT NULL DEFAULT '' CHECK (length(name) <= 40),
  year       integer CHECK (year BETWEEN 1900 AND 2100),
  status     text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'shown', 'refused', 'hidden')),
  reason     text NOT NULL DEFAULT '' CHECK (length(reason) <= 500),   -- why it was refused or hidden
  sid_hash   text NOT NULL,
  ip_hash    text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  checked_at timestamptz
);
CREATE INDEX memories_status ON memories (status, n);
CREATE INDEX memories_ip_recent ON memories (ip_hash, created_at);
COMMENT ON TABLE memories IS 'agc:kept: the memories people pinned to the map, shown once checked; a browser deletes its own';

-- One row per browser that flagged a shown memory: three different browsers hide it.
CREATE TABLE memory_flags (
  memory_id  uuid NOT NULL REFERENCES memories (id) ON DELETE CASCADE,
  sid_hash   text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (memory_id, sid_hash)
);
COMMENT ON TABLE memory_flags IS 'agc:kept: which browsers flagged a memory, so each counts once; gone with its memory';
