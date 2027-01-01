"""Reading a Puzzle Box from a screenshot: clues/puzzle_box/solvers/puzzle_box_vision.py.

Two kinds of picture are used, and their results mean different things:

- REAL: the crops of tests/fixtures/puzzle_box/real/, cut from one image of the
  game, whose boards the user checked by eye (truth.json). They are the
  authority on accuracy.
- SYNTHETIC: tests/synthetic.py's renders. "game" style draws a scrambled board
  the way the game does (small bordered tiles with brown gaps), "sprite" style
  rearranges the sprite's cells. They test scale, JPEG, clutter and the edge
  cases, not the real look.
"""

from __future__ import annotations

import json
import random
import time
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

import ui
from boards import random_solvable, scramble
from clues.puzzle_box.solvers import puzzle_box_vision as vision
from clues.puzzle_box.solvers.puzzle_box import SOLVED, is_solvable
from synthetic import BACKGROUND, _decoy_grid, lattice, render_board, sprite

ROOT = Path(__file__).resolve().parent.parent
REAL = ROOT / "tests" / "fixtures" / "puzzle_box" / "real"
TRUTH = json.loads((REAL / "truth.json").read_text(encoding="utf-8"))
IDS = [entry["id"] for entry in ui.PUZZLE_BOXES]
SOLVED_LIST = list(SOLVED)
NOT_FOUND = "Crop it by hand"


@pytest.fixture(scope="module")
def references():
    return vision.load_references()


def pixels(image: Image.Image) -> np.ndarray:
    return np.asarray(image.convert("RGB"))


def read(image: Image.Image, references, crop=None) -> dict:
    return vision.recognize_pixels(pixels(image), references, crop=crop)


def wrong_cells(result: dict, board) -> list[int]:
    return [i for i, (got, want) in enumerate(zip(result["board"], board)) if got != want]


def cell_box(scale: float, offset: tuple, position: int, inset: float) -> tuple:
    """(left, top, right, bottom) of a cell `inset` pitches inside its grid lines."""
    x0, y0, pitch_x, pitch_y = lattice(scale, offset)
    row, column = divmod(position, 5)
    return (round(x0 + (column + inset) * pitch_x), round(y0 + (row + inset) * pitch_y),
            round(x0 + (column + 1 - inset) * pitch_x), round(y0 + (row + 1 - inset) * pitch_y))


# -- building blocks ---------------------------------------------------------

def test_downscale_box_averages_by_whole_factor():
    rng = np.random.default_rng(1)
    picture = rng.integers(0, 256, (900, 1700, 3), dtype=np.uint8)
    small, factor = vision.downscale(picture)
    assert factor == 3
    assert small.shape == (300, 566, 3)
    assert small[1, 2] == pytest.approx(picture[3:6, 6:9].reshape(-1, 3).mean(0))


def test_downscale_leaves_small_pictures_alone():
    picture = np.zeros((600, 800, 3), dtype=np.uint8)
    small, factor = vision.downscale(picture)
    assert factor == 1 and small.shape == picture.shape


def test_references_cover_every_puzzle(references):
    assert sorted(references) == sorted(IDS)
    for picture in references.values():
        assert picture.dtype == np.uint8 and picture.shape == (283, 284, 3)


def test_cell_features_shape(references):
    geometry = ui.PUZZLE_BOX_SPRITE
    grid = vision.Lattice(geometry["latticeX"], geometry["latticeY"], geometry["pitch"], 1.0)
    features = vision.cell_features(references["zulrah"], grid)
    assert features.shape == (25, 12, 12, 3) and features.dtype == np.float64


# -- the lattice -------------------------------------------------------------

@pytest.mark.parametrize("pid", [i for i in IDS if i != "tob"])
def test_lattice_on_sprite(pid):
    found = vision.find_lattice(pixels(sprite(pid)))
    assert found is not None
    assert abs(found.x0 - 16.5) <= 1 and abs(found.y0 - 15.5) <= 1
    assert abs(found.pitch - 50) <= 0.3


