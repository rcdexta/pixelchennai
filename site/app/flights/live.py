"""Live flights: what the feed said lately, built (build.py) into what the map plays.

The map shows the air DELAY s behind real time. A build runs every EVERY s; while someone watches, one in PUBLISH s is
saved for pages (published), and a page fetches it within SLACK s of that and plays it till the next. So a page may show
anything a published build said up to PUBLISH + SLACK s past its moment, DELAY s back (the horizon). No later build
changes that part (merge(): the frozen past); what it learnt shapes only what comes after. The builder is told the same
thing: a fix reaches every page LAG s after it happens (the feed's own delay, a build, a publish and a fetch), so a fill
between two fixes starts no earlier than that allows, and until then the plane waits where it was seen.

A departing plane is often unseen between the taxiway and the air for 3 to 8 minutes. Once a plane that has not flown
in this flight has been unseen for GUESS_S while it moved, it is sent to the runway the last departure took and waits
at its holding point (a stand-in fix in the air there, far ahead, that is never shown); its take-off roll is timed when
it is seen in the air. That was right for 94 of 97 departures on 8 Dec 2026.

Live is plain data and has no clock and no network of its own: run.py feeds it and saves what it answers, and
tools/flights_live_sim.py runs a recorded day through it to measure what visitors would have seen."""

import math
import re
from functools import cache

import numpy as np

from . import build

# 2 min behind and a fetch each 30 s (rc, 10 Dec 2026: 1 min made planes jump about 9 times as often)
DELAY, EVERY, PUBLISH, SLACK = 120.0, 15.0, 30.0, 10.0  # s: how far behind the map is; a build; a publish; a page's fetch
FEED_LAG = 10.0  # s from a fix to the feed's answer
LAG = FEED_LAG + EVERY + PUBLISH + SLACK  # s from a fix to every page that may show it
KEEP = build.PARK_S + build.BREAK_S + DELAY  # s of fixes kept: a parked plane is shown for PARK_S after its last
GUESS_S = 90.0  # s a moving departure may be unseen before it is sent to the runway (a page shows it DELAY s later anyway)
STAND_IN_S = 1150.0  # s after it was last seen that a departure's stand-in fix in the air is put (under BREAK_S)
SPARSE_S = 300.0  # s between the standing fixes kept of a plane that stood still for over half an hour
AFTER_S = 600.0  # s before the frozen past ends from which a build reads a flight's fixes again
QUEUE_M = 75.0  # m between two guessed departures waiting for the runway, one behind the other
HOLD_S = 600.0  # s a plane unseen on the ground, not parked, is held where it was last seen before it is let go
SHOW = 30.0  # s before the map's moment that a track still matters to a page
STAND_S = 300.0  # s standing still that make a plane on the ground one that left a stand (the card says Departing)
PUSH_KT = 5.0  # kt: a flight first seen on the ground slower than this was at a stand or pushing back from one
AWAY_M = 50.0  # m a plane first seen taxiing has gone from the runways and to the terminals (it landed), or the other way (leaving)
TERMINALS = (198500, 244300)  # art px: the middle of the terminals and their aprons (where web/public/flights.js opens Flights)
BLEND_M = 60.0  # m: a build that disagrees by less than this where the frozen past ends is blended in; more, and cut
BLEND_V = 1.0  # m/s the blend moves a plane at, at most
CALLSIGN = re.compile(r"[A-Z]{3}[0-9][A-Z0-9]*")
ROUTE_KEEP_S, ROUTE_AGAIN_S, ROUTES_MAX = 7 * 86400.0, 86400.0, 3000  # a route is asked again after a week; an unknown one after a day
WAIT_M, WAIT_S = 20, 900  # a plane on the ground waits for the new way where it was left if that way passes within WAIT_M, in WAIT_S
M_PX = 8.944  # art px in a metre on the ground (a metre east is (8, -4) px)


EIGHTHS = {"FEW": 2, "SCT": 4, "BKN": 6, "OVC": 8, "OVX": 8}


