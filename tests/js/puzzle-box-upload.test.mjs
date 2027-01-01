// Unit tests for the upload and crop maths in web/tools/puzzle-box-model.js:
// shrinking a screenshot before it is sent, the limits checked before it is
// decoded, the crop square, and the guard against a second request.
// tests/test_js.py runs these, with the rendered model named in PB_MODEL_JS.

import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const { PB_MODEL_JS } = process.env;
const skip = PB_MODEL_JS ? false : "run through pytest (tests/test_js.py)";

let M;
if (!skip) {
  globalThis.window = globalThis;
  vm.runInThisContext(readFileSync(PB_MODEL_JS, "utf8"), { filename: PB_MODEL_JS });
  M = window.PuzzleBoxModel;
}

const MiB = 1024 * 1024;

// --- shrinking -------------------------------------------------------------

test("the upload limits are the agreed ones", { skip }, () => {
  assert.equal(M.UPLOAD.maxBytes, 15 * MiB);
  assert.equal(M.UPLOAD.maxPixels, 30000000);
  assert.equal(M.UPLOAD.maxSide, 1600);
  assert.equal(M.UPLOAD.quality, 0.92);
  assert.equal(M.UPLOAD.type, "image/jpeg");
});

test("a 1440x3200 phone screenshot shrinks to 1600 on its long side", { skip }, () => {
  const { width, height } = M.uploadSize(1440, 3200);
  assert.equal(height, 1600);
  assert.equal(width, 720);
  assert.ok(Math.max(width, height) <= 1600);
  // 1440 x 3200 is over the server's 4 million pixels; the shrunk one is not.
  assert.ok(width * height <= 4000000);
});

test("a landscape screenshot shrinks on its width", { skip }, () => {
  assert.deepEqual(M.uploadSize(3200, 1440), { width: 1600, height: 720, scale: 0.5 });
});

test("an image no bigger than 1600 is left as it is", { skip }, () => {
  for (const [w, h] of [[651, 431], [1600, 1600], [1600, 900], [1, 1], [390, 844]]) {
    assert.deepEqual(M.uploadSize(w, h), { width: w, height: h, scale: 1 });
  }
});

test("shrinking keeps the aspect ratio", { skip }, () => {
  for (const [w, h] of [[1440, 3200], [1170, 2532], [1080, 2400], [4032, 3024],
    [6000, 4000], [1601, 3], [3, 5000], [2000, 1999]]) {
    const out = M.uploadSize(w, h);
    assert.equal(Math.max(out.width, out.height), 1600, `${w}x${h}`);
    assert.ok(out.width >= 1 && out.height >= 1);
    assert.ok(Number.isInteger(out.width) && Number.isInteger(out.height));
    // Within the half pixel that rounding to whole pixels can cost.
    assert.ok(Math.abs(out.width - w * out.scale) <= 0.5, `${w}x${h} width`);
    assert.ok(Math.abs(out.height - h * out.scale) <= 0.5, `${w}x${h} height`);
  }
});

// --- refusing before decoding ------------------------------------------------

test("files over 15 MiB are refused", { skip }, () => {
  assert.equal(M.uploadProblem({ bytes: 15 * MiB }), null);
  assert.equal(M.uploadProblem({ bytes: 15 * MiB + 1 }), "bytes");
  assert.equal(M.uploadProblem({ bytes: 200 * MiB }), "bytes");
});

test("images over 30 megapixels are refused", { skip }, () => {
  assert.equal(M.uploadProblem({ bytes: MiB, width: 6000, height: 5000 }), null);
  assert.equal(M.uploadProblem({ bytes: MiB, width: 6000, height: 5001 }), "pixels");
  // A 48 MP phone photo.
  assert.equal(M.uploadProblem({ bytes: 12 * MiB, width: 8064, height: 6048 }), "pixels");
  assert.equal(M.uploadProblem({ bytes: MiB, width: 1440, height: 3200 }), null);
});

