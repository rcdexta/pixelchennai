"""The map's places and search, on the real data: the search core of web/public/viewer.js (between its two marks) runs in
node against viewer_x6.json and search_x6.json, as the page runs it."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from PIL import Image

PUBLIC = Path(__file__).resolve().parent.parent / "web" / "public"
PLACES = json.loads((PUBLIC / "viewer_x6.json").read_text(encoding="utf-8"))["places"]


def search(*queries: str) -> list[list[list[str]]]:
    """Each query's results as [kind, name, area or what] rows, in the order the search box lists them."""
    js = (PUBLIC / "viewer.js").read_text(encoding="utf-8")
    core = js[js.index("// search core: from here") : js.index("// search core: end")]
    script = core + (
        "const fs = require('fs'), [dir, qs] = process.argv.slice(1);\n"
        "const D = JSON.parse(fs.readFileSync(dir + '/viewer_x6.json', 'utf8'));\n"
        "D.places.forEach(p => { p.k = `${norm(p.name)} ${norm(p.ta)} ${norm(p.area)}`; });\n"
        "const ix = keyIndex(JSON.parse(fs.readFileSync(dir + '/search_x6.json', 'utf8')));\n"
        "const row = ([kind, e]) => kind === 'place' ? [kind, e.name, e.area] : kind === 'poi' ? [kind, e[0], e[4]]"
        " : kind === 'street' ? [kind, e[0], e[5]] : [kind, e[0], ''];\n"
        "console.log(JSON.stringify(JSON.parse(qs).map(q => matches(norm(q), D.places, ix).map(row))));\n"
    )
    node = shutil.which("node")
    if node is None:
        pytest.skip("node isn't installed")
    run = subprocess.run([node, "-e", script, str(PUBLIC), json.dumps(queries)], capture_output=True, text=True, timeout=60)  # noqa: S603
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


def test_the_four_new_places_have_a_pin_a_picture_and_both_names() -> None:
    by_name = {p["name"]: p for p in PLACES}
    for name, ta, area, cat, x, y in [
        ("Annai Velankanni Shrine", "அன்னை வேளாங்கண்ணி ஆலயம்", "Besant Nagar", "heritage", 140134, 96349),
        ("Kathipara Urban Square", "கத்திப்பாரா நகர்ப்புறச் சதுக்கம்", "Guindy", "landmarks", 105900, 108172),
        ("Madras Crocodile Bank", "சென்னை முதலைப் பண்ணை", "East Coast Road", "coast", 238279, 158829),
        ("Adyar", "அடையாறு", "South Chennai", "areas", 129833, 96498),
    ]:
        p = by_name[name]
        assert (p["ta"], p["area"], p["cat"], p["x"], p["y"]) == (ta, area, cat, x, y)
    # every place, old and new: numbered in order, with its own 480 x 300 webp picture (its size read from the file: the
    # card shows it at 160 x 100) and a provenance.json entry saying where it was cut from. provenance.json states no size
    # of its own, so it can't disagree with the files.
    provenance = json.loads((PUBLIC / "places_x6" / "provenance.json").read_text(encoding="utf-8"))
    for p in PLACES:
        with Image.open(PUBLIC / p["img"]) as im:
            assert (im.format, im.size) == ("WEBP", (480, 300)), p["name"]
        assert provenance[p["img"]].startswith("cut from "), p["img"]
    assert not [k for k, v in provenance.items() if re.search(r"(shown|saved) at", v)]
    assert [p["n"] for p in PLACES] == list(range(1, len(PLACES) + 1))
    assert len({p["slug"] for p in PLACES}) == len(PLACES)


def test_the_page_loads_the_map_data_by_a_version_so_a_change_reaches_every_browser() -> None:
    page = (PUBLIC.parent / "index.html").read_text(encoding="utf-8")
    for name in ("viewer_x6.json", "search_x6.json"):
        loads = re.findall(rf'"/{re.escape(name)}(\?v=\d+)?"', page)
        assert loads and all(loads), f"{name} is loaded without a ?v= number: {loads}"
    preload = re.search(r'rel="preload" href="(/viewer_x6\.json[^"]*)"', page)
    assert preload and f'data-data="{preload.group(1)}"' in page  # the preload is the very address the viewer fetches


def test_search_forgives_spelling_spacing_and_punctuation() -> None:
    conran, elliots, kathipara, gajendra = search("Conran Smith Road", "Elliots", "Kathipara", "Gajendra Circle")
    assert ["street", "Conron Smith Road", "Gopalapuram"] in conran
    assert elliots[0] == ["place", "Elliot's Beach", "Besant Nagar"]
    assert kathipara[0] == ["place", "Kathipara Urban Square", "Guindy"]
    assert ["street", "Kathipara Interchange Flyover", "St. Thomas Mount Cantonment"] in kathipara
    assert gajendra[0] == ["poi", "Gajendra Circle", "Adyar"]


def test_tambaram_is_on_the_map_now_and_vandalur_zoo_says_it_is_outside() -> None:
    tambaram, zoo = search("Tambaram", "Vandalur Zoo")
    assert tambaram[0][:2] == ["area", "Tambaram"]  # the city grew south-west: Tambaram is a locality on the map, no longer "outside"
    assert not any(row[0] == "outside" for row in tambaram)
    assert ["poi", "Tambaram Sanatorium", ""] in tambaram  # what it found before is still there
    assert zoo == [["outside", "Vandalur Zoo", ""]]


def test_searches_that_worked_before_still_give_the_same_first_result() -> None:
    # each first result as the search before forgiving spelling gave it (main at v40); "Conran Smith" still finds the Lane first
    before = {
        "Marina": ["place", "Marina Beach", "Marina"],
        "Anna Salai": ["street", "Anna Salai (Mount Road)", "Lotus Colony"],
        "Mylapore": ["place", "Mylapore", "Central Chennai"],
        "T Nagar": ["place", "T. Nagar", "T. Nagar"],
        "Kapali": ["street", "TK Kapali Street", "Taramani"],
        "Besant": ["place", "Elliot's Beach", "Besant Nagar"],
        "Guindy": ["place", "Guindy National Park", "Guindy"],
        "OMR": ["place", "Sholinganallur", "OMR"],
        "Velachery": ["place", "Velachery", "South Chennai"],
        "ECR": ["area", "Secretariat Colony", ""],
        "Elliot": ["place", "Elliot's Beach", "Besant Nagar"],
        "Conran Smith": ["street", "Conran Smith Lane", "Gopalapuram"],
        "சென்னை": ["place", "Chennai Central", "Park Town"],
    }
    assert dict(zip(before, [found[0] for found in search(*before)], strict=True)) == before


def test_the_search_proof_runs_the_pages_search_and_says_when_a_part_breaks(monkeypatch: pytest.MonkeyPatch) -> None:
    # agentcloud.toml's smoke check calls these: the core runs in QuickJS on the server, with no node
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app import search as proof

    client = TestClient(FastAPI(routes=proof.router.routes))
    for part in ("names", "coordinates", "outside", "forgiving"):
        r = client.get(f"/api/search/proof/{part}")
        assert r.status_code == 200 and all(c["holds"] for c in r.json()["cases"]), r.text
    assert client.get("/api/search/proof/nothing").status_code == 404
    monkeypatch.setitem(proof.CASES, "forgiving", [("Conran Smith Road", ["street", "Conran Smith Road"], True)])
    monkeypatch.setattr(proof, "_proofs", {})
    r = client.get("/api/search/proof/forgiving")
    assert r.status_code == 500 and r.json()["cases"][0]["listed"][0] == ["street", "Conron Smith Road"]
