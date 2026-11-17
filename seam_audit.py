"""Find seams where neighbouring AI tiles don't join: roads that jump, buildings cut in half. For each pair of neighbours,
compare the strip they both drew (the overlap) on its edges, at half resolution: the shift that lines them up best
(phase correlation) and how alike they are without a shift (correlation of the edge maps). Colour is the clash check's job.

usage: AI_RUN=ai_run_x6 ... .venv/bin/python seam_audit.py [list|crops N]
  list: writes {RUN}/seams.json, worst first, and prints the spread
  crops N: saves the N worst seams side by side (A strip | B strip) to {RUN}/seam_crops/
"""
import json, os, sys
from concurrent.futures import ThreadPoolExecutor
import numpy as np
from PIL import Image, ImageFilter
import ai_city as A
from ai_checks import is_water

H = A.T * A.UP // 2                        # tile side at half resolution (1024)
O = A.OV * A.UP // 2                       # overlap at half resolution (256)

def edges(a):
    g = np.asarray(Image.fromarray(a.astype(np.uint8)).convert('L').filter(ImageFilter.FIND_EDGES)).astype(np.float32)
    return g - g.mean()

def shift(a, b):
    F = np.fft.fft2(a) * np.conj(np.fft.fft2(b)); r = np.fft.ifft2(F / (np.abs(F) + 1e-6)).real
    y, x = np.unravel_index(np.argmax(r), r.shape); h, w = r.shape
    return (x - w if x > w // 2 else x), (y - h if y > h // 2 else y), float(r.max())

def pair(st, k, nb, di):
    ta, tb = st['tiles'][k], st['tiles'][nb]
    a = np.asarray(Image.open(A.chosen(ta)['path']).resize((H, H), Image.BOX)).astype(np.float32)
    b = np.asarray(Image.open(A.chosen(tb)['path']).resize((H, H), Image.BOX)).astype(np.float32)
    sa, sb = (a[:, H - O:], b[:, :O]) if di else (a[H - O:, :], b[:O, :])
    land = ~(is_water(sa) | is_water(sb))
    if land.mean() < 0.3: return None
    ea, eb = edges(sa), edges(sb)
    m = land.astype(np.float32); ncc = float((ea * eb * m).sum() / (np.sqrt((ea * ea * m).sum() * (eb * eb * m).sum()) + 1e-6))
    dx, dy, peak = shift(ea * m, eb * m)
    worst = lambda t: not A.chosen(t)['check']['ok']
    return dict(a=k, b=nb, side='x' if di else 'y', ncc=round(ncc, 3), dx=int(dx), dy=int(dy), peak=round(peak, 3),
                below_bar=[x for x, t in ((k, ta), (nb, tb)) if worst(t)])

def audit():
    st = A.jload(f'{A.RUN}/state.json'); tiles = st['tiles']
    jobs = [(k, f"{t['i'] + di}_{t['j'] + dj}", di) for k, t in tiles.items() if A.chosen(t)
            for di, dj in ((1, 0), (0, 1)) if tiles.get(f"{t['i'] + di}_{t['j'] + dj}") and A.chosen(tiles[f"{t['i'] + di}_{t['j'] + dj}"])]
    with ThreadPoolExecutor(8) as ex: res = [r for r in ex.map(lambda j: pair(st, *j), jobs) if r]
    res.sort(key=lambda r: r['ncc'])
    json.dump(res, open(f'{A.RUN}/seams.json', 'w'), indent=0)
    n = np.array([r['ncc'] for r in res]); moved = sum(1 for r in res if max(abs(r['dx']), abs(r['dy'])) >= 3 and r['peak'] > 0.05)
    print(f'{len(res)} land seams; edge likeness 1st/5th/50th percentile {np.percentile(n, [1, 5, 50]).round(3).tolist()}; '
          f'{(n < 0.2).sum()} below 0.2, {(n < 0.3).sum()} below 0.3; {moved} visibly offset (>= 6 px)')
    print(f"seams touching a below-bar tile: {sum(1 for r in res if r['below_bar'])}; among the 200 worst: {sum(1 for r in res[:200] if r['below_bar'])}")

def crops(nmax):
    st = A.jload(f'{A.RUN}/state.json'); res = json.load(open(f'{A.RUN}/seams.json'))[:nmax]
    os.makedirs(f'{A.RUN}/seam_crops', exist_ok=True)
    for i, r in enumerate(res):
        a = Image.open(A.chosen(st['tiles'][r['a']])['path']).resize((H, H), Image.BOX)
        b = Image.open(A.chosen(st['tiles'][r['b']])['path']).resize((H, H), Image.BOX)
        if r['side'] == 'x': sa, sb = a.crop((H - O, 0, H, H)), b.crop((0, 0, O, H))
        else: sa, sb = a.crop((0, H - O, H, H)).rotate(90, expand=True), b.crop((0, 0, H, O)).rotate(90, expand=True)
        sheet = Image.new('RGB', (2 * O + 8, H), (32, 30, 28)); sheet.paste(sa, (0, 0)); sheet.paste(sb, (O + 8, 0))
        sheet.save(f"{A.RUN}/seam_crops/{i:03d}_{r['a']}_{r['b']}_{r['ncc']}.png")
    print(f'saved {len(res)} crops to {A.RUN}/seam_crops')

if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'list'
    audit() if cmd == 'list' else crops(int(sys.argv[2]))