def _report(r: dict) -> list:
    """a METAR as the page reads it: [unix s, temperature C, dew point C, wind from (deg, None when it varies), wind kt,
    gust kt, visibility m, weather codes ('' or e.g. 'HZ', '-RA', '+TSRA'), cloud in eighths of the sky]"""
    raw = r.get("rawOb") or ""
    m = re.search(r"(?:KT|MPS)(?: \d{3}V\d{3})? (\d{4})\b", raw)
    vis = 10000 if "CAVOK" in raw else min(10000, int(m.group(1))) if m else 10000
    clouds = [EIGHTHS.get(str(c.get("cover")), 0) for c in r.get("clouds") or [] if isinstance(c, dict)]
    wdir = r.get("wdir")
    return [
        float(r["obsTime"]),
        r.get("temp"),
        r.get("dewp"),
        wdir if isinstance(wdir, (int, float)) else None,
        r.get("wspd") or 0,
        r.get("wgst"),
        vis,
        r.get("wxString") or "",
        max(clouds or [0]),
    ]


def _sparse(run: list) -> list:
    """a standing plane's fixes, one in SPARSE_S and the last"""
    out = run[:1]
    for f in run[1:-1]:
        if f[0] - out[-1][0] >= SPARSE_S:
            out.append(f)
    return out + run[-1:] if len(run) > 1 else out


def _shown(fx: list, until: float | None, t: float) -> list | None:
    """where a page has the plane at t by this track: on its way, or held where it was last (on the ground, till until)"""
    p = _at(fx, t)
    if p is None and fx[-1][0] < t and fx[-1][6] and (until or 0) > t:
        p = [t, *fx[-1][1:]]
    return p


def _crowded(new: dict, key: str, a: list, t0: float, t1: float) -> bool:
    """would plane `key`, held at fix a from t0 to t1, stand on another plane of the new build: then its guess was wrong
    (that one is where it was thought to be), and it fades rather than wait there"""
    me = new[key]
    for k, o in new.items():
        if k.split("@")[0] == key.split("@")[0]:
            continue
        near = (max(me["sz"][:2]) + max(o["sz"][:2])) / 2
        for t in range(math.ceil(t0), math.floor(t1) + 1, 5):
            p = _shown(o["fx"], o.get("until"), t)
            if p is not None and p[6] and _metres(p[1] - a[1], p[2] - a[2]) < near:
                return True
    return False


def _at(fx: list, t: float) -> list | None:
    """a track's fix at time t, between its fixes; None outside it"""
    if not fx or t < fx[0][0] or t > fx[-1][0]:
        return None
    lo, hi = 0, len(fx) - 1
    while hi - lo > 1:
        m = (lo + hi) // 2
        if fx[m][0] <= t:
            lo = m
        else:
            hi = m
    a, b = fx[lo], fx[hi]
    s = 0.0 if b[0] == a[0] else (t - a[0]) / (b[0] - a[0])
    nose = (a[5] + ((b[5] - a[5] + 180) % 360 - 180) * s) % 360
    mix = [a[k] + (b[k] - a[k]) * s for k in range(1, 5)]
    return [t, *mix, nose, a[6] if s < 1 else b[6]]


