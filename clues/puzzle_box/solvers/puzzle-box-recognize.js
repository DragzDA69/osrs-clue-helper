"use strict";

/* Reading a Puzzle Box screenshot, for the build that has no Python behind it.
 *
 * Like puzzle-box.js, this is inlined only into the standalone index.html, so it
 * is what a phone runs. Locally, puzzle_box_recognize.py answers instead. It
 * ports that file (the upload checks) and puzzle_box_vision.py (the reading),
 * both in clues/puzzle_box/solvers/, which explain how and why it works. It
 * keeps the same constants and steps, and runs every sum in the same
 * order, so the same pixels give the same reading on both sides, down to the
 * last bit of each float. DEVELOPMENT.md ("Porting it to JS") lists those
 * orders, and tests/test_puzzle_box_recognize_parity.py checks them. A change
 * to one is a change to both.
 *
 * A picture here is {width, height, data}: data is RGBA bytes, as a canvas
 * hands them over, or RGB float64 once read into a "work" picture.
 *
 * The puzzles, their titles and their sprites are read from
 * window.PuzzleBoxModel when a screenshot is read, not when this file loads:
 * the tool scripts come after this one. No sprite route is named here, because
 * the build inlines the picture behind every route once for each place it is
 * named.
 */

(function () {
  // Every message comes from ui.py.
  const TEXT = {
    noPuzzle: "{{pb_err_no_puzzle}}",
    noBlank: "{{pb_err_no_blank}}",
    badUpload: "{{pb_err_bad_upload}}",
    format: "{{pb_err_format}}",
    damaged: "{{pb_err_damaged}}",
    tooLarge: "{{pb_err_too_large}}",
    badCrop: "{{pb_err_bad_crop}}",
    cropNoPuzzle: "{{pb_err_crop_no_puzzle}}",
    cropNoBlank: "{{pb_err_crop_no_blank}}",
    references: "{{pb_err_references}}",
    reading: "{{pb_err_reading}}",
    warnUnsolvable: "{{pb_warn_unsolvable}}",
    warnTwoBlanks: "{{pb_warn_two_blanks}}",
    warnPuzzleClose: "{{pb_warn_puzzle_close}}",
  };

  // After a crop by hand, a message that says to crop by hand is swapped for
  // one about the crop (puzzle_box_recognize.CROP_MESSAGES).
  const CROP_MESSAGES = [
    [TEXT.noPuzzle, TEXT.cropNoPuzzle],
    [TEXT.noBlank, TEXT.cropNoBlank],
  ];

  // -- the constants of puzzle_box_vision.py and puzzle_box_recognize.py ------
  const SIZE = 5;
  const CELLS = SIZE * SIZE;
  const WORK_MAX_SIDE = 800;
  const BROWN_R_MIN = 25, BROWN_R_MAX = 130;
  const BROWN_G_MIN = 0.3, BROWN_G_MAX = 1.0;
  const BROWN_B_SLOPE = 0.5, BROWN_B_OFFSET = 12;
  const PITCH_MIN_SHARE = 0.2;
  const COARSE_MAX = 4;
  const COARSE_PITCH_MIN = 4;
  const BAND_SHARE = 0.02;
  const BAND_MIN_WORK = 1;
  const EDGE_SLACK_COARSE = 1;
  const TOP_CANDIDATES = 5;
  const REFINE_POSITION_STEP = 0.5;
  const REFINE_PITCH_STEP = 0.25;
  const FIT_WINDOW = 0.1;
  const FIT_FLOOR = 0.5;
  const FIT_PEAK_MIN = 0.1;
  const LATTICE_MIN = 0.35;
  const LINE_MIN = 0.1;
  const CROP_SPAN = [0.6, 1.05];
  const FEATURE_SIZE = 12;
  const LOOKS = [
    ["game", 3.5 / 37, 30 / 37],
    ["sprite", 2 / 50, 46 / 50],
  ];
  const ART_INSET = 0.03;
  const BLANK_MAX = 0.35;
  const BLANK_COLOUR_SCALE = 100;
  const BLANK_STD_SCALE = 50;
  const COLOUR_SCALE = 100;
  const FLAT_NORM = 1e-6;
  const COST_MAX = 0.30;
  const MARGIN_MIN = 0.03;
  const PUZZLE_MARGIN = 0.10;
  const TWIN_COST = 0.08;
  const TWIN_SEPARATION = 0.4;
  const MAX_PIXELS = 4000000;

  const BINS = FEATURE_SIZE * FEATURE_SIZE; // 144 per channel
  const FEATURE = BINS * 3; // 432 values, (bin row, bin column, channel)

  // floor(v + 0.5): halves round up. Not Math.round, which differs at
  // 0.49999999999999994.
  const R = (value) => Math.floor(value + 0.5);
  const clip = (value, low, high) => Math.min(Math.max(value, low), high);

  // -- 1. downscale --------------------------------------------------------------

  // An RGBA picture as an RGB float64 one.
  function rgbOf(img) {
    const { width, height, data } = img;
    const out = new Float64Array(width * height * 3);
    for (let i = 0; i < width * height; i++) {
      out[3 * i] = data[4 * i];
      out[3 * i + 1] = data[4 * i + 1];
      out[3 * i + 2] = data[4 * i + 2];
    }
    return { width, height, data: out };
  }

  // {work, k}: k x k blocks summed, then divided once by k * k.
  function downscale(img) {
    const { width, height, data } = img;
    const k = Math.max(1, Math.ceil(Math.max(height, width) / WORK_MAX_SIDE));
    if (k === 1) return { work: rgbOf(img), k };
    const rows = Math.floor(height / k);
    const columns = Math.floor(width / k);
    const out = new Float64Array(rows * columns * 3);
    for (let i = 0; i < rows; i++) {
      for (let j = 0; j < columns; j++) {
        let red = 0, green = 0, blue = 0;
        for (let y = i * k; y < i * k + k; y++) {
          for (let x = j * k; x < j * k + k; x++) {
            const at = 4 * (y * width + x);
            red += data[at];
            green += data[at + 1];
            blue += data[at + 2];
          }
        }
        const to = 3 * (i * columns + j);
        out[to] = red / (k * k);
        out[to + 1] = green / (k * k);
        out[to + 2] = blue / (k * k);
      }
    }
    return { work: { width: columns, height: rows, data: out }, k };
  }

  // -- 2. brown mask -----------------------------------------------------------------

  function brownMask(picture) {
    const { width, height, data } = picture;
    const mask = new Float64Array(width * height);
    for (let i = 0; i < width * height; i++) {
      const red = data[3 * i], green = data[3 * i + 1], blue = data[3 * i + 2];
      mask[i] = (red >= BROWN_R_MIN && red <= BROWN_R_MAX
        && green >= BROWN_G_MIN * red && green <= BROWN_G_MAX * red
        && blue <= BROWN_B_SLOPE * green + BROWN_B_OFFSET) ? 1 : 0;
    }
    return mask;
  }

  // -- 3. lattice --------------------------------------------------------------------

  // A summed-area table of whole-number counts, so every box sum is exact.
  function integralOf(counts, height, width, perPixel) {
    const stride = width + 1;
    const table = new Float64Array((height + 1) * stride);
    for (let y = 0; y < height; y++) {
      let row = 0;
      for (let x = 0; x < width; x++) {
        row += counts[y * width + x];
        table[(y + 1) * stride + x + 1] = table[y * stride + x + 1] + row;
      }
    }
    return { height, width, perPixel, stride, table };
  }

  // The mean over rows top..bottom and columns left..right (inclusive), clipped
  // to the picture; 0 for a box wholly outside.
  function boxMean(integral, top, bottom, left, right) {
    const { height, width, stride, table } = integral;
    const y0 = clip(top, 0, height);
    const y1 = clip(bottom + 1, 0, height);
    const x0 = clip(left, 0, width);
    const x1 = clip(right + 1, 0, width);
    const total = table[y1 * stride + x1] - table[y0 * stride + x1]
      - table[y1 * stride + x0] + table[y0 * stride + x0];
    const area = Math.max(y1 - y0, 0) * Math.max(x1 - x0, 0) * integral.perPixel;
    return area > 0 ? total / area : 0;
  }

  // S and the weakest line band of one grid, into `out`.
  function bandScores(integral, x0, y0, pitch, minimum, out) {
    const half = Math.max(minimum, R(BAND_SHARE * pitch));
    const left = R(x0), right = R(x0 + 5 * pitch);
    const top = R(y0), bottom = R(y0 + 5 * pitch);
    let lines = 0, mids = 0, weakest = Infinity;
    for (let step = 0; step < 11; step++) {
      const k = step / 2;
      const column = R(x0 + k * pitch);
      const row = R(y0 + k * pitch);
      const vertical = boxMean(integral, top, bottom, column - half, column + half);
      const horizontal = boxMean(integral, row - half, row + half, left, right);
      if (step % 2 === 0) {
        lines += vertical;
        lines += horizontal;
        weakest = Math.min(weakest, vertical, horizontal);
      } else {
        mids += vertical;
        mids += horizontal;
      }
    }
    out.score = lines / 12 - mids / 10;
    out.weakest = weakest;
  }

  function blockSum(values, height, width, factor) {
    if (factor === 1) return { counts: values, height, width };
    const rows = Math.floor(height / factor);
    const columns = Math.floor(width / factor);
    const counts = new Float64Array(rows * columns);
    for (let i = 0; i < rows; i++) {
      for (let j = 0; j < columns; j++) {
        let total = 0;
        for (let y = i * factor; y < i * factor + factor; y++) {
          for (let x = j * factor; x < j * factor + factor; x++) total += values[y * width + x];
        }
        counts[i * columns + j] = total;
      }
    }
    return { counts, height: rows, width: columns };
  }

  // Up to TOP_CANDIDATES far-apart grids [x0, y0, pitch, factor] in work pixels.
  function coarseCandidates(mask, maskHeight, maskWidth, pitchLow, pitchHigh) {
    const factor = Math.min(COARSE_MAX, Math.max(1, Math.floor(pitchLow / COARSE_PITCH_MIN)));
    const { counts, height, width } = blockSum(mask, maskHeight, maskWidth, factor);
    const slack = EDGE_SLACK_COARSE;
    const first = Math.max(1, Math.ceil(pitchLow / factor));
    const last = Math.min(Math.floor(pitchHigh / factor),
      Math.floor((Math.min(height, width) - 1 + 2 * slack) / 5));
    if (last < first) return [];
    const integral = integralOf(counts, height, width, factor * factor);
    const scores = [], xs = [], ys = [], pitches = [];
    const band = { score: 0, weakest: 0 };
    // Pitch ascending, then y0, then x0: this order breaks ties.
    for (let pitch = first; pitch <= last; pitch++) {
      for (let y = -slack; y <= height - 1 + slack - 5 * pitch; y++) {
        for (let x = -slack; x <= width - 1 + slack - 5 * pitch; x++) {
          bandScores(integral, x, y, pitch, 0, band);
          if (band.score > 0) {
            scores.push(band.score);
            xs.push(x);
            ys.push(y);
            pitches.push(pitch);
          }
        }
      }
    }
    if (!scores.length) return [];
    const count = scores.length;
    const centreX = new Float64Array(count), centreY = new Float64Array(count);
    for (let i = 0; i < count; i++) {
      centreX[i] = xs[i] + 2.5 * pitches[i];
      centreY[i] = ys[i] + 2.5 * pitches[i];
    }
    const alive = new Uint8Array(count).fill(1);
    const picked = [];
    let anyAlive = true;
    while (picked.length < TOP_CANDIDATES && anyAlive) {
      let index = -1;
      for (let i = 0; i < count; i++) {
        if (alive[i] && (index < 0 || scores[i] > scores[index])) index = i;
      }
      picked.push(index);
      anyAlive = false;
      for (let i = 0; i < count; i++) {
        if (!alive[i]) continue;
        const reach = Math.max(pitches[i], pitches[index]);
        const dx = centreX[i] - centreX[index], dy = centreY[i] - centreY[index];
        alive[i] = dx * dx + dy * dy > reach * reach ? 1 : 0;
        if (alive[i]) anyAlive = true;
      }
    }
    const offset = (factor - 1) / 2;
    return picked.map((i) => [factor * xs[i] + offset, factor * ys[i] + offset,
      factor * pitches[i], factor]);
  }

  // [k, centre] for the inner lines k = 1..4 whose window has a strong line.
  function lineCentres(integral, x0, y0, pitch, vertical) {
    const reach = FIT_WINDOW * pitch;
    const found = [];
    for (let k = 1; k < SIZE; k++) {
      const centre = (vertical ? x0 : y0) + k * pitch;
      const low = R(centre - reach), high = R(centre + reach);
      const profile = [];
      for (let spot = low; spot <= high; spot++) {
        profile.push(vertical
          ? boxMean(integral, R(y0), R(y0 + 5 * pitch), spot, spot)
          : boxMean(integral, spot, spot, R(x0), R(x0 + 5 * pitch)));
      }
      let peak = -Infinity;
      for (const value of profile) peak = Math.max(peak, value);
      if (peak < FIT_PEAK_MIN) continue;
      let moment = 0, total = 0;
      for (let i = 0; i < profile.length; i++) {
        const weight = Math.max(profile[i] - FIT_FLOOR * peak, 0);
        moment += weight * (low + i);
        total += weight;
      }
      found.push([k, moment / total]);
    }
    return found;
  }

  // x0, y0 and one shared pitch through the inner lines' centres, by least squares.
  function fitLines(integral, x0, y0, pitch) {
    const axes = [lineCentres(integral, x0, y0, pitch, true),
      lineCentres(integral, x0, y0, pitch, false)];
    let spread = 0, covariance = 0;
    const means = [];
    for (const lines of axes) {
      if (!lines.length) {
        means.push(null);
        continue;
      }
      let kTotal = 0, cTotal = 0;
      for (const [k, c] of lines) {
        kTotal += k;
        cTotal += c;
      }
      const kMean = kTotal / lines.length, cMean = cTotal / lines.length;
      means.push([kMean, cMean]);
      for (const [k, c] of lines) {
        // Python's (k - k_mean) ** 2 is pow(); it equals the product for every
        // k_mean a subset of 1..4 can have.
        spread += (k - kMean) * (k - kMean);
        covariance += (k - kMean) * (c - cMean);
      }
    }
    if (spread === 0) return [x0, y0, pitch];
    const fitted = covariance / spread;
    const origins = [x0, y0].map((start, axis) => (means[axis] === null
      ? start : means[axis][1] - fitted * means[axis][0]));
    return [origins[0], origins[1], fitted];
  }

  // [lattice, weakest band] around one coarse grid, at work resolution.
  function refine(integral, x0, y0, pitch, factor) {
    const band = { score: 0, weakest: 0 };
    let best = null;
    // Pitch outermost, then y, then x; the first highest S wins.
    for (let a = 0; a <= 8 * factor; a++) {
      const p = pitch + (a * REFINE_PITCH_STEP - factor);
      if (!(p >= 2)) continue;
      for (let b = 0; b <= 4 * factor; b++) {
        const y = y0 + (b * REFINE_POSITION_STEP - factor);
        for (let c = 0; c <= 4 * factor; c++) {
          const x = x0 + (c * REFINE_POSITION_STEP - factor);
          bandScores(integral, x, y, p, BAND_MIN_WORK, band);
          if (best === null || band.score > best.score) {
            best = { x, y, p, score: band.score, weakest: band.weakest };
          }
        }
      }
    }
    const [fx, fy, fp] = fitLines(integral, best.x, best.y, best.p);
    // The score and weakest band are the grid point's, not the fitted lines'.
    return [{ x0: fx, y0: fy, pitch: fp, score: best.score }, best.weakest];
  }

  function subPicture(picture, left, top, right, bottom) {
    const width = right - left, height = bottom - top;
    const data = new Float64Array(width * height * 3);
    for (let y = 0; y < height; y++) {
      const from = 3 * ((top + y) * picture.width + left);
      data.set(picture.data.subarray(from, from + 3 * width), 3 * y * width);
    }
    return { width, height, data };
  }

  // The puzzle's grid {x0, y0, pitch, score} in `picture`, or null. `crop` is
  // [x, y, size] in its pixels.
  function findLattice(picture, crop) {
    let left = 0, top = 0, pitchLow, pitchHigh;
    if (crop !== null) {
      const [x, y, size] = crop;
      left = Math.max(0, Math.floor(x));
      top = Math.max(0, Math.floor(y));
      const right = Math.min(picture.width, Math.ceil(x + size));
      const bottom = Math.min(picture.height, Math.ceil(y + size));
      if (right - left < 10 || bottom - top < 10) return null;
      picture = subPicture(picture, left, top, right, bottom);
      pitchLow = CROP_SPAN[0] * size / 5;
      pitchHigh = CROP_SPAN[1] * size / 5;
    } else {
      const shorter = Math.min(picture.height, picture.width);
      pitchLow = PITCH_MIN_SHARE * shorter / 5;
      pitchHigh = (shorter + 2 * COARSE_MAX) / 5;
    }
    const mask = brownMask(picture);
    const candidates = coarseCandidates(mask, picture.height, picture.width, pitchLow, pitchHigh);
    if (!candidates.length) return null;
    const integral = integralOf(mask, picture.height, picture.width, 1);
    let chosen = null;
    for (const [x0, y0, pitch, factor] of candidates) {
      const [found, weakest] = refine(integral, x0, y0, pitch, factor);
      if (found.score < LATTICE_MIN || weakest < LINE_MIN) continue;
      if (chosen === null || found.score > chosen.score) chosen = found;
    }
    if (chosen === null) return null;
    return { x0: chosen.x0 + left, y0: chosen.y0 + top, pitch: chosen.pitch, score: chosen.score };
  }

  // -- 4. features ---------------------------------------------------------------------

  // The exact area average of `count` equal bins over [low, high]; pixel i
  // covers [i - 0.5, i + 0.5], and indices beyond the picture are clamped.
  function areaWeights(low, high, count, length) {
    const first = R(low), last = R(high);
    const n = last - first + 1;
    const pixels = new Int32Array(n);
    const weights = new Float64Array(count * n);
    const width = (high - low) / count;
    for (let j = 0; j < count; j++) {
      const start = low + (high - low) * j / count;
      const end = low + (high - low) * (j + 1) / count;
      for (let i = 0; i < n; i++) {
        const pixel = first + i;
        const overlap = Math.min(end, pixel + 0.5) - Math.max(start, pixel - 0.5);
        weights[j * n + i] = Math.max(overlap, 0) / width;
      }
    }
    for (let i = 0; i < n; i++) pixels[i] = clip(first + i, 0, length - 1);
    return { pixels, weights, n };
  }

  // 25 cells x 432 values: each cell's art, box averaged, in reading order.
  function cellFeatures(picture, lattice, look) {
    const [, offset, width] = LOOKS.find(([name]) => name === look);
    const { width: length, height, data } = picture;
    const pitch = lattice.pitch;
    const start = (offset + ART_INSET * width) * pitch;
    const span = (1 - 2 * ART_INSET) * width * pitch;
    const out = new Float64Array(CELLS * FEATURE);
    for (let row = 0; row < SIZE; row++) {
      const lowY = lattice.y0 + row * pitch + start;
      const ys = areaWeights(lowY, lowY + span, FEATURE_SIZE, height);
      for (let column = 0; column < SIZE; column++) {
        const lowX = lattice.x0 + column * pitch + start;
        const xs = areaWeights(lowX, lowX + span, FEATURE_SIZE, length);
        // Over y first (each x apart), then over x, each left to right.
        const tall = new Float64Array(FEATURE_SIZE * xs.n * 3);
        for (let j = 0; j < FEATURE_SIZE; j++) {
          for (let ix = 0; ix < xs.n; ix++) {
            for (let ch = 0; ch < 3; ch++) {
              let total = 0;
              for (let iy = 0; iy < ys.n; iy++) {
                total += ys.weights[j * ys.n + iy]
                  * data[3 * (ys.pixels[iy] * length + xs.pixels[ix]) + ch];
              }
              tall[3 * (j * xs.n + ix) + ch] = total;
            }
          }
        }
        const base = (row * SIZE + column) * FEATURE;
        for (let j = 0; j < FEATURE_SIZE; j++) {
          for (let l = 0; l < FEATURE_SIZE; l++) {
            for (let ch = 0; ch < 3; ch++) {
              let total = 0;
              for (let ix = 0; ix < xs.n; ix++) {
                total += tall[3 * (j * xs.n + ix) + ch] * xs.weights[l * xs.n + ix];
              }
              out[base + 3 * (j * FEATURE_SIZE + l) + ch] = total;
            }
          }
        }
      }
    }
    return out;
  }

  // -- 5-7. reading ----------------------------------------------------------------------

  /* What the costs need of each of `count` features: its mean colour over its
   * 144 bins, its 432 values less their own mean, and their norm. */
  function describe(features, count) {
    const colour = new Float64Array(count * 3);
    const centred = new Float64Array(count * FEATURE);
    const norm = new Float64Array(count);
    for (let f = 0; f < count; f++) {
      const base = f * FEATURE;
      for (let ch = 0; ch < 3; ch++) {
        let total = 0;
        for (let bin = 0; bin < BINS; bin++) total += features[base + 3 * bin + ch];
        colour[3 * f + ch] = total / BINS;
      }
      let total = 0;
      for (let i = 0; i < FEATURE; i++) total += features[base + i];
      const mean = total / FEATURE;
      let squares = 0;
      for (let i = 0; i < FEATURE; i++) {
        const value = features[base + i] - mean;
        centred[base + i] = value;
        squares += value * value;
      }
      norm[f] = Math.sqrt(squares);
    }
    return { features, colour, centred, norm };
  }

  const FLAT_LIMIT = FLAT_NORM * Math.sqrt(FEATURE);

  // |a_i - b_j| for colours: sqrt((dR^2 + dG^2) + dB^2).
  function distance(a, i, b, j) {
    const dr = a[3 * i] - b[3 * j];
    const dg = a[3 * i + 1] - b[3 * j + 1];
    const db = a[3 * i + 2] - b[3 * j + 2];
    return Math.sqrt(dr * dr + dg * dg + db * db);
  }

  // cost(i, t) = 0.5 (1 - NCC) + 0.5 min(1, |mean_i - mean_t| / 100); a flat
  // feature's NCC is 0.
  function cost(cells, i, tiles, t) {
    let ncc = 0;
    if (!(cells.norm[i] < FLAT_LIMIT) && !(tiles.norm[t] < FLAT_LIMIT)) {
      let dot = 0;
      const a = i * FEATURE, b = t * FEATURE;
      for (let k = 0; k < FEATURE; k++) dot += cells.centred[a + k] * tiles.centred[b + k];
      ncc = dot / (cells.norm[i] * tiles.norm[t]);
    }
    return 0.5 * (1 - ncc)
      + 0.5 * Math.min(1.0, distance(cells.colour, i, tiles.colour, t) / COLOUR_SCALE);
  }

  // `rows` x `columns` costs, of cells `rows` against tiles `columns`.
  function costs(cells, rows, tiles, columns) {
    return rows.map((i) => columns.map((t) => cost(cells, i, tiles, t)));
  }

  // b_i = distance to the nearest empty-square colour / 100 + mean channel std / 50.
  function blankScores(cells, blankColours) {
    const scores = new Float64Array(CELLS);
    for (let i = 0; i < CELLS; i++) {
      const std = [0, 0, 0];
      for (let ch = 0; ch < 3; ch++) {
        let squares = 0;
        for (let bin = 0; bin < BINS; bin++) {
          const deviation = cells.features[i * FEATURE + 3 * bin + ch] - cells.colour[3 * i + ch];
          squares += deviation * deviation;
        }
        std[ch] = Math.sqrt(squares / BINS);
      }
      const spread = (std[0] + std[1] + std[2]) / 3;
      let nearest = distance(cells.colour, i, blankColours, 0);
      for (let c = 1; c < blankColours.length / 3; c++) {
        nearest = Math.min(nearest, distance(cells.colour, i, blankColours, c));
      }
      scores[i] = nearest / BLANK_COLOUR_SCALE + spread / BLANK_STD_SCALE;
    }
    return scores;
  }

  /* The optimal assignment of rows to columns (rows <= columns): column [row].
   * A port of scipy 1.18's linear_sum_assignment (rectangular_lsap.cpp: Crouse's
   * shortest augmenting path), step for step, so ties go the same way: among
   * equal path costs the first in `remaining` order wins, unless a later one is
   * an unassigned column, which then takes over. */
  function hungarian(matrix) {
    const nr = matrix.length;
    if (!nr) return [];
    const nc = matrix[0].length;
    if (nc < nr) throw new Error("hungarian: more rows than columns");
    const u = new Float64Array(nr), v = new Float64Array(nc);
    const shortest = new Float64Array(nc);
    const path = new Int32Array(nc).fill(-1);
    const col4row = new Int32Array(nr).fill(-1);
    const row4col = new Int32Array(nc).fill(-1);
    const SR = new Uint8Array(nr), SC = new Uint8Array(nc);
    const remaining = new Int32Array(nc);

    for (let current = 0; current < nr; current++) {
      // The shortest augmenting path from row `current`.
      let minVal = 0;
      let numRemaining = nc;
      // Filled in reverse, as scipy does.
      for (let it = 0; it < nc; it++) remaining[it] = nc - it - 1;
      SR.fill(0);
      SC.fill(0);
      shortest.fill(Infinity);
      let i = current;
      let sink = -1;
      while (sink === -1) {
        let index = -1;
        let lowest = Infinity;
        SR[i] = 1;
        for (let it = 0; it < numRemaining; it++) {
          const j = remaining[it];
          const r = minVal + matrix[i][j] - u[i] - v[j];
          if (r < shortest[j]) {
            path[j] = i;
            shortest[j] = r;
          }
          if (shortest[j] < lowest || (shortest[j] === lowest && row4col[j] === -1)) {
            lowest = shortest[j];
            index = it;
          }
        }
        minVal = lowest;
        if (minVal === Infinity) throw new Error("hungarian: the cost matrix is infeasible");
        const j = remaining[index];
        if (row4col[j] === -1) sink = j;
        else i = row4col[j];
        SC[j] = 1;
        remaining[index] = remaining[--numRemaining];
      }

      // Update the dual variables.
      u[current] += minVal;
      for (let r = 0; r < nr; r++) {
        if (SR[r] && r !== current) u[r] += minVal - shortest[col4row[r]];
      }
      for (let j = 0; j < nc; j++) {
        if (SC[j]) v[j] -= minVal - shortest[j];
      }

      // Augment the previous solution.
      let j = sink;
      for (;;) {
        const r = path[j];
        row4col[j] = r;
        const previous = col4row[r];
        col4row[r] = j;
        j = previous;
        if (r === current) break;
      }
    }
    return Array.from(col4row);
  }

  // -- references ------------------------------------------------------------------------

  // The puzzle list and sprite geometry, read when they are needed.
  function catalogue() {
    const model = window.PuzzleBoxModel;
    if (!model || !model.PUZZLES || !model.SPRITE) throw new Error(TEXT.references);
    return { puzzles: model.PUZZLES, sprite: model.SPRITE };
  }

  let featureCache = null; // {references, tiles} for the last references seen

  // id -> the sprite's 25 cells (look "sprite"), described, kept for the last
  // references object seen.
  function referenceFeatures(references, puzzles, sprite) {
    if (featureCache && featureCache.references === references) return featureCache.tiles;
    const grid = { x0: sprite.latticeX, y0: sprite.latticeY, pitch: sprite.pitch, score: 1 };
    const tiles = {};
    for (const { id } of puzzles) {
      const picture = references[id];
      if (!picture) throw new Error(TEXT.references);
      tiles[id] = describe(cellFeatures(rgbOf(picture), grid, "sprite"), CELLS);
    }
    featureCache = { references, tiles };
    return tiles;
  }

  // -- reading ---------------------------------------------------------------------------

  const TILE_COLUMNS = Array.from({ length: CELLS - 1 }, (_, t) => t);

  // One look's reading, or null if no cell is empty enough.
  function readLook(cells, tiles, puzzles, blankColours) {
    const scores = blankScores(cells, blankColours);
    let blank = 0;
    for (let i = 1; i < CELLS; i++) if (scores[i] < scores[blank]) blank = i;
    if (scores[blank] > BLANK_MAX) return null;
    const others = [];
    for (let i = 0; i < CELLS; i++) if (i !== blank) others.push(i);
    const perPuzzle = {};
    for (const { id } of puzzles) {
      const matrix = costs(cells, others, tiles[id], TILE_COLUMNS);
      const columns = hungarian(matrix);
      let total = 0;
      for (let row = 0; row < CELLS - 1; row++) total += matrix[row][columns[row]];
      perPuzzle[id] = { total, matrix, columns };
    }
    return { blank, scores, others, perPuzzle, cells };
  }

  // [t, u] tile numbers of one puzzle's near-identical pairs, no tile in two.
  function twins(tiles) {
    const matrix = costs(tiles, TILE_COLUMNS, tiles, TILE_COLUMNS);
    const near = [];
    for (let t = 0; t < CELLS - 1; t++) {
      for (let u = t + 1; u < CELLS - 1; u++) {
        if (matrix[t][u] < TWIN_COST) near.push([matrix[t][u], t + 1, u + 1]);
      }
    }
    near.sort((a, b) => (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : a[1] - b[1] || a[2] - b[2]));
    const taken = new Set();
    const pairs = [];
    for (const [, t, u] of near) {
      if (!taken.has(t) && !taken.has(u)) {
        taken.add(t);
        taken.add(u);
        pairs.push([t, u]);
      }
    }
    pairs.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
    return pairs;
  }

  // z: +0.5 where cell `i` is exactly tile `t`, -0.5 where it is exactly `u`.
  function twinSide(cells, i, tiles, t, u) {
    const c = i * FEATURE, a = (t - 1) * FEATURE, b = (u - 1) * FEATURE;
    let along = 0, squares = 0;
    for (let k = 0; k < FEATURE; k++) {
      const first = tiles.features[a + k], second = tiles.features[b + k];
      const difference = first - second;
      along += (cells.features[c + k] - (first + second) / 2) * difference;
      squares += difference * difference;
    }
    return along / squares;
  }

  // puzzle_box.is_solvable: an even number of inversions.
  function isSolvable(board) {
    const tiles = board.filter((tile) => tile);
    let inversions = 0;
    for (let i = 0; i < tiles.length; i++) {
      for (let j = i + 1; j < tiles.length; j++) if (tiles[i] > tiles[j]) inversions++;
    }
    return inversions % 2 === 0;
  }

  /* Read the puzzle in an RGBA picture {width, height, data}. `refs` is id ->
   * that puzzle's solved sprite, the same shape. `crop` is [x, y, size] in the
   * picture's pixels, from a crop by hand, or null. Answers as
   * puzzle_box_vision.recognize_pixels does, and throws its messages. */
  function recognizePixels(img, refs, crop) {
    const { puzzles, sprite } = catalogue();
    const { work, k } = downscale(img);
    let workCrop = null;
    if (crop !== null && crop !== undefined) {
      const [x, y, size] = crop.map(Number);
      workCrop = [x / k, y / k, size / k];
    }
    const grid = findLattice(work, workCrop);
    if (grid === null) throw new Error(TEXT.noPuzzle);

    const tiles = referenceFeatures(refs, puzzles, sprite);
    const blankColours = new Float64Array(puzzles.length * 3);
    puzzles.forEach(({ id }, p) => {
      blankColours.set(tiles[id].colour.subarray(3 * (CELLS - 1), 3 * CELLS), 3 * p);
    });
    const readings = {};
    for (const [look] of LOOKS) {
      const cells = describe(cellFeatures(work, grid, look), CELLS);
      const reading = readLook(cells, tiles, puzzles, blankColours);
      if (reading !== null) readings[look] = reading;
    }
    const looks = LOOKS.map(([name]) => name).filter((name) => readings[name]);
    if (!looks.length) throw new Error(TEXT.noBlank);

    const totals = puzzles.map(({ id }) => {
      let best = Infinity;
      for (const look of looks) best = Math.min(best, readings[look].perPuzzle[id].total);
      return [best, id];
    });
    const ranked = totals.slice().sort((a, b) => (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0));
    const [bestTotal, puzzle] = ranked[0];
    const look = looks.find((name) => readings[name].perPuzzle[puzzle].total === bestTotal);
    const reading = readings[look];
    const { matrix, columns } = reading.perPuzzle[puzzle];

    const warnings = [];
    const uncertain = new Set();
    const board = new Array(CELLS).fill(0);
    const { blank, scores } = reading;
    reading.others.forEach((position, row) => {
      board[position] = columns[row] + 1;
    });

    const here = tiles[puzzle];
    const partner = new Map();
    for (const [t, u] of twins(here)) {
      if (!partner.has(t)) partner.set(t, new Set());
      if (!partner.has(u)) partner.set(u, new Set());
      partner.get(t).add(u);
      partner.get(u).add(t);
      const i = board.indexOf(t), j = board.indexOf(u);
      const zi = twinSide(reading.cells, i, here, t, u);
      const zj = twinSide(reading.cells, j, here, t, u);
      if (zj > zi) {
        board[i] = u;
        board[j] = t;
      }
      if (Math.abs(zi - zj) < TWIN_SEPARATION) {
        uncertain.add(i);
        uncertain.add(j);
      }
    }

    const confidence = new Array(CELLS).fill(0);
    confidence[blank] = 1 - scores[blank];
    reading.others.forEach((position, row) => {
      const tile = board[position];
      const assigned = matrix[row][tile - 1];
      confidence[position] = 1 - assigned;
      // A twin is no rival here: the twin test above has settled it.
      const twinsOf = partner.get(tile);
      let rival = Infinity;
      for (let u = 1; u < CELLS; u++) {
        if (u !== tile && !(twinsOf && twinsOf.has(u))) rival = Math.min(rival, matrix[row][u - 1]);
      }
      const margin = rival - assigned;
      if (assigned > COST_MAX || margin < MARGIN_MIN) uncertain.add(position);
    });

    const lookalikes = [];
    for (let i = 0; i < CELLS; i++) if (i !== blank && scores[i] <= BLANK_MAX) lookalikes.push(i);
    if (lookalikes.length) {
      warnings.push(TEXT.warnTwoBlanks);
      uncertain.add(blank);
      for (const i of lookalikes) uncertain.add(i);
    }

    const title = (id) => puzzles.find((entry) => entry.id === id).title;
    if (ranked.length > 1 && ranked[1][0] - bestTotal < PUZZLE_MARGIN * bestTotal) {
      const names = { other: title(ranked[1][1]), best: title(puzzle) };
      warnings.push(TEXT.warnPuzzleClose.replace(/\{(other|best)\}/g, (_, key) => names[key]));
    }

    const solvable = isSolvable(board);
    if (!solvable) warnings.push(TEXT.warnUnsolvable);

    const xIn = k * grid.x0 + (k - 1) / 2;
    const yIn = k * grid.y0 + (k - 1) / 2;
    return {
      puzzle,
      board,
      blank,
      confidence,
      uncertain: Array.from(uncertain).sort((a, b) => a - b),
      puzzleScores: ranked.map(([value, id]) => ({ puzzle: id, cost: value })),
      solvable,
      warnings,
      crop: [R(xIn), R(yIn), R(5 * k * grid.pitch)],
      look,
    };
  }

  // -- the upload: puzzle_box_recognize.py ---------------------------------------------

  const PNG = [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a];
  const JPEG = [0xff, 0xd8, 0xff];
  const ascii = (text) => Array.from(text, (ch) => ch.charCodeAt(0));
  const startsWith = (bytes, signature, at = 0) => signature.every((b, i) => bytes[at + i] === b);

  // The bytes of a base64 data URL, checked as strictly as Python's
  // b64decode(validate=True): alphabet only, at most two "=", whole quads.
  function uploadBytes(value) {
    if (typeof value === "string" && value.startsWith("data:")) {
      const marker = value.indexOf(";base64,");
      if (marker >= 0) {
        const payload = value.slice(marker + ";base64,".length);
        if (/^[A-Za-z0-9+/]*={0,2}$/.test(payload) && payload.length % 4 === 0) {
          const text = atob(payload);
          const bytes = new Uint8Array(text.length);
          for (let i = 0; i < text.length; i++) bytes[i] = text.charCodeAt(i);
          return bytes;
        }
      }
    }
    throw new Error(TEXT.badUpload);
  }

  // The bytes start like a PNG, JPEG or WebP: its media type, else null.
  function mediaType(bytes) {
    if (startsWith(bytes, PNG)) return "image/png";
    if (startsWith(bytes, JPEG)) return "image/jpeg";
    if (startsWith(bytes, ascii("RIFF")) && startsWith(bytes, ascii("WEBP"), 8)) return "image/webp";
    return null;
  }

  /* {width, height} from the file's header, before anything is decoded, or null
   * if it can't be read there (decoding then decides). */
  function headerSize(bytes) {
    const at = (i) => (i < bytes.length ? bytes[i] : NaN);
    const big16 = (i) => at(i) * 256 + at(i + 1);
    const big32 = (i) => big16(i) * 65536 + big16(i + 2);
    const little16 = (i) => at(i) + at(i + 1) * 256;
    const little24 = (i) => little16(i) + at(i + 2) * 65536;
    const size = (width, height) => (Number.isFinite(width) && Number.isFinite(height)
      ? { width, height } : null);
    if (startsWith(bytes, PNG)) {
      return startsWith(bytes, ascii("IHDR"), 12) ? size(big32(16), big32(20)) : null;
    }
    if (startsWith(bytes, JPEG)) {
      let i = 2;
      while (i + 3 < bytes.length) {
        if (bytes[i] !== 0xff) return null;
        const marker = bytes[i + 1];
        if (marker === 0xff) {
          i++;
          continue;
        }
        if (marker === 0x01 || (marker >= 0xd0 && marker <= 0xd8)) {
          i += 2;
          continue;
        }
        // A start of frame: every 0xC0-0xCF but DHT, JPG and DAC.
        if (marker >= 0xc0 && marker <= 0xcf && marker !== 0xc4 && marker !== 0xc8
            && marker !== 0xcc) {
          return size(big16(i + 7), big16(i + 5));
        }
        i += 2 + big16(i + 2);
      }
      return null;
    }
    if (startsWith(bytes, ascii("VP8 "), 12)) {
      return size(little16(26) & 0x3fff, little16(28) & 0x3fff);
    }
    if (startsWith(bytes, ascii("VP8L"), 12) && at(20) === 0x2f) {
      const b = [at(21), at(22), at(23), at(24)];
      return size(1 + (((b[1] & 0x3f) << 8) | b[0]),
        1 + (((b[3] & 0x0f) << 10) | (b[2] << 2) | ((b[1] & 0xc0) >> 6)));
    }
    if (startsWith(bytes, ascii("VP8X"), 12)) {
      return size(1 + little24(24), 1 + little24(27));
    }
    return null;
  }

  // Raw pixels, as Pillow reads them: no colour conversion, nothing premultiplied.
  const BITMAP_RAW = { colorSpaceConversion: "none", premultiplyAlpha: "none" };
  const CANVAS_SETTINGS = { willReadFrequently: true, colorSpace: "srgb" };

  /* The upload as an ImageBitmap, upright. "from-image" is a recent value of
   * imageOrientation: an engine that predates it throws a TypeError for it, and
   * applied the EXIF rotation by default, so it is asked again without it. */
  async function bitmapOf(blob) {
    try {
      return await createImageBitmap(blob, { imageOrientation: "from-image", ...BITMAP_RAW });
    } catch (exc) {
      if (!(exc instanceof TypeError)) throw exc;
      return createImageBitmap(blob, BITMAP_RAW);
    }
  }

  /* {canvas, context} of width x height: an OffscreenCanvas, or a page canvas
   * where there is none, or where its 2D context is null (early versions). */
  function drawingSurface(width, height) {
    if (typeof OffscreenCanvas === "function") {
      const canvas = new OffscreenCanvas(width, height);
      const context = canvas.getContext("2d", CANVAS_SETTINGS);
      if (context) return { canvas, context };
      canvas.width = canvas.height = 0;
    }
    const canvas = document.createElement("canvas");
    canvas.width = width;
    canvas.height = height;
    return { canvas, context: canvas.getContext("2d", CANVAS_SETTINGS) };
  }

  /* The upload's pixels, upright (EXIF) and with no colour conversion: the
   * intent is Pillow's reading, which is not yet verified on devices.
   * {width, height, data RGBA}. */
  async function decodeImage(bytes) {
    const blob = new Blob([bytes], { type: mediaType(bytes) || "" });
    const bitmap = await bitmapOf(blob);
    let canvas = null;
    try {
      const { width, height } = bitmap;
      const surface = drawingSurface(width, height);
      canvas = surface.canvas;
      if (!surface.context) throw new Error("no 2D canvas context");
      surface.context.drawImage(bitmap, 0, 0);
      const { data } = surface.context.getImageData(0, 0, width, height, { colorSpace: "srgb" });
      return { width, height, data };
    } finally {
      bitmap.close();
      // Let the browser free the canvas's memory now, not when it collects it.
      if (canvas) canvas.width = canvas.height = 0;
    }
  }

  // `value` as [x, y, size] inside a width x height picture, or null if absent.
  function parseCrop(value, width, height) {
    if (value === undefined || value === null) return null;
    if (Array.isArray(value) && value.length === 3
        && value.every((v) => Number.isInteger(v) && v >= 0)) {
      const [x, y, size] = value;
      if (size > 0 && x + size <= width && y + size <= height) return value;
    }
    throw new Error(TEXT.badCrop);
  }

  let referencesLoad = null;

  // id -> each solved sprite, as decodeImage gives it, loaded once.
  function loadReferences() {
    if (referencesLoad === null) {
      referencesLoad = (async () => {
        const references = {};
        for (const { id, sprite } of catalogue().puzzles) {
          const response = await fetch(sprite);
          if (!response.ok) throw new Error(TEXT.references);
          references[id] = await api.decodeImage(new Uint8Array(await response.arrayBuffer()));
        }
        return references;
      })().catch(() => {
        referencesLoad = null; // so the next screenshot tries again
        throw new Error(TEXT.references);
      });
    }
    return referencesLoad;
  }

  async function recognize(request) {
    const bytes = uploadBytes((request || {}).image);
    if (mediaType(bytes) === null) throw new Error(TEXT.format);
    const declared = headerSize(bytes);
    if (declared !== null && declared.width * declared.height > MAX_PIXELS) {
      throw new Error(TEXT.tooLarge);
    }
    let img;
    try {
      img = await api.decodeImage(bytes);
    } catch {
      throw new Error(TEXT.damaged);
    }
    if (img.width * img.height > MAX_PIXELS) throw new Error(TEXT.tooLarge);
    const crop = parseCrop(request.crop, img.width, img.height);
    const references = await api.loadReferences();
    try {
      return { ok: true, ...api.recognizePixels(img, references, crop) };
    } catch (exc) {
      // The player has just cropped by hand, so don't send them to do that.
      if (crop !== null) {
        for (const [plain, cropped] of CROP_MESSAGES) {
          if (exc.message === plain) throw new Error(cropped);
        }
      }
      throw exc;
    }
  }

  // Called through this object, so a test can stand in for the decoder.
  const api = { recognizePixels, hungarian, loadReferences, decodeImage, MAX_PIXELS };
  window.PuzzleBoxVision = api;
  window.LOCAL_SOLVERS = window.LOCAL_SOLVERS || {};
  // The messages a player may see. Anything else is a fault, not their doing.
  const MESSAGES = new Set(Object.values(TEXT));

  window.LOCAL_SOLVERS["puzzle-box-recognize"] = async function (request) {
    try {
      return await recognize(request);
    } catch (exc) {
      const message = exc && exc.message;
      if (MESSAGES.has(message)) return { ok: false, error: message };
      console.error("Puzzle Box: reading the screenshot failed", exc);
      return { ok: false, error: TEXT.reading };
    }
  };
})();
