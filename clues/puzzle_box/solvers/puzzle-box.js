"use strict";

/* The Puzzle Box solver, for the build that has no Python behind it.
 *
 * Like light-box.js, this is inlined only into the standalone index.html.
 * Locally, clues/puzzle_box/solvers/puzzle_box.py answers instead. It is a port of that file,
 * which explains how and why it works: the same checks, the same stages, the
 * same search order and the same messages, so a board gets the same moves from
 * either side. Keep the two in step: a change to one is a change to both.
 */

(function () {
  const PUZZLE_IDS = {{puzzle_box_ids_json}};

  const SIZE = 5;
  const CELLS = SIZE * SIZE;
  const SOLVED = Array.from({ length: CELLS }, (_, i) => (i + 1) % CELLS);

  // A guard against a runaway search. No stage comes near it. It is read from
  // here each time, so it can be changed.
  const settings = { MAX_STAGE_STATES: 50000 };

  // How far a tile's position changes -> the way it slid.
  const DIRECTIONS = { [-SIZE]: "up", [SIZE]: "down", "-1": "left", 1: "right" };

  const MESSAGE_ALREADY_SOLVED = "already solved";
  const MESSAGE_SOLVED_ONE = "solved in 1 move";
  const MESSAGE_SOLVED_MANY = "solved in {} moves";
  const ERROR_UNKNOWN_PUZZLE = "That puzzle box isn't one I know. Pick one from the list.";

  // [tile, target position] pairs, one list per stage.
  const STAGES = [
    [[1, 0]], [[2, 1]], [[3, 2]], [[4, 3], [5, 4]],
    [[6, 5]], [[7, 6]], [[8, 7]], [[9, 8], [10, 9]],
    [[11, 10]], [[16, 15], [21, 20]],
    [[12, 11]], [[17, 16], [22, 21]],
    [[13, 12]], [[18, 17], [23, 22]],
    [[14, 13], [15, 14]],
    [[19, 18], [20, 19], [24, 23]],
  ];

  // The positions next to each position, always in the order up, down, left, right.
  const NEIGHBOURS = Array.from({ length: CELLS }, (_, position) => {
    const row = Math.floor(position / SIZE);
    const column = position % SIZE;
    return [[row - 1, column], [row + 1, column], [row, column - 1], [row, column + 1]]
      .filter(([r, c]) => r >= 0 && r < SIZE && c >= 0 && c < SIZE)
      .map(([r, c]) => r * SIZE + c);
  });

  const same = (a, b) => a.length === b.length && a.every((v, i) => v === b[i]);
  const name = (tile) => (tile ? `tile ${tile}` : "the empty space");

  function parseBoard(value) {
    if (!Array.isArray(value) || value.length !== CELLS) {
      throw new Error(`The board must be a list of ${CELLS} tiles.`);
    }

    for (let position = 0; position < CELLS; position++) {
      const tile = value[position];
      const where = `Row ${Math.floor(position / SIZE) + 1}, column ${(position % SIZE) + 1}`;
      if (!Number.isInteger(tile)) {   // true and false are not integers here
        throw new Error(`${where} must be a whole number from 0 to ${CELLS - 1}.`);
      }
      if (tile < 0 || tile >= CELLS) {
        throw new Error(`${where}: ${tile} is not a tile. Tiles are 1 to ${CELLS - 1}, `
          + "and 0 is the empty space.");
      }
    }

    // 25 in-range numbers: one can only be missing if another is repeated.
    for (const tile of value) {
      const count = value.filter((other) => other === tile).length;
      if (count > 1) {
        let missing = 0;
        while (value.includes(missing)) missing++;
        const times = count === 2 ? "twice" : `${count} times`;
        const message = `${name(tile)} appears ${times} and ${name(missing)} is missing.`;
        throw new Error(message[0].toUpperCase() + message.slice(1));
      }
    }

    return value.slice();
  }

  function isSolvable(board) {
    const tiles = board.filter((tile) => tile);
    let inversions = 0;
    for (let i = 0; i < tiles.length; i++) {
      for (let j = i + 1; j < tiles.length; j++) {
        if (tiles[i] > tiles[j]) inversions++;
      }
    }
    return inversions % 2 === 0;
  }

  /* The fewest blank moves that put every tile in `targets` on its position.
   *
   * A state is one integer, five bits per position: the empty space in the
   * lowest, and above it where each target tile is.
   */
  function place(board, targets, locked) {
    const pack = (positions) => positions.reduce((key, position) => key * 32 + position, 0);
    const goal = pack(targets.map(([, target]) => target));
    const start = pack(targets.map(([tile]) => board.indexOf(tile)).concat(board.indexOf(0)));
    if (start >>> 5 === goal) return [];

    const cameFrom = new Map([[start, null]]);
    const queue = [start];
    for (let head = 0; head < queue.length; head++) {
      const state = queue[head];
      const blank = state & 31;
      for (const target of NEIGHBOURS[blank]) {
        if (locked.has(target)) continue;
        // A followed tile on `target` slides into the space the blank left.
        let following = target;
        for (let i = 1; i <= targets.length; i++) {
          const position = (state >>> (5 * i)) & 31;
          following |= (position === target ? blank : position) << (5 * i);
        }
        if (cameFrom.has(following)) continue;
        cameFrom.set(following, state);
        if (cameFrom.size > settings.MAX_STAGE_STATES) {
          throw new Error("The solver gave up: this arrangement took too long to search.");
        }
        if (following >>> 5 === goal) {
          const moves = [];
          while (following !== start) {
            moves.push(following & 31);
            following = cameFrom.get(following);
          }
          return moves.reverse();
        }
        queue.push(following);
      }
    }

    throw new Error(`No way to place tiles ${targets.map(([tile]) => tile).join(", ")} `
      + "was found.");
  }

  // The position the empty space moves to at each step of solving `board`.
  function solveMoves(board) {
    if (!isSolvable(board)) {
      throw new Error("This arrangement can't be solved. Two tiles are probably the wrong "
        + "way round, so check the board.");
    }

    const cells = board.slice();
    let blank = cells.indexOf(0);
    const locked = new Set();
    const moves = [];
    for (const targets of STAGES) {
      for (const target of place(cells, targets, locked)) {
        cells[blank] = cells[target];
        cells[target] = 0;
        blank = target;
        moves.push(target);
      }
      for (const [, target] of targets) locked.add(target);
    }
    return moves;
  }

  // The blank moves from solveMoves as the slides the player makes.
  function buildSteps(board, blankMoves) {
    const cells = board.slice();
    let blank = cells.indexOf(0);
    return blankMoves.map((target, index) => {
      const tile = cells[target];
      const before = cells.slice();
      cells[blank] = tile;
      cells[target] = 0;
      const step = {
        step: index + 1,
        tile,
        from: target,
        to: blank,
        direction: DIRECTIONS[blank - target],
        boardBefore: before,
        boardAfter: cells.slice(),
      };
      blank = target;
      return step;
    });
  }

  // Plays `steps` from `board`. Throws unless every one is legal and it ends solved.
  function replay(board, steps) {
    const cells = board.slice();
    steps.forEach((step, index) => {
      const blank = cells.indexOf(0);
      const source = step.from;
      const legal = NEIGHBOURS[blank].includes(source)
        && step.to === blank
        && step.tile === cells[source]
        && step.direction === DIRECTIONS[blank - source]
        && same(step.boardBefore, cells);
      if (legal) {
        cells[blank] = cells[source];
        cells[source] = 0;
      }
      if (!legal || !same(step.boardAfter, cells)) {
        throw new Error(`Step ${index + 1} is not a legal slide.`);
      }
    });

    if (!same(cells, SOLVED)) throw new Error("The steps do not end on the solved board.");
  }

  function solve(request) {
    const puzzle = request.puzzle === undefined ? null : request.puzzle;
    if (puzzle !== null && !PUZZLE_IDS.includes(puzzle)) {
      throw new Error(ERROR_UNKNOWN_PUZZLE);
    }

    const board = parseBoard(request.board);
    const steps = buildSteps(board, solveMoves(board));
    replay(board, steps);

    const total = steps.length;
    let message = MESSAGE_SOLVED_MANY.replace("{}", total);
    if (!total) message = MESSAGE_ALREADY_SOLVED;
    else if (total === 1) message = MESSAGE_SOLVED_ONE;
    return { ok: true, puzzle, totalMoves: total, steps, message };
  }

  window.PuzzleBoxSolver = settings;
  window.LOCAL_SOLVERS = window.LOCAL_SOLVERS || {};
  window.LOCAL_SOLVERS["puzzle-box"] = function (request) {
    try {
      return solve(request);
    } catch (exc) {
      console.error(exc);   // the original, with its stack, for the console
      return { ok: false, error: exc.message };
    }
  };
})();
