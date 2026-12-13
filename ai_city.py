"""Full-city AI redraw with the Gemini Batch API.

  uv run python ai_city.py plan            # tile grid, hints, pass-1 inputs
  uv run python ai_city.py run [--limit N] # submit / wait / check / retry both passes (resumable)
  uv run python ai_city.py stitch          # seam-cut stitch into out_ai/chunks + meta.json
  uv run python ai_city.py status

Tiles are 1024 px of the 4 px/m procedural render (out/), redrawn at 2048 px (8 px/m), overlapping by 256 px.
Pass 1 draws a checkerboard of tiles from the render alone; pass 2 draws the rest with finished neighbour art
in all four border strips. Every result is checked against the render (ai_checks) and redrawn up to TRIES times.
"""
import argparse, base64, io, json, math, os, sys, threading, time
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import numpy as np
from PIL import Image, ImageFilter
from google import genai
from google.genai import types
import ai_tile
from proj import ll_to_px
from ai_checks import check, ref_leak

BASE, RUN, OUT = (os.environ.get(k, d) for k, d in (('AI_BASE', 'out'), ('AI_RUN', 'ai_run'), ('AI_OUT', 'out_ai')))
DATA = os.environ.get('AI_DATA', 'data')          # named places (pois.json) for automatic hints
IMPORT = os.environ.get('AI_IMPORT')            # earlier run dir whose finished tiles are reused (expansion), aligned via AI_IMPORT_META
CORE = os.environ.get('AI_CORE')                # outline (lon/lat GeoJSON) the AI draws; the render's ring beyond it stays procedural (edge_x.py)
COST = 99.19 / 3356                              # $ per batch request, measured on the core run
CAP = float(os.environ.get('AI_CAP_USD', 'inf'))
ONLY = set()                                     # run --only FILE: restrict submissions to these tile keys (samples)
NO_REF = bool(os.environ.get('AI_NO_REF'))       # leave the style reference out: the model sometimes pastes it in (ref_leak)
LEAK_MAX = 1.0                                   # ai_checks.ref_leak above this fails the tile
# switches for repainting some tiles from a changed base (the flyovers, 2026-11-19); each changes nothing when unset
DRY = bool(os.environ.get('AI_DRY'))             # redo: build the inputs and the batch file, log the count and the cost; upload and save nothing
NEW_BASE = bool(os.environ.get('AI_NEW_BASE'))   # a neighbour flagged new_base and still marked force_redo shows the old base: it passes nothing on, its side is covered
CAP_SINCE = os.environ.get('AI_CAP_SINCE')       # AI_CAP_USD counts only tries of this wave and later (a cap for one repaint)
NOTE = os.environ.get('AI_NOTE')                 # one more line for every prompt of this run
NOTES = json.load(open(os.environ['AI_NOTES'])) if os.environ.get('AI_NOTES') else {}   # {tile key: note}: a tile's own line, in place of AI_NOTE
NO_SAND = bool(os.environ.get('AI_NO_SAND'))     # an inland repaint: sand in a border strip is not carried on (STYLE_TEXT, never STYLE_SAND)
LOCAL = bool(os.environ.get('AI_LOCAL'))         # stitch: tiles whose raw art was cleared from disk count as never drawn; chunks they touch are skipped
MODEL = 'models/gemini-nano-banana-2.1'
T, OV, UP, TRIES, JOB_MAX = 1024, 256, 2, 3, 400
ST = T - OV
OFFMAP = (207, 201, 188)

LANDMARKS = [
    (13.03969, 80.27940, 'the Chennai Lighthouse: a slender TRIANGULAR concrete shaft with red and white horizontal bands, a double gallery and a small glass lantern with a red cap, rising from a round white three-storey base building'),
    (13.03384, 80.26979, 'Kapaleeshwarar Temple, Mylapore: towering Dravidian gopurams densely covered in brightly painted sculpted figures, and the large stepped temple tank with a small pavilion in its centre'),
    (13.05392, 80.27631, 'Parthasarathy Temple, Triplicane: Dravidian gopurams with painted sculptures and its stepped temple tank'),
    (13.03360, 80.27782, 'San Thome Cathedral Basilica: a white neo-Gothic church with one tall pointed spire'),
    (13.08190, 80.27157, 'Ripon Building: a brilliant white neo-classical municipal building with a tall central clock tower'),
    (13.08078, 80.27406, 'Chennai Central railway station: a red Indo-Saracenic building with a tall central clock tower and corner turrets'),
    (13.08615, 80.28659, 'the Madras High Court: red Indo-Saracenic buildings with domes and minaret-like towers'),
    (13.06518, 80.28291, 'Senate House: a red Indo-Saracenic hall with domes and corner towers'),
    (13.06353, 80.28167, 'Chepauk Palace: a red and white Indo-Saracenic palace'),
    (13.06289, 80.27930, 'the M. A. Chidambaram cricket stadium: tiered stands around an oval cricket field'),
    (13.07981, 80.28558, 'Fort St. George: colonial fort ramparts, the Secretariat buildings and a tall flagstaff'),
    (13.08200, 80.27261, 'Victoria Public Hall: a red-brick Indo-Saracenic hall with a tower'),
    (13.06366, 80.27262, 'the Wallajah Big Mosque: a grey granite mosque with two slender minarets'),
    (13.07122, 80.25679, 'the Government Museum, Egmore: red Indo-Saracenic buildings with domes'),
    (13.07792, 80.26048, 'Egmore railway station: a red-brick Indo-Saracenic station with domed towers'),
    (13.05464, 80.24177, 'Valluvar Kottam: a monument shaped like a giant carved stone temple chariot'),
    (13.06500, 80.28490, 'the Marina memorials: white memorial arches and pavilions in landscaped gardens'),
    (13.04993, 80.28044, 'Vivekananda House (the Ice House): a curved heritage building facing the Marina'),
    (13.05201, 80.25329, "St George's Cathedral: a white neo-classical church with a tall spire"),
    (13.08555, 80.27169, 'the Jawaharlal Nehru Stadium: a large sports stadium with stands'),
    (13.06950, 80.27490, 'Rajaji Hall: a white classical hall with a colonnade'),
    (12.61650, 80.19930, 'the Shore Temple, Mamallapuram: an 8th-century Pallava temple of weathered grey-brown granite with two pyramidal stepped towers, rows of small Nandi bull statues on its enclosure wall, at the edge of the beach'),
    (12.60910, 80.18980, 'the Pancha Rathas: five small monolithic granite shrines each carved from a single rock (stepped pyramid, barrel vault and hut roofs) with a stone elephant, lion and Nandi, on a sandy lawn'),
    (12.61910, 80.19240, "Krishna's Butterball: a giant round granite boulder balanced on a smooth sloping rock hillside"),
    (12.61540, 80.19180, 'the old Mamallapuram lighthouse: a round granite-coloured stone tower with a white lantern on the rocky hill'),
    (12.65700, 80.20930, 'the Tiger Cave: a small Pallava rock-cut shrine whose entrance is ringed by carved tiger heads, in a sandy grove'),
    (13.00000, 80.27210, "Elliot's Beach, Besant Nagar: a wide sandy beach with the white Karl Schmidt memorial, food stalls and evening crowds"),
    (12.99260, 80.27030, 'the Ashtalakshmi Temple: a multi-tiered white and colourful temple tower right beside the sea'),
    (12.99900, 80.22670, 'Guindy National Park: dense dry evergreen forest with blackbuck and spotted deer in grassy clearings'),
    (13.08650, 80.21390, 'Anna Nagar Tower Park: a leafy park with a slender 41 m concrete observation tower ringed by spiral platforms'),
    (13.06830, 80.20580, 'the Koyambedu bus terminus (CMBT): a huge terminal with long rows of platforms and hundreds of intercity buses'),
    (12.98950, 80.24970, 'Tidel Park: a large modern glass and steel IT office complex'),
    (12.82980, 80.21790, 'the TCS Siruseri campus: modern glass office blocks on landscaped lawns'),
    (13.12650, 80.29750, 'Kasimedu fishing harbour: hundreds of colourful wooden fishing trawlers moored side by side, fish auction sheds'),
    (13.26650, 80.33200, 'Ennore (Kamarajar) port: container cranes, coal conveyors and stockpiles inside a breakwater harbour'),
    (12.79050, 80.25400, 'Kovalam (Covelong) beach: colourful fishing boats drawn up on the sand beside a fishing village'),
]
STYLE = ('The SECOND image is a style reference from another part of the same map. Match its palette, light grey concrete '
         'ground, warm lighting, pixel scale, outline style and density of street-level detail exactly, but do not copy any of its '
         'content: the layout comes only from the FIRST image. Keep open ground light grey concrete as in the first image, never desert sand.')
STYLE_TEXT = ('Match the rest of this map: light grey concrete ground, warm lighting, the same pixel scale, outline style and '
              'density of street-level detail. Keep open ground light grey concrete as in the first image, never desert sand.')
STYLE_SAND = ('Match the rest of this map: warm lighting, the same pixel scale, outline style and density of street-level detail. '
              'Open ground must carry on from the finished border strips: where they show golden sand, continue that sand into the '
              'centre; where they show light grey ground, keep it grey. Any change between sand and grey ground follows a road, wall '
              'or plot edge, never a straight line along the inner edge of a border strip.')
COAST = ('Match the rest of this map: warm lighting, the same pixel scale, outline style and density of detail. This tile is on '
         'the coast or a river. Colour key for the first image: every shade of blue, including the pale turquoise bands and the thin '
         'white line along the shore, is WATER; draw the pale bands as shallow water with small waves, never as sand or land. Pale '
         'yellow is beach sand: keep all of it sand, exactly as wide as shown, with people, boats and stalls on it, never grey paving. '
         'Light grey-beige is bare ground or paving. The shoreline, where blue meets yellow or grey, must stay exactly where it is '
         'in the first image.')
HARBOURS = []   # (lat, lon, radius m) to keep the art's water; tried for Kasimedu, Chennai port, Ennore: the art put sand between the jetties, plain water is cleaner
COAST_GEO, COAST_BEACH, COAST_STRIP = 0.03, 0.6, 0.02   # gate vs the base: water/land off by at most 3% of the tile, 60% of the
                                                        # beach still sand; a neighbour's strip is reused only within 2%
EMPTY = ('This tile is almost entirely open land: the first image shows no buildings or roads here. Draw it as quiet open ground '
         'in the same colour as the first image (grey-beige ground stays grey-beige, sand stays sand), with sparse scrub, a few trees and a footpath or two. Add no buildings, '
         'roads, crowds, markets, stalls or vehicles that the first image does not show.')
ANTI_COPY = ('The flat colours, untextured boxes, stick-figure people and plain blue water in the first image are only placeholders. '
             'Redraw EVERY part of the tile in full detail: textured roofs, rich facades, real crowds, rippled water and textured sand. '
             'No flat placeholder area may survive unchanged.')
STANDING = ('Red and white vertically striped walls are Hindu temple compound walls; the multicoloured stepped towers are '
            'Dravidian temple gopurams and must stay tall, tapered and covered in painted sculpture.')

def jload(p, default=None):
    return json.load(open(p)) if os.path.exists(p) else default

def jsave(p, d):
    tmp = p + '.tmp'; json.dump(d, open(tmp, 'w'), indent=1); os.replace(tmp, p)

def log(msg):
    line = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}"
    print(line, flush=True); open(f'{RUN}/log.txt', 'a').write(line + '\n')

# ---------------------------------------------------------------- base render access
META = jload(f'{BASE}/meta.json')

@lru_cache(maxsize=24)
def chunk(cx, cy):
    p = f'{BASE}/chunks/{cx}_{cy}.png'
    return Image.open(p).convert('RGB') if os.path.exists(p) else None

