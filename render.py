"""Render core Chennai from OpenStreetMap as a detailed 2:1 isometric pixel-art map.

usage: uv run python render.py [--scale 4] [--bbox W,S,E,N] [--out out]
       [--data DIR] [--region region.geojson] [--align old/meta.json]   (expansion: corridor outline, grid aligned to an old render)
       [--flyovers]   (prototype, off by default: bridge roads drawn raised on decks with ramps, piers and a shadow)
       [--metro]      (sample, off by default: the elevated metro: viaduct on single piers, stations, a train here and there)
writes OUT/chunks/{cx}_{cy}.png and OUT/meta.json
"""
import argparse, hashlib, json, math, multiprocessing, os, random, re
import numpy as np
import shapely
from PIL import Image, ImageDraw
from pyproj import Transformer
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import linemerge, polygonize, split, unary_union

ap = argparse.ArgumentParser()
ap.add_argument('--scale', type=float, default=4.0)
ap.add_argument('--bbox', default='80.22,13.02,80.30,13.10')
ap.add_argument('--out', default='out')
ap.add_argument('--procs', type=int, default=14)
ap.add_argument('--data', default='data')
ap.add_argument('--region', help='GeoJSON outline to render instead of the bbox')
ap.add_argument('--align', help='meta.json of an earlier render; snap the canvas so its AI tile grid lines up')
ap.add_argument('--flyovers', action='store_true', help='draw bridge roads raised: decks, ramps, piers and a ground shadow (prototype)')
ap.add_argument('--metro', action='store_true', help='draw the elevated metro: viaduct, piers, stations and trains (sample)')
A = ap.parse_args()

S = A.scale                     # px per ground metre
HS = 1.2 * S                    # px per metre of height
CHUNK = 4096
BBOX = tuple(map(float, A.bbox.split(',')))
_utm = Transformer.from_crs('EPSG:4326', 'EPSG:32644', always_xy=True)
# The camera sits in the south-west (meta view 'sw'). Everything below works in a view frame where real (e, n) becomes (-n, -e):
# the drawing code keeps its north-east camera, and this reflection cancels the projection's own, so the render shows real
# Chennai, unmirrored, from the south-west. Code that reasons about real geography converts back with real().
class _ViewFrame:
    def transform(self, lon, lat):
        e, n = _utm.transform(lon, lat)
        return (-n, -e) if np.ndim(e) == 0 else (-np.asarray(n, float), -np.asarray(e, float))
tr = _ViewFrame()
def real(x, y): return -y, -x              # view frame -> real (e, n); the reflection is its own inverse
FLIP = lambda c: -c[:, ::-1]               # the same, for shapely.transform
W0, S0 = tr.transform(BBOX[0], BBOX[1]); E0, N0 = tr.transform(BBOX[2], BBOX[3])
WORLD = box(min(W0, E0), min(S0, N0), max(W0, E0), max(S0, N0))
if A.region:
    _g = shapely.geometry.shape(json.load(open(A.region))['geometry'])
    BBOX = _g.bounds; WORLD = shapely.transform(_g, lambda c: np.column_stack(tr.transform(c[:, 0], c[:, 1])))
W0, S0, E0, N0 = WORLD.bounds
shapely.prepare(WORLD)
SUN = (0.55, -0.32)             # ground shadow offset (e, n) per metre of height
_l = math.sqrt(0.6 ** 2 + 0.35 ** 2 + 1)
LX, LY, LZ = -0.6 / _l, 0.35 / _l, 1 / _l     # unit vector towards the sun
VZ = S / HS                     # view vector towards the viewer is (1, 1, VZ)

def iso(e, n, h=0.0):
    return ((e - n) * S, (e + n) * 0.5 * S - h * HS)

# ---------------------------------------------------------------- palette
def C(s): return tuple(int(s[i:i + 2], 16) for i in (1, 3, 5))
def shade(c, f): return tuple(max(0, min(255, int(v * f))) for v in c)
def R(*k): return random.Random(int(hashlib.md5(repr(k).encode()).hexdigest()[:12], 16))
def wpick(rng, items): return rng.choices([C(c) for c, _ in items], [w for _, w in items])[0]

OFFMAP, GROUND = C('#cfc9bc'), C('#dbd5c7')
WET_SAND, FOAM = C('#d9c48d'), C('#f1f8f6')
SEA = [C('#3f8fb8'), C('#4f9ec4'), C('#66b3cf'), C('#a4d8e2')]          # deep .. foam
WATER, WATER_EDGE, STONE = C('#5ea8c8'), C('#4b8fae'), C('#cdbf9f')
LAND = {'residential': C('#d9d1bf'), 'commercial': C('#d7d3c9'), 'retail': C('#d6d2c8'), 'industrial': C('#d8d1c4'),
        'railway': C('#d8cfbf'), 'religious': C('#d3cab4'), 'military': C('#d6d7bf'), 'construction': C('#d9c9a6'),
        'brownfield': C('#d8c8a5'), 'port': C('#d5d0c6'), 'campus': C('#dcd4bf'), 'park': C('#9cc77a'),
        'pitch': C('#8fcb6c'), 'cemetery': C('#a7bd88'), 'wood': C('#79ad5e'), 'wetland': C('#a6c79e'),
        'beach': C('#efdfae'), 'parking': C('#a9a59d'), 'pool': C('#7ccbe0'), 'rock': C('#bfb4a2'),
        'airfield': C('#c3c99a'), 'apron': C('#b4b1a9'), 'runway': C('#55545b')}
LAND_ORDER = {k: (1 if k == 'airfield' else 2 if k in ('apron', 'runway') else 0 if k in ('residential', 'commercial', 'retail', 'industrial', 'railway', 'religious', 'military',
                             'construction', 'brownfield', 'port') else 1 if k == 'campus' else 3 if k in ('parking', 'pool') else 2)
              for k in LAND}
ASPHALT, ASPHALT_MINOR, SIDEWALK, PATH = C('#57555d'), C('#6d6b72'), C('#cdc3b0'), C('#dacdae')
BALLAST, SLEEPER, STEEL = C('#8f877b'), C('#5b4838'), C('#a3a8ad')
MARK, MEDIAN = C('#efe9da'), C('#d4cb9c')
SHADOW_MUL = np.array([0.66, 0.69, 0.80])

ROAD_W = {'motorway': 16, 'trunk': 16, 'primary': 14, 'secondary': 11, 'tertiary': 8, 'residential': 5.5,
          'living_street': 4.5, 'unclassified': 6, 'service': 3.5, 'pedestrian': 4, 'motorway_link': 8,
          'trunk_link': 8, 'primary_link': 7, 'secondary_link': 6}
MAJOR = {'motorway', 'trunk', 'primary', 'secondary', 'tertiary', 'motorway_link', 'trunk_link', 'primary_link', 'secondary_link'}
PATHS = {'footway', 'path', 'cycleway', 'steps', 'track'}
# --flyovers: deck height per bridge layer, longest ramp, girder depth, parapet height, pier spacing (m). A chain of bridge ways stays on
# the ground when it is shorter than FLY_MIN (a culvert) or when WET or more of its length is over water (a river or canal bridge).
# Below LOW a deck stands on a solid wall, above it on piers.
DECK, RAMP, GIRDER, PARAPET, PIER_GAP, FLY_MIN, WET, LOW = 6.0, 90.0, 1.4, 1.0, 24.0, 80.0, 0.12, 3.4
CONCRETE, PIER = C('#d6d0c2'), C('#b9b3a5')
# --metro: rail level over the ground, clearance over a road deck or a lower line, the viaduct's half-width beyond a track's centre,
# its girder depth, pier spacing, station length, a platform's width beyond the tracks, concourse depth under the rails, the height
# of the platform level's walls, the rise of the roof's vault (m) and the steepest grade. No trains: the viewer draws them moving.
RAIL, CLEAR, TRACK, BOX, SPAN, STATION, PLATFORM, CONCOURSE, HALL, VAULT, GRADE = 12.0, 7.5, 2.4, 2.0, 28.0, 140.0, 5.0, 6.5, 4.2, 3.2, 0.04
TRACKBED, RAILS, METRO_BLUE, METRO_GLASS, METRO_ROOF = C('#c4beb0'), C('#6e6a63'), C('#2f6db3'), C('#6f8296'), C('#c9d2da')

WALLS = [('#f3ead6', 6), ('#f4dcc0', 4), ('#ead0ae', 3), ('#f2d684', 3), ('#cfe4c9', 2), ('#c3d9ea', 2),
         ('#efc6c4', 2), ('#e2d6ee', 1), ('#f2bf96', 2), ('#fbfaf5', 4), ('#d9d4cc', 3), ('#bfe0dc', 1)]
ROOFS = [('#c4bdaf', 6), ('#b6afa3', 4), ('#d2ccc0', 3), ('#e9e7e1', 2), ('#a9a297', 2), ('#bfa58d', 1)]
GLASS = [('#3b4656', 3), ('#46586b', 2), ('#2f3a48', 2), ('#56697d', 1)]
NAMED = [('High Court', '#bd5a3f', '#a14c37'), ('Ripon', '#f6f3ec', '#e9e4d8'), ('Museum', '#c0603f', '#a8523a'),
         ('Senate House', '#c97247', '#b0603c'), ('Victoria Public Hall', '#bd5a3f', '#a14c37'),
         ('Central Railway', '#c4553b', '#a8473a'), ('Egmore', '#c4553b', '#a8473a'), ('Basilica', '#f7f5ef', '#ece8de'),
         ('Cathedral', '#f7f5ef', '#ece8de'), ('Secretariat', '#f1ece0', '#ddd6c6')]
TYPE_WALL = {'temple': '#d9c49a', 'train_station': '#c96a4a', 'church': '#f3efe3', 'mosque': '#eef3ea',
             'hospital': '#eef2f4', 'industrial': '#c9c4bb', 'warehouse': '#c9c4bb', 'construction': '#bfb8ac'}

# ---------------------------------------------------------------- load
def ring_xy(geom): return [tr.transform(p['lon'], p['lat']) for p in geom]

def element_polygons(e):
    if e['type'] == 'way':
        pts = ring_xy(e.get('geometry', []))
        return [Polygon(pts)] if len(pts) >= 4 and pts[0] == pts[-1] else []
    outers, inners = [], []
    for m in e.get('members', []):
        if m.get('type') == 'way' and len(m.get('geometry', [])) >= 2:
            (inners if m.get('role') == 'inner' else outers).append(LineString(ring_xy(m['geometry'])))
    polys = list(polygonize(unary_union(outers))) if outers else []
    if polys and inners:
        holes = unary_union(list(polygonize(unary_union(inners))))
        polys = [p.difference(holes) for p in polys]
    out = []
    for p in polys:
        out.extend(getattr(p, 'geoms', [p]))
    return [p for p in out if p.geom_type == 'Polygon' and not p.is_empty]

def land_kind(t):
    n, l, u, a = t.get('natural'), t.get('leisure'), t.get('landuse'), t.get('amenity')
    if n == 'water' or t.get('waterway') == 'riverbank' or 'water' in t or u in ('reservoir', 'basin'): return 'water'
    if l == 'swimming_pool': return 'pool'
    if a == 'parking': return 'parking'
    if n in ('beach', 'sand'): return 'beach'
    if n in ('bare_rock', 'rock'): return 'rock'
    ae = t.get('aeroway')
    if ae == 'aerodrome': return 'airfield'
    if ae == 'apron': return 'apron'
    if ae in ('runway', 'taxiway', 'stopway'): return 'runway'
    if n in ('wood', 'scrub') or u == 'forest': return 'wood'
    if n == 'wetland': return 'wetland'
    if l in ('pitch', 'playground', 'stadium', 'sports_centre'): return 'pitch'
    if l in ('park', 'garden', 'golf_course') or u in ('grass', 'recreation_ground', 'village_green', 'meadow'): return 'park'
    if u == 'cemetery': return 'cemetery'
    if a in ('school', 'university', 'college', 'hospital') or u == 'college': return 'campus'
    return u if u in LAND else None

def deck_level(t):
    """--flyovers: how many levels above the ground a road runs (0 = on the ground)"""
    if not A.flyovers or t.get('bridge', 'no') == 'no': return 0
    try: return max(1, int(t.get('layer', 1)))
    except ValueError: return 1

def pkey(p): return (round(p[0], 2), round(p[1], 2))             # the data has no node ids: ways meet where coordinates match

def raise_roads(roads, water):
    """--flyovers: find the flyovers and give their roads a height per vertex: r['z'], along r['deck'] (the line cut into short pieces).
    A flyover is a chain of joined bridge ways. Nothing beyond the chain is raised: at each free end the deck comes down to the ground
    inside the chain, over min(RAMP, 30% of the chain). Where two levels meet, the lower deck climbs to the higher one."""
    ends, touch = {}, {}
    for r in roads:
        c = r['line'].coords if r['lay'] else ()
        for p in c[:1] + c[-1:]: ends.setdefault(pkey(p), []).append(r)
        for p in c: touch.setdefault(pkey(p), []).append(r)
    wt, rt = shapely.STRtree(water), shapely.STRtree([r['line'] for r in roads])
    seen, span = set(), {}
    for r in roads:                                            # one chain of joined bridge ways at a time
        if not r['lay'] or id(r) in seen: continue
        chain, todo = [], [r]
        while todo:
            a = todo.pop()
            if id(a) in seen: continue
            seen.add(id(a)); chain.append(a)
            todo += [b for p in a['line'].coords for b in touch[pkey(p)]]
        g = unary_union([a['line'] for a in chain])
        wet = g.intersection(unary_union(wt.geometries.take(wt.query(g, predicate='intersects')))).length >= WET * g.length
        if wet:                                                # still a flyover if a layer 2 part of it crosses over another road
            own = {id(a) for a in chain}
            wet = not any(id(roads[j]) not in own for a in chain if a['lay'] > 1 for j in rt.query(a['line'], predicate='crosses'))
        for a in chain: a['lay'] *= not (wet or g.length < FLY_MIN); span[id(a)] = g.length
    up = [r for r in roads if r['lay']]
    for r in up:
        r['deck'] = shapely.segmentize(r['line'], 6.0); r['z'] = [DECK * r['lay']] * len(r['deck'].coords)
    def walk(r, p):                                            # r's deck vertices from its end at p, each with the distance run so far
        c = r['deck'].coords; order = range(len(c)) if pkey(c[0]) == pkey(p) else range(len(c) - 1, -1, -1)
        d, prev = 0.0, c[order[0]]
        for i in order: d += math.dist(prev, c[i]); prev = c[i]; yield i, d
    todo = [(c[a], c[b], DECK * r['lay'], r) for r in up if r['lay'] > 1 for c in [r['deck'].coords] for a, b in ((0, 1), (-1, -2))]
    while todo:                                                # (end point, the point before it, height there, the road it ends)
        p, q, h, src = todo.pop()
        ux, uy = p[0] - q[0], p[1] - q[1]
        for r in ends[pkey(p)]:
            if r is src or not r['lay']: continue
            c = r['deck'].coords; a, b = (c[0], c[1]) if pkey(c[0]) == pkey(p) else (c[-1], c[-2])
            vx, vy = b[0] - a[0], b[1] - a[1]
            if ux * vx + uy * vy < 0.85 * math.hypot(ux, uy) * math.hypot(vx, vy): continue   # only a deck that carries straight on, within about 30 degrees
            for i, d in walk(r, p):
                zi = h - d * DECK / RAMP; grew = zi > r['z'][i] + 1e-6
                if grew: r['z'][i] = zi
            if grew: todo.append((c[i], c[i - 1] if i else c[1], zi, r))                # still above the far end: the climb carries on along the next deck
    fall = {id(r): [1.0] * len(r['z']) for r in up}            # how much of its height each vertex keeps
    for r in up:
        D = min(RAMP, 0.3 * span[id(r)])
        for p in r['line'].coords[:1] + r['line'].coords[-1:]:
            if any(b['lay'] and b is not r for b in touch[pkey(p)]): continue           # joins another deck here: keeps its height
            path, a, run = [], r, 0.0                          # a free end. The ramp runs on through plain joints, never past a fork
            while True:
                path.append((a, p)); run += a['line'].length
                c = a['line'].coords; p = c[-1] if pkey(c[0]) == pkey(p) else c[0]
                nxt = [b for b in touch[pkey(p)] if b['lay'] and b is not a]
                if run >= D or len(nxt) != 1 or all(b is not nxt[0] for b in ends[pkey(p)]): break
                a = nxt[0]
            d0 = 0.0
            for a, p in path:
                for i, d in walk(a, p): fall[id(a)][i] = min(fall[id(a)][i], (d0 + d) / min(D, run))
                d0 += a['line'].length
    for r in up:
        c = r['deck'].coords; r['z'] = [z * f for z, f in zip(r['z'], fall[id(r)])]
        r['cum'] = np.cumsum([0.0] + [math.dist(a, b) for a, b in zip(c, c[1:])])

