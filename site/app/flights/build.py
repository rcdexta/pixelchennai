"""The flights layer's builder: tracks of fixes (as the feed gives them) into what the page plays, one track per aircraft,
in AI-layer pixels. The page only plays it: every judgement about where a plane is and which way it points is made here.
qa/flights/check.js (in the map's own repository) measures the result over whole recorded days: overlaps, tail-first motion,
spins, jumps, grass. live.py runs it every few seconds on what the feed said lately.

The rules (8 Dec 2026, after a first version that moved planes backwards and through each other):
 1. A reported position is never moved. Only fresh fixes are kept (under 5 s old). Height is the pressure altitude corrected
    by the QNH of the METAR recorded beside it, in metres above the field.
 2. The nose is where the aircraft says it is: on the ground its true heading (the feed's track is stale there, present on a
    fifth of the fixes and often far off); in the air its track. A plane pushed back so moves tail first, as in life.
 3. The reported position is the GPS antenna's, about 13 m behind an airliner's nose whatever its length (planes parked at
    the gates sit 12 to 18 m behind the gate's nose point); the file gives the plane's middle.
 4. A plane standing still is held at the middle of its own fixes, so it does not twitch.
 5. Between two fixes nothing is made up unless the data has a hole: fixes close in time or place, or a roll the receivers
    saw, are joined as they are. A hole is filled along the airport's centre lines (taxi.py): a taxi; the way to the runway
    and the take-off roll; the landing roll and the way off. Nothing in a fill goes back on itself. Where no fill fits
    (a way too long for the time, no runway under the line), the track is broken: the plane fades out and in.
 6. A plane parked on an apron stays after its last fix (its transponder is off) until it is seen again, for 4 hours, or
    until another plane's outline would touch it: then it has left, and it goes first. A track that ends on a taxiway or a
    runway ends there: nothing parks on those.

delay=S, lag=L: what a map shown S seconds behind real time may play, when a fix reaches the page L s after it happens
(the feed's own delay, the build and the page's fetch): a fill can start no earlier than its second fix's time + L - S, and
until then the plane waits where it was seen.
answer: {"t0": unix s of the first fix, "t1": of the last, "ac": [{"hex", "cs" callsign, "r" registration, "type", "cat",
       "sz": [length m, span m, kind] from data/types.json, "until": s after t0 a parked plane is last shown,
       "fx": [[s after t0, x, y of its middle, height m, ground speed kt, nose deg, on the ground 0/1], ...]}, ...]}"""
# pyright: reportAttributeAccessIssue=false, reportOperatorIssue=false
# (Traffic's lists become arrays in freeze(), and a plan's step is a word or a fill: both on purpose)
import bisect
import collections
import copy
import json
import math
import os
import re
import zlib
from collections.abc import Callable
from functools import cache

import numpy as np

from .. import proj
from . import taxi

FIELD_FT, FRESH_S, BREAK_S, HPA_FT = 52, 5, 1200, 27.3        # the field's height; a fresh fix; a new flight after this gap; feet of altitude to a hPa of QNH
KT, DECL = 0.5144, -1.9                                        # m/s in a knot; Chennai's magnetic declination, degrees
ANT, STILL_KT, PARK_S = 13.0, 1.0, 4 * 3600                    # m from nose to antenna; a standing plane's speed; how long a silent parked plane stays
TAXI, VMIN, VMAX, ROLL_OUT = 8.0, 2.5, 22.0, 12.0              # m/s: taxi speed in a fill; the slowest and fastest a taxi fill may need; a landing roll ends at this
PUSH = 2.0                                                     # m/s: a pushback's speed in a fill
CALL = re.compile(r'[A-Z0-9]{2,8}')                            # a callsign as sent: '@@@@@@@@' is one sent empty, and is none
ACC, BRAKE, ACC_MAX, BRAKE_MAX = 2.2, 2.0, 4.5, 4.0            # m/s2: how a take-off roll speeds up and a landing roll slows down with ease, and at the very most
CELL, VDP, HOLD = 4.0, 12.0, 90.0                              # m, m/s, m: the grid a fill is timed on around other planes; the fastest it may taxi there; the holding point's distance from the runway
BEHIND = 75.0                                                  # m: a departure that cannot wait at its holding point (another plane is there) waits this much farther back, and again
LAG, GO_KT = 10.0, 3.0                                         # s: how long after it happens a fix is on the live map's server (the feed's own delay and one poll); a departure last seen this fast (kt) is going


def art(e, n):
    a = proj.A
    return 2 * (a[0] * e + a[1] * n + a[2]), 2 * (a[3] * e + a[4] * n + a[5])


def qnh_at(metars):
    """the QNH (hPa) at a time, from the airport's weather reports [(obsTime unix s, altim hPa), ...]"""
    met = sorted(metars); mt = [m[0] for m in met]
    return lambda t: met[max(0, bisect.bisect_right(mt, t) - 1)][1] if met else 1013.25


def take(tracks, t, answer, qnh):
    """one answer of the feed, polled at unix s t, into tracks {hex: {'hex', 'cs', 'r', 'type', 'cat', 'fx': [[t, e, n, h m,
    gs kt, track, ground, heading], ...]}}. Only fresh positions are kept (rule 1)."""
    for a in answer.get('aircraft') or answer.get('ac') or []:
        if 'lat' not in a or a.get('seen_pos', 99) > FRESH_S: continue
        alt = a.get('alt_baro'); g = alt == 'ground'
        h = 0.0 if g else max(0.0, (alt + (qnh(t) - 1013.25) * HPA_FT - FIELD_FT) * 0.3048) if isinstance(alt, (int, float)) else None
        if h is None: continue
        T = tracks.setdefault(a['hex'], {'hex': a['hex'], 'fx': []}); fx = T['fx']
        for f in ('flight', 'r', 't', 'category'):
            v = a[f].strip() if isinstance(a.get(f), str) else ''
            if v and (f != 'flight' or CALL.fullmatch(v)): T[{'flight': 'cs', 't': 'type', 'category': 'cat'}.get(f, f)] = v
        tf = t - a.get('seen_pos', 0); e, n = proj.utm(a['lat'], a['lon'])
        if fx and tf <= fx[-1][0]: continue
        if fx and fx[-1][6] == g and abs(fx[-1][1] - e) < 0.15 and abs(fx[-1][2] - n) < 0.15 and tf - fx[-1][0] < 30: continue
        hd = a.get('true_heading', a['mag_heading'] + DECL if 'mag_heading' in a else None)
        fx.append([tf, e, n, h, a.get('gs'), a.get('track'), g, hd])


