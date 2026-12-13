"""MTC buses by the timetable: the projection they are drawn with (app/proj.py), the files tools/bus_routes.py makes from
MTC's static GTFS (web/public/bus_x6.json, bus_tt_x6.json, bus_far_x6.json and bus_x6/N.json), and the core of
web/public/bus.js (between its two marks), run in node: Chennai's clock, a trip's run along its route, and the trips that run
at an hour. How the buses look and move on the map was checked in a browser, not here."""

import json
import math
import shutil
import subprocess
from pathlib import Path

import pytest

from app import proj

ROOT = Path(__file__).resolve().parent.parent
PUBLIC = ROOT / "web" / "public"
INDEX = json.loads((PUBLIC / "bus_x6.json").read_text(encoding="utf-8"))
TT = json.loads((PUBLIC / "bus_tt_x6.json").read_text(encoding="utf-8"))
FAR = json.loads((PUBLIC / "bus_far_x6.json").read_text(encoding="utf-8"))
VIEWER = json.loads((PUBLIC / "viewer_x6.json").read_text(encoding="utf-8"))


def pin(slug: str) -> dict:
    return next(p for p in VIEWER["places"] if p["slug"] == slug)


def gap_m(a: tuple[float, float], b: tuple[float, float]) -> float:
    return proj.metres(a[0] - b[0], a[1] - b[1])


# ---------------------------------------------------------------- the projection


def test_the_affine_is_the_one_the_page_carries() -> None:
    assert list(proj.A) == VIEWER["mini"]["A"]  # the locator's UTM -> drawing affine; the art is twice the drawing


@pytest.mark.parametrize("slug", ["chennai-central", "lighthouse", "marina-beach", "ennore-port", "tiruvottiyur"])
def test_a_place_lands_on_its_pin(slug: str) -> None:
    p = pin(slug)
    assert gap_m(proj.ll_to_px(p["lat"], p["lon"]), (2 * p["x"], 2 * p["y"])) < 1.0


@pytest.mark.parametrize(
    ("name", "lat", "lon", "near", "within_m"),
    [
        ("Chennai Central", 13.0827, 80.2752, "chennai-central", 60),  # the station's own coordinates, by its pin
        ("Marina lighthouse", 13.0397, 80.2795, "lighthouse", 40),
        ("Tambaram bus stand", 12.9246, 80.1176, None, 0),
    ],
)
def test_landmarks_round_trip_and_sit_on_the_map(name: str, lat: float, lon: float, near: str | None, within_m: float) -> None:
    x, y = proj.ll_to_px(lat, lon)
    assert proj.on_map(x, y), name
    e, n = proj.px_to_en(x, y)
    e0, n0 = proj.utm(lat, lon)
    assert abs(e - e0) < 0.01 and abs(n - n0) < 0.01  # art pixels back to the same metres
    if near:
        p = pin(near)
        assert gap_m((x, y), (2 * p["x"], 2 * p["y"])) < within_m


def test_a_metre_is_eight_art_pixels_east_and_north() -> None:
    e, n = proj.utm(13.05, 80.25)
    x0, y0 = proj.A[0] * e + proj.A[1] * n, proj.A[3] * e + proj.A[4] * n
    x1, y1 = proj.A[0] * (e + 1) + proj.A[1] * n, proj.A[3] * (e + 1) + proj.A[4] * n
    assert (2 * (x1 - x0), 2 * (y1 - y0)) == (8, -4)
    assert math.isclose(proj.metres(8, -4), 1) and math.isclose(proj.metres(-8, -4), 1)


def test_off_the_map_is_off() -> None:
    assert not proj.on_map(*proj.ll_to_px(13.0827, 80.45))  # out at sea, east of Central, beyond the render
    assert not proj.on_map(*proj.ll_to_px(12.80, 79.90))  # well inland, beyond the render
    assert not proj.on_map(-5, 10)


# ---------------------------------------------------------------- the files tools/bus_routes.py made


def sums(v: list[int], q: float = 1) -> list[float]:
    out, a = [], 0
    for d in v:
        a += d
        out.append(a * q)
    return out


def running_at(t: float) -> int:
    """How many trips the timetable runs at t seconds after midnight in Chennai (a trip after midnight starts over 86400)."""
    n = 0
    for _, _, dt, ds in TT["lines"]:
        dur = sums(dt)[-1]
        n += sum(1 for s in sums(ds) for at in (t, t + 86400) if s <= at <= s + dur)
    return n


def test_every_route_has_its_two_ends_and_every_shape_its_files() -> None:
    assert len(INDEX["ends"]) == len(INDEX["routes"]) > 1000 and all(a and b for a, b in INDEX["ends"])
    assert INDEX["ends"][INDEX["routes"].index("21G")] == ["Island Ground", "Kilambakkam Bus Terminus"]
    assert len(FAR["shapes"]) == len(INDEX["shapes"]) > 3000
    assert all((PUBLIC / "bus_x6" / f"{f}.json").is_file() for f in {s[0] for s in INDEX["shapes"]})


