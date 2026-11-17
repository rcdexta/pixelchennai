"""Data for the map viewer (out/x.html): place cards, thumbnails cut from the AI map, a search index, and lat/lng <-> map pixel fits.
uv run python viewer_data.py [x|x6]   ->  out/viewer_MAP.json, out/search_MAP.json, out/places[_MAP]/<slug>.webp, out/minimap_MAP.webp
  x: the map on the site (out_x, out_ai_x); x6: the south-west render (out_x6, and out_ai_x6 once the AI layer exists)
Blurbs are drafts pending the owner's review (REVIEWED below)."""
import json, math, os, re, sys
import numpy as np
import pyproj
from PIL import Image

from proj import affine, en_to_px, ll_to_px, px_to_ll

MAP = sys.argv[1] if len(sys.argv) > 1 else 'x'
_meta, _ai, _proc = {'x': ('out/meta_x.json', 'out_ai_x', 'out_x'), 'x6': ('out_x6e/meta.json', 'out_ai_x6e', 'out_x6e')}[MAP]
META = json.load(open(_meta)); S = META['scale']
AI = _ai if os.path.exists(f'{_ai}/meta.json') else _proc         # pictures come from the AI layer, or the procedural one until it exists
AIM = json.load(open(f'{AI}/meta.json')); F = AIM['width'] / META['width']   # 2 for the AI layer, 1 for procedural
PLACES_DIR = 'places' if MAP == 'x' else f'places_{MAP}'
fwd = pyproj.Transformer.from_crs(4326, 32644, always_xy=True)
REVIEWED = False

def to_px(lon, lat): return ll_to_px(META, lon, lat)

def to_ll(x, y): return px_to_ll(META, x, y)

CATS = {'heritage': ('Temples & heritage', 'கோயில்களும் மரபும்'), 'coast': ('Coast & harbours', 'கடற்கரையும் துறைமுகங்களும்'),
        'landmarks': ('Landmarks', 'அடையாளங்கள்'), 'areas': ('Neighbourhoods', 'பகுதிகள்')}