def runs(tracks):
    """the tracks split where a plane was unseen for BREAK_S: one flight each"""
    out = []
    for T in tracks.values():
        run = []
        for f in T['fx']:
            if run and f[0] - run[-1][0] > BREAK_S: out.append({**T, 'fx': run}); run = []
            run.append(f)
        if run: out.append({**T, 'fx': run})
    return out


def noses(fx):
    """rule 2: fixes [t, e, n, h, gs kt, nose, ground 0/1]; the nose is None where it is not reported and not plain (point() settles those)"""
    rows = []
    for i, f in enumerate(fx):
        t, e, n, h, gs, trk, g, hd = f; p, q = fx[max(0, i - 1)], fx[min(len(fx) - 1, i + 1)]
        # the way it travels and how fast, from the positions: across both neighbours when they are within 20 s, else to the nearer one
        u, w = next(((u, w) for u, w in ((p, q), (f, q), (p, f)) if 0 < w[0] - u[0] <= 20), (f, f)); d, span = math.dist(u[1:3], w[1:3]), w[0] - u[0]
        if not span:                                    # no neighbour within 20 s. In the air: towards the next fix (or from the last) within 2 minutes.
            wide = 120 if not g else 90 if (gs or 0) >= 8 else 0     # On the ground, above pushback speed: the way it came, within 90 s
            u, w = next(((u, w) for u, w in (((f, q), (p, f)) if not g else ((p, f),)) if 0 < w[0] - u[0] <= wide), (f, f)); d, span = math.dist(u[1:3], w[1:3]), w[0] - u[0]
        rows.append((taxi.bearing(u[1:3], w[1:3]) if d > 20 else None, d / span if span else None))
    # a heading that is far off the way of travel above pushback speed is wrong; a track where that is common has a broken source (one 757 reports 3 degrees all day)
    fast = [(hd, mb) for (t, e, n, h, gs, trk, g, hd), (mb, v) in zip(fx, rows) if g and hd is not None and mb is not None and v > 5]
    broken = sum(taxi.off(hd, mb) > 60 for hd, mb in fast) >= max(3, 0.3 * len(fast))
    out, last = [], None
    for (t, e, n, h, gs, trk, g, hd), (mb, v) in zip(fx, rows):
        if gs is None or (not g and gs < 30): gs, trk = (v or 0.0) / KT, trk if gs is None else None      # no speed, or a bad one in the air: from the positions
        if not g: nose = trk if trk is not None else mb                                       # (an air fix with neither gets its nose from point())
        else:
            plain = mb if mb is not None and (v > 5 or (gs or 0) >= 8) else None             # nose first, when it plainly moves
            nose = plain if hd is None or broken or (plain is not None and taxi.off(hd, plain) > 60) else hd
        last = nose if nose is not None else last; out.append([t, e, n, h, gs, None if nose is None else nose % 360, 1 if g else 0])
    return out


def point(run):
    """rule 2 for a plane that reports no heading on the ground (an older transponder): nose first along the finished track
    while it moves, and as it was while it stands"""
    last = None
    for i, f in enumerate(run):
        if f[5] is None:
            p, q = run[max(0, i - 1)], run[min(len(run) - 1, i + 1)]
            way = next(((u, w) for u, w in ((p, q), (f, q), (p, f)) if math.dist(u[1:3], w[1:3]) > 5), None)
            f[5] = taxi.bearing(way[0][1:3], way[1][1:3]) if way and (f[4] >= 2 or last is None) else last
        last = f[5]
    nxt = 0.0
    for f in reversed(run):
        if f[5] is None: f[5] = nxt
        nxt = f[5]


def settle(fx):
    """rule 4: a run of standing fixes becomes two, at the run's median place and mean heading. A stray fix or two over 12 m
    off (a reflection off the terminal) is dropped when the run goes on at the same place."""
    still = lambda f: f[6] and f[4] < STILL_KT
    out, i = [], 0
    while i < len(fx):
        f, run, j = fx[i], [fx[i]], i
        if still(f):
            k = i + 1
            while k < len(fx) and still(fx[k]):
                if math.dist(fx[k][1:3], f[1:3]) < 12: run.append(fx[k]); j = k
                elif k - j > 2 or math.dist(fx[k][1:3], f[1:3]) > 60: break
                k += 1
        if len(run) > 1:
            e, n = np.median([r[1] for r in run]), np.median([r[2] for r in run])
            known = [math.radians(r[5]) for r in run if r[5] is not None]
            a = math.degrees(math.atan2(sum(map(math.sin, known)), sum(map(math.cos, known)))) % 360 if known else None
            out += [[run[0][0], e, n, 0.0, 0.0, a, 1], [run[-1][0], e, n, 0.0, 0.0, a, 1]]
        else: out.append(f)
        i = j + 1
    return out


def arc(path): return np.concatenate([[0], np.cumsum(np.hypot(*np.diff(path, axis=0).T))])


def middle(f, back):
    """a fix moved from the antenna to the plane's middle (rule 3), when its nose is known"""
    return f if f[5] is None else [f[0], f[1] - back * math.sin(math.radians(f[5])), f[2] - back * math.cos(math.radians(f[5])), *f[3:]]


