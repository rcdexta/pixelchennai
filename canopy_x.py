"""Mosaic Meta/WRI 1 m canopy height (v2) into one UTM 44N grid at 2 m (max) covering the region.

usage: uv run python canopy_x.py data_x      writes data_x/canopy_2m.tif (uint8 metres)
"""
import glob, json, math, sys, numpy as np, rasterio
from rasterio.enums import Resampling
from rasterio.transform import from_origin
from rasterio.warp import reproject
from pyproj import Transformer
from shapely.geometry import shape

DATA, RES = sys.argv[1], 2.0
tr = Transformer.from_crs('EPSG:4326', 'EPSG:32644', always_xy=True)
lon0, lat0, lon1, lat1 = shape(json.load(open(f'{DATA}/region.geojson'))['geometry']).bounds
xs, ys = tr.transform([lon0, lon1, lon0, lon1], [lat0, lat0, lat1, lat1])
x0, y1 = math.floor(min(xs)) - 200, math.ceil(max(ys)) + 200
W, H = int((max(xs) + 200 - x0) / RES), int((y1 - (min(ys) - 200)) / RES)
dst = np.zeros((H, W), np.uint8); t = from_origin(x0, y1, RES, RES)
for p in sorted(glob.glob('data/canopy/chm_*.tif')):
    with rasterio.open(p) as r:
        tmp = np.zeros_like(dst)
        reproject(rasterio.band(r, 1), tmp, dst_transform=t, dst_crs='EPSG:32644', resampling=Resampling.max, dst_nodata=0)
        np.maximum(dst, tmp, out=dst)
with rasterio.open(f'{DATA}/canopy_2m.tif', 'w', driver='GTiff', width=W, height=H, count=1, dtype='uint8', crs='EPSG:32644',
                   transform=t, compress='deflate') as o:
    o.write(dst, 1)
print(W, H, 'px;', f'{(dst >= 4).mean() * 100:.1f}% of cells have canopy >= 4 m')
