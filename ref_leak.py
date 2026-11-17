"""Find tiles where the model pasted part of the style reference into its drawing: same place in the tile, same picture.
Local correlation of 256 px greyscale edges between each chosen tile and style_ref.png, in 32 px windows (an 8 x 8 grid);
a real drawing of somewhere else essentially never lines up with the reference window for window.

usage: AI_RUN=... .venv/bin/python ref_leak.py [run_dir ...]   writes {RUN}/ref_leak.json: tile -> matching windows (worst first)"""
import json, sys
from concurrent.futures import ThreadPoolExecutor
import numpy as np
from PIL import Image, ImageFilter
import ai_city as A

def prep(p):
    g = np.asarray(Image.open(p).convert('L').resize((256, 256), Image.BOX).filter(ImageFilter.FIND_EDGES)).astype(np.float32)
    return g.reshape(8, 32, 8, 32).transpose(0, 2, 1, 3).reshape(64, -1)

REF = prep(f'{A.RUN}/style_ref.png'); REF = REF - REF.mean(1, keepdims=True)
_r = np.clip(np.minimum(np.arange(8) + 0.5, 7.5 - np.arange(8)) / 2, 0, 1)   # the stitch's feather at each window centre
SEEN = (_r[:, None] * _r[None, :]).ravel()                                        # 1 in the middle, 1/16 in a corner

def windows(p):
    """(matching windows, the share of a centre window's worth that survives the stitch's feathering)"""
    w = prep(p); w = w - w.mean(1, keepdims=True)
    ncc = (w * REF).sum(1) / (np.linalg.norm(w, axis=1) * np.linalg.norm(REF, axis=1) + 1e-6)
    hit = ncc > 0.5
    return int(hit.sum()), round(float(SEEN[hit].sum()), 2)

if __name__ == '__main__':
    st = A.jload(f'{A.RUN}/state.json'); tiles = st['tiles']
    keys = [k for k, t in tiles.items() if A.chosen(t)]
    with ThreadPoolExecutor(8) as ex: res = dict(zip(keys, ex.map(lambda k: windows(A.chosen(tiles[k])['path']), keys)))
    out = {k: v for k, v in sorted(res.items(), key=lambda kv: -kv[1][1])}
    json.dump(out, open(f'{A.RUN}/ref_leak.json', 'w'))
    n = np.array([v[0] for v in res.values()]); vis = np.array([v[1] for v in res.values()])
    print(f'{len(res)} tiles; {(n >= 1).sum()} with any window matching the reference')
    for th in (0.5, 1, 2, 4): print(f'  visible after the stitch >= {th} window(s): {(vis >= th).sum()}')
    print('  known leaks 76_143, 293_190:', res.get('76_143'), res.get('293_190'))