class Traffic:
    """Where every plane is on the ground, second by second: the parts of all tracks that the receivers saw, and the fills
    timed so far. A fill is timed around it (rule 5): what is known is not walked through."""
    def __init__(self): self.t, self.e, self.n, self.r, self.i, self.still, self.more = [], [], [], [], [], [], []

    def seen(self, i, r, back, a, b):
        """two fixes of plane i that are joined as they are (r: the radius of the circle round its outline; back: from its antenna to its middle)"""
        if not (a[6] or b[6]): return
        a, b = middle(a, back), middle(b, back)
        if math.dist(a[1:3], b[1:3]) < 1: self.still.append((a[0], b[0], a[1], a[2], r, i)); return
        m = max(1, int(b[0] - a[0]))
        for k in range(m + 1):
            f = k / m
            if a[3] + (b[3] - a[3]) * f < 3:
                self.t.append(a[0] + (b[0] - a[0]) * f); self.e.append(a[1] + (b[1] - a[1]) * f); self.n.append(a[2] + (b[2] - a[2]) * f); self.r.append(r); self.i.append(i)

    def freeze(self):
        o = np.argsort(self.t); self.t, self.e, self.n, self.r, self.i = (np.array(v)[o] for v in (self.t, self.e, self.n, self.r, self.i))

    def add(self, i, r, back, fixes):
        """a stretch of plane i settled later: a timed fill, or a join kept after no fill fitted"""
        f = np.array([middle(q, back)[:3] for q in fixes if q[3] < 3], float)
        if len(f) > 1: self.more.append((i, r, f, f[:, 1:].min(0), f[:, 1:].max(0)))

    def near(self, path, t0, t1, me, reach=120.0):
        """the other planes' middles within reach of a path between two times: rows of (t, e, n, r)"""
        lo, hi = path.min(0) - reach, path.max(0) + reach; a, b = np.searchsorted(self.t, [t0, t1]); q = slice(a, b)
        m = (self.i[q] != me) & (self.e[q] > lo[0]) & (self.e[q] < hi[0]) & (self.n[q] > lo[1]) & (self.n[q] < hi[1])
        out = [np.column_stack([self.t[q][m], self.e[q][m], self.n[q][m], self.r[q][m]])]
        for s0, s1, e, n, r, i in self.still:
            if i != me and s1 > t0 and s0 < t1 and lo[0] < e < hi[0] and lo[1] < n < hi[1]:
                tt = np.arange(max(s0, t0), min(s1, t1) + 1.0); out.append(np.column_stack([tt, np.full(len(tt), e), np.full(len(tt), n), np.full(len(tt), r)]))
        for i, r, f, flo, fhi in self.more:
            if i != me and f[-1, 0] > t0 and f[0, 0] < t1 and (fhi > lo).all() and (flo < hi).all():
                tt = np.arange(max(f[0, 0], t0), min(f[-1, 0], t1) + 1.0)
                out.append(np.column_stack([tt, np.interp(tt, f[:, 0], f[:, 1]), np.interp(tt, f[:, 0], f[:, 2]), np.full(len(tt), r)]))
        return np.vstack(out)


def flex(path, t0, t1, me, r, back_m, traffic, go_first, hold=0.0, pace=TAXI):
    """Rule 5, when a taxi along a path has time to spare between t0 and t1: a profile [(t, metres along)]. The plain choice
    is taken when it meets no one: a steady pace, or (too slow for that) taxi speed with the wait before or after. Else the
    plane moves up as early as the others allow and never through one: every second it is in a cell of CELL metres that is
    free, reachable from where it was, and from which the end can still be reached in time.
    hold: the path ends on a runway, and the plane waits this many metres short of it (the holding point), going on only in
    time for its roll; it waits on the runway itself only when nothing else keeps it clear of the others."""
    s = arc(path); P, dt = s[-1], t1 - t0; hold = hold if P > hold + 30 and dt > (P + hold) / pace else 0.0; H, line = P - hold, 1.5 * hold / pace + 2
    cand = [(t0, 0.0), (t0 + H / pace, H), (t1 - hold / pace, H), (t1, P)] if hold else \
        [(t0, 0.0), (t1, P)] if P / dt >= min(VMIN, pace * 0.6) else [(t0, 0.0), (t0 + P / pace, P), (t1, P)] if go_first else [(t0, 0.0), (t1 - P / pace, 0.0), (t1, P)]
    obs = traffic.near(path, t0, t1, me)
    if not len(obs): return cand
    def mid(d):                                                                         # the plane's middle when its antenna is d metres along the path
        fe, fn = np.interp(np.clip(d + 4, 0, P), s, path[:, 0]) - np.interp(np.clip(d - 4, 0, P), s, path[:, 0]), np.interp(np.clip(d + 4, 0, P), s, path[:, 1]) - np.interp(np.clip(d - 4, 0, P), s, path[:, 1])
        L = np.maximum(1e-6, np.hypot(fe, fn)); return np.interp(d, s, path[:, 0]) - back_m * fe / L, np.interp(d, s, path[:, 1]) - back_m * fn / L
    sm = np.interp(obs[:, 0], [q[0] for q in cand], [q[1] for q in cand]); me_, mn_ = mid(sm)
    d = np.hypot(me_ - obs[:, 1], mn_ - obs[:, 2])
    if not ((d < obs[:, 3] + r) & (sm > 2 * CELL) & (sm < P - 2 * CELL)).any(): return cand
    n, K, step = max(1, math.ceil(P / CELL)), int(dt), math.ceil(VDP / CELL)
    if K < 2 or P / dt > 0.9 * VDP: return cand
    cs = np.linspace(0, P, n + 1); ce, cn = mid(cs)
    blocked = np.zeros((K + 1, n + 1), bool)
    np.logical_or.at(blocked, np.clip(np.rint(obs[:, 0] - t0).astype(int), 0, K), np.hypot(ce[None] - obs[:, 1:2], cn[None] - obs[:, 2:3]) < (obs[:, 3:4] + r))
    blocked[:3, :3] = False; blocked[-3:, -3:] = False                                  # its two fixes are true whoever stands near
    reach = np.zeros_like(blocked); reach[0, 0] = True
    for k in range(1, K + 1):
        nb = ~blocked[k]; cur = reach[k - 1]; acc = cur & nb
        for _ in range(step): cur = np.concatenate([[False], cur[:-1]]) & nb; acc |= cur
        reach[k] = acc
    if not reach[K, n]: return flex(path, t0, t1, me, r, back_m, traffic, go_first, hold + BEHIND, pace) if hold and P > hold + BEHIND + 30 else cand
    back = np.zeros_like(blocked); back[K, n] = True
    for k in range(K - 1, -1, -1):
        nb = ~blocked[k + 1]; cur = back[k + 1] & nb; acc = cur.copy()                    # where it is a second later must be free then
        for _ in range(step): cur = np.concatenate([cur[1:], [False]]); acc |= cur; cur = cur & nb
        back[k] = acc
    ok, c, prof, pace, ch = reach & back, 0, [(t0, 0.0)], math.ceil(pace / CELL), int(H / CELL)
    for k in range(1, K + 1):                                                           # taxi speed when it can, faster only when it must; short of the runway until its time
        nb = ~blocked[k]; can = [j for j in range(step + 1) if c + j <= n and ok[k, c + j] and nb[c + 1:c + j + 1].all()]
        short = [j for j in can if c + j <= ch] if hold and k < K - line else []
        c += max([j for j in (short or can) if j <= pace] or [min(short or can)])
        prof.append((t0 + k, float(cs[c])))
    return prof + [(t1, P)]