def base_crop(x0, y0, w, h):
    C = META['chunk']; out = Image.new('RGB', (w, h), OFFMAP)
    for cx in range(max(0, x0 // C), (x0 + w - 1) // C + 1):
        for cy in range(max(0, y0 // C), (y0 + h - 1) // C + 1):
            im = chunk(cx, cy)
            if im is not None: out.paste(im, (cx * C - x0, cy * C - y0))
    return out

# ---------------------------------------------------------------- plan
def hint_marks():
    """canvas positions of the hand-written LANDMARKS (rank -1) and of named OSM places (DATA/pois.json)"""
    xy = lambda lon, lat: ll_to_px(META, lon, lat)
    marks = [(*xy(lon, lat), text, -1) for lat, lon, text in LANDMARKS]
    for p in (jload(f'{DATA}/pois.json') or []):
        x, y = xy(p['lon'], p['lat'])
        if all(math.hypot(x - mx, y - my) > 600 for mx, my, _, r in marks if r < 0):     # ~150 m clear of a landmark
            marks.append((x, y, f"{p['name']}, {p['what']}", p['rank']))
    return marks

def area_marks():
    """area hints (DATA/area_hints.json, e.g. the airport) as canvas polygons"""
    from shapely.geometry import shape
    from shapely import transform as stf
    def iso(c): return np.column_stack(ll_to_px(META, c[:, 0], c[:, 1]))
    return [(stf(shape(a['geometry']), iso), a['text']) for a in (jload(f'{DATA}/area_hints.json') or [])]

def tile_hints(x0, y0, marks, most=6, areas=()):
    """what this tile contains, most important first, each with a rough position"""
    inside = sorted((r, x, y, text) for x, y, text, r in marks if x0 + 40 <= x <= x0 + T - 40 and y0 + 40 <= y <= y0 + T - 40)[:most]
    def where(x, y):
        u, v = (x - x0) / T, (y - y0) / T
        return (('top ' if v < 0.38 else 'bottom ' if v > 0.62 else '') + ('left' if u < 0.38 else 'right' if u > 0.62 else '')).strip() or 'centre'
    from shapely.geometry import box as sbox
    cell = sbox(x0 + 128, y0 + 128, x0 + T - 128, y0 + T - 128)
    whole = [text for poly, text in areas if poly.intersection(cell).area > 0.1 * cell.area]
    return dict(hints=whole + [f'{text} (near the {where(x, y)})' for r, x, y, text in inside],
                landmarks=[text for r, x, y, text in inside if r < 0])

def refresh_hints():
    st = jload(f'{RUN}/state.json'); marks = hint_marks(); areas = area_marks(); n = 0
    for t in st['tiles'].values():
        if t['status'] == 'pending' and not t.get('imported'): t.update(tile_hints(t['x0'], t['y0'], marks, areas=areas)); n += bool(t['hints'])
    jsave(f'{RUN}/state.json', st); log(f'hints refreshed: {n} pending tiles have hints ({len(marks)} marks)')

def plan():
    os.makedirs(f'{RUN}/inputs', exist_ok=True); os.makedirs(f'{RUN}/outs', exist_ok=True)
    W, H = META['width'], META['height']
    prev = Image.open(f'{BASE}/preview.png').convert('RGB'); f = W / prev.width
    a = np.asarray(prev).astype(int)
    content = ~((abs(a[..., 0] - OFFMAP[0]) < 4) & (abs(a[..., 1] - OFFMAP[1]) < 4) & (abs(a[..., 2] - OFFMAP[2]) < 4))
    marks = hint_marks(); areas = area_marks()
    core = None
    if CORE:                                      # the outline at preview scale
        from shapely.geometry import shape
        from PIL import ImageDraw
        g = shape(jload(CORE)['geometry']); m = Image.new('L', prev.size, 0); d = ImageDraw.Draw(m)
        for poly in getattr(g, 'geoms', [g]):
            x, y = ll_to_px(META, *np.array(poly.exterior.coords).T); d.polygon(list(zip(x / f, y / f)), fill=1)
        core = np.asarray(m).astype(bool)
    tiles = {}
    for j in range(math.ceil((H - OV) / ST)):
        for i in range(math.ceil((W - OV) / ST)):
            x0, y0 = i * ST, j * ST
            sl = content[int(y0 / f):int((y0 + T) / f) + 1, int(x0 / f):int((x0 + T) / f) + 1]
            if not sl.size or sl.mean() <= 0.02: continue
            if core is not None and not core[int(y0 / f):int((y0 + T) / f) + 1, int(x0 / f):int((x0 + T) / f) + 1].any(): continue
            tiles[f'{i}_{j}'] = dict(i=i, j=j, x0=x0, y0=y0, pas=(i + j) % 2, tries=[], status='pending', **tile_hints(x0, y0, marks, areas=areas))
    deep = np.abs(a - np.array([63, 143, 184])).sum(-1) < 12      # open sea needs no AI: the stitch lays one sea texture there
    for t in tiles.values():
        sl = (slice(int(t['y0'] / f), int((t['y0'] + T) / f) + 1), slice(int(t['x0'] / f), int((t['x0'] + T) / f) + 1))
        if deep[sl][content[sl]].mean() > 0.97: t['status'] = 'sea'
    if IMPORT:                                    # expansion: finished tiles carry over
        im = jload(os.environ.get('AI_IMPORT_META', 'out/meta.json'))
        assert im.get('view', 'ne') == META.get('view', 'ne'), 'that run was drawn from another viewpoint; its tiles cannot be reused'
        o0 = im['origin']
        di, dj = (o0[0] - META['origin'][0]) // ST, (o0[1] - META['origin'][1]) // ST
        n_imp = 0
        for t0 in jload(f'{IMPORT}/state.json')['tiles'].values():
            t = tiles.get(f"{t0['i'] + di}_{t0['j'] + dj}"); c0 = chosen(t0)
            if t is None or c0 is None or t['status'] == 'sea': continue
            t.update(status='accepted', imported=True, tries=[dict(c0, wave=wave_of(t0, c0))]); n_imp += 1
        log(f"imported {n_imp} finished tiles from {IMPORT} (shift {di},{dj}); {sum(t['status'] == 'sea' for t in tiles.values())} open-sea tiles skipped")
    for k, t in sorted(tiles.items(), key=lambda kv: (kv[1]['j'], kv[1]['i'])):
        if t['pas'] != 0 or t['status'] != 'pending': continue
        if IMPORT: t['border'] = border_input(k, t, tiles, f'{RUN}/inputs/{k}.png')   # finished neighbours in the border strips
        else: base_crop(t['x0'], t['y0'], T, T).save(f'{RUN}/inputs/{k}.png')
    jsave(f'{RUN}/state.json', dict(tiles=tiles, jobs=[]))
    n0 = sum(t['pas'] == 0 for t in tiles.values())
    log(f'plan: {len(tiles)} tiles ({n0} pass 1, {len(tiles) - n0} pass 2), {sum(bool(t["hints"]) for t in tiles.values())} with landmark hints')

# ---------------------------------------------------------------- pass-2 inputs
def best(t):
    ok = [x for x in t['tries'] if x.get('check')]
    return min(ok, key=lambda x: x['check']['score']) if ok else None

def chosen(t):
    tries = [x for x in t['tries'] if x.get('check') and not x.get('rejected')]
    if not tries: return None
    pref = [x for x in tries if x.get('prefer') and x['check']['ok']]
    if pref: return pref[-1]                     # a seam or landmark fix that passes wins over a slightly better score
    ok_redo = [x for x in tries if x.get('wave', 0) >= 2 and x['check']['ok']]
    return min(ok_redo or tries, key=lambda x: x['check']['score'])

def wave_of(t, tr_):
    return tr_.get('wave', t['pas'])

NEIGH = {'left': (-1, 0, (0, 0, OV, T), (ST, 0, T, T)), 'right': (1, 0, (ST, 0, T, T), (0, 0, OV, T)),
         'top': (0, -1, (0, 0, T, OV), (0, ST, T, T)), 'bottom': (0, 1, (0, ST, T, T), (0, 0, T, OV))}

def pass2_input(k, t, tiles):  # original pass 2 (kept for resumability)
    inp = base_crop(t['x0'], t['y0'], T, T); border = []
    for side, (di, dj, dst_box, src_box) in NEIGH.items():
        nb = tiles.get(f"{t['i'] + di}_{t['j'] + dj}")
        b = best(nb) if nb else None
        if not b: continue
        art = Image.open(b['path']).resize((T, T), Image.LANCZOS)
        inp.paste(art.crop(src_box), dst_box[:2]); border.append(side)
    inp.save(f'{RUN}/inputs/{k}.png'); t['border'] = border

# ---------------------------------------------------------------- batch I/O
def no_water(k, t):
    from ai_checks import is_water
    a = np.asarray(base_crop(t['x0'], t['y0'], T, T).resize((128, 128), Image.BOX)).astype(int)
    return is_water(a).mean() < 0.002

@lru_cache(maxsize=1)
def style_ref():
    buf = io.BytesIO(); Image.open(f'{RUN}/style_ref.png').save(buf, 'JPEG', quality=94, subsampling=0)
    return {'inline_data': {'mime_type': 'image/jpeg', 'data': base64.b64encode(buf.getvalue()).decode()}}

def client():
    return genai.Client(api_key=os.environ['GEMINI_API_KEY'],                 # a stalled download fails after 10 min
                        http_options=types.HttpOptions(timeout=600_000))      # instead of hanging the run (2026-11-10)

@lru_cache(maxsize=1)
def refs():
    """landmark text -> openly licensed reference photo (refs_x.py), as an inline image part"""
    out = {}
    for text, c in (jload(f'{RUN}/refs/credits.json') or {}).items():
        buf = io.BytesIO(); Image.open(c['path']).convert('RGB').save(buf, 'JPEG', quality=90)
        out[text] = (c['name'], {'inline_data': {'mime_type': 'image/jpeg', 'data': base64.b64encode(buf.getvalue()).decode()}})
    return out

def empty_input(k):
    """the procedural tile has almost no structure (no buildings, roads): left alone, the model invents a neighbourhood"""
    g = np.asarray(Image.open(f'{RUN}/inputs/{k}.png').convert('L').resize((256, 256), Image.BOX).filter(ImageFilter.FIND_EDGES))
    return float((g[64:192, 64:192] > 20).mean()) < 0.05

def has_sand(path):
    """the input (procedural sand, or AI sand in its border strips, which is darker than ai_checks.is_sand expects) shows sand"""
    a = np.asarray(Image.open(path).convert('RGB').resize((256, 256), Image.BOX)).astype(np.float32)
    return float(((a[..., 0] > 190) & (a[..., 1] > 150) & (a[..., 0] - a[..., 2] > 50)).mean()) > 0.06

def request_line(key, k, t, inp=None, border=None):
    style = COAST if t.get('coast') else STYLE if not NO_REF else STYLE_SAND if not NO_SAND and has_sand(inp or f'{RUN}/inputs/{k}.png') else STYLE_TEXT
    prompt = ai_tile.PROMPT + '\n' + style + '\n' + ANTI_COPY + '\n' + STANDING
    if NO_REF and empty_input(k) and not t.get('coast'): prompt += '\n' + EMPTY
    if t['hints']:
        prompt += ('\nThis tile contains these real places (positions approximate): ' + '; '.join(t['hints'])
                   + '. Draw each one as described, where it stands in the first image.')
    border = t.get('border') if border is None else border
    if t.get('coast'):
        prompt += ('\nThe textured sea in the first image is ALREADY finished art: keep it exactly as it is and where it is. Draw the '
                   'surf, beach and land up to its edge, and never put sand, people, boats on sand or buildings on it.')
    for x, y, r, name in t.get('lm_nb', []):
        prompt += (f'\n{name} stands at the edge of this tile and is ALREADY drawn in the finished border art from the neighbouring '
                   'tile. Continue it exactly as drawn there and do not draw another copy of it anywhere in this tile.')
    if NOTES.get(k) or NOTE: prompt += '\n' + (NOTES.get(k) or NOTE)
    if no_water(k, t):
        prompt += '\nThere is NO sea, river or pond anywhere in this tile; do not draw any water.'
    if border:
        prompt += (f"\nThe {', '.join(border)} border strips of the input ({OV * 100 // T}% wide) are ALREADY finished art from "
                   'neighbouring tiles. Continue them seamlessly where they meet the centre, and redraw the whole centre, which is still a '
                   'flat placeholder, in the same rich detail.' + (' Match the palette, lighting, pixel scale, outline style and density '
                   'of detail of those finished borders exactly.' if NO_REF else ''))
    buf = io.BytesIO(); Image.open(inp or f'{RUN}/inputs/{k}.png').save(buf, 'JPEG', quality=94, subsampling=0)
    img = {'inline_data': {'mime_type': 'image/jpeg', 'data': base64.b64encode(buf.getvalue()).decode()}}
    photos = [refs()[x] for x in t.get('landmarks', []) if x in refs()][:2]
    if photos:
        prompt += (('\nThe images after the first are' if NO_REF else '\nThe images after the style reference are') + ' real photographs of ' + ' and '.join(n for n, _ in photos)
                   + ', in that order. Use them only for each landmark\'s true shape, materials and colours; keep its position and size '
                   'from the first image and draw it in the same isometric pixel-art style as the rest of the map, never as a photo.')
    return json.dumps({'key': key, 'request': {
        'contents': [{'role': 'user', 'parts': [{'text': prompt}, img, *([] if NO_REF else [style_ref()]), *[p for _, p in photos]]}],
        'generation_config': {'response_modalities': ['IMAGE'], 'image_config': {'aspect_ratio': '1:1', 'image_size': '2K'}}}})

def spent(st):
    return sum(1 for t in st['tiles'].values() if not t.get('imported') for x in t['tries'] if CAP_SINCE is None or x.get('wave', -1) >= int(CAP_SINCE)) * COST

def over_cap(st, n):
    if spent(st) + n * COST <= CAP: return False
    log(f'spend cap ${CAP:.0f} reached (spent ~${spent(st):.0f}, next job ~${n * COST:.0f}); not submitting'); return True

def upload(c, path, tries=6):
    """a reset connection mid-upload should cost a retry, not the run"""
    for i in range(tries):
        try: return c.files.upload(file=path, config=types.UploadFileConfig(display_name=os.path.basename(path), mime_type='jsonl'))
        except Exception as ex:
            if i == tries - 1: raise
            log(f'upload failed ({str(ex)[:120]}), retrying in {60 * (i + 1)}s'); time.sleep(60 * (i + 1))

def submit(st, pas, rnd, limit=None):
    tiles = st['tiles']
    todo = [k for k, t in sorted(tiles.items()) if t['pas'] == pas and t['status'] == 'pending' and len(t['tries']) == rnd]
    if limit: todo = sorted(todo, key=lambda k: not tiles[k]['hints'])[:limit]
    if ONLY: todo = [k for k in todo if k in ONLY]
    if not todo: return 0
    c = client()
    for n, s in enumerate(range(0, len(todo), JOB_MAX)):
        part = todo[s:s + JOB_MAX]
        if over_cap(st, len(part)): return s
        path = f'{RUN}/batch_p{pas + 1}_r{rnd + 1}_{n}.jsonl'
        with open(path, 'w') as fh:
            for k in part: fh.write(request_line(f'{k}|{rnd}', k, tiles[k]) + '\n')
        log(f'uploading {path} ({os.path.getsize(path) / 1e6:.0f} MB, {len(part)} tiles)')
        f = upload(c, path)
        while True:
            try:
                job = c.batches.create(model=MODEL, src=f.name, config={'display_name': f'chennai-p{pas + 1}-r{rnd + 1}-{n}'}); break
            except Exception as ex:
                log(f'create failed ({str(ex)[:160]}), waiting for running jobs'); wait(st, quiet=True); time.sleep(120)
        st['jobs'].append(dict(name=job.name, pas=pas, rnd=rnd, keys=part, state='SUBMITTED', file=path, src=f.name))
        for k in part: tiles[k]['tries'].append(dict(job=job.name))
        jsave(f'{RUN}/state.json', st)
        log(f'submitted {job.name} with {len(part)} tiles')
    return len(todo)

def download(name, tries=4, limit=1200):
    """the client's timeout doesn't catch a connection that goes silent mid-download (twice on 2026-11-10), so each try
    runs in a daemon thread with a hard 20 min limit and a fresh client; a stalled thread is simply abandoned"""
    for i in range(tries):
        box = {}
        def go():
            cl = client()                                    # held: a dropped Client closes its connection mid-call
            try: box['raw'] = cl.files.download(file=name)
            except Exception as ex: box['err'] = ex
        th = threading.Thread(target=go, daemon=True); th.start(); th.join(limit)
        if 'raw' in box: return box['raw']
        log(f"download of {name} {'failed: ' + str(box['err'])[:100] if 'err' in box else 'stalled'}, try {i + 1} of {tries}")
    raise RuntimeError(f'download of {name} kept failing')

@lru_cache(maxsize=1)
def leak_ref(): return Image.open(f'{RUN}/style_ref.png').convert('RGB')

def collect(st, job, j):
    tiles = st['tiles']
    raw = download(j.dest.file_name)
    os.makedirs(f'{RUN}/results', exist_ok=True)
    rp = f"{RUN}/results/{job['name'].split('/')[-1]}.jsonl"; open(rp, 'wb').write(raw)
    def handle(line):
        d = json.loads(line); k, rnd = d['key'].split('|'); rnd = int(rnd); t = tiles[k]
        img = None
        for cand in (d.get('response') or {}).get('candidates', []):
            for part in (cand.get('content') or {}).get('parts', []):
                blob = part.get('inlineData') or part.get('inline_data')
                if blob: img = Image.open(io.BytesIO(base64.b64decode(blob['data']))).convert('RGB')
        if img is None: return k, rnd, None, str(d.get('error') or d.get('response', {}).get('promptFeedback') or 'no image')[:200]
        img = img.resize((T * UP, T * UP), Image.LANCZOS)
        p = f'{RUN}/outs/{k}_t{rnd}.png'; img.save(p, compress_level=1)
        tr0 = t['tries'][rnd]
        res = check(Image.open(tr0.get('input', f'{RUN}/inputs/{k}.png')), img, centre_only=bool(tr0.get('border', t.get('border'))))
        drawn = img
        if t.get('coast'):                            # the model's art on land only; water is the plain sea texture
            img.save(f'{RUN}/outs/{k}_t{rnd}_raw.png', compress_level=1)
            img = coast_composite(t, img, *(tr0.get('window') or (None, None))); img.save(p, compress_level=1)
        if NO_REF and empty_input(k):                 # open land: quiet ground is the goal (it reads as "untouched"), and the real
            res['ok'] = (res['invented_water'] < 0.05 and res['lost_water'] < 0.35 and res['layout'] >= 0.45   # coast may nudge
                         and res['grass_built'] < 0.22 and res['sand_built'] < 0.22                           # water a little;
                         and res['water_untouched'] < 0.5 and res['sand_untouched'] < 0.5)                    # no made-up buildings
        if t.get('coast'):                            # judged on land against the base: the water is the plain sea texture
            from ai_checks import coast_compare, coast_rules
            cc = coast_compare(base_crop(t['x0'], t['y0'], T, T), img); res['coast'] = cc
            res = coast_rules(Image.open(tr0.get('input', f'{RUN}/inputs/{k}.png')), drawn, res, cc)
        res['ref_leak'] = ref_leak(img, leak_ref())
        if res['ref_leak'] > LEAK_MAX: res['ok'] = False
        res['score'] += 0.5 * res['ref_leak']
        return k, rnd, p, res
    lines = [l for l in raw.decode().splitlines() if l.strip()]
    with ThreadPoolExecutor(8) as ex:
        for k, rnd, p, res in ex.map(handle, lines):
            tr_ = tiles[k]['tries'][rnd]
            if p: tr_.update(path=p, check=res)
            else: tr_.update(error=res)
    for k in job['keys']:
        t = tiles[k]; last = t['tries'][-1]
        if t.get('force_redo') and last.get('check', {}).get('ok'): t.pop('force_redo')
        if last.get('check', {}).get('ok'): t['status'] = 'accepted'
        elif len(t['tries']) >= TRIES: t['status'] = 'done_best' if best(t) else 'failed'
    job['state'] = 'COLLECTED'
    idx = job.get('idx') or {k: job['rnd'] for k in job['keys']}
    ok = sum(1 for k in job['keys'] if tiles[k]['tries'][idx[k]].get('check', {}).get('ok'))
    log(f"collected {job['name']}: {len(lines)} results, {ok}/{len(job['keys'])} passed checks")
    if IMPORT:                                   # expansion runs keep only the extracted PNGs, not the raw downloads / uploads
        for f in (rp, job.get('file')):
            if f and os.path.exists(f): os.remove(f)

def drop_upload(c, job):
    """free Gemini file storage (20 GB cap) once a job no longer needs its input"""
    if not job.get('src'): return
    try: c.files.delete(name=job.pop('src'))
    except Exception as ex: log(f"could not delete input of {job['name']}: {str(ex)[:120]}")

def wait(st, quiet=False):
    c = client()
    while True:
        open_jobs = [j for j in st['jobs'] if j['state'] not in ('COLLECTED', 'DEAD')]
        if not open_jobs: return
        for job in open_jobs:
            try: j = c.batches.get(name=job['name']); s = j.state.name
            except Exception as ex: log(f"status check failed for {job['name']} ({str(ex)[:100]}), retrying"); continue
            if s != job['state']:
                job['state'] = s; jsave(f'{RUN}/state.json', st); log(f"{job['name']}: {s}")
            if s in ('JOB_STATE_SUCCEEDED', 'JOB_STATE_PARTIALLY_SUCCEEDED'):
                collect(st, job, j); drop_upload(c, job); jsave(f'{RUN}/state.json', st)
            elif s in ('JOB_STATE_FAILED', 'JOB_STATE_CANCELLED', 'JOB_STATE_EXPIRED'):
                log(f"{job['name']} ended {s}: {j.error}"); job['state'] = 'DEAD'
                idx = job.get('idx') or {k: job['rnd'] for k in job['keys']}
                for k in job['keys']: st['tiles'][k]['tries'][idx[k]]['error'] = s
                drop_upload(c, job); jsave(f'{RUN}/state.json', st)
        if quiet: return
        time.sleep(60)

def run(limit=None):
    st = jload(f'{RUN}/state.json')
    for pas in (0, 1):
        if pas == 1:
            for k, t in st['tiles'].items():
                if t['pas'] == 1 and (not ONLY or k in ONLY) and not os.path.exists(f'{RUN}/inputs/{k}.png'): pass2_input(k, t, st['tiles'])
            jsave(f'{RUN}/state.json', st); log('pass 2 inputs built')
        for rnd in range(TRIES):
            wait(st)
            n = submit(st, pas, rnd, limit)
            if n: log(f'pass {pas + 1} round {rnd + 1}: {n} tiles submitted')
            wait(st)
        left = [k for k, t in st['tiles'].items() if t['pas'] == pas and t['status'] == 'pending']
        if left and not (limit or ONLY): log(f'pass {pas + 1}: {len(left)} tiles still pending'); return
        if limit: log('sample run: stopping after pass 1'); return
    log('both passes complete')

# ---------------------------------------------------------------- stitch
def vseam(cost):
    H, W = cost.shape; M = cost.astype(np.float64).copy(); back = np.zeros((H, W), np.int8)
    for y in range(1, H):
        p = M[y - 1]; cand = np.vstack([np.r_[np.inf, p[:-1]], p, np.r_[p[1:], np.inf]])
        idx = cand.argmin(0); M[y] += cand[idx, np.arange(W)]; back[y] = idx - 1
    path = np.zeros(H, int); path[-1] = int(M[-1].argmin())
    for y in range(H - 1, 0, -1): path[y - 1] = path[y] + back[y, path[y]]
    return path

def stale_bands(tiles, thr=15.0):
    """a redrawn tile copied its neighbours' art into its border strips; a neighbour redrawn after that leaves the copy stale, and
    the stale band shows as a square patch. For each stale copy the current art takes the overlap ('deep') and the stale tile keeps
    only the part next to its centre ('yield'); both cut along the same seam, so nothing shows through. -> {(key, side): kind}"""
    n = 256; o = OV * n // T; opp = {'left': 'right', 'right': 'left', 'top': 'bottom', 'bottom': 'top'}
    mid = {'left': (np.s_[o:n - o, :o], np.s_[o:n - o, n - o:]), 'right': (np.s_[o:n - o, n - o:], np.s_[o:n - o, :o]),
           'top': (np.s_[:o, o:n - o], np.s_[n - o:, o:n - o]), 'bottom': (np.s_[n - o:, o:n - o], np.s_[:o, o:n - o])}
    @lru_cache(maxsize=6000)
    def art(k): return np.asarray(Image.open(chosen(tiles[k])['path']).resize((n, n), Image.BOX))
    def one(kt):
        k, t = kt; c = chosen(t)
        if not c or wave_of(t, c) < 1: return []
        sides = c['border'] if 'border' in c else (t.get('border') or []); ip = c.get('input', f'{RUN}/inputs/{k}.png')
        if not sides or not os.path.exists(ip): return []
        inp = np.asarray(Image.open(ip).convert('RGB').resize((n, n), Image.BOX)).astype(np.float32); res = []
        for side in sides:
            nk = f"{t['i'] + NEIGH[side][0]}_{t['j'] + NEIGH[side][1]}"
            if nk not in tiles or not chosen(tiles[nk]): continue
            mine, theirs = mid[side]
            if np.abs(inp[mine] - art(nk)[theirs].astype(np.float32)).mean() > thr: res.append((k, side, nk, opp[side]))
        return res
    with ThreadPoolExecutor(8) as ex: rel = [r for rs in ex.map(one, tiles.items()) for r in rs]
    pairs = {(k, s_) for k, s_, _, _ in rel}
    out = {}
    for k, s_, nk, os_ in rel:
        if (nk, os_) in pairs: continue                  # each holds a stale copy of the other: leave that seam alone
        out[(k, s_)] = 'yield'; out[(nk, os_)] = 'deep'
    log(f'stale borders: {len(rel)} stale copies, {sum(v == "yield" for v in out.values())} seams handed to the current art')
    return out

def seam_mask(k, t, tiles, bands=None):
    """alpha for a layered tile: 1 inside the min-difference seams cut through each neighbour's overlap strip"""
    me = np.asarray(Image.open(chosen(t)['path'])).astype(np.int16); N = T * UP; O = OV * UP
    alpha = np.ones((N, N), bool); cover = chosen(t).get('cover', [])
    for side, (di, dj, dst_box, src_box) in NEIGH.items():
        kind = 'deep' if side in cover else 'yield' if side in chosen(t).get('yield', []) else (bands or {}).get((k, side))   # 'yield' on a try: the neighbour's art takes that overlap (set by hand)
        lo, hi = (int(O * f) for f in {'deep': (0.04, 0.35), 'yield': (0.65, 0.96)}.get(kind, (0.12, 0.88)))
        nb = tiles.get(f"{t['i'] + di}_{t['j'] + dj}"); b = chosen(nb) if nb else None
        if not b: continue
        other = np.asarray(Image.open(b['path'])).astype(np.int16)
        sx0, sy0, sx1, sy1 = [v * UP for v in src_box]; dx0, dy0, dx1, dy1 = [v * UP for v in dst_box]
        diff = np.abs(me[dy0:dy1, dx0:dx1] - other[sy0:sy1, sx0:sx1]).sum(-1).astype(np.float32)
        diff = np.asarray(Image.fromarray(np.clip(diff / 3, 0, 255).astype(np.uint8)).filter(ImageFilter.BoxBlur(3))).astype(np.float32)
        if side in ('top', 'bottom'): diff = diff.T
        band = diff[:, lo:hi] if side in ('left', 'top') else diff[:, O - hi:O - lo]
        path = vseam(band) + (lo if side in ('left', 'top') else O - hi)
        cols = np.arange(O)[None, :]
        keep = cols >= path[:, None] if side in ('left', 'top') else cols < path[:, None]
        full = np.ones((N, N), bool)
        if side == 'left': full[:, :O] = keep
        elif side == 'right': full[:, N - O:] = keep
        elif side == 'top': full[:O, :] = keep.T
        else: full[N - O:, :] = keep.T
        alpha &= full
    m = Image.fromarray((alpha * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(3))
    if t.get('lm_own') or t.get('lm_nb'):            # a landmark is drawn once: its owner's art fills the disc, the others step aside
        a = np.asarray(m).astype(np.float32) / 255; yy, xx = np.mgrid[0:N, 0:N].astype(np.float32)
        for own, marks in ((True, t.get('lm_own', [])), (False, [m_[:3] for m_ in t.get('lm_nb', [])])):
            for x, y, r in marks:
                d = np.hypot(xx - (x - t['x0']) * UP, yy - (y - t['y0']) * UP); disc = np.clip((r * UP - d) / (48 * UP) + 0.5, 0, 1)
                a = np.maximum(a, disc) if own else np.minimum(a, 1 - disc)
        m = Image.fromarray((a * 255).round().astype(np.uint8))
    m.save(mask_path(k, t))

def mask_path(k, t):
    return f"{RUN}/masks/{k}_{t['tries'].index(chosen(t))}.png"

def match_neighbours(tiles, iters=400, lam=0.05):
    """per-tile RGB gains that make neighbouring tiles agree where they overlap (the Isometric SF colour correction)"""
    from ai_checks import is_water
    keys = [k for k, t in tiles.items() if chosen(t)]; idx = {k: n for n, k in enumerate(keys)}; o = OV * 256 // T
    with ThreadPoolExecutor(8) as ex:
        sm = dict(zip(keys, ex.map(lambda k: np.asarray(Image.open(chosen(tiles[k])['path']).resize((256, 256), Image.BOX)).astype(np.float32), keys)))
    I, J, D, Wt = [], [], [], []
    for k in keys:
        t = tiles[k]
        for di, dj in ((1, 0), (0, 1)):
            nb = f"{t['i'] + di}_{t['j'] + dj}"
            if nb not in sm: continue
            a, b = (sm[k][:, 256 - o:], sm[nb][:, :o]) if di else (sm[k][256 - o:, :], sm[nb][:o, :])
            m = ~(is_water(a) | is_water(b)) & (np.abs(a - OFFMAP).sum(-1) > 12) & (np.abs(b - OFFMAP).sum(-1) > 12)
            if m.sum() < 300: continue
            I.append(idx[k]); J.append(idx[nb]); D.append(np.log(b[m].mean(0) + 1) - np.log(a[m].mean(0) + 1)); Wt.append(min(m.sum(), 4000) / 4000)
    I, J, D, Wt = np.array(I), np.array(J), np.array(D), np.array(Wt)[:, None]
    g = np.zeros((len(keys), 3))
    for _ in range(iters):                        # Jacobi relaxation of  g_a - g_b = log(b) - log(a), pulled weakly towards 1
        num = np.zeros_like(g); den = np.full((len(keys), 1), lam)
        np.add.at(num, I, Wt * (g[J] + D)); np.add.at(den, I, Wt)
        np.add.at(num, J, Wt * (g[I] - D)); np.add.at(den, J, Wt)
        g = num / den
    log(f'colour matching: {len(I)} overlaps between {len(keys)} tiles')
    return {k: np.clip(np.exp(g[n]), 0.85, 1.15) for k, n in idx.items()}

def clashes(pct=94.0, floor=28.0):
    """mark force_redo on tiles whose land clashes with a neighbour in the overlap (sand against grey ground, two different
    pavements): after the stitch's own colour matching, compare 16 px block means of the two overlap strips; pairs above
    the pct percentile (and the floor) clash, and one tile of each pair is redrawn around the other by `redo`"""
    from ai_checks import is_water
    st = jload(f'{RUN}/state.json'); tiles = st['tiles']
    keys = [k for k, t in tiles.items() if chosen(t)]; o = OV * 256 // T
    with ThreadPoolExecutor(8) as ex:
        sm = dict(zip(keys, ex.map(lambda k: np.asarray(Image.open(chosen(tiles[k])['path']).resize((256, 256), Image.BOX)).astype(np.float32), keys)))
    gains = match_neighbours(tiles)
    def blocks(a): h, w = a.shape[:2]; return a[:h - h % 16, :w - w % 16].reshape(h // 16, 16, w // 16, 16, 3).mean((1, 3))
    pairs = []
    for k in keys:
        t = tiles[k]
        for di, dj in ((1, 0), (0, 1)):
            nb = f"{t['i'] + di}_{t['j'] + dj}"
            if nb not in sm: continue
            a, b = (sm[k][:, 256 - o:], sm[nb][:, :o]) if di else (sm[k][256 - o:, :], sm[nb][:o, :])
            land = blocks((~(is_water(a) | is_water(b))).astype(np.float32)[..., None].repeat(3, -1))[..., 0] > 0.9
            if land.sum() < 6: continue
            d = np.abs(blocks(a * gains[k]) - blocks(b * gains[nb])).sum(-1)[land]
            pairs.append((float(np.median(d)), k, nb))
    if not pairs: log('clashes: no land overlaps'); return
    cut = max(floor, float(np.percentile([p[0] for p in pairs], pct)))
    bad = [(sc, a, b) for sc, a, b in pairs if sc > cut]
    count = {}
    for _, a, b in bad: count[a] = count.get(a, 0) + 1; count[b] = count.get(b, 0) + 1
    mark = set()
    for _, a, b in bad:
        if any(x in mark for x in (a, b)): continue
        mark.add(max((a, b), key=lambda x: (count[x], tiles[x]['pas'] == 0)))   # the tile in more clashes; pass 1 on a tie
    for k in mark: tiles[k]['force_redo'] = True
    jsave(f'{RUN}/state.json', st)
    q = np.percentile([p[0] for p in pairs], [50, 90, 99]).round(1)
    log(f'clashes: {len(pairs)} land overlaps (median, 90th, 99th: {q.tolist()}), cut {cut:.1f}, {len(bad)} clash; '
        f'{len(mark)} tiles marked for redo (~${len(mark) * 1.5 * COST:.0f})')

def gblur(a, s):
    """gaussian blur of a small square float array (n, n[, c]), zero outside"""
    x = np.arange(a.shape[0], dtype=np.float32); G = np.exp(-(x[:, None] - x[None, :]) ** 2 / (2 * s * s)) / (np.sqrt(2 * np.pi) * s)
    return np.einsum('ij,jk...,lk->il...', G, a, G, optimize=True)

def level_tiles(tiles, low, LF=16):
    """tone levelling for layered tiles (AI_LEVEL): a redrawn tile whose sand or ground is a shade off its neighbours shows as a
    straight-edged rectangle along its seam cut. Measure the low-frequency difference to the art already under it along the cut
    (neighbours painted earlier), spread it along the seam and fade it into the tile over ~100 m, so the tile meets its
    neighbours in tone and keeps its own colour inside. low: chosen art at 1/LF scale, gains applied. Returns per-tile offsets."""
    n = T * UP // LF; corr = {}
    lay = sorted(((k, t) for k, t in tiles.items() if chosen(t) and wave_of(t, chosen(t)) >= 1 and k in low), key=lambda kt: wave_of(kt[1], chosen(kt[1])))
    o = OV * UP // LF                                    # a border strip's inner edge, in low-res px from the tile edge
    def inner(X, sides):
        """the model copies a pasted border strip faithfully but draws the centre a shade (or a ground type) off, leaving a
        straight step along the strip's inner edge: lift the centre to the strip's tone there, fading out over ~100 m"""
        C = np.zeros_like(X); taper = 0.5 * (1 + np.cos(np.pi * np.minimum(np.arange(n - o) / 24, 1)))
        for side in sides:
            Y = {'left': X, 'right': X[:, ::-1], 'top': X.transpose(1, 0, 2), 'bottom': X[::-1].transpose(1, 0, 2)}[side]
            d = Y[:, o - 6:o - 2].mean(1) - Y[:, o + 2:o + 6].mean(1)              # strip side minus centre side, along the edge
            w = np.exp(-(np.abs(d).mean(-1) / 35) ** 2); d = np.clip(d, -45, 45)
            g = np.exp(-(np.arange(-24, 25) ** 2) / (2 * 8 ** 2)); sm = lambda v: np.convolve(v, g, 'same')
            ds = np.stack([sm(d[:, c] * w) for c in range(3)], -1) / np.maximum(sm(w), 1e-6)[:, None]
            ds *= np.clip((sm(w) / sm(np.ones_like(w)) - 0.3) / 0.5, 0, 1)[:, None]      # mostly different content: leave it
            add = np.zeros_like(Y); add[:, o:] = ds[:, None, :] * taper[None, :, None]
            C += {'left': add, 'right': add[:, ::-1], 'top': add.transpose(1, 0, 2), 'bottom': add.transpose(1, 0, 2)[::-1]}[side]
        return C
    def one(kt):
        k, t = kt; w_me = wave_of(t, chosen(t)); c0 = chosen(t)
        sides = c0['border'] if 'border' in c0 else (t.get('border') or [])
        Ci = inner(low[k], sides) if sides else 0; X = low[k] + Ci
        a = np.asarray(Image.open(mask_path(k, t)).resize((n, n), Image.BOX)).astype(np.float32) / 255
        D = np.zeros((n, n, 3), np.float32); W = np.zeros((n, n), np.float32); out = np.zeros((n, n), bool)
        ring = np.clip(4 * a * (1 - a), 0, 1)
        for side, (di, dj, dst, src) in NEIGH.items():
            nk = f"{t['i'] + di}_{t['j'] + dj}"; nb = tiles.get(nk)
            if not nb or nk not in low or wave_of(nb, chosen(nb)) >= w_me: continue    # only art painted before this tile
            d = [v * n // T for v in dst]; s_ = [v * n // T for v in src]
            Y = low[nk] + corr.get(nk, 0)
            D[d[1]:d[3], d[0]:d[2]] = Y[s_[1]:s_[3], s_[0]:s_[2]] - X[d[1]:d[3], d[0]:d[2]]
            W[d[1]:d[3], d[0]:d[2]] = ring[d[1]:d[3], d[0]:d[2]]
            out[d[1]:d[3], d[0]:d[2]] |= a[d[1]:d[3], d[0]:d[2]] < 0.5
        if not out.any(): return k, (Ci.astype(np.float32) if sides else None)
        ring_den = gblur(W, 8); W *= np.exp(-(np.abs(D).mean(-1) / 35) ** 2); D = np.clip(D, -45, 45)
        num, den = gblur(D * W[..., None], 8), gblur(W, 8)
        Ds = num / np.maximum(den, 1e-6)[..., None]
        conf = np.clip(ring_den / 0.02, 0, 1) * np.clip((den / np.maximum(ring_den, 1e-6) - 0.3) / 0.5, 0, 1)
        inside = Image.fromarray(((~out) * 255).astype(np.uint8)); dist = np.zeros((n, n), np.float32)
        for _ in range(24): inside = inside.filter(ImageFilter.MinFilter(3)); dist += np.asarray(inside) > 0
        fall = 0.5 * (1 + np.cos(np.pi * np.minimum(dist / 24, 1)))
        return k, (Ds * (conf * fall)[..., None] + Ci).astype(np.float32)
    for w in sorted({wave_of(t, chosen(t)) for _, t in lay}):     # a wave's tiles never touch each other, so each wave runs at once
        with ThreadPoolExecutor(8) as ex:
            for k, c in ex.map(one, [kt for kt in lay if wave_of(kt[1], chosen(kt[1])) == w]):
                if c is not None: corr[k] = c
    log(f'tone levelling: {len(corr)} layered tiles, mean |offset| {np.mean([np.abs(c).mean() for c in corr.values()]):.2f}')
    return corr

def stitch():
    st = jload(f'{RUN}/state.json'); tiles = st['tiles']; short = set()
    if LOCAL:
        gone = [k for k, t in tiles.items() if chosen(t) and not os.path.exists(chosen(t)['path'])]
        for k in gone:
            t = tiles.pop(k)
            short |= {(cx, cy) for cx in range(t['x0'] * UP // 4096, (t['x0'] * UP + T * UP - 1) // 4096 + 1) for cy in range(t['y0'] * UP // 4096, (t['y0'] * UP + T * UP - 1) // 4096 + 1)}
        log(f'local stitch: {len(gone)} drawn tiles have no art on disk; the {len(short)} chunks they touch cannot be rebuilt')
    os.makedirs(f'{RUN}/masks', exist_ok=True); os.makedirs(f'{OUT}/chunks', exist_ok=True)
    layered = [(k, t) for k, t in tiles.items() if chosen(t) and wave_of(t, chosen(t)) >= 1]
    bands = stale_bands(tiles) if os.environ.get('AI_STALE') else {}
    with ThreadPoolExecutor(8) as ex:
        list(ex.map(lambda kt: seam_mask(kt[0], kt[1], tiles, bands) if not os.path.exists(mask_path(*kt)) else None, layered))
    log(f'{len(layered)} seam masks ready')
    from ai_checks import is_water
    LEVEL = bool(os.environ.get('AI_LEVEL')); low = {}
    def tone(t, k=None):
        a = np.asarray(Image.open(chosen(t)['path']).resize((256, 256), Image.BOX)).astype(np.float32); w = is_water(a)
        if LEVEL and k: low[k] = a.reshape(128, 2, 128, 2, 3).mean((1, 3))
        land, water = a[~w], a[w]
        return (land.mean(0) if len(land) > 2000 else None), (water.mean(0) if len(water) > 2000 else None)
    tones = {k: tone(t, k) for k, t in tiles.items() if chosen(t)}
    gains = {}
    for i, name in ((1, 'water'),):
        target = np.median(np.array([v[i] for v in tones.values() if v[i] is not None]), 0)
        for k, v in tones.items():
            gains.setdefault(k, [np.ones(3), np.ones(3)])[i] = np.clip(1 + 0.8 * (target / v[i] - 1), 0.82, 1.18) if v[i] is not None else np.ones(3)
        log(f'{name} tone target {target.round(1)}, gain spread {np.std([g[i] for g in gains.values()], 0).round(3)}')
    for k, g in match_neighbours(tiles).items(): gains[k][0] = g
    log(f"land: per-tile neighbour matching, gain spread {np.std([g[0] for g in gains.values()], 0).round(3)}")
    corr = {}
    if LEVEL:
        for k, a in low.items():
            w = is_water(a)[..., None]; low[k] = a * (gains[k][0] * (1 - w) + gains[k][1] * w)
        corr = level_tiles(tiles, low, LF=T * UP // 128); low.clear()
    def up(c): return np.stack([np.asarray(Image.fromarray(c[..., i]).resize((T * UP, T * UP), Image.BILINEAR)) for i in range(3)], -1)
    def load(k, t):
        img = np.asarray(Image.open(chosen(t)['path'])).astype(np.float32)
        w = np.asarray(Image.fromarray((is_water(img) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(6))).astype(np.float32)[..., None] / 255
        gl, gw = (g.astype(np.float32)[None, None, :] for g in gains[k])
        return img * (gl * (1 - w) + gw * w) + (up(corr[k]) if k in corr else 0)
    sea_tex = np.asarray(Image.open(f'{RUN}/sea_seamless.png')).astype(np.float32) if os.path.exists(f'{RUN}/sea_seamless.png') else None
    PLAIN = bool(os.environ.get('AI_PLAIN_WATER')) and sea_tex is not None
    GROUND = bool(os.environ.get('AI_GROUND')); GROUND_SAND, GROUND_GREY = (246, 206, 146), (212, 200, 186)
    rng_ = np.random.default_rng(7); lowres = rng_.random((64, 64)).astype(np.float32)        # tileable noise that wobbles the surf line
    nt = Image.fromarray((np.tile(lowres, (3, 3)) * 255).astype(np.uint8)).resize((3 * 2048, 3 * 2048), Image.BICUBIC).crop((2048, 2048, 4096, 4096))
    surf_noise = np.asarray(nt).astype(np.float32) / 255
    if PLAIN:
        # plain water (rc 2026-11-11: "keep water as simple as possible"): every tile drew its own sea, river and estuary water,
        # so water showed as rectangles in different blues, and stray sand or grey sat in the sea. Wherever the base has water
        # connected to the sea (sea, estuaries, backwaters, rivers that open into them) the stitch shows one plain texture:
        # waves at sea, a calm version inland. Tanks, ponds and lakes on their own keep their art.
        from ai_checks import coast_base_classes
        prev = Image.open(f'{BASE}/preview.png').convert('RGB'); pf = META['width'] / prev.width; pa = np.asarray(prev).astype(np.float32)
        pw = coast_base_classes(pa) == 0
        net = (np.abs(pa - np.array([63, 143, 184], np.float32)).sum(-1) < 22) & pw          # open sea beyond 90 m as the seed
        for _ in range(4000):
            g = net.copy(); g[1:] |= net[:-1]; g[:-1] |= net[1:]; g[:, 1:] |= net[:, :-1]; g[:, :-1] |= net[:, 1:]; g &= pw
            if (g == net).all(): break
            net = g
        yy_, xx_ = np.mgrid[0:net.shape[0], 0:net.shape[1]]
        for lat_, lon_, r_m in HARBOURS:              # working harbours keep the art's water, with its moored boats and quays
            hx, hy = (float(v) / pf for v in ll_to_px(META, lon_, lat_))
            net &= np.hypot(xx_ - hx, yy_ - hy) > r_m * META['scale'] / pf
        log(f'plain water: sea network covers {net.sum() / max(pw.sum(), 1):.0%} of the water in the base')
        net_im = Image.fromarray((net * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(3))
        t_ = sea_tex.copy(); lum = t_.mean(-1); med = np.median(t_.reshape(-1, 3), 0)
        calm_tex = np.where((lum > np.percentile(lum, 88))[..., None], med, t_)              # no whitecaps on rivers and backwaters
        calm_tex = np.asarray(Image.fromarray(calm_tex.clip(0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(1))).astype(np.float32)
    W, H, C = META['width'] * UP, META['height'] * UP, 4096
    N = T * UP; ramp = np.clip(np.minimum(np.arange(N), np.arange(N)[::-1]) / (OV * UP), 0.02, 1).astype(np.float32)
    feather = (ramp[:, None] * ramp[None, :])[..., None]
    # first-pass tiles sit in a checkerboard: diagonal neighbours overlap in a corner square and a linear cross-fade there shows
    # both drawings at once (a ghost gopuram). A steep feather hands each pixel to one tile with a narrow blend (2026-11-11).
    POW = float(os.environ.get('AI_FEATHER_POW', '1')); feather_lin = feather
    if POW != 1: feather = np.maximum(feather ** POW, 1e-6).astype(np.float32)
    # two-band blend: broad colour mixes over the wide linear feather (and a blurred seam mask), fine detail over the steep
    # feather (and the sharp mask), so tone differences fade softly while buildings never show twice (2026-11-11)
    TB = float(os.environ.get('AI_TWO_BAND', '0'))
    def split(img):
        lo = np.asarray(Image.fromarray(img.clip(0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(TB))).astype(np.float32)
        return lo, img - lo
    def one(key):
        cx, cy = key; X0, Y0 = cx * C, cy * C
        base = base_crop(X0 // UP, Y0 // UP, C // UP, C // UP).resize((C, C), Image.NEAREST)
        canvas = np.asarray(base).astype(np.float32); off = np.all(canvas == np.array(OFFMAP, np.float32), -1)
        acc = np.zeros((C, C, 3), np.float32); ws = np.zeros((C, C, 1), np.float32)
        near = by_chunk.get(key, [])
        def window(t):
            tx, ty = t['x0'] * UP - X0, t['y0'] * UP - Y0
            return (slice(max(0, ty), min(C, ty + N)), slice(max(0, tx), min(C, tx + N))), (slice(max(0, -ty), min(N, C - ty)), slice(max(0, -tx), min(N, C - tx)))
        if TB:
            lo, hi = split(canvas); acc_lo = np.zeros_like(acc); ws_lo = np.zeros_like(ws)
            for k, t in near:
                if wave_of(t, chosen(t)) != 0: continue
                dst, src = window(t); il, ih = split(load(k, t))
                acc_lo[dst] += il[src] * feather_lin[src]; ws_lo[dst] += feather_lin[src]
                acc[dst] += ih[src] * feather[src]; ws[dst] += feather[src]
            lo = np.where(ws_lo > 0, acc_lo / np.maximum(ws_lo, 1e-6), lo); hi = np.where(ws > 0, acc / np.maximum(ws, 1e-6), hi)
            del acc_lo, ws_lo
            for k, t in sorted(near, key=lambda kt: wave_of(kt[1], chosen(kt[1]))):
                if wave_of(t, chosen(t)) == 0: continue
                dst, src = window(t); il, ih = split(load(k, t)); m = Image.open(mask_path(k, t))
                a = (np.asarray(m).astype(np.float32) / 255)[..., None]
                aw = (np.asarray(m.filter(ImageFilter.GaussianBlur(TB))).astype(np.float32) / 255)[..., None]
                lo[dst] = lo[dst] * (1 - aw[src]) + il[src] * aw[src]; hi[dst] = hi[dst] * (1 - a[src]) + ih[src] * a[src]
            canvas = lo + hi; del lo, hi
        else:
            for k, t in near:
                if wave_of(t, chosen(t)) != 0: continue
                dst, src = window(t); img = load(k, t)
                acc[dst] += img[src] * feather[src]; ws[dst] += feather[src]
            canvas = np.where(ws > 0, acc / np.maximum(ws, 1e-6), canvas)
            for k, t in sorted(near, key=lambda kt: wave_of(kt[1], chosen(kt[1]))):
                if wave_of(t, chosen(t)) == 0: continue
                dst, src = window(t); img = load(k, t)
                a = (np.asarray(Image.open(mask_path(k, t))).astype(np.float32) / 255)[..., None]
                canvas[dst] = canvas[dst] * (1 - a[src]) + img[src] * a[src]
        if sea_tex is not None:   # one coherent texture for sea more than ~7 m offshore (harbour basins too), feathered into the AI foam line
            bsm = np.asarray(base.resize((C // 32, C // 32), Image.BOX)).astype(np.float32)   # 32 px cells average out wave lines
            deep = ((np.abs(bsm - np.array([63, 143, 184], np.float32)).sum(-1) < 22) |      # sea beyond 90 m
                    (np.abs(bsm - np.array([79, 158, 196], np.float32)).sum(-1) < 16) |      # 35-90 m
                    (np.abs(bsm - np.array([102, 179, 207], np.float32)).sum(-1) < 16)).astype(np.uint8) * 255   # 7-35 m: the AI keeps only the foam line
            closed = Image.fromarray(deep).filter(ImageFilter.MaxFilter(3))                  # close the speckle wave lines leave
            dm = closed.filter(ImageFilter.MinFilter(7)).filter(ImageFilter.GaussianBlur(2)).resize((C, C), Image.BILINEAR)   # pull back from the shore
            m = (np.asarray(dm).astype(np.float32) / 255)[..., None]
            if os.environ.get('AI_SEA_ON_WATER') and m.max() > 0:   # keep what the AI drew on the water (piers, sheds, boats) solid
                r_, g_, b_ = canvas[..., 0], canvas[..., 1], canvas[..., 2]
                sealike = (is_water(canvas) | ((b_ - r_ > 22) & (b_ >= g_) & (b_ > 40) & (r_ < 90)) # dark navy wave shadows are water too
                           | ((g_ - r_ > 12) & (b_ - r_ > -5) & (r_ > 110))                        # pale shallows the AI drew offshore
                           | (canvas.min(-1) > 205))                                                # and foam
                aw = Image.fromarray((sealike * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.MinFilter(13)).filter(ImageFilter.GaussianBlur(3))   # foam lines count as water; anything bigger stays
                m = m * (np.asarray(aw).astype(np.float32) / 255)[..., None]
                if os.environ.get('AI_COAST'):
                    # the base map's coastline wins (2026-11-11): tiles read the pale shallows as beach and each put the shore somewhere
                    # else, so sand blocks with straight tile edges stood out in the sea. Per 4 m cell: where the base has sea and the
                    # art's mean colour is sand or bare ground, it goes back to sea, with whatever stands on it (crowds, stalls).
                    # One or two cells alone are left (a boat's deck); boats on real water are untouched.
                    cm = np.asarray(Image.fromarray(canvas.clip(0, 255).astype(np.uint8)).resize((C // 32, C // 32), Image.BOX)).astype(np.float32)
                    cr, cg, cb = cm[..., 0], cm[..., 1], cm[..., 2]
                    landlike = (((cr > 150) & (cg > 110) & (cr - cb > 35) & (cg - cb > 8))                           # sand: dry, wet, crowded
                                | ((cm.min(-1) > 150) & (np.abs(cb - cr) < 18) & (np.abs(cg - cr) < 18)))           # grey ground, pale flats
                    s2 = np.asarray(closed.filter(ImageFilter.MinFilter(3))) > 0                    # one cell in from where the sea bands start
                    f0 = Image.fromarray(((landlike & s2) * 255).astype(np.uint8))
                    many = np.asarray(f0.filter(ImageFilter.BoxBlur(1))) > 255 * 2.5 / 9             # 3 of the 9 cells around: strips stay, a lone deck goes
                    f = Image.fromarray(((np.asarray(f0) > 0) & many).astype(np.uint8) * 255)
                    f = (np.asarray(f.filter(ImageFilter.MaxFilter(9))) > 0) & s2                   # grow 16 m over what stands on that sand
                    fm = Image.fromarray((f * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.7)).resize((C, C), Image.BILINEAR)
                    m = np.maximum(m, (np.asarray(fm).astype(np.float32) / 255)[..., None])
            if m.max() > 0:
                n = sea_tex.shape[0]; ys, xs = (np.arange(C) + Y0) % n, (np.arange(C) + X0) % n
                canvas = canvas * (1 - m) + sea_tex[ys][:, xs] * m
        if PLAIN or GROUND:
            from ai_checks import coast_base_classes
            P = 64; bx0, by0, bs = X0 // UP, Y0 // UP, C // UP                       # base read with a margin so filters agree across chunks
            bp = np.asarray(base_crop(bx0 - P, by0 - P, bs + 2 * P, bs + 2 * P)).astype(np.float32); cls = coast_base_classes(bp)
            def up(m, blur=0):                                                       # padded base-res mask -> chunk-res float 0..1
                im = Image.fromarray((np.clip(m, 0, 1) * 255).astype(np.uint8)).crop((P, P, P + bs, P + bs)).resize((C, C), Image.BILINEAR)
                if blur: im = im.filter(ImageFilter.GaussianBlur(blur))
                return np.asarray(im).astype(np.float32) / 255
            def closed(m, k=5): return np.asarray(Image.fromarray((m * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(k)).filter(ImageFilter.MinFilter(k))) > 0
        if GROUND:
            # open ground follows the base (2026-11-13): tiles disagreed on sand vs grey ground, invented paving on beaches and gave
            # every tile its own sand tone. Where the base is beach sand, ground-like art (sand or grey) takes one sand colour;
            # where the base is bare ground, it takes one grey-beige; the art's own light and shade is kept. Buildings, roads,
            # trees, people and stalls are not ground-like and stay as drawn.
            near = lambda c, tol: np.abs(bp - np.array(c, np.float32)).sum(-1) < tol
            sand_b = closed((cls == 1) | near((239, 223, 174), 24) | near((226, 206, 154), 24) | near((216, 192, 136), 24) | near((200, 176, 120), 24))
            grey_b = closed(near((219, 213, 199), 16) | near((217, 209, 191), 16)) & ~sand_b
            r_, g_, b_ = canvas[..., 0], canvas[..., 1], canvas[..., 2]; lum = (r_ + g_ + b_) / 3
            sandlike = (r_ > 150) & (r_ - b_ > 35) & (r_ - b_ < 140) & (g_ > r_ * 0.7) & (g_ < r_ * 0.97)
            greylike = (canvas.min(-1) > 140) & (canvas.max(-1) - canvas.min(-1) < 45) & ~sandlike
            for base_m, tgt, swap, same in ((sand_b, GROUND_SAND, greylike, sandlike), (grey_b, GROUND_GREY, sandlike, greylike)):
                bm = up(base_m, 2)
                if bm.max() <= 0: continue
                t3 = np.array(tgt, np.float32); tl = t3.mean()
                w = bm * np.asarray(Image.fromarray(((swap * 1.0 + same * 0.7) * 255).clip(0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(1))).astype(np.float32) / 255
                canvas += (np.clip(lum / tl, 0.55, 1.08)[..., None] * t3 - canvas) * w[..., None]
            del sandlike, greylike, lum
        if PLAIN:
            netc = np.asarray(net_im.transform((bs + 2 * P,) * 2, Image.EXTENT, ((bx0 - P) / pf, (by0 - P) / pf, (bx0 + bs + P) / pf, (by0 + bs + P) / pf), Image.NEAREST)) > 0
            wat = closed((cls == 0) & netc, 11) & (cls != 1)                         # close the base's wave dashes and swimmers, never over beach
            if wat.any():
                seaband = (np.abs(bp - np.array([63, 143, 184], np.float32)).sum(-1) < 22) | (np.abs(bp - np.array([79, 158, 196], np.float32)).sum(-1) < 16) \
                          | (np.abs(bp - np.array([102, 179, 207], np.float32)).sum(-1) < 16)     # not (94,168,200): rivers and estuaries share it
                seaw = closed(seaband, 11) & wat
                mw = up(np.asarray(Image.fromarray((wat * 255).astype(np.uint8)).filter(ImageFilter.MinFilter(3))) > 0, 3)[..., None]
                ms = up(np.asarray(Image.fromarray((seaw * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(12))) / 255.0)[..., None]
                n_ = sea_tex.shape[0]; ys, xs = (np.arange(C) + Y0) % n_, (np.arange(C) + X0) % n_
                wtex = sea_tex[ys][:, xs] * ms + calm_tex[ys][:, xs] * (1 - ms)
                if seaw.any():                                                       # one surf line along the open-sea shore, the same everywhere
                    prox = np.asarray(Image.fromarray(((~wat) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(16))).astype(np.float32) / 255
                    prox = up(prox * seaw) ; nz = surf_noise[ys][:, xs]; f = prox + (nz - 0.5) * 0.10
                    tint = (np.clip((prox - 0.02) / 0.38, 0, 1) ** 1.3 * 0.6)[..., None]
                    wtex = wtex * (1 - tint) + np.array([92, 168, 184], np.float32) * tint
                    foam = np.clip(1 - np.abs(f - 0.40) / 0.045, 0, 1) * 0.9 + np.clip(1 - np.abs(f - 0.20) / 0.03, 0, 1) * 0.45 * (nz > 0.5)
                    foam = np.clip(foam, 0, 0.9)[..., None]
                    wtex = wtex * (1 - foam) + np.array([240, 246, 246], np.float32) * foam
                canvas = canvas * (1 - mw) + wtex * mw
        canvas[off] = OFFMAP
        Image.fromarray(canvas.clip(0, 255).astype(np.uint8)).save(f'{OUT}/chunks/{cx}_{cy}.png', compress_level=1)
        return key
    by_chunk = {}
    for k, t in tiles.items():
        if not chosen(t): continue
        for cx in range(t['x0'] * UP // C, (t['x0'] * UP + N - 1) // C + 1):
            for cy in range(t['y0'] * UP // C, (t['y0'] * UP + N - 1) // C + 1): by_chunk.setdefault((cx, cy), []).append((k, t))
    keys = sorted({(cx, cy) for bx, by in ((int(a), int(b)) for a, b in (os.path.basename(f)[:-4].split('_') for f in os.listdir(f'{BASE}/chunks')))
                   for cx in range(bx * META['chunk'] * UP // C, ((bx + 1) * META['chunk'] * UP - 1) // C + 1)
                   for cy in range(by * META['chunk'] * UP // C, ((by + 1) * META['chunk'] * UP - 1) // C + 1)})
    if os.environ.get('AI_SEA_RING'):                  # open sea next to the AI's coast: no tiles were drawn there (status 'sea'), so the
        def wet(k):                                    # flat procedural sea showed as squares beside the AI's textured sea (2026-11-11)
            b = np.asarray(base_crop(k[0] * C // UP, k[1] * C // UP, C // UP, C // UP).resize((64, 64), Image.BOX)).astype(np.float32)
            return float((np.abs(b - np.array([63, 143, 184], np.float32)).sum(-1) < 22).mean()) > 0.3
        ring = {(cx + dx, cy + dy) for cx, cy in by_chunk for dx in (-1, 0, 1) for dy in (-1, 0, 1)} & set(keys) - set(by_chunk)
        sea_only = sorted(k for k in ring if wet(k)); log(f'{len(sea_only)} open-sea chunks beside the AI coast get the sea texture')
    else: sea_only = []
    keys = [k for k in keys if k in by_chunk] + sea_only   # where the AI drew (plus that open sea); the ring lives in the procedural layer
    if ONLY: keys = sorted(k for k in keys if any(kt[0] in ONLY for kt in by_chunk.get(k, [])) or (k in sea_only and any(
        kt[0] in ONLY for dx in (-1, 0, 1) for dy in (-1, 0, 1) for kt in by_chunk.get((k[0] + dx, k[1] + dy), []))))   # a sample: its chunks
    if os.environ.get('AI_CHUNKS'):                    # re-stitch only these chunks ("cx_cy" per line), e.g. the coast after a sea-rule change
        want = set(open(os.environ['AI_CHUNKS']).read().split()); keys = [k for k in keys if f'{k[0]}_{k[1]}' in want]
    if short: log(f'local stitch: skipping {sum(k in short for k in keys)} asked-for chunks that need cleared art'); keys = [k for k in keys if k not in short]
    log(f'{len(keys)} output chunks with content')
    with ThreadPoolExecutor(6) as ex:
        for n, _ in enumerate(ex.map(one, keys), 1):
            if n % 50 == 0: log(f'stitched {n}/{len(keys)} chunks')
    places = [dict(p, x=p['x'] * UP, y=p['y'] * UP) for p in META['places']]
    jsave(f'{OUT}/meta.json', dict(width=W, height=H, chunk=C, ncx=math.ceil(W / C), ncy=math.ceil(H / C), scale=META['scale'] * UP,
                                   origin=[o * UP for o in META['origin']], view=META.get('view', 'ne'), bbox=META['bbox'], places=places))
    log('stitch complete')

def coast_window(t, limits=(0.15, 0.25)):
    """Gemini keeps the shore where it is only when a tile is mostly land (base-only tiles: 0% moved below 15% sea, ~80% above
    70%). For a coastal tile, find the nearest window of tile size, slid inland in 64 px steps, whose sea share is under the
    limit while it still holds at least 97% of this tile's land. -> (wx0, wy0) or None (keep the tile's own window)"""
    from ai_checks import coast_base_classes
    R = 768; big = base_crop(t['x0'] - R, t['y0'] - R, T + 2 * R, T + 2 * R)
    a = np.asarray(big.resize(((T + 2 * R) // 8,) * 2, Image.BOX)).astype(np.float32)
    W = coast_base_classes(a) == 0; off = np.abs(a - np.array(OFFMAP, np.float32)).sum(-1) < 8
    g0, n = R // 8, T // 8; land = ~W[g0:g0 + n, g0:g0 + n] & ~off[g0:g0 + n, g0:g0 + n]
    if W[g0:g0 + n, g0:g0 + n].mean() <= limits[0] or land.sum() < 20: return None
    for lim in limits:
        best = None
        for dy in range(-R, R + 1, 64):
            for dx in range(-R, R + 1, 64):
                y, x = g0 + dy // 8, g0 + dx // 8; win = W[y:y + n, x:x + n]
                if win.mean() > lim or off[y:y + n, x:x + n].mean() > 0.02: continue
                ys, xs = max(0, dy // 8), max(0, dx // 8); ye, xe = min(n, n + dy // 8), min(n, n + dx // 8)     # tile cells inside the window
                cov = land[ys:ye, xs:xe].sum() / land.sum() if ye > ys and xe > xs else 0
                if cov >= 0.97 and (best is None or abs(dx) + abs(dy) < abs(best[0]) + abs(best[1])): best = (dx, dy)
        if best: return t['x0'] + best[0], t['y0'] + best[1]
    return None

def sea_patch(x0, y0, size):
    """the stitch's sea texture for a square at base px (x0, y0), at output scale"""
    tex = np.asarray(Image.open(f'{RUN}/sea_seamless.png').convert('RGB')); n_ = tex.shape[0]
    ys, xs = (y0 * UP + np.arange(size * UP)) % n_, (x0 * UP + np.arange(size * UP)) % n_
    return tex[ys][:, xs]

def coast_composite(t, art, wx0=None, wy0=None):
    """a coast tile's final art. The model's art (from the tile itself, or from a window drawn further inland) is used on land;
    wherever the base has water the plain sea texture shows (rc: keep water as simple as possible), with the model's surf kept
    in a thin band along the shore. The window's own edges fade over 64 px where they cut through the tile."""
    from ai_checks import coast_base_classes
    N, r = T * UP, 64 * UP; sea = sea_patch(t['x0'], t['y0'], T).astype(np.float32); out = sea.copy()
    wx0, wy0 = (t['x0'], t['y0']) if wx0 is None else (wx0, wy0)
    w = np.asarray(art.convert('RGB').resize((N, N), Image.LANCZOS)).astype(np.float32)
    ox, oy = (wx0 - t['x0']) * UP, (wy0 - t['y0']) * UP
    ys0, xs0, ys1, xs1 = max(0, oy), max(0, ox), min(N, oy + N), min(N, ox + N)
    ea = np.ones((ys1 - ys0, xs1 - xs0), np.float32)
    if oy > 0: ea[:r, :] *= np.linspace(0, 1, r)[:, None]          # the window's top edge lies inside the tile
    if oy < 0: ea[-r:, :] *= np.linspace(1, 0, r)[:, None]         # its bottom edge lies inside the tile
    if ox > 0: ea[:, :r] *= np.linspace(0, 1, r)[None, :]
    if ox < 0: ea[:, -r:] *= np.linspace(1, 0, r)[None, :]
    out[ys0:ys1, xs0:xs1] = sea[ys0:ys1, xs0:xs1] * (1 - ea[..., None]) + w[ys0 - oy:ys1 - oy, xs0 - ox:xs1 - ox] * ea[..., None]
    water = coast_base_classes(np.asarray(base_crop(t['x0'], t['y0'], T, T)).astype(np.float32)) == 0
    m = Image.fromarray((water * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(11)).filter(ImageFilter.MinFilter(11))   # wave dashes, swimmers
    m = Image.fromarray(((np.asarray(m) > 0) & (coast_base_classes(np.asarray(base_crop(t['x0'], t['y0'], T, T)).astype(np.float32)) != 1)).astype(np.uint8) * 255)
    m = m.filter(ImageFilter.MinFilter(9))                                                          # keep ~4 px (2 m) of surf
    m = np.asarray(m.resize((N, N), Image.BILINEAR).filter(ImageFilter.GaussianBlur(6))).astype(np.float32)[..., None] / 255
    return Image.fromarray((out * (1 - m) + sea * m).clip(0, 255).astype(np.uint8))

def border_input(k, t, tiles, path):
    """procedural tile with finished neighbour art pasted into its border strips, skipping strips that are placeholders"""
    from ai_checks import surface_lazy, strip_copies_ref
    if t.get('coast'):
        w = coast_window(t)
        if w:
            wx0, wy0 = w; inp = base_crop(wx0, wy0, T, T)
            from ai_checks import coast_base_classes
            water = Image.fromarray(((coast_base_classes(np.asarray(inp).astype(np.float32)) == 0) * 255).astype(np.uint8))
            inp.paste(Image.fromarray(sea_patch(wx0, wy0, T)).resize((T, T), Image.BOX), (0, 0), water)
            inp.save(path); t['_cover'] = []; t['_window'] = [wx0, wy0]; return []
    inp = base_crop(t['x0'], t['y0'], T, T); base = inp.copy(); border = []; cover = []
    if t.get('no_border'): inp.save(path); t['_cover'] = []; return []   # drawn fresh: neighbours that disagree pass nothing on
    ref = leak_ref().resize((T, T), Image.LANCZOS)
    for side, (di, dj, dst_box, src_box) in NEIGH.items():
        nb = tiles.get(f"{t['i'] + di}_{t['j'] + dj}"); b = chosen(nb) if nb else None
        if b and NEW_BASE and nb.get('new_base') and nb.get('force_redo'): cover.append(side); continue   # its art shows the old base: draw fresh, cover it
        if not b or (nb.get('leak') and nb.get('force_redo')): continue          # don't pass a pasted reference on
        if f"{t['i'] + di}_{t['j'] + dj}" in t.get('lm_skip', []): cover.append(side); continue   # holds a stray landmark copy
        strip = Image.open(b['path']).resize((T, T), Image.LANCZOS).crop(src_box)
        if any(v is not None and v > 0.5 for v in surface_lazy(base.crop(dst_box), strip)): continue
        if strip_copies_ref(strip, ref.crop(dst_box)): cover.append(side); continue   # an inherited copy of the reference: draw fresh, cover it
        if t.get('coast'):
            from ai_checks import coast_compare
            cc = coast_compare(base.crop(dst_box), strip, n=64)
            if cc['geo'] > COAST_STRIP or (cc['beach_kept'] is not None and cc['beach_kept'] < COAST_BEACH):
                cover.append(side); continue                                          # its shore or beach is off the base: draw fresh
        x0, y0, x1, y1 = dst_box
        if any(x0 - r / 2 <= x - t['x0'] <= x1 + r / 2 and y0 - r / 2 <= y - t['y0'] <= y1 + r / 2 for x, y, r in t.get('lm_own', [])):
            cover.append(side); continue                                              # a neighbour's copy of this tile's landmark
        inp.paste(strip, dst_box[:2]); border.append(side)
    if t.get('coast') and os.path.exists(f'{RUN}/sea_seamless.png'):
        # the model reads the base's pale shallow bands as beach and moves the shore, but keeps finished art faithfully: show
        # it finished sea (the stitch's own texture, same coordinates) wherever the base has water, outside the kept strips
        from ai_checks import coast_base_classes
        water = coast_base_classes(np.asarray(base).astype(np.float32)) == 0
        keep = np.zeros((T, T), bool)
        for side in border:
            x0_, y0_, x1_, y1_ = NEIGH[side][2]; keep[y0_:y1_, x0_:x1_] = True
        tex = np.asarray(Image.open(f'{RUN}/sea_seamless.png').convert('RGB')); n_ = tex.shape[0]
        ys, xs = (t['y0'] * UP + np.arange(T * UP)) % n_, (t['x0'] * UP + np.arange(T * UP)) % n_
        sea = Image.fromarray(tex[ys][:, xs]).resize((T, T), Image.BOX)
        m = Image.fromarray(((water & ~keep) * 255).astype(np.uint8))
        inp.paste(sea, (0, 0), m); t['_seafill'] = float((water & ~keep).mean())
    inp.save(path); t['_cover'] = cover; return border

def redo(attempts=3, waves=((2, 0), (3, 1)), prefer=False):
    st = jload(f'{RUN}/state.json'); tiles = st['tiles']; c = None if DRY else client()
    for wave, pas in waves:
        for a in range(attempts):
            if not DRY: wait(st)
            keys = [k for k, t in sorted(tiles.items()) if (t['pas'] == pas if isinstance(pas, int) else k in pas) and chosen(t) and not t.get('imported') and (not chosen(t)['check']['ok'] or t.get('force_redo'))
                    and sum(1 for x in t['tries'] if x.get('wave') == wave) == a]
            if ONLY: keys = [k for k in keys if k in ONLY]
            if not keys: break
            log(f'redo wave {wave} attempt {a + 1}: {len(keys)} tiles')
            for n, s0 in enumerate(range(0, len(keys), JOB_MAX)):
                part = keys[s0:s0 + JOB_MAX]; path = f'{RUN}/batch_w{wave}_a{a + 1}_{n}.jsonl'; idx = {}
                if over_cap(st, len(part)): return
                with open(path, 'w') as fh:
                    for k in part:
                        t = tiles[k]; ip = f'{RUN}/inputs/{k}_w{wave}a{a}.png'; border = border_input(k, t, tiles, ip)
                        idx[k] = len(t['tries']); t['tries'].append(dict(wave=wave, input=ip, border=border, cover=t.pop('_cover', []), **({'window': t.pop('_window')} if t.get('_window') else {}), **({'prefer': True} if prefer else {})))
                        fh.write(request_line(f'{k}|{idx[k]}', k, t, inp=ip, border=border) + '\n')
                if DRY: log(f'dry run: {path} ready ({os.path.getsize(path) / 1e6:.0f} MB, {len(part)} requests, ~${len(part) * COST:.2f}); not uploaded'); continue
                log(f'uploading {path} ({os.path.getsize(path) / 1e6:.0f} MB, {len(part)} tiles)')
                f = upload(c, path)
                job = c.batches.create(model=MODEL, src=f.name, config={'display_name': f'chennai-w{wave}-a{a + 1}-{n}'})
                for k in part: tiles[k]['tries'][idx[k]]['job'] = job.name
                st['jobs'].append(dict(name=job.name, pas=pas if isinstance(pas, int) else -1, rnd=None, idx=idx, keys=part, state='SUBMITTED', file=path, src=f.name))
                jsave(f'{RUN}/state.json', st); log(f'submitted {job.name} with {len(part)} tiles')
            if DRY: break                                   # a second attempt needs the results of the first
            wait(st)
    if DRY: log(f'dry run complete: first attempts would cost ~${spent(st):.2f} against a cap of ${CAP:.0f}; state not saved'); return
    left = sum(1 for t in tiles.values() if chosen(t) and not chosen(t)['check']['ok'])
    log(f'redo complete, {left} tiles still below the bar (best attempt kept)')

def full_surface_check():
    """flag tiles whose chosen art leaves placeholder sand or water anywhere in the tile (borders included)"""
    from ai_checks import surface_lazy
    st = jload(f'{RUN}/state.json'); tiles = st['tiles']
    def one(kt):
        k, t = kt; c = chosen(t)
        if not c: return k, (None, None)
        return k, surface_lazy(base_crop(t['x0'], t['y0'], T, T), Image.open(c['path']))
    with ThreadPoolExecutor(8) as ex: res = dict(ex.map(one, tiles.items()))
    flagged = [k for k, (sa, wa) in res.items() if (sa or 0) > 0.5 or (wa or 0) > 0.5]
    for k in flagged: tiles[k]['force_redo'] = True
    jsave(f'{RUN}/state.json', st); log(f'full surface check: {len(flagged)} tiles flagged for placeholder sand or water')
    return flagged

def recheck():
    """re-score every finished try with the current checks and refresh tile status"""
    st = jload(f'{RUN}/state.json'); n = flipped = 0
    for k, t in st['tiles'].items():
        for tr_ in t['tries']:
            if tr_.get('path'):
                was = tr_.get('check', {}).get('ok')
                tr_['check'] = check(Image.open(tr_.get('input', f'{RUN}/inputs/{k}.png')), Image.open(tr_['path']),
                                     centre_only=bool(tr_.get('border', t.get('border') if t['pas'] else None))); n += 1
                flipped += (not was) and tr_['check']['ok']
        if t['tries'] and any(x.get('check', {}).get('ok') for x in t['tries']): t['status'] = 'accepted'
        elif len(t['tries']) >= TRIES: t['status'] = 'done_best' if best(t) else 'failed'
        elif t['tries'] and all(x.get('path') or x.get('error') for x in t['tries']): t['status'] = 'pending'
    jsave(f'{RUN}/state.json', st); log(f'rechecked {n} results, {flipped} now pass')

def status():
    st = jload(f'{RUN}/state.json')
    from collections import Counter
    print(Counter((('pass %d' % (t['pas'] + 1)), t['status'], len(t['tries'])) for t in st['tiles'].values()))
    for j in st['jobs']: print(j['name'], j['state'], f"pass {j['pas'] + 1} round {j['rnd'] + 1}" if j['rnd'] is not None else 'redo', len(j['keys']))

# ---------------------------------------------------------------- regrade (2026-11-14)
def regrade_ctx():
    """shared inputs for regrade(): textures and the map of water that gets one plain texture: everything connected to the open
    sea, plus any water body wider than ~200 m (backwaters, lakes). Temple tanks and ponds keep their art."""
    from ai_checks import coast_base_classes
    sea_tex = np.asarray(Image.open(f'{RUN}/sea_seamless.png').convert('RGB')).astype(np.float32)
    lum = sea_tex.mean(-1); med = np.median(sea_tex.reshape(-1, 3), 0)
    calm = np.where((lum > np.percentile(lum, 88))[..., None], med, sea_tex)
    calm = np.asarray(Image.fromarray(calm.clip(0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(1))).astype(np.float32)
    rng = np.random.default_rng(7); low = rng.random((64, 64)).astype(np.float32)
    nt = Image.fromarray((np.tile(low, (3, 3)) * 255).astype(np.uint8)).resize((3 * 2048, 3 * 2048), Image.BICUBIC).crop((2048, 2048, 4096, 4096))
    prev = Image.open(f'{BASE}/preview.png').convert('RGB'); pf = META['width'] / prev.width; pa = np.asarray(prev).astype(np.float32)
    pw = coast_base_classes(pa) == 0
    net = (np.abs(pa - np.array([63, 143, 184], np.float32)).sum(-1) < 22) & pw                    # open sea beyond 90 m
    net |= np.asarray(Image.fromarray((pw * 255).astype(np.uint8)).filter(ImageFilter.MinFilter(7))) > 0   # cores of wide water bodies
    if os.environ.get('AI_WATER_ALL'): net |= pw      # every water body the overview shows, ponds too (the expansion: tiles of one pond drew different water, calm beside surf)
    for _ in range(4000):
        g = net.copy(); g[1:] |= net[:-1]; g[:-1] |= net[1:]; g[:, 1:] |= net[:, :-1]; g[:, :-1] |= net[:, 1:]; g &= pw
        if (g == net).all(): break
        net = g
    log(f'regrade: plain water covers {net.sum() / max(pw.sum(), 1):.0%} of the water in the base')
    return dict(sea=sea_tex, calm=calm, noise=np.asarray(nt).astype(np.float32) / 255, pf=pf,
                net=Image.fromarray((net * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(3)))

def regrade(canvas, X0, Y0, ctx, C=4096):
    """the finishing rules on one stitched chunk (float RGB, output px), safe to apply again:
    ground: where the base is beach sand or bare ground, ground-like art takes that surface's one colour and an even tone (the
            art's fine texture is kept, tile-to-tile brightness differences are not); buildings, roads, trees and people stay.
    water:  plain texture on the water in ctx['net']: waves and one surf line at sea, calm inland."""
    from ai_checks import coast_base_classes
    P = 64; bx0, by0, bs = X0 // UP, Y0 // UP, C // UP
    bp = np.asarray(base_crop(bx0 - P, by0 - P, bs + 2 * P, bs + 2 * P)).astype(np.float32); cls = coast_base_classes(bp)
    offm = np.asarray(Image.fromarray((np.all(bp == np.array(OFFMAP, np.float32), -1) * 255).astype(np.uint8)).crop((P, P, P + bs, P + bs)).resize((C, C), Image.NEAREST)) > 0
    def up(m, blur=0):
        im = Image.fromarray((np.clip(m, 0, 1) * 255).astype(np.uint8)).crop((P, P, P + bs, P + bs)).resize((C, C), Image.BILINEAR)
        if blur: im = im.filter(ImageFilter.GaussianBlur(blur))
        return np.asarray(im).astype(np.float32) / 255
    def closed(m, k=5): return np.asarray(Image.fromarray((m * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(k)).filter(ImageFilter.MinFilter(k))) > 0
    def gb(a, r): return np.asarray(Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(r))).astype(np.float32)
    near = lambda c, tol: np.abs(bp - np.array(c, np.float32)).sum(-1) < tol
    sand_b = closed((cls == 1) | near((239, 223, 174), 24) | near((226, 206, 154), 24) | near((216, 192, 136), 24) | near((200, 176, 120), 24))
    grey_b = closed(near((219, 213, 199), 16) | near((217, 209, 191), 16)) & ~sand_b
    r_, g_, b_ = canvas[..., 0], canvas[..., 1], canvas[..., 2]; lum = (r_ + g_ + b_) / 3
    sandlike = (r_ > 150) & (r_ - b_ > 35) & (r_ - b_ < 140) & (g_ > r_ * 0.7) & (g_ < r_ * 0.97)
    greylike = (canvas.min(-1) > 140) & (canvas.max(-1) - canvas.min(-1) < 45) & ~sandlike
    for base_m, tgt, swap, same in ((sand_b, (246, 206, 146), greylike, sandlike), (grey_b, (212, 200, 186), sandlike, greylike)):
        bm = up(base_m, 2)
        if bm.max() <= 0: continue
        w = bm * gb((swap * 1.0 + same * 1.0) * 255, 1) / 255
        ref = gb(lum * w, 40) / np.maximum(gb(w * 255, 40) / 255, 0.02)                              # the local ground tone
        ratio = np.clip(lum / np.maximum(ref, 1), 0.80, 1.12)                                       # fine texture relative to it
        canvas = canvas + (ratio[..., None] * np.array(tgt, np.float32) - canvas) * w[..., None]
    pf = ctx['pf']
    netc = np.asarray(ctx['net'].transform((bs + 2 * P,) * 2, Image.EXTENT, ((bx0 - P) / pf, (by0 - P) / pf, (bx0 + bs + P) / pf, (by0 + bs + P) / pf), Image.NEAREST)) > 0
    wat = closed((cls == 0) & netc, 11) & (cls != 1)
    if wat.any():
        seaband = (np.abs(bp - np.array([63, 143, 184], np.float32)).sum(-1) < 22) | (np.abs(bp - np.array([79, 158, 196], np.float32)).sum(-1) < 16) \
                  | (np.abs(bp - np.array([102, 179, 207], np.float32)).sum(-1) < 16)
        seaw = closed(seaband, 11) & wat
        mw = up(np.asarray(Image.fromarray((wat * 255).astype(np.uint8)).filter(ImageFilter.MinFilter(3))) > 0, 3)[..., None]
        ms = up(np.asarray(Image.fromarray((seaw * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(12))) / 255.0)[..., None]
        n_ = ctx['sea'].shape[0]; ys, xs = (np.arange(C) + Y0) % n_, (np.arange(C) + X0) % n_
        wtex = ctx['sea'][ys][:, xs] * ms + ctx['calm'][ys][:, xs] * (1 - ms)
        if seaw.any():
            prox = np.asarray(Image.fromarray(((~wat) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(16))).astype(np.float32) / 255
            prox = up(prox * seaw); nz = ctx['noise'][ys][:, xs]; f = prox + (nz - 0.5) * 0.10
            tint = (np.clip((prox - 0.02) / 0.38, 0, 1) ** 1.3 * 0.6)[..., None]
            wtex = wtex * (1 - tint) + np.array([92, 168, 184], np.float32) * tint
            foam = np.clip(1 - np.abs(f - 0.40) / 0.045, 0, 1) * 0.9 + np.clip(1 - np.abs(f - 0.20) / 0.03, 0, 1) * 0.45 * (nz > 0.5)
            foam = np.clip(foam, 0, 0.9)[..., None]
            wtex = wtex * (1 - foam) + np.array([240, 246, 246], np.float32) * foam
        canvas = canvas * (1 - mw) + wtex * mw
    canvas[offm] = OFFMAP
    return canvas

_RG = {}
def _rg_init():
    _RG['ctx'] = regrade_ctx(); _RG['dst'] = os.environ.get('AI_REGRADE_OUT', f'{OUT}/chunks')
def _rg_one(k):
    cx, cy = (int(v) for v in k.split('_')); dst = _RG['dst']
    out = regrade(np.asarray(Image.open(f'{OUT}/chunks/{k}.png').convert('RGB')).astype(np.float32), cx * 4096, cy * 4096, _RG['ctx'])
    Image.fromarray(out.clip(0, 255).astype(np.uint8)).save(f'{dst}/{k}.tmp.png', compress_level=1); os.replace(f'{dst}/{k}.tmp.png', f'{dst}/{k}.png')
    return k

def regrade_chunks():
    """apply regrade() to stitched chunks in place, in worker processes (AI_CHUNKS limits them; AI_REGRADE_OUT writes copies
    to another folder instead)"""
    from concurrent.futures import ProcessPoolExecutor
    dst = os.environ.get('AI_REGRADE_OUT', f'{OUT}/chunks'); os.makedirs(dst, exist_ok=True)
    keys = sorted(f[:-4] for f in os.listdir(f'{OUT}/chunks') if f.endswith('.png') and not f.endswith('.tmp.png'))
    if os.environ.get('AI_CHUNKS'): want = set(open(os.environ['AI_CHUNKS']).read().split()); keys = [k for k in keys if k in want]
    log(f'regrade: {len(keys)} chunks')
    with ProcessPoolExecutor(int(os.environ.get('AI_WORKERS', '10')), initializer=_rg_init) as ex:
        for n, _ in enumerate(ex.map(_rg_one, keys, chunksize=4), 1):
            if n % 200 == 0: log(f'regraded {n}/{len(keys)} chunks')
    log('regrade complete')

if __name__ == '__main__':
    ap = argparse.ArgumentParser(); ap.add_argument('cmd'); ap.add_argument('--limit', type=int); ap.add_argument('--only')
    a = ap.parse_args(); os.makedirs(RUN, exist_ok=True)
    if a.only: ONLY.update(open(a.only).read().split())
    {'plan': plan, 'run': lambda: run(a.limit), 'stitch': stitch, 'status': status, 'recheck': recheck, 'redo': redo,
     'polish': lambda: redo(waves=((4, 0), (5, 1))), 'surface': full_surface_check,
     'polish2': lambda: redo(waves=((6, 0), (7, 1))), 'deleak': lambda: redo(waves=((10, 0), (11, 1))), 'hints': refresh_hints, 'clashes': clashes, 'regrade': regrade_chunks}[a.cmd]()
