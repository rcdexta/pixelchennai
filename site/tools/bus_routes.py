"""MTC bus routes for the map: the static MTC GTFS (https://maps.reclaim.city/gtfs/mtc.zip, the same ids as the live feed)
made into the files web/public/bus.js and app/buses.py read. Run it by hand when the GTFS changes, then raise BUS_V in
web/index.html (data-bus="/bus_x6.json?v=N") so browsers fetch the new files:

    uv run python tools/bus_routes.py path/to/mtc.zip

Then run the map pipeline's bus_cover.py on web/public (in the isometric-chennai repository): it adds each shape's flyovers
("up") and the stretches where something drawn in front hides a bus ("hid") to the route files. This script writes them
without those keys, so buses run on the ground and in plain sight until bus_cover.py runs again.

Points are AI-layer art pixels, made with app/proj.py (UTM 44N and the render's affine, as metro_x6.json's are). Each shape a
trip uses is clipped to the map: from its first point on the painted map (cover_x6.json) to its last. It is simplified to
within 2 m (Douglas-Peucker) and shapes with the same points after that are kept once.

web/public/bus_x6.json, the index, read whole by the page and the server:
    {"v": 1, "made": "<feed_info version>", "step": 20,
     "stops":  ["Siruseri I.T. Park", ...],         stop names; a stop is its index here
     "routes": ["1", "121", ...],                   route numbers (route_short_name); a route is its index here
     "shapes": [[file, route, to, len], ...]}       per shape (its index here): the route file it is in, the route that runs it
                                                    most, the trip's last stop (where the bus is heading, even when that stop
                                                    is off the map), and its length on the map in metres
web/public/bus_x6/<file>.json, one per route (shapes go in the file of the route that runs them most):
    {"v": 1, "shapes": {"<shape>": {"x": [x0, dx1, dx2, ...], "y": [y0, dy1, ...],    the points, each the step from the last
                                    "st": [[d, stop], ...],                          the trip's stops on the map, d metres along
                                    "up": [d, dm, ...], "hid": [[d0, d1], ...]}}}    from bus_cover.py: flyover heights, hidden stretches
    The cumulative length in metres at each point follows from the points: a step of (dx, dy) art pixels is
    hypot((dx/8 - dy/4)/2, (-dx/8 - dy/4)/2) metres (8 art pixels to a metre east, (8, -4); north, (-8, -4)).
    bus_x6.json also has "ends": [[from, to], ...] per route (the route's two ends, from route_long_name "A To B"), for the
    Buses panel.
web/public/bus_tt_x6.json, the timetable the page runs the buses by (no live feed: buses move as MTC's timetable says):
    {"v": 1, "made": "...", "dq": 10, "lines": [[shape, [d0, d1, ...], [t0, t1, ...], [start, start, ...]], ...]}
    A line is a shape with one way of running it. MTC's timetable gives every trip of a shape and stop sequence the same
    times between its stops (measured 29 Nov 2026: 4,402 such sequences, every trip exactly its sequence's times shifted), so
    a line is that run as knots of metres along the shape (d, in steps of dq metres) and seconds after its first stop on the map (t), both
    delta-encoded and thinned to within T_EPS seconds, and its trips are only their start times: seconds after the service
    day's midnight in Chennai, delta-encoded and sorted (over 86400 for a trip after midnight). A bus of a trip is at its
    first knot from its start, moves through the knots, and goes at its last.
web/public/bus_far_x6.json, every shape coarsened, for the far views where thousands of buses show as dots at once:
    {"v": 1, "q": 16, "shapes": [[x deltas], [y deltas]] per shape}: points within FAR_M of the shape, in steps of q art
    pixels. The page measures the metres along them and stretches them to the full shape's length (the index's len), so a
    bus's distance along means nearly the same on both (the far views are too far out to see the difference).

A shape's stops are those of its most common trip, each placed at the nearest point along the shape from the one before it.
"""

import csv
import hashlib
import io
import json
import math
import sys
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.proj import ll_to_px, metres, on_map  # noqa: E402

