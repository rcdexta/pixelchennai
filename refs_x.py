"""Openly licensed Wikimedia Commons photos of each LANDMARK, used as extra reference images for its tile.

usage: uv run python refs_x.py ai_run_x [--only SUBSTRING]   writes RUN/refs/<slug>.jpg and RUN/refs/credits.json
Edit QUERY below to steer a bad pick; review the contact sheet RUN/refs/sheet.png before running a batch.
"""
import json, os, re, sys, html, requests
from io import BytesIO
from PIL import Image, ImageDraw
from ai_city import LANDMARKS

RUN = sys.argv[1]; ONLY = sys.argv[sys.argv.index('--only') + 1] if '--only' in sys.argv else ''
UA = {'User-Agent': 'isometric-chennai/0.1 (personal map project; https://pixelchennai.com)'}
OK = re.compile(r'^(CC0|Public domain|PD|CC BY(-SA)? ?\d)', re.I)
QUERY = {'Pancha Rathas': 'Pancha Rathas Mahabalipuram monolithic', 'old Mamallapuram lighthouse': 'Mamallapuram lighthouse tower',
         'Tidel Park': 'Tidel Park Taramani'}       # landmark name -> better search words, after reviewing the sheet
DROP = {"Elliot's Beach, Besant Nagar", 'Guindy National Park', 'TCS Siruseri campus', 'Kovalam (Covelong) beach', 'Rajaji Hall',
        'San Thome Cathedral Basilica', 'M. A. Chidambaram cricket stadium', "St George's Cathedral", 'Fort St. George',
        'Egmore railway station', 'Marina memorials', 'Chennai Lighthouse'}          # wrong subject or nothing a map painter can use
slug = lambda s: re.sub(r'[^a-z0-9]+', '-', s.lower()).strip('-')[:60]
name_of = lambda text: re.sub(r'^the ', '', text.split(':')[0]).strip()

def search(q):
    r = requests.get('https://commons.wikimedia.org/w/api.php', headers=UA, timeout=60, params=dict(
        action='query', format='json', generator='search', gsrsearch=f'{q} filetype:bitmap', gsrnamespace=6, gsrlimit=12,
        prop='imageinfo', iiprop='url|extmetadata|size', iiurlwidth=1024)).json()
    pages = sorted((r.get('query') or {}).get('pages', {}).values(), key=lambda p: p.get('index', 99))
    for p in pages:
        ii = (p.get('imageinfo') or [{}])[0]; md = ii.get('extmetadata', {})
        lic = md.get('LicenseShortName', {}).get('value', '')
        if OK.match(lic) and ii.get('width', 0) >= 800 and ii.get('thumburl'):
            artist = html.unescape(re.sub('<[^>]+>', '', md.get('Artist', {}).get('value', 'unknown'))).strip()
            return dict(file=p['title'], url=ii['descriptionurl'], thumb=ii['thumburl'], license=lic, artist=artist[:120])
    return None

os.makedirs(f'{RUN}/refs', exist_ok=True)
credits = json.load(open(f'{RUN}/refs/credits.json')) if os.path.exists(f'{RUN}/refs/credits.json') else {}
for lat, lon, text in LANDMARKS:
    n = name_of(text)
    if n in DROP: credits.pop(text, None); continue
    if ONLY and ONLY.lower() not in n.lower(): continue
    city = '' if re.search('Mamallapuram|Mahabalipuram|Rathas|Butterball|Tiger Cave|Kovalam', text) else ' Chennai'
    hit = search(QUERY.get(n, n + city)) or search(n)
    if not hit: print('no openly licensed photo:', n); credits.pop(text, None); continue
    im = Image.open(BytesIO(requests.get(hit['thumb'], headers=UA, timeout=60).content)).convert('RGB')
    path = f'{RUN}/refs/{slug(n)}.jpg'; im.save(path, quality=90)
    credits[text] = dict(hit, name=n, path=path); print(f'{n[:40]:40} {hit["license"]:14} {hit["file"][:60]}')
json.dump(credits, open(f'{RUN}/refs/credits.json', 'w'), indent=1)
items = list(credits.values()); W = 300
sheet = Image.new('RGB', (W * 5, (W + 20) * ((len(items) + 4) // 5)), (25, 25, 25)); d = ImageDraw.Draw(sheet)
for k, c in enumerate(items):
    im = Image.open(c['path']); im.thumbnail((W, W)); x, y = (k % 5) * W, (k // 5) * (W + 20)
    sheet.paste(im, (x, y + 20)); d.text((x + 3, y + 4), c['name'][:44], fill=(255, 220, 120))
sheet.save(f'{RUN}/refs/sheet.png'); print(len(items), 'reference photos; sheet at', f'{RUN}/refs/sheet.png')
