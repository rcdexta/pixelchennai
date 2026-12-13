"""Search runs in the browser: the search core of web/public/viewer.js (between its two marks). GET /api/search/proof/<part>
runs that same core, from the viewer.js and data files this release serves, in QuickJS, on a few searches people rely
on, so agentcloud.toml's smoke check proves the search parts of features.toml on every release, its rehearsal included.
tests/test_search.py asks more of the same core."""

import json
import threading
from pathlib import Path
from typing import Any

import quickjs
from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse

from . import log

router = APIRouter()
# The files the browser gets: web/dist in production (the build copies web/public there), web/public on a mirror.
FILES = Path("web/dist") if (Path("web/dist") / "viewer.js").is_file() else Path("web/public")

# What the box lists, as runSearch builds it: the coordinates' row first, then the core's matches, each as [kind, name].
SEARCH = """
const D = JSON.parse(DATA); D.places.forEach(p => { p.k = `${norm(p.name)} ${norm(p.ta)} ${norm(p.area)}`; });
const IX = keyIndex(JSON.parse(INDEX));
function search(raw) {
  const ll = coords(raw, D.geo.bbox);
  const head = ll === 'outside' ? [['outside', '']] : ll ? [['coord', `${ll[0].toFixed(5)}, ${ll[1].toFixed(5)}`]] : [];
  return JSON.stringify(head.concat(matches(norm(raw), D.places, IX).map(([kind, e]) => [kind, kind === 'place' ? e.name : e[0]])));
}
"""

# Each part's searches: (what is typed, the row it must list, whether that row must come first).
CASES: dict[str, list[tuple[str, list[str], bool]]] = {
    "names": [
        ("Marina", ["place", "Marina Beach"], True),
        ("Marina", ["street", "Marina Beach Road"], False),
        ("Alwarpet", ["area", "Alwarpet"], False),
        ("Gajendra Circle", ["poi", "Gajendra Circle"], True),
        ("Tambaram", ["area", "Tambaram"], True),  # outside the map until the city grew south-west: now a locality on it
    ],
    "coordinates": [
        ("13.0500, 80.2824", ["coord", "13.05000, 80.28240"], True),
        ("80.2824 13.0500", ["coord", "13.05000, 80.28240"], True),
    ],
    "outside": [
        ("12.5000, 79.5000", ["outside", ""], True),
        ("Vandalur Zoo", ["outside", "Vandalur Zoo"], True),
    ],
    "forgiving": [
        ("Conran Smith Road", ["street", "Conron Smith Road"], False),
        ("Elliots", ["place", "Elliot's Beach"], True),
        ("Conran Smith", ["street", "Conran Smith Lane"], True),  # what the exact search found first still comes first
    ],
}


_lock = threading.Lock()
_proofs: dict[str, list[dict[str, Any]]] = {}


def proofs() -> dict[str, list[dict[str, Any]]]:
    """Each part's searches, what each listed first and whether it holds. Worked out once per process (about 4 s of
    QuickJS, begun at startup by warm()): the files don't change within a release, so a caller can't make it search again."""
    with _lock:
        if not _proofs:
            js = (FILES / "viewer.js").read_text(encoding="utf-8")
            ctx = quickjs.Context()
            ctx.eval(js[js.index("// search core: from here") : js.index("// search core: end")])
            ctx.set("DATA", (FILES / "viewer_x6.json").read_text(encoding="utf-8"))
            ctx.set("INDEX", (FILES / "search_x6.json").read_text(encoding="utf-8"))
            ctx.eval(SEARCH)
            seen: dict[str, list[list[str]]] = {}
            for part, cases in CASES.items():
                _proofs[part] = []
                for typed, row, first in cases:
                    listed = seen.get(typed) or seen.setdefault(typed, json.loads(ctx.eval(f"search({json.dumps(typed)})")))
                    holds = (listed[:1] == [row]) if first else row in listed
                    _proofs[part].append({"search": typed, "expects": row, "first": first, "listed": listed[:3], "holds": holds})
        return _proofs


def warm() -> None:
    """Works the proofs out in the background at startup, so the check's request finds them ready."""

    def run() -> None:
        try:
            proofs()
        except Exception as e:  # noqa: BLE001 - the route tries again, and answers 500 if it fails there too
            log.error("search proof didn't run", exc=e)

    threading.Thread(target=run, daemon=True).start()


@router.get("/api/search/proof/{part}")
def search_proof(part: str) -> JSONResponse:
    """Runs the page's own search on a few searches for one part of search (names, coordinates, outside, forgiving):
    200 with each search and what it listed when all hold, 500 naming the ones that don't."""
    if part not in CASES:
        raise HTTPException(404, "No such part of search: names, coordinates, outside or forgiving.")
    cases = proofs()[part]
    if all(c["holds"] for c in cases):
        return JSONResponse({"part": part, "cases": cases})
    log.error("search proof failed", part=part, failed=[c["search"] for c in cases if not c["holds"]])
    return JSONResponse({"error": {"code": "search_broken", "message": f"Search's {part} part doesn't hold."}, "cases": cases}, 500)
