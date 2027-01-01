"use strict";

/* The Puzzle Box page's logic, with no DOM in it, so node can test it.
 *
 * web/tools/puzzle-box.js draws the screens and asks this for everything it
 * works out: whether a board is usable, where a walk through the solution has
 * got to, and which part of the solved picture each tile shows. It registers
 * no tool of its own.
 *
 * A board is 25 numbers read row by row from the top left. 0 is the empty
 * space. No function here changes a board it is given.
 *
 * The solver checks boards too, but only when asked to solve, and on the local
 * server it is in Python, out of the page's reach. The page needs to mark a bad
 * reading while it is being corrected, hence problems().
 */

(function () {
  const PB = {{puzzle_boxes_json}};

  const SIZE = 5;
  const CELLS = SIZE * SIZE;
  const SOLVED = Object.freeze(Array.from({ length: CELLS }, (_, i) => (i + 1) % CELLS));

  const isTile = (tile) => Number.isInteger(tile) && tile >= 0 && tile < CELLS;

  /* What is wrong with a board. `duplicates` and `missing` are tile numbers in
   * ascending order. `solvable` is false as well when the board is not each of
   * 0..24 once, since there is nothing to solve.
   */
  function problems(board) {
    const counts = new Array(CELLS).fill(0);
    for (const tile of board) {
      if (isTile(tile)) counts[tile]++;
    }
    const duplicates = [];
    const missing = [];
    counts.forEach((count, tile) => {
      if (count > 1) duplicates.push(tile);
      if (!count) missing.push(tile);
    });

    // 25 entries with none missing: each tile is there exactly once. Sliding
    // can reach it only if the tiles are out of order an even number of times.
    let solvable = board.length === CELLS && !missing.length;
    if (solvable) {
      const tiles = board.filter((tile) => tile);
      let inversions = 0;
      for (let i = 0; i < tiles.length; i++) {
        for (let j = i + 1; j < tiles.length; j++) {
          if (tiles[i] > tiles[j]) inversions++;
        }
      }
      solvable = inversions % 2 === 0;
    }

    return { duplicates, missing, solvable, ok: solvable };
  }

  function swap(board, i, j) {
    const next = board.slice();
    next[i] = board[j];
    next[j] = board[i];
    return next;
  }

  function setTile(board, i, tile) {
    const next = board.slice();
    next[i] = tile;
    return next;
  }

  /* Whether `board` and `puzzleId` are the start a walkthrough was solved
   * from, `startBoard` and `startPuzzle`: the same tile in every position and
   * the same puzzle. Modify uses it to tell an edit from no change, which
   * needs no new solve. No start at all is never the same.
   */
  function sameStart(startBoard, startPuzzle, board, puzzleId) {
    if (!Array.isArray(startBoard) || !Array.isArray(board)) return false;
    if (startPuzzle !== puzzleId || startBoard.length !== board.length) return false;
    return startBoard.every((tile, position) => tile === board[position]);
  }

  /* Whether leaving `screen` for a fresh start (the upload screen, or a new
   * board by hand) must ask first, because it throws away a board the player
   * set up. Verify always holds one. Crop holds one only when verify came
   * before it (`hadBoard`): the first reading of a screenshot that failed has
   * nothing to lose. Nothing else starts over.
   */
  function startOverAsks(screen, hadBoard) {
    if (screen === "verify") return true;
    if (screen === "crop") return Boolean(hadBoard);
    return false;
  }

  /* The board on verify once the puzzle type is switched. A board entered by
   * hand starts again from the one Enter board by hand gives, SOLVED; one read
   * from a screenshot (`fromScreenshot`) is kept as it is, since the tiles
   * were read whatever the type.
   */
  function boardForType(board, fromScreenshot) {
    return fromScreenshot ? board.slice() : SOLVED.slice();
  }

  /* Whether Restart on the walkthrough must ask first: once 3 or more moves
   * have been made (`index`), going back to the first move throws away real
   * progress. Up to 2 it restarts at once.
   */
  function restartAsks(index) {
    return index > 2;
  }

  /* A cursor over the solver's `steps`. `index` is how many moves have been
   * made, 0 to `total`, and never leaves that range.
   *
   * `startBoard` is only used when there are no steps to read the board from.
   */
  function walkthrough(steps, startBoard = SOLVED) {
    const total = steps.length;
    let index = 0;

    const clamp = (k) => Math.min(total, Math.max(0, Math.trunc(k) || 0));
    const jump = (k) => (index = clamp(k));

    // The board after `k` moves.
    function boardAt(k) {
      const at = clamp(k);
      if (!total) return startBoard.slice();
      return (at < total ? steps[at].boardBefore : steps[total - 1].boardAfter).slice();
    }

    return {
      get index() { return index; },
      total,
      board: () => boardAt(index),
      boardAt,
      // The move to make next, or null once the last one has been made.
      current: () => (index < total ? steps[index] : null),
      next: () => jump(index + 1),
      prev: () => jump(index - 1),
      restart: () => jump(0),
      jump,
    };
  }

  // --- autoplay ------------------------------------------------------------
  //
  // Autoplay makes the walkthrough's moves by itself, one after another, at
  // the speed of a slider. The slider's position is a number from 0 (Slow) to
  // 1 (Fast), with three named stops spaced evenly along it (Medium halfway,
  // its delay halfway between the other two); the slider does not snap to
  // them, and between two stops the delay runs in a straight line from one
  // stop's to the other's.

  const AUTOPLAY_STOPS = Object.freeze([
    Object.freeze({ speed: "slow", at: 0, ms: 1800 }),
    Object.freeze({ speed: "medium", at: 1 / 2, ms: 1080 }),
    Object.freeze({ speed: "fast", at: 1, ms: 360 }),
  ]);
  const AUTOPLAY_DEFAULT = 3 / 4;        // the slider starts 75% of the way to Fast

  // A position on the slider, 0 to 1. Anything that is not a number is the default.
  const autoplayPosition = (position) => (typeof position === "number" && !Number.isNaN(position)
    ? Math.min(1, Math.max(0, position))
    : AUTOPLAY_DEFAULT);

  // The milliseconds between moves for a slider `position` (0 to 1).
  function autoplayDelay(position) {
    const at = autoplayPosition(position);
    for (let i = 1; i < AUTOPLAY_STOPS.length; i++) {
      const low = AUTOPLAY_STOPS[i - 1];
      const high = AUTOPLAY_STOPS[i];
      if (at <= high.at) {
        return Math.round(low.ms + ((high.ms - low.ms) * (at - low.at)) / (high.at - low.at));
      }
    }
    return AUTOPLAY_STOPS[AUTOPLAY_STOPS.length - 1].ms;
  }

  // The name of the stop nearest a slider `position`: "slow", "medium" or "fast".
  function autoplaySpeed(position) {
    const at = autoplayPosition(position);
    return AUTOPLAY_STOPS.reduce((best, stop) =>
      (Math.abs(stop.at - at) < Math.abs(best.at - at) ? stop : best)).speed;
  }

  /* The Autoplay button's state machine, with the timers handed in so node
   * can run it on a clock of its own. `state` is "idle", "countdown" (with
   * `count` going 3, 2, 1, `tickMs` (500 ms) each: only a cue to watch) or
   * "playing".
   *
   * start() counts down, then makes the first move at once with step(), and
   * after that one more after each delay(), read afresh each time. It stops by
   * itself once canStep() is false after a move, and will not start while it
   * is already running or there is no move to make. stop() halts it where it
   * is, and leaves no timer behind. retime() puts a changed delay() on the
   * wait already under way, counted from the last move on now(), which is
   * performance.now unless handed in: a clock that never goes back, unlike
   * Date.now. onChange() is told of every change of state or count.
   * `countFrom` is where the countdown starts, for the page to announce.
   */
  function autoplay({
    step, canStep, delay, onChange = () => {},
    setTimer = setTimeout, clearTimer = clearTimeout, now = () => performance.now(),
    countFrom = 3, tickMs = 500,
  }) {
    let state = "idle";
    let count = 0;
    let timer = null;
    let run = 0;             // which start() a timer belongs to
    let movedAt = 0;         // when the last move was made

    const schedule = (fn, ms) => {
      clearTimer(timer);
      const mine = run;
      timer = setTimer(() => {
        timer = null;
        if (mine === run) fn();
      }, Math.max(0, ms));
    };

    function tick() {
      count--;
      if (count > 0) {
        onChange();
        schedule(tick, tickMs);
        return;
      }
      if (!canStep()) {
        stop();
        return;
      }
      state = "playing";
      onChange();
      move();
    }

    function move() {
      const mine = run;
      step();
      movedAt = now();
      if (mine !== run || state !== "playing") return;   // step() stopped it
      if (canStep()) schedule(move, delay());
      else stop();
    }

    function stop() {
      clearTimer(timer);
      timer = null;
      run++;
      if (state === "idle") return;
      state = "idle";
      count = 0;
      onChange();
    }

    return {
      get state() { return state; },
      get count() { return count; },
      countFrom,
      start() {
        if (state !== "idle" || !canStep()) return false;
        run++;
        state = "countdown";
        count = countFrom;
        onChange();
        schedule(tick, tickMs);
        return true;
      },
      stop,
      retime() {
        if (state !== "playing" || timer === null) return;
        schedule(move, delay() - (now() - movedAt));
      },
    };
  }

  /* CSS for a square box `px` wide that shows one tile of a puzzle, cut out of
   * the picture of it solved. Tile 0 gets the empty cell, bottom right.
   */
  function tileStyle(tile, puzzleId, px) {
    const puzzle = PB.puzzles.find((entry) => entry.id === puzzleId);
    if (!puzzle) throw new Error(`No puzzle called ${puzzleId}.`);
    if (!isTile(tile)) throw new Error(`No tile numbered ${tile}.`);

    const { width, height, cellX, cellY, pitch, cell } = PB.sprite;
    const home = (tile + CELLS - 1) % CELLS;
    const scale = px / cell;
    const x = cellX + (home % SIZE) * pitch;
    const y = cellY + Math.floor(home / SIZE) * pitch;
    return {
      backgroundImage: `url("${puzzle.sprite}")`,
      backgroundSize: `${width * scale}px ${height * scale}px`,
      backgroundPosition: `${-x * scale}px ${-y * scale}px`,
    };
  }

  // --- the screenshot ------------------------------------------------------
  //
  // A screenshot is checked, then shrunk and re-encoded, before it is sent to
  // be read. The server refuses more than 4 million pixels, and a phone's own
  // screenshot (1440 x 3200 is 4.6 million) can be over that, so the shrink is
  // not optional. Everything after it -- the crop square, and the square the
  // reading sends back -- is in the pixels of the shrunk picture.

  const UPLOAD = Object.freeze({
    maxBytes: 15 * 1024 * 1024,   // the file, before anything is decoded
    maxPixels: 30000000,          // its size from its header, likewise
    maxSide: 1600,                // the long side of what is sent
    quality: 0.92,
    type: "image/jpeg",
  });

  // The smallest crop square, in picture pixels (or the picture's short side).
  const CROP_MIN = 50;

  /* The size the picture is sent at: at most UPLOAD.maxSide on its long side,
   * the same shape, whole pixels. `scale` is new size / old size. A picture
   * already small enough is left alone. */
  function uploadSize(width, height) {
    const long = Math.max(width, height);
    if (long <= UPLOAD.maxSide) return { width, height, scale: 1 };
    const scale = UPLOAD.maxSide / long;
    const side = (length) => (length === long
      ? UPLOAD.maxSide
      : Math.max(1, Math.round(length * scale)));
    return { width: side(width), height: side(height), scale };
  }

  /* Why a file can't be used, before it is decoded, or null if it can:
   * "bytes" (the file is too big), "pixels" (its header says too many pixels)
   * or "damaged" (it is empty). `width` and `height` are left out until the
   * header has been read. */
  function uploadProblem({ bytes, width, height }) {
    if (!(bytes > 0)) return "damaged";
    if (bytes > UPLOAD.maxBytes) return "bytes";
    if (width === undefined && height === undefined) return null;
    if (!(width > 0 && height > 0)) return "damaged";
    return width * height > UPLOAD.maxPixels ? "pixels" : null;
  }

  /* "image/png", "image/jpeg" or "image/webp" from a file's first bytes, or
   * null. The name and declared type are not trusted: a renamed text file, or a
   * HEIC photo, is null. */
  function imageKind(bytes) {
    const at = (signature, offset = 0) => signature.every((value, i) =>
      bytes[offset + i] === (typeof value === "string" ? value.charCodeAt(0) : value));
    if (at([0x89, "P", "N", "G", 0x0d, 0x0a, 0x1a, 0x0a])) return "image/png";
    if (at([0xff, 0xd8, 0xff])) return "image/jpeg";
    if (at(["R", "I", "F", "F"]) && at(["W", "E", "B", "P"], 8)) return "image/webp";
    return null;
  }

  // --- the crop square ---------------------------------------------------------
  //
  // A crop is [x, y, size]: a square in whole picture pixels, inside the picture.

  const clamp = (value, low, high) => Math.min(high, Math.max(low, value));
  const cropFloor = (width, height) => Math.min(CROP_MIN, width, height);

  // Where the square starts: centred, 60% of the short side.
  function initialCrop(width, height) {
    const size = Math.max(cropFloor(width, height), Math.round(0.6 * Math.min(width, height)));
    return [Math.round((width - size) / 2), Math.round((height - size) / 2), size];
  }

  /* `area` as a crop: whole pixels, inside the picture, no smaller than the
   * floor. It is the square a reading sends back, which is rounded to a tenth
   * of a pixel and can run off the picture's edge. Anything that is not three
   * finite numbers gives initialCrop. */
  function fitCrop(area, width, height) {
    if (!Array.isArray(area) || area.length !== 3
        || !area.every((value) => typeof value === "number" && Number.isFinite(value))) {
      return initialCrop(width, height);
    }
    const size = clamp(Math.round(area[2]), cropFloor(width, height), Math.min(width, height));
    return [
      clamp(Math.round(area[0]), 0, width - size),
      clamp(Math.round(area[1]), 0, height - size),
      size,
    ];
  }

  function moveCrop([x, y, size], dx, dy, width, height) {
    return [
      clamp(Math.round(x + dx), 0, width - size),
      clamp(Math.round(y + dy), 0, height - size),
      size,
    ];
  }

  // Grows or shrinks the square from its top left corner.
  function resizeCrop([x, y, size], change, width, height) {
    const most = Math.min(width - x, height - y);
    const least = Math.min(most, cropFloor(width, height));
    return [x, y, clamp(Math.round(size + change), least, most)];
  }

  /* A distance on the screen, in picture pixels, for a picture `imageWidth`
   * wide shown `displayWidth` wide. */
  function toPicture(distance, displayWidth, imageWidth) {
    return displayWidth > 0 ? (distance * imageWidth) / displayWidth : 0;
  }

  // CSS that lays the crop square over the picture, in percent of it.
  function cropBoxStyle([x, y, size], width, height) {
    const percent = (value, of) => `${(value * 100) / of}%`;
    return {
      left: percent(x, width),
      top: percent(y, height),
      width: percent(size, width),
      height: percent(size, height),
    };
  }

  /* drawImage() arguments that show the square `crop` of a width x height
   * picture on a square canvas `side` wide. The square the reading sends back
   * can run off the picture when the frame was cut off; only the part inside
   * is drawn, where it belongs, so nothing is stretched. Null when no part of
   * it is inside. */
  function sawRect(crop, width, height, side) {
    if (!crop) return null;
    const [x, y, size] = crop;
    const sx = Math.max(0, x);
    const sy = Math.max(0, y);
    const ex = Math.min(width, x + size);
    const ey = Math.min(height, y + size);
    if (!(size > 0) || ex <= sx || ey <= sy) return null;
    const scale = side / size;
    return {
      sx, sy, sw: ex - sx, sh: ey - sy,
      dx: (sx - x) * scale, dy: (sy - y) * scale,
      dw: (ex - sx) * scale, dh: (ey - sy) * scale,
    };
  }

  /* One request to the solver or the reader at a time, and only the answer
   * to the latest one is used.
   *
   * invalidate() whenever what is on screen changes: an answer for what was
   * there before is then dropped (isCurrent is false), and the page is no
   * longer held up by it (busy is false). begin() is null while a request
   * for what is on screen is still out, which is what stops a double submit.
   */
  function requests() {
    let attempt = 0;
    let pending = null;
    return {
      get busy() { return pending !== null && pending === attempt; },
      invalidate() { attempt++; },
      begin() {
        if (this.busy) return null;
        pending = ++attempt;
        return pending;
      },
      isCurrent: (token) => token === attempt,
      end(token) {
        if (pending === token) pending = null;
      },
    };
  }

  window.PuzzleBoxModel = {
    SOLVED,
    PUZZLES: PB.puzzles,
    SPRITE: PB.sprite,
    UPLOAD,
    CROP_MIN,
    problems,
    swap,
    setTile,
    sameStart,
    startOverAsks,
    restartAsks,
    boardForType,
    walkthrough,
    AUTOPLAY_STOPS,
    AUTOPLAY_DEFAULT,
    autoplayDelay,
    autoplaySpeed,
    autoplay,
    tileStyle,
    uploadSize,
    uploadProblem,
    imageKind,
    initialCrop,
    fitCrop,
    moveCrop,
    resizeCrop,
    toPicture,
    cropBoxStyle,
    sawRect,
    requests,
  };
})();
