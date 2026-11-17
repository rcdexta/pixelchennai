"""Where the AI art is solid, as a small file for the viewer: one cell per 512 art pixels, taken from the live art layer's
level 11 and pulled in two cells from its true edge. A view that lies wholly on solid cells needs no plain drawing beneath
it, so the viewer doesn't fetch one. -> cover_x6.json {px, w, h, rows: [[x0, x1, x0, x1, ...], ...]} (solid spans per row)."""
import io, json, math, sys, urllib.request
import numpy as np
from PIL import Image, ImageFilter
W, H, L, T = 621702, 439344, 11, 512
f = 2 ** (20 - L); w, h = math.ceil(W / f), math.ceil(H / f)
a = np.zeros((h, w), np.uint8)
for i in range(math.ceil(w / T)):
    for j in range(math.ceil(h / T)):
        u = f"https://tiles.pixelchennai.com/tiles/chennai_ai_x6_files/{L}/{i}_{j}.webp"
        try: im = Image.open(io.BytesIO(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=40).read())).convert("RGBA")
        except Exception as e: print("no tile", i, j, e); continue
        t = np.asarray(im)[..., 3]; a[j * T:j * T + t.shape[0], i * T:i * T + t.shape[1]] = t
solid = Image.fromarray(((a >= 250) * 255).astype(np.uint8)).filter(ImageFilter.MinFilter(5))   # two cells in from the edge
m = np.asarray(solid) > 0
rows = []
for y in range(h):
    d = np.diff(np.concatenate(([0], m[y].astype(np.int8), [0]))); s = np.flatnonzero(d == 1); e = np.flatnonzero(d == -1)
    rows.append([int(v) for pair in zip(s, e) for v in pair])
out = sys.argv[1]
json.dump({"px": f, "aw": W, "w": w, "h": h, "rows": rows}, open(out, "w"), separators=(",", ":"))
solid.save(out.replace(".json", ".png"))
print(w, h, "solid share", round(float(m.mean()), 3), "max spans in a row", max(len(r) // 2 for r in rows))
