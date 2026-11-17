-- A memory's year is 1900 to the year it was pinned (UTC), as POST /api/memories already checks (app/memories.py), so a
-- row written any other way can't hold a year the form would refuse. memories_year_check (1900 to 2100) stays, and this
-- adds the upper limit beside it. The limit is the row's own created_at, never now(), so the check gives the same answer
-- whenever it runs.
ALTER TABLE memories ADD CONSTRAINT memories_year_pinned
  CHECK (year <= extract(year FROM created_at AT TIME ZONE 'UTC'));
