"""The offline JavaScript screenshot reader answers exactly as the Python one does.

clues/puzzle_box/solvers/puzzle-box-recognize.js against clues/puzzle_box/solvers/puzzle_box_vision.py
and clues/puzzle_box/solvers/puzzle_box_recognize.py: the same reading, to the last bit of every
float, the same assignments as scipy, and the same upload checks. Skipped
without numpy, scipy and Pillow, which the Python side needs.
"""

from __future__ import annotations

import base64
import io
import json
import random
import re
import struct
import zlib
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("scipy.optimize")
Image = pytest.importorskip("PIL.Image")

import clues  # noqa: E402  (after the skips above)
import ui  # noqa: E402
from boards import random_solvable  # noqa: E402
from clues.puzzle_box.solvers.puzzle_box import SOLVED  # noqa: E402
from synthetic import BACKGROUND, _decoy_grid, lattice, render_board  # noqa: E402


# -- reading screenshots: clues/puzzle_box/solvers/puzzle-box-recognize.js -----

VISION_SCRIPT = "puzzle-box-recognize.js"
RECOGNIZE = "puzzle-box-recognize"
ROOT = Path(__file__).resolve().parent.parent
REAL = ROOT / "tests" / "fixtures" / "puzzle_box" / "real"
TRUTH = json.loads((REAL / "truth.json").read_text(encoding="utf-8"))
IDS = [entry["id"] for entry in ui.PUZZLE_BOXES]
# The reader takes the puzzle list from window.PuzzleBoxModel, which the page
# loads after the offline scripts, so it goes in after the reader here too.
MODEL = ui.render((ROOT / "web" / "tools" / "puzzle-box-model.js").read_text(encoding="utf-8"),
                  "puzzle-box-model.js")
FLOAT_TOLERANCE = 1e-9
EXACT_KEYS = ("puzzle", "board", "blank", "uncertain", "solvable", "warnings", "crop", "look")


@pytest.fixture(scope="module")
def vision():
    from clues.puzzle_box.solvers import puzzle_box_vision
    return puzzle_box_vision


@pytest.fixture(scope="module")
def references(vision):
    return vision.load_references()


def picture_payload(rgb) -> dict:
    """An RGB array as run_offline.mjs takes it: raw bytes in base64."""
    rgb = np.ascontiguousarray(np.asarray(rgb, dtype=np.uint8)[..., :3])
    return {"width": int(rgb.shape[1]), "height": int(rgb.shape[0]),
            "data": base64.b64encode(rgb.tobytes()).decode("ascii")}


@pytest.fixture(scope="module")
def reference_payload(references):
    return {pid: picture_payload(rgb) for pid, rgb in references.items()}


def python_reading(vision, references, rgb, crop) -> dict:
    try:
        return json.loads(json.dumps(vision.recognize_pixels(rgb, references, crop=crop)))
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}


def float_gap(js: dict, py: dict) -> float:
    """The largest difference between the two readings' floats."""
    gaps = [abs(a - b) for a, b in zip(js["confidence"], py["confidence"])]
    gaps += [abs(a["cost"] - b["cost"]) for a, b in zip(js["puzzleScores"], py["puzzleScores"])]
    return max(gaps)


def assert_same_reading(js: dict, py: dict) -> None:
    if "error" in py:
        assert js == py
        return
    assert set(js) == set(py)
    for key in EXACT_KEYS:
        assert js[key] == py[key], key
    assert len(js["confidence"]) == len(py["confidence"])
    assert [s["puzzle"] for s in js["puzzleScores"]] == [s["puzzle"] for s in py["puzzleScores"]]
    assert float_gap(js, py) <= FLOAT_TOLERANCE


def pixels(image: Image.Image) -> np.ndarray:
    return np.asarray(image.convert("RGB"))