def roll_profile(path, v0, v1, t0, t1):
    """along a path from v0 to v1 m/s, the speed changing evenly, in the time given (all faster or slower alike when that is not 2 P / (v0 + v1))"""
    P = taxi.length(path); T = 2 * P / max(0.1, v0 + v1); a = (v1 - v0) / T
    return [(t0 + (t1 - t0) * u / T, min(P, v0 * u + a * u * u / 2)) for u in np.arange(0, T, 1.0)] + [(t1, P)]


def sample(path, prof, reverse=False, back=0.0, lead=None):
    """fixes from a profile [(t, metres along the path)]: one a second while the plane moves, one at each end of a wait; reverse: it moves tail first.
    The path is the antenna's. Nose first, the plane's middle keeps to it too, back metres behind (lead: the way before
    the path, ending at its start), as main wheels follow a nose wheel, and the nose points from the middle to the
    antenna: so the middle neither slides sideways nor swings wide round a corner (rule 3 puts it there from the nose)"""
    s = arc(path); ts, ss = np.array([q[0] for q in prof]), np.array([q[1] for q in prof])
    tt = np.unique(np.concatenate([ts, np.arange(math.ceil(ts[0]), ts[-1], 1.0)])); sm = np.interp(tt, ts, ss)
    keep = np.ones(len(tt), bool); keep[1:-1] = (np.abs(sm[1:-1] - sm[:-2]) > 0.01) | (np.abs(sm[2:] - sm[1:-1]) > 0.01)
    tt, sm = tt[keep], sm[keep]; at = lambda d, k: np.interp(np.clip(sm + d, 0, s[-1]), s, path[:, k])
    if reverse or back <= 0 or lead is None: nose = (np.degrees(np.arctan2(at(4, 0) - at(-4, 0), at(4, 1) - at(-4, 1))) + (180 if reverse else 0)) % 360
    else:
        way = np.vstack([lead[:-1], path]); w = arc(way) - arc(lead)[-1]                 # metres along, 0 where the path starts
        nose = np.degrees(np.arctan2(at(0, 0) - np.interp(sm - back, w, way[:, 0]), at(0, 1) - np.interp(sm - back, w, way[:, 1]))) % 360
    v = np.gradient(sm, tt) if len(tt) > 1 else np.zeros(len(tt))
    return [[float(tt[k]), float(at(0, 0)[k]), float(at(0, 1)[k]), 0.0, float(abs(v[k])) / KT, float(nose[k]), 1] for k in range(len(tt))]


def timed(spec, me, r, back, traffic):
    """The fixes of a fill (rule 5), or None when it does not fit the time. Its legs, ('taxi', path) and
    ('roll', path, v0, v1), are timed between spec t0 and t1."""
    legs, t0, t1 = spec['legs'], spec['t0'], spec['t1']; pace = PUSH if spec.get('reverse') else TAXI
    nat = [taxi.length(l[1]) / pace if l[0] == 'taxi' else 2 * taxi.length(l[1]) / max(0.1, l[2] + l[3]) for l in legs]
    avail, total = t1 - t0, sum(nat); rolls = sum(d for l, d in zip(legs, nat) if l[0] == 'roll'); lone = rolls == total
    if avail <= 2: return None
    # kr, kt: how much longer than natural the rolls and the taxis take. A roll between two fixes on the runway (alone) takes
    # the time there is; a roll beside a taxi is never hurried, the taxi is (to 1.8 times at most), and spare time is the taxi's
    kr = avail / total if lone and not (spec.get('wait') and avail > total) else 1.0
    kt = 1.0 if lone or avail >= total else (avail - rolls) / (total - rolls)
    if kr < 0.55 or kt < 0.55: return None
    spare, t, out = avail - rolls * kr - (total - rolls) * kt, t0, []
    p0, h0 = legs[0][1][0], spec['a'][5] if math.dist(spec['a'][1:3], legs[0][1][0]) < 1 and spec['a'][5] is not None else taxi.bearing(legs[0][1][0], legs[0][1][min(2, len(legs[0][1]) - 1)])
    lead = np.array([p0 - back * np.array([math.sin(math.radians(h0)), math.cos(math.radians(h0))]), p0])   # the plane as it stands at the start: its middle behind along its nose
    for l, d in zip(legs, nat):
        if l[0] == 'taxi': prof = flex(l[1], t, t + d * kt + spare, me, r, back, traffic, spec.get('go_first', True), spec.get('hold', HOLD) if spec['kind'] == 'takeoff' else 0.0, pace) if spare > 1 else [(t, 0.0), (t + d * kt + spare, taxi.length(l[1]))]; t += d * kt + spare; spare = 0.0
        else: t += spare if lone else 0.0; prof = ([(t0, 0.0)] if lone and spare > 1 else []) + roll_profile(l[1], l[2], l[3], t, t + d * kr); t += d * kr; spare = 0.0 if lone else spare
        out += sample(l[1], prof, spec.get('reverse', False), back, lead); lead = np.vstack([lead[:-1], l[1]])
    fx = []
    for f in spec.get('pre', []) + out + spec.get('post', []):
        if f[0] > (fx[-1][0] if fx else spec['a'][0]) + 0.05 and f[0] < spec['b'][0] - 0.05: fx.append(f)
    return fx


