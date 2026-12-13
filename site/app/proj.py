"""The map's projection, on the server: latitude and longitude to AI-layer art pixels, and whether a point is on the map.

The x6 render was drawn in UTM zone 44N (WGS 84). Its affine from UTM metres to the drawing's pixels is the one the page
already carries as `mini.A` in viewer_x6.json (the locator uses it): x = 4E - 4N + 4203648, y = -2E - 2N + 3811456. The
AI layer has twice the drawing's pixels, so a metre east is (8, -4) art pixels and a metre north (-8, -4), metro.js's K = 8.
metro_x6.json's points were made the same way (tests/test_bus.py checks the affine against viewer_x6.json and the
landmarks against their pins).

The map's outline is the art itself: cover_x6.json says which 512-pixel cells of the AI layer are painted (the page uses it
to skip the plain drawing under the art). A point is on the map when its cell is painted.
"""

import json
import math
from functools import cache
from pathlib import Path

# UTM metres -> drawing pixels (viewer_x6.json mini.A); the art is twice the drawing
A = (4.0, -4.0, 4203648.0, -2.0, -2.0, 3811456.0)
ART = 2
ZONE = 44

_a = 6378137.0
_f = 1 / 298.257223563
_k0 = 0.9996
_e2 = _f * (2 - _f)
_ep2 = _e2 / (1 - _e2)
_lam0 = math.radians(ZONE * 6 - 183)


def utm(lat: float, lon: float) -> tuple[float, float]:
    """WGS 84 latitude and longitude to UTM zone 44N easting and northing, in metres (Snyder's series; millimetres here)."""
    phi, lam = math.radians(lat), math.radians(lon)
    s, c = math.sin(phi), math.cos(phi)
    n = _a / math.sqrt(1 - _e2 * s * s)
    t = math.tan(phi) ** 2
    cc = _ep2 * c * c
    a = c * (lam - _lam0)
    e2 = _e2
    m = _a * (
        (1 - e2 / 4 - 3 * e2**2 / 64 - 5 * e2**3 / 256) * phi
        - (3 * e2 / 8 + 3 * e2**2 / 32 + 45 * e2**3 / 1024) * math.sin(2 * phi)
        + (15 * e2**2 / 256 + 45 * e2**3 / 1024) * math.sin(4 * phi)
        - (35 * e2**3 / 3072) * math.sin(6 * phi)
    )
    east = _k0 * n * (a + (1 - t + cc) * a**3 / 6 + (5 - 18 * t + t * t + 72 * cc - 58 * _ep2) * a**5 / 120) + 500000
    north = _k0 * (
        m
        + n
        * math.tan(phi)
        * (a * a / 2 + (5 - t + 9 * cc + 4 * cc * cc) * a**4 / 24 + (61 - 58 * t + t * t + 600 * cc - 330 * _ep2) * a**6 / 720)
    )
    return east, north


def ll_to_px(lat: float, lon: float) -> tuple[float, float]:
    """Latitude and longitude to AI-layer art pixels."""
    e, n = utm(lat, lon)
    return ART * (A[0] * e + A[1] * n + A[2]), ART * (A[3] * e + A[4] * n + A[5])


def px_to_en(x: float, y: float) -> tuple[float, float]:
    """AI-layer art pixels back to UTM metres (for distances: a pixel pair's UTM gap is metres on the ground)."""
    u, w = x / ART - A[2], y / ART - A[5]
    det = A[0] * A[4] - A[1] * A[3]
    return (A[4] * u - A[1] * w) / det, (A[0] * w - A[3] * u) / det


def metres(dx: float, dy: float) -> float:
    """The ground distance of a step of (dx, dy) art pixels."""
    e = (dx / 8 - dy / 4) / 2
    n = (-dx / 8 - dy / 4) / 2
    return math.hypot(e, n)


def _public(name: str) -> Path:
    # web/dist in production (the build copies web/public there), web/public on a mirror and in tests
    built = Path("web/dist") / name
    return built if built.is_file() else Path(__file__).resolve().parent.parent / "web" / "public" / name


@cache
def _cover() -> tuple[int, int, int, list[list[int]]]:
    d = json.loads(_public("cover_x6.json").read_text(encoding="utf-8"))
    return d["px"], d["w"], d["h"], d["rows"]


def on_map(x: float, y: float) -> bool:
    """Is this art pixel on a painted cell of the map?"""
    px, w, h, rows = _cover()
    cx, cy = math.floor(x / px), math.floor(y / px)
    if cx < 0 or cy < 0 or cx >= w or cy >= h:
        return False
    row = rows[cy]
    return any(row[i] <= cx < row[i + 1] for i in range(0, len(row), 2))