def cell_box(scale: float, offset: tuple, position: int, inset: float) -> tuple:
    """(left, top, right, bottom) of a cell `inset` pitches inside its grid lines."""
    x0, y0, pitch_x, pitch_y = lattice(scale, offset)
    row, column = divmod(position, 5)
    return (round(x0 + (column + inset) * pitch_x), round(y0 + (row + inset) * pitch_y),
            round(x0 + (column + 1 - inset) * pitch_x), round(y0 + (row + 1 - inset) * pitch_y))


def swapped(pairs) -> list:
    board = list(SOLVED)
    for t, u in pairs:
        board[t - 1], board[u - 1] = u, t
    return board


def painted(pid: str, board, position: int, colour=None, seed: int = 0, inset: float = 0.0,
            scale: float = 1.0, offset: tuple = (10, 10)) -> np.ndarray:
    """A render with one cell painted a flat colour, or noise when `colour` is None."""
    shot = pixels(render_board(pid, board, scale, offset=offset)).copy()
    left, top, right, bottom = cell_box(scale, offset, position, inset)
    if colour is None:
        shot[top:bottom, left:right] = np.random.default_rng(seed).integers(
            0, 256, (bottom - top, right - left, 3))
    else:
        shot[top:bottom, left:right] = colour
    return shot


def second_blank() -> np.ndarray:
    board = random_solvable(16)
    shot = pixels(render_board("castle", board, 1.0, offset=(10, 10))).copy()
    blank = board.index(0)
    other = 0 if blank else 1
    source = cell_box(1.0, (10, 10), blank, 0.1)
    target = cell_box(1.0, (10, 10), other, 0.1)
    width, height = source[2] - source[0], source[3] - source[1]
    shot[target[1]:target[1] + height, target[0]:target[0] + width] = \
        shot[source[1]:source[3], source[0]:source[2]]
    return shot


def decoys_only() -> np.ndarray:
    shot = Image.new("RGB", (1600, 900), BACKGROUND)
    grid = _decoy_grid()
    shot.paste(grid, (200, 150))
    shot.paste(grid.resize((grid.width * 2, grid.height * 2)), (700, 100))
    return pixels(shot)


SYNTHETIC_SCALES = (0.5, 0.74, 1.0, 1.5, 3.0, 0.6, 2.0)
SYNTHETIC_QUALITIES = (None, 85, 70, 50)
SYNTHETIC_COUNT = 21


def synthetic_case(index: int) -> tuple:
    """(puzzle, scale, JPEG quality, style) of synthetic case `index`.

    The cases go round the puzzles, three rounds of seven. Over its rounds a
    puzzle alternates the style, so it is drawn in both, and its scale moves on
    three places in SYNTHETIC_SCALES, so it gets three different scales. The JPEG
    quality cycles through none, 85, 70 and 50."""
    puzzle, round_ = index % len(IDS), index // len(IDS)
    return (IDS[puzzle], SYNTHETIC_SCALES[(puzzle + 3 * round_) % len(SYNTHETIC_SCALES)],
            SYNTHETIC_QUALITIES[index % len(SYNTHETIC_QUALITIES)],
            ("game", "sprite")[(puzzle + round_) % 2])


def synthetic(index: int) -> tuple:
    """Synthetic case `index` (see synthetic_case), at a random offset and margin."""
    rng = random.Random(1000 + index)
    pid, scale, quality, style = synthetic_case(index)
    board = random_solvable(rng.randrange(10 ** 6))
    size = (round(284 * scale), round(283 * scale))
    offset = (rng.randrange(0, 41), rng.randrange(0, 41))
    canvas = (offset[0] + size[0] + rng.randrange(0, 41), offset[1] + size[1] + rng.randrange(0, 41))
    shot = render_board(pid, board, scale, offset=offset, canvas=canvas,
                        jpeg_quality=quality, style=style)
    return pixels(shot), None


def real(name: str):
    return lambda: (pixels(Image.open(REAL / name)), None)