# name: (Tamil, area, category, blurb)
PLACES = {
 'Ennore Port': ('எண்ணூர் துறைமுகம்', 'Ennore', 'coast', "Opened in 2001 and renamed Kamarajar Port in 2014, it was India's first major port run as a company. Coal, oil and new cars for export move through it, which leaves Chennai Port free for containers."),
 'Tiruvottiyur': ('திருவொற்றியூர்', 'North Chennai', 'areas', "One of the oldest settlements on this coast, known for the Thyagaraja Swamy temple that the Tevaram poets sang of. Today it is a dense seaside neighbourhood on the road to Ennore."),
 'Kasimedu Harbour': ('காசிமேடு மீன்பிடித் துறைமுகம்', 'Kasimedu', 'coast', "Chennai's main fishing harbour. Trawlers unload before dawn, and the auction on the quay is one of the busiest fish markets in the city."),
 'Royapuram': ('ராயபுரம்', 'North Chennai', 'areas', "Royapuram station opened in 1856 and is the oldest railway station building still standing in India. The neighbourhood grew up between the harbour and the fishing coast."),
 'Chennai Central': ('சென்னை சென்ட்ரல்', 'Park Town', 'landmarks', "The red-brick terminus with its clock tower has been the city's gateway since 1873. Officially it is now Puratchi Thalaivar Dr. M.G. Ramachandran Central."),
 'Fort St. George': ('புனித ஜார்ஜ் கோட்டை', 'George Town', 'heritage', "Built by the East India Company from 1640, the first English fortress in India and the seed Madras grew from. It holds the state legislature and St. Mary's Church, the oldest Anglican church east of Suez."),
 'Ripon Building': ('ரிப்பன் மாளிகை', 'Park Town', 'landmarks', "The white neoclassical home of the Greater Chennai Corporation, finished in 1913 and named after Lord Ripon, the viceroy who championed local self-government."),
 'Egmore': ('எழும்பூர்', 'Central Chennai', 'areas', "Home to Egmore station, an Indo-Saracenic building from 1908, and the Government Museum, founded in 1851 and one of the oldest museums in India."),
 'Anna Nagar Tower': ('அண்ணா நகர் கோபுரம்', 'Anna Nagar', 'landmarks', "Built in 1968 for a world trade fair, the tower stands about 41 metres tall in a park now named after the engineer M. Visvesvaraya."),
 'Koyambedu (CMBT)': ('கோயம்பேடு பேருந்து நிலையம்', 'Koyambedu', 'landmarks', "The Chennai Mofussil Bus Terminus opened in 2002 as one of the largest bus stations in Asia, sending buses across Tamil Nadu. The huge Koyambedu wholesale market is next door."),
 'Chepauk': ('சேப்பாக்கம்', 'Triplicane', 'landmarks', "Home of the M. A. Chidambaram Stadium, which hosted its first Test match in 1934, and of the Chepauk Palace, built for the Nawab of Arcot in 1768."),
 'Triplicane': ('திருவல்லிக்கேணி', 'Central Chennai', 'areas', "An old quarter of temple streets and mansions where the poet Subramania Bharati lived. Its heart is the Parthasarathy temple."),
 'Parthasarathy Temple': ('பார்த்தசாரதி கோயில்', 'Triplicane', 'heritage', "An 8th-century Pallava temple where Vishnu is worshipped as Krishna, Arjuna's charioteer. It is one of the 108 Divya Desams sung by the Alvars."),
 'Marina Beach': ('மெரினா கடற்கரை', 'Marina', 'coast', "About 6 km of sand from the fort to Foreshore Estate, one of the longest city beaches in the world. Evenings bring families, kites and sundal stalls."),
 'Lighthouse': ('கலங்கரை விளக்கம்', 'Marina', 'coast', "Opened in 1977, one of the few lighthouses in India inside a city. Its gallery is open to visitors and looks out over the whole Marina."),
 'Kapaleeshwarar Temple': ('கபாலீஸ்வரர் கோயில்', 'Mylapore', 'heritage', "A Shiva temple rebuilt in the 16th century. Its 37-metre painted gopuram, added in 1906, rises over the great temple tank."),
 'Mylapore': ('மயிலாப்பூர்', 'Central Chennai', 'areas', "One of the city's oldest quarters, named for the peacocks of its legends. Kapaleeshwarar temple, San Thome Basilica and the halls of the December music season are all here."),
 'Ashtalakshmi Temple': ('அஷ்டலட்சுமி கோயில்', 'Besant Nagar', 'heritage', "A seaside temple consecrated in 1976, with shrines to the eight forms of Lakshmi set on stepped levels."),
 "Elliot's Beach": ('எலியட்ஸ் கடற்கரை', 'Besant Nagar', 'coast', "Besant Nagar's beach, quieter than the Marina, with the Karl Schmidt memorial on the sand and the Ashtalakshmi temple to the south."),
 'Guindy National Park': ('கிண்டி தேசியப் பூங்கா', 'Guindy', 'landmarks', "About 2.7 km² of dry evergreen forest inside the city, one of the few national parks within a city anywhere. Blackbuck and spotted deer live here."),
 'Tidel Park': ('டைடல் பார்க்', 'Taramani', 'landmarks', "Opened in 2000 as one of the largest IT parks in Asia, it started the IT corridor along Old Mahabalipuram Road."),
 'Velachery': ('வேளச்சேரி', 'South Chennai', 'areas', "Once a village at the edge of the Pallikaranai marsh, now a busy hub around its lake, the MRTS station and the malls."),
 'Sholinganallur': ('சோழிங்கநல்லூர்', 'OMR', 'areas', "A junction on the IT corridor where Old Mahabalipuram Road meets the link road to East Coast Road, lined with tech campuses."),
 "Cholamandal Artists' Village": ('சோழமண்டல ஓவியர் கிராமம்', 'Injambakkam', 'heritage', "Founded in 1966 by artists of the Madras Art Movement led by K. C. S. Paniker, one of the largest artist communes in India, with a gallery open to visitors."),
 'Kovalam Beach': ('கோவளம் கடற்கரை', 'Kovalam', 'coast', "Covelong to the British, a fishing village on East Coast Road where Tamil Nadu's surfing scene began."),
 'Siruseri IT Park': ('சிறுசேரி தகவல் தொழில்நுட்பப் பூங்கா', 'Siruseri', 'landmarks', "SIPCOT's IT park at the southern end of the IT corridor, home to some of the largest tech campuses in the city."),
 'Tiger Cave': ('புலிக்குகை', 'Saluvankuppam', 'heritage', "An 8th-century Pallava rock-cut shrine whose entrance is framed by carved yali heads that look like tigers."),
 'Shore Temple': ('கடற்கரைக் கோயில்', 'Mahabalipuram', 'heritage', "Built around 700 to 728 under the Pallava king Narasimhavarman II, one of the oldest structural stone temples in South India and part of a UNESCO World Heritage Site."),
 'Five Rathas': ('பஞ்ச ரதங்கள்', 'Mahabalipuram', 'heritage', "Five 7th-century temples each carved from a single rock, named after the Pandava brothers and Draupadi."),
 "Krishna's Butterball": ('கிருஷ்ணனின் வெண்ணெய் உருண்டை', 'Mahabalipuram', 'heritage', "A granite boulder about 6 metres high, balanced on a slope for centuries despite legends of kings trying to move it."),
 'Mahabalipuram Lighthouse': ('மாமல்லபுரம் கலங்கரை விளக்கம்', 'Mahabalipuram', 'coast', "The modern lighthouse stands beside the Pallava-era Olakkanneswara temple on the hill, which itself served as a lighthouse until about 1900."),
 'T. Nagar': ('தியாகராய நகர்', 'T. Nagar', 'areas', "Laid out in the 1920s and named after Sir Pitti Theagaraya. Ranganathan Street and Pondy Bazaar make it one of the busiest shopping districts in India."),
}
slug = lambda s: re.sub(r'^-|-$', '', re.sub(r'[^a-z]+', '-', s.lower()))

