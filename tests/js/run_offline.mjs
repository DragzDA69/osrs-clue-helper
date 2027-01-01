// Runs one offline solver (clues/<clue>/solvers/*.js) under node, for the parity tests.
//
//   node run_offline.mjs <offline-file> <tool>          request JSON in, answer JSON out
//   node run_offline.mjs <offline-file> --pixels        {img, refs, crop} in: the reading
//   node run_offline.mjs <offline-file> --hungarian     {matrices} in: {assignments} out
//   node run_offline.mjs <offline-file> --request       {request, img?, refs} in: what
//        LOCAL_SOLVERS["puzzle-box-recognize"] answers, with `img` standing in for
//        the browser's decoding of the upload and `refs` for the sprites (with
//        `realReferences: true`, the reader loads the sprites itself, and with
//        `realDecode: true` it decodes the upload itself, through stand-ins)
//   node run_offline.mjs <offline-file> --decode        {data} in (base64 file bytes):
//        PuzzleBoxVision.decodeImage's answer, run against whatever stand-ins for
//        createImageBitmap and the canvases the appended script set up, and what
//        those recorded in globalThis.__calls and globalThis.__canvases
//
// The file must already have its {{...}} placeholders filled in. For the Puzzle
// Box reading it must have puzzle-box-model.js appended, as the page loads it.
// Pictures come as {width, height, data}, with data the raw RGB bytes in base64,
// and go to the reader as RGBA, the shape a canvas hands over.

import { readFileSync } from "node:fs";
import vm from "node:vm";

const [file, tool] = process.argv.slice(2);

// The offline files are plain browser scripts that hang themselves off `window`.
globalThis.window = globalThis;
vm.runInThisContext(readFileSync(file, "utf8"), { filename: file });

const payload = JSON.parse(readFileSync(0, "utf8"));

function rgba({ width, height, data }) {
  const rgb = Buffer.from(data, "base64");
  if (rgb.length !== width * height * 3) throw new Error("the pixels are not width x height x 3");
  const out = new Uint8ClampedArray(width * height * 4);
  for (let i = 0; i < width * height; i++) {
    out[4 * i] = rgb[3 * i];
    out[4 * i + 1] = rgb[3 * i + 1];
    out[4 * i + 2] = rgb[3 * i + 2];
    out[4 * i + 3] = 255;
  }
  return { width, height, data: out };
}

function references(refs) {
  return Object.fromEntries(Object.entries(refs).map(([id, picture]) => [id, rgba(picture)]));
}

let answer;
if (tool === "--pixels") {
  try {
    answer = window.PuzzleBoxVision.recognizePixels(
      rgba(payload.img), references(payload.refs), payload.crop ?? null);
  } catch (exc) {
    answer = { ok: false, error: exc.message };
  }
} else if (tool === "--hungarian") {
  answer = { assignments: payload.matrices.map((cost) => window.PuzzleBoxVision.hungarian(cost)) };
} else if (tool === "--request") {
  const vision = window.PuzzleBoxVision;
  const refs = payload.refs ? references(payload.refs) : {};
  if (!payload.realDecode) {
    vision.decodeImage = async () => {
      if (!payload.img) throw new Error("this request was not meant to reach decoding");
      return rgba(payload.img);
    };
  }
  if (!payload.realReferences) vision.loadReferences = async () => refs;
  answer = await window.LOCAL_SOLVERS["puzzle-box-recognize"](payload.request);
} else if (tool === "--decode") {
  try {
    const picture = await window.PuzzleBoxVision.decodeImage(Buffer.from(payload.data, "base64"));
    answer = { width: picture.width, height: picture.height, bytes: picture.data.length };
  } catch (exc) {
    answer = { error: exc.message, type: exc.constructor.name };
  }
  answer.calls = globalThis.__calls ?? [];
  answer.canvases = (globalThis.__canvases ?? []).map((c) => [c.kind, c.width, c.height]);
} else {
  answer = await window.LOCAL_SOLVERS[tool](payload);
}
process.stdout.write(JSON.stringify(answer));