def mixed(top: str, bottom: str, cut: int) -> tuple:
    """The `top` sprite above row `cut`, the `bottom` one below: two puzzles score
    close, so the "might be the other puzzle" warning comes up."""
    def sprite_pixels(pid: str) -> np.ndarray:
        entry = next(e for e in ui.PUZZLE_BOXES if e["id"] == pid)
        return pixels(Image.open(ui.asset_path(entry["sprite"])))

    shot = sprite_pixels(top).copy()
    shot[cut:] = sprite_pixels(bottom)[cut:]
    return shot, None


READING_CASES = {
    **{"real-" + name: real(name) for name in sorted(TRUTH)},
    "real-composite": real("examples_source.jpg"),
    "real-composite-crop": lambda: (pixels(Image.open(REAL / "examples_source.jpg")),
                                    TRUTH["cerberus_scrambled.png"]["crop"]),
    **{"synthetic-{}".format(i): (lambda i=i: synthetic(i)) for i in range(SYNTHETIC_COUNT)},
    "sprites-castle": lambda: (pixels(Image.open(ui.asset_path(ui.PUZZLE_BOXES[0]["sprite"]))), None),
    "twins-castle-game": lambda: (pixels(render_board(
        "castle", swapped([(6, 10), (21, 24)]), 1.0, offset=(10, 10), style="game")), None),
    "twins-tree-sprite": lambda: (pixels(render_board(
        "tree", swapped([(1, 5), (11, 15)]), 1.0, offset=(10, 10), style="sprite")), None),
    "twins-tree-game-q70": lambda: (pixels(render_board(
        "tree", swapped([(6, 10), (8, 9)]), 0.6, offset=(5, 5), style="game", jpeg_quality=70)),
        None),
    "unsolvable-castle-twin": lambda: (pixels(render_board(
        "castle", swapped([(6, 10)]), 1.0, offset=(10, 10))), None),
    "unsolvable-tree": lambda: (pixels(render_board(
        "tree", swapped([(1, 2)]), 1.0, offset=(10, 10))), None),
    "decoys-1600x900": lambda: (pixels(render_board(
        "zulrah", random_solvable(11), 1.0, offset=(300, 200), canvas=(1600, 900),
        decoys=True)), None),
    "decoys-tob-1603x905-q85": lambda: (pixels(render_board(
        "tob", random_solvable(18), 1.5, offset=(500, 250), canvas=(1603, 905), decoys=True,
        jpeg_quality=85)), None),
    "manual-crop-1600x900": lambda: (pixels(render_board(
        "castle", random_solvable(12), 0.5, offset=(700, 400), canvas=(1600, 900),
        decoys=True)), [692, 392, 158]),
    "manual-crop-odd": lambda: (pixels(render_board(
        "troll", random_solvable(19), 0.9, offset=(333, 121), canvas=(1250, 700))),
        [321, 110, 281]),
    "edge-trimmed-game": lambda: (pixels(render_board(
        "cerberus", random_solvable(13), 1.0, trim_frame=True, style="game")), None),
    "edge-trimmed-sprite": lambda: (pixels(render_board(
        "castle", random_solvable(13), 0.8, trim_frame=True, canvas=(400, 300),
        style="sprite")), None),
    "small-tob": lambda: (pixels(render_board(
        "tob", random_solvable(14), 0.4, offset=(20, 20), canvas=(160, 160))), None),
    "noisy-cells": lambda: (painted("troll", random_solvable(15), 12, seed=15, inset=0.12), None),
    "second-blank": lambda: (second_blank(), None),
    # One tile painted flat grey: all 432 values of its feature are equal (the
    # NCC flattens the channels too), so the NCC flat guard decides its costs.
    "flat-cell": lambda: (painted("zulrah", random_solvable(20), 3, colour=(90, 90, 90),
                                  inset=0.0), None),
    "flat-blank": lambda: (painted("gnome_child", random_solvable(21),
                                   random_solvable(21).index(0), colour=(55, 28, 0)), None),
    "puzzle-close": lambda: mixed("castle", "gnome_child", 118),
    "puzzle-close-unsolvable": lambda: mixed("cerberus", "tob", 118),
    "no-blank": lambda: (painted("castle", random_solvable(17), random_solvable(17).index(0),
                                 seed=17, inset=0.1), None),
    "not-found-home": lambda: (pixels(Image.open(ROOT / "screenshots" / "home.png")), None),
    "not-found-decoys": lambda: (decoys_only(), None),
    "not-found-tiny-crop": lambda: (pixels(Image.open(REAL / "examples_source.jpg")), [0, 0, 1]),
}


