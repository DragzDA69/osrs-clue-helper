"""SYNTHETIC screenshots of the Puzzle Box, built from the solved sprites.

Nothing here is a capture of the game. Accuracy measured on these pictures says
how recognition copes with scaling, JPEG and clutter, not with a real phone, so
report it apart from the accuracy on the real fixtures.
"""

from __future__ import annotations

import io
from pathlib import Path

from PIL import Image, ImageDraw

import ui

SPRITES = Path(__file__).resolve().parent.parent / "docs" / "images" / "puzzle_box"

BACKGROUND = (24, 24, 24)
# The decoy stands in for the inventory and side panels: brown grid lines that
# are not the puzzle's.
DECOY_LINE = (66, 44, 0)
DECOY_FILL = (73, 64, 53)
DECOY_COLUMNS, DECOY_ROWS, DECOY_BOX, DECOY_WIDTH, DECOY_GAP = 4, 7, 40, 3, 12


# The look of a scrambled board, measured on the three real crops in
# tests/fixtures/puzzle_box/real/, whose pitch is 37 px. Across one pitch a tile
# is 1 px of black border, 30 px of art and 1 px of border, then 5 px of brown
# to the next tile. The art is the whole solved cell scaled down, not a crop of
# it: a real tile matches its solved cell best (mean NCC 0.945) when nearly the
# whole cell is compared, and only 0.87 when compared one to one. The empty
# square has no border and is flat out to where the borders would be. The real
# solved boards show none of this, only the sprite's thin lines.
GAME_GAP = 5 / 37
GAME_BORDER = 1 / 37
GAME_LINE = (66, 46, 6)
GAME_BLACK = (10, 3, 0)
GAME_BLANK = (48, 21, 0)
# The game look is drawn this many times the sprite's size and then scaled down,
# because its widths are not whole sprite pixels.
SUPERSAMPLE = 4

SOLVED_BOARD = tuple(range(1, 25)) + (0,)


def sprite(puzzle_id: str) -> Image.Image:
    path = SPRITES / "puzzle_box_{}_solved.png".format(puzzle_id)
    return Image.open(path).convert("RGB")


def _scrambled(puzzle_id: str, board) -> Image.Image:
    geometry = ui.PUZZLE_BOX_SPRITE
    pitch, cell = int(geometry["pitch"]), int(geometry["cell"])

    def box(position: int) -> tuple:
        row, column = divmod(position, 5)
        x = int(geometry["cellX"]) + pitch * column
        y = int(geometry["cellY"]) + pitch * row
        return (x, y, x + cell, y + cell)

    solved = sprite(puzzle_id)
    picture = solved.copy()
    for position, tile in enumerate(board):
        # Tile n's art is the solved cell n - 1; the blank's is the last cell.
        picture.paste(solved.crop(box(tile - 1 if tile else 24)), box(position)[:2])
    return picture


def _game(puzzle_id: str, board) -> Image.Image:
    """The scrambled look, SUPERSAMPLE times the sprite's size."""
    geometry = ui.PUZZLE_BOX_SPRITE
    pitch, cell = geometry["pitch"], int(geometry["cell"])
    left, top = int(geometry["cellX"]), int(geometry["cellY"])
    # The first grid lines, as pixel edges rather than pixel indices.
    x0, y0 = geometry["latticeX"] + 0.5, geometry["latticeY"] + 0.5

    def box(column: int, row: int, inset: float) -> tuple:
        """The square `inset` inside the grid lines around a cell, enlarged."""
        x, y = x0 + pitch * column, y0 + pitch * row
        return tuple(round(v * SUPERSAMPLE) for v in
                     (x + inset, y + inset, x + pitch - inset, y + pitch - inset))

    solved = sprite(puzzle_id)
    picture = solved.resize((solved.width * SUPERSAMPLE, solved.height * SUPERSAMPLE),
                            Image.Resampling.BILINEAR)
    draw = ImageDraw.Draw(picture)
    lattice_box = box(0, 0, 0)[:2] + box(4, 4, 0)[2:]
    draw.rectangle((lattice_box[0], lattice_box[1], lattice_box[2] - 1, lattice_box[3] - 1),
                   fill=GAME_LINE)
    half_gap, border = pitch * GAME_GAP / 2, pitch * GAME_BORDER
    for position, tile in enumerate(board):
        row, column = divmod(position, 5)
        outer = box(column, row, half_gap)
        draw.rectangle((outer[0], outer[1], outer[2] - 1, outer[3] - 1),
                       fill=GAME_BLACK if tile else GAME_BLANK)
        if tile:
            source_row, source_column = divmod(tile - 1, 5)
            x, y = left + int(pitch) * source_column, top + int(pitch) * source_row
            inner = box(column, row, half_gap + border)
            art = solved.crop((x, y, x + cell, y + cell)).resize(
                (inner[2] - inner[0], inner[3] - inner[1]), Image.Resampling.BILINEAR)
            picture.paste(art, inner[:2])
    return picture


def _trim_box() -> tuple:
    """The part of the sprite kept by `trim_frame`: the cells and 1 px around."""
    geometry = ui.PUZZLE_BOX_SPRITE
    left, top = int(geometry["cellX"]), int(geometry["cellY"])
    span = 4 * int(geometry["pitch"]) + int(geometry["cell"])
    return (left - 1, top - 1, left + span + 1, top + span + 1)