EPS_M = 2.0  # how far a simplified shape may stray from the GTFS one
FAR_M = 50.0  # how far a far-view shape may stray from it (under a screen pixel where the far file is used)
FAR_Q = 16  # the far file's points in steps of this many art pixels (two metres)
T_EPS = 20.0  # seconds a line's thinned run may differ from the timetable
D_Q = 10  # a line's knots in steps of this many metres
STOP_M = 60.0  # a stop further than this from its shape is left out


def read(z: zipfile.ZipFile, name: str):
    return csv.DictReader(io.TextIOWrapper(z.open(name), encoding="utf-8-sig"))


def simplify(p: list[tuple[float, float]], eps: float) -> list[tuple[float, float]]:
    """Douglas-Peucker, iterative; eps in art pixels."""
    if len(p) < 3:
        return p
    keep = [False] * len(p)
    keep[0] = keep[-1] = True
    todo = [(0, len(p) - 1)]
    while todo:
        a, b = todo.pop()
        (ax, ay), (bx, by) = p[a], p[b]
        dx, dy = bx - ax, by - ay
        ll = dx * dx + dy * dy or 1.0
        best, at = -1.0, -1
        for i in range(a + 1, b):
            x, y = p[i]
            f = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / ll))
            d = math.hypot(x - ax - f * dx, y - ay - f * dy)
            if d > best:
                best, at = d, i
        if best > eps:
            keep[at] = True
            todo += [(a, at), (at, b)]
    return [q for q, k in zip(p, keep, strict=True) if k]


def simplify_i(p: list[tuple[int, int]], eps: float) -> list[int]:
    """Douglas-Peucker as simplify(), answering the indexes of the points kept."""
    if len(p) < 3:
        return list(range(len(p)))
    keep = [False] * len(p)
    keep[0] = keep[-1] = True
    todo = [(0, len(p) - 1)]
    while todo:
        a, b = todo.pop()
        (ax, ay), (bx, by) = p[a], p[b]
        dx, dy = bx - ax, by - ay
        ll = dx * dx + dy * dy or 1.0
        best, at = -1.0, -1
        for i in range(a + 1, b):
            x, y = p[i]
            f = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / ll))
            d = math.hypot(x - ax - f * dx, y - ay - f * dy)
            if d > best:
                best, at = d, i
        if best > eps:
            keep[at] = True
            todo += [(a, at), (at, b)]
    return [i for i, k in enumerate(keep) if k]


def delta(v: list[int]) -> list[int]:
    return v[:1] + [b - a for a, b in zip(v, v[1:], strict=False)]


def tidy(name: str) -> str:
    """A route end as people write it: "M.G.R.KOYAMBEDU B.T" -> "M.G.R.Koyambedu B.T"."""
    def word(w: str) -> str:
        return ".".join(p if len(p) <= 1 else p[:1].upper() + p[1:].lower() for p in w.split(".")) if w.isupper() else w
    return " ".join(word(w) for w in name.strip().split())


def thin(d: list[float], t: list[float], eps: float) -> list[int]:
    """The knots of a run (metres d, seconds t) to keep, so that the run through them is within eps seconds of every knot."""
    keep = [False] * len(d)
    keep[0] = keep[-1] = True
    todo = [(0, len(d) - 1)]
    while todo:
        a, b = todo.pop()
        best, at = -1.0, -1
        for i in range(a + 1, b):
            f = (d[i] - d[a]) / (d[b] - d[a]) if d[b] > d[a] else 0.0
            e = abs(t[i] - (t[a] + f * (t[b] - t[a])))
            if e > best:
                best, at = e, i
        if best > eps:
            keep[at] = True
            todo += [(a, at), (at, b)]
    return [i for i, k in enumerate(keep) if k]


