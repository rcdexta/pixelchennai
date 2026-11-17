"""A picture of the live AI map around a spot: python qa/mosaic.py X Y HALF LEVEL OUT (X, Y, HALF in AI-layer px)."""
import io, sys, urllib.request
from concurrent.futures import ThreadPoolExecutor
from PIL import Image
X, Y, HALF, L = int(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
NAME = sys.argv[6] if len(sys.argv) > 6 else "chennai_ai_x6"
s = 2 ** (20 - L); T = 512
x0, y0, x1, y1 = (X - HALF) // s, (Y - HALF) // s, (X + HALF) // s, (Y + HALF) // s
def get(t):
    u = f"https://tiles.pixelchennai.com/tiles/{NAME}_files/{L}/{t[0]}_{t[1]}.webp"
    try: return t, Image.open(io.BytesIO(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=40).read())).convert("RGB")
    except Exception: return t, None
tiles = [(i, j) for i in range(x0 // T, x1 // T + 1) for j in range(y0 // T, y1 // T + 1)]
out = Image.new("RGB", (x1 - x0, y1 - y0), "white")
with ThreadPoolExecutor(12) as ex:
    for (i, j), im in ex.map(get, tiles):
        if im: out.paste(im, (i * T - x0, j * T - y0))
out.save(sys.argv[5], quality=88); print(out.size, "AI px origin", x0 * s, y0 * s, "scale 1/%d" % s)
