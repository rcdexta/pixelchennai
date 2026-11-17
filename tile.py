"""Build a DZI tile pyramid from SRC/chunks.

usage: uv run python tile.py [--src out] [--name chennai_v3] [--ext png|webp] [--dst out/tiles] [--preview out/preview.png] [--bg cfc9bc]
"""
import argparse, json, math, os, multiprocessing
from PIL import Image

ap = argparse.ArgumentParser()
ap.add_argument('--src', default='out'); ap.add_argument('--name', default='chennai_v3'); ap.add_argument('--ext', default='png')
ap.add_argument('--dst', default='out/tiles'); ap.add_argument('--preview', default='out/preview.png')
ap.add_argument('--bg', default='cfc9bc', help='off-map colour, hex')
ap.add_argument('--alpha', action='store_true', help='transparent where no chunk exists, for a layer drawn over another (the AI layer)')
A = ap.parse_args()
OUT, NAME, EXT, TILE = A.src, A.name, A.ext, 512
BG = tuple(int(A.bg.lstrip('#')[i:i + 2], 16) for i in (0, 2, 4))
m = json.load(open(f'{OUT}/meta.json'))
W, H, C = m['width'], m['height'], m['chunk']
LMAX = math.ceil(math.log2(max(W, H)))
FILES = f'{A.dst}/{NAME}_files'

def save(img, path):
    if EXT == 'webp': img.save(path, 'WEBP', quality=86, method=4)
    else: img.save(path, compress_level=6)

def dims(level):
    f = 2 ** (LMAX - level)
    return math.ceil(W / f), math.ceil(H / f)

def chunk_tiles(key):
    cx, cy = key
    p = f'{OUT}/chunks/{cx}_{cy}.png'
    if not os.path.exists(p): return
    chunk = Image.open(p); chunk.load()
    for ty in range(cy * C // TILE, min((cy + 1) * C, H) // TILE + (1 if min((cy + 1) * C, H) % TILE and (cy + 1) * C >= H else 0)):
        for tx in range(cx * C // TILE, min((cx + 1) * C, W) // TILE + (1 if min((cx + 1) * C, W) % TILE and (cx + 1) * C >= W else 0)):
            x0, y0 = tx * TILE, ty * TILE; ox, oy = x0 - cx * C, y0 - cy * C
            save(chunk.crop((ox, oy, min(ox + TILE, C, ox + W - x0), min(oy + TILE, C, oy + H - y0))), f'{FILES}/{LMAX}/{tx}_{ty}.{EXT}')

def down_tile(args):
    level, tx, ty = args
    lw, lh = dims(level)
    tw, th = min(TILE, lw - tx * TILE), min(TILE, lh - ty * TILE)
    kids = [(dx, dy) for dx in (0, 1) for dy in (0, 1) if os.path.exists(f'{FILES}/{level + 1}/{tx * 2 + dx}_{ty * 2 + dy}.{EXT}')]
    if not kids: return                                     # sparse maps: nothing under this tile
    big = Image.new('RGBA', (tw * 2, th * 2), (0, 0, 0, 0)) if A.alpha else Image.new('RGB', (tw * 2, th * 2), BG)   # where a child is missing
    for dx in (0, 1):
        for dy in (0, 1):
            p = f'{FILES}/{level + 1}/{tx * 2 + dx}_{ty * 2 + dy}.{EXT}'
            if os.path.exists(p):
                big.paste(Image.open(p).convert(big.mode), (dx * TILE, dy * TILE))
    save(big.resize((tw, th), Image.BOX), f'{FILES}/{level}/{tx}_{ty}.{EXT}')

def main():
    os.makedirs(A.dst, exist_ok=True)
    with open(f'{A.dst}/{NAME}.dzi', 'w') as f:
        f.write(f'<?xml version="1.0" encoding="UTF-8"?>\n<Image xmlns="http://schemas.microsoft.com/deepzoom/2008" '
                f'Format="{EXT}" Overlap="0" TileSize="{TILE}"><Size Width="{W}" Height="{H}"/></Image>\n')
    pool = multiprocessing.get_context('fork').Pool(min(12, os.cpu_count()))
    for level in range(LMAX, -1, -1):
        lw, lh = dims(level)
        os.makedirs(f'{FILES}/{level}', exist_ok=True)
        jobs = [(tx, ty) for tx in range(math.ceil(lw / TILE)) for ty in range(math.ceil(lh / TILE))]
        if level == LMAX:
            pool.map(chunk_tiles, [(cx, cy) for cx in range(math.ceil(W / C)) for cy in range(math.ceil(H / C))])
        else:
            pool.map(down_tile, [(level, tx, ty) for tx, ty in jobs])
        print(f'level {level}: {lw}x{lh}, {len(jobs)} tiles', flush=True)
    # preview: the level whose width is <= 4096
    level = next(l for l in range(LMAX, -1, -1) if dims(l)[0] <= 4096)
    lw, lh = dims(level)
    prev = Image.new('RGB', (lw, lh), BG)
    for tx in range(math.ceil(lw / TILE)):
        for ty in range(math.ceil(lh / TILE)):
            p = f'{FILES}/{level}/{tx}_{ty}.{EXT}'
            if os.path.exists(p): im = Image.open(p).convert('RGBA'); prev.paste(im, (tx * TILE, ty * TILE), im)
    prev.save(A.preview)
    print('preview', lw, lh)

if __name__ == '__main__':
    main()