def test_synthetic_cases_vary():
    """Every puzzle is drawn in both styles and at three different scales."""
    cases = [synthetic_case(i) for i in range(SYNTHETIC_COUNT)]
    for pid in IDS:
        mine = [case for case in cases if case[0] == pid]
        assert {case[3] for case in mine} == {"game", "sprite"}, pid
        assert len({case[1] for case in mine}) == len(mine) == 3, pid
    assert {case[2] for case in cases} == set(SYNTHETIC_QUALITIES)


@pytest.mark.parametrize("name", READING_CASES)
def test_js_recognize_matches_python(name, node, vision, references, reference_payload):
    rgb, crop = READING_CASES[name]()
    expected = python_reading(vision, references, rgb, crop)
    answer = node(VISION_SCRIPT, "--pixels",
                  {"img": picture_payload(rgb), "refs": reference_payload, "crop": crop},
                  append=MODEL)
    assert_same_reading(answer, expected)


def test_flat_cell_takes_the_flat_guard(vision, references):
    """The flat-cell case does reach the guard: a cell's centred norm is under the limit."""
    rgb, _ = READING_CASES["flat-cell"]()
    work, _ = vision.downscale(rgb)
    grid = vision.find_lattice(work)
    limit = vision.FLAT_NORM * np.sqrt(432)
    norms = [vision._centred(vision.cell_features(work, grid, look))[1] for look in ("game", "sprite")]
    assert any((n < limit).any() for n in norms)


def test_cases_reach_every_warning(vision, references):
    """The cases above raise each warning, so their wording and order are compared."""
    close = ui.VALUES["pb_warn_puzzle_close"].format(other="Theatre of Blood", best="Cerberus")
    expected = {"puzzle-close-unsolvable": [close, ui.VALUES["pb_warn_unsolvable"]],
                "second-blank": [ui.VALUES["pb_warn_two_blanks"], ui.VALUES["pb_warn_unsolvable"]]}
    for name, warnings in expected.items():
        rgb, crop = READING_CASES[name]()
        assert python_reading(vision, references, rgb, crop)["warnings"] == warnings, name


def test_js_not_found_matches(node, vision, references, reference_payload):
    rgb = pixels(Image.open(ROOT / "screenshots" / "home.png"))
    answer = node(VISION_SCRIPT, "--pixels",
                  {"img": picture_payload(rgb), "refs": reference_payload, "crop": None},
                  append=MODEL)
    assert answer == {"ok": False, "error": ui.VALUES["pb_err_no_puzzle"]}
    assert answer == python_reading(vision, references, rgb, None)


def test_reader_strings_come_from_ui():
    """Every message is a {{pb_...}} placeholder, and each value fits in a "..." string."""
    source = ui.offline_script(VISION_SCRIPT).read_text(encoding="utf-8")
    keys = re.findall(r'"[{][{](pb_[a-z0-9_]+)[}][}]"', source)
    assert set(keys) >= {"pb_err_no_puzzle", "pb_err_no_blank", "pb_err_bad_upload",
                         "pb_err_format", "pb_err_damaged", "pb_err_too_large", "pb_err_bad_crop",
                         "pb_err_crop_no_puzzle", "pb_err_crop_no_blank",
                         "pb_err_references", "pb_err_reading", "pb_warn_unsolvable",
                         "pb_warn_two_blanks", "pb_warn_puzzle_close"}
    for key in keys:
        assert not re.search(r'["\\\n\r]', ui.VALUES[key]), key
    # No sprite route is named in the reader: the build would inline every picture again.
    assert "/clues/" not in source and "puzzle_boxes_json" not in source