def clear(pa, pb, G):
    """is the straight line between two ground points on pavement (under 15% of it on the art's grass)"""
    n = max(2, int(math.dist(pa, pb) / 10)); bad = 0
    for k in range(n + 1):
        x, y = art(pa[0] + (pb[0] - pa[0]) * k / n, pa[1] + (pb[1] - pa[1]) * k / n); bad += G(x, y) == 1
    return bad <= 0.15 * (n + 1)


def bend(a, b):
    """Rule 5 for two ground fixes joined without the network: a path that leaves the first along its nose and reaches the
    second along its nose, as a plane must (a cubic through both). Tail first when both ends say so: a pushback.
    Returns (path, tail first), or None when the straight line is as good or the two ends disagree (then they are joined straight)."""
    if a[5] is None or b[5] is None: return None
    pa, pb = np.array(a[1:3]), np.array(b[1:3]); d, ch = math.dist(pa, pb), taxi.bearing(pa, pb); oa, ob = taxi.off(ch, a[5]), taxi.off(ch, b[5])
    rev = oa > 110 and ob > 110
    if (not rev and max(oa, ob) > 80) or (rev and min(oa, ob) < 110) or max(180 - oa if rev else oa, 180 - ob if rev else ob) < 12: return None
    unit = lambda h: np.array([math.sin(math.radians(h)), math.cos(math.radians(h))]) * (-1 if rev else 1); k = min(d / 2.5, 70.0)
    c1, c2, u = pa + unit(a[5]) * k, pb - unit(b[5]) * k, np.linspace(0, 1, max(8, int(d / 5)))[:, None]
    return (1 - u) ** 3 * pa + 3 * (1 - u) ** 2 * u * c1 + 3 * (1 - u) * u ** 2 * c2 + u ** 3 * pb, rev


def on_pavement(path, G):
    """is a path on pavement (under 15% of its points on the art's grass)"""
    return sum(G(*art(e, n)) == 1 for e, n in path) <= 0.15 * len(path)


def split(path, door):
    """a path cut at its point nearest the runway's door: the part before, the part after"""
    k = int(np.hypot(*(path - door).T).argmin()); k = min(max(k, 1), len(path) - 2)
    return path[:k + 1], path[k:]


def roll_out(a, to, rb, vb, N, avail):
    """rule 5: from ground fix a to point `to` on a runway (bearing rb), reached at vb m/s, avail seconds later: the way to
    the runway and the roll, as a fill's legs and flags. None when there is no such way.
    The door onto the runway is the nearest by taxiway that the time allows and that leaves a roll the plane can do; a roll
    shorter than is easy costs its shortfall in metres, so the plane's own junction wins over a detour to a longer roll."""
    pa, va = np.array(a[1:3]), a[4] * KT
    u = np.array([math.sin(math.radians(rb)), math.cos(math.radians(rb))]); rel = to - pa; behind, side = rel @ u, abs(rel[0] * u[1] - rel[1] * u[0])
    if side < 45 and N.project(*pa, 45, runway=True):                                  # already on the runway: roll on from here
        return None if behind < 60 else {'legs': [('roll', np.array([pa + (to - pa) * i / 20 for i in range(21)]), max(va, 0.5), vb)], 'wait': va < 1.5}
    sa, hit = N.lines(*pa), N.chain(*to, rb, back=True)
    if not sa or not hit: return None
    dist, back = N.grow(sa, a[5], not_along=rb); best = None
    for i, d in zip(*hit):
        c = N.at(dist, i, rb) if N.door[i] and d >= vb * vb / (2 * ACC_MAX) else None
        if not c or c[0] / (TAXI / 0.55) + 2 * d / (TAXI + vb) > avail: continue         # even hurrying, it would not be there in time
        cost = c[0] + max(0.0, vb * vb / (2 * ACC) - d)
        if best is None or cost < best[0]: best = (cost, c[1], i)
    if not best: return None
    door = N.P[best[2]]; line = N.trace(back, best[1]); da = math.dist(pa, line[0])
    mid = taxi.cut(line, 1.5 * da if da > 3 else 0, 0)
    k = int(np.nonzero(hit[0] == best[2])[0][0])                                        # the roll keeps to the runway from the door to `to`
    path = taxi.smooth(np.vstack([[pa]] + ([mid] if mid is not None else [[door]]) + [N.P[hit[0][:k][::-1]], [to]]))
    way, roll = split(path, door)
    return {'legs': [('taxi', way), ('roll', roll, TAXI, vb)], 'go_first': True}


