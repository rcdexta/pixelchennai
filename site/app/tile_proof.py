"""Exercise the shipped viewer's tile URL hook without fetching the tile images."""

import json
import os
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import quickjs
from fastapi import APIRouter
from fastapi.responses import JSONResponse

from . import log

router = APIRouter()
# Vite serves the source HTML on a mirror and copies public scripts into its production build.
WEB = Path("web")


class ViewerScript(HTMLParser):
    dataset: dict[str, str]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attrs_by_name = dict(attrs)
        if tag == "script" and urlsplit(attrs_by_name.get("src") or "").path == "/viewer.js":
            self.dataset = {k[5:]: v for k, v in attrs if k.startswith("data-") and v is not None}


# Only the DZI interface used by the URL hook. The hook itself comes from the viewer shipped to browsers.
TILE_SOURCE = """
class DziTileSource {
  constructor(tilesUrl, maxLevel, width) { this.tilesUrl = tilesUrl; this.maxLevel = maxLevel; this.width = width; }
  getTileWidth() { return this.width; }
  getTileUrl(level, x, y) { return `${this.tilesUrl}${level}/${x}_${y}.webp`; }
}
const OpenSeadragon = { DziTileSource, setImageFormatsSupported() {} };
const document = { currentScript: { dataset: JSON.parse(DATASET) }, documentElement: { style: {} }, body: { style: {} } };
const location = { search: '' };
const URLSearchParams = class { get() { return null; } };
function tileUrl(layer, shift, aiX, aiY) {
  const image = layerSrc(CFG[layer]).Image;
  const maxLevel = Math.ceil(Math.log2(Math.max(image.Size.Width, image.Size.Height)));
  const tile = new DziTileSource(image.Url, maxLevel, Number(image.TileSize));
  const side = tile.getTileWidth() * 2 ** shift * (layer === 'base' ? 2 : 1);
  return tile.getTileUrl(maxLevel - shift, Math.floor(aiX / side), Math.floor(aiY / side));
}
"""


def refresh_mismatches(html: str, js: str) -> list[dict[str, str | int]]:
    page = ViewerScript()
    page.feed(html)
    ctx = quickjs.Context()
    ctx.set("DATASET", json.dumps(page.dataset))
    ctx.eval(TILE_SOURCE)
    ctx.eval(js[js.index("const CFG = Object.assign(") : js.index("const v = window.viewer =")])
    cases = [
        # AI-image coordinates at Kathipara Urban Square and Marina Beach. Kathipara intersects both recorded redraws
        # (flyovers and the soft edge), even three levels out. Marina's sampled tiles should keep the original URL.
        ("Kathipara", 211800, 216344, "-f1-g2"),
        ("Marina Beach", 238800, 162302, ""),
    ]
    mismatches = []
    for place, x, y, suffix in cases:
        expected = page.dataset["tv"] + suffix
        for layer in ("ai", "base"):
            for shift in (0, 3):
                url = ctx.eval(f'tileUrl("{layer}", {shift}, {x}, {y})')
                if parse_qs(urlsplit(url).query).get("v") != [expected]:
                    mismatches.append({"place": place, "layer": layer, "levels_out": shift, "expected_v": expected, "url": url})
    return mismatches


def proof() -> list[dict[str, str | int]]:
    built = not os.environ.get("API_PORT") and (WEB / "dist" / "index.html").is_file()
    html = (WEB / ("dist/index.html" if built else "index.html")).read_text(encoding="utf-8")
    js = (WEB / ("dist" if built else "public") / "viewer.js").read_text(encoding="utf-8")
    return refresh_mismatches(html, js)


@router.get("/api/map/proof/refresh-redrawn-tiles", include_in_schema=False)
def refresh_proof() -> JSONResponse:
    mismatches = proof()
    if mismatches:
        log.error("tile refresh proof failed", mismatches=mismatches)
        return JSONResponse({"mismatches": mismatches}, status_code=500)
    return JSONResponse({"mismatches": []})