# -- the Hungarian method: the same assignment as scipy, ties included ----------

def hungarian_cases() -> dict:
    cases = {}
    for seed in range(50):
        cases["random-{}".format(seed)] = np.random.default_rng(seed).random((24, 24))
    for seed in range(40):
        rng = np.random.default_rng(100 + seed)
        n = int(rng.integers(2, 25))
        top = (2, 3, 5, 10)[seed % 4]
        cases["integers-{}-n{}-0to{}".format(seed, n, top)] = rng.integers(0, top, (n, n)).astype(float)
    for seed in range(30):
        rng = np.random.default_rng(200 + seed)
        n = int(rng.integers(2, 25))
        base = rng.integers(0, 4, (n, n)).astype(float)
        cases["duplicated-{}-n{}".format(seed, n)] = \
            base[rng.integers(0, n, n)][:, rng.integers(0, n, n)]
    for seed in range(10):
        rng = np.random.default_rng(300 + seed)
        rows = int(rng.integers(2, 12))
        cases["wide-{}".format(seed)] = rng.integers(0, 3, (rows, rows + int(rng.integers(1, 6)))).astype(float)
    cases["constant"] = np.ones((24, 24))
    cases["zeros"] = np.zeros((7, 7))
    cases["one"] = np.array([[3.5]])
    cases["identical-rows"] = np.tile(np.arange(24, dtype=float), (24, 1))
    cases["identical-columns"] = np.tile(np.arange(24, dtype=float)[:, None], (1, 24))
    cases["halves"] = np.random.default_rng(400).integers(0, 8, (24, 24)) / 2
    return cases


HUNGARIAN = hungarian_cases()


@pytest.fixture(scope="module")
def js_assignments(node_module):
    names = list(HUNGARIAN)
    answer = node_module(VISION_SCRIPT, "--hungarian",
                         {"matrices": [HUNGARIAN[name].tolist() for name in names]})
    return dict(zip(names, answer["assignments"]))


@pytest.mark.parametrize("name", HUNGARIAN)
def test_js_hungarian_matches_scipy(name, js_assignments):
    from scipy.optimize import linear_sum_assignment
    rows, columns = linear_sum_assignment(HUNGARIAN[name])
    assert rows.tolist() == list(range(len(rows)))
    assert js_assignments[name] == columns.tolist()


# -- the upload checks of LOCAL_SOLVERS["puzzle-box-recognize"] -----------------
# Node has no image decoder, so the runner stands the pixels in for the
# browser's decoding. A file that fails only when decoded (pb_err_damaged)
# needs a browser and is not checked here.

def data_url(data: bytes) -> str:
    return "data:image/png;base64," + base64.b64encode(data).decode("ascii")


def encoded(image: Image.Image, kind: str, **options) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, kind, **options)
    return buffer.getvalue()


def png_header(width: int, height: int) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data)))

    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", b""))


def python_answer_for(request: dict) -> dict:
    try:
        return clues.run(RECOGNIZE, request)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}


def no_blank_shot() -> Image.Image:
    return Image.fromarray(painted("castle", random_solvable(17), random_solvable(17).index(0),
                                   seed=17, inset=0.1))


def large_image(kind: str, **options) -> bytes:
    return encoded(Image.new("RGB", (2500, 1700)), kind, **options)