def timetable(trips: list[dict], times: dict, shape_of: dict[str, int], geo: list, stops_ll: dict) -> tuple[list, int]:
    """bus_tt_x6.json's lines, and how many trips run on the map. Each trip's stops are placed along its shape (the nearest
    point from the one before, within STOP_M, cached per shape and stop), its run is the times at those of them on the map."""
    placed: dict[tuple[int, str], float] = {}
    runs: dict[tuple, list[int]] = defaultdict(list)
    for t in trips:
        n = shape_of.get(t["shape_id"])
        if n is None:
            continue
        q, cum = geo[n]
        d_last, k, run = -1.0, 0, []
        for _, sid, at in sorted(times.get(t["trip_id"], [])):
            if sid not in stops_ll:
                continue
            _, la, lo = stops_ll[sid]
            x, y = ll_to_px(la, lo)
            if not on_map(x, y):
                continue
            d = placed.get((n, sid))
            if d is None or d < d_last:
                d, off, k = along(q, cum, x, y, k)
                if off > STOP_M:
                    continue
                placed[(n, sid)] = d
            if d < d_last:
                continue
            run.append((d, at))
            d_last = d
        if len(run) >= 2 and run[-1][1] > run[0][1]:
            t0 = run[0][1]
            runs[(n, tuple((round(d), a - t0) for d, a in run))].append(t0)
    lines, count = [], 0
    for (n, run), starts in sorted(runs.items()):
        d = [float(a) for a, _ in run]
        tt = [float(b) for _, b in run]
        keep = thin(d, tt, T_EPS)
        lines.append([n, delta([round(d[i] / D_Q) for i in keep]), delta([round(tt[i]) for i in keep]), delta(sorted(starts))])
        count += len(starts)
    return lines, count


def along(p: list[tuple[int, int]], cum: list[float], x: float, y: float, start: int) -> tuple[float, float, int]:
    """The nearest point of the shape to (x, y), from segment `start` on: its distance along (m), how far off (m), its segment."""
    best = (math.inf, 0.0, start)
    for i in range(start, len(p) - 1):
        (ax, ay), (bx, by) = p[i], p[i + 1]
        dx, dy = bx - ax, by - ay
        ll = dx * dx + dy * dy or 1
        f = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / ll))
        off = metres(x - ax - f * dx, y - ay - f * dy)
        if off < best[0]:
            best = (off, cum[i] + (cum[i + 1] - cum[i]) * f, i)
    return best[1], best[0], best[2]


