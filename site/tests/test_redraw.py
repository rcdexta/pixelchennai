"""Self-repair (app/redraw.py) without the network or the database: the square it picks, what it never changes, how it
decides, and how it rewrites tiles."""

import io
import os
from typing import Any

import numpy as np
import pytest
from PIL import Image

os.environ.setdefault("DATABASE_URL", "postgresql://nobody@127.0.0.1:1/none")

from app import redraw as R  # noqa: E402

BARE, SEA = (219, 213, 199), (63, 143, 184)


def flat(colour: tuple[int, int, int], mode: str = "RGBA") -> Image.Image:
    return Image.new(mode, (R.SIDE, R.SIDE), (*colour, 255) if mode == "RGBA" else colour)


def test_the_square_is_sixteen_tiles_around_the_spot_and_stays_on_the_map() -> None:
    assert R.square(5000, 5000) == (8, 8)  # tiles 8..11 cover 4096..6143: the spot is near their middle
    assert R.square(10, 10) == (0, 0)
    tx, ty = R.square(R.W - 1, R.H - 1)
    assert (tx + 4) * R.TILE >= R.W and (ty + 4) * R.TILE >= R.H and tx * R.TILE < R.W


def test_it_runs_only_with_its_secrets_and_never_in_a_rehearsal(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in R.SECRETS:
        monkeypatch.setenv(name, "x")
    monkeypatch.delenv("AGC_RUN", raising=False)
    assert R.ready()
    monkeypatch.setenv("AGC_RUN", "rehearsal")
    assert not R.ready()
    monkeypatch.delenv("AGC_RUN")
    monkeypatch.delenv("GEMINI_API_KEY")
    assert not R.ready()


HOLE = (600, 600, 1400, 1400)


def test_the_hole_is_the_faults_box_and_a_margin_and_stays_off_the_squares_sides() -> None:
    h = R.hole([400, 300, 500, 600])
    assert h is not None
    x0, y0, x1, y1 = h
    assert x0 <= 0.3 * R.SIDE - R.GROW and y0 <= 0.4 * R.SIDE - R.GROW  # the box and its margin, widened to whole percent
    assert x1 >= 0.6 * R.SIDE + R.GROW and y1 >= 0.5 * R.SIDE + R.GROW
    assert x1 - x0 < 0.3 * R.SIDE + 2 * R.GROW + 2 * R.SIDE / 100  # by under one percent each side
    x0, y0, x1, y1 = R.hole([0, 0, 1000, 1000]) or (0, 0, 0, 0)  # a box as large as the square
    assert min(x0, y0) >= R.EDGE and max(x1, y1) <= R.SIDE - R.EDGE and x1 - x0 > R.SIDE - 2 * R.EDGE - 2 * R.SIDE / 100


def test_the_painter_is_told_the_very_hole_that_is_blended() -> None:
    for box in ([400, 300, 500, 600], [123, 457, 391, 777], [0, 0, 1000, 1000], [480, 480, 520, 520]):
        h = R.hole(box)
        assert h is not None
        told = R._percent(h)
        assert tuple(round(told[k] * R.SIDE / 100) for k in "ltrb") == h  # the percent it is told is the hole, to the pixel


def test_no_usable_box_means_no_hole_rather_than_a_guess() -> None:
    assert R.hole([0, 0, 0, 0]) is None  # no fault box
    assert R.hole("nonsense") is None and R.hole(None) is None  # the model's answer is only text
    assert R.hole([0, 0, 1000, 40]) is None  # hard against the top, in the ring that never changes


def test_a_repair_changes_nothing_outside_its_hole_and_nothing_on_water() -> None:
    art, new = flat((200, 190, 180)), flat((200, 190, 180), "RGB")
    new.paste((90, 140, 80), HOLE)  # the painter filled the hole and kept the rest, as asked
    plain = flat(BARE, "RGB")
    plain.paste(SEA, (900, 900, 1200, 1200))  # a pond inside the hole
    out = np.asarray(R.lay(art, new, plain, HOLE)).astype(int)
    old = np.asarray(art).astype(int)
    outside = np.ones((R.SIDE, R.SIDE), bool)
    outside[HOLE[1] : HOLE[3], HOLE[0] : HOLE[2]] = False
    assert (out[outside] == old[outside]).all()  # not a pixel outside the hole
    assert (out[1000:1100, 1000:1100] == old[1000:1100, 1000:1100]).all()  # the pond
    assert abs(out[700, 700, :3] - old[700, 700, :3]).sum() > 100  # inside the hole: repainted


def test_open_ground_in_the_hole_takes_the_tone_of_the_ground_beside_it() -> None:
    art, new = flat((205, 197, 186)), flat((205, 197, 186), "RGB")
    new.paste((188, 176, 150), HOLE)  # the repaint's ground came out a shade sandier
    new.paste((60, 50, 45), (980, 980, 1060, 1060))  # with something dark standing on it
    out = np.asarray(R.lay(art, new, flat(BARE, "RGB"), HOLE)).astype(int)
    assert abs(out[800, 800, :3] - out[300, 300, :3]).sum() < 12  # the hole's ground now matches the ground outside
    assert (out[1020, 1020, :3] < 90).all()  # what stands on it is still dark


def test_art_the_painter_changed_outside_the_hole_does_not_shift_the_holes_tone() -> None:
    art, new = flat((200, 190, 180)), flat((200, 190, 180), "RGB")
    new.paste((180, 60, 50), HOLE)  # a red roof, which is not ground, so only the tone step touches it
    new.paste((40, 40, 40), (HOLE[0] - 60, HOLE[1] - 60, HOLE[0], HOLE[3] + 60))  # and it redrew art left of the hole
    out = np.asarray(R.lay(art, new, flat(BARE, "RGB"), HOLE)).astype(int)
    assert abs(out[1000, 1000, :3] - np.array([180, 60, 50])).sum() <= 3  # the roof keeps its own tone


def decide(
    monkeypatch: pytest.MonkeyPatch, fault: bool, verdicts: list[dict[str, Any]], kind: str = "Looks off", box: Any = (400, 400, 600, 600)
) -> dict[str, Any]:
    plain = flat(BARE, "RGB")
    plain.paste(SEA, (0, 0, 400, 400))
    monkeypatch.setattr(R, "look", lambda tx, ty: (flat((200, 190, 180)), plain))
    monkeypatch.setattr(R, "inspect", lambda *a: {"fault": fault, "what": "a square", "box": list(box)})
    monkeypatch.setattr(R, "paint", lambda *a: flat((190, 185, 170), "RGB"))
    monkeypatch.setattr(R, "judge", lambda *a: verdicts.pop(0))
    return R.consider(5000, 5000, kind, "")


def test_no_fault_seen_means_nothing_is_painted(monkeypatch: pytest.MonkeyPatch) -> None:
    assert decide(monkeypatch, False, [])["status"] == "no_fault"


def test_a_repair_is_used_when_the_fault_is_less_visible_and_the_picture_no_worse(monkeypatch: pytest.MonkeyPatch) -> None:
    good, bad = {"better": True, "worse": False, "why": ""}, {"better": True, "worse": True, "why": "a hard edge round the patch"}
    res = decide(monkeypatch, True, [bad, dict(good)])
    assert res["status"] == "redrawn" and res["hole"] == R.hole([400, 400, 600, 600])  # the second painting passed
    res = decide(monkeypatch, True, [dict(bad), dict(bad)])
    assert res["status"] == "failed" and "a hard edge" in res["what"]
    assert decide(monkeypatch, True, [{"better": False, "worse": False, "why": "the seam is still there"}] * 2)["status"] == "failed"


def test_a_fault_with_no_box_is_left_for_a_person_and_nothing_painted(monkeypatch: pytest.MonkeyPatch) -> None:
    res = decide(monkeypatch, True, [], box=(0, 0, 0, 0))  # judge() would fail on an empty list: no painting was made
    assert res["status"] == "skipped" and "a square" in res["what"] and "fixed" not in res


def test_reports_that_are_not_about_the_painting_are_left_for_a_person(monkeypatch: pytest.MonkeyPatch) -> None:
    assert decide(monkeypatch, True, [], kind="Wrong place")["status"] == "skipped"
    monkeypatch.setattr(R, "look", lambda tx, ty: None)
    assert R.consider(5000, 5000, "Seam", "")["status"] == "skipped"


def test_a_spot_on_water_is_not_repainted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(R, "look", lambda tx, ty: (flat((60, 110, 140)), flat(SEA, "RGB")))
    assert "water" in R.consider(5000, 5000, "Looks off", "")["what"]


class FakeS3:
    """A bucket in a dict, with the three calls publish() makes."""

    class exceptions:  # noqa: N801 - boto3's own name
        class NoSuchKey(Exception):
            pass

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def get_object(self, Bucket: str, Key: str) -> dict[str, Any]:  # noqa: N803 - boto3's own names
        if Key not in self.objects:
            raise self.exceptions.NoSuchKey
        return {"Body": io.BytesIO(self.objects[Key])}

    def put_object(self, Bucket: str, Key: str, Body: bytes, **_: Any) -> None:  # noqa: N803
        self.objects[Key] = Body


def test_publishing_replaces_the_tiles_rebuilds_the_ones_above_and_keeps_the_old(monkeypatch: pytest.MonkeyPatch) -> None:
    import boto3

    s3 = FakeS3()
    old = io.BytesIO()
    Image.new("RGBA", (R.TILE, R.TILE), (10, 10, 10, 255)).save(old, "WEBP")
    s3.objects[f"tiles/{R.ART}_files/{R.LMAX}/8_8.webp"] = old.getvalue()
    monkeypatch.setattr(boto3, "client", lambda *a, **k: s3)
    for name in R.SECRETS:
        monkeypatch.setenv(name, "x")
    written = R.publish(flat((200, 100, 50)), 8, 8, "abc")
    keys = set(s3.objects)
    assert {f"tiles/{R.ART}_files/{R.LMAX}/{x}_{y}.webp" for x in range(8, 12) for y in range(8, 12)} <= keys
    assert f"backups/redraws/abc/{R.LMAX}/8_8.webp" in keys and s3.objects[f"backups/redraws/abc/{R.LMAX}/8_8.webp"] == old.getvalue()
    for level in range(R.LMAX):  # one tile at least on every level up to the whole map
        assert any(k.startswith(f"tiles/{R.ART}_files/{level}/") for k in keys), level
    assert written == 16 + 4 + R.LMAX - 1  # 4 x 4, then 2 x 2, then one a level
    above = Image.open(io.BytesIO(s3.objects[f"tiles/{R.ART}_files/{R.LMAX - 1}/4_4.webp"])).convert("RGB")
    assert abs(np.asarray(above).astype(int).mean((0, 1)) - (200, 100, 50)).max() < 6  # its four children, halved


def test_a_repair_with_a_hole_rewrites_only_the_tiles_the_hole_touches(monkeypatch: pytest.MonkeyPatch) -> None:
    import boto3

    s3 = FakeS3()
    dark = io.BytesIO()
    Image.new("RGBA", (R.TILE, R.TILE), (10, 10, 10, 255)).save(dark, "WEBP")
    for x, y in ((8, 8), (9, 8), (8, 9)):  # 9_9's three siblings, which the repair doesn't touch
        s3.objects[f"tiles/{R.ART}_files/{R.LMAX}/{x}_{y}.webp"] = dark.getvalue()
    monkeypatch.setattr(boto3, "client", lambda *a, **k: s3)
    for name in R.SECRETS:
        monkeypatch.setenv(name, "x")
    R.publish(flat((200, 100, 50)), 8, 8, "abc", (600, 600, 1000, 1000))  # the hole lies inside the square's second tile each way
    top = {k for k in s3.objects if k.startswith(f"tiles/{R.ART}_files/{R.LMAX}/")}
    assert top == {f"tiles/{R.ART}_files/{R.LMAX}/{x}_{y}.webp" for x, y in ((8, 8), (9, 8), (8, 9), (9, 9))}
    assert s3.objects[f"tiles/{R.ART}_files/{R.LMAX}/8_8.webp"] == dark.getvalue()  # a sibling: not rewritten
    # the tile above is rebuilt from all four children: the three untouched ones read back from the bucket, the repaired one new
    above = np.asarray(Image.open(io.BytesIO(s3.objects[f"tiles/{R.ART}_files/{R.LMAX - 1}/4_4.webp"])).convert("RGB")).astype(int)
    half = R.TILE // 2
    for qy, qx in ((0, 0), (0, 1), (1, 0)):
        quarter = above[qy * half + 8 : (qy + 1) * half - 8, qx * half + 8 : (qx + 1) * half - 8]
        assert abs(quarter.mean((0, 1)) - (10, 10, 10)).max() < 6, (qx, qy)
    assert abs(above[half + 8 : -8, half + 8 : -8].mean((0, 1)) - (200, 100, 50)).max() < 6
