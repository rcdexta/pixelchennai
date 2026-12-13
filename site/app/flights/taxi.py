"""The airport's ground network for the flights layer: taxiway and runway centre lines from OpenStreetMap (data/aeroway.json,
cut from the map's own copy, data_x6/landuse.json), as a graph in UTM metres. build.py uses it to draw the way a plane took where the receivers did not
see it: a taxi between two fixes, the way to the runway and the take-off roll, the landing roll and the way off the runway.
The search knows a plane cannot turn on the spot: a way costs more for each sharp turn, a turn over 135 degrees is not taken,
and a start against the nose's heading costs UTURN metres."""
import heapq
import json
import math
import os

import numpy as np

from .. import proj

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data')

class Tree:
    """the nearest-points lookups the search needs, over a few thousand points: plain numpy, so the app needs no scipy"""
    def __init__(self, P): self.P = np.asarray(P, float)

    def query(self, x, k=1, distance_upper_bound=np.inf):
        """the k nearest points within the bound, nearest first: (distances, ids); a missing one has id len(P), as scipy's has"""
        d = np.hypot(*(self.P - x).T); o = np.argsort(d, kind='stable')[:k]; d = d[o]; far = d > distance_upper_bound
        return np.where(far, np.inf, d), np.where(far, len(self.P), o)

    def query_ball_point(self, x, r):
        return np.nonzero(np.hypot(*(self.P - x).T) <= r)[0].tolist()


STEP, JOIN, NEAR, UTURN = 15.0, 16.0, 45.0, 250.0  # m: nodes at most this far apart; loose ends joined within; a fix this near a line is on the network; the price of starting against the nose
SLACK = 8.0                                        # m: a fix may be on any line this little farther than the nearest (where a taxiway splits, the lines run side by side)


def bearing(p, q): return math.degrees(math.atan2(q[0] - p[0], q[1] - p[1])) % 360
def off(a, b): return abs((a - b + 180) % 360 - 180)
def turn(p, q, r): return off(bearing(p, q), bearing(q, r)) if math.dist(p, q) > 0.01 and math.dist(q, r) > 0.01 else 0.0
def price(ang): return 0.0 if ang <= 60 else 30.0 if ang <= 100 else 120.0