class Live:
    def __init__(self) -> None:
        self.tracks: dict = {}  # hex -> the feed's fixes (build.take)
        self.metars: list = []  # [(obsTime, altim hPa)]
        self.joins: dict = {}  # build.join's answers, kept from build to build
        self.pub: dict = {}  # key -> what pages were last given: {..., 'fx': [[unix s, x, y, h, gs, nose, ground]], 'until'}
        self.guessed: set = set()  # (hex, t it was last seen) of departures pages were shown going to the runway unseen
        self.queue: dict = {}  # (hex, t it was last seen) -> m behind the holding point a guessed departure waits at
        self.runway: tuple | None = None  # the last departure the server knows of: (t, runway bearing, its first fix in the air)
        self.counts: dict = {}  # what merge() had to do, for the log and the simulation
        self.horizon = -math.inf  # unix s: what pages were given up to this moment stays
        self.reports: list = []  # the last weather reports, as the page reads them (_report)
        self.routes: dict = {}  # callsign: [unix s asked, [from IATA, from city, to IATA, to city] or None when not known]

    def state(self) -> dict:
        """all a restart needs to go on where this one stopped, as JSON (run.py saves it)"""
        return {
            "v": 1,
            "tracks": self.tracks,
            "metars": self.metars,
            "pub": self.pub,
            "guessed": sorted(self.guessed),
            "queue": [[h, t, m] for (h, t), m in self.queue.items()],
            "runway": self.runway,
            "horizon": None if self.horizon == -math.inf else self.horizon,
            "reports": self.reports,
            "routes": self.routes,
        }

    @classmethod
    def restore(cls, s: dict) -> "Live":
        """a Live from state(); an empty one from anything else"""
        L = cls()
        if not isinstance(s, dict) or s.get("v") != 1:
            return L
        L.tracks, L.pub = s["tracks"], s["pub"]
        L.metars = [tuple(m) for m in s["metars"]]
        L.guessed = {(h, t) for h, t in s["guessed"]}
        L.queue = {(h, t): m for h, t, m in s["queue"]}
        L.runway = tuple(s["runway"]) if s["runway"] else None
        L.horizon = -math.inf if s["horizon"] is None else s["horizon"]
        L.reports = s.get("reports", [])
        L.routes = s.get("routes", {})
        return L

    def weather(self, r: dict) -> None:
        """one report of aviationweather.gov's METAR API (JSON): its QNH for heights, and what the page draws of it"""
        t, altim = float(r["obsTime"]), r.get("altim")
        if isinstance(altim, (int, float)) and (t, altim) not in self.metars:
            self.metars = sorted(self.metars + [(t, altim)])[-200:]
        if not any(o[0] == t for o in self.reports):
            self.reports = sorted(self.reports + [_report(r)])[-8:]

    def take(self, t: float, answer: dict) -> None:
        """one answer of the feed, polled at unix s t"""
        build.take(self.tracks, t, answer, build.qnh_at(self.metars))

    def _prune(self, now: float) -> None:
        for h in list(self.tracks):
            fx = self.tracks[h]["fx"]
            if fx and fx[-1][0] < now - KEEP:
                del self.tracks[h]
                continue
            # a plane that stood still for hours: of its standing fixes older than half an hour, one in SPARSE_S is kept
            # (and the last), so no gap between them is long enough to split its flight (build.BREAK_S)
            old = [i for i, f in enumerate(fx) if f[0] < now - 1800]
            if len(old) > 2:
                keep, run = [], []
                for f in fx[: old[-1] + 1]:
                    if run and (not f[6] or (f[4] or 0) >= build.STILL_KT or math.dist(f[1:3], run[0][1:3]) >= 12):
                        keep += _sparse(run)
                        run = []
                    if f[6] and (f[4] or 0) < build.STILL_KT:
                        run.append(f)
                    else:
                        keep.append(f)
                keep += _sparse(run)
                fx[: old[-1] + 1] = keep
        self.guessed = {g for g in self.guessed if g[1] > now - KEEP}
        self.queue = {g: m for g, m in self.queue.items() if g[1] > now - KEEP}
        if len(self.joins) > 20000:
            self.joins.clear()

    def _stand_ins(self, flights: list, now: float) -> set:
        """a departure unseen for GUESS_S while it moved: a stand-in fix in the air past the runway the last departure took.
        Returns them as (hex, t it was last seen)."""
        trying: set = set()
        if not self.runway:
            return trying
        _, _, lift = self.runway
        for T in flights:
            fx = T["fx"]
            a = fx[-1]
            if not a[6] or (a[4] or 0) < build.GO_KT or T["flew"] or not GUESS_S < now - a[0] < STAND_IN_S - 150:
                continue
            T["fx"] = fx + [[a[0] + STAND_IN_S, *lift[1:]]]  # far enough ahead that a page never reaches it, within BREAK_S
            T["stand_in"] = now
            trying.add((T["hex"], a[0]))
        # each waits behind those already waiting (they are never seen there: a fix is all their way and wait takes)
        waiting = [self.queue[g] for g in trying if g in self.queue]
        for g in sorted(trying - set(self.queue), key=lambda g: g[1]):
            self.queue[g] = max(waiting) + QUEUE_M if waiting else 0.0
            waiting.append(self.queue[g])
        for T in flights:
            T["queue"] = {round(g[1], 1): m for g, m in self.queue.items() if g[0] == T["hex"] and m and (g in trying or g in self.guessed)}
        return trying

    def _commit(self, trying: set, H: float) -> None:
        """a guess pages were shown (the plane left where it was last seen, before H) holds from now on: when the plane is
        seen in the air, its roll is timed as a guessed one, so the way already shown stays. One not shown yet is dropped
        when its fix comes, and the plane is drawn as if no guess had been made."""
        for hx, a_t in trying:
            for key, P in self.pub.items():
                if not key.startswith(hx + "@"):
                    continue
                a = next((f for f in P["fx"] if abs(f[0] - a_t) < 0.6), None)
                if a and any(a_t < f[0] <= H and math.dist(f[1:3], a[1:3]) > 20 * M_PX for f in P["fx"]):
                    self.guessed.add((hx, a_t))

    def _active(self, now: float, H: float) -> list:
        """the flights a build can still change for pages: those seen since H - AFTER_S, and planes standing at their last fix
        (parked: they stand in others' way). Fixes before H - AFTER_S are left out (what pages had of them stays); each keeps
        the time its flight began, so its key does not change."""
        out, every = [], build.runs(self.tracks)
        starts: dict = {}
        for R in every:
            starts.setdefault(R["hex"], []).append(R["fx"][0][0])
        for R in every:
            fx, last = R["fx"], R["fx"][-1]
            # the plane's next flight, built or not: a parked plane is shown till then at most (build.park)
            R["next"] = min((t for t in starts[R["hex"]] if t > last[0]), default=None)
            standing = last[6] and (last[4] or 0) < build.STILL_KT
            if last[0] < H - AFTER_S and not (standing and last[0] > now - build.PARK_S - DELAY):
                continue
            i = max(0, next((k for k, f in enumerate(fx) if f[0] >= H - AFTER_S), len(fx)) - 1)  # with the fix before: a fill
            R["start"], R["fx"] = fx[0][0], fx[min(i, len(fx) - 2) :]  # from it may still be ahead of pages
            R["cut0"], R["last"], R["flew"] = R["fx"][0][0], last[0], any(not f[6] for f in fx)
            if last[6] and now - last[0] < build.BREAK_S:  # it may yet be seen again: held where it was last seen, not let go
                R["hold"] = HOLD_S
            out.append(R)
        return out

    def step(self, now: float) -> dict:
        """a build at unix s now: what a page fetching now plays, from now - DELAY - SHOW on"""
        H = max(self.horizon, now + SLACK - DELAY)  # pages may show what was published up to here: it stays
        self._prune(now)
        flights = self._active(now, H)
        trying = self._stand_ins(flights, now)
        notes: dict = {}
        guessed = self.guessed | trying
        answer, did = build.build(
            flights, DELAY, LAG, joins=self.joins, guess_runway=lambda p, T: (T["hex"], p["a"][0]) in guessed, notes=notes
        )
        real = [d for d in notes.get("deps", []) if d[0] < now - FEED_LAG]
        if real and (not self.runway or real[-1][0] > self.runway[0]):
            t, rb, b = real[-1]
            self.runway = (t, rb, [b[0], b[1], b[2], b[3], b[4], b[5], False, b[5]])
        new = {}
        for T in answer["ac"]:
            fx = [[f[0] + answer["t0"], *f[1:]] for f in T["fx"]]
            if T.get("stand_in"):  # nothing of the stand-in is shown: only the way to the runway and the wait there
                fx = [f for f in fx if f[0] <= now] or fx[:1]
                T["until"] = fx[-1][0] + HOLD_S
            elif "until" in T:
                T["until"] += answer["t0"]
            key = self._key(T, fx)
            T["span"] = (fx[0][0], fx[-1][0])  # the feed's fixes it was built from (a merge cuts fx, not this)
            drop = ("fx", "start", "cut0", "last", "flew", "stand_in", "queue", "next")
            new[key] = {**{k: v for k, v in T.items() if k not in drop}, "fx": fx}
        self.pub = self.merge(new, H)
        self._commit(trying, H)
        return self.answer(now)

    def _key(self, T: dict, fx: list) -> str:
        """a track's key: its plane and when its first fix was. One that _active cut short goes on under the key of the track
        pages have that it continues."""
        t1 = fx[0][0]
        if abs(t1 - T.get("cut0", -1e18)) < 0.6 and T["cut0"] > T["start"] + 0.6:
            on = [
                (P["span"][0], k)
                for k, P in self.pub.items()
                if k.startswith(T["hex"] + "@") and "^" not in k and P["span"][0] - 0.6 <= fx[-1][0] and t1 <= P["span"][1] + 0.6
            ]
            if on:
                return max(on)[1]
        return f"{T['hex']}@{round(t1)}"

    def merge(self, new: dict, H: float) -> dict:
        """what pages were given up to H stays, and the new build is taken after it. The old track is kept to its first fix
        past H, and the next one when the page's curve through H uses it (E: the last fix kept). Where the two disagree at E,
        the new way is blended in at under BLEND_V; past BLEND_M, or where only one of them shows the plane, the old track
        is retired at E (key^H: shown to E, then fading) and the new one goes on under the key (fading in)."""
        out = {}
        for key, nw in new.items():
            old = self.pub.get(key)
            if old is None or old["fx"][0][0] > H:
                out[key] = nw
                continue
            ofx, nfx = old["fx"], nw["fx"]
            k = sum(1 for f in ofx if f[0] <= H)
            if k < len(ofx):  # the old track goes on past H
                keep = ofx[: k + (2 if ofx[k][0] - ofx[k - 1][0] <= 30 else 1)]
                E = keep[-1][0]
                a = keep[-1]
            else:  # it ended by H: pages hold it there (parked) or let it go
                E, a = H, _shown(ofx, old.get("until"), H)
                keep = ofx + ([a] if a is not None and a[0] > ofx[-1][0] + 0.05 else [])
            b = _shown(nfx, nw.get("until"), E)
            tail = [f for f in nfx if f[0] > E + 0.05]
            if a is None and b is None:  # neither shows it at E: what the new build has after E is a new track
                kind = "same"
                if not tail:
                    out[key] = old
                    continue
                out[f"{key}^{round(H)}"], out[key] = old, {**nw, "fx": tail}
                self.counts["apart"] = self.counts.get("apart", 0) + 1
                continue
            gap = math.dist(a[1:3], b[1:3]) / M_PX if a is not None and b is not None else math.inf
            kind = "same" if gap < 0.5 else "joined" if gap < BLEND_M else "cut"
            # on the ground, a guess that ran ahead: wait where pages left it till the new way gets there
            if kind == "cut" and a is not None and a[6]:
                j = next((i for i, f in enumerate(tail) if f[6] and f[0] - E <= WAIT_S and math.dist(a[1:3], f[1:3]) < WAIT_M * M_PX), None)
                if j is not None and not _crowded(new, key, a, E, tail[j][0]):
                    # held still where it stopped: past 30 s apart a page draws a straight line, so the plane neither creeps nor wobbles
                    hold = [[max(E + 31, tail[j][0] - 31), *a[1:4], 0, a[5], 1]] if tail[j][0] - E > 31 else []
                    kind, tail = "waited", hold + tail[j:]
            self.counts[kind] = self.counts.get(kind, 0) + 1
            if kind == "cut":
                if a is not None:
                    out[f"{key}^{round(H)}"] = {**old, "fx": keep, **({"until": E + 4} if keep[-1][6] else {})}
                elif old["fx"][-1][0] > H - 120 or old.get("until", 0) > H - 120:
                    out[f"{key}^{round(H)}"] = old
                start = [[E + 0.1, *b[1:]]] if b is not None and (not tail or tail[0][0] > E + 0.2) else []
                if start or tail:
                    out[key] = {**nw, "fx": start + tail}
                continue
            if kind == "joined":  # the new way, shifted onto the old one at E and let go of at BLEND_V
                assert a is not None and b is not None  # a gap was measured between them
                dx, dy, w = a[1] - b[1], a[2] - b[2], max(10.0, gap / BLEND_V)
                tail = [[f[0], f[1] + dx * max(0.0, 1 - (f[0] - E) / w), f[2] + dy * max(0.0, 1 - (f[0] - E) / w), *f[3:]] for f in tail]
            m = {**{k_: v for k_, v in nw.items() if k_ not in ("fx", "until")}, "fx": keep + tail}
            if "until" in nw and (tail or nfx[-1][0] <= E):
                m["until"] = max(nw["until"], E) if a is not None else nw["until"]
            elif "until" in old and not tail:
                m["until"] = old["until"]
            out[key] = m
        for key, old in self.pub.items():  # not in this build (retired, or its fixes pruned): kept while a page may show it
            if key not in new and key not in out and (old["fx"][-1][0] > H - 120 or old.get("until", 0) > H - 120):
                out[key] = old
        return out

    def wants_route(self, now: float) -> str | None:
        """an airline's callsign on the map (three letters and a number) whose route was never asked for, or not lately"""
        for T in self.pub.values():
            cs = T.get("cs") or ""
            r = self.routes.get(cs)
            if CALLSIGN.match(cs) and (r is None or now - r[0] > (ROUTE_KEEP_S if r[1] else ROUTE_AGAIN_S)):
                return cs
        return None

    def route(self, cs: str, r: list | None, now: float) -> None:
        self.routes[cs] = [now, r]
        if len(self.routes) > ROUTES_MAX:  # the longest asked go
            for k in sorted(self.routes, key=lambda k: self.routes[k][0])[: len(self.routes) - ROUTES_MAX]:
                del self.routes[k]

    def published(self, now: float) -> None:
        """the answer built at now went to pages: they play it till the next one, PUBLISH + SLACK s on at most"""
        self.horizon = max(self.horizon, now + PUBLISH + SLACK - DELAY)

    def answer(self, now: float) -> dict:
        """for a page: the tracks that matter from the map's moment on, times in s after t0"""
        t0 = round(now - DELAY - SHOW)
        ac = []
        for key, T in self.pub.items():
            fx = T["fx"]
            if fx[-1][0] < t0 and not (fx[-1][6] and T.get("until", math.inf) > t0):
                continue
            # what came before t0 is not needed, but the two fixes just before it are: the page's curve uses them
            i = max(0, next((k for k, f in enumerate(fx) if f[0] >= t0), len(fx)) - 2)
            o = {k: v for k, v in T.items() if k not in ("fx", "stand_in", "span", "hold", "held")}
            o["k"] = key
            r = self.routes.get(T.get("cs") or "", [0, None])[1]
            if r and "MAA" not in (r[0], r[2]) and any(f[6] for f in fx):
                r = None  # on the ground at Chennai, so the callsign's route is another leg's (airlines reuse callsigns)
            if r:
                o["route"] = r
            if w := way(fx, now - DELAY, r):
                o["way"] = w
            o["fx"] = [[round(f[0] - t0, 1), *map(round, f[1:3]), round(f[3]), round(f[4]), round(f[5], 1), f[6]] for f in fx[i:]]
            if "until" in o:
                o["until"] = round(o["until"] - t0, 1)
            elif fx[-1][6]:  # a page shows a plane on the ground after its last fix only till `until`
                o["until"] = round(fx[-1][0] + 4 - t0, 1)
            ac.append(o)
        wx = [o for o in self.reports if o[0] <= now]
        return {"t0": t0, "built": round(now, 1), "delay": DELAY, "every": PUBLISH, "wx": wx[-2:], "ac": ac}