def test_lattice_on_tob_sprite():
    # The ToB sprite is softer, so its lines are found less exactly.
    found = vision.find_lattice(pixels(sprite("tob")))
    assert found is not None
    assert abs(found.x0 - 16.5) <= 1.5 and abs(found.y0 - 15.5) <= 1.5
    assert abs(found.pitch - 50) <= 0.3


@pytest.mark.parametrize("style", ["game", "sprite"])
@pytest.mark.parametrize("scale", [0.74, 1.3])
def test_lattice_matches_render_geometry(style, scale):
    offset = (30, 40)
    shot = render_board("cerberus", scramble(3, 60), scale, offset=offset,
                        canvas=(int(290 * scale) + 70, int(290 * scale) + 80), style=style)
    x0, y0, pitch_x, pitch_y = lattice(scale, offset)
    found = vision.find_lattice(pixels(shot))
    assert found is not None
    assert abs(found.x0 - x0) <= 1 and abs(found.y0 - y0) <= 1
    assert abs(found.pitch - (pitch_x + pitch_y) / 2) <= 0.3


# -- whole readings ----------------------------------------------------------

@pytest.mark.parametrize("pid", IDS)
def test_sprite_reads_as_solved(pid, references):
    result = read(sprite(pid), references)
    assert result["puzzle"] == pid
    assert result["board"] == SOLVED_LIST
    assert result["uncertain"] == []
    assert result["blank"] == 24
    assert result["solvable"] is True


def test_result_holds_plain_json_values(references):
    result = read(sprite("castle"), references)
    assert set(result) >= {"puzzle", "board", "blank", "confidence", "uncertain",
                           "puzzleScores", "solvable", "warnings", "crop"}
    assert all(type(tile) is int for tile in result["board"])
    assert type(result["blank"]) is int
    assert all(type(value) is float for value in result["confidence"])
    assert all(type(value) is int for value in result["crop"])
    assert [entry["puzzle"] for entry in result["puzzleScores"]][0] == "castle"
    assert sorted(entry["puzzle"] for entry in result["puzzleScores"]) == sorted(IDS)
    json.dumps(result)


def test_crop_spans_the_outer_grid_lines(references):
    scale, offset = 1.2, (37, 21)
    shot = render_board("troll", scramble(5, 80), scale, offset=offset, canvas=(420, 400))
    x0, y0, pitch_x, pitch_y = lattice(scale, offset)
    x, y, size = read(shot, references)["crop"]
    assert abs(x - x0) <= 1 and abs(y - y0) <= 1
    assert abs(size - 5 * (pitch_x + pitch_y) / 2) <= 2


@pytest.mark.parametrize("name", sorted(TRUTH))
def test_real_fixture(name, references):
    truth = TRUTH[name]
    result = read(Image.open(REAL / name), references)
    assert result["puzzle"] == truth["puzzle"]
    assert result["board"] == truth["board"]
    assert result["solvable"] is True
    assert result["uncertain"] == []
    assert result["warnings"] == []
    assert result["look"] == ("game" if "scrambled" in name else "sprite")


def test_real_composite_picks_one_correctly(references):
    result = read(Image.open(REAL / "examples_source.jpg"), references)
    x, y, size = result["crop"]
    centre = (x + size / 2, y + size / 2)
    matches = [name for name, truth in TRUTH.items()
               if abs(truth["crop"][0] + truth["crop"][2] / 2 - centre[0]) <= 10
               and abs(truth["crop"][1] + truth["crop"][2] / 2 - centre[1]) <= 10]
    assert len(matches) == 1, (result["crop"], matches)
    assert result["puzzle"] == TRUTH[matches[0]]["puzzle"]
    assert result["board"] == TRUTH[matches[0]]["board"]


def synthetic_cases() -> list:
    """Every puzzle at every scale, with and without JPEG, in both styles.

    Seeded, so the same pictures are drawn on every run.
    """
    rng = random.Random(8)
    cases = []
    for p, pid in enumerate(IDS):
        for s, scale in enumerate((0.5, 0.8, 1.5, 3.0)):
            for q, quality in enumerate((None, 70)):
                style = ("game", "sprite")[(p + s + q) % 2]
                offset = (rng.randrange(0, 41), rng.randrange(0, 41))
                margin = (rng.randrange(0, 41), rng.randrange(0, 41))
                cases.append((pid, scale, quality, style, rng.randrange(10 ** 6), offset, margin))
    return cases