class Network:
    def __init__(self, path=os.path.join(DATA, 'aeroway.json')):
        pts, adj, key, ends = [], [], {}, []

        def node(e, n):
            q = (round(e * 2), round(n * 2))
            if q not in key: key[q] = len(pts); pts.append((e, n)); adj.append({})
            return key[q]

        def link(i, j, rw):
            if i != j: d = math.dist(pts[i], pts[j]); adj[i][j] = adj[j][i] = (d, rw or adj[i].get(j, (0, False))[1])

        for el in json.load(open(path))['elements']:
            t = el.get('tags', {}).get('aeroway'); g = el.get('geometry')
            if t not in ('taxiway', 'runway') or not g or len(g) < 2: continue
            if t == 'runway' and (g[0]['lat'], g[0]['lon']) == (g[-1]['lat'], g[-1]['lon']): continue   # a runway's area, not its centre line
            line = [proj.utm(q['lat'], q['lon']) for q in g]; prev = None
            for (e0, n0), (e1, n1) in zip(line, line[1:]):
                m = max(1, math.ceil(math.dist((e0, n0), (e1, n1)) / STEP))
                for s in range(m + 1):
                    i = node(e0 + (e1 - e0) * s / m, n0 + (n1 - n0) * s / m)
                    if prev is not None: link(prev, i, t == 'runway')
                    prev = i
            ends += [node(*line[0]), node(*line[-1])]
        self.P, self.adj = np.array(pts), adj
        self.tree = Tree(self.P)
        for i in ends:                                  # a taxiway that stops just short of another line, with no shared point: joined to that line's two nearest points
            if len(adj[i]) != 1: continue
            best = None
            for j in self.tree.query_ball_point(self.P[i], JOIN + STEP):
                for k in list(adj[j]):
                    if i in (j, k) or j in adj[i] or k in adj[i]: continue
                    a, b = self.P[j], self.P[k]; ab = b - a; f = max(0.0, min(1.0, (self.P[i] - a) @ ab / max(1e-9, ab @ ab))); d = math.dist(self.P[i], a + f * ab)
                    if d <= JOIN and (best is None or d < best[0]): best = (d, j, k)
            if best: link(i, best[1], False); link(i, best[2], False)
        self.on_runway = np.array([any(rw for _, rw in a.values()) for a in adj])
        self.door = np.array([any(rw for _, rw in a.values()) and any(not rw for _, rw in a.values()) for a in adj])   # where a taxiway meets a runway

    def project(self, e, n, reach=NEAR, runway=None):
        """the nearest point on a centre line within reach: {'d', 'p', 'i', 'j' (its edge's nodes), 'rw'}; runway: True or False to look at only such edges"""
        _, ids = self.tree.query((e, n), k=8, distance_upper_bound=reach + STEP)
        best = None
        for i in ids:
            if i >= len(self.P): continue
            for j, (_, rw) in self.adj[i].items():
                if runway is not None and rw != runway: continue
                a, b = self.P[i], self.P[j]; ab = b - a; L2 = ab @ ab
                f = 0.0 if L2 == 0 else max(0.0, min(1.0, ((e, n) - a) @ ab / L2)); q = a + f * ab; d = math.dist(q, (e, n))
                if d <= reach and (best is None or d < best['d']): best = {'d': d, 'p': q, 'i': int(i), 'j': int(j), 'rw': rw}
        return best

    def lines(self, e, n, reach=NEAR):
        """every line the point may be on: its projection on each edge within SLACK of the nearest, one per pair of nodes, nearest first"""
        _, ids = self.tree.query((e, n), k=12, distance_upper_bound=reach + STEP); found = {}
        for i in ids:
            if i >= len(self.P): continue
            for j, (_, rw) in self.adj[i].items():
                a, b = self.P[i], self.P[j]; ab = b - a; L2 = ab @ ab
                f = 0.0 if L2 == 0 else max(0.0, min(1.0, ((e, n) - a) @ ab / L2)); q = a + f * ab; d = math.dist(q, (e, n))
                if d <= reach: found[(min(i, j), max(i, j))] = {'d': d, 'p': q, 'i': int(i), 'j': int(j), 'rw': rw}
        out = sorted(found.values(), key=lambda q: q['d'])
        return [q for q in out if q['d'] <= out[0]['d'] + SLACK]

    def ray(self, e, n, brg, back=False, maxd=5000.0, side=45.0):
        """the runway's points on the line from (e, n) along compass bearing brg (behind it when back), within side metres of
        the line: (ids, metres along), nearest first; None when there are none"""
        d = np.array([math.sin(math.radians(brg)), math.cos(math.radians(brg))]) * (-1 if back else 1)
        ids = np.nonzero(self.on_runway)[0]; R = self.P[ids] - (e, n); al = R @ d; pp = np.abs(R[:, 0] * d[1] - R[:, 1] * d[0])
        ok = (al > 0) & (al < maxd) & (pp < side)
        if not ok.any(): return None
        o = np.argsort(al[ok]); return ids[ok][o], al[ok][o]

    def chain(self, e, n, brg, back=False):
        """the runway's points from the point nearest (e, n), walked along the runway the way of compass bearing brg (against
        it when back), bends and all: (ids, metres along), nearest first; None off a runway. (12/30 bends 1.5 degrees at its
        bridge: a straight line from one end misses the other by 67 m.)"""
        pr = self.project(e, n, 60, runway=True)
        if not pr: return None
        way = (brg + 180) % 360 if back else brg; i, j = pr['i'], pr['j']
        cur, prev = (j, i) if off(bearing(self.P[i], self.P[j]), way) < 90 else (i, j)
        ids, al, d = [], [], math.dist(pr['p'], self.P[cur]); way = bearing(self.P[prev], self.P[cur])
        while len(ids) < 4000:
            ids.append(cur); al.append(d)
            nxt = min(((off(bearing(self.P[cur], self.P[x]), way), x, l) for x, (l, rw) in self.adj[cur].items() if rw and x != prev), default=None)
            if not nxt or nxt[0] > 30: break
            way = bearing(self.P[cur], self.P[nxt[1]]); d += nxt[2]; prev, cur = cur, nxt[1]
        return np.array(ids), np.array(al)

    def runway_bearing(self, e, n, brg):
        """the compass bearing of the runway under (e, n), whichever of its two ways is nearer brg; None when no runway runs that way"""
        best = None
        for i in self.tree.query_ball_point((e, n), 120):
            for j, (_, rw) in self.adj[i].items():
                if not rw: continue
                rb = bearing(self.P[i], self.P[j])
                for c in (rb, (rb + 180) % 360):
                    if best is None or off(c, brg) < best[0]: best = (off(c, brg), c)
        return best[1] if best and best[0] < 35 else None

    def grow(self, srcs, nose=None, not_along=None):
        """from a point's lines (lines()), the least cost to arrive at each node w from its neighbour u: {(u, w): cost} and the
        way back (a first step maps to the line it left). A line farther from the point than the nearest costs that much more.
        not_along: a runway's compass bearing; that runway's own edges are not taken after the first (a plane does not taxi
        along the runway it rolls on; another runway may serve as a taxiway, as 12/30 does at Chennai)."""
        P, adj, dist, back, todo = self.P, self.adj, {}, {}, []
        for src in srcs:
            for u, w in ((src['i'], src['j']), (src['j'], src['i'])):
                d = math.dist(src['p'], P[w]) + 2 * (src['d'] - srcs[0]['d'])
                if nose is not None and math.dist(src['p'], P[w]) > 1 and off(bearing(src['p'], P[w]), nose) > 110: d += UTURN
                if d < dist.get((u, w), 1e18): dist[(u, w)] = d; back[(u, w)] = src; heapq.heappush(todo, (d, u, w))
        while todo:
            d, u, w = heapq.heappop(todo)
            if d > dist[(u, w)]: continue
            for x, (l, rw) in adj[w].items():
                if x == u or (rw and not_along is not None and min(off(bearing(P[w], P[x]), not_along), off(bearing(P[x], P[w]), not_along)) < 20): continue
                ang = turn(P[u], P[w], P[x])
                if ang > 135: continue
                c = d + l + price(ang)
                if c < dist.get((w, x), 1e18): dist[(w, x)] = c; back[(w, x)] = (u, w); heapq.heappush(todo, (c, w, x))
        return dist, back

    def at(self, dist, w, towards=None):
        """the cheapest arrival at node w, as (cost, (u, w)); towards: a compass bearing the plane goes on from w, so a sharp turn there is priced or refused"""
        best = None
        for u in self.adj[w]:
            c = dist.get((u, w))
            if c is None: continue
            if towards is not None:
                ang = off(bearing(self.P[u], self.P[w]), towards)
                if ang > 135: continue
                c += price(ang)
            if best is None or c < best[0]: best = (c, (u, w))
        return best

    def trace(self, back, state):
        """the points passed to reach state, from the point on the line it started on: an array"""
        out = [self.P[state[1]]]
        while not isinstance(back[state], dict): state = back[state]; out.append(self.P[state[1]])
        return np.array([back[state]['p']] + out[::-1])

    def way(self, a, b, nose=None):
        """the centre lines from near point a to near point b: an array of points from a's projection to b's, or None"""
        sas, sbs = self.lines(*a), self.lines(*b)
        if not sas or not sbs: return None
        for sa in sas:
            for sb in sbs:
                if {sa['i'], sa['j']} == {sb['i'], sb['j']}: return np.array([sa['p'], sb['p']])
        dist, back = self.grow(sas, nose); best = None
        for sb in sbs:
            for w, other in ((sb['i'], sb['j']), (sb['j'], sb['i'])):   # arrive at one end of b's edge, not through the other, then on to b
                for u in self.adj[w]:
                    c = dist.get((u, w))
                    if c is None or u == other: continue
                    ang = turn(self.P[u], self.P[w], sb['p'])
                    if ang > 135: continue
                    c += math.dist(self.P[w], sb['p']) + price(ang) + 2 * (sb['d'] - sbs[0]['d'])
                    if best is None or c < best[0]: best = (c, (u, w), sb)
        if best is None: return None
        return np.vstack([self.trace(back, best[1]), [best[2]['p']]])