def main(src: str) -> None:
    z = zipfile.ZipFile(src)
    made = next(read(z, "feed_info.txt"), {}).get("feed_version", "") if "feed_info.txt" in z.namelist() else ""
    route_rows = list(read(z, "routes.txt"))
    routes = {r["route_id"]: r["route_short_name"] or r["route_id"] for r in route_rows}
    long_name = {r["route_id"]: r.get("route_long_name", "") for r in route_rows}
    stops_ll = {s["stop_id"]: (s["stop_name"].strip(), float(s["stop_lat"]), float(s["stop_lon"])) for s in read(z, "stops.txt")}
    trips = list(read(z, "trips.txt"))
    pts: dict[str, list[tuple[int, float, float]]] = defaultdict(list)
    for r in read(z, "shapes.txt"):
        pts[r["shape_id"]].append((int(r["shape_pt_sequence"]), float(r["shape_pt_lat"]), float(r["shape_pt_lon"])))

    # each shape's most common trip, and the routes that run it
    by_shape: dict[str, Counter[str]] = defaultdict(Counter)
    for t in trips:
        by_shape[t["shape_id"]][t["route_id"]] += 1
    rep: dict[str, str] = {}
    for t in trips:
        rep.setdefault(t["shape_id"], t["trip_id"])
    times: dict[str, list[tuple[int, str, int]]] = defaultdict(list)
    for r in read(z, "stop_times.txt"):
        h, m_, sec = (int(v) for v in r["arrival_time"].split(":"))
        times[r["trip_id"]].append((int(r["stop_sequence"]), r["stop_id"], h * 3600 + m_ * 60 + sec))
    seq = {t: [(a, b) for a, b, _ in v] for t, v in times.items()}

    stop_names: list[str] = []
    stop_ix: dict[str, int] = {}

    def stop(name: str) -> int:
        if name not in stop_ix:
            stop_ix[name] = len(stop_names)
            stop_names.append(name)
        return stop_ix[name]

    route_names = sorted(set(routes.values()), key=lambda s: (len(s), s))
    route_ix = {n: i for i, n in enumerate(route_names)}
    seen: dict[str, int] = {}  # a shape's points, hashed -> its index
    shapes: list[list[int]] = []
    files: dict[int, dict[str, dict]] = defaultdict(dict)
    shape_of: dict[str, int] = {}
    geo: list[tuple[list[tuple[int, int]], list[float]]] = []
    eps = EPS_M * 8  # metres to art pixels, roughly (a metre is 8 to 9 art pixels in any direction)
    for sid in sorted(by_shape):
        p = [ll_to_px(la, lo) for _, la, lo in sorted(pts.get(sid, []))]
        on = [i for i, q in enumerate(p) if on_map(*q)]
        if len(on) < 2:
            continue
        q = [(round(x), round(y)) for x, y in simplify(p[on[0] : on[-1] + 1], eps)]
        q = [a for i, a in enumerate(q) if i == 0 or a != q[i - 1]]
        if len(q) < 2:
            continue
        key = hashlib.sha256(repr(q).encode()).hexdigest()
        if key in seen:
            shape_of[sid] = seen[key]
            continue
        cum = [0.0]
        for i in range(1, len(q)):
            cum.append(cum[-1] + metres(q[i][0] - q[i - 1][0], q[i][1] - q[i - 1][1]))
        trip_stops = [stops_ll[s] for _, s in sorted(seq.get(rep[sid], [])) if s in stops_ll]
        st, k = [], 0
        for name, la, lo in trip_stops:
            x, y = ll_to_px(la, lo)
            if not on_map(x, y):
                continue
            d, off, k2 = along(q, cum, x, y, k)
            if off <= STOP_M:
                st.append([round(d), stop(name)])
                k = k2
        to = stop(trip_stops[-1][0]) if trip_stops else -1
        route = route_ix[routes[by_shape[sid].most_common(1)[0][0]]]
        n = len(shapes)
        geo.append((q, cum))
        seen[key] = n
        shape_of[sid] = n
        shapes.append([route, route, to, round(cum[-1])])
        xs = [q[0][0]] + [q[i][0] - q[i - 1][0] for i in range(1, len(q))]
        ys = [q[0][1]] + [q[i][1] - q[i - 1][1] for i in range(1, len(q))]
        files[route][str(n)] = {"x": xs, "y": ys, "st": st}

    out = ROOT / "web" / "public"
    (out / "bus_x6").mkdir(exist_ok=True)
    for old in (out / "bus_x6").glob("*.json"):
        old.unlink()
    for f, body in files.items():
        (out / "bus_x6" / f"{f}.json").write_text(json.dumps({"v": 1, "shapes": body}, separators=(",", ":")), encoding="utf-8")
    trips_of_route = Counter(t["route_id"] for t in trips)
    ends: list[list[str]] = []
    for name in route_names:
        rid = max((r for r, nm in routes.items() if nm == name), key=lambda r: trips_of_route[r])
        a, _, b = long_name.get(rid, "").partition(" To ")
        ends.append([tidy(a), tidy(b)])
    index = {"v": 1, "made": made, "stops": stop_names, "routes": route_names, "ends": ends, "shapes": shapes}
    (out / "bus_x6.json").write_text(json.dumps(index, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    lines, tt_trips = timetable(trips, times, shape_of, geo, stops_ll)
    timetable_file = {"v": 1, "made": made, "dq": D_Q, "lines": lines}
    (out / "bus_tt_x6.json").write_text(json.dumps(timetable_file, separators=(",", ":")), encoding="utf-8")
    far = []
    for q, _ in geo:
        keep = simplify_i(q, FAR_M * 8)
        xs = [round(q[i][0] / FAR_Q) for i in keep]
        ys = [round(q[i][1] / FAR_Q) for i in keep]
        far.append([delta(xs), delta(ys)])
    (out / "bus_far_x6.json").write_text(json.dumps({"v": 1, "q": FAR_Q, "shapes": far}, separators=(",", ":")), encoding="utf-8")
    size = sum(f.stat().st_size for f in (out / "bus_x6").glob("*.json"))
    print(
        json.dumps(
            {
                "shapes": len(shapes),
                "route_files": len(files),
                "lines": len(lines),
                "trips_on_the_map": tt_trips,
                "trips": len(trips),
                "index_bytes": (out / "bus_x6.json").stat().st_size,
                "route_files_bytes": size,
                "timetable_bytes": (out / "bus_tt_x6.json").stat().st_size,
                "far_bytes": (out / "bus_far_x6.json").stat().st_size,
            }
        )
    )


if __name__ == "__main__":
    main(sys.argv[1])
