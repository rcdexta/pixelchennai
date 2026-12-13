"""The metro trains, on the real routes: the core of web/public/metro.js (between its two marks) runs in node against
metro_x6.json, as the page runs it. What a train looks like and how a ride feels were checked in a browser, not here."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

PUBLIC = Path(__file__).resolve().parent.parent / "web" / "public"

# One train of each line is followed around its whole loop in half-second steps, and the fleet is counted.
RIDE = """
const F = fleet(JSON.parse(require('fs').readFileSync(process.argv[1], 'utf8'))), out = { cruise: CRUISE, spacing: SPACING, lines: [] };
for (const L of F.lines) {
  const o = {}, n = F.trains.filter(T => T.line === L).length, stood = new Set();
  let fastest = 0, jump = 0, outside = 0, turns = [], was = null;
  for (let t = 0; t <= L.tt.T + 20; t += 0.5) {       // a whole loop and a little more, so both turns are seen
    where(L.tt, t, o);
    const R = L.routes[o.seg.r], st = R.st;
    fastest = Math.max(fastest, o.v);
    if (o.d < st[0][0] - 1e-6 || o.d > st[st.length - 1][0] + 1e-6) outside++;
    if (o.v === 0 && !o.seg.D) stood.add(o.seg.r + ':' + o.seg.k);
    if (was && was.r === o.seg.r) jump = Math.max(jump, Math.abs(o.d - was.d));
    if (was && was.r !== o.seg.r) turns.push([L.routes[was.r].st[was.k][1], st[o.seg.k][1], o.seg.k]);
    was = { r: o.seg.r, k: o.seg.k, d: o.d };
  }
  const a = where(L.tt, 100, {}), b = where(L.tt, 100 + L.tt.T, {}), p = at(L.routes[0], L.routes[0].st[0][0], []);
  out.lines.push({ id: L.id, n, loop: L.tt.T, fastest, jump, outside, turns, stood: stood.size,
    stations: L.routes[0].st.length + L.routes[1].st.length,
    run: L.routes.reduce((s, R) => s + R.st[R.st.length - 1][0] - R.st[0][0], 0), again: a.d === b.d && a.seg === b.seg, first: p });
}
console.log(JSON.stringify(out));
"""


# A car at each end of every hidden stretch: what is drawn of it never reaches into a tunnel, a building or a station roof.
CLIP = """
const F = fleet(JSON.parse(require('fs').readFileSync(process.argv[1], 'utf8'))), half = CAR / 2;
let ends = 0, reach = 0, gone = 0, long = 0, whole = 0, open_ = 0;
for (const L of F.lines) for (const R of L.routes) {
  for (const s of R.hid) {
    for (const d of [s[0] - 6, s[0], s[0] + 6, s[1] - 6, s[1], s[1] + 6]) {
      const o = open(R, d - half, d + half); ends++;
      if (o) for (const c of R.cut) reach = Math.max(reach, Math.min(o[1], c[1]) - Math.max(o[0], c[0]));
    }
    if (s[1] - s[0] > CAR + 2) { long++; const m = (s[0] + s[1]) / 2; if (!open(R, m - half, m + half)) gone++; }
  }
  for (let d = half; d < R.len - half; d += 500) if (!R.cut.some(c => c[1] > d - half && c[0] < d + half)) {
    open_++; const o = open(R, d - half, d + half); if (o && o[0] === d - half && o[1] === d + half) whole++;
  }
}
console.log(JSON.stringify({ ends, reach, long, gone, open: open_, whole }));
"""


# Boarding at a station: from any moment, the wait `due` gives lands a train on that station's stand, in that direction.
BOARD = """
const F = fleet(JSON.parse(require('fs').readFileSync(process.argv[1], 'utf8'))), o = {};
let asked = 0, landed = 0, longest = 0, ends = 0, none = 0;
for (const L of F.lines) L.routes.forEach((R, r) => {
  ends++; if (due(L.tt, 0, r, R.st.length - 1, 2) === -1 && due(L.tt, 0, r, R.st.length, 2) === -1) none++;
  for (let k = 0; k < R.st.length - 1; k++) for (const t of [0, 17.3, L.tt.T / 3, L.tt.T * 0.71, L.tt.T - 0.4]) {
    const w = due(L.tt, t, r, k, 2); asked++; longest = Math.max(longest, w / L.tt.T);
    where(L.tt, t + w + (w ? 0.01 : 0), o);
    if (w >= 0 && o.seg.r === r && o.seg.k === k && !o.seg.D && o.v === 0) landed++;
  }
});
console.log(JSON.stringify({ asked, landed, longest, ends, none }));
"""


# A journey: the fewest stops between two stations, with a change of line where two lines share a station.
PLAN = """
const F = fleet(JSON.parse(require('fs').readFileSync(process.argv[1], 'utf8'))), L = Object.fromEntries(F.lines.map(M => [M.id, M]));
const k = (id, name) => L[id].routes[0].st.findIndex(s => s[1].trim() === name), nm = (M, i) => M.routes[0].st[i][1].trim();
const show = legs => legs && legs.map(g => [g.line.id, nm(g.line, g.a), nm(g.line, g.b), g.r, Math.abs(g.b - g.a)]);
const go = (a, b) => plan(F.lines, [L[a[0]], k(...a)], [L[b[0]], k(...b)]);
const far = go(['blue', 'Tollgate'], ['yellow', 'Poonamallee Government Hospital']);
const one = go(['green', 'Koyambedu'], ['green', 'Egmore Metro']), back = go(['green', 'Egmore Metro'], ['green', 'Koyambedu']);
console.log(JSON.stringify({ far: show(far), mins: minutes(far), one: show(one), back: show(back),
  short: show(go(['blue', 'Guindy'], ['green', 'Ekkattuthangal'])), same: show(go(['blue', 'Guindy'], ['blue', 'Guindy'])) }));
