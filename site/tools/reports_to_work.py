"""Turn new map reports into asks on the app's Work, until agent.cloud lets an app file its own (agc-feedback#373).

usage: AGC_HOME=~/.agc-homes/pixel-chennai uv run python tools/reports_to_work.py [--app URL] [--map x|x6] [--file]
  Without --file it only prints the asks it would file. Content faults (Wrong place, Other) become asks for the builder;
  art faults (Seam, Sea, Looks off) wait for the redraw worker, since no code change repaints a tile. A report already
  named in an item's title ("report #12") is skipped, so running it again files nothing twice.
"""

import argparse
import json
import subprocess
import urllib.request

CONTENT = {"Wrong place", "Other"}


def get(url: str) -> object:
    with urllib.request.urlopen(url, timeout=30) as r:  # noqa: S310 - the app's own https address
        return json.load(r)


def lat_lng(geo: dict, x_ai: float, y_ai: float) -> tuple[float, float]:
    """AI-layer px -> lat/lng with the viewer's own fit (viewer_x.json geo; the procedural layer is half the AI's size)."""
    u, w = (x_ai / 2 - geo["p0"][0]) / 1e5, (y_ai / 2 - geo["p0"][1]) / 1e5
    t = [1, u, w, u * u, u * w, w * w]
    return sum(a * b for a, b in zip(geo["gla"], t, strict=True)), sum(a * b for a, b in zip(geo["glo"], t, strict=True))


def agc(*args: str) -> dict:
    out = subprocess.run(["agc", *args], capture_output=True, text=True, check=False)  # noqa: S603, S607 - agc on PATH, our own arguments
    return json.loads(out.stdout or "{}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", default="https://pixel-chennai.ac0.app")
    ap.add_argument("--map", default="x", choices=["x", "x6"])
    ap.add_argument("--file", action="store_true", help="file the asks (default: only print them)")
    a = ap.parse_args()
    data = "viewer_x.json" if a.map == "x" else "viewer_x6.json"
    geo = get(f"{a.app}/{data}")["geo"]
    reports = [r for r in get(f"{a.app}/api/issues?map={a.map}") if r["status"] == "new" and r["kind"] in CONTENT]
    items = (agc("work", "list").get("data") or {}).get("items", [])
    titles = " ".join(str(i.get("title", "")) for i in items)
    for r in sorted(reports, key=lambda r: r["n"]):
        if f"report #{r['n']}" in titles:
            continue
        lat, lng = lat_lng(geo, r["x"], r["y"])
        title = f"Map report #{r['n']}: {r['kind'].lower()} near {lat:.4f}, {lng:.4f}"
        ask = (
            f"{title}\n"
            f'A visitor flagged this on the map: "{r["note"] or "(no note)"}". When it\'s done, what the visitor saw there is fixed: '
            f"a place pin, label or blurb in viewer_data (out/viewer_x.json and its search index), not the tile art.\n"
            f"How to test: open the mirror at /?lat={lat:.5f}&lng={lng:.5f}&zoom=0.9 and check the spot; agc check passes.\n"
            f"After merge (a person): look at the same spot on the live map."
        )
        print(("filing: " if a.file else "would file: ") + title)
        if a.file:
            done = agc("work", "ask", ask)
            print("  ->", (done.get("data") or {}).get("number"), (done.get("error") or {}).get("code", ""))


if __name__ == "__main__":
    main()
