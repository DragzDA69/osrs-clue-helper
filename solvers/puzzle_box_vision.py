"""Reading a Puzzle Box from a screenshot: where the grid is, and which tile is where.

Pure numpy on an RGB array, with no OpenCV, because the same steps run as a JS
twin in the browser (web/offline/puzzle-box-recognize.js). Every step is a box
average, an integral image, a plain loop or a numpy reduction with a fixed
order, so the twin can reproduce it. The one library call is scipy's
linear_sum_assignment; the twin has its own Hungarian method.

This module imports numpy at its top (scipy and Pillow only inside the
functions that use them), so callers MUST import it lazily, inside the code
that reads a screenshot, as the solver registry in solvers/__init__.py does.
Then server.py and the other tools still run without numpy.

Reproducing it in JS
--------------------
Every sum that can reach a threshold or a rounding boundary runs in a stated
order (_seq_sum: plain left-to-right accumulation, never numpy's pairwise sum
or Python's compensated float sum()). DEVELOPMENT.md ("Reading a Puzzle Box
screenshot") lists every constant and the orders a port must follow.

The steps
---------
1. downscale: shrink by a whole factor k = ceil(long side / 800), averaging
   k x k blocks. Everything else works on this "work" image.
2. The brown mask: the grid lines between the tiles are brown, and so is the
   frame. The interface's stone panels, black, grey and red are not.
3. find_lattice: score every square 6 x 6 grid of lines on a coarse copy, keep
   the best few far-apart ones, refine each at work resolution, and accept the
   best that is clearly a grid (every line brown, the cell middles not).
4. cell_features: each cell's art, box averaged to 12 x 12 x 3. The game draws
   a scrambled board differently from the solved one (small bordered tiles with
   wide brown gaps, against thin lines), so the art is sampled under both
   looks and the look that matches the sprites better wins.
5. The empty square: the flattest cell nearest a sprite's empty-square colour.
6. Tiles: each of the 24 other cells is matched to tiles 1-24 of each puzzle
   by an optimal assignment; the puzzle with the lowest total wins. Pairs of
   near-identical tiles ("twins") are then settled by their difference alone.
7. Confidence: weak or ambiguous matches are flagged for the player to check.
   A reading that can't be solved is reported as read, never "fixed".

The constants were tuned on the real fixtures in tests/fixtures/puzzle_box/real
and checked on the synthetic renders; DEVELOPMENT.md records the values.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import NamedTuple

import numpy as np

import ui
from solvers.puzzle_box import is_solvable

ROOT = Path(__file__).resolve().parent.parent
SPRITE = ui.PUZZLE_BOX_SPRITE
SIZE = 5
CELLS = SIZE * SIZE

# -- 1. downscale --------------------------------------------------------------
WORK_MAX_SIDE = 800

# -- 2. brown mask: 25 <= R <= 130, 0.3 R <= G <= 1.0 R, B <= 0.5 G + 12 -------
# The brief's G <= 0.8 R lost thin lines after JPEG: 4:2:0 chroma subsampling
# bleeds the neighbouring art's hue into a 2-3 px line (measured (53,49,1),
# (46,52,16), (50,45,3) on the line of a half-size render at quality 70).
BROWN_R_MIN, BROWN_R_MAX = 25, 130
BROWN_G_MIN, BROWN_G_MAX = 0.3, 1.0
BROWN_B_SLOPE, BROWN_B_OFFSET = 0.5, 12

# -- 3. lattice search -----------------------------------------------------------
# The puzzle's 5 pitches span at least this much of the image's shorter side.
PITCH_MIN_SHARE = 0.2
# The coarse copy is the work image reduced by C = floor(smallest pitch / 4),
# kept within 1..4, so the smallest pitch searched is at least 4 coarse pixels.
COARSE_MAX = 4
COARSE_PITCH_MIN = 4
# A line band's half-thickness is round(BAND_SHARE * pitch), at least
# BAND_MIN_WORK at work resolution (it may be 0, one pixel, when coarse).
BAND_SHARE = 0.02
BAND_MIN_WORK = 1
# Lines may sit this many pixels outside the searched area (a cut-off frame).
EDGE_SLACK_COARSE = 1
TOP_CANDIDATES = 5
# Refinement: +-C work pixels in steps of 0.5 for x0 and y0, and +-C in steps
# of 0.25 for the pitch; the first grid point with the highest S wins.
REFINE_POSITION_STEP = 0.5
REFINE_PITCH_STEP = 0.25
# S is flat while the bands stay inside the gaps, so the lines are then centred.
# In a window of +-FIT_WINDOW pitches round each inner line (1 to 4), take the
# column (row) profile of the brown mask across the grid, and the centroid of
# its excess over FIT_FLOOR times the window's peak; a line counts if that
# peak is at least FIT_PEAK_MIN. One x0, y0 and pitch are then fitted through
# the centroids by least squares.
FIT_WINDOW = 0.1
FIT_FLOOR = 0.5
FIT_PEAK_MIN = 0.1
# Accept a grid when S = mean(line bands) - mean(mid bands) reaches
# LATTICE_MIN and every one of the 12 line bands is at least LINE_MIN brown.
LATTICE_MIN = 0.35
LINE_MIN = 0.1
# With a crop by hand, 5 pitches span this share of the crop's side.
CROP_SPAN = (0.6, 1.05)

# -- 4. features -----------------------------------------------------------------
FEATURE_SIZE = 12
# Where a cell's art sits, as (offset from the grid line's centre, width), in
# pitches. "game": a scrambled board, 1/37 black border, 30/37 art, 5/37 brown
# gap. "sprite": the solved board and the sprite, 46 px of art on a 50 px pitch.
LOOKS: tuple[tuple[str, float, float], ...] = (
    ("game", 3.5 / 37, 30 / 37),
    ("sprite", 2 / 50, 46 / 50),
)
# The share of the art's width left out on every side before sampling.
ART_INSET = 0.03

# -- 5. the empty square -----------------------------------------------------------
BLANK_MAX = 0.35
BLANK_COLOUR_SCALE = 100
BLANK_STD_SCALE = 50

# -- 6, 7. tiles and confidence ------------------------------------------------------
COLOUR_SCALE = 100
# A feature is flat when its centred norm is below FLAT_NORM * sqrt(432).
FLAT_NORM = 1e-6
COST_MAX = 0.30
MARGIN_MIN = 0.03
PUZZLE_MARGIN = 0.10
# Twins: two tiles of one puzzle whose sprite cells cost less than TWIN_COST
# against each other, chosen so no tile is in two pairs (see _twins): castle
# 6/10, 21/24; tree 1/5, 6/10, 7/13, 8/9, 11/15, 16/20, 22/24. Castle 6/10 and
# tree 1/5, 11/15 differ only in a small mark near an edge. The cost can't tell
# such tiles apart reliably,
# so each twin pair is settled by projecting both cells onto the difference of
# the two sprite cells: z = <f - (g_t + g_u) / 2, g_t - g_u> / |g_t - g_u|^2,
# +0.5 for a perfect t and -0.5 for a perfect u. The cell with the larger z
# takes t. Both are flagged when their z differ by less than TWIN_SEPARATION.
TWIN_COST = 0.08
TWIN_SEPARATION = 0.4


class Lattice(NamedTuple):
    """A 6 x 6 grid of lines. x0, y0: centre of the first vertical and horizontal
    line, in pixel indices (a pixel's centre is a whole number). pitch: the
    distance between line centres. score: S, see find_lattice."""
    x0: float
    y0: float
    pitch: float
    score: float


def _round(value):
    """floor(v + 0.5): halves round up. Port as Math.floor(v + 0.5), not
    Math.round (they differ at 0.49999999999999994), and never Python round()."""
    return np.floor(np.asarray(value, dtype=np.float64) + 0.5).astype(np.int64)


def _round1(value: float) -> int:
    """_round for one number."""
    return int(math.floor(value + 0.5))


def _seq_sum(values, axis: int = -1):
    """Sum along `axis` strictly left to right (index 0, then 1, ...), as a
    plain JS loop does: np.add.accumulate is sequential, unlike .sum()."""
    values = np.asarray(values, dtype=np.float64)
    return np.take(np.add.accumulate(values, axis=axis), -1, axis=axis)


# -- references ------------------------------------------------------------------

_REFERENCES: dict[str, np.ndarray] = {}


def load_references() -> dict[str, np.ndarray]:
    """id -> the solved sprite as an RGB uint8 array, read once."""
    if not _REFERENCES:
        from PIL import Image
        for entry in ui.PUZZLE_BOXES:
            path = ROOT / "docs" / entry["sprite"].lstrip("/")
            with Image.open(path) as picture:
                _REFERENCES[entry["id"]] = np.asarray(picture.convert("RGB"), dtype=np.uint8)
    return dict(_REFERENCES)


# -- 1. downscale ------------------------------------------------------------------

def downscale(rgb, max_side: int = WORK_MAX_SIDE) -> tuple[np.ndarray, int]:
    """(work image as float64, k): rgb averaged over k x k blocks, k = ceil(long / max_side).

    Rows and columns left over at the right and bottom are dropped. Work pixel
    (i, j) is centred on input pixel (k i + (k - 1) / 2, k j + (k - 1) / 2).
    """
    rgb = np.asarray(rgb)
    height, width = rgb.shape[:2]
    k = max(1, math.ceil(max(height, width) / max_side))
    picture = rgb[..., :3].astype(np.float64)
    if k == 1:
        return picture, 1
    rows, columns = height // k, width // k
    blocks = picture[:rows * k, :columns * k].reshape(rows, k, columns, k, 3)
    # Whole-number sums are exact in any order; then one division by k * k.
    return blocks.sum(axis=(1, 3)) / (k * k), k


# -- 2. brown mask ---------------------------------------------------------------------

def brown_mask(rgb) -> np.ndarray:
    """1.0 where a pixel is grid-line brown, else 0.0."""
    picture = np.asarray(rgb, dtype=np.float64)
    red, green, blue = picture[..., 0], picture[..., 1], picture[..., 2]
    return ((red >= BROWN_R_MIN) & (red <= BROWN_R_MAX)
            & (green >= BROWN_G_MIN * red) & (green <= BROWN_G_MAX * red)
            & (blue <= BROWN_B_SLOPE * green + BROWN_B_OFFSET)).astype(np.float64)


# -- 3. lattice ------------------------------------------------------------------------

class _Integral:
    """Box means of a mask from its integral image (summed-area table).

    A box is clipped to the picture and averaged over what is left, so a band
    that runs off the edge counts only its part inside; a box wholly outside
    averages 0.
    """

    def __init__(self, counts: np.ndarray, per_pixel: int = 1):
        """`counts`: brown pixels per (block) pixel, whole numbers, so every
        sum below is exact; `per_pixel`: how many pixels each one stands for."""
        self.height, self.width = counts.shape
        self.per_pixel = per_pixel
        # table[y, x] = sum of counts[:y, :x]
        self.table = np.zeros((self.height + 1, self.width + 1))
        self.table[1:, 1:] = counts.cumsum(axis=0).cumsum(axis=1)

    def mean(self, top, bottom, left, right):
        """Mean over rows top..bottom and columns left..right, inclusive (int arrays)."""
        y0 = np.clip(np.asarray(top), 0, self.height)
        y1 = np.clip(np.asarray(bottom) + 1, 0, self.height)
        x0 = np.clip(np.asarray(left), 0, self.width)
        x1 = np.clip(np.asarray(right) + 1, 0, self.width)
        table = self.table
        total = table[y1, x1] - table[y0, x1] - table[y1, x0] + table[y0, x0]
        area = np.maximum(y1 - y0, 0) * np.maximum(x1 - x0, 0) * self.per_pixel
        return np.where(area > 0, total / np.maximum(area, 1), 0.0)


def _half_band(pitch, minimum: int):
    return np.maximum(minimum, _round(BAND_SHARE * np.asarray(pitch, dtype=np.float64)))


def _band_scores(integral: _Integral, x0, y0, pitch, minimum: int):
    """(S, weakest line band) for grids given as equal-shape arrays x0, y0, pitch.

    For k = 0, 0.5, 1, ... 5: a vertical band of columns round(x0 + k p) +- h
    over rows round(y0) .. round(y0 + 5 p), then a horizontal band of rows
    round(y0 + k p) +- h over columns round(x0) .. round(x0 + 5 p). Whole k are
    the 12 line bands, halves the 10 mid bands. S = mean of the line bands'
    means - mean of the mid bands' means; both sums run in that order.
    """
    x0 = np.asarray(x0, dtype=np.float64)
    y0 = np.asarray(y0, dtype=np.float64)
    pitch = np.asarray(pitch, dtype=np.float64)
    half = _half_band(pitch, minimum)
    left, right = _round(x0), _round(x0 + 5 * pitch)
    top, bottom = _round(y0), _round(y0 + 5 * pitch)
    lines, mids = [], []
    for step in range(11):
        k = step / 2
        column = _round(x0 + k * pitch)
        row = _round(y0 + k * pitch)
        vertical = integral.mean(top, bottom, column - half, column + half)
        horizontal = integral.mean(row - half, row + half, left, right)
        (lines if step % 2 == 0 else mids).extend((vertical, horizontal))
    line_mean = sum(lines) / len(lines)
    mid_mean = sum(mids) / len(mids)
    weakest = lines[0]
    for band in lines[1:]:
        weakest = np.minimum(weakest, band)
    return line_mean - mid_mean, weakest


def _block_sum(values: np.ndarray, factor: int) -> np.ndarray:
    """Sums over factor x factor blocks; leftover rows and columns are dropped."""
    if factor == 1:
        return values
    rows, columns = values.shape[0] // factor, values.shape[1] // factor
    return values[:rows * factor, :columns * factor].reshape(
        rows, factor, columns, factor).sum(axis=(1, 3))


def _coarse_candidates(mask: np.ndarray, pitch_low: float, pitch_high: float) -> list:
    """Up to TOP_CANDIDATES far-apart grids (x0, y0, pitch) in work pixels."""
    factor = int(min(COARSE_MAX, max(1, math.floor(pitch_low / COARSE_PITCH_MIN))))
    coarse = _block_sum(mask, factor)
    height, width = coarse.shape
    slack = EDGE_SLACK_COARSE
    first = max(1, math.ceil(pitch_low / factor))
    # The grid may overhang each side by `slack`, as the search below allows.
    last = min(math.floor(pitch_high / factor),
               math.floor((min(height, width) - 1 + 2 * slack) / 5))
    if last < first:
        return []
    integral = _Integral(coarse, factor * factor)
    found_s, found_x, found_y, found_p = [], [], [], []
    for pitch in range(first, last + 1):
        xs = np.arange(-slack, width - 1 + slack - 5 * pitch + 1)
        ys = np.arange(-slack, height - 1 + slack - 5 * pitch + 1)
        if xs.size == 0 or ys.size == 0:
            continue
        grid_y, grid_x = np.meshgrid(ys, xs, indexing="ij")
        score, _ = _band_scores(integral, grid_x, grid_y, np.full(grid_x.shape, pitch), 0)
        keep = score > 0
        found_s.append(score[keep])
        found_x.append(grid_x[keep])
        found_y.append(grid_y[keep])
        found_p.append(np.full(int(keep.sum()), pitch))
    if not found_s:
        return []
    score = np.concatenate(found_s)
    xs, ys, pitches = (np.concatenate(found_x), np.concatenate(found_y),
                       np.concatenate(found_p))
    centre_x, centre_y = xs + 2.5 * pitches, ys + 2.5 * pitches
    alive = np.ones(score.size, dtype=bool)
    picked = []
    while len(picked) < TOP_CANDIDATES and alive.any():
        index = int(np.argmax(np.where(alive, score, -np.inf)))
        picked.append(index)
        reach = np.maximum(pitches, pitches[index])
        alive &= (centre_x - centre_x[index]) ** 2 + (centre_y - centre_y[index]) ** 2 > reach ** 2
    offset = (factor - 1) / 2
    return [(factor * float(xs[i]) + offset, factor * float(ys[i]) + offset,
             factor * float(pitches[i]), factor) for i in picked]


def _refine(integral: _Integral, x0: float, y0: float, pitch: float, factor: int):
    """(Lattice, weakest line band) around one coarse grid, at work resolution.

    The lattice's lines are the fitted ones (_fit_lines); its score is S at
    the best grid point, and the weakest band is that point's.
    """
    positions = np.arange(4 * factor + 1) * REFINE_POSITION_STEP - factor
    steps = np.arange(8 * factor + 1) * REFINE_PITCH_STEP - factor
    grid_p, grid_y, grid_x = np.meshgrid(pitch + steps, y0 + positions, x0 + positions,
                                         indexing="ij")
    grid_p, grid_y, grid_x = grid_p.ravel(), grid_y.ravel(), grid_x.ravel()
    usable = grid_p >= 2
    grid_p, grid_y, grid_x = grid_p[usable], grid_y[usable], grid_x[usable]
    score, weakest = _band_scores(integral, grid_x, grid_y, grid_p, BAND_MIN_WORK)
    best = int(np.argmax(score))
    x, y, p = _fit_lines(integral, float(grid_x[best]), float(grid_y[best]),
                         float(grid_p[best]))
    # The score and the weakest line are the best grid point's: at the fitted
    # lines a band may just miss an outer line cut to 1 px by the picture edge.
    return Lattice(x, y, p, float(score[best])), float(weakest[best])


def _line_centres(integral: _Integral, x0: float, y0: float, pitch: float, vertical: bool):
    """[(k, centre)] for the inner lines k = 1..4 whose window has a strong line."""
    reach = FIT_WINDOW * pitch
    found = []
    for k in range(1, SIZE):
        centre = (x0 if vertical else y0) + k * pitch
        spots = np.arange(_round1(centre - reach), _round1(centre + reach) + 1)
        if vertical:
            top, bottom = _round1(y0), _round1(y0 + 5 * pitch)
            profile = integral.mean(np.full(spots.shape, top), np.full(spots.shape, bottom),
                                    spots, spots)
        else:
            left, right = _round1(x0), _round1(x0 + 5 * pitch)
            profile = integral.mean(spots, spots, np.full(spots.shape, left),
                                    np.full(spots.shape, right))
        peak = float(profile.max())
        if peak < FIT_PEAK_MIN:
            continue
        weight = np.maximum(profile - FIT_FLOOR * peak, 0.0)
        moment = total = 0.0
        for w, spot in zip(weight.tolist(), spots.tolist()):  # left to right
            moment += w * spot
            total += w
        found.append((k, moment / total))
    return found


def _fit_lines(integral: _Integral, x0: float, y0: float, pitch: float):
    """x0, y0, pitch through the centres of the inner lines, by least squares.

    Lines on both axes share the pitch. An axis with no line found keeps its
    origin; with too few lines to fix a pitch, nothing changes.
    """
    columns = _line_centres(integral, x0, y0, pitch, True)
    rows = _line_centres(integral, x0, y0, pitch, False)
    spread = 0.0
    covariance = 0.0
    means = []
    for lines in (columns, rows):
        if not lines:
            means.append(None)
            continue
        k_total = c_total = 0.0
        for k, c in lines:  # k ascending; Python's sum() of floats is compensated
            k_total += k
            c_total += c
        k_mean, c_mean = k_total / len(lines), c_total / len(lines)
        means.append((k_mean, c_mean))
        for k, c in lines:
            spread += (k - k_mean) ** 2
            covariance += (k - k_mean) * (c - c_mean)
    if spread == 0:
        return x0, y0, pitch
    fitted = covariance / spread
    origins = [start if mean is None else mean[1] - fitted * mean[0]
               for start, mean in zip((x0, y0), means)]
    return origins[0], origins[1], fitted


def find_lattice(rgb, crop=None) -> Lattice | None:
    """The puzzle's grid in `rgb` (any size; no downscaling here), or None.

    `crop` is (x, y, size) in rgb's pixels: search only there, for a grid whose
    5 pitches span CROP_SPAN of `size`.
    """
    picture = np.asarray(rgb)
    left = top = 0
    if crop is not None:
        x, y, size = (float(v) for v in crop)
        left, top = max(0, math.floor(x)), max(0, math.floor(y))
        right = min(picture.shape[1], math.ceil(x + size))
        bottom = min(picture.shape[0], math.ceil(y + size))
        if right - left < 10 or bottom - top < 10:
            return None
        picture = picture[top:bottom, left:right]
        pitch_low, pitch_high = CROP_SPAN[0] * size / 5, CROP_SPAN[1] * size / 5
    else:
        shorter = min(picture.shape[0], picture.shape[1])
        pitch_low, pitch_high = PITCH_MIN_SHARE * shorter / 5, (shorter + 2 * COARSE_MAX) / 5
    mask = brown_mask(picture)
    candidates = _coarse_candidates(mask, pitch_low, pitch_high)
    if not candidates:
        return None
    integral = _Integral(mask)
    chosen = None
    for x0, y0, pitch, factor in candidates:
        found, weakest = _refine(integral, x0, y0, pitch, factor)
        if found.score < LATTICE_MIN or weakest < LINE_MIN:
            continue
        if chosen is None or found.score > chosen.score:
            chosen = found
    if chosen is None:
        return None
    return Lattice(chosen.x0 + left, chosen.y0 + top, chosen.pitch, chosen.score)


# -- 4. features -------------------------------------------------------------------------

def _area_weights(low: float, high: float, count: int, length: int):
    """(pixel indices, count x n weights): the exact area average of `count`
    equal bins over [low, high], where pixel i covers [i - 0.5, i + 0.5].
    Indices beyond the picture are clamped to its edge."""
    first, last = _round1(low), _round1(high)
    pixels = np.arange(first, last + 1)
    weights = np.zeros((count, pixels.size))
    width = (high - low) / count
    for j in range(count):
        start = low + (high - low) * j / count
        end = low + (high - low) * (j + 1) / count
        overlap = np.minimum(end, pixels + 0.5) - np.maximum(start, pixels - 0.5)
        weights[j] = np.maximum(overlap, 0.0) / width
    return np.clip(pixels, 0, length - 1), weights


def cell_features(rgb, lattice: Lattice, look: str = "sprite") -> np.ndarray:
    """(25, 12, 12, 3) float64: each cell's art, box averaged, in reading order.

    `look` says where the art sits inside a cell (LOOKS), and ART_INSET of its
    width is left out on every side.
    """
    offset, width = next((o, w) for name, o, w in LOOKS if name == look)
    picture = np.asarray(rgb, dtype=np.float64)[..., :3]
    height, length = picture.shape[:2]
    pitch = lattice.pitch
    start = (offset + ART_INSET * width) * pitch
    span = (1 - 2 * ART_INSET) * width * pitch
    out = np.zeros((CELLS, FEATURE_SIZE, FEATURE_SIZE, 3))
    for row in range(SIZE):
        low_y = lattice.y0 + row * pitch + start
        rows, weights_y = _area_weights(low_y, low_y + span, FEATURE_SIZE, height)
        for column in range(SIZE):
            low_x = lattice.x0 + column * pitch + start
            columns, weights_x = _area_weights(low_x, low_x + span, FEATURE_SIZE, length)
            block = picture[rows][:, columns]
            # Over y first (each x apart), then over x, each left to right:
            # tall[j, x, ch] = sum_y Wy[j, y] * block[y, x, ch]
            # out[j, l, ch]  = sum_x tall[j, x, ch] * Wx[l, x]
            tall = _seq_sum(weights_y[:, :, None, None] * block[None, :, :, :], axis=1)
            out[row * SIZE + column] = _seq_sum(
                tall[:, None, :, :] * weights_x[None, :, :, None], axis=2)
    return out


def _sprite_lattice() -> Lattice:
    return Lattice(float(SPRITE["latticeX"]), float(SPRITE["latticeY"]),
                   float(SPRITE["pitch"]), 1.0)


# -- 5-7. reading -------------------------------------------------------------------------

def _centred(features: np.ndarray):
    """(each feature flattened to 432 values minus its own mean, its norm).

    The flattening is (bin row, bin column, channel), channel fastest.
    """
    flat = features.reshape(features.shape[0], -1)
    centred = flat - (_seq_sum(flat, axis=1) / flat.shape[1])[:, None]
    return centred, np.sqrt(_seq_sum(centred * centred, axis=1))


def _ncc(cells: np.ndarray, tiles: np.ndarray) -> np.ndarray:
    """Normalised cross-correlation of every cell against every tile, each
    flattened to 432 values with its own mean removed.

    A feature whose centred norm is below FLAT_NORM * sqrt(432) is flat (no
    pattern to correlate): its NCC with anything is 0, so its cost is
    0.5 + 0.5 min(1, colour distance / 100). The relative cut keeps a nearly
    flat cell from getting a noise-driven NCC that a port could not reproduce.
    """
    a, norm_a = _centred(cells)
    b, norm_b = _centred(tiles)
    limit = FLAT_NORM * math.sqrt(a.shape[1])
    dots = _seq_sum(a[:, None, :] * b[None, :, :], axis=2)
    flat = (norm_a < limit)[:, None] | (norm_b < limit)[None, :]
    norms = norm_a[:, None] * norm_b[None, :]
    return np.where(flat, 0.0, dots / np.where(flat, 1.0, norms))


def _colour_means(features: np.ndarray) -> np.ndarray:
    """(n, 3): each feature's mean colour over its 144 bins, summed in order."""
    flat = features.reshape(features.shape[0], -1, 3)
    return _seq_sum(flat, axis=1) / flat.shape[1]


def _distance(first: np.ndarray, second: np.ndarray) -> np.ndarray:
    """|first_i - second_j| for (n, 3) and (m, 3) colours: ((dR^2 + dG^2) + dB^2)."""
    d = first[:, None, :] - second[None, :, :]
    return np.sqrt(d[:, :, 0] * d[:, :, 0] + d[:, :, 1] * d[:, :, 1] + d[:, :, 2] * d[:, :, 2])


def _costs(cells: np.ndarray, tiles: np.ndarray) -> np.ndarray:
    """cost(i, t) = 0.5 (1 - NCC) + 0.5 min(1, |mean_i - mean_t| / 100)."""
    distance = _distance(_colour_means(cells), _colour_means(tiles))
    return 0.5 * (1 - _ncc(cells, tiles)) + 0.5 * np.minimum(1.0, distance / COLOUR_SCALE)


def _blank_scores(cells: np.ndarray, blank_colours: np.ndarray) -> np.ndarray:
    """b_i = |mean_i - nearest sprite empty-square mean| / 100 + mean channel std / 50.

    std is the population std over the 144 bins, in two passes (mean, then the
    mean of squared deviations), and the channels' stds are averaged as
    ((R + G) + B) / 3.
    """
    flat = cells.reshape(cells.shape[0], -1, 3)
    means = _colour_means(cells)
    deviations = flat - means[:, None, :]
    std = np.sqrt(_seq_sum(deviations * deviations, axis=1) / flat.shape[1])
    spread = (std[:, 0] + std[:, 1] + std[:, 2]) / 3
    distance = _distance(means, blank_colours)
    nearest = distance[:, 0]
    for column in range(1, distance.shape[1]):
        nearest = np.minimum(nearest, distance[:, column])
    return nearest / BLANK_COLOUR_SCALE + spread / BLANK_STD_SCALE


_FEATURE_CACHE: list = []  # [(references dict, its features)], the last one only


def _reference_features(references: dict) -> dict[str, np.ndarray]:
    """id -> the sprite's 25 cell features (look "sprite"), kept for the last
    references dict seen."""
    if _FEATURE_CACHE and _FEATURE_CACHE[0][0] is references:
        return _FEATURE_CACHE[0][1]
    grid = _sprite_lattice()
    features = {pid: cell_features(references[pid], grid, "sprite") for pid in _puzzle_ids()}
    _FEATURE_CACHE[:] = [(references, features)]
    return features


def _puzzle_ids() -> list[str]:
    return [entry["id"] for entry in ui.PUZZLE_BOXES]


def _title(pid: str) -> str:
    return next(entry["title"] for entry in ui.PUZZLE_BOXES if entry["id"] == pid)


def _read_look(cells: np.ndarray, tiles: dict, blank_colours: np.ndarray):
    """One look's reading: None if no cell is empty enough, else a dict."""
    from scipy.optimize import linear_sum_assignment

    blank_scores = _blank_scores(cells, blank_colours)
    blank = int(np.argmin(blank_scores))
    if blank_scores[blank] > BLANK_MAX:
        return None
    others = [i for i in range(CELLS) if i != blank]
    per_puzzle = {}
    for pid in _puzzle_ids():
        cost = _costs(cells[others], tiles[pid][:CELLS - 1])
        rows, columns = linear_sum_assignment(cost)
        total = 0.0
        for row in range(CELLS - 1):  # rows in order
            total += float(cost[row, columns[row]])
        per_puzzle[pid] = (total, cost, columns)
    return {"blank": blank, "blank_scores": blank_scores, "others": others,
            "per_puzzle": per_puzzle, "cells": cells}


def _twins(tiles: np.ndarray) -> list[tuple[int, int]]:
    """(t, u) tile numbers, t < u, of one puzzle's near-identical pairs, sorted
    t ascending then u ascending.

    Pairs under TWIN_COST can overlap (tree: 7/8, 7/9, 8/9), and settling a
    pair is only sound when no tile is in two of them. So pairs are taken
    greedily, cheapest first (ties: smaller t, then smaller u), skipping any
    whose tile is already taken. A near pair left out stays an ordinary rival.
    """
    cost = _costs(tiles[:CELLS - 1], tiles[:CELLS - 1])
    near = sorted((float(cost[t, u]), t + 1, u + 1) for t in range(CELLS - 1)
                  for u in range(t + 1, CELLS - 1) if cost[t, u] < TWIN_COST)
    taken: set[int] = set()
    pairs = []
    for _, t, u in near:
        if t not in taken and u not in taken:
            taken.update((t, u))
            pairs.append((t, u))
    pairs.sort()
    seen = [tile for pair in pairs for tile in pair]
    if len(seen) != len(set(seen)):
        raise AssertionError("twin pairs share a tile: {}".format(pairs))
    return pairs


def _twin_side(cell: np.ndarray, first: np.ndarray, second: np.ndarray) -> float:
    """z: +0.5 where `cell` is exactly `first`, -0.5 where it is exactly `second`."""
    difference = (first - second).ravel()
    centred = (cell - (first + second) / 2).ravel()
    return float(_seq_sum(centred * difference) / _seq_sum(difference * difference))


def recognize_pixels(rgb, references: dict, crop=None) -> dict:
    """Read the puzzle in an RGB screenshot (H x W x 3, any numeric type).

    `crop` is [x, y, size] in rgb's pixels, from a crop by hand. The result's
    `crop` is [x, y, size] ints in rgb's pixels: the square from the centre of
    the grid's first line (line 0, left and top) to the centre of its last
    (line 5, right and bottom), rounded.
    """
    work, k = downscale(rgb)
    work_crop = None
    if crop is not None:
        x, y, size = (float(v) for v in crop)
        work_crop = (x / k, y / k, size / k)
    grid = find_lattice(work, work_crop)
    if grid is None:
        raise ValueError(ui.VALUES["pb_err_no_puzzle"])

    tiles = _reference_features(references)
    # Each sprite's empty square, its mean colour summed in order.
    blank_colours = np.array([_colour_means(tiles[pid][CELLS - 1:])[0]
                              for pid in _puzzle_ids()])
    readings = {}
    for look, _, _ in LOOKS:
        reading = _read_look(cell_features(work, grid, look), tiles, blank_colours)
        if reading is not None:
            readings[look] = reading
    if not readings:
        raise ValueError(ui.VALUES["pb_err_no_blank"])

    totals = []
    for pid in _puzzle_ids():
        best = min(readings[look]["per_puzzle"][pid][0] for look in readings)
        totals.append((best, pid))
    ranked = sorted(totals, key=lambda entry: entry[0])  # stable: ties keep ui order
    best_total, puzzle = ranked[0]
    look = next(name for name, _, _ in LOOKS
                if name in readings and readings[name]["per_puzzle"][puzzle][0] == best_total)
    reading = readings[look]
    total, cost, columns = reading["per_puzzle"][puzzle]

    warnings: list[str] = []
    uncertain: set[int] = set()
    board = [0] * CELLS
    blank = reading["blank"]
    blank_scores = reading["blank_scores"]
    for row, position in enumerate(reading["others"]):
        board[position] = int(columns[row]) + 1

    references_here = tiles[puzzle]
    twins = _twins(references_here)
    partner: dict[int, set[int]] = {}
    for t, u in twins:
        partner.setdefault(t, set()).add(u)
        partner.setdefault(u, set()).add(t)
        i, j = board.index(t), board.index(u)
        first, second = references_here[t - 1], references_here[u - 1]
        z_i = _twin_side(reading["cells"][i], first, second)
        z_j = _twin_side(reading["cells"][j], first, second)
        if z_j > z_i:
            board[i], board[j] = u, t
        if abs(z_i - z_j) < TWIN_SEPARATION:
            uncertain.update((i, j))

    confidence = [0.0] * CELLS
    confidence[blank] = float(1 - blank_scores[blank])
    for row, position in enumerate(reading["others"]):
        tile = board[position]
        assigned = float(cost[row, tile - 1])
        confidence[position] = 1 - assigned
        # A twin is no rival here: the twin test above has settled it.
        rivals = [float(cost[row, u - 1]) for u in range(1, CELLS)
                  if u != tile and u not in partner.get(tile, ())]
        margin = min(rivals) - assigned
        if assigned > COST_MAX or margin < MARGIN_MIN:
            uncertain.add(position)

    lookalikes = [i for i in range(CELLS) if i != blank and blank_scores[i] <= BLANK_MAX]
    if lookalikes:
        warnings.append(ui.VALUES["pb_warn_two_blanks"])
        uncertain.update([blank, *lookalikes])

    if len(ranked) > 1 and ranked[1][0] - best_total < PUZZLE_MARGIN * best_total:
        warnings.append(ui.VALUES["pb_warn_puzzle_close"].format(
            other=_title(ranked[1][1]), best=_title(puzzle)))

    solvable = is_solvable(tuple(board))
    if not solvable:
        warnings.append(ui.VALUES["pb_warn_unsolvable"])

    x_in = k * grid.x0 + (k - 1) / 2
    y_in = k * grid.y0 + (k - 1) / 2
    return {
        "puzzle": puzzle,
        "board": board,
        "blank": int(blank),
        "confidence": [float(value) for value in confidence],
        "uncertain": sorted(uncertain),
        "puzzleScores": [{"puzzle": pid, "cost": float(value)} for value, pid in ranked],
        "solvable": bool(solvable),
        "warnings": warnings,
        "crop": [_round1(x_in), _round1(y_in), _round1(5 * k * grid.pitch)],
        "look": look,
    }


__all__ = ["Lattice", "load_references", "downscale", "brown_mask", "find_lattice",
           "cell_features", "recognize_pixels"]
