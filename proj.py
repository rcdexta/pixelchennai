"""The isometric projection every script shares: UTM 44N metres (e, n) <-> map px, read from a render's meta.json.

view 'ne' (renders before 2026-11-10): camera in the north-east. With screen y pointing down this mirrors the map.
view 'sw': camera in the south-west, looking north-east. Ennore top left, Mahabalipuram bottom right, the sea along the top right.
Works on scalars and numpy arrays alike."""
from pyproj import Transformer

UTM = Transformer.from_crs('EPSG:4326', 'EPSG:32644', always_xy=True)
GEO = Transformer.from_crs('EPSG:32644', 'EPSG:4326', always_xy=True)

def _k(meta): return -1.0 if meta.get('view') == 'sw' else 1.0

def en_to_px(meta, e, n):
    S, (ox, oy) = meta['scale'], meta['origin']
    return (e - n) * S - ox, _k(meta) * (e + n) * 0.5 * S - oy

def px_to_en(meta, x, y):
    S, (ox, oy) = meta['scale'], meta['origin']
    a, b = (x + ox) / S, _k(meta) * 2 * (y + oy) / S        # a = e - n, b = e + n
    return (a + b) / 2, (b - a) / 2

def ll_to_px(meta, lon, lat): return en_to_px(meta, *UTM.transform(lon, lat))

def px_to_ll(meta, x, y): return GEO.transform(*px_to_en(meta, x, y))

def affine(meta):
    """the same map as six numbers for the browser: x = A0 e + A1 n + A2, y = A3 e + A4 n + A5"""
    S, (ox, oy), k = meta['scale'], meta['origin'], _k(meta)
    return [S, -S, -ox, k * S / 2, k * S / 2, -oy]