def zat(r, p): return float(np.interp(r['deck'].project(p), r['cum'], r['z']))        # height of a raised road or track at a point on it

def ease(ways, ends, grade):
    """no height falls away from a higher neighbour faster than grade, along a way and on through its joints
    (grade < 0: no height rises away from a lower neighbour faster)"""
    s, g, todo = (1 if grade > 0 else -1), abs(grade), list(ways)
    while todo:
        w = todo.pop(); c, z = w['deck'].coords, w['z']
        for i, j in [(i, i - 1) for i in range(1, len(c))] + [(i, i + 1) for i in range(len(c) - 2, -1, -1)]:
            z[i] = s * max(s * z[i], s * z[j] - g * math.dist(c[i], c[j]))
        for k in (0, -1):
            for b in ends[pkey(c[k])]:
                kb = 0 if pkey(b['deck'].coords[0]) == pkey(c[k]) else -1
                if s * b['z'][kb] < s * z[k] - 1e-6: b['z'][kb] = z[k]; todo.append(b)

def station_block(poly, tags, stops):
    """--metro: is this the mapped building of a station that is drawn on the viaduct? It stays, as the concourse under the platforms."""
    return tags.get('building') in ('train_station', 'transportation') and any(poly.distance(s) < 10 for s in stops)

def raise_metro(ways, stops, roads):
    """--metro: heights for the elevated metro tracks ('deck', 'z', 'cum', as for a raised road). Rail level is RAIL over the ground.
    A track climbs to pass CLEAR over a raised road, and over the tracks of a line of a lower layer where two lines share a station
    or cross (the layer tags are too uneven to give heights themselves). It comes down to the ground only where its viaduct ends
    at a tunnel mouth or at tracks on the ground. Returns the elevated tracks."""
    up, ends, rank = [w for w in ways if w['up']], {}, {'': 0}
    low = {pkey(p) for w in ways if not w['up'] for p in w['line'].coords}
    for w in up:                                               # the track in 6 m pieces, a mapped jog eased over 12 m either way (the ends stay)
        xy = shapely.get_coordinates(shapely.segmentize(w['line'], 6.0)); r = np.minimum(2, np.minimum(np.arange(len(xy)), np.arange(len(xy))[::-1]))
        w['deck'] = LineString([xy[i - k:i + k + 1].mean(0) for i, k in enumerate(r)]); c = w['deck'].coords
        w['cum'] = np.cumsum([0.0] + [math.dist(a, b) for a, b in zip(c, c[1:])]); w['z'], w['on'] = [RAIL] * len(c), [0.0] * len(c)
        w['poly'] = w['line'].buffer(TRACK); w['stops'] = [s for s in map(Point, stops) if w['line'].distance(s) < 0.5]
        for p in (c[0], c[-1]): ends.setdefault(pkey(p), []).append(w)
        if w['name']: rank[w['name']] = max(rank.get(w['name'], 0), w['lay'])
    under = [r for r in roads if r['z']]
    for n in sorted(set(rank.values())):                       # the lines from the lowest layer up
        tree = shapely.STRtree([r['poly'] for r in under])
        for w in up:
            pts = shapely.points(w['deck'].coords) if rank[w['name']] == n else []
            for i, j in zip(*tree.query(pts, predicate='dwithin', distance=TRACK)) if len(pts) else ():
                h = zat(under[j], pts[i]); w['z'][i] = max(w['z'][i], h + CLEAR)
                if 'on' in under[j]: w['on'][i] = max(w['on'][i], h)            # a lower line right under this track
        ease(up, ends, GRADE)
        under += [w for w in up if w['name'] and rank[w['name']] == n]
    for w in up:
        c = w['deck'].coords
        for k in (0, -1):
            if pkey(c[k]) in low: w['z'][k] = 0.0
    ease(up, ends, -1.25 * GRADE)
    return up

def load():
    D = {k: [] for k in ('buildings', 'ground', 'water', 'roads', 'rails', 'paths', 'coast', 'trees', 'tree_rows', 'worship', 'places', 'runway_lines', 'metro', 'stops')}
    clip = WORLD.buffer(300)
    hgt = json.load(open(f'{A.data}/heights.json')) if os.path.exists(f'{A.data}/heights.json') else {}   # Google 2.5D, calibrated
    for e in json.load(open(f'{A.data}/buildings.json'))['elements']:
        tags = e.get('tags', {})
        if str(e['id']) in hgt: tags = {**tags, '_gh': hgt[str(e['id'])]}
        for p in element_polygons(e):
            if not p.is_valid: p = p.buffer(0)
            for part in getattr(p, 'geoms', [p]):
                if part.geom_type == 'Polygon' and part.area >= 4 and WORLD.contains(part.centroid):
                    D['buildings'].append((part, tags, e['id']))
    if os.path.exists(f'{A.data}/overture_buildings.geojson'):            # fill OSM gaps with Google / Microsoft footprints
        for i, f in enumerate(json.load(open(f'{A.data}/overture_buildings.geojson'))['features']):
            src = (f['properties'].get('sources') or [{}])[0].get('dataset')
            if src == 'OpenStreetMap' or f['properties'].get('is_underground'): continue
            g = f['geometry']
            for rings in ([g['coordinates']] if g['type'] == 'Polygon' else g['coordinates']):
                xs, ys = tr.transform(*zip(*rings[0]))
                p = Polygon(list(zip(xs, ys)))
                if not p.is_valid: p = p.buffer(0)
                if p.geom_type == 'Polygon' and p.area >= 6 and WORLD.contains(p.centroid):
                    D['buildings'].append((p, {'building': 'yes', **({'_gh': hgt[f'ov{i}']} if f'ov{i}' in hgt else {})}, f'ov{i}'))
    seen = set()
    for fn in (f'{A.data}/landuse.json', f'{A.data}/extra.json'):
        if not os.path.exists(fn): continue
        for e in json.load(open(fn))['elements']:
            if (e['type'], e['id']) in seen: continue
            seen.add((e['type'], e['id']))
            t = e.get('tags', {})
            if e['type'] == 'node':
                pt = tr.transform(e['lon'], e['lat'])
                if not clip.contains(Point(pt)): continue
                if t.get('natural') == 'tree': D['trees'].append(pt)
                elif t.get('place') and t.get('name'): D['places'].append((t.get('name:en', t['name']), pt))
                elif A.metro and t.get('public_transport') == 'stop_position' and (t.get('subway') == 'yes' or t.get('station') == 'subway' or t.get('network', '').startswith('Chennai Metro')):
                    D['stops'].append(pt)                       # where a metro train stops: the middle of a platform
                continue
            if e['type'] == 'way':
                if len(e.get('geometry', [])) < 2: continue
                line = LineString(ring_xy(e['geometry']))
                if not line.intersects(clip): continue
                hw = t.get('highway')
                if t.get('natural') == 'coastline': D['coast'].append(line); continue
                if hw in ROAD_W:
                    D['roads'].append(dict(cls=hw, line=line, w=ROAD_W[hw], oneway=t.get('oneway') == 'yes', lay=deck_level(t), z=None)); continue
                if hw in PATHS: D['paths'].append(line); continue
                if t.get('natural') == 'tree_row': D['tree_rows'].append(line); continue
                if t.get('aeroway') in ('runway', 'taxiway') and not line.is_ring:      # mapped as centre lines: give them their width
                    try: w = float(t.get('width', '').split()[0])
                    except (ValueError, IndexError): w = 45.0 if t['aeroway'] == 'runway' else 18.0
                    D['ground'].append((LAND_ORDER['runway'], 'runway', line.buffer(w / 2, cap_style=2)))
                    if t['aeroway'] == 'runway': D['runway_lines'].append(line)
                    continue
                if t.get('railway') in ('rail', 'light_rail') and t.get('tunnel') != 'yes': D['rails'].append(line); continue
                if A.metro and t.get('railway') == 'subway':   # lines in service only; a line has its name on both tracks, sidings have none
                    D['metro'].append(dict(id=e['id'], tun=t.get('tunnel') == 'yes', svc='service' in t, line=line, up=t.get('bridge', 'no') != 'no', lay=int(t['layer']) if t.get('layer', '').lstrip('-').isdigit() else 0,
                                           name='' if t.get('service') else (t.get('name') or '').split(':')[0].strip()))
                if t.get('railway') or t.get('barrier'): continue
            polys = [p if p.is_valid else p.buffer(0) for p in element_polygons(e)]
            polys = [g for p in polys for g in getattr(p, 'geoms', [p]) if g.geom_type == 'Polygon' and g.intersects(clip)]
            if t.get('amenity') == 'place_of_worship':
                D['worship'].extend((p, t) for p in polys)
            k = land_kind(t)
            if k == 'water': D['water'].extend((p, t) for p in polys)
            elif k: D['ground'].extend((LAND_ORDER[k], k, p) for p in polys)
    for r in D['roads']:
        r['poly'] = r['line'].buffer(r['w'] / 2, join_style=2)
    return D