@pytest.mark.parametrize("n", [0, 1500, 3000])
def test_a_shape_is_on_the_map_as_long_as_the_index_says_with_its_stops_in_order(n: int) -> None:
    f, _, _, length = INDEX["shapes"][n]
    s = json.loads((PUBLIC / "bus_x6" / f"{f}.json").read_text(encoding="utf-8"))["shapes"][str(n)]
    x, y = sums(s["x"]), sums(s["y"])
    assert math.isclose(sum(proj.metres(x[i] - x[i - 1], y[i] - y[i - 1]) for i in range(1, len(x))), length, abs_tol=1)
    assert proj.on_map(x[0], y[0]) and proj.on_map(x[-1], y[-1])  # clipped to the map
    d = [st[0] for st in s["st"]]
    assert d == sorted(d) and 0 <= d[0] and d[-1] <= length + 1


def test_flyovers_and_hidden_stretches_lie_along_their_shapes() -> None:
    ups = hids = 0
    for f in sorted({s[0] for s in INDEX["shapes"]}):
        for k, s in json.loads((PUBLIC / "bus_x6" / f"{f}.json").read_text(encoding="utf-8"))["shapes"].items():
            length = INDEX["shapes"][int(k)][3]
            if "up" in s:
                d, z = s["up"][0::2], s["up"][1::2]
                assert len(d) == len(z) >= 3 and d == sorted(d) and d[-1] <= length + 1
                assert 0 == min(z) and max(z) <= 300  # on the ground somewhere; no deck over 30 m
                ups += 1
            for a, b in s.get("hid", []):
                assert 0 <= a < b <= length + 1
                hids += 1
    assert ups > 100 and hids > 1000  # bus_cover.py has run on these files


def test_every_line_runs_forward_along_a_known_shape_and_its_trips_are_in_order() -> None:
    assert len(TT["lines"]) > 4000
    for n, dd, dt, ds in TT["lines"]:
        d, t, starts = sums(dd, TT["dq"]), sums(dt), sums(ds)
        assert 0 <= n < len(INDEX["shapes"]) and len(d) == len(t) >= 2
        assert all(b >= a for a, b in zip(d, d[1:], strict=False)) and all(b >= a for a, b in zip(t, t[1:], strict=False)) and t[-1] > 0
        assert d[-1] <= INDEX["shapes"][n][3] + TT["dq"]  # the run stays on its shape
        assert starts == sorted(starts) and 0 <= starts[0] and starts[-1] < 2 * 86400


def test_the_timetable_runs_as_many_buses_as_mtc_by_the_hour() -> None:
    assert 2000 < running_at(9 * 3600) < 3200  # a morning: about 2,500 buses on the map (MTC runs about 3,000, some off it)
    assert 50 < running_at(0) < 400  # midnight: about 140


# ---------------------------------------------------------------- the page's core, in node

CORE = """
const fs = require('fs'), out = {};
const read = f => JSON.parse(fs.readFileSync(f, 'utf8')), idx = read(process.argv[2]), tt = read(process.argv[3]);
const R = lines(tt, idx.shapes);
out.nine = running(R, 9 * 3600, []).length / 2; out.midnight = running(R, 0, []).length / 2;
out.clock = [clock(Date.UTC(2026, 10, 29, 3, 30)), clock(Date.UTC(2026, 10, 28, 18, 45))];   // 09:00 and 00:15 in Chennai
const L = R.L[0], mid = runAt(L, L.dur / 2);
out.run = [runAt(L, -1), runAt(L, 0), runAt(L, L.dur), runAt(L, L.dur + 1), L.D[0], L.D[L.D.length - 1]];
out.inverse = [timeAt(L, mid), L.dur / 2];
const S = shapeOf(Float64Array.from([0, 800, 1600]), Float64Array.from([0, -400, -800]), 500), B = { seg: -1 };   // 200 m east, made 500 m
at(S, 125, B); out.far = [S.len, S.m[1], B.x, B.y];
const H = { st: [[0, 0], [500, 1], [1000, 2], [1060, 3], [2000, 4]] }, walk = [];   // stops 500 m apart, then two only 60 m apart
for (let d = 0; d <= 2000; d += 0.5) { const g = halt(H, d, B); walk.push([d, g, B.stand, B.brake]); }
out.halt = walk;
const F = cover({}, { up: [100, 0, 190, 60, 400, 60, 490, 0], hid: [[50, 54], [300, 320]] });   // a flyover 6 m up from 190 to 400 m
out.up = [zAt(F, 50), zAt(F, 145), zAt(F, 300), zAt(F, 445), zAt(F, 600)];
out.open = [open(F, 0, 12), open(F, 44, 56), open(F, 302, 314), open(F, 295, 307), open({}, 5, 17)];
console.log(JSON.stringify(out));
"""


