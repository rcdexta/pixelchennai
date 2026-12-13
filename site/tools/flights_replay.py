"""A recorded day of air traffic through the flights builder (app/flights/build.py), as one replay file.

The recordings are made by the map's own repository (qa/flights/record.py): DAY_DIR holds adsbfi.jsonl (or another SOURCE)
and metar.jsonl, lines of {"t": unix ms, "d": the answer}.
usage: uv run python -m tools.flights_replay DAY_DIR OUT.json [--source=adsbfi] [--delay=S] [--lag=L] [--guess=0]"""

import json
import sys
import time
from pathlib import Path

from app.flights import build


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    opt = dict(a[2:].split("=", 1) for a in sys.argv[1:] if a.startswith("--"))
    day, out = Path(args[0]), Path(args[1])
    delay = float(opt["delay"]) if "delay" in opt else None
    lag = float(opt.get("lag", build.LAG))
    metars = [(r["d"][0]["obsTime"], r["d"][0]["altim"]) for r in map(json.loads, open(day / "metar.jsonl")) if r["d"]]
    qnh, tracks = build.qnh_at(metars), {}
    for line in open(day / f"{opt.get('source', 'adsbfi')}.jsonl"):
        r = json.loads(line)
        build.take(tracks, r["t"] / 1000, r["d"], qnh)
    t = time.time()
    answer, did = build.build(build.runs(tracks), delay, lag, joins={}, guess_runway=opt.get("guess", "1") != "0")
    out.write_text(json.dumps(answer, separators=(",", ":")))
    print(f"{out}: {len(answer['ac'])} tracks in {time.time() - t:.1f} s; between fixes: {dict(did)}")


if __name__ == "__main__":
    main()
