"""Drift checks for AI-redrawn tiles against the procedural input they were drawn from."""
import numpy as np
from PIL import Image, ImageFilter

N = 128   # analysis grid (8 input px / 16 output px per cell)

def grid(img):
    return np.asarray(img.convert('RGB').resize((N, N), Image.BOX)).astype(int)

def grow(mask, px):
    return np.asarray(Image.fromarray((mask * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(2 * px + 1))) > 0

def shrink(mask, px):
    return ~grow(~mask, px)

def is_water(a):   # blue sea and rivers, or the dark green-teal water of temple tanks
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    return ((b - r > 45) & (b > 110)) | ((g - r > 18) & (b - r > 18) & (b > 70) & (r < 120))
def is_grass(a): return (a[..., 1] > a[..., 0] + 12) & (a[..., 1] > a[..., 2] + 20)
def is_sand(a): return (a[..., 0] > 200) & (a[..., 1] > 185) & (a[..., 0] - a[..., 2] > 45)
def grass_ok(a):   # green, or worn brown earth / dirt paths
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    return ((g > r + 2) & (g > b + 8)) | ((r >= g) & (g > b) & (r - b > 35) & (r < 215))
def sand_ok(a):
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    return (r > 175) & (g > 150) & (r - b > 30)

def check(src, out, centre_only=False):
    """returns dict of drift measures and an overall ok flag"""
    s, a = grid(src), grid(out)
    live = ~grow((np.abs(s - np.array([207, 201, 188])).sum(-1) < 8), 1)   # off-map area is masked out at stitch time
    w = is_water(s)
    invented = float((is_water(a) & ~grow(w, 3) & live).mean())
    core = shrink(w, 2)
    lost = float((core & ~is_water(a)).sum() / core.sum()) if core.mean() > 0.02 else 0.0
    res = dict(invented_water=invented, lost_water=lost)
    for name, base_fn, ok_fn in (('grass', is_grass, grass_ok), ('sand', is_sand, sand_ok)):
        region = shrink(base_fn(s), 2) & live
        res[f'{name}_built'] = float((region & ~ok_fn(a)).sum() / region.sum()) if region.mean() > 0.03 else 0.0
    # laziness: share of 16 px blocks whose colour barely moved (centre only when the borders were given as finished art)
    a4 = np.asarray(src.convert('RGB').resize((256, 256), Image.BOX)).astype(np.float32)
    o4 = np.asarray(out.convert('RGB').resize((256, 256), Image.BOX)).astype(np.float32)
    lv = np.abs(a4 - np.array([207, 201, 188])).sum(-1) > 8
    if centre_only:
        c = np.zeros_like(lv); c[64:192, 64:192] = True; lv &= c
    d = np.abs(o4 - a4).mean(-1).reshape(64, 4, 64, 4).mean((1, 3)); lvb = lv.reshape(64, 4, 64, 4).mean((1, 3)) > 0.5
    res['untouched'] = float((d[lvb] < 6).mean()) if lvb.mean() > 0.05 else 0.0
    # surface-specific laziness: flat placeholder water and sand are the most visible leftovers
    sb = a4.reshape(64, 4, 64, 4, 3).mean((1, 3))
    for name, fn in (('water', is_water), ('sand', is_sand)):
        reg = fn(sb) & lvb
        res[f'{name}_untouched'] = float((d[reg] < 6).mean()) if reg.sum() > 0.03 * reg.size else 0.0
    res['layout'] = layout(src, out, centre_only)
    res['ok'] = (res['invented_water'] < 0.01 and res['lost_water'] < 0.35 and res['grass_built'] < 0.22 and res['sand_built'] < 0.22
                 and res['untouched'] < 0.30 and res['water_untouched'] < 0.5 and res['sand_untouched'] < 0.5 and res['layout'] >= 0.45)
    res['score'] = (res['invented_water'] * 3 + res['lost_water'] + res['grass_built'] + res['sand_built'] + res['untouched']
                    + 0.5 * (res['water_untouched'] + res['sand_untouched']) + 0.5 * (1 - res['layout']))
    return res


def layout(src, out, centre_only=False):
    """does the art follow the data's broad structure (blocks, roads, shorelines)? correlation of blurred 96 px greyscale over land.
    1.0 when the input has too little land structure to judge (open water, bare sand); waves are texture, not layout"""
    lo = lambda im: np.asarray(im.convert('L').resize((96, 96), Image.BOX).filter(ImageFilter.GaussianBlur(1))).astype(np.float32)
    a, b = lo(src), lo(out)
    land = ~grow(is_water(np.asarray(src.convert('RGB').resize((96, 96), Image.BOX)).astype(int)), 2)
    win = np.zeros_like(land); r = slice(24, 72) if centre_only else slice(12, 84); win[r, r] = True
    m = land & win
    if m.sum() < 0.2 * win.sum() or a[m].std() <= 6: return 1.0
    x, y = a[m] - a[m].mean(), b[m] - b[m].mean()
    return float((x * y).sum() / (np.linalg.norm(x) * np.linalg.norm(y) + 1e-6))


def surface_lazy(base, art):
    """share of sand / water blocks (16 px, judged on the procedural render) whose colour barely moved.
    base: procedural crop; art: AI art of the same area, any scale. Returns (sand share, water share), None if absent."""
    w, h = base.size; n0, n1 = max(1, h // 16), max(1, w // 16)
    b = np.asarray(base.convert('RGB').resize((n1 * 4, n0 * 4), Image.BOX)).astype(np.float32)
    o = np.asarray(art.convert('RGB').resize((n1 * 4, n0 * 4), Image.BOX)).astype(np.float32)
    d = np.abs(o - b).mean(-1).reshape(n0, 4, n1, 4).mean((1, 3))
    bb = b.reshape(n0, 4, n1, 4, 3).mean((1, 3))
    live = np.abs(bb - np.array([207, 201, 188])).sum(-1) > 8
    out = []
    for fn in (is_sand, is_water):
        reg = fn(bb) & live
        out.append(float((d[reg] < 6).mean()) if reg.sum() > max(8, 0.03 * reg.size) else None)
    return tuple(out)


def ref_leak(out, ref):
    """how much of the style reference the model pasted into its drawing, in centre-window equivalents that survive the
    stitch's feathering: local correlation of 256 px greyscale edges in 32 px windows (8 x 8), the same window of tile and
    reference. A real drawing of elsewhere scores 0; a pasted corner ~0.3-1; a pasted row of reference buildings 2+.
    Found 2026-11-10: ~10% of a 16k-tile run carried pasted reference content that the other checks passed."""
    def prep(im):
        g = np.asarray(im.convert('L').resize((256, 256), Image.BOX).filter(ImageFilter.FIND_EDGES)).astype(np.float32)
        w = g.reshape(8, 32, 8, 32).transpose(0, 2, 1, 3).reshape(64, -1)
        return w - w.mean(1, keepdims=True)
    a, b = prep(out), prep(ref)
    ncc = (a * b).sum(1) / (np.linalg.norm(a, axis=1) * np.linalg.norm(b, axis=1) + 1e-6)
    r = np.clip(np.minimum(np.arange(8) + 0.5, 7.5 - np.arange(8)) / 2, 0, 1)
    return round(float((r[:, None] * r[None, :]).ravel()[ncc > 0.5].sum()), 2)


def strip_copies_ref(strip, ref_crop):
    """does a neighbour's border strip carry pasted reference content at this spot? (a tile drawn around a copy inherits it)
    the same 32 px window test as ref_leak, on the strip and the reference crop at the strip's place in the tile"""
    def prep(im):
        w, h = im.size; g = np.asarray(im.convert('L').resize((w // 4, h // 4), Image.BOX).filter(ImageFilter.FIND_EDGES)).astype(np.float32)
        H, W = g.shape; g = g[:H - H % 32, :W - W % 32]
        win = g.reshape(H // 32, 32, W // 32, 32).transpose(0, 2, 1, 3).reshape(-1, 1024)
        return win - win.mean(1, keepdims=True)
    a, b = prep(strip), prep(ref_crop)
    ncc = (a * b).sum(1) / (np.linalg.norm(a, axis=1) * np.linalg.norm(b, axis=1) + 1e-6)
    return bool((ncc > 0.5).any())

# ---------------------------------------------------------------- coast (2026-11-11)
# The procedural base draws shallow sea as pale blue bands; the model often reads them as beach and moves the shore, and
# neighbours copying that art spread the error. These compare art with the BASE (never with the model's input).
_SEA_BANDS = np.array([[63, 143, 184], [79, 158, 196], [102, 179, 207], [94, 168, 200]], np.float32)
def coast_base_classes(a):
    """procedural render (float RGB) -> 0 water, 1 beach sand, 2 other land"""
    sea = (np.abs(a[:, :, None, :] - _SEA_BANDS[None, None]).sum(-1) < 24).any(-1) | is_water(a)
    sand = (a[..., 0] > 200) & (a[..., 1] > 180) & (a[..., 0] - a[..., 2] > 40) & ~sea
    return np.where(sea, 0, np.where(sand, 1, 2))
def coast_art_classes(a):
    """AI art (float RGB) -> 0 water (deep, navy shadows, pale shallows), 1 sand, 2 other"""
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    water = is_water(a) | ((b - r > 22) & (b >= g) & (r < 120)) | ((g - r > 12) & (b - r > -5) & (r > 110) & (b > 150))
    sand = (r > 160) & (g > 120) & (r - b > 35) & (g - b > 8) & ~water
    return np.where(water, 0, np.where(sand, 1, 2))
def coast_compare(base, art, n=128):
    """base, art: PIL images of the same area. geo = share of the area where water/land differs; beach_kept = share of the
    base's beach that the art still draws as sand (None when the base has little beach)"""
    B = coast_base_classes(np.asarray(base.convert('RGB').resize((n, n), Image.BOX)).astype(np.float32))
    X = coast_art_classes(np.asarray(art.convert('RGB').resize((n, n), Image.BOX)).astype(np.float32))
    sand = B == 1
    return dict(geo=float(((X == 0) != (B == 0)).mean()), beach_kept=float((X[sand] == 1).mean()) if sand.mean() > 0.04 else None,
                water=float((B == 0).mean()))
def coast_rules(src, raw, res, cc):
    """acceptance for coast tiles, whose water is replaced by the plain sea texture: judged on land only. src: the model's input,
    raw: its art (same window), res: check(src, raw), cc: coast_compare(tile base, composite)"""
    a4 = np.asarray(src.convert('RGB').resize((256, 256), Image.BOX)).astype(np.float32)
    o4 = np.asarray(raw.convert('RGB').resize((256, 256), Image.BOX)).astype(np.float32)
    d = np.abs(o4 - a4).mean(-1).reshape(64, 4, 64, 4).mean((1, 3))
    land = (coast_base_classes(a4) != 0).reshape(64, 4, 64, 4).mean((1, 3)) > 0.75
    res['untouched'] = float((d[land] < 6).mean()) if land.mean() > 0.05 else 0.0
    res['coast_ok'] = cc['geo'] <= 0.03 and (cc['beach_kept'] is None or cc['beach_kept'] >= 0.6)
    res['ok'] = bool(res['coast_ok'] and res['untouched'] < 0.30 and res['sand_untouched'] < 0.5 and res['grass_built'] < 0.22
                     and res['sand_built'] < 0.22 and res['layout'] >= 0.45)
    res['score'] = 3 * cc['geo'] + res['untouched'] + res['grass_built'] + res['sand_built'] + 0.5 * (1 - res['layout'])
    return res