test("an image of no size is refused", { skip }, () => {
  assert.equal(M.uploadProblem({ bytes: 10, width: 0, height: 10 }), "damaged");
  assert.equal(M.uploadProblem({ bytes: 0 }), "damaged");
});

test("imageKind knows PNG, JPEG and WebP by their first bytes", { skip }, () => {
  const bytes = (...values) => Uint8Array.from(values);
  const ascii = (text) => Array.from(text, (c) => c.charCodeAt(0));
  assert.equal(M.imageKind(bytes(0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0)), "image/png");
  assert.equal(M.imageKind(bytes(0xff, 0xd8, 0xff, 0xe0)), "image/jpeg");
  assert.equal(M.imageKind(bytes(...ascii("RIFF"), 1, 2, 3, 4, ...ascii("WEBPVP8 "))), "image/webp");
  // A text file renamed to .png, a HEIC photo, a RIFF that is not WebP, nothing.
  assert.equal(M.imageKind(bytes(...ascii("hello, world"))), null);
  assert.equal(M.imageKind(bytes(0, 0, 0, 0x18, ...ascii("ftypheic"))), null);
  assert.equal(M.imageKind(bytes(...ascii("RIFF"), 1, 2, 3, 4, ...ascii("WAVE"))), null);
  assert.equal(M.imageKind(bytes()), null);
});

// --- the crop square ----------------------------------------------------------

test("initialCrop is a centred square inside the picture", { skip }, () => {
  const crop = M.initialCrop(720, 1600);
  const [x, y, size] = crop;
  assert.ok(crop.every(Number.isInteger));
  assert.ok(size > 0 && x + size <= 720 && y + size <= 1600);
  assert.ok(Math.abs(x + size / 2 - 360) <= 1);
  assert.ok(Math.abs(y + size / 2 - 800) <= 1);
});

test("fitCrop makes a reading's square a crop the reader takes", { skip }, () => {
  // As the reading sends it: tenths of a pixel, and inside.
  assert.deepEqual(M.fitCrop([100.4, 200.6, 300.5], 720, 1600), [100, 201, 301]);
  // A frame cut off at the top left runs off the picture: moved back inside.
  assert.deepEqual(M.fitCrop([-20.3, -40.7, 200.2], 720, 1600), [0, 0, 200]);
  // Off the bottom right.
  assert.deepEqual(M.fitCrop([620.5, 1500.1, 200], 720, 1600), [520, 1400, 200]);
  // Larger than the picture's short side: the whole of it.
  assert.deepEqual(M.fitCrop([-10, 300, 800.4], 720, 1600), [0, 300, 720]);
  // Smaller than the floor: the floor.
  assert.deepEqual(M.fitCrop([10, 10, 3.2], 720, 1600), [10, 10, M.CROP_MIN]);
  for (const area of [[-20.3, -40.7, 200.2], [700.9, 1599.9, 99.9], [0.05, 0.05, 1e6]]) {
    const [x, y, size] = M.fitCrop(area, 720, 1600);
    assert.ok([x, y, size].every(Number.isInteger), JSON.stringify(area));
    assert.ok(x >= 0 && y >= 0 && size > 0 && x + size <= 720 && y + size <= 1600,
      JSON.stringify(area));
  }
});

test("fitCrop without a usable square starts centred", { skip }, () => {
  const centred = M.initialCrop(720, 1600);
  for (const area of [undefined, null, [], [1, 2], [1, 2, NaN], [1, 2, Infinity],
    ["1", 2, 3], [1, 2, 3, 4], { x: 1 }]) {
    assert.deepEqual(M.fitCrop(area, 720, 1600), centred, JSON.stringify(area));
  }
});

