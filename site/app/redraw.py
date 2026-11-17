"""Self-repair: a fault someone flags on the map is inspected, repainted and published with nobody in the loop.

For one report: read the 2048 px square of the map around the spot (16 tiles, straight from the tile host) and the plain
drawing under it; ask a vision model whether the art really is wrong there, and for a box around the fault; blank that
box (and a margin) back to the plain drawing and have the image model that painted the map fill the hole, with the
finished art all round it as its guide; even the hole's open ground to the tone of the ground beside it; ask the vision
model whether the fault is less visible and the picture no worse; then replace the tiles the hole touches and the smaller
tiles above them, keeping every replaced tile under backups/. Outside the hole not a pixel changes, and water is never
repainted (the map's water is one laid texture). The bar is "no worse than before", not perfect: the map improves a
little with each report. Repainting the whole square was tried first (releases v28 to v34): it fixed the fault and
changed every building around it, so almost nothing passed.

It needs GEMINI_API_KEY, R2_ACCESS_KEY_ID and R2_SECRET_ACCESS_KEY (a person sets them in the console); without them, and in
a release's rehearsal, it does nothing. `python -m app.redraw X Y KIND "note" --out DIR` tries one spot and saves the pictures
without touching the database or the tiles."""

import base64
import io
import json
import math
import os
import sys
from typing import Any

import httpx
import numpy as np
from PIL import Image, ImageFilter

from . import log

