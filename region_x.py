"""Build the expansion outline from the real coastline and OMR, report areas, and draw a top-down planning map.

usage: uv run python region_x.py [--map out/plan_x.png]   writes data_x/region.geojson (lon/lat)
"""
import json, sys, numpy as np
from pyproj import Transformer
from shapely.geometry import LineString, Polygon, box, mapping, shape
from shapely.ops import unary_union, transform
from PIL import Image, ImageDraw

fw = Transformer.from_crs('EPSG:4326', 'EPSG:32644', always_xy=True); bw = Transformer.from_crs('EPSG:32644', 'EPSG:4326', always_xy=True)
els = json.load(open('data_x/landuse.json'))['elements']
xy = lambda g: [fw.transform(p['lon'], p['lat']) for p in g]
near = lambda g: [p for p in g if 80.05 < p['lon'] < 80.45 and 12.5 < p['lat'] < 13.4]   # the extract also carries far-off coastline
coast = [xy(near(e['geometry'])) for e in els if e['type'] == 'way' and e['tags'].get('natural') == 'coastline' and len(near(e['geometry'])) > 1]
omr = [xy(e['geometry']) for e in els if e['type'] == 'way' and 'highway' in e['tags']
       and any(k in e['tags'].get('name', '') for k in ('Rajiv Gandhi Salai', 'Old Mahabalipuram'))]
roads = [(xy(e['geometry']), e['tags']['highway']) for e in els if e['type'] == 'way' and e['tags'].get('highway') in ('motorway', 'trunk', 'primary')]
N = lambda lat: fw.transform(80.25, lat)[1]; E = lambda lon, lat: fw.transform(lon, lat)[0]
pts = np.array([p for l in coast for p in LineString(l).segmentize(40).coords]); ompts = np.array([p for l in omr for p in l])
STEP, SEA = 100.0, 1500.0

def coast_e(n):                                     # easternmost shoreline at this northing
    m = np.abs(pts[:, 1] - n) < STEP * 2
    return pts[m, 0].max() if m.any() else None

def coast_w(n):                                     # westernmost shoreline: the inner shore of a harbour, not its breakwater tip
    m = np.abs(pts[:, 1] - n) < STEP * 2
    return pts[m, 0].min() if m.any() else None

def omr_e(n):
    m = np.abs(ompts[:, 1] - n) < 400
    return ompts[m, 0].min() if m.any() else None

def band(lat0, lat1, west):                         # strip from west(n) to the coast + sea margin
    left, right = [], []
    for n in np.arange(N(lat0), N(lat1), STEP):
        c = coast_e(n)
        if c is None: continue
        left.append((west(n, c), n)); right.append((c + SEA, n))
    return Polygon(left + right[::-1]).buffer(150).buffer(-150)

core = transform(fw.transform, box(80.22, 13.02, 80.30, 13.10))
gcc = transform(fw.transform, shape(json.load(open('data_x/gcc.geojson'))['geometry']))      # Greater Chennai Corporation (OSM 1766358)
parts = {
    'Greater Chennai Corporation, plus its sea margin': unary_union([gcc, band(12.85, 13.24, lambda n, c: (coast_w(n) or c) - 50)]),     # covers harbour basins too
    'South: OMR to Siruseri': band(12.82, 12.97, lambda n, c: min(c - 3000, (omr_e(n) or c - 3000) - 2000)),   # SIPCOT IT park sits west of the OMR
    'South: ECR coast to Mahabalipuram': band(12.595, 12.83, lambda n, c: c - 3000),        # overlaps the OMR strip, no crack
    'North: Ennore Port, outside GCC': band(13.20, 13.285, lambda n, c: c - 4000),
}
region = unary_union([core, *parts.values()]).buffer(30).buffer(-30)
region = unary_union([g for g in getattr(region, 'geoms', [region]) if g.area > 1e6])          # drop tiny exclaves
region = unary_union([Polygon(g.exterior) for g in getattr(region, 'geoms', [region])])   # fill enclaves (St. Thomas Mount cantonment)
# land area = area west of the shoreline inside each part
def land_area(poly):
    a = 0.0
    for n in np.arange(poly.bounds[1], poly.bounds[3], STEP):
        c = coast_e(n)
        if c is None: continue
        row = poly.intersection(box(poly.bounds[0] - 1, n, c, n + STEP))
        a += row.area
    return a / 1e6
print(f"{'part':52} {'km² total':>9} {'km² land':>9}")
seen = core
for k, p in [('Current map (already drawn)', core), *parts.items()]:
    if k != 'Current map (already drawn)': p = p.difference(seen); seen = seen.union(p)
    print(f'{k:52} {p.area / 1e6:9.1f} {land_area(p):9.1f}')
print(f"{'Whole region':52} {region.area / 1e6:9.1f} {land_area(region):9.1f}   ({region.geom_type}, {len(getattr(region, 'geoms', [region]))} part)")
json.dump({'type': 'Feature', 'properties': {}, 'geometry': mapping(transform(bw.transform, region))}, open('data_x/region.geojson', 'w'))

if '--map' in sys.argv:                              # top-down planning map, 25 m per pixel
    x0, y0, x1, y1 = region.buffer(3000).bounds; R = 25.0
    W, H = int((x1 - x0) / R), int((y1 - y0) / R)
    P = lambda p: ((p[0] - x0) / R, (y1 - p[1]) / R)
    im = Image.new('RGB', (W, H), (246, 243, 236)); d = ImageDraw.Draw(im, 'RGBA')
    for yy in range(H):                              # sea east of the shoreline
        c = coast_e(y1 - yy * R)
        if c is not None: d.line([((c - x0) / R, yy), (W, yy)], fill=(170, 205, 230))
    for l, hw in roads: d.line([P(p) for p in l], fill=(200, 120, 60) if hw != 'primary' else (215, 170, 120), width=2 if hw != 'primary' else 1)
    cols = [(230, 80, 60, 70), (60, 140, 220, 70), (40, 170, 120, 70), (160, 90, 200, 70)]
    for (k, p), col in zip(parts.items(), cols):
        for g in getattr(p, 'geoms', [p]): d.polygon([P(q) for q in g.exterior.coords], fill=col, outline=col[:3] + (255,))
    d.polygon([P(q) for q in core.exterior.coords], fill=(250, 200, 40, 120), outline=(180, 130, 0, 255))
    for name, lon, lat in [('Ambattur', 80.155, 13.115), ('Porur', 80.157, 13.035), ('Madhavaram', 80.235, 13.15), ('Ennore', 80.31, 13.22), ('Tondiarpet', 80.29, 13.125), ('Anna Nagar', 80.21, 13.085), ('Fort', 80.287, 13.08),
                           ('Marina', 80.283, 13.05), ('Velachery', 80.22, 12.98), ('Besant Nagar', 80.27, 13.0), ('Sholinganallur', 80.227, 12.90),
                           ('Siruseri', 80.22, 12.83), ('Kovalam', 80.25, 12.79), ('Mahabalipuram', 80.195, 12.615)]:
        x, y = P(fw.transform(lon, lat)); d.ellipse([x - 3, y - 3, x + 3, y + 3], fill=(30, 30, 30)); d.text((x + 6, y - 6), name, fill=(20, 20, 20))
    im.save(sys.argv[sys.argv.index('--map') + 1]); print('map', W, H)
