"""Per-building heights from Google Open Buildings 2.5D (2023), calibrated against OSM buildings that carry real heights.

usage: uv run python heights_x.py data_x     writes data_x/heights.json {osm id | 'ov<i>': metres}
Keys match render.py: OSM element ids, and 'ov<i>' for the i-th Overture feature.
"""
import glob, json, os, sys, numpy as np, rasterio
from rasterio.enums import Resampling
from rasterio.features import rasterize
from rasterio.transform import from_origin
from pyproj import Transformer
from shapely.geometry import Polygon

DATA, DEC = sys.argv[1], 4                       # read the 0.5 m rasters at 2 m
tr = Transformer.from_crs('EPSG:4326', 'EPSG:32644', always_xy=True)
def ring(pts): return Polygon(list(zip(*tr.transform(*zip(*pts)))))

keys, polys, tagged = [], [], {}
for e in json.load(open(f'{DATA}/buildings.json'))['elements']:
    rings = [e['geometry']] if e['type'] == 'way' else [m['geometry'] for m in e.get('members', []) if m.get('role') == 'outer']
    for g in rings:
        if len(g) >= 4: keys.append(str(e['id'])); polys.append(ring([(p['lon'], p['lat']) for p in g]))
    t = e.get('tags', {})
    for k, mult in (('height', 1.0), ('building:levels', 3.3)):
        try: tagged[str(e['id'])] = float(''.join(c for c in t[k] if c.isdigit() or c == '.')) * mult + (1.0 if mult > 1 else 0); break
        except (KeyError, ValueError): pass
for i, f in enumerate(json.load(open(f'{DATA}/overture_buildings.geojson'))['features']):
    if (f['properties'].get('sources') or [{}])[0].get('dataset') == 'OpenStreetMap': continue
    g = f['geometry']
    for rs in ([g['coordinates']] if g['type'] == 'Polygon' else g['coordinates']):
        keys.append(f'ov{i}'); polys.append(ring(rs[0]))
cx = np.array([p.centroid.x for p in polys]); cy = np.array([p.centroid.y for p in polys])
print(len(polys), 'footprints,', len(tagged), 'with OSM heights', flush=True)

CACHE = f'{DATA}/heights_raw.npy'
sum_h = np.zeros(len(polys) + 1); sum_w = np.zeros(len(polys) + 1)
for n, path in ([] if os.path.exists(CACHE) else enumerate(sorted(glob.glob('data/heights_google/*.tif')))):
    with rasterio.open(path) as r:
        b = r.bounds; sel = np.nonzero((cx >= b.left) & (cx < b.right) & (cy >= b.bottom) & (cy < b.top))[0]
        if not len(sel): continue
        shape = (r.height // DEC, r.width // DEC)
        hgt = r.read(2, out_shape=shape, resampling=Resampling.average); pres = r.read(3, out_shape=shape, resampling=Resampling.average)
        t = from_origin(b.left, b.top, r.res[0] * DEC, r.res[1] * DEC)
    ids = rasterize(((polys[i], i + 1) for i in sel), out_shape=shape, transform=t, all_touched=True, dtype='int32')
    ok = (ids > 0) & (pres > 0.3) & (hgt > 0)
    w = pres[ok].astype(np.float64)
    sum_h += np.bincount(ids[ok], weights=hgt[ok] * w, minlength=len(polys) + 1)
    sum_w += np.bincount(ids[ok], weights=w, minlength=len(polys) + 1)
    print(f'tile {n + 1}: {len(sel)} footprints', flush=True)

g = np.load(CACHE) if os.path.exists(CACHE) else np.where(sum_w[1:] > 0, sum_h[1:] / np.maximum(sum_w[1:], 1e-9), np.nan)
np.save(CACHE, g)
pairs = np.array([(g[i], tagged[k]) for i, k in enumerate(keys) if k in tagged and not np.isnan(g[i]) and 3 <= tagged[k] <= 150])
edges = np.array([0, 4, 6, 8, 10, 13, 17, 22, 30, 45, 200])          # calibration curve: median true height per Google-height bin
mids, meds = [], []
for lo, hi in zip(edges[:-1], edges[1:]):
    m = (pairs[:, 0] >= lo) & (pairs[:, 0] < hi)
    if m.sum() >= 20: mids.append(np.median(pairs[m, 0])); meds.append(np.median(pairs[m, 1])); print(f'google {lo:>3}-{hi:<3} m: n={m.sum():5d}  median tagged {meds[-1]:5.1f} m')
cal = lambda h: np.interp(h, mids, meds, left=meds[0], right=None) if h <= mids[-1] else meds[-1] * h / mids[-1]
print(f'median abs error on {len(pairs)} OSM buildings: raw {np.median(np.abs(pairs[:, 0] - pairs[:, 1])):.1f} m, '
      f'calibrated {np.median(np.abs(np.array([cal(h) for h in pairs[:, 0]]) - pairs[:, 1])):.1f} m')
out = {}
for i, k in enumerate(keys):
    if not np.isnan(g[i]): out[k] = round(float(np.clip(cal(g[i]), 3.0, 200.0)), 1)
json.dump(out, open(f'{DATA}/heights.json', 'w'))
print(len(out), 'heights written')