def length(pts): return float(np.hypot(*np.diff(pts, axis=0).T).sum()) if len(pts) > 1 else 0.0


def cut(pts, head, tail):
    """the line without its first head metres and its last tail metres; None when nothing is left"""
    seg = np.hypot(*np.diff(pts, axis=0).T); s = np.concatenate([[0], np.cumsum(seg)]); L = s[-1]
    if L - head - tail < 1: return None
    at = lambda d: pts[-1] if d >= L else (lambda k: pts[k] + (pts[k + 1] - pts[k]) * ((d - s[k]) / max(1e-9, seg[k])))(int(np.searchsorted(s, d, 'right') - 1))
    keep = [p for p, d in zip(pts, s) if head < d < L - tail]
    return np.array([at(head)] + keep + [at(L - tail)])


def smooth(pts, win=50.0, step=5.0):
    """the line resampled every step metres and averaged over win metres, ends kept: a corner becomes a curve a plane can take"""
    pts = np.asarray(pts, float); seg = np.hypot(*np.diff(pts, axis=0).T); keep = np.concatenate([[True], seg > 0.01]); pts = pts[keep]
    if len(pts) < 2: return pts
    s = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(pts, axis=0).T))]); m = max(2, int(math.ceil(s[-1] / step)) + 1)
    u = np.linspace(0, s[-1], m); q = np.column_stack([np.interp(u, s, pts[:, 0]), np.interp(u, s, pts[:, 1])])
    k = min(int(win / step) | 1, (m - 1) | 1)
    if k >= 3:
        pad = np.pad(q, ((k // 2, k // 2), (0, 0)), mode='edge'); c = np.cumsum(np.vstack([[0, 0], pad]), axis=0)
        q = (c[k:] - c[:-k]) / k; q[0], q[-1] = pts[0], pts[-1]
    return q


def stray(pts, a, b):
    """how far the points of a line go from the straight line between a and b, metres"""
    a, b = np.asarray(a, float), np.asarray(b, float); d = b - a; L = math.hypot(*d)
    return float(np.hypot(*(np.asarray(pts) - a).T).max()) if L < 0.01 else float(np.abs((np.asarray(pts) - a) @ np.array([d[1], -d[0]]) / L).max())


def join(a, line, b):
    """a line between two fixes that stand off the centre line: it leaves a and reaches b at a slant, not sideways"""
    da, db = math.dist(a, line[0]), math.dist(b, line[-1])
    mid = cut(line, 1.5 * da if da > 3 else 0, 1.5 * db if db > 3 else 0)
    return smooth(np.vstack([[a]] + ([mid] if mid is not None else []) + [[b]]))
