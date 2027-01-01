"""The synthetic screenshots have to be what they claim before anything is measured on them."""

from __future__ import annotations

import numpy as np
import pytest

import ui
from boards import scramble
from clues.puzzle_box.solvers.puzzle_box import SOLVED
from synthetic import DECOY_LINE, GAME_BLANK, lattice, render_board, sprite


def test_render_board_solved_matches_sprite():
    original = sprite("zulrah")
    shot = render_board("zulrah", SOLVED, 1.0, offset=(0, 0), canvas=original.size)
    assert np.array_equal(np.asarray(shot), np.asarray(original))


def test_sprite_style_puts_each_tile_in_its_slot():
    geometry = ui.PUZZLE_BOX_SPRITE
    pitch, size = int(geometry["pitch"]), int(geometry["cell"])

    def cell(picture, position):
        row, column = divmod(position, 5)
        x = int(geometry["cellX"]) + pitch * column
        y = int(geometry["cellY"]) + pitch * row
        return picture[y:y + size, x:x + size]

    board = scramble(1, 40)
    original = np.asarray(sprite("zulrah"))
    shot = np.asarray(render_board("zulrah", board, 1.0, style="sprite"))
    for position, tile in enumerate(board):
        source = tile - 1 if tile else 24
        assert np.array_equal(cell(shot, position), cell(original, source)), position


def brown(pixel) -> bool:
    r, g, b = (int(v) for v in pixel)
    return 35 <= r <= 120 and 15 <= g <= 85 and b <= 40 and r > g > b


@pytest.mark.parametrize("trim_frame", [False, True])
@pytest.mark.parametrize("style", ["game", "sprite"])
def test_lattice_predicts_the_grid_lines(style, trim_frame):
    board = scramble(1, 40)
    shot = np.asarray(render_board("zulrah", board, 0.74, offset=(30, 40), style=style,
                                   trim_frame=trim_frame))
    x0, y0, pitch_x, pitch_y = lattice(0.74, offset=(30, 40), trim_frame=trim_frame)
    for position, tile in enumerate(board):
        row, column = divmod(position, 5)
        x = round(x0 + pitch_x * (column + 0.5))
        y = round(y0 + pitch_y * (row + 0.5))
        if tile:  # the empty square is brown itself
            assert not brown(shot[y, x]), position
        if column:
            assert brown(shot[y, round(x0 + pitch_x * column)]), position
        if row:
            assert brown(shot[round(y0 + pitch_y * row), x]), position


def test_game_style_has_a_gap_and_a_black_border_around_each_tile():
    board = scramble(1, 40)
    # 0.74 is the scale of the real crops: 5 px of brown and 1 px of black.
    game, thin = (np.asarray(render_board("zulrah", board, 0.74, style=style)).astype(int)
                  for style in ("game", "sprite"))
    x0, y0, pitch_x, pitch_y = lattice(0.74)
    thin_edges_black = 0
    for position, tile in enumerate(board):
        row, column = divmod(position, 5)
        y = round(y0 + pitch_y * (row + 0.5))
        left = x0 + pitch_x * column
        if not tile:
            middle = game[y, round(left + pitch_x / 2)]
            assert np.abs(middle - GAME_BLANK).max() <= 2
            continue
        for line, inward in ((left, 1), (left + pitch_x, -1)):
            at = lambda picture, distance: picture[y, round(line + inward * distance)]
            assert brown(at(game, 1)), position
            # The border is 1 px at 2.5 to 3.5 from the line's centre, so
            # rounding can put it on either of two pixels.
            darkest = lambda picture: min(at(picture, d).max() for d in (2.5, 3, 3.5))
            assert darkest(game) <= 45, position  # the brown line's red is 66
            thin_edges_black += darkest(thin) <= 45
    # The sprite style has art there, a little of which is itself near black.
    assert thin_edges_black < 8


@pytest.mark.parametrize("canvas", [(900, 500), (320, 700), None])
def test_decoys_draw_a_brown_grid_clear_of_the_puzzle(canvas):
    board = scramble(1, 40)
    offset = (10, 10)
    plain = render_board("zulrah", board, 1.0, offset=offset, canvas=canvas or (900, 500))
    shot = render_board("zulrah", board, 1.0, offset=offset, canvas=canvas, decoys=True)
    plain, shot = np.asarray(plain), np.asarray(shot)
    height, width = sprite("zulrah").size[::-1]
    puzzle = (slice(10, 10 + height), slice(10, 10 + width))

    assert np.array_equal(shot[puzzle], plain[puzzle])
    lines = (shot == DECOY_LINE).all(axis=2)
    lines[puzzle] = False
    # 8 horizontal and 5 vertical lines of a 4x7 grid of 40 px boxes.
    assert lines.sum() > 5000


def test_trim_frame_leaves_only_the_dark_inner_edge():
    full = render_board("zulrah", SOLVED, 1.0)
    trimmed = render_board("zulrah", SOLVED, 1.0, trim_frame=True)
    assert trimmed.width < full.width and trimmed.height < full.height
    assert trimmed.size == (248, 248)

    pixels = np.asarray(trimmed).astype(int)
    for edge in (pixels[0], pixels[-1], pixels[:, 0], pixels[:, -1]):
        # The wide frame's red is 76 to 100 and the line inside it about 55; the
        # median is used because the sprite's own JPEG noise strays either way.
        assert np.median(edge[:, 0]) <= 60
        assert (edge[:, 0] > edge[:, 2]).all()
