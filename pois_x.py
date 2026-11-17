"""Named places from the local OSM file, phrased as short drawing hints for the AI tiles.

usage: uv run python pois_x.py data/osm/chennai_x.osm.pbf data_x      writes data_x/pois.json [{name, what, lon, lat, rank}]
"""
import json, subprocess, sys, tempfile
from shapely.geometry import shape

PBF, OUT = sys.argv[1], sys.argv[2]
FILTER = ['nwr/amenity=place_of_worship,hospital,college,university,school,marketplace,bus_station,cinema', 'nwr/railway=station,halt',
          'nwr/shop=mall', 'nwr/leisure=stadium,park', 'nwr/historic', 'nwr/man_made=water_tower', 'wr/aeroway=aerodrome']
RELIGION = {'hindu': 'a Hindu temple', 'christian': 'a church', 'muslim': 'a mosque with minarets', 'jain': 'a Jain temple',
            'buddhist': 'a Buddhist temple', 'sikh': 'a gurdwara with white domes'}

def what(t, area):                       # (phrase, rank): lower rank = more important when a tile has many
    a = t.get('amenity'); r = t.get('religion')
    if a == 'place_of_worship':
        if r == 'hindu': return ('a Hindu temple with a painted gopuram' if area > 600 else 'a small Hindu shrine'), 0
        return RELIGION.get(r, 'a place of worship'), 0
    if t.get('railway') in ('station', 'halt'):
        if t.get('station') == 'subway': return 'an underground metro station entrance', 2
        metro = 'metro' in (t.get('network', '') + t.get('operator', '') + t.get('name', '')).lower()
        return ('an elevated metro station on a concrete viaduct' if metro else 'a railway station with platforms'), 1
    if a == 'bus_station': return ('a bus terminus with parked buses', 1) if area > 2500 or 'termin' in t.get('name', '').lower() else ('a bus stand', 3)
    if t.get('leisure') == 'stadium': return 'a stadium with stands', 1
    if a == 'hospital': return ('a hospital', 2) if area > 1500 else ('a small clinic', 3)
    if a in ('college', 'university'): return 'a college campus', 2
    if t.get('shop') == 'mall': return 'a shopping mall', 2
    if a == 'marketplace': return 'a busy market', 2
    if t.get('historic') in ('monument', 'memorial', 'fort', 'ruins', 'archaeological_site', 'building', 'castle'): return f"a historic {t['historic'].replace('_', ' ')}", 2
    if a == 'cinema': return 'a cinema hall', 3
    if t.get('man_made') == 'water_tower': return 'a water tank on a tower', 3
    if a == 'school': return 'a school with a playground', 3
    if t.get('leisure') == 'park' and area > 5000: return 'a park', 3
    return None

with tempfile.NamedTemporaryFile(suffix='.osm.pbf') as tmp:
    subprocess.run(['osmium', 'tags-filter', PBF, *FILTER, '-o', tmp.name, '--overwrite'], check=True, capture_output=True)
    lines = subprocess.run(['osmium', 'export', tmp.name, '-f', 'geojsonseq', '--geometry-types=point,polygon'],
                           capture_output=True, text=True, check=True).stdout.splitlines()
out = []
for line in lines:
    if not line.strip(): continue
    f = json.loads(line.lstrip('\x1e')); t = f['properties']; name = t.get('name:en') or t.get('name')
    if not name: continue
    g = shape(f['geometry']); c = g.representative_point(); area = g.area * 111_320 * 108_500 if g.geom_type != 'Point' else 0
    w = what(t, area)
    if w and 80.10 < c.x < 80.40 and 12.55 < c.y < 13.32:
        out.append(dict(name=name.strip(), what=w[0], rank=w[1], lon=round(c.x, 6), lat=round(c.y, 6)))
json.dump(out, open(f'{OUT}/pois.json', 'w'))
areas = []                                 # whole-area hints (every tile they touch), e.g. the airport
for line in lines:
    if not line.strip(): continue
    f = json.loads(line.lstrip('\x1e')); t = f['properties']
    if t.get('aeroway') == 'aerodrome' and t.get('name') and f['geometry']['type'] != 'Point':
        areas.append(dict(text=f"{t.get('name:en') or t['name']}: runways and taxiways are long dark asphalt strips with white centre-line and "
                               'edge markings (never roads, cars or buses); aprons are grey concrete with parked passenger jets; glass terminal buildings',
                          geometry=f['geometry']))
json.dump(areas, open(f'{OUT}/area_hints.json', 'w')); print(len(areas), 'area hints:', [a['text'].split(':')[0] for a in areas])
from collections import Counter
print(len(out), 'named places;', Counter(p['what'] for p in out).most_common(8))