test("moveCrop moves by whole pixels and stays inside", { skip }, () => {
  assert.deepEqual(M.moveCrop([100, 100, 200], 10.4, -20.6, 720, 1600), [110, 79, 200]);
  assert.deepEqual(M.moveCrop([100, 100, 200], -500, -500, 720, 1600), [0, 0, 200]);
  assert.deepEqual(M.moveCrop([100, 100, 200], 5000, 5000, 720, 1600), [520, 1400, 200]);
});

test("resizeCrop keeps its top left corner, a floor and the picture's edge", { skip }, () => {
  assert.deepEqual(M.resizeCrop([100, 100, 200], 50, 720, 1600), [100, 100, 250]);
  assert.deepEqual(M.resizeCrop([100, 100, 200], 5000, 720, 1600), [100, 100, 620]);
  assert.deepEqual(M.resizeCrop([100, 100, 200], -5000, 720, 1600),
    [100, 100, M.CROP_MIN]);
  // A picture smaller than the floor: the whole of its short side.
  assert.deepEqual(M.resizeCrop([0, 0, 30], -10, 30, 40), [0, 0, 30]);
});

test("a crop drawn on the screen becomes pixels of the shrunk picture", { skip }, () => {
  // A 720 x 1600 picture shown 300 px wide: 2.4 picture pixels a screen pixel.
  assert.equal(M.toPicture(30, 300, 720), 72);
  const moved = M.moveCrop([100, 100, 200], M.toPicture(30, 300, 720),
    M.toPicture(-10, 300, 720), 720, 1600);
  assert.deepEqual(moved, [172, 76, 200]);
  assert.equal(M.toPicture(0, 0, 720), 0, "a picture not yet laid out moves nothing");
});

test("cropBoxStyle places the square in percent of the picture", { skip }, () => {
  assert.deepEqual(M.cropBoxStyle([72, 160, 360], 720, 1600),
    { left: "10%", top: "10%", width: "50%", height: "22.5%" });
});

test("sawRect draws a crop that fits as it is", { skip }, () => {
  assert.deepEqual(M.sawRect([100, 200, 300], 720, 1600, 150),
    { sx: 100, sy: 200, sw: 300, sh: 300, dx: 0, dy: 0, dw: 150, dh: 150 });
});

test("sawRect clips a crop that runs off the picture without stretching it", { skip }, () => {
  // The frame was cut off at the top left: 20 px of the square are outside.
  const r = M.sawRect([-20, -40, 200], 720, 1600, 100);
  assert.deepEqual(r, { sx: 0, sy: 0, sw: 180, sh: 160, dx: 10, dy: 20, dw: 90, dh: 80 });
  // Off the bottom right.
  const s = M.sawRect([620, 1500, 200], 720, 1600, 200);
  assert.deepEqual(s, { sx: 620, sy: 1500, sw: 100, sh: 100, dx: 0, dy: 0, dw: 100, dh: 100 });
  assert.equal(M.sawRect([800, 0, 100], 720, 1600, 100), null, "nothing of it is inside");
  assert.equal(M.sawRect(null, 720, 1600, 100), null);
});

// --- one request at a time ---------------------------------------------------------

test("requests refuse a second request while one is out", { skip }, () => {
  const r = M.requests();
  assert.equal(r.busy, false);
  const first = r.begin();
  assert.notEqual(first, null);
  assert.equal(r.busy, true);
  assert.equal(r.begin(), null, "a double submit");
  assert.equal(r.isCurrent(first), true);
  r.end(first);
  assert.equal(r.busy, false);
  assert.notEqual(r.begin(), null);
});

test("requests: leaving the screen drops the answer and frees the page", { skip }, () => {
  const r = M.requests();
  const first = r.begin();
  r.invalidate();
  assert.equal(r.isCurrent(first), false, "its answer is no use now");
  assert.equal(r.busy, false, "the new screen is not held up by it");
  const second = r.begin();
  r.end(first);              // the old answer arrives late
  assert.equal(r.busy, true, "and does not free the new request's guard");
  r.end(second);
  assert.equal(r.busy, false);
});