def crop_ai(cx, cy, w, h):
    """crop the stitched AI map (AI px) across 4096 px chunks"""
    C = AIM['chunk']; out = Image.new('RGB', (w, h), (207, 201, 188)); x0, y0 = cx - w // 2, cy - h // 2
    for kx in range(x0 // C, (x0 + w - 1) // C + 1):
        for ky in range(y0 // C, (y0 + h - 1) // C + 1):
            p = f'{AI}/chunks/{kx}_{ky}.png'
            if not os.path.exists(p): continue
            ax0, ay0, ax1, ay1 = max(x0, kx * C), max(y0, ky * C), min(x0 + w, (kx + 1) * C), min(y0 + h, (ky + 1) * C)
            if ax0 >= ax1 or ay0 >= ay1: continue
            out.paste(Image.open(p).crop((ax0 - kx * C, ay0 - ky * C, ax1 - kx * C, ay1 - ky * C)), (ax0 - x0, ay0 - y0))
    return out

def minimap(H=600, k=3, pad=1500):
    """the locator in the corner: the AI map laid flat on the UTM grid, north up, the sea filled in east of the OSM coastline.
    returns its frame in UTM metres plus the procedural-px affine, so the browser can place the current view on it exactly"""
    from shapely import contains_xy
    from shapely.geometry import shape
    from shapely.ops import transform
    R = transform(fwd.transform, shape(json.load(open('data_x/region.geojson'))['geometry']))
    e0, n0, e1, n1 = R.bounds; e0, n0, e1, n1 = e0 - pad, n0 - pad, e1 + pad, n1 + pad
    w = max(e1 - e0, (n1 - n0) / 2.4); c = (e0 + e1) / 2; e0, e1 = c - w / 2, c + w / 2   # at least 1:2.4, a map rather than a sliver
    W = round(H * (e1 - e0) / (n1 - n0))
    E, N = np.meshgrid(e0 + (np.arange(W * k) + 0.5) / (W * k) * (e1 - e0), n1 - (np.arange(H * k) + 0.5) / (H * k) * (n1 - n0))
    pv = np.asarray(Image.open(f'{AI}/preview.png').convert('RGB'))
    ax, ay = en_to_px(AIM, E, N)
    px = np.clip(ax * pv.shape[1] / AIM['width'], 0, pv.shape[1] - 1).astype(int)
    py = np.clip(ay * pv.shape[0] / AIM['height'], 0, pv.shape[0] - 1).astype(int)
    art = pv[py, px].astype(np.float32); bg = pv[0, 0].astype(np.float32)
    inside = contains_xy(R, E, N) & (np.abs(art - bg).sum(-1) > 18)        # drawn pixels only, not the blank canvas between tiles
    # open sea: east of the easternmost coastline point in each row
    coast = [fwd.transform(q['lon'], q['lat']) for el in json.load(open('data_x/landuse.json'))['elements']
             if el['type'] == 'way' and el.get('tags', {}).get('natural') == 'coastline' for q in el.get('geometry', [])
             if 79.9 < q['lon'] < 80.6 and 12.3 < q['lat'] < 13.6]
    ce, cn = np.array(coast).T; row = ((n1 - cn) / (n1 - n0) * H * k).astype(int); ok = (row >= 0) & (row < H * k)
    best = np.full(H * k, -1e12); np.maximum.at(best, row[ok], ce[ok]); have = best > -1e12
    edge = np.interp(np.arange(H * k), np.flatnonzero(have), best[have])
    sea = E > edge[:, None]
    blue = np.median(art[inside & sea & (art[..., 2] > art[..., 0] + 20)], 0)    # the AI map's own sea colour
    dark = MAP != 'x'                                                              # x6 sits on charcoal: dim what is not the city
    out = np.empty_like(art); out[:] = (46, 43, 39) if dark else (190, 183, 168); out[sea] = blue * 0.5 + 16 if dark else blue; land = inside & ~sea; out[land] = art[land]    # open sea flat: the art's sea band has a soft offshore edge
    im = Image.fromarray(out.reshape(H, k, W, k, 3).mean((1, 3)).round().astype(np.uint8))
    im.save(f'out/minimap_{MAP}.webp', 'WEBP', quality=86, method=6)
    print(f'minimap {W}x{H}, {(e1 - e0) / 1e3:.1f} x {(n1 - n0) / 1e3:.1f} km, sea {blue.round().tolist()}')
    return dict(img=f'minimap_{MAP}.webp', w=W, h=H, e=[round(e0), round(e1)], n=[round(n0), round(n1)],
                A=affine(META))            # procedural px: x = A0 e + A1 n + A2, y = A3 e + A4 n + A5

# The main roads the labels mode names on the map: (name shown, Tamil, the OSM names that are this road). OSM's own names
# are often long ("East Coast Road (Thiruvanmiyur - Mahabalipuram - ...)"), so each road gets the name people use.
ROADS = [
    ('East Coast Road', 'கிழக்குக் கடற்கரைச் சாலை', ('East Coast Road',)),
    ('Rajiv Gandhi Salai (OMR)', 'ராஜீவ் காந்தி சாலை (OMR)', ('Rajiv Gandhi Salai', 'Old Mahabalipuram Road')),
    ('Anna Salai', 'அண்ணா சாலை', ('Anna Salai',)),
    ('Kamarajar Salai', 'காமராஜர் சாலை', ('Kamarajar Salai',)),
    ('GST Road', 'ஜி.எஸ்.டி. சாலை', ('Grand Southern Trunk Road',)),
    ('GNT Road', 'ஜி.என்.டி. சாலை', ('Grand Northern Trunk Road',)),
    ('EVR Periyar Salai', 'ஈ.வெ.ரா. பெரியார் சாலை', ('EVR Periyar Salai',)),
    ('Inner Ring Road', 'உள்வட்டச் சாலை', ('Inner Ring Road', 'Jawaharlal Nehru Road')),
    ('Chennai Bypass', 'சென்னை புறவழிச்சாலை', ('Chennai Bypass',)),
    ('Outer Ring Road', 'வெளிவட்டச் சாலை', ('Outer Ring Road',)),
    ('Mount Poonamallee Road', 'மவுண்ட் பூந்தமல்லி சாலை', ('Mount - Poonamallee - Avadi Road',)),
    ('Arcot Road', 'ஆற்காடு சாலை', ('Arcot Road',)),
    ('Sardar Patel Road', 'சர்தார் படேல் சாலை', ('Sardar Patel Road',)),
    ('Radial Road', 'ரேடியல் சாலை', ('Pallavaram - Thoraipakkam Road',)),
    ('Velachery Main Road', 'வேளச்சேரி முதன்மைச் சாலை', ('Velachery Main Road', 'Velachery Road')),
    ('Ennore Expressway', 'எண்ணூர் விரைவுச்சாலை', ('Chennai - Ennore Expressway Road', 'Chennai - Ennore Road')),
    ('Rajaji Salai', 'ராஜாஜி சாலை', ('Rajaji Salai',)),
    ('Dr Radhakrishnan Salai', 'டாக்டர் ராதாகிருஷ்ணன் சாலை', ('Dr Radhakrishnan Salai',)),
    ('Cathedral Road', 'கதீட்ரல் சாலை', ('Cathedral Road',)),
    ('Nungambakkam High Road', 'நுங்கம்பாக்கம் நெடுஞ்சாலை', ('Uttamar Gandhi Salai',)),
    ('Santhome High Road', 'சாந்தோம் நெடுஞ்சாலை', ('Santhome High Road',)),
    ('TTK Road', 'டி.டி.கே. சாலை', ('TTK Road',)),
    ('Taramani Link Road', 'தரமணி இணைப்புச் சாலை', ('Taramani Link Road',)),
    ('Medavakkam Main Road', 'மேடவாக்கம் முதன்மைச் சாலை', ('Mount - Medavakkam Road', 'Medavakkam - Mambakkam - Sembakkam Road')),
    ('Vandalur Kelambakkam Road', 'வண்டலூர் கேளம்பாக்கம் சாலை', ('Vandalur - Mambakkam - Kelambakkam Road',)),
]

def road_labels(cells=(0.022, 0.008, 0.0035)):
    """where to write each main road's name, at three densities the viewer brings in as it zooms: one spot per ~2.4 km of a
    road, then per ~900 m, then per ~400 m, each turned along the road as it runs on the map.
    -> [[name, ta, x, y, degrees, rank, tier]], rank = the road's place in ROADS (0 first), tier 0 = shown from far out"""
    from shapely.geometry import Point, shape
    from shapely.ops import unary_union
    region = json.load(open('data_x/region.geojson')); R = unary_union([shape(f['geometry']) for f in region.get('features', [region])])
    cand = []
    for e in json.load(open('data_x/landuse.json'))['elements']:
        t = e.get('tags', {}); nm = t.get('name', '')
        if e['type'] != 'way' or not t.get('highway') or not nm or not e.get('geometry') or len(e['geometry']) < 2: continue
        rk = next((i for i, (_, _, osm) in enumerate(ROADS) if any(nm == o or nm.startswith(o + ' ') for o in osm)), None)
        if rk is None: continue
        g = e['geometry']; seg = [math.hypot((a['lon'] - c['lon']) * 108.4, (a['lat'] - c['lat']) * 110.6) for a, c in zip(g, g[1:])]
        km = sum(seg); n = max(1, round(km / 0.35)); acc = 0.0; want = [(j + 0.5) * km / n for j in range(n)]; j = 0
        for i, d in enumerate(seg):                              # a spot every ~350 m along the way, with the way's direction there
            while j < n and acc + d >= want[j]:
                f = (want[j] - acc) / d if d else 0; a, c = g[i], g[i + 1]
                lon, lat = a['lon'] + f * (c['lon'] - a['lon']), a['lat'] + f * (c['lat'] - a['lat'])
                if R.contains(Point(lon, lat)): cand.append((rk, km, lon, lat, g[max(0, i - 1)], g[min(len(g) - 1, i + 2)]))
                j += 1
            acc += d
    out = []; taken = set()
    for tier, cell in enumerate(cells):
        best = {}
        for c in cand:
            k = (c[0], round(c[2] / cell), round(c[3] / cell))
            if k not in best or c[1] > best[k][1]: best[k] = c
        for k, (rk, km, lon, lat, a, b) in sorted(best.items(), key=lambda kv: (kv[1][0], -kv[1][1])):
            x, y = (float(v) for v in to_px(lon, lat))
            near = (rk, round(x / 900), round(y / 900))          # skip a spot within ~200 m of one a coarser tier already has
            if any((rk, near[1] + dx, near[2] + dy) in taken for dx in (-1, 0, 1) for dy in (-1, 0, 1)): continue
            taken.add(near)
            (ax, ay), (bx, by) = to_px(a['lon'], a['lat']), to_px(b['lon'], b['lat'])
            deg = math.degrees(math.atan2(by - ay, bx - ax))
            if deg > 90: deg -= 180
            if deg <= -90: deg += 180                            # never upside down
            out.append([ROADS[rk][0], ROADS[rk][1], round(x), round(y), round(deg), rk, tier])
    return out

def main():
    os.makedirs(f'out/{PLACES_DIR}', exist_ok=True)
    places = []
    for p in META['places']:
        ta, area, cat, blurb = PLACES[p['name']]; lon, lat = to_ll(p['x'], p['y'])
        places.append(dict(name=p['name'], ta=ta, area=area, cat=cat, blurb=blurb, x=p['x'], y=p['y'], lat=round(lat, 5), lon=round(lon, 5), slug=slug(p['name'])))
    places.sort(key=lambda p: -p['lat'])                                 # numbered north to south
    prov = {}
    for n, p in enumerate(places, 1):
        p['n'] = n; f = f"{PLACES_DIR}/{p['slug']}.webp"; p['img'] = f
        cx, cy, w, h = round(p['x'] * F), round((p['y'] - 60) * F), round(640 * F), round(400 * F)
        if not os.path.exists('out/' + f):
            im = crop_ai(cx, cy, w, h).resize((640, 400), Image.BOX)
            im.save('out/' + f, 'WEBP', quality=82, method=6)
        prov[f] = f"cut from the Isometric Chennai map ({AI}), {w}x{h} px around ({cx}, {cy}), shown at 640x400"
    json.dump(prov, open(f'out/{PLACES_DIR}/provenance.json', 'w'), indent=1)

    # lat/lng <-> procedural px as quadratic fits, so the browser needs no projection library
    b = META['bbox']; lo, la = np.meshgrid(np.linspace(b[0], b[2], 40), np.linspace(b[1], b[3], 40)); lo, la = lo.ravel(), la.ravel()
    xy = np.array([to_px(a, c) for a, c in zip(lo, la)]); c0 = [(b[0] + b[2]) / 2, (b[1] + b[3]) / 2]
    def design(u, v): return np.column_stack([np.ones_like(u), u, v, u * u, u * v, v * v])
    A = design(lo - c0[0], la - c0[1]); fx = np.linalg.lstsq(A, xy[:, 0], rcond=None)[0]; fy = np.linalg.lstsq(A, xy[:, 1], rcond=None)[0]
    p0 = xy.mean(0); B = design((xy[:, 0] - p0[0]) / 1e5, (xy[:, 1] - p0[1]) / 1e5)
    glo = np.linalg.lstsq(B, lo, rcond=None)[0]; gla = np.linalg.lstsq(B, la, rcond=None)[0]
    err_px = np.hypot(A @ fx - xy[:, 0], A @ fy - xy[:, 1]).max() / S
    err_ll = np.hypot((B @ glo - lo) * 108e3, (B @ gla - la) * 110e3).max()
    print(f'fit error: lat/lng->px {err_px:.2f} m, px->lat/lng {err_ll:.2f} m')
    geo = dict(c0=c0, fx=fx.tolist(), fy=fy.tolist(), p0=p0.tolist(), glo=glo.tolist(), gla=gla.tolist(), bbox=b)
    json.dump(dict(cats=CATS, places=places, roads=road_labels(), geo=geo, mini=minimap(), reviewed=REVIEWED, width=META['width'], height=META['height']),
              open(f'out/viewer_{MAP}.json', 'w'), ensure_ascii=False, separators=(',', ':'))

    # search index: named streets (one entry per name per ~2 km cell, longest piece wins) and named points of interest
    from shapely.geometry import Polygon, Point
    region = json.load(open('data_x/region.geojson')); feats = region.get('features', [region])
    from shapely.geometry import shape
    from shapely.ops import unary_union
    R = unary_union([shape(f['geometry']) for f in feats])
    RANK = {'motorway': 0, 'trunk': 0, 'primary': 1, 'secondary': 2, 'tertiary': 3, 'residential': 4, 'living_street': 5, 'unclassified': 5, 'service': 6}
    best = {}
    for e in json.load(open('data_x/landuse.json'))['elements']:
        t = e.get('tags', {}); hw = t.get('highway')
        if e['type'] != 'way' or hw not in RANK or not t.get('name') or not e.get('geometry'): continue
        g = e['geometry']; m = g[len(g) // 2]
        L = sum(math.hypot(a['lon'] - c['lon'], a['lat'] - c['lat']) for a, c in zip(g, g[1:]))
        if not R.contains(Point(m['lon'], m['lat'])): continue
        k = (t['name'], round(m['lon'] / 0.02), round(m['lat'] / 0.02))
        if k not in best or L > best[k][0]: best[k] = (L, t['name'], t.get('name:ta', ''), RANK[hw], m['lon'], m['lat'])
    # localities (OSM place=suburb/neighbourhood/quarter/village/town/hamlet, from data_x/localities.geojsonseq; osmium export of chennai_x.osm.pbf)
    areas = []
    for line in open('data_x/localities.geojsonseq'):
        f = json.loads(line.strip().lstrip('\x1e')); t = f['properties']; lon, lat = f['geometry']['coordinates']
        if t.get('name') and R.contains(Point(lon, lat)):
            x, y = to_px(lon, lat); areas.append([t['name'], t.get('name:ta', ''), t.get('place', ''), round(x), round(y)])
    A = np.array([[a[3], a[4]] for a in areas], float)
    def near(x, y):                                         # nearest locality within ~2.5 km (10,000 px at 4 px/m)
        d = np.hypot(A[:, 0] - x, A[:, 1] - y); i = int(d.argmin()); return areas[i][0] if d[i] < 10000 else ''
    streets = []
    for L, name, ta, rk, lon, lat in sorted(best.values(), key=lambda v: (v[3], -v[0])):
        x, y = to_px(lon, lat); streets.append([name, ta, rk, round(x), round(y), near(x, y)])
    pois = []
    for q in json.load(open('data_x/pois.json')):
        x, y = to_px(q['lon'], q['lat']); pois.append([q['name'], q['what'], round(x), round(y), near(x, y)])
    json.dump(dict(areas=areas, streets=streets, pois=pois), open(f'out/search_{MAP}.json', 'w'), ensure_ascii=False, separators=(',', ':'))
    print(len(places), 'places,', len(areas), 'localities,', len(streets), 'streets,', len(pois), 'points of interest')

if __name__ == '__main__':
    main()
