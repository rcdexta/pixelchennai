"""Beaches OSM is missing (Elliot's Beach, ECR...): ESA WorldCover 2021 'bare / sparse' (class 60) within 400 m of the shoreline.

usage: uv run python beach_x.py data_x      writes data_x/extra.json (Overpass-style natural=beach ways, read by render.py)
"""
import json, sys, numpy as np, rasterio
from rasterio.features import shapes
from rasterio.windows import from_bounds
from pyproj import Transformer
from shapely.geometry import LineString, shape
from shapely.ops import unary_union, transform

DATA = sys.argv[1]
URL = '/vsicurl/https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/ESA_WorldCover_10m_2021_v200_N12E078_Map.tif'
fw = Transformer.from_crs('EPSG:4326', 'EPSG:32644', always_xy=True); bw = Transformer.from_crs('EPSG:32644', 'EPSG:4326', always_xy=True)
lon0, lat0, lon1, lat1 = shape(json.load(open(f'{DATA}/region.geojson'))['geometry']).bounds
els = json.load(open(f'{DATA}/landuse.json'))['elements']
near = lambda g: [(p['lon'], p['lat']) for p in g if lon0 - .02 < p['lon'] < lon1 + .02 and lat0 - .02 < p['lat'] < lat1 + .02]
coast = unary_union([LineString(near(e['geometry'])) for e in els
                     if e['type'] == 'way' and e['tags'].get('natural') == 'coastline' and len(near(e['geometry'])) > 1])
zone = transform(fw.transform, coast).buffer(400)                       # metres either side of the shoreline
with rasterio.open(URL) as r:
    win = from_bounds(lon0 - .01, lat0 - .01, lon1 + .01, lat1 + .01, r.transform)
    cls = r.read(1, window=win); t = r.window_transform(win)
polys = [shape(g) for g, v in shapes((cls == 60).astype(np.uint8), mask=cls == 60, transform=t) if v == 1]
beach = transform(fw.transform, unary_union(polys)).intersection(zone).buffer(6).buffer(-6)
parts = [p for p in getattr(beach, 'geoms', [beach]) if p.geom_type == 'Polygon' and p.area > 800]
out = [{'type': 'way', 'id': -(k + 1), 'tags': {'natural': 'beach', 'source': 'ESA WorldCover 2021'},
        'geometry': [{'lon': x, 'lat': y} for x, y in zip(*bw.transform(*p.exterior.simplify(3).xy))]} for k, p in enumerate(parts)]
json.dump({'elements': out}, open(f'{DATA}/extra.json', 'w'))
print(f'{len(out)} beach polygons, {sum(p.area for p in parts) / 1e6:.2f} km2 of sand along the coast')