@pytest.mark.parametrize("case", synthetic_cases(),
                         ids=lambda c: "{}-{}-q{}-{}".format(c[0], c[1], c[2], c[3]))
def test_synthetic(case, references):
    pid, scale, quality, style, seed, offset, margin = case
    board = random_solvable(seed)
    size = (round(284 * scale), round(283 * scale))
    canvas = (offset[0] + size[0] + margin[0], offset[1] + size[1] + margin[1])
    shot = render_board(pid, board, scale, offset=offset, canvas=canvas,
                        jpeg_quality=quality, style=style)
    result = read(shot, references)
    assert result["puzzle"] == pid
    assert result["board"] == list(board)
    assert result["uncertain"] == []


@pytest.mark.parametrize("scale", [1.0, 1.5])
def test_decoy_brown_grid_ignored(scale, references):
    board = random_solvable(11)
    shot = render_board("zulrah", board, scale, offset=(300, 200), canvas=(1600, 900),
                        decoys=True)
    result = read(shot, references)
    assert result["puzzle"] == "zulrah"
    assert result["board"] == list(board)


def test_no_puzzle_not_found(references):
    with pytest.raises(ValueError, match=NOT_FOUND):
        read(Image.open(ROOT / "screenshots" / "home.png"), references)

    shot = Image.new("RGB", (1600, 900), BACKGROUND)
    grid = _decoy_grid()
    shot.paste(grid, (200, 150))
    shot.paste(grid.resize((grid.width * 2, grid.height * 2)), (700, 100))
    with pytest.raises(ValueError, match=NOT_FOUND):
        read(shot, references)


def test_manual_crop(references):
    board = random_solvable(12)
    offset = (700, 400)
    shot = render_board("castle", board, 0.5, offset=offset, canvas=(1600, 900), decoys=True)
    size = round(284 * 0.5)
    crop = [offset[0] - 8, offset[1] - 8, size + 16]
    result = read(shot, references, crop=crop)
    assert result["puzzle"] == "castle"
    assert result["board"] == list(board)


def test_unsolvable_reading_reported_not_fixed(references):
    board = list(SOLVED)
    board[0], board[1] = board[1], board[0]
    assert not is_solvable(tuple(board))
    result = read(render_board("tree", board, 1.0, offset=(10, 10)), references)
    assert result["board"] == board
    assert result["solvable"] is False
    assert any("can't be solved" in warning for warning in result["warnings"])


def test_blank_detected_explicitly(references):
    board = list(SOLVED)
    board[7], board[24] = board[24], board[7]
    assert is_solvable(tuple(board))
    result = read(render_board("gnome_child", board, 1.0, offset=(10, 10)), references)
    assert result["blank"] == 7
    assert result["board"][7] == 0
    assert result["board"] == board


@pytest.mark.parametrize("style", ["game", "sprite"])
def test_edge_cropped_frame(style, references):
    board = random_solvable(13)
    shot = render_board("cerberus", board, 1.0, trim_frame=True, style=style)
    result = read(shot, references)
    assert result["puzzle"] == "cerberus"
    assert result["board"] == list(board)

    shot = render_board("castle", board, 0.8, trim_frame=True, canvas=(400, 300), style=style)
    result = read(shot, references)
    assert result["puzzle"] == "castle"
    assert result["board"] == list(board)


@pytest.mark.parametrize("pid", ["zulrah", "castle", "tob"])
def test_small_puzzle_correct_or_flagged(pid, references):
    board = random_solvable(14)
    shot = render_board(pid, board, 0.4, offset=(20, 20), canvas=(160, 160))
    result = read(shot, references)
    assert result["puzzle"] == pid
    wrong = wrong_cells(result, board)
    assert set(wrong) <= set(result["uncertain"]), (wrong, result["uncertain"])


