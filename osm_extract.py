"""Turn a local OSM .pbf into the Overpass-style JSON (out geom) that render.py loads, without hitting Overpass.

usage: uv run python osm_extract.py data/osm/chennai_x.osm.pbf data_x
Writes OUT/buildings.json and OUT/landuse.json (land, water, roads, rail, trees, places, worship, coastline).
"""
import json, os, subprocess, sys, tempfile

PBF, OUT = sys.argv[1], sys.argv[2]
FILTERS = {
    'buildings': ['wr/building'],
    'landuse': ['n/natural=tree', 'n/place=suburb,neighbourhood,quarter', 'w/natural', 'r/natural=water',
                'wr/waterway=riverbank', 'wr/water', 'wr/landuse', 'wr/leisure', 'wr/amenity', 'w/railway',
                'w/highway', 'w/barrier=wall', 'wr/man_made', 'wr/aeroway'],
}

def geom(coords): return [{'lat': y, 'lon': x} for x, y in coords]

def features(pbf, types):
    out = subprocess.run(['osmium', 'export', pbf, '-f', 'geojsonseq', '-a', 'type,id', f'--geometry-types={types}'],
                         capture_output=True, text=True, check=True).stdout
    for line in out.splitlines():
        if line.strip(): yield json.loads(line.lstrip('\x1e'))

def elements(pbf):
    for f in features(pbf, 'point,linestring'):              # nodes and ways (closed ways stay closed lines, like Overpass)
        p = f['properties']; t, i = p.pop('@type'), p.pop('@id'); g = f['geometry']
        if g['type'] == 'Point': yield {'type': 'node', 'id': i, 'lat': g['coordinates'][1], 'lon': g['coordinates'][0], 'tags': p}
        elif t == 'way': yield {'type': 'way', 'id': i, 'tags': p, 'geometry': geom(g['coordinates'])}
    for f in features(pbf, 'polygon'):                        # multipolygon relations as outer/inner member rings
        p = f['properties']; t, i = p.pop('@type'), p.pop('@id')
        if t != 'relation': continue
        members = [{'type': 'way', 'role': 'outer' if k == 0 else 'inner', 'geometry': geom(ring)}
                   for poly in f['geometry']['coordinates'] for k, ring in enumerate(poly)]
        yield {'type': 'relation', 'id': i, 'tags': p, 'members': members}

os.makedirs(OUT, exist_ok=True)
for name, expr in FILTERS.items():
    with tempfile.NamedTemporaryFile(suffix='.osm.pbf') as tmp:
        subprocess.run(['osmium', 'tags-filter', PBF, *expr, '-o', tmp.name, '--overwrite'], check=True, capture_output=True)
        els = list(elements(tmp.name))
    json.dump({'elements': els}, open(f'{OUT}/{name}.json', 'w'))
    print(name, len(els), 'elements')
