// Unit tests for web/tools/puzzle-box-model.js. tests/test_js.py runs these:
// it renders the model, writes a solver answer, and names both in the
// environment. Run any other way, they are skipped.

import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const { PB_MODEL_JS, PB_SOLUTION_JSON } = process.env;
const skip = PB_MODEL_JS && PB_SOLUTION_JSON
  ? false : "run through pytest (tests/test_js.py)";

let M;
let fixture;
if (!skip) {
  globalThis.window = globalThis;
  vm.runInThisContext(readFileSync(PB_MODEL_JS, "utf8"), { filename: PB_MODEL_JS });
  M = window.PuzzleBoxModel;
  fixture = JSON.parse(readFileSync(PB_SOLUTION_JSON, "utf8"));
}

const solved = () => Array.from({ length: 25 }, (_, i) => (i + 1) % 25);
const numbers = (css) => css.split(" ").map(parseFloat);

test("SOLVED is tiles 1 to 24 and then the empty space", { skip }, () => {
  assert.deepEqual([...M.SOLVED], solved());
});

test("problems passes a good board", { skip }, () => {
  assert.deepEqual(M.problems(fixture.board),
    { duplicates: [], missing: [], solvable: true, ok: true });
});

test("problems flags duplicate and missing", { skip }, () => {
  const board = solved();
  board[0] = 2;
  board[5] = 0;
  assert.deepEqual(M.problems(board),
    { duplicates: [0, 2], missing: [1, 6], solvable: false, ok: false });
});

test("problems rejects what is not a board of 25 tiles", { skip }, () => {
  for (const board of [solved().slice(1), solved().concat(1), [...solved().slice(1), 25]]) {
    assert.equal(M.problems(board).ok, false);
  }
});

test("problems flags single-swap unsolvable", { skip }, () => {
  const board = M.swap(solved(), 0, 1);
  assert.deepEqual(M.problems(board),
    { duplicates: [], missing: [], solvable: false, ok: false });
  assert.equal(board[0], 2, "the board is left as read");
});

test("swap is pure", { skip }, () => {
  const board = solved();
  const swapped = M.swap(board, 0, 24);
  assert.deepEqual(board, solved());
  assert.equal(swapped[0], 0);
  assert.equal(swapped[24], 1);
});

test("setTile is pure and sets one position", { skip }, () => {
  const board = solved();
  const changed = M.setTile(board, 3, 9);
  assert.deepEqual(board, solved());
  assert.equal(changed[3], 9);
  assert.deepEqual(changed.filter((_, i) => i !== 3), board.filter((_, i) => i !== 3));
});

test("walkthrough clamps", { skip }, () => {
  const { steps } = fixture.solution;
  const walk = M.walkthrough(steps);
  assert.equal(walk.total, steps.length);
  assert.ok(walk.total > 2);
  walk.prev();
  assert.equal(walk.index, 0);
  walk.jump(walk.total + 10);
  assert.equal(walk.index, walk.total);
  walk.next();
  assert.equal(walk.index, walk.total);
  assert.equal(walk.current(), null);
  walk.jump(-5);
  assert.equal(walk.index, 0);
});

test("walkthrough steps forward and back", { skip }, () => {
  const { steps } = fixture.solution;
  const walk = M.walkthrough(steps);
  assert.deepEqual(walk.current(), steps[0]);
  walk.next();
  walk.next();
  assert.equal(walk.index, 2);
  assert.deepEqual(walk.board(), steps[2].boardBefore);
  walk.prev();
  assert.deepEqual(walk.current(), steps[1]);
});

test("boardAt matches replay", { skip }, () => {
  const { steps } = fixture.solution;
  const walk = M.walkthrough(steps);
  steps.forEach((step, k) => assert.deepEqual(walk.boardAt(k), step.boardBefore));
  assert.deepEqual(walk.boardAt(walk.total), solved());
  assert.deepEqual(walk.boardAt(0), fixture.board);
});

test("boards handed out are copies", { skip }, () => {
  const walk = M.walkthrough(fixture.solution.steps);
  walk.board()[0] = 99;
  walk.boardAt(walk.total)[0] = 99;
  assert.deepEqual(walk.board(), fixture.board);
  assert.deepEqual(walk.boardAt(walk.total), solved());
});

test("restart returns to 0", { skip }, () => {
  const walk = M.walkthrough(fixture.solution.steps);
  walk.jump(3);
  walk.restart();
  assert.equal(walk.index, 0);
});

test("walkthrough of no steps shows the start board", { skip }, () => {
  const walk = M.walkthrough([]);
  walk.next();
  assert.equal(walk.index, 0);
  assert.equal(walk.total, 0);
  assert.equal(walk.current(), null);
  assert.deepEqual(walk.board(), solved());
  assert.deepEqual(M.walkthrough([], fixture.board).board(), fixture.board);
});