def roll_in(td, rb, va, b, N, avail):
    """rule 5: from point td on a runway (bearing rb), passed at va m/s, to ground fix b avail seconds later: the roll and the
    way off the runway. The door off the runway is the one with the shortest way in all that the time allows and that
    leaves a roll the plane can brake in."""
    pb, vb = np.array(b[1:3]), b[4] * KT
    u = np.array([math.sin(math.radians(rb)), math.cos(math.radians(rb))]); rel = pb - td; ahead, side = rel @ u, abs(rel[0] * u[1] - rel[1] * u[0])
    if side < 45 and N.project(*pb, 45, runway=True):                                  # b still on the runway: roll straight to it
        return None if ahead < 60 else {'legs': [('roll', np.array([td + (pb - td) * i / 20 for i in range(21)]), va, max(vb, 3.0))]}
    sb, hit = N.lines(*pb), N.chain(*td, rb)
    if not sb or not hit: return None
    dist, back = N.grow(sb, None, not_along=rb); best = None                            # searched from b: the way is walked the other way round
    for i, d in zip(*hit):
        c = N.at(dist, i, (rb + 180) % 360) if N.door[i] and d >= max(100.0, (va * va - ROLL_OUT ** 2) / (2 * BRAKE_MAX)) else None
        if not c or 2 * d / (va + min(va, ROLL_OUT)) + c[0] / (TAXI / 0.55) > avail: continue
        cost = c[0] + d + max(0.0, (va * va - ROLL_OUT ** 2) / (2 * BRAKE) - d)
        if best is None or cost < best[0]: best = (cost, c[1], i)
    if not best: return None
    door = N.P[best[2]]; line = N.trace(back, best[1])[::-1]; db = math.dist(pb, line[-1])
    mid = taxi.cut(line, 0, 1.5 * db if db > 3 else 0)
    k = int(np.nonzero(hit[0] == best[2])[0][0])
    path = taxi.smooth(np.vstack([[td], N.P[hit[0][:k]]] + ([mid] if mid is not None else [[door]]) + [[pb]]))
    roll, way = split(path, door)
    return {'legs': [('roll', roll, va, min(va, ROLL_OUT)), ('taxi', way)], 'go_first': True}


def between(a, b, N, G):
    """Rule 5 for one pair of fixes: 'seen' (joined as they are), 'break' (the track ends at a), or a fill to be timed:
    {'kind', 'legs', 't0', 't1', 'pre', 'post' (fixes at touchdown and lift-off), 'else' (what to do when it does not fit)}"""
    dt, d, va, vb, pa, pb = b[0] - a[0], math.dist(a[1:3], b[1:3]), a[4] * KT, b[4] * KT, tuple(a[1:3]), tuple(b[1:3])
    ch = taxi.bearing(pa, pb) if d > 1 else 0.0
    aside = lambda f, q: abs((q[1] - f[1]) * math.cos(math.radians(f[5])) - (q[2] - f[2]) * math.sin(math.radians(f[5])))   # how far fix q lies off the line of f's nose
    rolling = lambda v: (abs(d - (va + vb) / 2 * dt) <= 0.35 * d + 80 and v >= 15       # the two fixes agree with one steady, straight run: each lies on the line of the other's nose
                         and all(f[5] is None or (taxi.off(ch, f[5]) < 10 and aside(f, q) < 20) for f, q in ((a, b), (b, a))))
    fill = lambda kind, legs, other, **kw: None if legs is None else {'kind': kind, 't0': a[0], 't1': b[0], 'a': a, 'b': b, 'else': other, **legs, **kw}
    if a[6] and b[6]:
        if dt <= 8 or d < 40 or rolling(min(va, vb)): return 'seen'
        straight = 'seen' if d / dt <= VMAX and clear(pa, pb, G) else 'break'
        cv = bend(a, b)                                                                 # off the network, or straight along it: a curve that honours both noses, when one fits
        curve = fill('curve', {'legs': [('taxi', cv[0])], 'go_first': va >= 1.5, 'reverse': cv[1]}, straight) if cv and on_pavement(cv[0], G) else straight
        if vb >= 15 > va and b[5] is not None and N.project(*pb, 45, runway=True) and (rb := N.runway_bearing(*pb, b[5])) is not None:   # b is mid-roll: the take-off roll was half seen
            if f := fill('takeoff', roll_out(a, np.array(pb), rb, vb, N, dt), straight, rb=rb): return f
        if va >= 15 > vb and a[5] is not None and N.project(*pa, 45, runway=True) and (rb := N.runway_bearing(*pa, a[5])) is not None:   # a is mid-roll: the landing roll was half seen
            if f := fill('landing', roll_in(np.array(pa), rb, va, b, N, dt), straight): return f
        line = N.way(pa, pb, a[5])
        if line is None: return curve
        path = taxi.join(pa, line, pb)
        if taxi.stray(path, pa, pb) <= 8 and d / dt <= VMAX: return curve                # the way is the straight line: nothing more to add
        return fill('taxi', {'legs': [('taxi', path)], 'go_first': va >= 1.5}, straight)
    other = 'break' if dt > 20 else 'seen'
    if a[6]:                                                                            # a take-off: lift-off is worked out from b, 6 m along for each m of height and 300 m before the runway's end
        if dt <= 4 or rolling(va): return 'seen'
        vb = max(60.0, vb); hit = N.ray(*pb, b[5], back=True) if b[5] is not None else None
        if not hit: return other
        k = int(np.abs(hit[1] - max(6 * b[3], hit[1][0] + 300)).argmin()); lo, t_air = N.P[hit[0][k]], hit[1][k] / vb; rb = N.runway_bearing(*lo, b[5])
        return other if rb is None else fill('takeoff', roll_out(a, lo, rb, vb, N, dt - t_air), other, rb=rb, t1=b[0] - t_air, post=[[b[0] - t_air, lo[0], lo[1], 0.0, vb / KT, rb, 1]]) or other
    if b[6]:                                                                            # a landing: touchdown is worked out from a, on a 3 degree glide and 300 m past the runway's start
        if dt <= 4 or rolling(vb): return 'seen'
        va = max(60.0, va); hit = N.ray(*pa, a[5]) if a[5] is not None else None
        if not hit: return other
        k = int(np.abs(hit[1] - max(19 * a[3], hit[1][0] + 300)).argmin()); td, t_air = N.P[hit[0][k]], hit[1][k] / va; rb = N.runway_bearing(*td, a[5])
        return other if rb is None else fill('landing', roll_in(td, rb, va, b, N, dt - t_air), other, t0=a[0] + t_air, pre=[[a[0] + t_air, td[0], td[1], 0.0, va / KT, rb, 1]]) or other
    return 'break' if dt > 90 else 'seen'