@pytest.mark.parametrize("pid, pairs", [("castle", [(6, 10), (21, 24)]),
                                        ("tree", [(1, 5), (11, 15)])])
@pytest.mark.parametrize("style", ["game", "sprite"])
def test_twin_tiles_told_apart(pid, pairs, style, references):
    # These tiles differ only in a small mark near one edge. Two swaps keep the
    # board solvable.
    board = list(SOLVED)
    for t, u in pairs:
        board[t - 1], board[u - 1] = u, t
    result = read(render_board(pid, board, 1.0, offset=(10, 10), style=style), references)
    assert result["board"] == board
    assert result["uncertain"] == []


@pytest.mark.parametrize("pid, pair", [("castle", (6, 10)), ("tree", (11, 15))])
def test_single_twin_swap_read_as_is(pid, pair, references):
    # One swap of a near-identical pair makes the board unsolvable; the reading
    # must keep the swap, not "fix" it into the solvable twin order.
    board = list(SOLVED)
    t, u = pair
    board[t - 1], board[u - 1] = u, t
    assert not is_solvable(tuple(board))
    result = read(render_board(pid, board, 1.0, offset=(10, 10)), references)
    assert result["board"] == board
    assert result["solvable"] is False
    assert any("can't be solved" in warning for warning in result["warnings"])


def test_twin_pairs_are_disjoint(references):
    features = vision._reference_features(references)
    for pid in IDS:
        pairs = vision._twins(features[pid])
        tiles = [tile for pair in pairs for tile in pair]
        assert len(tiles) == len(set(tiles)), (pid, pairs)
        assert pairs == sorted(pairs)
    assert vision._twins(features["castle"]) == [(6, 10), (21, 24)]


def test_ambiguous_flagged(references):
    board = random_solvable(15)
    scale, offset = 1.0, (10, 10)
    shot = pixels(render_board("troll", board, scale, offset=offset)).copy()
    noisy = [3, 12, 20]
    noise = np.random.default_rng(15)
    for position in noisy:
        if board[position] == 0:
            continue
        left, top, right, bottom = cell_box(scale, offset, position, 0.12)
        shot[top:bottom, left:right] = noise.integers(0, 256, (bottom - top, right - left, 3))
    result = vision.recognize_pixels(shot, references)
    for position in noisy:
        if board[position]:
            assert position in result["uncertain"]


def test_second_blank_lookalike_flagged(references):
    board = random_solvable(16)
    scale, offset = 1.0, (10, 10)
    shot = pixels(render_board("castle", board, scale, offset=offset)).copy()
    blank = board.index(0)
    other = 0 if blank else 1
    source = cell_box(scale, offset, blank, 0.1)
    target = cell_box(scale, offset, other, 0.1)
    width, height = source[2] - source[0], source[3] - source[1]
    shot[target[1]:target[1] + height, target[0]:target[0] + width] = \
        shot[source[1]:source[3], source[0]:source[2]]
    result = vision.recognize_pixels(shot, references)
    assert blank in result["uncertain"] and other in result["uncertain"]
    assert any("empty square" in warning for warning in result["warnings"])


def test_missing_blank_raises(references):
    board = random_solvable(17)
    scale, offset = 1.0, (10, 10)
    shot = pixels(render_board("castle", board, scale, offset=offset)).copy()
    left, top, right, bottom = cell_box(scale, offset, board.index(0), 0.1)
    shot[top:bottom, left:right] = np.random.default_rng(17).integers(
        0, 256, (bottom - top, right - left, 3))
    with pytest.raises(ValueError, match="empty square"):
        vision.recognize_pixels(shot, references)


def test_full_screen_reading_is_quick(references):
    board = random_solvable(18)
    shot = pixels(render_board("tob", board, 1.5, offset=(500, 250), canvas=(1600, 900),
                               decoys=True))
    # Warm up first, so importing scipy and building the reference features
    # are not timed.
    vision.recognize_pixels(pixels(sprite("tob")), references)
    started = time.perf_counter()
    result = vision.recognize_pixels(shot, references)
    elapsed = time.perf_counter() - started
    assert result["board"] == list(board)
    assert elapsed < 2, elapsed