test("sameStart: the same tiles and puzzle are the same start", { skip }, () => {
  const start = fixture.board.slice();
  assert.equal(M.sameStart(start, "zulrah", fixture.board.slice(), "zulrah"), true);
  assert.equal(M.sameStart(start, "zulrah", start, "zulrah"), true);
});

test("sameStart: one tile moved is a changed start", { skip }, () => {
  const start = fixture.board.slice();
  const edited = M.swap(start, 0, 1);
  assert.equal(M.sameStart(start, "zulrah", edited, "zulrah"), false);
  assert.equal(M.sameStart(start, "zulrah", M.setTile(start, 24, 7), "zulrah"), false);
});

test("sameStart: another puzzle is a changed start", { skip }, () => {
  const start = fixture.board.slice();
  assert.equal(M.sameStart(start, "zulrah", start.slice(), "castle"), false);
});

test("sameStart: no start, or a board of another length, is a changed start", { skip }, () => {
  const start = fixture.board.slice();
  assert.equal(M.sameStart(null, "zulrah", start, "zulrah"), false);
  assert.equal(M.sameStart(start, "zulrah", start.slice(1), "zulrah"), false);
  assert.equal(M.sameStart(start.slice(1), "zulrah", start, "zulrah"), false);
});

test("sameStart changes neither board", { skip }, () => {
  const start = fixture.board.slice();
  const edited = M.swap(start, 3, 4);
  M.sameStart(start, "zulrah", edited, "zulrah");
  assert.deepEqual(start, fixture.board);
  assert.deepEqual(edited, M.swap(fixture.board, 3, 4));
});

test("startOverAsks: leaving verify always asks, whatever brought the board", { skip }, () => {
  assert.equal(M.startOverAsks("verify", true), true);
  assert.equal(M.startOverAsks("verify", false), true);
});

test("startOverAsks: leaving crop asks only when a board was set up before it", { skip }, () => {
  assert.equal(M.startOverAsks("crop", true), true, "verify, then Crop by hand");
  assert.equal(M.startOverAsks("crop", false), false, "a first reading that failed");
});

test("startOverAsks: nothing to lose on the upload screen", { skip }, () => {
  assert.equal(M.startOverAsks("upload", false), false);
  assert.equal(M.startOverAsks("upload", true), false);
});

test("restartAsks: up to 2 moves made restarts at once", { skip }, () => {
  assert.equal(M.restartAsks(0), false);
  assert.equal(M.restartAsks(1), false);
  assert.equal(M.restartAsks(2), false, "the boundary: 2 moves made");
});

test("restartAsks: 3 or more moves made asks first", { skip }, () => {
  assert.equal(M.restartAsks(3), true, "the boundary: 3 moves made");
  assert.equal(M.restartAsks(250), true);
});

test("boardForType: a board entered by hand starts again from SOLVED", { skip }, () => {
  const edited = M.swap(solved(), 0, 1);
  assert.deepEqual(M.boardForType(edited, false), solved());
  assert.deepEqual(M.boardForType(fixture.board, false), solved());
});

test("boardForType: a board read from a screenshot is kept", { skip }, () => {
  assert.deepEqual(M.boardForType(fixture.board, true), fixture.board);
});

test("boardForType gives a new board and changes none", { skip }, () => {
  const board = fixture.board.slice();
  const kept = M.boardForType(board, true);
  const reset = M.boardForType(board, false);
  assert.notEqual(kept, board);
  assert.notEqual(reset, M.SOLVED);
  reset[0] = 9;
  assert.deepEqual([...M.SOLVED], solved());
  assert.deepEqual(board, fixture.board);
});

test("tileStyle positions tile 7 at cell (1,1)", { skip }, () => {
  const { width, height, cellX, cellY, pitch, cell } = fixture.sprite;
  const scale = 60 / cell;
  const style = M.tileStyle(7, "zulrah", 60);
  const zulrah = fixture.puzzles.find((p) => p.id === "zulrah");
  assert.equal(style.backgroundImage, `url("${zulrah.sprite}")`);
  const size = numbers(style.backgroundSize);
  const at = numbers(style.backgroundPosition);
  const near = (got, want) => assert.ok(Math.abs(got - want) < 1e-9, `${got} != ${want}`);
  near(size[0], width * scale);
  near(size[1], height * scale);
  near(at[0], -(cellX + pitch) * scale);
  near(at[1], -(cellY + pitch) * scale);
});

test("tileStyle draws the empty space from the last cell", { skip }, () => {
  const { cellX, cellY, pitch, cell } = fixture.sprite;
  const style = M.tileStyle(0, "castle", cell);
  assert.equal(style.backgroundPosition,
    `${-(cellX + 4 * pitch)}px ${-(cellY + 4 * pitch)}px`);
});

test("tileStyle refuses an unknown puzzle or tile", { skip }, () => {
  assert.throws(() => M.tileStyle(1, "nope", 46));
  assert.throws(() => M.tileStyle(25, "castle", 46));
});