def _picture_size(scale: float, trim_frame: bool) -> tuple:
    """(unscaled width, height), (drawn width, height) of the puzzle picture."""
    geometry = ui.PUZZLE_BOX_SPRITE
    left, top, right, bottom = _trim_box() if trim_frame else (
        0, 0, int(geometry["width"]), int(geometry["height"]))
    full = (right - left, bottom - top)
    return full, (round(full[0] * scale), round(full[1] * scale))


def lattice(scale: float, offset: tuple = (0, 0), trim_frame: bool = False) -> tuple:
    """(x0, y0, pitch_x, pitch_y) of the grid in a `render_board` picture.

    x0 and y0 are the centres of the first vertical and horizontal grid lines
    and the pitches the distance between lines, all in output pixel indices (a
    pixel's centre is a whole number). It holds for both styles. With
    `trim_frame` the first lines fall just outside the picture, so x0 - offset
    and y0 - offset are negative.
    """
    geometry = ui.PUZZLE_BOX_SPRITE
    full, size = _picture_size(scale, trim_frame)
    crop = _trim_box()[:2] if trim_frame else (0, 0)
    origin, pitches = [], []
    for axis, key in enumerate(("latticeX", "latticeY")):
        factor = size[axis] / full[axis]
        origin.append(offset[axis] + (geometry[key] + 0.5 - crop[axis]) * factor - 0.5)
        pitches.append(geometry["pitch"] * factor)
    return (*origin, *pitches)


def _decoy_grid() -> Image.Image:
    step = DECOY_BOX + DECOY_WIDTH
    grid = Image.new("RGB", (DECOY_COLUMNS * step + DECOY_WIDTH,
                             DECOY_ROWS * step + DECOY_WIDTH), DECOY_LINE)
    draw = ImageDraw.Draw(grid)
    for row in range(DECOY_ROWS):
        for column in range(DECOY_COLUMNS):
            x, y = DECOY_WIDTH + column * step, DECOY_WIDTH + row * step
            draw.rectangle((x, y, x + DECOY_BOX - 1, y + DECOY_BOX - 1), fill=DECOY_FILL)
    return grid


def _beside(puzzle: tuple, size: tuple, canvas: tuple) -> tuple:
    """A corner for a `size` box on `canvas` that is clear of the `puzzle` box."""
    left, top, right, bottom = puzzle
    width, height = size
    clamp_x = max(0, min(left, canvas[0] - width))
    clamp_y = max(0, min(top, canvas[1] - height))
    for x, y in ((right + DECOY_GAP, clamp_y), (left - DECOY_GAP - width, clamp_y),
                 (clamp_x, bottom + DECOY_GAP), (clamp_x, top - DECOY_GAP - height)):
        if x >= 0 and y >= 0 and x + width <= canvas[0] and y + height <= canvas[1]:
            return (x, y)
    raise ValueError("no room for the decoy grid on a {}x{} canvas".format(*canvas))


def render_board(puzzle_id: str, board, scale: float, offset: tuple = (0, 0),
                 canvas: tuple | None = None, jpeg_quality: int | None = None,
                 decoys: bool = False, trim_frame: bool = False,
                 style: str = "game") -> Image.Image:
    """A SYNTHETIC screenshot showing `board` of `puzzle_id`, as an RGB image.

    The puzzle is scaled (bilinear) by `scale` and its top left corner put at
    `offset`. `style` "game" draws a scrambled board as the game does, with
    gaps between black-bordered tiles, and the solved board as the sprite.
    "sprite" rearranges the sprite's cells and keeps its thin lines. The frame
    and grid are in the same place in both: see `lattice`. `canvas` defaults to just big enough for what is drawn on it.
    `trim_frame` leaves only the dark inner edge of the frame. `decoys` draws a
    brown 4x7 grid beside the puzzle, and raises ValueError if a given canvas
    has no room for it.
    """
    if style not in ("game", "sprite"):
        raise ValueError("unknown style {!r}".format(style))
    drawn_large = style == "game" and tuple(board) != SOLVED_BOARD
    picture = _game(puzzle_id, board) if drawn_large else _scrambled(puzzle_id, board)
    if trim_frame:
        factor = SUPERSAMPLE if drawn_large else 1
        picture = picture.crop(tuple(v * factor for v in _trim_box()))
    size = _picture_size(scale, trim_frame)[1]
    if size != picture.size:
        picture = picture.resize(size, Image.Resampling.BILINEAR)
    x, y = offset
    grid = _decoy_grid() if decoys else None
    if canvas is None:
        canvas = (x + size[0], y + size[1])
        if grid:
            canvas = (canvas[0] + DECOY_GAP + grid.width, max(canvas[1], grid.height))
    shot = Image.new("RGB", canvas, BACKGROUND)
    shot.paste(picture, (x, y))
    if grid:
        shot.paste(grid, _beside((x, y, x + size[0], y + size[1]), grid.size, canvas))
    if jpeg_quality is None:
        return shot
    buffer = io.BytesIO()
    shot.save(buffer, "JPEG", quality=jpeg_quality)
    return Image.open(buffer).convert("RGB")