REQUESTS = {
    # Refused before any pixel is decoded.
    "image-missing": ({}, None),
    "image-number": ({"image": 7}, None),
    "image-null": ({"image": None}, None),
    "not-a-data-url": ({"image": "iVBORw0KGgo="}, None),
    "no-base64-marker": ({"image": "data:image/png,plain"}, None),
    "bad-characters": ({"image": "data:image/png;base64,@@@@"}, None),
    "bad-length": ({"image": "data:image/png;base64,iVBOR"}, None),
    "bad-padding": ({"image": "data:image/png;base64,iVBORw="}, None),
    "space": ({"image": "data:image/png;base64,iVBO Rw0K"}, None),
    "accent": ({"image": "data:image/png;base64,\u00e9"}, None),
    "text": ({"image": data_url(b"just some notes, renamed to screenshot.png\n")}, None),
    "gif": ({"image": data_url(b"GIF89a" + b"\x00" * 32)}, None),
    "wav": ({"image": data_url(b"RIFF\x40\x00\x00\x00WAVEfmt ")}, None),
    "empty": ({"image": data_url(b"")}, None),
    "heic": ({"image": data_url(b"\x00\x00\x00\x18ftypheic" + b"\x00" * 64)}, None),
    "png-header-over-limit": ({"image": data_url(png_header(3000, 3000))}, None),
    "png-header-bomb": ({"image": data_url(png_header(30_000, 30_000))}, None),
    "jpeg-over-limit": ({"image": data_url(large_image("JPEG", quality=50))}, None),
    "webp-over-limit": ({"image": data_url(large_image("WEBP", quality=10))}, None),
    "webp-lossless-over-limit": ({"image": data_url(large_image("WEBP", lossless=True))}, None),
}


def with_pixels(image: Image.Image, crop=None, kind: str = "PNG", **options) -> tuple:
    request = {"image": data_url(encoded(image, kind, **options))}
    if crop is not None:
        request["crop"] = crop
    return request, image


FIXTURE = Image.open(REAL / "zulrah_scrambled.png").convert("RGB")
_exif = Image.Exif()
_exif[0x0112] = 1  # "upright": the metadata alone makes WebP use its extended header
UPRIGHT = _exif.tobytes()
EMPTY = Image.new("RGB", (400, 400), BACKGROUND)
COMPOSITE = Image.open(REAL / "examples_source.jpg").convert("RGB")
DECODED = {
    "reads": lambda: with_pixels(FIXTURE),
    "reads-with-crop": lambda: with_pixels(COMPOSITE, TRUTH["cerberus_scrambled.png"]["crop"],
                                           "JPEG"),
    "no-puzzle": lambda: with_pixels(EMPTY),
    "crop-no-puzzle": lambda: with_pixels(EMPTY, [10, 10, 300]),
    "crop-too-small": lambda: with_pixels(EMPTY, [0, 0, 1]),
    "no-blank": lambda: with_pixels(no_blank_shot()),
    "crop-no-blank": lambda: with_pixels(no_blank_shot(), [0, 0, 290]),
    # WebP under the pixel limit, in each kind of header the reader parses
    # (test_webp_cases_cover_each_header): it must not be refused.
    "webp-lossy": lambda: with_pixels(FIXTURE, kind="WEBP", quality=90),
    "webp-lossless": lambda: with_pixels(FIXTURE, kind="WEBP", lossless=True),
    "webp-extended": lambda: with_pixels(FIXTURE, kind="WEBP", quality=90, exif=UPRIGHT),
    # JSON cannot tell 10.0 from 10 in JS, so no whole float is sent.
    **{"bad-crop-{}".format(i): (lambda crop=crop: with_pixels(FIXTURE, crop))
       for i, crop in enumerate(["0,0,10", [0, 0], [0, 0, 10, 10], [0, 0, True], [0, 0, 10.5],
                                 [-1, 0, 10], [0, 0, 0], [0, 0, 5000], [200, 0, 100],
                                 [0, 200, 100], {"x": 0}])},
}


def test_webp_cases_cover_each_header():
    kinds = {}
    for name in ("webp-lossy", "webp-lossless", "webp-extended"):
        data = base64.b64decode(DECODED[name]()[0]["image"].partition(",")[2])
        kinds[name] = data[12:16]
    assert kinds == {"webp-lossy": b"VP8 ", "webp-lossless": b"VP8L", "webp-extended": b"VP8X"}