def join(a, b, N, G, joins=None):
    """between(), kept in joins (a dict) when given: its answer depends only on the two fixes, and finding the way is most of
    a build's time. A copy is handed out, since build() changes a plan's start."""
    if joins is None: return between(a, b, N, G)
    k = (*a, *b)
    if k not in joins: joins[k] = between(a, b, N, G)
    v = joins[k]
    return copy.deepcopy(v) if isinstance(v, dict) else v


def rects(f, L, S, grow=0.0):
    """a plane's outline on the ground at fix f (its middle): fuselage and wings as two rectangles of corners"""
    r = (3.1 if L > 60 else 2.8 if L > 50 else 2.0 if L > 30 else 1.3) + grow; sh, ch = math.sin(math.radians(f[5])), math.cos(math.radians(f[5]))
    box = lambda x0, x1, w: [(f[1] + x * sh + y * ch, f[2] + x * ch - y * sh) for x, y in ((x0, -w), (x0, w), (x1, w), (x1, -w))]
    return [box(-L / 2 - grow, L / 2 + grow, r), box(-0.12 * L - grow, 0.13 * L + grow, S / 2 + grow)]


def cross(A, B):
    for P in (A, B):
        for i in range(4):
            a, b = P[i], P[(i + 1) % 4]; nx, ny = b[1] - a[1], a[0] - b[0]
            pa, pb = [q[0] * nx + q[1] * ny for q in A], [q[0] * nx + q[1] * ny for q in B]
            if max(pa) <= min(pb) or max(pb) <= min(pa): return False
    return True


def park(out, G):
    """rule 6: each track's 'until'. Returns how many parked planes left early because another came. A track with 'hold'
    (live.py: one last seen on the ground a short while ago, that may yet be seen again) is held where it was last seen for
    that many s, as a parked one is, and leaves early in the same way."""
    by = collections.defaultdict(list)
    for T in sorted(out, key=lambda T: T['fx'][0][0]): by[T['hex']].append(T)
    for L in by.values():
        for T, nxt in zip(L, L[1:] + [None]):
            f = T['fx'][-1]; T['parked'] = bool(f[6] and f[4] < STILL_KT and G(*art(f[1], f[2])) not in (1, 3))
            later = nxt['fx'][0][0] if nxt else T.get('next') or 1e18                     # the plane's next flight (live.py: one outside this build too)
            T['held'] = bool(f[6] and not T['parked'] and T.get('hold') and later == 1e18)
            if f[6]: T['until'] = min(f[0] + PARK_S, later) if T['parked'] else min(f[0] + (T['hold'] if T['held'] else 20), later)
    arr = [(np.array([f[0] for f in T['fx']]), np.array([f[1:3] for f in T['fx']]), np.array([f[3] for f in T['fx']])) for T in out]
    left = 0
    for T in out:
        if not T.get('parked') and not T.get('held'): continue
        f = T['fx'][-1]; mine = rects(f, T['sz'][0], T['sz'][1], 2.0); hit = None
        for X, (t, xy, h) in zip(out, arr):
            if X is T or t[-1] < f[0] or t[0] > T['until']: continue
            reach = (T['sz'][0] + X['sz'][0] + T['sz'][1] + X['sz'][1]) / 2 + 10
            for i in np.nonzero((t > f[0]) & (t < (hit or T['until'])) & (h < 15) & (np.hypot(*(xy - f[1:3]).T) < reach))[0]:
                g = X['fx'][i]; p = X['fx'][i - 1] if i else g; m = max(1, math.ceil(math.dist(p[1:3], g[1:3]) / 5))
                for w in (k / m for k in range(1, m + 1)):                               # every 5 m of its way from the fix before
                    q = [p[0] + (g[0] - p[0]) * w, p[1] + (g[1] - p[1]) * w, p[2] + (g[2] - p[2]) * w, 0, 0, g[5]]
                    if any(cross(A, B) for A in mine for B in rects(q, *X['sz'][:2])): hit = min(hit or 1e18, q[0]); break
                if hit and hit <= g[0]: break
        if hit: T['until'] = max(f[0] + 1, hit - 12); left += 1
    return left