"""


def core(script: str) -> dict:
    js = (PUBLIC / "metro.js").read_text(encoding="utf-8")
    js_core = js[js.index("// metro core: from here") : js.index("// metro core: end")]
    node = shutil.which("node")
    if node is None:
        pytest.skip("node isn't installed")
    run = subprocess.run([node, "-e", js_core + script, str(PUBLIC / "metro_x6.json")], capture_output=True, text=True, timeout=60)  # noqa: S603
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


def ride() -> dict:
    return core(RIDE)


def test_a_car_is_cut_at_the_edge_of_a_station_roof_a_tunnel_or_a_building() -> None:
    got = core(CLIP)
    assert got["ends"] > 100
    assert got["reach"] <= 0  # the part drawn stops at the edge
    assert got["long"] > 50 and got["gone"] == got["long"]  # a car wholly under a station roof is not drawn
    assert got["open"] > 100 and got["whole"] == got["open"]  # a car in plain sight is drawn whole


def test_trains_run_the_three_lines_station_to_station_and_turn_back_at_each_terminus() -> None:
    got = ride()
    assert [line["id"] for line in got["lines"]] == ["blue", "green", "yellow"]  # the Inter-Corridor line shares their tracks: left out
    assert 30 <= sum(line["n"] for line in got["lines"]) <= 45  # roughly 40 trains in all
    for line in got["lines"]:
        assert 3000 <= line["run"] / line["n"] <= 4000, line["id"]  # a train every 3 to 4 km
        assert line["fastest"] <= got["cruise"] + 1e-9 and line["fastest"] > got["cruise"] * 0.9, line["id"]
        assert line["outside"] == 0, line["id"]  # never past a route's first or last station
        assert line["jump"] <= got["cruise"] * 0.5 + 1e-6, line["id"]  # it moves along the route, never leaps
        assert line["stood"] == line["stations"], line["id"]  # it stands at every station of both directions
        assert line["again"], line["id"]  # a loop later it is where it was
        # twice a loop it changes route: at the last station of one, onto the first station of the other, the same place
        assert len(line["turns"]) == 2 and all(a == b and k == 0 for a, b, k in line["turns"]), line
        x, y, h = line["first"]
        assert 0 < x < 621702 and 0 < y < 439344 and h >= 0, line["id"]  # on the map, in AI-layer pixels


def test_the_page_loads_the_trains_by_a_version_and_only_when_it_asks_for_them() -> None:
    viewer = (PUBLIC / "viewer.js").read_text(encoding="utf-8")
    assert re.search(r"src: '/metro\.js\?v=\d+'", viewer) and (PUBLIC / "metro.js").is_file()
    assert re.search(r"'/metro_x6\.json\?v=\d+'", viewer)  # what ?metro=1 loads; a page that switches the trains on names its own
    lines = {line["id"]: line for line in json.loads((PUBLIC / "metro_x6.json").read_text(encoding="utf-8"))["lines"]}
    for name in ("blue", "green", "yellow"):
        assert len(lines[name]["routes"]) == 2 and lines[name]["ta"] and re.fullmatch(r"#[0-9a-f]{6}", lines[name]["c"]), name
    # the loader runs only behind the switch: without data-metro or ?metro=1 nothing of the metro is asked for
    assert "const METRO = CFG.metro || (new URLSearchParams(location.search).get('metro') === '1'" in viewer
    assert "function metroWhenIdle() {\n    if (!METRO) return;\n" in viewer and "...(METRO ? [['metro'" in viewer
    # and even then not before the Metro tool is pressed: only a ride left open in this tab comes back at once (rc, 29 Nov 2026)
    idle = viewer[viewer.index("function metroWhenIdle() {") : viewer.index("function syncTools()")]
    assert "requestIdleCallback" not in idle and "setTimeout" not in idle


def test_each_line_is_listed_whole_with_what_lies_beyond_the_trains() -> None:
    lines = {line["id"]: line for line in json.loads((PUBLIC / "metro_x6.json").read_text(encoding="utf-8"))["lines"]}
    whole = {}
    for name in ("blue", "green", "yellow"):
        line, n = lines[name], len(lines[name]["routes"][0]["st"])
        for more in line["more"]:  # a stretch beyond the trains' reach: it leaves from an end of routes[0], with its stations in order
            assert more["at"] in (0, 1) and len(more["x"]) == len(more["y"]), name
            at = [s[0] for s in more["st"]]
            assert at == sorted(at) and all(0 < i < len(more["x"]) for i in at), name
            n += len(more["st"]) + len(more["off"])
        whole[name] = (n, round(line["km"]))
    assert whole == {"blue": (26, 31), "green": (17, 21), "yellow": (11, 15)}  # the lines in service, as the operator counts them
    js = (PUBLIC / "metro.js").read_text(encoding="utf-8")
    assert "function chart(L)" in js and 'id="metro-panel"' in js  # the panel and the routes on the map are drawn from this


def test_a_station_can_be_boarded_in_either_direction_but_not_where_a_train_only_turns_back() -> None:
    got = core(BOARD)
    assert got["asked"] > 400 and got["landed"] == got["asked"]  # the wait always ends with a train standing at that station, that way
    assert 0 < got["longest"] <= 1  # never more than one loop away
    assert got["ends"] == 6 and got["none"] == 6  # no boarding at a route's last station, nor at one that isn't there
    js = (PUBLIC / "metro.js").read_text(encoding="utf-8")
    assert "function board(L, p, r)" in js and "data-go=" in js  # the panel offers it at the station picked


def test_a_journey_takes_the_fewest_stops_and_changes_line_where_two_lines_share_a_station() -> None:
    got = core(PLAN)
    assert [leg[:3] for leg in got["far"]] == [
        ["blue", "Tollgate", "Central Metro"],
        ["green", "Central Metro", "Vadapalani"],
        ["yellow", "Vadapalani", "Poonamallee Government Hospital"],
    ]
    assert [leg[4] for leg in got["far"]] == [7, 12, 8] and 20 <= got["mins"] <= 60  # stops a leg, and a sensible length in minutes
    assert len(got["one"]) == 1 and len(got["back"]) == 1 and got["one"][0][3] != got["back"][0][3]  # one line, each way on its own route
    assert [leg[:3] for leg in got["short"]] == [["blue", "Guindy", "Alandur"], ["green", "Alandur", "Ekkattuthangal"]]
    assert got["same"] == []  # nowhere to go
    js = (PUBLIC / "metro.js").read_text(encoding="utf-8")
    for name in ("strip", "journey", "sights", "speed", "say"):  # each extra of the ride can be switched off by its name
        assert f"IDEAS.{name}" in js, name
    assert "classList.add('riding')" in js and "body.riding:not(" in js  # a ride leaves only its card on the map
    assert 'class="mc-scroll"' in js  # the card lists every stop of the direction, in a box that scrolls
    assert "places: () => (D ? D.places : [])" in (PUBLIC / "viewer.js").read_text(
        encoding="utf-8"
    )  # the sights come from the viewer's places