@pytest.mark.parametrize("name", REQUESTS)
def test_js_upload_checks_match(name, node, reference_payload):
    request, _ = REQUESTS[name]
    expected = python_answer_for(request)
    assert expected["ok"] is False
    answer = node(VISION_SCRIPT, "--request",
                  {"request": request, "refs": reference_payload}, append=MODEL)
    assert answer == expected


@pytest.mark.parametrize("name", DECODED)
def test_js_request_matches(name, node, reference_payload):
    request, image = DECODED[name]()
    expected = python_answer_for(request)
    # What the browser hands over is what Pillow decoded (a JPEG decoder may differ).
    decoded = Image.open(io.BytesIO(base64.b64decode(request["image"].partition(",")[2])))
    answer = node(VISION_SCRIPT, "--request",
                  {"request": request, "img": picture_payload(pixels(decoded)),
                   "refs": reference_payload}, append=MODEL)
    if expected["ok"]:
        assert answer["ok"] is True
        assert_same_reading({k: v for k, v in answer.items() if k != "ok"},
                            {k: v for k, v in expected.items() if k != "ok"})
    else:
        assert answer == expected


@pytest.mark.parametrize("name, key", [("crop-no-puzzle", "pb_err_crop_no_puzzle"),
                                       ("crop-no-blank", "pb_err_crop_no_blank"),
                                       ("no-puzzle", "pb_err_no_puzzle"),
                                       ("no-blank", "pb_err_no_blank")])
def test_crop_messages_are_swapped(name, key):
    """The cases above cover each swapped message, and each unswapped one."""
    assert python_answer_for(DECODED[name]()[0]) == {"ok": False, "error": ui.VALUES[key]}


# -- the reader's own failures --------------------------------------------------

def valid_request() -> tuple:
    """A good upload, and its pixels for the runner to hand over."""
    request, image = with_pixels(FIXTURE)
    return request, picture_payload(pixels(image))


def test_unexpected_fault_is_not_shown_raw(node, reference_payload):
    request, img = valid_request()
    broken = MODEL + "\nwindow.PuzzleBoxVision.recognizePixels = () => " \
        "{ throw new TypeError(\"cells[i] is undefined\"); };"
    answer, logged = node(VISION_SCRIPT, "--request",
                          {"request": request, "img": img, "refs": reference_payload},
                          append=broken, stderr=True)
    assert answer == {"ok": False, "error": ui.VALUES["pb_err_reading"]}
    assert "cells[i] is undefined" in logged


@pytest.mark.parametrize("fetch", [
    None,  # no window.PuzzleBoxModel to read the sprites from
    "async () => ({ ok: false, status: 404 })",
    "async () => { throw new TypeError(\"Failed to fetch\"); }",
], ids=["no-model", "not-found", "network"])
def test_sprites_that_wont_load(node, fetch):
    request, img = valid_request()
    append = "" if fetch is None else MODEL + "\nglobalThis.fetch = " + fetch + ";"
    answer = node(VISION_SCRIPT, "--request",
                  {"request": request, "img": img, "realReferences": True}, append=append)
    assert answer == {"ok": False, "error": ui.VALUES["pb_err_references"]}


# -- decoding in the browser, against stand-ins for its image APIs ---------------
# `bitmap`: "works", "old-enum" (an engine that throws a TypeError for
# imageOrientation "from-image") or "error" (a file it can't decode).
# `offscreen`: "works", "null-context" (getContext("2d") gives null) or "missing".