def _metres(dx: np.ndarray | float, dy: np.ndarray | float) -> np.ndarray | float:
    """an art px offset as metres on the ground (a metre east is (8, -4) px, a metre north (-8, -4))"""
    return np.hypot((dx - 2 * dy) / 16, (-2 * dy - dx) / 16)


@cache
def _runways() -> np.ndarray:
    """the runways' centre lines, art px"""
    N = build.network()
    return np.array([build.art(e, n) for e, n in N.P[N.on_runway]])


def _taxied(fx: list) -> str:
    """a flight first seen taxiing: 'arr' when it has gone over AWAY_M from the runways and as much towards the terminals,
    'dep' when it has gone the other way, '' otherwise. Tried on 8 Dec 2026's 290 flights that flew before or after, each
    as if first seen taxiing: right at 76% of the 6,732 moments they taxied, wrong at one"""
    moving = [f for f in fx if f[6] and f[4] >= 2]
    if len(moving) < 2:
        return ""
    a, b = moving[0], moving[-1]
    R = _runways()
    runway = float(np.min(_metres(R[:, 0] - b[1], R[:, 1] - b[2])) - np.min(_metres(R[:, 0] - a[1], R[:, 1] - a[2])))
    terminals = float(_metres(b[1] - TERMINALS[0], b[2] - TERMINALS[1]) - _metres(a[1] - TERMINALS[0], a[2] - TERMINALS[1]))
    if runway > AWAY_M and terminals < -AWAY_M:
        return "arr"
    if runway < -AWAY_M and terminals > AWAY_M:
        return "dep"
    return ""


def way(fx: list, m: float, route: list | None) -> str:
    """a plane on the ground at the map's moment m: 'arr' when it landed, 'dep' when it is on its way out, '' unknown.
    Back from m, flying first means it landed, and standing STAND_S first that it left a stand; then a take-off after m,
    a flight first seen on the ground below PUSH_KT, the way it taxied (_taxied), or its route from or to Chennai"""
    j = next((k for k in range(len(fx) - 1, -1, -1) if fx[k][0] <= m), -1)
    still = None
    for f in reversed(fx[: j + 1]):
        if not f[6]:
            return "arr"
        if f[4] >= build.STILL_KT:
            still = None
        elif still is None:
            still = f[0]
        elif still - f[0] >= STAND_S:
            return "dep"
    if any(not f[6] for f in fx[j + 1 :]) or (fx and fx[0][6] and fx[0][4] < PUSH_KT):
        return "dep"
    if w := _taxied(fx):
        return w
    if route:
        return "dep" if route[0] == "MAA" else "arr" if route[2] == "MAA" else ""
    return ""