@cache
def ground_grid():
    """the art's ground class at an art px (0 other, 1 grass, 2 apron, 3 asphalt, 4 roof), on a grid of 8 art px
    (data/ground.bin.z, cut from the airport repaint's class map)"""
    m = json.load(open(os.path.join(taxi.DATA, 'ground.json')))
    g = np.frombuffer(zlib.decompress(open(os.path.join(taxi.DATA, 'ground.bin.z'), 'rb').read()), np.uint8).reshape(m['h'], m['w'])
    def G(x, y):
        c, r = int((x - m['x']) // m['cell']), int((y - m['y']) // m['cell'])
        return int(g[r, c]) if 0 <= c < m['w'] and 0 <= r < m['h'] else 0
    return G


@cache
def network(): return taxi.Network()


@cache
def types(): return json.load(open(os.path.join(taxi.DATA, 'types.json')))


def build(flights, delay=None, lag=LAG, joins=None, guess_runway: bool | Callable = True, notes=None):
    """flights: runs() of the feed's tracks. joins: a dict that keeps between()'s answers from one build to the next (it
    depends only on the two fixes). guess_runway: True to time a departure's fill as if the server had guessed its runway
    (the replay's study of a live map), or a function (plan, track) that says whether live.py did. notes: a dict that gets
    'deps', the departures [(t in the air, runway bearing, that fix)]. Returns (the answer above, what happened between fixes)."""
    N, G, ty = network(), ground_grid(), types()
    LAG = lag
    tracks, plans, traffic, did = [], [], Traffic(), collections.Counter()
    for T in flights:                                                         # every track's fixes, and what joins each pair
        T['sz'] = ty['types'].get(T.get('type')) or ty['by_cat'].get(T.get('cat', ''), ty['by_cat']['']); T['rad'] = max(T['sz'][:2]) / 2 + 3; T['back'] = T['sz'][0] / 2 - min(ANT, 0.35 * T['sz'][0])   # the circle round its outline; rule 3: from the antenna to its middle
        T['fx'] = fx = settle(noses(T['fx'])); plan = [join(a, b, N, G, joins) for a, b in zip(fx, fx[1:])]
        for (a, b), what in zip(zip(fx, fx[1:]), plan):
            if what == 'seen': traffic.seen(len(tracks), T['rad'], T['back'], a, b)
        tracks.append(T); plans.append(plan)
    still = lambda f: bool(f[6] and f[4] < STILL_KT and G(*art(*middle(f, 0)[1:3])) not in (1, 3))   # standing on an apron: it may be parked there
    nxt = collections.defaultdict(list)
    for T in sorted(tracks, key=lambda T: T['fx'][0][0]): nxt[T['hex']].append(T['fx'][0][0])
    for i, (T, plan) in enumerate(zip(tracks, plans)):                                  # parked planes stand in the way too: after a track's last fix, and over a break
        for (a, b), what in zip(zip(T['fx'], T['fx'][1:]), plan):
            if what == 'break' and still(a): traffic.still.append((a[0], b[0], *middle(a, T['back'])[1:3], T['rad'], i))
        f = T['fx'][-1]; later = [t for t in nxt[T['hex']] if t > f[0]]
        if still(f): traffic.still.append((f[0], min([f[0] + PARK_S] + later), *middle(f, T['back'])[1:3], T['rad'], i))
        elif f[6] and T.get('hold') and not later: traffic.still.append((f[0], f[0] + T['hold'], *middle(f, T['back'])[1:3], T['rad'], i))   # live: unseen a while, held where it was last seen (park())
    traffic.freeze()
    deps = sorted((p['b'][0], p['rb'], p['b']) for plan in plans for p in plan if isinstance(p, dict) and p.get('rb') is not None); dt_ = [d[0] for d in deps]
    if notes is not None: notes['deps'] = deps
    def guess(p, T):                                                                       # live: a departure last seen moving goes to the runway in use, the one the last departure the server knew of took
        if callable(guess_runway): return p['kind'] == 'takeoff' and bool(guess_runway(p, T))
        if not guess_runway or p['kind'] != 'takeoff' or p['a'][4] < GO_KT: return False
        k = bisect.bisect_right(dt_, p['a'][0] + delay - LAG) - 1
        ok = k >= 0 and deps[k][0] < p['b'][0] and taxi.off(deps[k][1], p['rb']) < 10; did['guessed ' + ('right' if ok else 'wrong' if k >= 0 else 'none')] += 1; return ok
    for _t1, i, j in sorted((p['t1'], i, j) for i, plan in enumerate(plans) for j, p in enumerate(plan) if isinstance(p, dict)):   # the fills, timed in the order they end (a queue leaves in that order), each around all before it
        p, T = plans[i][j], tracks[i]; late = delay is not None and p['b'][0] + LAG - delay > p['t0'] and not guess(p, T)
        if p['kind'] == 'takeoff' and (q := T.get('queue', {}).get(round(p['a'][0], 1))): p['hold'] = HOLD + q   # live: a guessed departure waits in its place in the queue
        if late: did['late ' + p['kind']] += 1; p['t0'] = p['b'][0] + LAG - delay      # live: b is known LAG s after it happens and the map shows `delay` s back, so the plane waits at a until then
        fx = None if late and p['kind'] == 'landing' else timed(p, i, T['rad'], T['back'], traffic)   # (a landing roll cannot wait)
        plans[i][j] = (p['kind'], fx) if fx is not None else p['else']
        if fx is not None or p['else'] == 'seen': traffic.add(i, T['rad'], T['back'], [p['a']] + (fx or []) + [p['b']])
    out = []
    for T, plan in zip(tracks, plans):
        fx, run, runs = T['fx'], [T['fx'][0]], []
        for b, what in zip(fx[1:], plan):
            did[(what + ' ' + 'ag'[run[-1][6]] + 'ag'[b[6]] if what == 'break' else what) if isinstance(what, str) else what[0]] += 1   # a break says what it lies between: air or ground
            if what == 'break': runs.append(run); run = [b]
            else: run += ([] if what == 'seen' else what[1]) + [b]
        for r_ in runs + [run]:
            point(r_); mid = [middle(f, T['back']) for f in r_]
            if len(mid) >= 2: out.append({**{k: v for k, v in T.items() if k not in ('fx', 'rad', 'back')}, 'fx': mid})
    left = park(out, G)
    t0, t1 = float(round(min(T['fx'][0][0] for T in out))), max(T['fx'][-1][0] for T in out)   # whole seconds: the times below count from the t0 the answer gives
    for T in out:
        T.pop('parked', None)
        if 'until' in T: T['until'] = round(T['until'] - t0, 1)
        T['fx'] = [[round(f[0] - t0, 1), *map(round, art(f[1], f[2])), round(f[3]), round(f[4]), round(f[5], 1), f[6]] for f in T['fx']]
    did['left early'] = left
    return {'t0': round(t0), 't1': round(t1), 'ac': out}, did
