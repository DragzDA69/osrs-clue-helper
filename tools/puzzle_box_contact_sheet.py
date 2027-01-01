"""Proposes the board in a scrambled Puzzle Box crop and draws a sheet to check it by.

    python tools/puzzle_box_contact_sheet.py <scrambled.png> <solved.png> [--out DIR]

Both crops must show the whole board. Each scrambled cell is matched by normalised
cross-correlation (NCC) to a cell of the solved picture, one tile used once. The
proposal is printed as JSON and is only a proposal: a person confirms it from the
sheet, contact_<name>.png in DIR.
"""

from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy.optimize import linear_sum_assignment

SIZE = 5
CELLS = SIZE * SIZE
PATCH = 28
# The part of a scrambled cell that is art, clear of the gap and black border
# between tiles, as a share of the lattice pitch.
SCRAMBLED_SHARE = 0.76
# Scrambled tiles are drawn with gaps between them and solved ones are not, so
# how much of a solved cell lines up with a scrambled one is searched for.
SOLVED_SHARES = (0.72, 0.76, 0.80, 0.84, 0.88, 0.92)
SHIFTS = (-0.04, -0.02, 0.0, 0.02, 0.04)


def brown_mask(image: Image.Image) -> np.ndarray:
    r, g, b = (np.asarray(image).astype(int)[..., i] for i in range(3))
    return (r >= 35) & (r <= 120) & (g >= 15) & (g <= 85) & (b <= 40) & (r > g) & (g > b)


def fit_axis(profile: np.ndarray) -> tuple:
    """(origin, pitch) of the 6 lattice lines, from the 4 inner brown bands."""
    length = len(profile)
    on = profile > 0.6
    bands = []
    for i in np.flatnonzero(on):
        # JPEG can split a line in two; bands this close are one line.
        if bands and i - bands[-1][1] <= 3:
            bands[-1][1] = i + 1
        else:
            bands.append([i, i + 1])
    centres = [float(start + end) / 2 for start, end in bands  # pixel-edge coordinates
               if 0.15 * length < (start + end) / 2 < 0.85 * length]
    if len(centres) != SIZE - 1:
        raise ValueError("expected {} inner grid lines, found {} at {}".format(
            SIZE - 1, len(centres), centres))
    pitch, origin = np.polyfit(np.arange(1, SIZE), centres, 1)
    return float(origin), float(pitch)


def lattice(image: Image.Image) -> tuple:
    mask = brown_mask(image)
    height, width = mask.shape
    x = fit_axis(mask[int(0.15 * height):int(0.82 * height)].mean(axis=0))
    y = fit_axis(mask[:, int(0.15 * width):int(0.82 * width)].mean(axis=1))
    return x, y


def sample(image, grid, position, share, dx=0.0, dy=0.0, size=PATCH) -> Image.Image:
    """The middle `share` of a cell, moved by (dx, dy) pitches."""
    (x0, px), (y0, py) = grid
    row, column = divmod(position, SIZE)
    cx = x0 + px * (column + 0.5 + dx)
    cy = y0 + py * (row + 0.5 + dy)
    box = (cx - px * share / 2, cy - py * share / 2, cx + px * share / 2, cy + py * share / 2)
    return image.resize((size, size), Image.Resampling.BILINEAR, box=box)


def unit(patch: Image.Image) -> np.ndarray:
    values = np.asarray(patch, dtype=float).ravel()
    values = values - values.mean()
    return values / (np.linalg.norm(values) or 1.0)


def match(scrambled: Image.Image, solved: Image.Image) -> dict:
    grid, target = lattice(scrambled), lattice(solved)
    cells = [sample(scrambled, grid, p, SCRAMBLED_SHARE) for p in range(CELLS)]

    # NCC says nothing about a flat square, so the blank is found by its colour.
    empty = np.asarray(sample(solved, target, CELLS - 1, SCRAMBLED_SHARE), float).mean(axis=(0, 1))
    blank = int(np.argmin([np.abs(np.asarray(c, float) - empty).mean() for c in cells]))

    features = np.stack([unit(c) for c in cells])
    best = None
    for share in SOLVED_SHARES:
        scores = np.full((CELLS, CELLS - 1), -1.0)
        for dx in SHIFTS:
            for dy in SHIFTS:
                tiles = np.stack([unit(sample(solved, target, t, share, dx, dy))
                                  for t in range(CELLS - 1)])
                scores = np.maximum(scores, features @ tiles.T)
        positions = [p for p in range(CELLS) if p != blank]
        rows, columns = linear_sum_assignment(1 - scores[positions])
        total = sum(scores[positions[r], c] for r, c in zip(rows, columns))
        if best is None or total > best[0]:
            chosen = {positions[r]: int(c) for r, c in zip(rows, columns)}
            best = (total, share, chosen, scores)

    _, share, chosen, scores = best
    board = [0 if p == blank else chosen[p] + 1 for p in range(CELLS)]
    score = [None if p == blank else float(scores[p, chosen[p]]) for p in range(CELLS)]
    # How far the chosen tile beats the best other one; negative means the
    # one-tile-once rule overruled the cell's own favourite.
    margin = [None if p == blank else
              float(scores[p, chosen[p]] - np.delete(scores[p], chosen[p]).max())
              for p in range(CELLS)]
    return {"board": board, "score": score, "margin": margin, "share": share,
            "grid": grid, "target": target}


def contact_sheet(scrambled, solved, result) -> Image.Image:
    """Laid out as the board is: at each position, the scrambled cell then its match."""
    zoom, gap, label = 148, 16, 30
    width, height = 2 * zoom + 4, zoom + label
    sheet = Image.new("RGB", (SIZE * width + (SIZE + 1) * gap,
                              SIZE * height + (SIZE + 1) * gap), (255, 255, 255))
    draw = ImageDraw.Draw(sheet)
    for position, tile in enumerate(result["board"]):
        row, column = divmod(position, SIZE)
        left = gap + column * (width + gap)
        top = gap + row * (height + gap)
        if tile:
            note = "pos {}  tile {}\nncc {:.2f}  margin {:+.2f}".format(
                position, tile, result["score"][position], result["margin"][position])
        else:
            note = "pos {}  BLANK".format(position)
        draw.multiline_text((left, top), note, fill=(0, 0, 0))
        # Each is shown a full pitch wide, so nothing of the tile is hidden.
        sheet.paste(sample(scrambled, result["grid"], position, 0.9, size=zoom), (left, top + label))
        sheet.paste(sample(solved, result["target"], tile - 1 if tile else CELLS - 1, 0.95,
                           size=zoom), (left + zoom + 4, top + label))
    return sheet


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("scrambled", type=Path)
    parser.add_argument("solved", type=Path)
    parser.add_argument("--out", type=Path, default=Path(tempfile.gettempdir()))
    args = parser.parse_args()

    scrambled = Image.open(args.scrambled).convert("RGB")
    solved = Image.open(args.solved).convert("RGB")
    result = match(scrambled, solved)
    name = args.scrambled.stem.removesuffix("_scrambled")
    path = args.out / "contact_{}.png".format(name)
    contact_sheet(scrambled, solved, result).save(path)
    print(json.dumps({"board": result["board"], "sheet": str(path), "share": result["share"],
                      "lattice": [[round(v, 2) for v in axis] for axis in result["grid"]],
                      "solved_lattice": [[round(v, 2) for v in axis] for axis in result["target"]],
                      "score": [s and round(s, 3) for s in result["score"]],
                      "margin": [m if m is None else round(m, 3) for m in result["margin"]]}))


if __name__ == "__main__":
    main()