TILES = os.environ.get("TILES_URL", "https://tiles.pixelchennai.com/tiles")
R2_ENDPOINT = os.environ.get("R2_ENDPOINT", "https://<your-r2-account-id>.r2.cloudflarestorage.com")
BUCKET = os.environ.get("R2_BUCKET", "pixelchennai")
ART, PLAIN = "chennai_ai_x6", "chennai_x6b"  # the AI layer, and the procedural drawing at half its size
W, H, LMAX, TILE = 621702, 439344, 20, 512
SIDE = 2048  # the square looked at
# the hole that is repainted: the fault's box and GROW px round it, blended over FEATHER px just inside its edge, and never
# within EDGE px of the square's side, so finished art surrounds it
GROW, FEATHER, EDGE = 110, 36, 150
VISION, PAINTER = "gemini-3.8-flash", "gemini-nano-banana-2.1"
ART_KINDS = ("Seam", "Looks off", "Other")  # "Wrong place" is about a pin or a name, "Sea" about the laid water texture
DAILY_MAX = int(os.environ.get("REDRAW_DAILY_MAX", "20"))
ROUNDS = 2  # how many fresh paintings one fault may get
RETRY_OLD = os.environ.get("REDRAW_RETRY_OLD") == "1"  # give reports the whole-square method failed one more try
SECRETS = ("GEMINI_API_KEY", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY")
WATER = np.array([[63, 143, 184], [79, 158, 196], [102, 179, 207], [94, 168, 200]], np.int16)  # the drawing's water colours
CACHE = "public, max-age=31536000, immutable"
# open ground in the plain drawing: bare ground, beach sand, grass
GROUND = {
    "bare": ((219, 213, 199), (217, 209, 191)),
    "sand": ((239, 223, 174), (226, 206, 154)),
    "grass": ((166, 198, 158), (156, 199, 122), (142, 202, 110)),
}


def ready() -> bool:
    """Whether self-repair may run here: its secrets are set, and this isn't a release's rehearsal (which holds
    production's secrets and would spend real money and repaint the real map)."""
    return os.environ.get("AGC_RUN") != "rehearsal" and all(os.environ.get(n) for n in SECRETS)


def square(x: float, y: float) -> tuple[int, int]:
    """The top-left tile of the 4 x 4 tiles (at the deepest level) whose middle is nearest the spot."""
    tx = min(max(round(x / TILE) - 2, 0), math.ceil(W / TILE) - 4)
    ty = min(max(round(y / TILE) - 2, 0), math.ceil(H / TILE) - 4)
    return tx, ty


def _tile(layer: str, level: int, tx: int, ty: int) -> Image.Image | None:
    r = httpx.get(f"{TILES}/{layer}_files/{level}/{tx}_{ty}.webp", timeout=30)
    if r.status_code == 404:
        return None
    r.raise_for_status()
    return Image.open(io.BytesIO(r.content)).convert("RGBA")


def look(tx: int, ty: int) -> tuple[Image.Image, Image.Image] | None:
    """The art of the square and the plain drawing of the same ground, both 2048 px. None where the art doesn't cover
    the whole square (the edge of the painted map, open sea)."""
    art = Image.new("RGBA", (SIDE, SIDE))
    for dx in range(4):
        for dy in range(4):
            t = _tile(ART, LMAX, tx + dx, ty + dy)
            if t is None or t.size != (TILE, TILE):
                return None
            art.paste(t, (dx * TILE, dy * TILE))
    bx, by = tx * TILE // 2, ty * TILE // 2  # the same ground in the drawing, which is half the size
    plain = Image.new("RGBA", (SIDE // 2 + TILE, SIDE // 2 + TILE))
    for px in range(bx // TILE, (bx + SIDE // 2 - 1) // TILE + 1):
        for py in range(by // TILE, (by + SIDE // 2 - 1) // TILE + 1):
            t = _tile(PLAIN, LMAX - 1, px, py)
            if t is not None:
                plain.paste(t, ((px - bx // TILE) * TILE, (py - by // TILE) * TILE))
    plain = plain.crop((bx % TILE, by % TILE, bx % TILE + SIDE // 2, by % TILE + SIDE // 2)).resize((SIDE, SIDE), Image.Resampling.BICUBIC)
    return art, plain


def water(plain: Image.Image) -> np.ndarray:
    """Where the drawing has water (sea, river, tank), as 0..1, a little wider than drawn and soft at the edge."""
    a = np.asarray(plain.convert("RGB")).astype(np.int16)
    m = np.zeros(a.shape[:2], bool)
    for c in WATER:  # one colour at a time: the worker has 1 GB, and a 2048 px square is 4 million pixels
        m |= np.abs(a - c).sum(-1) < 36
    im = Image.fromarray(m.astype(np.uint8) * 255).filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.GaussianBlur(4))
    return np.asarray(im).astype(np.float32) / 255


def _jpeg(im: Image.Image, side: int) -> dict[str, Any]:
    buf = io.BytesIO()
    im.convert("RGB").resize((side, side), Image.Resampling.LANCZOS).save(buf, "JPEG", quality=90)
    return {"inlineData": {"mimeType": "image/jpeg", "data": base64.b64encode(buf.getvalue()).decode()}}


def _gemini(model: str, parts: list[dict[str, Any]], config: dict[str, Any]) -> list[dict[str, Any]]:
    r = httpx.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]},
        json={"contents": [{"role": "user", "parts": parts}], "generationConfig": config},
        timeout=300,
    )
    r.raise_for_status()
    cands = r.json().get("candidates") or [{}]
    return (cands[0].get("content") or {}).get("parts") or []


def _ask(prompt: str, images: list[Image.Image], fields: dict[str, str]) -> dict[str, Any]:
    """One question to the vision model, answered as JSON with these fields (name -> BOOLEAN, STRING, or ARRAY of whole numbers)."""
    kinds = {k: {"type": "ARRAY", "items": {"type": "INTEGER"}} if v == "ARRAY" else {"type": v} for k, v in fields.items()}
    schema = {"type": "OBJECT", "properties": kinds, "required": list(fields)}
    parts = _gemini(
        VISION,
        [{"text": prompt}, *[_jpeg(im, 1024) for im in images]],
        {"responseMimeType": "application/json", "responseSchema": schema, "temperature": 0},
    )
    return json.loads("".join(p.get("text", "") for p in parts))


def where(x: float, y: float, tx: int, ty: int) -> str:
    u, v = (x - tx * TILE) / SIDE, (y - ty * TILE) / SIDE
    return f"{round(u * 100)}% from the left and {round(v * 100)}% from the top"


def inspect(art: Image.Image, plain: Image.Image, kind: str, note: str, spot: str) -> dict[str, Any]:
    """-> fault (is the art really wrong there), what (one sentence), box (around the fault: [ymin, xmin, ymax, xmax], 0 to 1000)."""
    return _ask(
        "The FIRST image is a square of a large isometric map of Chennai, painted by an image model tile by tile. The SECOND is "
        "the plain drawing of the same ground from map data: the true layout (buildings, roads, water, open ground).\n"
        f'A visitor flagged a fault at the spot {spot} of the first image. They chose "{kind}" and wrote: "{note or "(nothing)"}".\n'
        "Decide whether the painting really has a visible fault at or near that spot. Faults are things like: a straight-edged "
        "rectangle of different ground colour or texture, a hard straight line where two tiles meet, a building or road cut "
        "in half or doubled, a blurred or smeared patch, ground that contradicts the plain drawing (grass or sand where it "
        "shows bare ground, or the reverse), or something large that the plain drawing does not have at that place: a railway "
        "line, a train, a flyover, a road, a building or water where the drawing shows ordinary streets, buildings or open "
        "ground. Ordinary variety in buildings, people, trees and vehicles on roads is not a fault, and invented small "
        "details (a stall, a sign, a parked car) are fine. If you see no such fault near the spot, say so.\n"
        "Answer with: fault (true or false); what (one sentence naming what is wrong and where in the image, or why it is "
        "fine); box (the smallest rectangle of the first image that holds the whole fault together with every building, "
        "road or object the fault cuts through or spoils, as [ymin, xmin, ymax, xmax], each a whole number from 0 to 1000 "
        "measured from the top left of the image; [0, 0, 0, 0] when there is no fault).",
        [art, plain],
        {"fault": "BOOLEAN", "what": "STRING", "box": "ARRAY"},
    )


Hole = tuple[int, int, int, int]  # x0, y0, x1, y1 in the square's pixels


def hole(box: Any) -> Hole | None:
    """The rectangle to repaint: the fault's box and a margin, kept off the square's sides so finished art surrounds it.
    Its edges lie on whole percent of the square (widened outward to them), so the painter's prompt, which names them in
    percent, and the blend agree to the pixel. None when the model gave no usable box, or one hard against the square's
    side: then nothing is repainted, rather than art the report may not be about."""
    try:
        ymin, xmin, ymax, xmax = (float(n) * SIDE / 1000 for n in box)
    except (TypeError, ValueError):
        return None
    if xmax - xmin < 16 or ymax - ymin < 16:
        return None
    lo, hi = math.ceil(100 * EDGE / SIDE), math.floor(100 * (SIDE - EDGE) / SIDE)  # in percent of the square
    left, top = max(lo, math.floor(100 * (xmin - GROW) / SIDE)), max(lo, math.floor(100 * (ymin - GROW) / SIDE))
    right, bottom = min(hi, math.ceil(100 * (xmax + GROW) / SIDE)), min(hi, math.ceil(100 * (ymax + GROW) / SIDE))
    if (right - left) * SIDE < 128 * 100 or (bottom - top) * SIDE < 128 * 100:  # the box is in the square's outer edge
        return None
    x0, y0, x1, y1 = (round(p * SIDE / 100) for p in (left, top, right, bottom))
    return (x0, y0, x1, y1)


TILE_PROMPT = (  # the prompt the whole map was painted with (ai_tile.py)
    "You are redrawing one tile of a large isometric pixel-art map of Chennai, India.\nThe input image is a clean procedural"
    " render: treat it as the exact layout. Every building footprint, building height,\nroad, railway, tree, water body, the"
    " beach and the sea must stay in exactly the same position, size and shape, because\nneighbouring tiles must line up. Do"
    " not add, remove, move or resize buildings or roads.\nStrict rules: open grass fields stay open grass with no buildings"
    " on them; sand stays sand; only draw sea where the input\nalready shows sea; empty ground stays empty apart from small "
    "street furniture; every building in the input keeps its exact\noutline and number of floors; nothing new taller than a "
    "person may appear outside existing building footprints, except\ntrees, poles, stalls, vehicles and people. Add detail O"
    "N the existing shapes, never new shapes.\n\nRedraw it as rich, hand-made isometric pixel art in the spirit of SimCity 20"
    "00 and RollerCoaster Tycoon, at a much\nhigher level of detail: window frames and iron window grills, sunshades over wi"
    "ndows, balconies with railings,\nground-floor shopfronts on busy streets with colourful signboards, awnings and rolling"
    " shutters, faded paint and dark\nmonsoon stains on walls, black Sintex water tanks and laundry lines on terraces, compo"
    "und walls and gates, power poles and\nwires, auto-rickshaws, two-wheelers, buses, pedestrians, street vendors, tea stal"
    "ls, crowds and stalls on the Marina beach,\nwaves with foam. Warm South Indian afternoon light from the left, consisten"
    "t 2:1 isometric angle, crisp pixels, no blur,\nno text overlays, no border, no perspective change. Output only the redr"
    "awn tile."
)
HOLE_PROMPT = (
    "Most of the input is ALREADY finished art. One rectangular region of it is still the flat placeholder render (flat "
    "colours, untextured boxes): it starts {l}% from the left and {t}% from the top and ends {r}% from the left and {b}% from "
    "the top. Redraw ONLY that region, in the same finished style, so that it continues the finished art around it without a "
    "visible join: a building, road, wall or tree that crosses the region's edge carries on through it unbroken, with the "
    "same ground colour and texture, palette, lighting, outline style and density of detail. Leave the finished art outside "
    "the region as it is. Open ground in the region must look like the open ground beside it, as one continuous surface "
    "with no straight edges, bands or rectangles. Add no crowds, markets, vehicles, railways, buildings or roads that the "
    "placeholder does not show. Every road, lane and building the placeholder shows inside the region must be drawn, in the "
    "same place and at the same size: none may be dropped, merged or moved. The flat colours, untextured boxes and stick "
    "figures of the placeholder must not survive. Do not draw water where the placeholder shows none."
)


def _percent(h: Hole) -> dict[str, int]:
    return {k: round(100 * n / SIDE) for k, n in zip("ltrb", h, strict=True)}


def paint(art: Image.Image, plain: Image.Image, what: str, h: Hole) -> Image.Image | None:
    """The hole painted afresh, the way the map itself was made: the plain drawing inside it, the finished art everywhere
    else for the model to continue. Editing the faulty art in place changes too little; repainting the whole square
    changes every building in it."""
    given = art.convert("RGB").copy()
    given.paste(plain.convert("RGB").crop(h), h[:2])
    parts = _gemini(
        PAINTER,
        [
            {
                "text": f"{TILE_PROMPT}\n{HOLE_PROMPT.format(**_percent(h))}\n"
                f"An earlier painting of this region had this fault, which must not come back: {what}"
            },
            _jpeg(given, 1024),
        ],
        {"responseModalities": ["IMAGE"], "imageConfig": {"aspectRatio": "1:1", "imageSize": "2K"}},
    )
    for p in parts:
        blob = p.get("inlineData") or p.get("inline_data")
        if blob:
            return Image.open(io.BytesIO(base64.b64decode(blob["data"]))).convert("RGB").resize((SIDE, SIDE), Image.Resampling.LANCZOS)
    return None


def _inside(h: Hole) -> np.ndarray:
    """Each pixel's distance inside the hole's edge (negative outside it)."""
    n = np.arange(SIDE, dtype=np.float32)
    dx, dy = np.minimum(n - h[0], h[2] - 1 - n), np.minimum(n - h[1], h[3] - 1 - n)
    return np.minimum(dy[:, None], dx[None, :])


def _blur(a: np.ndarray, radius: float) -> np.ndarray:
    """Gaussian blur of a 0..1 array."""
    im = Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(radius))
    return np.asarray(im).astype(np.float32) / 255


def _ground_like(a: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Which pixels are lit ground (an earth or grass hue; never blue, red or dark, which are water, roofs, people, foliage
    in shade and shadows), and every pixel's brightness."""
    r, g, b = (a[..., c].astype(np.int16) for c in range(3))
    lum = ((r + g + b) / 3).astype(np.float32)
    return (lum > 110) & (b <= np.minimum(r, g) + 12) & (g > r * 0.62), lum


def lay(art: Image.Image, new: Image.Image, plain: Image.Image, h: Hole) -> Image.Image:
    """The repainted hole laid into the old art: nothing outside the hole, nothing on water, a soft edge just inside it.
    The repaint is first brought to the old art's tone (the median of their differences on a band round the hole, so
    art the painter redrew there, which it was asked to leave, doesn't sway it), and then the hole's open ground takes
    the colour of the same kind of ground just outside it, with a trace of its own shading, so a repaired patch isn't a
    shade warmer or sandier than what surrounds it."""
    inside = _inside(h)
    m = np.clip(inside / FEATHER, 0, 1) * (1 - water(plain))
    band = (inside < 0) & (inside > -60)
    was = np.asarray(art.convert("RGB"))
    out = np.asarray(art).copy()  # RGBA bytes; one channel at a time below, to stay small
    fresh = np.asarray(new)
    for c in range(3):
        old = out[..., c].astype(np.float32)
        ch = fresh[..., c].astype(np.float32)
        ch += float(np.clip(np.median(old[band] - ch[band]), -18, 18))
        out[..., c] = np.clip(old + (ch - old) * m, 0, 255).astype(np.uint8)
    like_new, lum = _ground_like(out)
    like_old, _ = _ground_like(was)
    p = np.asarray(plain.convert("RGB")).astype(np.int16)
    kinds = {}
    for name, colours in GROUND.items():
        k = np.zeros(p.shape[:2], bool)
        for c in colours:
            k |= np.abs(p - np.array(c, np.int16)).sum(-1) < 30
        kinds[name] = k
    del p
    open_ground = np.logical_or.reduce(list(kinds.values()))
    clear = (
        np.asarray(Image.fromarray(open_ground.astype(np.uint8) * 255).filter(ImageFilter.MinFilter(21))) > 0
    )  # off whatever stands there
    around = (inside < 0) & (inside > -260)
    for k in kinds.values():
        w = _blur((k & clear & like_new).astype(np.float32), 1.5)
        sample = k & clear & like_old & around
        if sample.sum() < 3000 or ((w > 0.5) & (m > 0.5)).sum() < 3000:
            continue  # too little of this ground inside the hole, or beside it, to go by
        near = _blur(lum / 255 * w, 48) / np.maximum(_blur(w, 48), 0.02) * 255  # the ground's own brightness nearby
        shade = np.clip(lum / np.maximum(near, 1), 0.94, 1.05)
        del near
        w *= m
        for c in range(3):
            ch = out[..., c].astype(np.float32)
            tone = float(np.median(was[..., c][sample]))
            out[..., c] = np.clip(ch + (shade * tone - ch) * w, 0, 255).astype(np.uint8)
    return Image.fromarray(out, "RGBA")


def judge(art: Image.Image, fixed: Image.Image, plain: Image.Image, what: str, h: Hole) -> dict[str, Any]:
    """-> better (the fault is gone or less visible), worse (a visitor would find the picture worse than before), why."""
    at = _percent(h)
    return _ask(
        "Three images of the same square of an isometric map of Chennai: FIRST the painting as it was, SECOND a repaired "
        "version, THIRD the plain drawing from map data (the true layout).\n"
        f"The fault that was to be repaired: {what}\n"
        f"Only a rectangle was repainted: from {at['l']}% to {at['r']}% across and {at['t']}% to {at['b']}% down. Everything "
        "outside it is unchanged.\n"
        "Judge it as a visitor looking at the map would. The map repairs itself a little at a time, so the test is whether "
        "this repair leaves the picture no worse than it was, not whether it is perfect. The repainted rectangle may show "
        "its buildings, vehicles, trees and small details differently from before. A faint change of ground tone, a soft "
        "join, or a building drawn differently are acceptable.\n"
        "Answer with: better (true only if that fault is gone or clearly less visible in the second image); worse (true only "
        "if, taken as a whole, a visitor would find the second image worse than the first: the repair draws the eye more "
        "than the fault it replaced, or it put in something plainly wrong (a railway, train, water or flyover where the "
        "third image has none), or it left a hard straight edge, a smear, a garbled patch or text); why (one sentence).",
        [art, fixed, plain],
        {"better": "BOOLEAN", "worse": "BOOLEAN", "why": "STRING"},
    )


def consider(x: float, y: float, kind: str, note: str) -> dict[str, Any]:
    """Everything short of publishing, for one spot. -> status (redrawn, no_fault, skipped or failed), what, the square
    (tx, ty), and for a repaint the old and new art and the hole that was repainted."""
    tx, ty = square(x, y)
    out: dict[str, Any] = {"tx": tx, "ty": ty}
    if kind not in ART_KINDS:
        return out | {"status": "skipped", "what": f"A “{kind}” report isn't about the painting; left for a person."}
    seen = look(tx, ty)
    if seen is None:
        return out | {"status": "skipped", "what": "The spot is at the edge of the painted map or in open sea."}
    art, plain = seen
    u, v = x - tx * TILE, y - ty * TILE
    if water(plain)[int(v) % SIDE, int(u) % SIDE] > 0.5:
        return out | {"status": "skipped", "what": "The spot is on water, which is one laid texture and isn't repainted."}
    found = inspect(art, plain, kind, note, where(x, y, tx, ty))
    if not found["fault"]:
        return out | {"status": "no_fault", "what": found["what"][:900]}
    h = hole(found.get("box"))
    if h is None:
        said = f"The vision model saw a fault but not where it lies, so nothing was repainted; left for a person. Seen: {found['what']}"
        return out | {"status": "skipped", "what": said[:900]}
    what, why, last = found["what"], "The painter returned no image.", art
    for _ in range(ROUNDS):  # each try is a fresh painting; the first that passes is used
        new = paint(art, plain, what, h)
        if new is None:
            continue
        last = lay(art, new, plain, h)
        verdict = judge(art, last, plain, what, h)
        why = verdict["why"]
        if verdict["better"] and not verdict["worse"]:
            return out | {"status": "redrawn", "what": what[:900], "art": art, "fixed": last, "hole": h}
    said = f"Repair not used ({why}). Seen: {what}"[:900]
    return out | {"status": "failed", "what": said, "art": art, "fixed": last, "hole": h}


# ---------------------------------------------------------------- publishing


def _dims(level: int) -> tuple[int, int]:
    f = 2 ** (LMAX - level)
    return math.ceil(W / f), math.ceil(H / f)


def _webp(im: Image.Image) -> bytes:
    buf = io.BytesIO()
    im.save(buf, "WEBP", quality=86, method=4)  # as tile.py saves them
    return buf.getvalue()


def publish(fixed: Image.Image, tx: int, ty: int, tag: str, h: Hole | None = None) -> int:
    """Replace the square's tiles that the hole touches (all 16 without one) and rebuild every smaller tile above them, as
    tile.py builds them (each from its four children, halved). Every replaced tile is first copied under
    backups/redraws/<tag>/. -> how many tiles were written."""
    import boto3  # here, so the web process never loads it

    s3 = boto3.client(
        "s3",
        endpoint_url=R2_ENDPOINT,
        region_name="auto",
        aws_access_key_id=os.environ["R2_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["R2_SECRET_ACCESS_KEY"],
    )
    key = lambda level, x, y: f"tiles/{ART}_files/{level}/{x}_{y}.webp"  # noqa: E731

    def get(level: int, x: int, y: int) -> bytes | None:
        try:
            return s3.get_object(Bucket=BUCKET, Key=key(level, x, y))["Body"].read()
        except s3.exceptions.NoSuchKey:
            return None

    def put(level: int, x: int, y: int, im: Image.Image) -> None:
        old = get(level, x, y)
        if old is not None:
            s3.put_object(Bucket=BUCKET, Key=f"backups/redraws/{tag}/{level}/{x}_{y}.webp", Body=old, ContentType="image/webp")
        s3.put_object(Bucket=BUCKET, Key=key(level, x, y), Body=_webp(im), ContentType="image/webp", CacheControl=CACHE)

    fresh: dict[tuple[int, int], Image.Image] = {}
    for dx in range(4):
        for dy in range(4):
            if h is None or (h[0] < (dx + 1) * TILE and h[2] > dx * TILE and h[1] < (dy + 1) * TILE and h[3] > dy * TILE):
                fresh[(tx + dx, ty + dy)] = fixed.crop((dx * TILE, dy * TILE, (dx + 1) * TILE, (dy + 1) * TILE))
    written = 0
    for level in range(LMAX, -1, -1):
        for (x, y), im in fresh.items():
            put(level, x, y, im)
            written += 1
        if level == 0:
            break
        lw, lh = _dims(level - 1)
        above: dict[tuple[int, int], Image.Image] = {}
        for px, py in {(x // 2, y // 2) for x, y in fresh}:
            tw, th = min(TILE, lw - px * TILE), min(TILE, lh - py * TILE)
            big = Image.new("RGBA", (tw * 2, th * 2), (0, 0, 0, 0))
            for dx in (0, 1):
                for dy in (0, 1):
                    kid = fresh.get((px * 2 + dx, py * 2 + dy))
                    if kid is None:  # a child the repair didn't touch: its tile as it is in the bucket
                        raw = get(level, px * 2 + dx, py * 2 + dy)
                        kid = Image.open(io.BytesIO(raw)).convert("RGBA") if raw else None
                    if kid is not None:
                        big.paste(kid, (dx * TILE, dy * TILE))
            above[(px, py)] = big.resize((tw, th), Image.Resampling.BOX)
        fresh = above
    return written


# ---------------------------------------------------------------- the worker's step

CLAIM = """
WITH pick AS (
  SELECT id FROM reports
   WHERE map = 'x6' AND status = 'new' AND layer = 'ai' AND created_at < now() - interval '2 minutes'
   ORDER BY created_at FOR UPDATE SKIP LOCKED LIMIT 1)
UPDATE reports r SET status = 'filed' FROM pick WHERE r.id = pick.id
RETURNING r.id::text AS id, r.x, r.y, r.kind, r.note"""

# A report the first method (the whole square repainted) could not repair, or waved through, is looked at once more.
RETRY = """
WITH pick AS (
  SELECT d.id FROM redraws d JOIN reports r ON r.id = d.report_id
   WHERE d.method = 'square' AND d.status IN ('failed', 'no_fault') AND r.map = 'x6' AND r.layer = 'ai'
   ORDER BY d.n FOR UPDATE OF d SKIP LOCKED LIMIT 1)
UPDATE redraws d SET status = 'working', method = 'patch', what = '', created_at = now(), done_at = NULL
  FROM pick, reports r WHERE d.id = pick.id AND r.id = d.report_id
RETURNING r.id::text AS id, r.x, r.y, r.kind, r.note, d.id::text AS redraw, d.n"""


def step() -> bool:
    """Take the oldest report nobody has looked at (two minutes old, so its sender can still take it back) and see it
    through; with none waiting, and REDRAW_RETRY_OLD=1, one the first method failed. -> whether there was one. A report
    that can't be repaired stays 'filed' for a person, with the reason on its redraws row; one with no fault is
    dismissed; a repaired one is 'fixed'."""
    from .jobs import connect

    with connect() as conn:
        conn.execute(
            "UPDATE redraws SET status = 'failed', what = 'The worker stopped part-way through this repair.', done_at = now() "
            "WHERE status = 'working' AND created_at < now() - interval '30 minutes'"
        )
        busy = conn.execute(
            "SELECT count(*) AS c FROM redraws WHERE created_at > now() - interval '24 hours' "
            "AND status IN ('working', 'redrawn', 'failed')"
        ).fetchone()
        if busy and busy["c"] >= DAILY_MAX:
            return False  # enough paid redraws for one day: the rest wait, still new
        r = conn.execute(CLAIM).fetchone()
        again = None if r or not RETRY_OLD else conn.execute(RETRY).fetchone()
        r = r or again
        if not r:
            return False
        tx, ty = square(r["x"], r["y"])
        box = (tx * TILE, ty * TILE, tx * TILE + SIDE, ty * TILE + SIDE)
        near = conn.execute(
            "SELECT 1 FROM redraws WHERE status = 'redrawn' AND done_at > now() - interval '24 hours' "
            "AND x0 < %s AND x1 > %s AND y0 < %s AND y1 > %s LIMIT 1",
            (box[2], box[0], box[3], box[1]),
        ).fetchone()
        row = (
            {"id": again["redraw"], "n": again["n"]}
            if again
            else conn.execute(
                "INSERT INTO redraws (report_id, x0, y0, x1, y1, method) VALUES (%s, %s, %s, %s, %s, 'patch') RETURNING id::text AS id, n",
                (r["id"], *box),
            ).fetchone()
        )
        assert row is not None
    try:
        if near:
            res: dict[str, Any] = {"status": "skipped", "what": "This spot was redrawn within the last day; left for a person."}
        else:
            res = consider(r["x"], r["y"], r["kind"], r["note"])
            if res["status"] == "redrawn":
                publish(res["fixed"], tx, ty, row["id"], res.get("hole"))
    except Exception as e:  # noqa: BLE001 - recorded on the row; the report stays filed for a person
        log.error("self-repair failed", exc=e, report=r["id"])
        res = {"status": "failed", "what": f"{type(e).__name__}: {e}"[:900]}
    after = {"redrawn": "fixed", "no_fault": "dismissed"}.get(res["status"], "filed")
    with connect() as conn, conn.transaction():
        conn.execute("UPDATE redraws SET status = %s, what = %s, done_at = now() WHERE id = %s", (res["status"], res["what"], row["id"]))
        conn.execute("UPDATE reports SET status = %s WHERE id = %s", (after, r["id"]))
    log.event("report." + res["status"], f"report:{r['id']}", attrs={"kind": r["kind"]})
    return True


if __name__ == "__main__":  # try one spot: python -m app.redraw X Y KIND "note" --out DIR (no database, no tiles written)
    X, Y, kind_, note_ = float(sys.argv[1]), float(sys.argv[2]), sys.argv[3], sys.argv[4]
    out_dir = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else "."
    got = consider(X, Y, kind_, note_)
    print(json.dumps({k: v for k, v in got.items() if k not in ("art", "fixed")}, ensure_ascii=False))
    if "art" in got:
        got["art"].convert("RGB").save(f"{out_dir}/before.png")
        got["fixed"].convert("RGB").save(f"{out_dir}/after.png")
