"""A recorded day of air traffic through the live flights (app/flights/live.py), as the worker and a page would run it.

The feed is read at the recording's own times (about every 5 s), the weather report as it came; a build runs every
live.EVERY s, one in live.PUBLISH s is published (someone watches all day), and a page fetches each live.SLACK s after it is
published (the latest a page may). What the page played, fetch by fetch, goes to OUT for the map's motion checker
(qa/flights/check.js in the map's own repository), with how long each build took.
The recordings are made by the map's own repository (qa/flights/record.py): DAY_DIR holds adsbfi.jsonl and metar.jsonl.
usage: uv run python -m tools.flights_live_sim DAY_DIR OUT.json [--hours=H]"""

import json
import statistics
import sys
import time
from pathlib import Path

from app.flights import live


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    opt = dict(a[2:].split("=", 1) for a in sys.argv[1:] if a.startswith("--"))
    day, out = Path(args[0]), Path(args[1])
    polls = [json.loads(x) for x in open(day / "adsbfi.jsonl")]
    metar = [json.loads(x) for x in open(day / "metar.jsonl")]
    reports = sorted(((r["t"] / 1000, r["d"][0]) for r in metar if r["d"]), key=lambda x: x[0])
    start = polls[0]["t"] / 1000
    end = min(polls[-1]["t"] / 1000, start + float(opt.get("hours", 99)) * 3600)
    L, ri, pi, took, segments = live.Live(), 0, 0, [], []
    b = start + live.EVERY
    while b <= end:
        while pi < len(polls) and polls[pi]["t"] / 1000 <= b:
            while ri < len(reports) and reports[ri][0] <= polls[pi]["t"] / 1000:
                L.weather(reports[ri][1])
                ri += 1
            L.take(polls[pi]["t"] / 1000, polls[pi]["d"])
            pi += 1
        t = time.perf_counter()
        fresh = L.step(b)
        took.append(time.perf_counter() - t)
        if round(b - start) % round(live.PUBLISH) == 0:  # published: a page has it SLACK s later, till the next
            L.published(b)
            f = b + live.SLACK - 0.5
            segments.append({"from": f - live.DELAY, "to": f + live.PUBLISH - live.DELAY, "a": fresh})
        b += live.EVERY
    out.write_text(json.dumps({"t0": round(start), "t1": round(end), "segments": segments}, separators=(",", ":")))
    ms = [1000 * x for x in took]
    print(
        f"{out}: {len(segments)} fetches over {(end - start) / 3600:.1f} h; {len(ms)} builds, "
        f"median {statistics.median(ms):.0f} ms, 95th {sorted(ms)[int(0.95 * len(ms))]:.0f} ms, most {max(ms):.0f} ms; merges {L.counts}"
    )


if __name__ == "__main__":
    main()
