-- Self-repair's second method (app/redraw.py): only a hole round the fault is repainted, and the art outside it is kept.
-- Rows made before it carry 'square' (the whole square was repainted, which almost never passed), so the worker can give
-- those reports one more try with the new method (REDRAW_RETRY_OLD=1).
ALTER TABLE redraws ADD COLUMN method text NOT NULL DEFAULT 'square' CHECK (method IN ('square', 'patch'));