def sea_polygon(coast):
    if not coast: return None
    u = unary_union(coast); merged = linemerge(u) if u.geom_type == "MultiLineString" else u
    clipped = merged.intersection(WORLD.buffer(10))      # overshoot the outline so the split always cuts through
    if clipped.is_empty: return None
    # sea = every piece that reaches open water 300 m beyond the easternmost shoreline (the Bay of Bengal is always east here);
    # sturdier than a left/right test against the line, which harbour breakwaters confuse
    rows = {}
    for x, y in shapely.get_coordinates(shapely.segmentize(clipped, 40)):
        e, n = real(x, y); k = int(n // 100); rows[k] = max(rows.get(k, -1e18), e)
    seed = shapely.transform(unary_union([box(e + 300, k * 100, e + 30000, k * 100 + 100) for k, e in rows.items()]), FLIP)
    sea = [p for p in split(WORLD, clipped).geoms if p.intersection(seed).area > 0.25 * p.area]   # mostly open water, not a sliver
    return unary_union(sea) if sea else None

# ---------------------------------------------------------------- buildings
def height_for(tags, area, rng):
    for key, mult in (('height', 1.0), ('building:levels', 3.3)):
        v = tags.get(key)
        if v:
            nums = re.findall(r'\d+(?:\.\d+)?', v)          # '1,2,3' style lists: take the largest, never concatenate
            if nums: return min(250.0, max(3.0, max(map(float, nums)) * mult + (1.0 if mult > 1 else 0)))
    if tags.get('_gh'): return min(tags['_gh'], 9.0) if area < 40 else tags['_gh']     # measured, tiny sheds capped
    fixed = {'apartments': 17, 'commercial': 13, 'office': 16, 'retail': 10, 'hotel': 16, 'hospital': 13,
             'college': 11, 'university': 11, 'school': 9, 'temple': 8, 'church': 13, 'mosque': 10,
             'train_station': 11, 'house': 7, 'residential': 8, 'roof': 4, 'shed': 3, 'garage': 3, 'hut': 3,
             'industrial': 8, 'warehouse': 8, 'construction': 6}
    t = tags.get('building', 'yes')
    if t in fixed: return fixed[t] + rng.uniform(-1.5, 1.5)
    floors = 1 if area < 45 else 2 if area < 140 else 3 if area < 450 else rng.choice((3, 4, 4, 5))
    if area > 80: floors += rng.choice((-1, 0, 0, 1))
    return max(1, floors) * 3.3 + 1.0

def ccw(coords): return coords if Polygon(coords).exterior.is_ccw else coords[::-1]

def rect_axes(poly):
    """minimum rotated rectangle as (centre, unit long axis, half long, half short)"""
    c = list(poly.minimum_rotated_rectangle.exterior.coords)[:4]
    a, b = (c[1][0] - c[0][0], c[1][1] - c[0][1]), (c[2][0] - c[1][0], c[2][1] - c[1][1])
    la, lb = math.hypot(*a), math.hypot(*b)
    if lb > la: a, la, lb = b, lb, la
    cx, cy = sum(p[0] for p in c) / 4, sum(p[1] for p in c) / 4
    return (cx, cy), (a[0] / (la or 1), a[1] / (la or 1)), la / 2, lb / 2

def orect(c, u, hl, hs):
    """CCW ring of an oriented rectangle: centre, long-axis unit vector, half-long, half-short"""
    v = (-u[1], u[0])
    pts = [(c[0] + u[0] * a * hl + v[0] * b * hs, c[1] + u[1] * a * hl + v[1] * b * hs) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    return pts + [pts[0]]

def prep_building(poly, tags, osm_id):
    rng = R('b', osm_id)
    t = tags.get('building', 'yes'); name = tags.get('name', '') + ' ' + tags.get('name:en', '')
    area = poly.area
    h = height_for(tags, area, rng)
    wall, roof = wpick(rng, WALLS), wpick(rng, ROOFS)
    if t in TYPE_WALL: wall = C(TYPE_WALL[t]); roof = shade(wall, 0.9)
    if tags.get('religion') == 'hindu': wall, roof = C('#dcc59a'), C('#cdb68a')
    for key, w, r in NAMED:
        if key in name: wall, roof = C(w), C(r)
    ring = ccw(list(poly.exterior.coords))
    glass = wpick(rng, GLASS)
    win = ('office', glass) if (t in ('office', 'commercial', 'hotel') or (h > 22 and rng.random() < 0.6)) else ('res', glass)
    b = dict(kind='flat', ring=ring, h=h, wall=wall, roof=roof, win=win, items=[], id=osm_id)
    mm = tags.get('man_made')
    if t == 'lighthouse' or mm == 'lighthouse':
        b.update(kind='lighthouse', h=max(h, 30), stone=bool(re.search('Mahabalipuram|Mamallapuram', name)))
    elif tags.get('tower:type') == 'minaret':
        b.update(kind='minaret', h=max(h, 24), wall=C('#f4f2ea'))
    elif mm == 'tower' or t == 'tower':
        b.update(kind='tower', h=max(h, 16), win=None)
    elif t in ('roof', 'carport'):
        b.update(kind='canopy', h=4.2, roof=C(rng.choice(('#9fb3c4', '#b9bdc0', '#c9643f', '#8aa6b8'))))
    elif tags.get('roof:shape') in ('gabled', 'hipped') or (t in ('house', 'hut', 'shed') and rng.random() < 0.5) \
            or (area < 70 and rng.random() < 0.10):
        c, u, hl, hs = rect_axes(poly)
        b.update(kind='pitched', ring=orect(c, u, hl, hs), h=max(3.0, h - 1.5), pitch=hs * 0.75,
                 roof=C(rng.choice(('#b5654a', '#a85a42', '#c27352', '#9b5641'))))
    else:
        add_roof_items(b, poly, rng, area)
    return b

def add_roof_items(b, poly, rng, area):
    h = b['h']
    inner = poly.buffer(-0.45, join_style=2)
    if inner.geom_type == 'Polygon' and not inner.is_empty and area > 20:
        b['inner'] = ccw(list(inner.exterior.coords))
    if area < 25 or b['wall'] == C('#dcc59a'): return
    c, u, hl, hs = rect_axes(poly)
    core = poly.buffer(-1.9)
    if core.is_empty or core.geom_type != 'Polygon': return
    items = []
    if h > 6 and area > 45:                                   # staircase room ("mumty") with a water tank on it
        cands = list(core.exterior.coords)[:-1]
        mc = cands[rng.randrange(len(cands))]
        mr = orect(mc, u, 1.5, 1.25)
        if Polygon(mr).within(poly):
            items.append((mc[0] + mc[1], 'box', (mr, h, h + 2.6, b['wall'], shade(b['roof'], 1.03))))
            if rng.random() < 0.8:
                items.append((mc[0] + mc[1] + 0.01, 'tank', (mc[0], mc[1], h + 2.6, 0.62, 1.3, rng)))
    if area > 60 and rng.random() < 0.55:                       # loose tanks on the terrace
        for _ in range(1 + (area > 400) * rng.randrange(3)):
            p = core.representative_point() if rng.random() < 0.3 else Point(rng.uniform(*core.bounds[0::2]), rng.uniform(*core.bounds[1::2]))
            if core.contains(p): items.append((p.x + p.y, 'tank', (p.x, p.y, h, 0.6, 1.25, rng)))
    if area > 250:                                             # AC units / solar panels on big roofs
        solar = rng.random() < 0.25
        for _ in range(int(min(14, area / 120))):
            p = Point(rng.uniform(*core.bounds[0::2]), rng.uniform(*core.bounds[1::2]))
            if not core.contains(p): continue
            if solar:
                items.append((p.x + p.y, 'box', (orect((p.x, p.y), u, 1.0, 0.8), h, h + 0.25, C('#2c3e66'), C('#3a5590'))))
            else:
                items.append((p.x + p.y, 'box', (orect((p.x, p.y), u, 0.55, 0.4), h, h + 0.7, C('#d9dbdc'), C('#eceeee'))))
    items.sort(key=lambda it: it[0])
    b['items'] = [(k, d) for _, k, d in items]

# ---------------------------------------------------------------- primitive drawing
def P(pts, ox, oy): return [(x - ox, y - oy) for x, y in pts]

def newell(pts):
    nx = ny = nz = 0.0
    for i in range(len(pts)):
        x1, y1, z1 = pts[i]; x2, y2, z2 = pts[(i + 1) % len(pts)]
        nx += (y1 - y2) * (z1 + z2); ny += (z1 - z2) * (x1 + x2); nz += (x1 - x2) * (y1 + y2)
    return nx, ny, nz

def face(dr, pts, col, ox, oy):
    """draw a 3D polygon (e, n, h) if it faces the viewer, lambert-shaded; returns the shaded colour or None"""
    nx, ny, nz = newell(pts)
    if nx + ny + nz * VZ <= 1e-9: return None
    ln = math.sqrt(nx * nx + ny * ny + nz * nz) or 1
    col = shade(col, 0.62 + 0.42 * max(0.0, (nx * LX + ny * LY + nz * LZ) / ln))
    dr.polygon(P([iso(*p) for p in pts], ox, oy), fill=col, outline=shade(col, 0.68))
    return col

def prism(dr, ring, h0, h1, wall, roof, ox, oy, win=None, top=True):
    walls = []
    for (e1, n1), (e2, n2) in zip(ring, ring[1:]):
        if (n2 - n1) - (e2 - e1) > 1e-9:                       # outward normal (dn, -de) faces the viewer
            walls.append((e1 + e2 + n1 + n2, e1, n1, e2, n2))
    walls.sort()
    for _, e1, n1, e2, n2 in walls:
        L = math.hypot(e2 - e1, n2 - n1)
        f = 0.62 + 0.42 * max(0.0, ((n2 - n1) * LX - (e2 - e1) * LY) / L)
        col = shade(wall, f)
        dr.polygon(P([iso(e1, n1, h0), iso(e2, n2, h0), iso(e2, n2, h1), iso(e1, n1, h1)], ox, oy), fill=col, outline=shade(col, 0.68))
        if win: windows(dr, e1, n1, e2, n2, L, h0, h1, col, f, win, ox, oy)
    if top:
        dr.polygon(P([iso(e, n, h1) for e, n in ring], ox, oy), fill=roof, outline=shade(roof, 0.62))

def windows(dr, e1, n1, e2, n2, L, h0, h1, wallcol, f, win, ox, oy):
    kind, glass = win
    if abs(iso(e2, n2)[0] - iso(e1, n1)[0]) < 3.5 or h1 - h0 < 2.4: return
    g = shade(glass, 0.75 + f * 0.45)
    def quad(ta, tb, za, zb, col):
        ea, na, eb, nb = e1 + (e2 - e1) * ta, n1 + (n2 - n1) * ta, e1 + (e2 - e1) * tb, n1 + (n2 - n1) * tb
        dr.polygon(P([iso(ea, na, za), iso(eb, nb, za), iso(eb, nb, zb), iso(ea, na, zb)], ox, oy), fill=col)
    if kind == 'band':
        quad(0.35 / L, 1 - 0.35 / L, h0 + 1.0, h1 - 0.6, g); return
    slab = shade(wallcol, 0.84)
    for k in range(max(1, int((h1 - h0 - 0.6) / 3.3))):
        z = h0 + k * 3.3
        if k: dr.line(P([iso(e1, n1, z), iso(e2, n2, z)], ox, oy), fill=slab, width=1)
        if kind == 'office':
            quad(0.3 / L, 1 - 0.3 / L, z + 0.7, z + 2.8, g)
            for i in range(1, int(L / 1.6)):
                t = i * 1.6 / L
                dr.line(P([iso(e1 + (e2 - e1) * t, n1 + (n2 - n1) * t, z + 0.7), iso(e1 + (e2 - e1) * t, n1 + (n2 - n1) * t, z + 2.8)], ox, oy), fill=shade(wallcol, 0.9))
        else:
            n = int(L / 2.8) or (1 if L > 1.8 else 0)
            for i in range(n):
                tc = (i + 0.5) / n
                quad(tc - 0.55 / L, tc + 0.55 / L, z + 1.0, z + 2.25, g)

def tank(dr, e, n, z, r, hgt, rng, ox, oy):
    x, y = iso(e, n, z); x -= ox; y -= oy
    rx, ry, yt = r * S * 1.41, r * S * 0.71, y - hgt * HS
    col = C('#2a2b2f') if rng.random() < 0.85 else C('#e8e6df')
    dr.ellipse([x - rx, y - ry, x + rx, y + ry], fill=col)
    dr.rectangle([x - rx, yt, x + rx, y], fill=col)
    dr.ellipse([x - rx, yt - ry, x + rx, yt + ry], fill=shade(col, 1.6) if col[0] < 100 else shade(col, 0.92), outline=shade(col, 0.6))
    dr.line([(x - rx + 1, yt + 1), (x - rx + 1, y - 1)], fill=shade(col, 2.0) if col[0] < 100 else (255, 255, 255))

def ngon(c, r, n, rot=0.0):
    pts = [(c[0] + r * math.cos(rot + 2 * math.pi * k / n), c[1] + r * math.sin(rot + 2 * math.pi * k / n)) for k in range(n)]
    return pts + [pts[0]]

def scale_ring(ring, c, sa, sb=None, u=None):
    if u is None: return [(c[0] + (e - c[0]) * sa, c[1] + (n - c[1]) * sa) for e, n in ring]
    v = (-u[1], u[0]); out = []
    for e, n in ring:
        de, dn = e - c[0], n - c[1]
        a, b = de * u[0] + dn * u[1], de * v[0] + dn * v[1]
        out.append((c[0] + u[0] * a * sa + v[0] * b * sb, c[1] + u[1] * a * sa + v[1] * b * sb))
    return out

def frustum(dr, bot, top, z0, z1, col, ox, oy, speckle=None):
    for i in range(len(bot) - 1):
        pts = [(*bot[i], z0), (*bot[i + 1], z0), (*top[i + 1], z1), (*top[i], z1)]
        fc = face(dr, pts, col, ox, oy)
        if fc and speckle:
            rng, cols, dens = speckle
            area = math.hypot(bot[i + 1][0] - bot[i][0], bot[i + 1][1] - bot[i][1]) * (z1 - z0)
            for _ in range(int(area * dens)):
                s, t = rng.random(), rng.random()
                p = [pts[0][j] * (1 - s) * (1 - t) + pts[1][j] * s * (1 - t) + pts[2][j] * s * t + pts[3][j] * (1 - s) * t for j in range(3)]
                x, y = iso(*p); x -= ox; y -= oy
                dr.rectangle([x, y, x + 1, y + 1], fill=rng.choice(cols))
    dr.polygon(P([iso(e, n, z1) for e, n in top], ox, oy), fill=shade(col, 0.8), outline=shade(col, 0.6))

def pyramid(dr, ring, z0, apex, col, ox, oy):
    for i in range(len(ring) - 1):
        face(dr, [(*ring[i], z0), (*ring[i + 1], z0), apex], col, ox, oy)

def pitched_roof(dr, ring, h, ph, roof, wall, ox, oy, tiles=True):
    c0, c1, c2, c3 = ring[:4]
    R0 = ((c0[0] + c3[0]) / 2, (c0[1] + c3[1]) / 2, h + ph); R1 = ((c1[0] + c2[0]) / 2, (c1[1] + c2[1]) / 2, h + ph)
    for slope in ([(*c0, h), (*c1, h), R1, R0], [(*c2, h), (*c3, h), R0, R1]):
        fc = face(dr, slope, roof, ox, oy)
        if fc and tiles:
            for t in (0.33, 0.66):
                a = [slope[0][j] + (slope[3][j] - slope[0][j]) * t for j in range(3)]
                b = [slope[1][j] + (slope[2][j] - slope[1][j]) * t for j in range(3)]
                dr.line(P([iso(*a), iso(*b)], ox, oy), fill=shade(fc, 0.84))
    face(dr, [(*c1, h), (*c2, h), R1], wall, ox, oy)
    face(dr, [(*c3, h), (*c0, h), R0], wall, ox, oy)
    return R0, R1

# ---------------------------------------------------------------- object drawing
def stone_vimanas(poly, osm_id):
    """one stepped granite tower per shrine; long footprints (the Shore Temple) get a tall seaward tower and a smaller one"""
    c, u, hl, hs = rect_axes(poly)
    if real(*u)[0] < 0: u = (-u[0], -u[1])                                # +u points east, towards the sea
    if hl < 1.7 * hs: parts = [(c, hl, hs, 1.0)]
    else: parts = [((c[0] + u[0] * hl * 0.5, c[1] + u[1] * hl * 0.5), hl * 0.45, hs, 1.0),
                   ((c[0] - u[0] * hl * 0.45, c[1] - u[1] * hl * 0.45), hl * 0.35, hs * 0.8, 0.68)]
    return [dict(c=cc, u=u, hl=l, hs=w, H=min(18.0, max(6.0, 2.6 * min(l, w))) * f, seed=int(osm_id) % 997 + k, paint=False)
            for k, (cc, l, w, f) in enumerate(parts)]

def draw_building(dr, b, ox, oy):
    k, ring, h = b['kind'], b['ring'], b['h']
    if k == 'flat':
        prism(dr, ring, 0, h, b['wall'], b['roof'], ox, oy, b['win'])
        if b.get('inner'):
            dr.polygon(P([iso(e, n, h) for e, n in b['inner']], ox, oy), fill=shade(b['roof'], 0.9))
        for kind, d in b['items']:
            if kind == 'box': prism(dr, d[0], d[1], d[2], d[3], d[4], ox, oy)
            else: tank(dr, *d, ox, oy)
    elif k == 'pitched':
        prism(dr, ring, 0, h, b['wall'], None, ox, oy, b['win'], top=False)
        pitched_roof(dr, ring, h, b['pitch'], b['roof'], b['wall'], ox, oy)
    elif k == 'canopy':
        for e, n in ring[:-1:max(1, len(ring) // 4)]:
            dr.line(P([iso(e, n, 0), iso(e, n, h)], ox, oy), fill=C('#5b5b5b'), width=max(1, int(S / 3)))
        prism(dr, ring, h - 0.35, h, b['roof'], b['roof'], ox, oy)
    elif k == 'lighthouse':
        c = Polygon(ring).centroid.coords[0]
        if b.get('stone'):
            top = h - 5.5
            prism(dr, ngon(c, 3.6, 16), 0, top, C('#d6c7aa'), C('#c9b996'), ox, oy)
            prism(dr, ngon(c, 4.6, 16), top, top + 0.45, C('#e9e6de'), C('#d3cfc4'), ox, oy)
            prism(dr, ngon(c, 4.5, 16), top + 0.45, top + 1.4, C('#3c3f44'), C('#d3cfc4'), ox, oy, top=False)
            lan = ngon(c, 1.7, 16)
            prism(dr, lan, top + 0.45, top + 3.4, C('#bfe6f2'), C('#f6f3ec'), ox, oy)
            pyramid(dr, lan, top + 3.4, (*c, h), C('#f6f3ec'), ox, oy)
            return
        RED, WHITE = C('#c63a2e'), C('#f6f3ec')
        prism(dr, ring, 0, 11, C('#f1ede3'), C('#d9d4c8'), ox, oy, ('res', C('#3b4656')))
        shaft = ngon(c, 4.4, 3, 0.0)                              # triangular prism, one face towards the sea (pi/6 in real e, n)
        top = h - 7.5
        for i, z in enumerate(np.arange(11, top, 4.2)):
            prism(dr, shaft, z, min(z + 4.2, top), RED if i % 2 == 0 else WHITE, WHITE, ox, oy)
        for z0, r in ((top, 5.6), (top + 2.6, 3.8)):              # double gallery with railings
            prism(dr, ngon(c, r, 16), z0, z0 + 0.45, C('#e9e6de'), C('#d3cfc4'), ox, oy)
            prism(dr, ngon(c, r - 0.1, 16), z0 + 0.45, z0 + 1.4, C('#3c3f44'), C('#d3cfc4'), ox, oy, top=False)
        prism(dr, ngon(c, 2.6, 16), top + 0.45, top + 2.6, WHITE, WHITE, ox, oy)
        lan = ngon(c, 1.3, 16)
        prism(dr, lan, top + 3.05, top + 5.6, C('#bfe6f2'), RED, ox, oy)
        pyramid(dr, lan, top + 5.6, (*c, h), RED, ox, oy)
    elif k == 'minaret':
        c = Polygon(ring).centroid.coords[0]
        prism(dr, ring, 0, h * 0.62, b['wall'], b['wall'], ox, oy)
        prism(dr, scale_ring(ring, c, 1.35), h * 0.62, h * 0.65, b['wall'], shade(b['wall'], 0.95), ox, oy)
        prism(dr, scale_ring(ring, c, 0.8), h * 0.65, h * 0.86, b['wall'], b['wall'], ox, oy)
        x, y = iso(*c, h * 0.86); r = math.sqrt(Polygon(ring).area) * 0.5 * S * 1.2
        dr.ellipse([x - r - ox, y - r * 1.5 - oy, x + r - ox, y + r * 0.4 - oy], fill=C('#f7f6f0'), outline=C('#b9b5a8'))
        dr.line([(x - ox, y - r * 1.5 - oy), (x - ox, y - r * 1.5 - 2.5 * HS - oy)], fill=C('#d4a72c'), width=2)
    elif k == 'tower':
        c = Polygon(ring).centroid.coords[0]
        prism(dr, ring, 0, h, b['wall'], b['roof'], ox, oy, ('res', C('#3b4656')))
        pyramid(dr, ring, h, (*c, h + 3.5), C('#b05a3c'), ox, oy)

GOPURAM_COLS = [C('#e9c46a'), C('#e76f51'), C('#5fa8d3'), C('#8ac926'), C('#f4a6c1'), C('#f6f1e1'), C('#2a9d8f')]

def draw_gopuram(dr, g, ox, oy):
    c, u, hl, hs, H, seed = g['c'], g['u'], g['hl'], g['hs'], g['H'], g['seed']
    rng = R('gop', seed)
    base = orect(c, u, hl, hs)
    zb = H * 0.2
    prism(dr, base, 0, zb, C('#cbb994'), C('#b9a77f'), ox, oy)
    v = (-u[1], u[0])
    for side in (-1, 1):                                            # doorways on both long faces
        pts = [(c[0] + u[0] * a * hl * 0.22 + v[0] * side * hs, c[1] + u[1] * a * hl * 0.22 + v[1] * side * hs) for a in (-1, 1)]
        if side == 1: pts = pts[::-1]
        face(dr, [(*pts[0], 0), (*pts[1], 0), (*pts[1], zb * 0.75), (*pts[0], zb * 0.75)], C('#3a2a1e'), ox, oy)
    n = max(4, int(H / 4.5)); top_z = H * 0.84; dz = (top_z - zb) / n
    for k in range(n):
        sa0, sb0 = 0.94 - 0.56 * k / n, 0.9 - 0.36 * k / n
        sa1, sb1 = 0.94 - 0.56 * (k + 1) / n + 0.03, 0.9 - 0.36 * (k + 1) / n + 0.02
        col = (GOPURAM_COLS[(k // 2 + seed) % len(GOPURAM_COLS)] if k % 2 else C('#efe3c4')) if g['paint'] else C('#d8c7a0')
        frustum(dr, scale_ring(base, c, sa0, sb0, u), scale_ring(base, c, sa1, sb1, u), zb + k * dz, zb + (k + 1) * dz, col, ox, oy,
                speckle=(rng, GOPURAM_COLS + [C('#3d3d3d'), C('#8a6d3b')], 0.9))
    sa, sb = 0.94 - 0.56 + 0.03, (0.9 - 0.36 + 0.02) * 0.8
    top = orect(c, u, hl * sa, hs * sb)
    prism(dr, top, top_z, top_z + H * 0.05, C('#e9c46a') if g['paint'] else C('#d8c7a0'), C('#e2b85a'), ox, oy)
    R0, R1 = pitched_roof(dr, top, top_z + H * 0.05, H - top_z - H * 0.05, C('#d9a441') if g['paint'] else C('#c9b48a'), C('#e9c46a'), ox, oy, tiles=False)
    for i in range(5):                                              # golden kalasams along the ridge
        t = (i + 0.5) / 5
        x, y = iso(R0[0] + (R1[0] - R0[0]) * t, R0[1] + (R1[1] - R0[1]) * t, H)
        dr.line([(x - ox, y - oy), (x - ox, y - 1.6 * HS - oy)], fill=C('#e8b923'), width=max(1, int(S / 2.5)))
        dr.ellipse([x - 2 - ox, y - 1.6 * HS - 2 - oy, x + 2 - ox, y - 1.6 * HS + 2 - oy], fill=C('#f2c94c'))

TREE_GREENS = [C('#4f8a3c'), C('#5d9a42'), C('#6aa64a'), C('#477f3a'), C('#5a8f33')]

def draw_tree(dr, t, ox, oy):
    e, n, h, r, kind, ci = t
    x, y = iso(e, n); x -= ox; y -= oy
    g = TREE_GREENS[ci % len(TREE_GREENS)]
    if kind == 'palm':
        lean = (ci % 5 - 2) * 0.25 * S
        tx, ty = x + lean, y - h * HS
        dr.line([(x, y), (x + lean * 0.4, y - h * HS * 0.5), (tx, ty)], fill=C('#9a7b55'), width=max(1, int(S / 2.5)))
        for i in range(8):
            a = i * math.pi / 4 + ci * 0.3
            ex, ey = tx + math.cos(a) * 3.0 * S * 1.2, ty + math.sin(a) * 3.0 * S * 0.6 + 1.2 * HS
            mx, my = (tx + ex) / 2, (ty + ey) / 2 - 0.7 * HS
            dr.line([(tx, ty), (mx, my), (ex, ey)], fill=shade(g, 0.85 if math.sin(a) > 0 else 1.1), width=max(1, int(S / 2)))
        dr.ellipse([tx - 2, ty - 1, tx + 2, ty + 3], fill=C('#6b4f2a'))
        return
    if kind == 'boulder':                                                 # weathered granite, lit from the upper left
        cy = y - h * 0.5 * HS; rx, ry = r * S * 1.35, h * 0.5 * HS
        dr.ellipse([x - rx, cy - ry, x + rx, cy + ry], fill=C('#a8957a'), outline=C('#7d6c57'))
        dr.ellipse([x - rx * 0.85, cy - ry * 0.9, x + rx * 0.45, cy + ry * 0.35], fill=C('#bca98c'))
        dr.ellipse([x - rx * 0.55, cy - ry * 0.75, x - rx * 0.05, cy - ry * 0.25], fill=C('#cfbea2'))
        return
    if kind == 'column':
        rx = r * S * 1.3
        dr.ellipse([x - rx, y - h * HS, x + rx, y - 1.0 * HS], fill=shade(g, 0.8), outline=shade(g, 0.55))
        dr.ellipse([x - rx * 0.8, y - h * HS + 2, x + rx * 0.3, y - h * HS * 0.5], fill=g)
        return
    cy = y - (h - r) * HS
    rx, ry = r * S * 1.3, r * S * 1.1
    dr.line([(x, y), (x, cy + ry * 0.5)], fill=C('#6e5638'), width=max(1, int(S / 2)))
    dr.ellipse([x - rx, cy - ry, x + rx, cy + ry], fill=shade(g, 0.78), outline=shade(g, 0.55))
    dr.ellipse([x - rx * 0.9, cy - ry * 0.95, x + rx * 0.6, cy + ry * 0.55], fill=g)
    dr.ellipse([x - rx * 0.6, cy - ry * 0.8, x - rx * 0.05, cy - ry * 0.2], fill=shade(g, 1.18))
    rng = R('tl', ci, int(e), int(n))
    for _ in range(int(r * 3)):
        a, d = rng.uniform(0, 6.283), rng.uniform(0.2, 0.85)
        px, py = x + math.cos(a) * rx * d, cy + math.sin(a) * ry * d
        dr.rectangle([px, py, px + 1, py + 1], fill=shade(g, rng.choice((0.7, 1.25))))

PEOPLE_COLS = [C('#d6336c'), C('#f08c00'), C('#f2c94c'), C('#2b8a3e'), C('#1971c2'), C('#e03131'), C('#f8f9fa'), C('#7048e8'), C('#868e96')]

def draw_people(dr, grp, ox, oy):
    w = max(2, int(S * 0.5))
    for e, n, ci in grp:
        x, y = iso(e, n); x = int(x - ox); y = int(y - oy)
        dr.rectangle([x, y - int(0.8 * HS), x + w - 1, y], fill=C('#3b302a'))
        dr.rectangle([x, y - int(1.45 * HS), x + w - 1, y - int(0.8 * HS)], fill=PEOPLE_COLS[ci % len(PEOPLE_COLS)])
        dr.rectangle([x, y - int(1.75 * HS), x + w - 1, y - int(1.45 * HS)], fill=C('#5a3b28'))

def draw_umbrella(dr, d, ox, oy):
    e, n, col = d
    x, y = iso(e, n); x -= ox; y -= oy
    top = y - 2.3 * HS
    dr.line([(x, y), (x, top)], fill=C('#6b6b6b'), width=1)
    rx, ry = 1.3 * S * 1.41, 1.3 * S * 0.71
    dr.ellipse([x - rx, top - ry, x + rx, top + ry * 0.8], fill=col, outline=shade(col, 0.6))
    dr.pieslice([x - rx, top - ry, x + rx, top + ry * 0.8], 200, 250, fill=(250, 250, 245))

def draw_lamp(dr, d, ox, oy):
    e, n, u = d
    x, y = iso(e, n); x -= ox; y -= oy
    top = y - 9 * HS
    dr.line([(x, y), (x, top)], fill=C('#5f6368'), width=max(1, int(S / 3)))
    ax, ay = iso(e + u[0] * 1.6, n + u[1] * 1.6, 9); ax -= ox; ay -= oy
    dr.line([(x, top), (ax, ay)], fill=C('#5f6368'), width=1)
    dr.rectangle([ax - 2, ay, ax + 2, ay + 2], fill=C('#fff4c2'), outline=C('#5f6368'))

def draw_deck(dr, d, ox, oy, GIRDER=GIRDER):
    """one piece of a raised road or of the metro viaduct: (far0, far1, near1, near0) edge points, deck heights at both ends,
    solid = wall down to the ground; a metro piece has the girder depth as one more value and lists its rails as the mark"""
    (f0, f1, n1, n0), z0, z1, solid, f, col, mark, *g = d
    if g: GIRDER = g[0]
    def strip(a, b, lo0, hi0, lo1, hi1, c):                    # an upright face over the edge a-b
        dr.polygon(P([iso(*a, lo0), iso(*b, lo1), iso(*b, hi1), iso(*a, hi0)], ox, oy), fill=c)
    strip(f0, f1, z0, z0 + PARAPET, z1, z1 + PARAPET, shade(CONCRETE, 0.86))                # far parapet, its road side
    side = shade(CONCRETE, f)
    strip(n0, n1, 0 if solid else max(0, z0 - GIRDER), z0, 0 if solid else max(0, z1 - GIRDER), z1, side)
    if not solid: dr.line(P([iso(*n0, max(0, z0 - GIRDER)), iso(*n1, max(0, z1 - GIRDER))], ox, oy), fill=shade(side, 0.6))
    dr.polygon(P([iso(*f0, z0), iso(*f1, z1), iso(*n1, z1), iso(*n0, z0)], ox, oy), fill=col)
    for t0, t1 in mark if g else ():                           # rails: how far across the deck each one lies at the two ends
        dr.line(P([iso(f0[0] + (n0[0] - f0[0]) * t0, f0[1] + (n0[1] - f0[1]) * t0, z0), iso(f1[0] + (n1[0] - f1[0]) * t1, f1[1] + (n1[1] - f1[1]) * t1, z1)], ox, oy), fill=RAILS)
    if mark and not g:
        a, b = ((f0[0] + n0[0]) / 2, (f0[1] + n0[1]) / 2), ((f1[0] + n1[0]) / 2, (f1[1] + n1[1]) / 2)
        if mark == 'centre': b, z1 = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), (z0 + z1) / 2       # a dash on half of every piece
        dr.line(P([iso(*a, z0), iso(*b, z1)], ox, oy), fill=MEDIAN if mark == 'median' else MARK, width=max(1, int((1.2 if mark == 'median' else 0.25) * S)))
    strip(n0, n1, z0, z0 + PARAPET, z1, z1 + PARAPET, shade(CONCRETE, f + 0.08))
    dr.line(P([iso(*n0, z0 + PARAPET), iso(*n1, z1 + PARAPET)], ox, oy), fill=shade(CONCRETE, 1.12))

def face_out(dr, pts, col, out, ox, oy):
    """face() for a polygon whose outside lies towards the vector out"""
    n = newell(pts)
    return face(dr, pts if n[0] * out[0] + n[1] * out[1] + n[2] * out[2] > 0 else pts[::-1], col, ox, oy)

def draw_hall(dr, d, ox, oy):
    """one bay of an elevated metro station: (far0, far1, near1, near0) edge points, rail level, the bottom of its block, roofed or not
    (a line passes over it), end walls to draw as (edge point, edge point, outward direction). The concourse block under the tracks
    with a strip of windows, a blue band at platform level, the glazed platform level over it and a vaulted roof."""
    (f0, f1, n1, n0), z, bot, roofed, gables = d
    ring = ccw([f0, f1, n1, n0, f0])
    prism(dr, ring, bot, z - 2.8, CONCRETE, None, ox, oy, top=False)
    prism(dr, ring, z - 2.8, z, CONCRETE, None, ox, oy, ('band', C('#3b4656')), top=False)
    prism(dr, ring, z, z + 1.0, METRO_BLUE, None, ox, oy, top=False)
    prism(dr, ring, z + 1.0, z + HALL, METRO_GLASS, shade(CONCRETE, 0.8), ox, oy, top=not roofed)
    if not roofed: return
    arch = [((1 - math.cos(j * math.pi / 6)) / 2, math.sin(j * math.pi / 6) * VAULT) for j in range(7)]      # across, from the far edge to the near
    at = lambda a, b, t, h: (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, z + HALL + h)
    for (t0, h0), (t1, h1) in zip(arch, arch[1:]):
        face_out(dr, [at(f0, n0, t0, h0), at(f1, n1, t0, h0), at(f1, n1, t1, h1), at(f0, n0, t1, h1)], METRO_ROOF, (0, 0, 1), ox, oy)
    for a, b, out in gables: face_out(dr, [at(a, b, t, h) for t, h in arch], METRO_GLASS, (*out, 0), ox, oy)

def draw_object(dr, o, ox, oy):
    kind, d = o
    if kind == 'bld': draw_building(dr, d, ox, oy)
    elif kind == 'tree': draw_tree(dr, d, ox, oy)
    elif kind == 'boxes':
        for ring, h0, h1, wall, roof, win in d: prism(dr, ring, h0, h1, wall, roof, ox, oy, win)
    elif kind == 'gopuram': draw_gopuram(dr, d, ox, oy)
    elif kind == 'people': draw_people(dr, d, ox, oy)
    elif kind == 'umbrella': draw_umbrella(dr, d, ox, oy)
    elif kind == 'lamp': draw_lamp(dr, d, ox, oy)
    elif kind == 'deck': draw_deck(dr, d, ox, oy)
    elif kind == 'hall': draw_hall(dr, d, ox, oy)

# ---------------------------------------------------------------- scene generation
def add(objs, kind, data, e, n, bb, k=0.0):
    objs.append((e + n + k, kind, data, bb))                   # k: sort-key lean for things up on a flyover deck

def bb_of(ring, hmax):
    es, ns = [p[0] for p in ring], [p[1] for p in ring]
    return (min(es), min(ns), max(es), max(ns), hmax)

CAR_COLS = [('#f4f4f2', 35), ('#b9bcc0', 25), ('#6f7378', 10), ('#c0392b', 10), ('#2e5c9a', 8), ('#25262a', 7), ('#a8743a', 5)]

def vehicle(rng, cls, c, u, objs, z=0.0):
    big = cls in ('trunk', 'primary', 'secondary', 'primary_link', 'trunk_link')
    kind = rng.choices(('bike', 'car', 'auto', 'bus', 'lorry'), (38, 30, 18, 9 if big else 0, 5))[0]
    def at(shift): return (c[0] + u[0] * shift, c[1] + u[1] * shift)
    if kind == 'bike':
        shirt = PEOPLE_COLS[rng.randrange(len(PEOPLE_COLS))]
        boxes = [(orect(c, u, 0.9, 0.3), 0.3, 0.85, C('#2a2a2e'), C('#3a3a40'), None),
                 (orect(at(-0.15), u, 0.25, 0.25), 0.85, 1.55, shirt, shirt, None),
                 (orect(at(-0.15), u, 0.16, 0.16), 1.55, 1.85, C('#222222'), C('#333333'), None)]
    elif kind == 'car':
        col = wpick(rng, CAR_COLS)
        boxes = [(orect(c, u, 2.1, 0.88), 0.3, 0.95, col, col, None),
                 (orect(at(-0.2), u, 1.1, 0.78), 0.95, 1.5, C('#3a4552'), shade(col, 0.95), None)]
    elif kind == 'auto':
        boxes = [(orect(c, u, 1.35, 0.68), 0.3, 1.0, C('#f2c22b'), C('#e2b21b'), None),
                 (orect(at(-0.25), u, 0.95, 0.66), 1.0, 1.75, C('#2b2b2b'), C('#1f1f1f'), None)]
    elif kind == 'bus':
        col = C(rng.choice(('#b8322b', '#2d6e9e', '#c94f1f', '#2f7d4f')))
        boxes = [(orect(c, u, 5.5, 1.25), 0.35, 3.1, col, C('#d9d9d6'), ('band', C('#2f3a46')))]
    else:
        boxes = [(orect(at(-1.2), u, 3.0, 1.2), 0.8, 3.2, C('#c46a2a'), C(rng.choice(('#2f6fb0', '#3f8a4a', '#b0302f'))), None),
                 (orect(at(2.9), u, 1.0, 1.15), 0.5, 2.8, C(rng.choice(('#e8892a', '#f0c040'))), C('#ddd7c8'), None)]
    if z: boxes = [(ring, h0 + z, h1 + z, *rest) for ring, h0, h1, *rest in boxes]          # up on a flyover deck, drawn after it
    add(objs, 'boxes', boxes, c[0], c[1], (c[0] - 6, c[1] - 6, c[0] + 6, c[1] + 6, 3.5 + z), z and z + 8)

VEH_GAP = {'trunk': 9, 'primary': 10, 'secondary': 15, 'tertiary': 24, 'primary_link': 18, 'secondary_link': 22,
           'trunk_link': 18, 'unclassified': 40, 'residential': 55, 'living_street': 80, 'service': 130}

def make_vehicles(roads, objs):
    decks = [r for r in roads if r['z']]; under = shapely.STRtree([r['poly'] for r in decks]) if decks else None
    for i, r in enumerate(roads):
        gap = VEH_GAP.get(r['cls'])
        if not gap: continue
        line = r['line'].intersection(WORLD)
        rng = R('veh', i)
        for part in getattr(line, 'geoms', [line]):
            if part.geom_type != 'LineString' or part.length < 3: continue
            L, s = part.length, rng.uniform(0, gap)
            while s < L - 1:
                p, q = part.interpolate(s), part.interpolate(s + 1.0)
                de, dn = q.x - p.x, q.y - p.y; d = math.hypot(de, dn) or 1; ue, un = de / d, dn / d
                w = r['w']
                if r['oneway']: off, head = rng.uniform(-w / 4, w / 4), 1
                else:
                    head = rng.choice((1, -1)); off = head * w / 4 * rng.uniform(0.7, 1.15)
                    if r['cls'] in ('residential', 'living_street', 'unclassified') and rng.random() < 0.5:
                        off = head * (w / 2 - 0.9)
                z = zat(r, p) if r['z'] else 0.0
                hid = under and not r['z'] and any(zat(decks[j], p) < LOW for j in under.query(p, predicate='intersects'))   # in the solid foot of a ramp
                vehicle(rng, r['cls'], (p.x - un * off, p.y + ue * off), (ue * head, un * head), [] if hid else objs, z)
                s += gap * rng.uniform(0.5, 1.5)

def make_decks(roads, objs, shadows):
    """--flyovers: every raised road becomes short pieces (deck, side, parapets) and piers under the bridges, sorted with the buildings.
    The sort key leans on the height: where two decks overlap on screen the higher one must be drawn later."""
    unit = lambda p, q: ((q[0] - p[0]) / (math.dist(p, q) or 1), (q[1] - p[1]) / (math.dist(p, q) or 1))
    leave = {}                                                 # end point -> the directions in which raised roads leave it
    for r in roads:
        c = r['deck'].coords if r['z'] else ()
        for p, q in ((c[0], c[1]), (c[-1], c[-2])) if c else (): leave.setdefault(pkey(p), []).append(unit(p, q))
    for r in roads:
        if not r['z']: continue
        c, z, hw = list(r['deck'].coords), r['z'], r['w'] / 2
        nrm = [(-uy, ux) for ux, uy in map(unit, c, c[1:])]    # left-hand unit normal of every piece
        def past(p, q, n, s):                                  # the normal just past an end, on the raised road that carries on: the edges meet
            dot = lambda m: m[0] * n[0] + m[1] * n[1]
            m = max(((s * oy, -s * ox) for ox, oy in leave[pkey(p)] if (ox, oy) != unit(p, q)), key=dot, default=n)
            return m if dot(m) > 0.5 else n
        ext = [past(c[0], c[1], nrm[0], 1)] + nrm + [past(c[-1], c[-2], nrm[-1], -1)]
        vn = [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in zip(ext, ext[1:])]       # mitred at the vertices
        left = [(e + hw * a / max(0.5, a * a + b * b), n + hw * b / max(0.5, a * a + b * b)) for (e, n), (a, b) in zip(c, vn)]
        right = [(2 * e - x, 2 * n - y) for (e, n), (x, y) in zip(c, left)]
        mark = None if r['w'] < 8 else 'median' if r['w'] >= 14 and not r['oneway'] else 'centre'
        col, since = ASPHALT if r['w'] >= 8 else ASPHALT_MINOR, PIER_GAP / 2
        for k, (a, b) in enumerate(nrm):
            if not shapely.contains_xy(WORLD, (c[k][0] + c[k + 1][0]) / 2, (c[k][1] + c[k + 1][1]) / 2): continue
            s = 1 if a + b > 0 else -1                         # which side faces the viewer
            near, far = (left, right) if s > 0 else (right, left)
            ring, zt = [far[k], far[k + 1], near[k + 1], near[k]], max(z[k], z[k + 1])
            f = 0.62 + 0.42 * max(0.0, s * (a * LX + b * LY))
            objs.append(((c[k][0] + c[k][1] + c[k + 1][0] + c[k + 1][1]) / 2 + zt, 'deck', (ring, z[k], z[k + 1], zt < LOW, f, col, mark), bb_of(ring, zt + 3)))
            shadows.append(('p', list(Polygon(ring + [(e + SUN[0] * zt, n + SUN[1] * zt) for e, n in ring]).convex_hull.exterior.coords)))
            since += math.dist(c[k], c[k + 1])
            if since >= PIER_GAP and z[k] >= LOW:
                since = 0.0
                for t in ((-0.75, 0.75) if hw >= 5 else (0,)):  # two piers under a wide deck, one under a narrow one
                    p = (c[k][0] + (left[k][0] - c[k][0]) * t, c[k][1] + (left[k][1] - c[k][1]) * t)
                    add(objs, 'boxes', [(orect(p, (b, -a), 0.7, 0.7), 0, z[k] - GIRDER, PIER, PIER, None)], p[0], p[1], (p[0] - 2, p[1] - 2, p[0] + 2, p[1] + 2, z[k]))

def make_metro(up, D, objs, shadows):
    """--metro: the viaduct, its piers, the stations and the tunnel mouths, sorted with the buildings like the flyover decks.
    Every track is its own way. Two tracks of one line that run side by side share one deck, centred on the line between them,
    and the rails are drawn where the two tracks are mapped; where the tracks part (an island platform) the deck widens with
    them. A track with no mate is a deck of its own; a siding or a link track is drawn first, so a line's deck lies over it."""
    unit = lambda p, q: ((q[0] - p[0]) / (math.dist(p, q) or 1), (q[1] - p[1]) / (math.dist(p, q) or 1))
    lines = [w for w in up if w['name']]; num = {id(w): n for n, w in enumerate(lines)}
    tree, busy = shapely.STRtree([w['line'] for w in lines]), shapely.STRtree([r['poly'] for r in D['roads'] if r['z']])
    street = [r for r in D['roads'] if not r['z']]; lanes = shapely.STRtree([r['poly'] for r in street])
    stops = [s for w in up for s in w['stops']]
    podia = [b for b, t, _ in D['buildings'] if station_block(b, t, stops)]      # the stations' mapped buildings: their concourses
    houses = shapely.STRtree([b for b, t, _ in D['buildings'] if not station_block(b, t, stops)])
    roofs = shapely.STRtree([b for b, _, _ in D['buildings']])
    def key(mid, zt):                                          # a piece's place in the drawing order. Beside a concourse building, which is one
        k = mid[0] + mid[1] + zt                               # wide object drawn at its centre, a piece is never drawn before that building
        for b in podia:
            pk = b.centroid.x + b.centroid.y
            if k < pk and b.distance(Point(mid)) < 30: k = pk + 0.5 + 0.002 * (k - pk)
        return k
    def blocked(p, house=False):                               # no pier or stair foot stands here: under a road deck, in a carriageway
        pt = Point(p)                                          # (the kerb strip, a wide road's median and the gap beside a one-way lane are free)
        if len(busy.query(pt, predicate='dwithin', distance=2.5)): return True
        for j in lanes.query(pt, predicate='dwithin', distance=1.0):
            r = street[j]; d = r['line'].distance(pt)
            if d < min(r['w'] / 2 - 1.0, 3.5 if r['oneway'] else 99) and not (r['w'] >= 11 and not r['oneway'] and d < 1.6): return True
        return house and len(houses.query(pt, predicate='dwithin', distance=1.2)) > 0
    def mates(w):                                              # the other track of the same line beside each vertex: (way, point on it, distance)
        c, out, last = w['deck'].coords, [], None
        for k, p in enumerate(c):
            (ux, uy), cand = unit(c[max(k - 1, 0)], c[min(k + 1, len(c) - 1)]), []
            for j in tree.query(Point(p), predicate='dwithin', distance=16.0):
                o = lines[j]; q = o['deck'].interpolate(o['deck'].project(Point(p))); d = math.dist(p, (q.x, q.y))
                if o is not w and o['name'] == w['name'] and d > 1 and abs((q.x - p[0]) * ux + (q.y - p[1]) * uy) < 0.5 * d: cand.append((d - 3.0 * (o is last), id(o), o, q, d))
            out.append(min(cand)[2:] if cand else None); last = out[-1] and out[-1][0]      # the mate before keeps its place unless another is 3 m nearer
        return out
    for w in lines: w['mate'] = mates(w)
    for w in up:
        c, z, cen, hw, zc, mine, st, rail = list(w['deck'].coords), w['z'], [], [], [], [], [], []
        for k, p in enumerate(c):
            o, q, d = (w['mate'][k] if w['name'] else None) or (None, None, 0.0)
            if o is not None:                                  # only if that track's own mate here is this one (a third track stands alone)
                back = o['mate'][int(np.abs(o['cum'] - o['deck'].project(q)).argmin())]
                if not back or back[0] is not w: o = None
            cen.append(((p[0] + q.x) / 2, (p[1] + q.y) / 2) if o is not None else p); hw.append(d / 2 + TRACK if o is not None else TRACK)
            zc.append(max(z[k], zat(o, q)) if o is not None else z[k]); mine.append(o is None or num[id(w)] < num[id(o)])
            rail.append([p, (q.x, q.y)] if o is not None else [p])
            st.append(any(math.dist(cen[-1], (s.x, s.y)) < STATION / 2 for s in w['stops'] + (o['stops'] if o is not None else [])) if w['name'] else False)
        pair = [k for k in range(len(cen)) if hw[k] > TRACK]
        for a, b in zip(pair, pair[1:]):                       # a short gap in the pairing (a jog in the mapped track) is bridged
            for k in range(a + 1, b) if b - a <= 4 else ():
                t = (k - a) / (b - a); mine[k] = mine[a]; zc[k] = zc[a] + (zc[b] - zc[a]) * t
                cen[k], hw[k] = (cen[a][0] + (cen[b][0] - cen[a][0]) * t, cen[a][1] + (cen[b][1] - cen[a][1]) * t), hw[a] + (hw[b] - hw[a]) * t
                rail[k] = [c[k], (2 * cen[k][0] - c[k][0], 2 * cen[k][1] - c[k][1])]
        reach = [min(2, k, len(zc) - 1 - k) for k in range(len(zc))]
        zc = w['zc'] = [sum(zc[k - r:k + r + 1]) / (2 * r + 1) for k, r in enumerate(reach)]      # the deck's height along this track: the higher of
        nrm = [(-uy, ux) for ux, uy in map(unit, cen, cen[1:])]; nrm = [nrm[0]] + nrm + [nrm[-1]]  # the two tracks, eased where the pairing changes
        vn = [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in zip(nrm, nrm[1:])]         # the left-hand normal at each vertex, mitred
        vn = [(a / max(0.5, a * a + b * b), b / max(0.5, a * a + b * b)) for a, b in vn]
        def edges(hl, hr): return [(e + h * a, n + h * b) for (e, n), (a, b), h in zip(cen, vn, hl)], [(e - h * a, n - h * b) for (e, n), (a, b), h in zip(cen, vn, hr)]
        def wing(k, sg):                                       # how far a station's platform reaches beyond the deck: it keeps clear of the houses
            edge = Point(cen[k][0] + sg * hw[k] * vn[k][0], cen[k][1] + sg * hw[k] * vn[k][1])
            near = houses.query(edge, predicate='dwithin', distance=PLATFORM + 1.5)
            return min([PLATFORM] + [max(0.3, float(houses.geometries[j].distance(edge)) - 1.5) for j in near])
        wl, wr = ([wing(k, sg) if st[k] else PLATFORM for k in range(len(cen))] for sg in (1, -1))
        wl, wr = ([min(v[max(k - 1, 0):k + 2]) for k in range(len(v))] for v in (wl, wr))
        deck, hall, since, run, last = edges(hw, hw), edges([h + x for h, x in zip(hw, wl)], [h + x for h, x in zip(hw, wr)]), SPAN / 2, 0.0, -9
        for k in range(len(cen) - 1):
            mid, (ux, uy), L = ((cen[k][0] + cen[k + 1][0]) / 2, (cen[k][1] + cen[k + 1][1]) / 2), unit(cen[k], cen[k + 1]), math.dist(cen[k], cen[k + 1])
            stn = st[k] and st[k + 1]; run = run + L if stn else 0.0
            if not (mine[k] or mine[k + 1]) or not shapely.contains_xy(WORLD, *mid): continue
            if w['svc'] and len(roofs.query(Point(mid), predicate='intersects')): continue        # a siding inside the depot's shed
            if not w['name'] and len(tree.query(Point(mid), predicate='dwithin', distance=TRACK)): continue   # a crossover within a line's own deck
            s = 1 if ux - uy > 0 else -1                       # which side faces the viewer (the left-hand normal is (-uy, ux))
            (left, right), zt = (hall if stn else deck), max(zc[k], zc[k + 1]); near, far = (left, right) if s > 0 else (right, left)
            ring, f = [far[k], far[k + 1], near[k + 1], near[k]], 0.62 + 0.42 * max(0.0, s * (-uy * LX + ux * LY))
            shadows.append(('p', list(Polygon(ring + [(e + SUN[0] * zt, n + SUN[1] * zt) for e, n in ring]).convex_hull.exterior.coords)))
            if not stn:
                def across(i, p):                              # where a track lies between the far and the near edge, and half a gauge in the same measure
                    (fx, fy), (nx, ny) = far[i], near[i]; l2 = (nx - fx) ** 2 + (ny - fy) ** 2
                    return ((p[0] - fx) * (nx - fx) + (p[1] - fy) * (ny - fy)) / l2, 0.72 / math.sqrt(l2)
                marks = [(t0 + sg * g0, t1 + sg * g1) for p0, p1 in zip(rail[k], rail[k + 1]) for (t0, g0), (t1, g1) in [(across(k, p0), across(k + 1, p1))] for sg in (-1, 1)]
                objs.append((key(mid, zt) - (0 if w['name'] else 3), 'deck', (ring, zc[k], zc[k + 1], zt < LOW, f, TRACKBED, marks, BOX), bb_of(ring, zt + 3)))
                since += L
                if since < SPAN or zc[k] < LOW + BOX: continue
                top, n = zc[k] - BOX, vn[k]; at = lambda i, d: (cen[i][0] + n[0] * d, cen[i][1] + n[1] * d)
                j = next((j for j in (k, k + 1, k - 1, k + 2, k - 2) if last + 2 < j < len(cen) and not w['on'][j] and zc[j] >= LOW + BOX and not blocked(cen[j])), None)
                if j is not None:                              # a single pier with a hammerhead, moved along the track off a carriageway
                    legs = [(orect(cen[j], (ux, uy), 0.9, 0.9), 0, zc[j] - BOX - 1.2, PIER, PIER, None), (orect(cen[j], vn[j], min(hw[j] - 1.0, 2.8), 1.0), zc[j] - BOX - 1.2, zc[j] - BOX, PIER, PIER, None)]
                    since, last = 0.0, j; add(objs, 'boxes', legs, *cen[j], (cen[j][0] - 3, cen[j][1] - 3, cen[j][0] + 3, cen[j][1] + 3, top))
                    continue
                side = [next((d for d in np.arange(max(hw[k], 5.2 if w['on'][k] else 0) + 1.0, 17.0, 1.5) if not blocked(at(k, sg * d), True)), None) for sg in (1, -1)]
                if None not in side:                           # else a portal frame that straddles the road, the deck or the line under it
                    a_, b_ = at(k, side[0]), at(k, -side[1]); legs = [(orect(q, (ux, uy), 0.9, 0.9), 0, top - 1.4, PIER, PIER, None) for q in sorted((a_, b_), key=sum)]
                    legs.append((orect(((a_[0] + b_[0]) / 2, (a_[1] + b_[1]) / 2), n, (side[0] + side[1]) / 2 + 0.9, 1.0), top - 1.4, top, PIER, PIER, None))
                    since, last = 0.0, k; add(objs, 'boxes', legs, *cen[k], bb_of([q for g in legs for q in g[0]], top))
                continue
            over = any(o['name'] != w['name'] and zat(o, Point(mid)) > zt + 3 for o in (lines[j] for j in tree.query(Point(mid), predicate='dwithin', distance=2 * TRACK)))
            block = any(b.distance(Point(mid)) < hw[k] for b in podia)         # over the station's mapped building: that is the concourse
            bot = w['on'][k] + HALL if w['on'][k] else zt - 2.8 if block else zt - CONCOURSE      # a station over another line's station stands on it
            first, end = k == 0 or not st[k - 1], k + 2 >= len(st) or not st[k + 2]
            gables = [(far[i], near[i], out) for i, out, is_end in ((k, (-ux, -uy), first), (k + 1, (ux, uy), end)) if is_end and out[0] + out[1] > 0]
            objs.append((key(mid, zt), 'hall', (ring, zt, bot, not over, gables), bb_of(ring, zt + HALL + VAULT + 1)))
            if w['on'][k] or block: continue
            legs = [(orect(q, (ux, uy), 0.8, 0.8), 0, bot, PIER, PIER, None) for t in (0.15, 0.85) for q in [(far[k][0] + (near[k][0] - far[k][0]) * t, far[k][1] + (near[k][1] - far[k][1]) * t)]
                    if not blocked(q, True)] if k % 3 == 0 else []
            for dist, sg in ((30.0, -1), (STATION - 30.0, 1)): # stairs down to the street on both sides, near both ends, where there is room
                for edge, out in ((left[k], 1), (right[k], -1)) if run - L < dist <= run else ():
                    steps = [(edge[0] - uy * out * 2.2 + ux * sg * i * 3.2, edge[1] + ux * out * 2.2 + uy * sg * i * 3.2) for i in range(4)]
                    if not any(blocked(q, True) or any(b.contains(Point(q)) for b in podia) for q in steps):
                        legs += [(orect(q, (ux, uy), 1.6, 1.8), 0, bot * (1 - i / 4), CONCRETE, shade(CONCRETE, 0.9), None) for i, q in enumerate(steps)]
            if legs: add(objs, 'boxes', legs, *mid, bb_of([q for g in legs for q in g[0]], bot))
    seen = set()                                               # a tunnel mouth: a concrete frame with a dark opening, where a tunnel meets open track
    for t in D['metro']:
        for p in (t['line'].coords[0], t['line'].coords[-1]) if t['tun'] else ():
            for o in D['metro']:
                c = o['line'].coords; q = c[1] if pkey(c[0]) == pkey(p) else c[-2] if pkey(c[-1]) == pkey(p) else None
                if o['tun'] or q is None or (pkey(p), id(o)) in seen or not shapely.contains_xy(WORLD, *p): continue
                seen.add((pkey(p), id(o))); u = unit(p, q)
                frame = (orect((p[0] - u[0] * 2.0, p[1] - u[1] * 2.0), u, 2.4, 3.4), 0, 5.6, CONCRETE, shade(CONCRETE, 0.9), None)
                mouth = (orect((p[0] + u[0] * 0.5, p[1] + u[1] * 0.5), u, 0.3, 2.3), 0, 4.4, C('#2b2a2e'), C('#2b2a2e'), None)
                add(objs, 'boxes', [frame, mouth] if u[0] + u[1] > 0 else [mouth, frame], *p, (p[0] - 6, p[1] - 6, p[0] + 6, p[1] + 6, 6))

def make_trees(D, blds, sea, objs, shadows):
    rng = np.random.default_rng(11)
    blockers = [b for b, _, _ in blds] + [r['poly'] for r in D['roads']] + [l.buffer(2.5) for l in D['rails']] + \
               [p for p, _ in D['water']] + [p for _, k, p in D['ground'] if k in ('pitch', 'beach', 'parking', 'pool', 'runway', 'apron')]
    if sea is not None: blockers.append(sea)
    tree_idx = shapely.STRtree(blockers)
    def free(xs, ys, dist=1.4):
        pts = shapely.points(xs, ys)
        hit = tree_idx.query(pts, predicate='dwithin', distance=dist)
        ok = np.ones(len(pts), bool); ok[hit[0]] = False
        return ok & shapely.contains_xy(WORLD, xs, ys)
    canopy = f'{A.data}/canopy_2m.tif'
    if os.path.exists(canopy):                       # real trees: Meta/WRI canopy height, sampled every 5.5 m
        import rasterio
        with rasterio.open(canopy) as r: chm, (tx0, tres, ty1) = r.read(1), (r.transform.c, r.transform.a, r.transform.f)
        sp = 5.5
        gx, gy = np.meshgrid(np.arange(W0, E0, sp), np.arange(S0, N0, sp))
        xs = gx.ravel() + rng.uniform(-sp / 3, sp / 3, gx.size); ys = gy.ravel() + rng.uniform(-sp / 3, sp / 3, gy.size)
        te, tn = real(xs, ys); ci, ri = ((te - tx0) / tres).astype(int), ((ty1 - tn) / tres).astype(int)   # the raster is in real metres
        inb = (ci >= 0) & (ci < chm.shape[1]) & (ri >= 0) & (ri < chm.shape[0])
        ch = np.zeros(len(xs)); ch[inb] = chm[ri[inb], ci[inb]]
        ok = ch >= 4; ok[ok] = free(xs[ok], ys[ok], 1.0)
        canopy_pts = [(x, y, True, h) for x, y, h in zip(xs[ok], ys[ok], ch[ok])]
    else: canopy_pts = None
    if canopy_pts is None:                           # random scatter, weighted by park / wood zones
        sp = 6.5
        gx, gy = np.meshgrid(np.arange(W0, E0, sp), np.arange(S0, N0, sp))
        xs = gx.ravel() + rng.uniform(-sp / 2, sp / 2, gx.size); ys = gy.ravel() + rng.uniform(-sp / 2, sp / 2, gy.size)
        ok = free(xs, ys); xs, ys = xs[ok], ys[ok]
        zone_p = {'park': 0.55, 'wood': 0.8, 'cemetery': 0.35, 'campus': 0.25, 'religious': 0.12, 'wetland': 0.2}
        zones = [(p, zone_p[k], k) for _, k, p in D['ground'] if k in zone_p]
        prob = np.full(len(xs), 0.075); parky = np.zeros(len(xs), bool)
        if zones:
            zt = shapely.STRtree([z[0] for z in zones])
            hit = zt.query(shapely.points(xs, ys), predicate='intersects')
            zp = np.array([z[1] for z in zones])
            np.maximum.at(prob, hit[0], zp[hit[1]])
            parky[hit[0][zp[hit[1]] >= 0.35]] = True
        keep = rng.random(len(xs)) < prob
    pts = canopy_pts if canopy_pts is not None else [(x, y, pk, 0) for x, y, pk in zip(xs[keep], ys[keep], parky[keep])]
    # avenue trees along streets, tree rows and mapped single trees
    cx, cy = [], []
    for r in ([] if canopy_pts is not None else D['roads']):          # avenue trees only without canopy data
        if r['cls'] not in ('primary', 'secondary', 'tertiary', 'residential', 'unclassified'): continue
        for side in (1, -1):
            try: off = r['line'].offset_curve(side * (r['w'] / 2 + 2.2))
            except Exception: continue
            for part in getattr(off, 'geoms', [off]):
                for s in np.arange(rng.uniform(0, 11), part.length, 11.0):
                    if rng.random() < 0.42:
                        p = part.interpolate(s); cx.append(p.x); cy.append(p.y)
    for l in D['tree_rows']:
        for s in np.arange(0, l.length, 6.0):
            p = l.interpolate(s); cx.append(p.x); cy.append(p.y)
    cx = np.array(cx); cy = np.array(cy)
    if len(cx):
        ok = free(cx, cy, 1.0)
        pts += [(x, y, True, 0) for x, y in zip(cx[ok], cy[ok])]
    pts += [(x, y, True, 0) for x, y in D['trees'] if WORLD.contains(Point(x, y))]
    prng = random.Random(5)
    for x, y, pk, ch in pts:
        roll = prng.random()
        kind = ('round' if roll < 0.75 else 'palm' if roll < 0.87 else 'column') if pk else \
               ('round' if roll < 0.5 else 'palm' if roll < 0.88 else 'column')
        if kind == 'round': r = prng.uniform(2.0, 4.6 if pk else 3.6); h = 2 * r + prng.uniform(1.5, 4.0)
        elif kind == 'palm': r = 2.6; h = prng.uniform(8, 13)
        else: r = 1.1; h = prng.uniform(6.5, 10)
        if ch: h = float(ch); r = min(max(0.3 * h, 1.8), 5.5) if kind == 'round' else r     # measured canopy height
        add(objs, 'tree', (x, y, h, r, kind, prng.randrange(1000)), x, y, (x - r - 3, y - r - 3, x + r + 3, y + r + 3, h + 2))
        sh = h * 0.7 if kind != 'palm' else h * 0.9
        shadows.append(('e', x + SUN[0] * sh, y + SUN[1] * sh, r if kind != 'palm' else 2.2))

def make_beach(D, sea, objs, shadows):
    beach = unary_union([p for _, k, p in D['ground'] if k == 'beach']).intersection(WORLD)
    if beach.is_empty or sea is None: return
    rng = np.random.default_rng(3); prng = random.Random(9)
    minx, miny, maxx, maxy = beach.bounds; sp = 3.0
    gx, gy = np.meshgrid(np.arange(minx, maxx, sp), np.arange(miny, maxy, sp))
    xs = gx.ravel() + rng.uniform(-1.4, 1.4, gx.size); ys = gy.ravel() + rng.uniform(-1.4, 1.4, gy.size)
    inb = shapely.contains_xy(beach, xs, ys); xs, ys = xs[inb], ys[inb]
    pts = shapely.points(xs, ys)
    d_sea = shapely.distance(pts, sea)
    near = [r['poly'] for r in D['roads'] if r['poly'].distance(beach) < 300]
    d_road = shapely.distance(pts, unary_union(near)) if near else np.full(len(xs), 999.0)
    r = rng.random(len(xs))
    people = (r < np.where(d_sea < 35, 0.10, np.where(d_road < 120, 0.05, 0.02)))
    groups = {}
    for x, y in zip(xs[people], ys[people]):
        for _ in range(prng.choice((1, 1, 2, 3, 4, 5))):
            px, py = x + prng.uniform(-1.6, 1.6), y + prng.uniform(-1.6, 1.6)
            groups.setdefault((int(px // 12), int(py // 12)), []).append((px, py, prng.randrange(100)))
    for g in groups.values():
        g.sort(key=lambda p: p[0] + p[1])
        x, y = g[0][0], g[0][1]
        add(objs, 'people', g, x + 6, y + 6, (x - 14, y - 14, x + 14, y + 14, 2))
    TARPS = [C(c) for c in ('#d8402f', '#2f78c4', '#e8b62f', '#3c9a4c', '#e46aa0', '#f08c00')]
    umb = (d_road > 70) & (d_road < 190) & (d_sea > 40) & (r > 0.975)
    for r_ in D['roads']:                                           # stall rows + lamps along the beach road
        if r_['cls'] not in ('trunk', 'primary', 'secondary') or r_['line'].distance(beach) > 150: continue
        for side in (1, -1):
            for dist, what in ((r_['w'] / 2 + 8, 'lamp'), (r_['w'] / 2 + 40, 'stall'), (r_['w'] / 2 + 47, 'stall')):
                try: off = r_['line'].offset_curve(side * dist)
                except Exception: continue
                for part in getattr(off, 'geoms', [off]):
                    if part.length < 10 or not beach.contains(part.interpolate(0.5, normalized=True)): continue
                    step = 32 if what == 'lamp' else 3.6
                    run = 0
                    for s_ in np.arange(1, part.length - 1, step):
                        p, q = part.interpolate(s_), part.interpolate(s_ + 1)
                        d = math.hypot(q.x - p.x, q.y - p.y) or 1; u = ((q.x - p.x) / d, (q.y - p.y) / d)
                        if not beach.contains(p): continue
                        if what == 'lamp':
                            add(objs, 'lamp', (p.x, p.y, (-u[1] * side, u[0] * side)), p.x, p.y, (p.x - 3, p.y - 3, p.x + 3, p.y + 3, 10))
                            continue
                        if run <= 0:
                            run = prng.randint(-6, 14)
                        run -= 1
                        if run < 0: continue
                        add(objs, 'boxes', [(orect((p.x, p.y), u, 1.6, 1.3), 0, 2.3, C('#e9e1cf'), prng.choice(TARPS), None)],
                            p.x, p.y, (p.x - 3, p.y - 3, p.x + 3, p.y + 3, 3))
                        shadows.append(('p', orect((p.x + SUN[0] * 1.6, p.y + SUN[1] * 1.6), u, 1.9, 1.5)))
    for x, y in zip(xs[umb], ys[umb]):
        add(objs, 'umbrella', (x, y, prng.choice(TARPS)), x, y, (x - 3, y - 3, x + 3, y + 3, 3))
        shadows.append(('e', x + SUN[0] * 2, y + SUN[1] * 2, 1.3))
    boat = (d_sea > 12) & (d_sea < 50) & (r > 0.993) & (real(xs, ys)[1] < _utm.transform(80.28, 13.047)[1])
    if boat.any():
        lines = shapely.shortest_line(shapely.points(xs[boat], ys[boat]), sea)
        for ln in lines:
            (x, y), (sx, sy) = ln.coords[0], ln.coords[1]
            d = math.hypot(sx - x, sy - y) or 1; u = ((sx - x) / d, (sy - y) / d)
            hull = C(prng.choice(('#2f63b5', '#e9e4d8', '#2f8f6f', '#d9573a')))
            add(objs, 'boxes', [(orect((x, y), u, 3.8, 0.8), 0, 0.9, hull, C('#7a5a3a'), None)], x, y, (x - 5, y - 5, x + 5, y + 5, 1))

def make_temples(D, blds, objs, ground_extra):
    """gopurams + red/white striped compound walls for Hindu temple compounds"""
    comps = [(p, t) for p, t in D['worship'] if t.get('religion') == 'hindu' and 'building' not in t and p.area > 600]
    drop = set()
    for i, (poly, tags, osm_id) in enumerate(blds):
        if tags.get('building') == 'temple' and poly.area > 1500 and not tags.get('historic'):
            comps.append((poly, tags)); drop.add(i)
    done = []
    for j, (poly, tags) in enumerate(sorted(comps, key=lambda c: -c[0].area)):
        if not WORLD.contains(poly.centroid) or any(d.contains(poly.centroid) for d in done): continue
        done.append(poly)
        name = tags.get('name', '') + tags.get('name:en', '')
        ground_extra.append((0, 'religious', poly))
        c, u, hl, hs = rect_axes(poly)
        v = (-u[1], u[0])
        sides = [(u, hl, hs), ((-u[0], -u[1]), hl, hs), (v, hs, hl), ((-v[0], -v[1]), hs, hl)]   # (outward normal, half-depth, half-width)
        sides.sort(key=lambda s: -real(*s[0])[0])                             # easternmost face first
        H = 37 if 'Kapal' in name else 30 if 'Parthasarathy' in name else min(34, max(14, 9 + math.sqrt(poly.area) * 0.28))
        first = sides[0]; opp = next(sd for sd in sides if sd[0][0] * first[0][0] + sd[0][1] * first[0][1] < -0.9)
        for k, (nrm, hd, hw) in enumerate([first, opp][:2 if poly.area > 5000 else 1]):
            gl = min(max(H * 0.3, 6), 13); gs = gl * 0.58
            gc = (c[0] + nrm[0] * (hd - gs - 1), c[1] + nrm[1] * (hd - gs - 1))
            gu = (-nrm[1], nrm[0])
            gH = H if k == 0 else H * 0.75
            g = dict(c=gc, u=gu, hl=gl, hs=gs, H=gH, seed=j * 7 + k, paint=True)
            ring = orect(gc, gu, gl, gs)
            gp = Polygon(ring).buffer(1.5)
            for bi, (bp, _, _) in enumerate(blds):
                if bp.centroid.within(gp): drop.add(bi)
            add(objs, 'gopuram', g, gc[0], gc[1], bb_of(ring, gH + 3))
            shadows_hull = Polygon(ring + [(e + SUN[0] * gH, n + SUN[1] * gH) for e, n in ring]).convex_hull
            ground_extra.append(('shadow', shadows_hull))
        if 'building' in tags and tags.get('building') != 'temple': continue
        # vimana over the sanctum, unless the compound's centre is its tank
        vr = orect(c, u, 5, 5)
        if not any(wp.intersects(Polygon(vr)) for wp, _ in D['water']):
            add(objs, 'gopuram', dict(c=c, u=u, hl=5, hs=5, H=12, seed=j * 7 + 5, paint=False), c[0], c[1], bb_of(vr, 15))
        # striped compound wall
        ring = ccw(list(poly.exterior.coords))
        for (e1, n1), (e2, n2) in zip(ring, ring[1:]):
            L = math.hypot(e2 - e1, n2 - n1)
            if L < 0.5: continue
            ue, un = (e2 - e1) / L, (n2 - n1) / L
            nseg = max(1, int(L / 1.4))
            for s0 in range(0, nseg, 5):
                boxes = []
                for s in range(s0, min(nseg, s0 + 5)):
                    a, b2 = s * L / nseg, (s + 1) * L / nseg
                    mid = (e1 + ue * (a + b2) / 2, n1 + un * (a + b2) / 2)
                    boxes.append((orect(mid, (ue, un), (b2 - a) / 2, 0.25), 0, 2.4, C('#c8452d') if s % 2 else C('#f3eee2'), C('#e9e2d2'), None))
                m = boxes[len(boxes) // 2][0][0]
                add(objs, 'boxes', boxes, m[0], m[1], bb_of([p for bx in boxes for p in bx[0]], 3))
    return drop

# ---------------------------------------------------------------- per-chunk render
G = {}

TEXTURES = [(GROUND, [(shade(GROUND, 0.965), 0.05), (shade(GROUND, 1.03), 0.02)]),
            (LAND['park'], [(C('#88b968'), 0.12), (C('#b3d793'), 0.04)]),
            (LAND['pitch'], [(C('#83bf61'), 0.10), (C('#a2d885'), 0.04)]),
            (LAND['wood'], [(C('#6b9e52'), 0.15)]), (LAND['cemetery'], [(C('#97ae78'), 0.1)]),
            (LAND['beach'], [(C('#e2cf98'), 0.07), (C('#f8eecb'), 0.03)]),
            (LAND['residential'], [(shade(LAND['residential'], 0.965), 0.05)]), (LAND['campus'], [(shade(LAND['campus'], 0.965), 0.05)]),
            (WET_SAND, [(C('#cdb67c'), 0.08), (C('#e3d29f'), 0.04)]),
            (ASPHALT, [(C('#625f68'), 0.05), (C('#4d4b52'), 0.04)]), (ASPHALT_MINOR, [(C('#77757c'), 0.05), (C('#646269'), 0.04)]),
            (SIDEWALK, [(C('#c2b8a4'), 0.06)]), (BALLAST, [(C('#7d756a'), 0.25), (C('#a49c90'), 0.12)])]
WAVES = [(SEA[0], C('#76b9d6'), 0.0035, 6), (SEA[1], C('#86c4dc'), 0.004, 5), (SEA[2], C('#a9dde8'), 0.006, 4),
         (WATER, C('#88c4db'), 0.003, 3)]

def pack(c): return (c[0] << 16) | (c[1] << 8) | c[2]

def texture(img, key):
    arr = np.array(img); flat = arr.reshape(-1, 3)
    packed = (flat[:, 0].astype(np.uint32) << 16) | (flat[:, 1].astype(np.uint32) << 8) | flat[:, 2]
    rng = np.random.default_rng(key[0] * 1000 + key[1])
    r = rng.random(packed.shape[0], dtype=np.float32)
    for col, specks in TEXTURES:
        m = packed == pack(col)
        acc = 0.0
        for sc, p in specks:
            flat[m & (r >= acc) & (r < acc + p)] = sc; acc += p
    W = img.size[0]
    for col, wc, p, ln in WAVES:
        m = packed == pack(col)
        seeds = np.flatnonzero(m & (r > 1 - p))
        for k in range(ln):
            j = seeds + k
            j = j[(j < len(packed)) & (j % W >= k)]
            j = j[packed[j] == pack(col)]
            flat[j] = wc
    return Image.fromarray(arr)

def dashed(dr, coords, dash, gap, col, width, ox, oy, z=0.0):
    line = LineString(coords); L = line.length; s = 0.0
    while s < L:
        a, b = line.interpolate(s), line.interpolate(min(L, s + dash))
        dr.line(P([iso(a.x, a.y, z), iso(b.x, b.y, z)], ox, oy), fill=col, width=width)
        s += dash + gap

def poly_fill(dr, geom, col, ox, oy):
    for g in getattr(geom, 'geoms', [geom]):
        if g.geom_type != 'Polygon' or g.is_empty: continue
        ext = P([iso(x, y) for x, y in g.exterior.coords], ox, oy)
        if not g.interiors: dr.polygon(ext, fill=col); continue
        # holes keep whatever is underneath (deeper sea inside a shallow band, a lawn inside a plaza), never plain ground
        W, H = dr._image.size; xs, ys = zip(*ext)
        x0, y0, x1, y1 = max(0, int(min(xs))), max(0, int(min(ys))), min(W, int(max(xs)) + 2), min(H, int(max(ys)) + 2)
        if x1 <= x0 or y1 <= y0: continue
        m = Image.new('L', (x1 - x0, y1 - y0), 0); md = ImageDraw.Draw(m)
        md.polygon([(x - x0, y - y0) for x, y in ext], fill=255)
        for ring in g.interiors:
            md.polygon([(x - x0, y - y0) for x, y in P([iso(a, b) for a, b in ring.coords], ox, oy)], fill=0)
        dr._image.paste(col, (x0, y0, x1, y1), m)

def render_chunk(key):
    cx, cy = key
    ox, oy = G['origin'][0] + cx * CHUNK, G['origin'][1] + cy * CHUNK
    img = Image.new('RGB', (CHUNK, CHUNK), OFFMAP)
    dr = ImageDraw.Draw(img)
    poly_fill(dr, WORLD, GROUND, ox, oy)
    for col, geom in G['flat'].get(key, []): poly_fill(dr, geom, col, ox, oy)
    for kind, data in G['lines'].get(key, []):
        if kind == 'path': dr.line(P([iso(x, y) for x, y in data], ox, oy), fill=PATH, width=max(1, int(1.6 * S)))
    for col, geom in G['roadpolys'].get(key, []): poly_fill(dr, geom, col, ox, oy)
    img = texture(img, key); dr = ImageDraw.Draw(img)
    w1 = max(1, int(S / 4))
    for kind, data in G['lines'].get(key, []):
        if kind == 'centre': dashed(dr, data, 3, 4, MARK, w1, ox, oy)
        elif kind == 'median': dr.line(P([iso(x, y) for x, y in data], ox, oy), fill=MEDIAN, width=max(1, int(1.2 * S)))
        elif kind == 'surf': dashed(dr, data, 9, 5, C('#e6f4f6'), w1, ox, oy)
        elif kind == 'rail':
            line = LineString(data)
            for s in np.arange(0, line.length, 0.7):
                p, q = line.interpolate(s), line.interpolate(min(line.length, s + 0.5))
                d = math.hypot(q.x - p.x, q.y - p.y) or 1; ve, vn = -(q.y - p.y) / d, (q.x - p.x) / d
                dr.line(P([iso(p.x - ve * 1.25, p.y - vn * 1.25), iso(p.x + ve * 1.25, p.y + vn * 1.25)], ox, oy), fill=SLEEPER, width=1)
            for side in (-0.72, 0.72):
                try: off = line.offset_curve(side)
                except Exception: continue
                for part in getattr(off, 'geoms', [off]):
                    dr.line(P([iso(x, y) for x, y in part.coords], ox, oy), fill=STEEL, width=1)
    # cast shadows (multiply)
    mask = Image.new('L', img.size, 0); md = ImageDraw.Draw(mask)
    for s in G['shadows'].get(key, []):
        if s[0] == 'p': md.polygon(P([iso(x, y) for x, y in s[1]], ox, oy), fill=255)
        else:
            x, y = iso(s[1], s[2]); r = s[3]
            md.ellipse([x - r * S * 1.41 - ox, y - r * S * 0.71 - oy, x + r * S * 1.41 - ox, y + r * S * 0.71 - oy], fill=255)
    m = np.array(mask) > 0
    if m.any():
        arr = np.array(img); arr[m] = (arr[m] * SHADOW_MUL).astype(np.uint8); img = Image.fromarray(arr)
    dr = ImageDraw.Draw(img)
    for i in G['obj_by_chunk'].get(key, []):
        draw_object(dr, G['objs'][i][1:3], ox, oy)
    os.makedirs(f'{A.out}/chunks', exist_ok=True)
    img.save(f'{A.out}/chunks/{cx}_{cy}.png', compress_level=1)
    return key

# ---------------------------------------------------------------- main
def screen_bb(minx, miny, maxx, maxy, hmax=0.0):
    return ((minx - maxy) * S, (minx + miny) * 0.5 * S - hmax * HS, (maxx - miny) * S, (maxx + maxy) * 0.5 * S)

def index(store, key_bb, item):
    x0, y0, x1, y1 = key_bb; ox, oy = G['origin']
    for cx in range(max(0, int((x0 - ox - 4) // CHUNK)), min(G['ncx'] - 1, int((x1 - ox + 4) // CHUNK)) + 1):
        for cy in range(max(0, int((y0 - oy - 4) // CHUNK)), min(G['ncy'] - 1, int((y1 - oy + 4) // CHUNK)) + 1):
            store.setdefault((cx, cy), []).append(item)

def main():
    import time; t0 = time.time()
    def log(msg): print(f'[{time.time() - t0:6.1f}s] {msg}', flush=True)
    D = load(); log(f"loaded {len(D['buildings'])} buildings, {len(D['roads'])} roads, {len(D['ground'])} areas, {len(D['trees'])} mapped trees")
    sea = sea_polygon(D['coast'])
    if A.flyovers: raise_roads(D['roads'], [p for p, _ in D['water']] + [sea] * (sea is not None))
    metro = raise_metro(D['metro'], D['stops'], D['roads']) if A.metro else []
    halls = [s for w in metro for s in w['stops']]             # a station is drawn at each of these
    objs, shadows, ground_extra = [], [], []
    drop = make_temples(D, D['buildings'], objs, ground_extra)
    for i, (poly, tags, osm_id) in enumerate(D['buildings']):
        if i in drop: continue
        block = bool(halls) and station_block(poly, tags, halls)
        if block: tags = {**tags, 'height': str(RAIL - 2.8)}                    # the station's mapped building: the concourse, up to the platforms
        if tags.get('building') == 'temple' and tags.get('historic'):          # Shore Temple, rathas: unpainted granite vimanas
            for g in stone_vimanas(poly, osm_id):
                ring = orect(g['c'], g['u'], g['hl'], g['hs'])
                add(objs, 'gopuram', g, g['c'][0], g['c'][1], bb_of(ring, g['H'] + 3))
                shadows.append(('p', list(Polygon(ring + [(e + SUN[0] * g['H'] * 0.8, n + SUN[1] * g['H'] * 0.8) for e, n in ring]).convex_hull.exterior.coords)))
            continue
        if tags.get('natural') == 'stone' or tags.get('building') == 'stone':    # Krishna's Butterball
            c = poly.centroid; r = max(2.5, math.sqrt(poly.area / math.pi)); h = 1.9 * r
            add(objs, 'tree', (c.x, c.y, h, r, 'boulder', 3), c.x, c.y, (c.x - r - 3, c.y - r - 3, c.x + r + 3, c.y + r + 3, h + 2))
            shadows.append(('e', c.x + SUN[0] * h * 0.6, c.y + SUN[1] * h * 0.6, r))
            continue
        b = prep_building(poly, tags, osm_id)
        if block: b.update(kind='flat', ring=ccw(list(poly.exterior.coords)), h=RAIL - 2.8, wall=CONCRETE, roof=shade(CONCRETE, 0.93), items=[])
        top = b['h'] + (b.get('pitch', 0) or 0) + 4.5
        c = poly.centroid
        add(objs, 'bld', b, c.x, c.y, bb_of(b['ring'], top))
        parts = [(b['ring'], top)]
        if b['kind'] == 'lighthouse':
            parts = [(b['ring'], 11), (ngon((c.x, c.y), 4.4, 3, math.pi / 6), b['h'])]
        for ring, ht in parts:
            shadows.append(('p', list(Polygon(ring + [(e + SUN[0] * ht * 0.85, n + SUN[1] * ht * 0.85) for e, n in ring]).convex_hull.exterior.coords)))
    log(f'{len(objs)} buildings + temples prepared')
    make_trees(D, D['buildings'], sea, objs, shadows); log(f'trees done, {len(objs)} objects')
    if A.metro: D['rails'] += [w['line'] for w in D['metro'] if not (w['up'] or w['tun'])]      # metro track on the ground, depot yards too. Added after
                                                                                                # the trees: one tree fewer would re-roll every tree after it
    make_vehicles(D['roads'], objs); log(f'vehicles done, {len(objs)} objects')
    if A.flyovers: make_decks(D['roads'], objs, shadows); log(f'flyovers done, {len(objs)} objects')
    if A.metro: make_metro(metro, D, objs, shadows); log(f'metro done, {len(objs)} objects')
    make_beach(D, sea, objs, shadows); log(f'beach done, {len(objs)} objects')
    for g in ground_extra:
        if g[0] == 'shadow': shadows.append(('p', list(g[1].exterior.coords)))
    objs.sort(key=lambda o: o[0])

    hmax = max(o[3][4] for o in objs)
    xs, ys = zip(*[iso(e, n) for e, n in shapely.get_coordinates(WORLD)])
    ox, oy = math.floor(min(xs)) - 64, math.floor(min(ys) - hmax * HS) - 64
    if A.align:                                       # whole AI-tile steps (768 px) from the old origin, so old tiles reuse
        assert json.load(open(A.align)).get('view') == 'sw', 'can only align to a render from the same viewpoint'
        o0 = json.load(open(A.align))['origin']
        ox, oy = o0[0] - math.ceil((o0[0] - ox) / 768) * 768, o0[1] - math.ceil((o0[1] - oy) / 768) * 768
    Wpx, Hpx = math.ceil(max(xs)) + 64 - ox, math.ceil(max(ys)) + 64 - oy
    G.update(origin=(ox, oy), ncx=math.ceil(Wpx / CHUNK), ncy=math.ceil(Hpx / CHUNK))
    log(f"canvas {Wpx}x{Hpx}px, {G['ncx']}x{G['ncy']} chunks")

    # flat layers, in paint order
    flat = []
    for o, k, p in sorted(D['ground'] + [g for g in ground_extra if g[0] != 'shadow'], key=lambda g: (g[0], -g[2].area)):
        if LAND_ORDER[k] < 3: flat.append((LAND[k], p.intersection(WORLD)))
    if sea is not None:
        land = WORLD.difference(sea)
        flat.append((SEA[0], sea))
        for d, col in ((90, SEA[1]), (35, SEA[2]), (7, SEA[3]), (2.2, FOAM)):
            flat.append((col, sea.intersection(land.buffer(d))))
        beach_u = unary_union([p for _, k, p in D['ground'] if k == 'beach'])
        flat.append((WET_SAND, land.intersection(sea.buffer(11)).intersection(beach_u)))
    for p, t in D['water']:
        p = p.intersection(WORLD)
        if p.is_empty: continue
        if p.area < 30000 and t.get('water') not in ('river', 'canal') and t.get('waterway') != 'riverbank':
            for d, col in ((3.2, STONE), (2.2, shade(STONE, 0.88)), (1.2, STONE)):    # stepped tank edges
                flat.append((col, p.buffer(d, join_style=2)))
            flat.append((WATER, p))
        else:
            flat.append((WATER_EDGE, p)); flat.append((WATER, p.buffer(-1.6)))
    for _, k, p in D['ground']:
        if LAND_ORDER[k] == 3: flat.append((LAND[k], p.intersection(WORLD)))
    for l in D['rails']: flat.append((BALLAST, l.buffer(2.0, join_style=2).intersection(WORLD)))
    G['flat'] = {}
    for col, geom in flat:
        if geom.is_empty: continue
        index(G['flat'], screen_bb(*geom.bounds), (col, geom))
    road_items = []
    for r in sorted(D['roads'], key=lambda r: r['w']):
        if r['cls'] in MAJOR and not r['z']: road_items.append((SIDEWALK, r['line'].buffer(r['w'] / 2 + 1.6, join_style=2)))
    for r in sorted(D['roads'], key=lambda r: r['w']):
        if not r['z']: road_items.append((ASPHALT if r['w'] >= 8 else ASPHALT_MINOR, r['poly']))     # raised roads are drawn as decks
    G['roadpolys'] = {}
    for col, geom in road_items:
        geom = geom.intersection(WORLD)
        if not geom.is_empty: index(G['roadpolys'], screen_bb(*geom.bounds), (col, geom))
    G['lines'] = {}
    def add_line(kind, geom):
        geom = geom.intersection(WORLD)
        for part in getattr(geom, 'geoms', [geom]):
            if part.geom_type == 'LineString' and part.length > 1:
                index(G['lines'], screen_bb(*part.bounds), (kind, list(part.coords)))
    for l in D['paths']: add_line('path', l)
    for r in D['roads']:
        if r['z']: continue
        if r['w'] >= 8 and not r['oneway']:
            add_line('median' if r['w'] >= 14 else 'centre', r['line'])
        elif r['w'] >= 8: add_line('centre', r['line'])
    for l in D['rails']: add_line('rail', l)
    for l in D['runway_lines']: add_line('centre', l)       # white runway centre-line dashes
    if sea is not None:
        land = WORLD.difference(sea)
        for d in (16, 45):
            add_line('surf', land.buffer(d).boundary.intersection(sea))       # land can be several pieces
    G['shadows'] = {}
    for s in shadows:
        if s[0] == 'p':
            es, ns = [p[0] for p in s[1]], [p[1] for p in s[1]]
            index(G['shadows'], screen_bb(min(es), min(ns), max(es), max(ns)), s)
        else:
            index(G['shadows'], screen_bb(s[1] - s[3], s[2] - s[3], s[1] + s[3], s[2] + s[3]), s)
    G['objs'] = objs; G['obj_by_chunk'] = {}
    for i, o in enumerate(objs):
        index(G['obj_by_chunk'], screen_bb(*o[3]), i)
    log('indexed')

    places = [('Marina Beach', 80.2810, 13.0530), ('Chennai Central', 80.2755, 13.0827), ('Fort St. George', 80.2870, 13.0800),
              ('Kapaleeshwarar Temple', 80.2697, 13.0338), ('Parthasarathy Temple', 80.2768, 13.0540), ('Egmore', 80.2612, 13.0784),
              ('Lighthouse', 80.2793, 13.0397), ('Ripon Building', 80.2717, 13.0820), ('Chepauk', 80.2793, 13.0628),
              ('T. Nagar', 80.2340, 13.0418), ('Mylapore', 80.2680, 13.0360), ('Triplicane', 80.2760, 13.0580),
              ("Elliot's Beach", 80.2721, 13.0000), ('Ashtalakshmi Temple', 80.2703, 12.9926), ('Guindy National Park', 80.2267, 12.9990),
              ('Anna Nagar Tower', 80.2139, 13.0865), ('Koyambedu (CMBT)', 80.2058, 13.0683), ('Tidel Park', 80.2497, 12.9895),
              ('Velachery', 80.2209, 12.9773), ('Kasimedu Harbour', 80.2975, 13.1265), ('Royapuram', 80.2940, 13.1146),
              ('Tiruvottiyur', 80.3012, 13.1576), ('Ennore Port', 80.3320, 13.2665), ('Sholinganallur', 80.2307, 12.8981),
              ("Cholamandal Artists' Village", 80.2521, 12.9223), ('Siruseri IT Park', 80.2179, 12.8298), ('Kovalam Beach', 80.2540, 12.7905),
              ('Tiger Cave', 80.2093, 12.6570), ('Shore Temple', 80.1993, 12.6165), ('Five Rathas', 80.1897, 12.6090),
              ("Krishna's Butterball", 80.1924, 12.6191), ('Mahabalipuram Lighthouse', 80.1918, 12.6154)]
    pl = []
    for name, lon, lat in places:
        e, n = tr.transform(lon, lat); x, y = iso(e, n)
        if WORLD.contains(Point(e, n)): pl.append(dict(name=name, x=round(x - ox), y=round(y - oy)))
    os.makedirs(A.out, exist_ok=True)
    json.dump(dict(width=Wpx, height=Hpx, chunk=CHUNK, ncx=G['ncx'], ncy=G['ncy'], scale=S, origin=[ox, oy], view='sw', bbox=BBOX, places=pl),
              open(f'{A.out}/meta.json', 'w'))
    keys = [(cx, cy) for cx in range(G['ncx']) for cy in range(G['ncy'])]
    if A.region:
        foot = shapely.transform(WORLD, lambda c: np.column_stack([(c[:, 0] - c[:, 1]) * S, (c[:, 0] + c[:, 1]) * 0.5 * S]))
        foot = foot.buffer(hmax * HS + 64); shapely.prepare(foot)
        keys = [(cx, cy) for cx, cy in keys if foot.intersects(box(ox + cx * CHUNK, oy + cy * CHUNK, ox + (cx + 1) * CHUNK, oy + (cy + 1) * CHUNK))]
        log(f'{len(keys)} of {G["ncx"] * G["ncy"]} chunks touch the outline')
    keys.sort(key=lambda k: -len(G['obj_by_chunk'].get(k, [])))                 # heaviest first
    with multiprocessing.get_context('fork').Pool(A.procs) as pool:
        for n, _ in enumerate(pool.imap_unordered(render_chunk, keys), 1):
            if n % 10 == 0 or n == len(keys): log(f'chunks {n}/{len(keys)}')
    log('done')

if __name__ == '__main__':
    main()
