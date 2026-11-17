"""QA helper: crop the stitched map (any chunk folder) or the procedural base around a map position"""
import os
from PIL import Image
import ai_city as A
C = 4096
def crop(src, x, y, w, h):
    """x, y, w, h in output px (base px * UP); src = chunk folder like 'out_ai_x6'"""
    x0, y0 = int(x - w / 2), int(y - h / 2); im = Image.new('RGB', (w, h), (32, 30, 28))
    for cy in range(y0 // C, (y0 + h - 1) // C + 1):
        for cx in range(x0 // C, (x0 + w - 1) // C + 1):
            p = f'{src}/chunks/{cx}_{cy}.png'
            if os.path.exists(p): im.paste(Image.open(p).convert('RGB'), (cx * C - x0, cy * C - y0))
    return im
def base(x, y, w, h):
    return A.base_crop(int(x - w / 2) // A.UP, int(y - h / 2) // A.UP, w // A.UP, h // A.UP).resize((w, h), Image.NEAREST)
def at(lat, lng):
    return tuple(float(v) * A.UP for v in A.ll_to_px(A.META, lng, lat))