FAKE_BROWSER = """
globalThis.__calls = [];
globalThis.__canvases = [];
const scenario = %s;
const log = (entry) => globalThis.__calls.push(entry);
function fakeCanvas(kind, width, height, works) {
  const canvas = {
    kind, width, height,
    getContext(type, settings) {
      log(kind + " context " + type + " " + settings.colorSpace);
      if (!works) return null;
      return {
        drawImage(bitmap) { log(kind + " draw " + bitmap.width + "x" + bitmap.height); },
        getImageData(x, y, w, h, settings) {
          log(kind + " read " + (settings && settings.colorSpace));
          return { data: new Uint8ClampedArray(w * h * 4) };
        },
      };
    },
  };
  globalThis.__canvases.push(canvas);
  return canvas;
}
globalThis.createImageBitmap = async (blob, options) => {
  log("bitmap " + (options.imageOrientation || "-") + " " + options.colorSpaceConversion
      + " " + options.premultiplyAlpha);
  if (scenario.bitmap === "error") throw new Error("The source image could not be decoded.");
  if (scenario.bitmap === "old-enum" && "imageOrientation" in options) {
    throw new TypeError("not a valid enum value of type ImageOrientation");
  }
  return { width: 3, height: 2, close() { log("bitmap close"); } };
};
if (scenario.offscreen !== "missing") {
  globalThis.OffscreenCanvas = function (width, height) {
    return fakeCanvas("offscreen", width, height, scenario.offscreen === "works");
  };
}
globalThis.document = {
  createElement(tag) { log("create " + tag); return fakeCanvas("page", 0, 0, true); },
};
"""

ASKED = "bitmap from-image none none"
RETRIED = "bitmap - none none"
DRAWN = ["{0} context 2d srgb", "{0} draw 3x2", "{0} read srgb"]


def drawn(kind: str) -> list:
    return [line.format(kind) for line in DRAWN]


def fake_browser(bitmap: str = "works", offscreen: str = "works") -> str:
    return FAKE_BROWSER % json.dumps({"bitmap": bitmap, "offscreen": offscreen})


@pytest.mark.parametrize("bitmap, offscreen, calls, canvases", [
    ("works", "works", [ASKED, *drawn("offscreen"), "bitmap close"], [["offscreen", 0, 0]]),
    ("old-enum", "works", [ASKED, RETRIED, *drawn("offscreen"), "bitmap close"],
     [["offscreen", 0, 0]]),
    ("works", "null-context",
     [ASKED, "offscreen context 2d srgb", "create canvas", *drawn("page"), "bitmap close"],
     [["offscreen", 0, 0], ["page", 0, 0]]),
    ("works", "missing", [ASKED, "create canvas", *drawn("page"), "bitmap close"],
     [["page", 0, 0]]),
], ids=["offscreen", "retry-without-orientation", "offscreen-without-2d", "no-offscreen"])
def test_decode_fallbacks(node, bitmap, offscreen, calls, canvases):
    png = encoded(Image.new("RGB", (3, 2)), "PNG")
    answer = node(VISION_SCRIPT, "--decode", {"data": base64.b64encode(png).decode("ascii")},
                  append=fake_browser(bitmap, offscreen))
    # Every canvas is emptied once read, so its memory goes back at once.
    assert answer == {"width": 3, "height": 2, "bytes": 24, "calls": calls,
                      "canvases": canvases}


def test_decode_failure_is_not_retried(node):
    png = encoded(Image.new("RGB", (3, 2)), "PNG")
    answer = node(VISION_SCRIPT, "--decode", {"data": base64.b64encode(png).decode("ascii")},
                  append=fake_browser("error"))
    assert answer == {"error": "The source image could not be decoded.", "type": "Error",
                      "calls": [ASKED], "canvases": []}


@pytest.mark.parametrize("bitmap, key", [("error", "pb_err_damaged"),
                                         ("old-enum", "pb_err_no_puzzle")])
def test_decoding_through_the_solver(node, reference_payload, bitmap, key):
    """An old engine still reads the picture (3 x 2 and black, so there's no
    puzzle in it); a file the browser can't decode is reported as damaged."""
    request, _ = valid_request()
    answer = node(VISION_SCRIPT, "--request",
                  {"request": request, "refs": reference_payload, "realDecode": True},
                  append=MODEL + fake_browser(bitmap))
    assert answer == {"ok": False, "error": ui.VALUES[key]}
