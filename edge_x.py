"""Finish the map's edge (Istanbul-style cut-out): the city stays bright, the ring of real land and sea rendered around it
is desaturated, dimmed and faded into the charcoal page, so Chennai ends in a soft fade instead of a hard outline.

usage: uv run python edge_x.py SRC DST DATA CORE_REGION [BG]
  SRC          a render made with --region set to CORE_REGION plus a ring (data_x6/region_wide.geojson); left untouched
  DST          gets the finished chunks (all-city chunks hard-linked) and a copy of meta.json, ready for tile.py
  DATA         for the OSM coastline (landuse.json)
  CORE_REGION  the bright city (data_x/region.geojson); its sea side is redrawn ~800 m out along the coast, not the outline's jagged band
"""
import json, multiprocessing, os, shutil, sys
import numpy as np
import shapely
from PIL import Image
from shapely.geometry import shape
from proj import UTM, px_to_en

SRC, DST, DATA, CORE = sys.argv[1:5]
BG = np.array([int((sys.argv[5] if len(sys.argv) > 5 else '201e1c')[i:i + 2], 16) for i in (0, 2, 4)], np.float32)
DIM, DESAT = 0.42, 0.55       # the ring: brightness kept, share of colour removed
META = json.load(open(f'{SRC}/meta.json')); C = META['chunk']
L = round(16 * META['scale'])  # mask cell: 16 m (64 px procedural, 128 px AI)
M = META['scale'] / L          # cells per metre

def blur(a, sigma):
    """three box passes per axis, close to a Gaussian"""
    r = max(1, int(round((np.sqrt(4 * sigma * sigma + 1) - 1) / 2)))
    for ax in (0, 1):
        for _ in range(3):
            p = np.pad(np.moveaxis(a, ax, -1), [(0, 0), (r + 1, r)], mode='edge')
            c = np.cumsum(p, axis=-1, dtype=np.float64)
            a = np.moveaxis(((c[:, 2 * r + 1:] - c[:, :-2 * r - 1]) / (2 * r + 1)).astype(np.float32), -1, ax)
    return a

def masks():
    gw, gh = META['ncx'] * C // L, META['ncy'] * C // L               # the whole chunk grid, which overhangs the canvas
    J, I = np.mgrid[0:gh, 0:gw]
    E, N = px_to_en(META, (I + 0.5) * L, (J + 0.5) * L)
    core = shapely.transform(shape(json.load(open(CORE))['geometry']), lambda c: np.column_stack(UTM.transform(c[:, 0], c[:, 1])))
    shapely.prepare(core)
    inside = shapely.contains_xy(core, E, N)
    # open sea: east of the easternmost coastline point at each northing (the Bay of Bengal is always east here)
    pts = [UTM.transform(q['lon'], q['lat']) for el in json.load(open(f'{DATA}/landuse.json'))['elements']
           if el['type'] == 'way' and el.get('tags', {}).get('natural') == 'coastline' for q in el.get('geometry', [])
           if 79.9 < q['lon'] < 80.6 and 12.3 < q['lat'] < 13.6]
    ce, cn = np.array(pts).T; n0, n1, R = N.min(), N.max(), 4000
    row = ((cn - n0) / (n1 - n0) * R).astype(int); ok = (row >= 0) & (row < R)
    best = np.full(R, -1e12); np.maximum.at(best, row[ok], ce[ok]); have = best > -1e12
    edge = np.interp(np.arange(R), np.flatnonzero(have), best[have])
    sea = E > edge[np.clip(((N - n0) / (n1 - n0) * R).astype(int), 0, R - 1)]
    land = (inside & ~sea).astype(np.float32)
    city = np.maximum(land, (sea & (blur(land, 800 * M / 2) > 0.02)).astype(np.float32))   # plus the sea ~800 m out
    bright = np.clip(blur(city, 100 * M / 2), 0, 1)                                       # a ~100 m feather
    ring = np.clip(blur(city, 1450 * M) / 0.5, 0, 1) ** 0.7                                # gone ~3.6 km out
    print(f'masks {gw}x{gh}: city {city.mean():.1%} of the canvas', flush=True)
    return Image.fromarray(bright.astype(np.float32)), Image.fromarray(ring.astype(np.float32))

BRIGHT = RING = None

def finish(key):
    cx, cy = key; p, q = f'{SRC}/chunks/{cx}_{cy}.png', f'{DST}/chunks/{cx}_{cy}.png'
    box = (cx * C / L, cy * C / L, (cx + 1) * C / L, (cy + 1) * C / L)
    b = np.asarray(BRIGHT.resize((C, C), Image.BILINEAR, box=box))
    if os.path.exists(q): os.remove(q)
    if b.min() > 0.999: os.link(p, q); return 0                                           # all city: untouched
    v = np.asarray(RING.resize((C, C), Image.BILINEAR, box=box))
    a = np.asarray(Image.open(p).convert('RGB'), np.float32)
    grey = a @ np.array([0.299, 0.587, 0.114], np.float32)
    ctx = BG + ((a * (1 - DESAT) + grey[..., None] * DESAT) - BG) * (DIM * v)[..., None]
    out = a * b[..., None] + ctx * (1 - b)[..., None]
    Image.fromarray(np.clip(out + 0.5, 0, 255).astype(np.uint8)).save(q)
    return 1

if __name__ == '__main__':
    BRIGHT, RING = masks()
    os.makedirs(f'{DST}/chunks', exist_ok=True); shutil.copy(f'{SRC}/meta.json', f'{DST}/meta.json')
    keys = [tuple(map(int, f[:-4].split('_'))) for f in os.listdir(f'{SRC}/chunks') if f.endswith('.png')]
    with multiprocessing.get_context('fork').Pool(8) as pool:      # ~1 GB each
        done = sum(pool.imap_unordered(finish, keys, chunksize=4))
    print(f'{done} of {len(keys)} chunks faded, the rest are all city', flush=True)