@pytest.fixture(scope="module")
def core(tmp_path_factory: pytest.TempPathFactory) -> dict:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node isn't installed")
    js = (PUBLIC / "bus.js").read_text(encoding="utf-8")
    script = tmp_path_factory.mktemp("bus") / "core.js"
    script.write_text(js[js.index("// bus core: from here") : js.index("// bus core: end")] + CORE, encoding="utf-8")
    files = [str(PUBLIC / "bus_x6.json"), str(PUBLIC / "bus_tt_x6.json")]
    run = subprocess.run([node, str(script), *files], capture_output=True, text=True, timeout=120)  # noqa: S603
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


def test_the_page_runs_the_same_buses_as_the_timetable(core: dict) -> None:
    assert core["nine"] == running_at(9 * 3600) and core["midnight"] == running_at(0)


def test_the_page_keeps_chennai_time(core: dict) -> None:
    assert core["clock"] == [9 * 3600, 15 * 60]


def test_a_bus_runs_its_line_from_its_first_knot_to_its_last_and_not_beyond(core: dict) -> None:
    before, first, last, after, d0, d1 = core["run"]
    assert before == -1 and after == -1 and first == d0 and last == d1
    got, want = core["inverse"]
    assert math.isclose(got, want, abs_tol=0.5)  # where it is at a time, and when it is there, agree


def test_a_far_shape_is_stretched_to_the_roads_length(core: dict) -> None:
    length, first, x, y = core["far"]
    assert math.isclose(length, 500) and math.isclose(first, 250)
    assert math.isclose(x, 400) and math.isclose(y, -200)  # 125 of 500 m: a quarter of the way along


def test_a_bus_climbs_onto_a_flyover_and_comes_down(core: dict) -> None:
    ground, ramp_up, deck, ramp_down, after = core["up"]
    assert ground == 0 and after == 0 and deck == 6
    assert math.isclose(ramp_up, 3) and math.isclose(ramp_down, 3)  # halfway up each ramp


def test_only_the_part_of_a_bus_in_sight_is_drawn(core: dict) -> None:
    clear, split, hidden, half, plain = core["open"]
    assert clear == [0, 12] and plain == [5, 17]
    assert split == [44, 50]  # 4 m hidden in the middle: the longer part in sight (ties: the back)
    assert hidden is None  # wholly behind something
    assert half == [295, 300]


def test_a_bus_stands_at_each_stop_and_keeps_the_timetable_between(core: dict) -> None:
    walk = core["halt"]
    drawn = [g for _, g, _, _ in walk]
    assert all(b >= a - 1e-9 for a, b in zip(drawn, drawn[1:], strict=False))  # never backwards
    assert max(abs(g - d) for d, g, _, _ in walk) <= 150  # never further than HALT_R off the timetable
    at = {d: (g, stand, brake) for d, g, stand, brake in walk}
    assert at[250][0] == 250 and at[1500][0] == 1500  # halfway between stops: on the timetable
    assert at[500][0] == 500 and at[500][1] > 0 and at[490][0] == 500  # standing at the stop
    assert at[450][2] and not at[550][2]  # braking into it, not out of it
    # two stops 60 m apart: it stands at both, and moves between
    assert at[1000][0] == 1000 and at[1060][0] == 1060 and 1000 < at[1030][0] < 1060
    steps = [b - a for a, b in zip(drawn, drawn[1:], strict=False)]
    assert max(steps) <= 0.5 * 1.7  # no faster than 1.7 times the timetable's speed


# ---------------------------------------------------------------- loading: nothing before the tool is pressed, and nothing from outside


def test_nothing_of_the_buses_loads_before_the_buses_tool_is_pressed() -> None:
    page = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    viewer = (PUBLIC / "viewer.js").read_text(encoding="utf-8")
    bus = (PUBLIC / "bus.js").read_text(encoding="utf-8")
    assert 'data-bus="/bus_x6.json?v=' in page  # the page only names the index; the Buses tool is on every page
    # loaded by the tool, and only there
    assert viewer.count("bus().then(") == 1 and "if (t === 'bus') bus().then(m => m.toggle())" in viewer
    assert "ic-bus" not in viewer and "ic-bus" not in bus and "busWhenIdle" not in viewer  # off on every visit, nothing at idle
    assert "...(BUS ? [['bus', t('bus')]] : [])" in viewer.split("const RIDES = [")[1].split("\n")[0]  # with the metro and the flights
    assert "[['transport', t('transport')], 3, ...RIDES, 2]" in viewer  # in the Transport group: inline on a laptop, in its menu on a phone


def test_the_buses_call_no_outside_feed() -> None:
    bus = (PUBLIC / "bus.js").read_text(encoding="utf-8")
    assert "maps.reclaim.city" not in bus and "api.reclaim.city" not in bus and "/api/buses" not in bus
    assert not (ROOT / "app" / "buses.py").exists() and "egress_allow" not in (ROOT / "agentcloud.toml").read_text(encoding="utf-8")
