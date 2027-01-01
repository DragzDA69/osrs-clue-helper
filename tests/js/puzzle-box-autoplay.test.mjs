// Unit tests for Autoplay on the Puzzle Box walkthrough, in
// web/tools/puzzle-box-model.js: the speed slider's position as a delay, and
// the controller that counts down and then steps. tests/test_js.py runs these,
// with the rendered model named in PB_MODEL_JS.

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

// --- the speed slider --------------------------------------------------------

test("autoplayDelay: each stop gives its own delay", { skip }, () => {
  assert.equal(M.autoplayDelay(0), 1800, "Slow");
  assert.equal(M.autoplayDelay(1 / 2), 1080, "Medium");
  assert.equal(M.autoplayDelay(1), 360, "Fast");
});

test("autoplayDelay: three stops, Medium halfway in place and in delay", { skip }, () => {
  assert.deepEqual(M.AUTOPLAY_STOPS.map((stop) => stop.speed), ["slow", "medium", "fast"]);
  const [slow, medium, fast] = M.AUTOPLAY_STOPS;
  assert.equal(medium.at, (slow.at + fast.at) / 2);
  assert.equal(medium.ms, (slow.ms + fast.ms) / 2);
});

test("autoplayDelay: between the stops it slides, it does not snap", { skip }, () => {
  assert.equal(M.autoplayDelay(1 / 4), 1440);
  assert.equal(M.autoplayDelay(3 / 4), 720);
  assert.equal(M.autoplayDelay(0.1), 1656);
  assert.equal(M.autoplayDelay(0.9), 504);
});

test("autoplayDelay: continuous, and slower never comes after faster", { skip }, () => {
  let last = Infinity;
  for (let i = 0; i <= 1000; i++) {
    const ms = M.autoplayDelay(i / 1000);
    assert.ok(ms <= last, `${i / 1000}: ${ms} after ${last}`);
    assert.ok(last === Infinity || last - ms <= 10, `a jump at ${i / 1000}`);
    last = ms;
  }
});

test("autoplayDelay: off the track is clamped to its ends", { skip }, () => {
  assert.equal(M.autoplayDelay(-0.5), 1800);
  assert.equal(M.autoplayDelay(-Infinity), 1800);
  assert.equal(M.autoplayDelay(1.5), 360);
  assert.equal(M.autoplayDelay(Infinity), 360);
});

test("autoplayDelay: what is not a number is the default, 75% of the way to Fast", { skip }, () => {
  assert.equal(M.AUTOPLAY_DEFAULT, 0.75);
  assert.equal(M.autoplayDelay(NaN), 720);
  assert.equal(M.autoplayDelay(undefined), 720);
  assert.equal(M.autoplayDelay("0.5"), 720);
});

test("autoplaySpeed: the name of the nearest stop", { skip }, () => {
  assert.equal(M.autoplaySpeed(0), "slow");
  assert.equal(M.autoplaySpeed(0.2), "slow");
  assert.equal(M.autoplaySpeed(0.3), "medium");
  assert.equal(M.autoplaySpeed(1 / 2), "medium");
  assert.equal(M.autoplaySpeed(0.7), "medium");
  assert.equal(M.autoplaySpeed(0.8), "fast");
  assert.equal(M.autoplaySpeed(1), "fast");
});

test("autoplaySpeed: off the track is its end; not a number is the default", { skip }, () => {
  assert.equal(M.autoplaySpeed(-3), "slow");
  assert.equal(M.autoplaySpeed(7), "fast");
  // The default sits exactly halfway between Medium and Fast; a tie is named
  // for the slower stop.
  assert.equal(M.autoplaySpeed(NaN), "medium");
});

// --- the controller ----------------------------------------------------------

/* Timers that run only when told to: a clock that advance() moves on, running
   whatever falls due in the order it falls due. */
function fakeTimers() {
  let clock = 0;
  let nextId = 1;
  const pending = new Map();
  const scheduled = [];     // every duration asked for, in order
  return {
    setTimer(fn, ms) {
      const id = nextId++;
      pending.set(id, { fn, at: clock + ms });
      scheduled.push(ms);
      return id;
    },
    clearTimer(id) { pending.delete(id); },
    now: () => clock,
    get pending() { return pending.size; },
    scheduled,
    advance(ms) {
      const until = clock + ms;
      for (;;) {
        let due = null;
        for (const [id, timer] of pending) {
          if (timer.at <= until && (!due || timer.at < due[1].at)) due = [id, timer];
        }
        if (!due) break;
        pending.delete(due[0]);
        clock = due[1].at;
        due[1].fn();
      }
      clock = until;
    },
  };
}

// The countdown's default: 3, 2, 1, 500 ms each.
const TICK = 500;
const COUNTDOWN = 3 * TICK;

/* A controller over a walk of `total` moves starting at `index`, with the
   fake timers. `delay` is read through a box so a test can change it. */
function rig({ total = 10, index = 0, delay = 2000 } = {}) {
  const timers = fakeTimers();
  const walk = { index, total };
  const speed = { delay };
  const changes = [];
  const play = M.autoplay({
    step: () => { walk.index++; },
    canStep: () => walk.index < walk.total,
    delay: () => speed.delay,
    onChange: () => changes.push(play.state === "countdown" ? play.count : play.state),
    setTimer: timers.setTimer,
    clearTimer: timers.clearTimer,
    now: timers.now,
  });
  return { play, timers, walk, speed, changes };
}

test("autoplay: starts idle", { skip }, () => {
  const { play, timers } = rig();
  assert.equal(play.state, "idle");
  assert.equal(timers.pending, 0);
});

test("autoplay: counts down 3, 2, 1 0.7 s apart by default, then steps at once", { skip }, () => {
  const { play, timers, walk, changes } = rig();
  assert.equal(play.start(), true);
  assert.equal(play.state, "countdown");
  assert.equal(play.count, 3);
  assert.equal(walk.index, 0);
  assert.deepEqual(timers.scheduled, [TICK], "the default tick is 500 ms");

  timers.advance(TICK - 1);
  assert.equal(play.count, 3, "not before a whole tick");
  timers.advance(1);
  assert.equal(play.count, 2);
  timers.advance(TICK);
  assert.equal(play.count, 1);
  assert.equal(walk.index, 0, "no move during the countdown");
  timers.advance(TICK);
  assert.equal(play.state, "playing");
  assert.equal(walk.index, 1, "the first move comes as the countdown ends");
  assert.deepEqual(changes, [3, 2, 1, "playing"]);
});

test("autoplay: then a move after each delay", { skip }, () => {
  const { play, timers, walk } = rig({ delay: 2000 });
  play.start();
  timers.advance(COUNTDOWN);
  assert.equal(walk.index, 1);
  timers.advance(1999);
  assert.equal(walk.index, 1);
  timers.advance(1);
  assert.equal(walk.index, 2);
  timers.advance(2000 * 3);
  assert.equal(walk.index, 5);
  assert.equal(timers.pending, 1, "one loop");
});

test("autoplay: the delay is read afresh for each move", { skip }, () => {
  const { play, timers, walk, speed } = rig({ delay: 3000 });
  play.start();
  timers.advance(COUNTDOWN);                  // countdown; move 1
  assert.equal(walk.index, 1);
  speed.delay = 500;
  timers.advance(3000);                  // the wait already begun keeps its length
  assert.equal(walk.index, 2);
  timers.advance(500);
  assert.equal(walk.index, 3);
  speed.delay = 1000;
  timers.advance(500);
  assert.equal(walk.index, 4);
  timers.advance(1000);
  assert.equal(walk.index, 5);
  assert.deepEqual(timers.scheduled, [TICK, TICK, TICK, 3000, 500, 500, 1000, 1000]);
});

test("autoplay: retime() puts a new delay on the wait under way", { skip }, () => {
  const { play, timers, walk, speed } = rig({ delay: 3000 });
  play.start();
  timers.advance(COUNTDOWN);                  // move 1
  timers.advance(400);
  speed.delay = 1000;
  play.retime();
  timers.advance(599);
  assert.equal(walk.index, 1);
  timers.advance(1);
  assert.equal(walk.index, 2, "1000 ms after move 1, not 3000");
  timers.advance(1000);
  assert.equal(walk.index, 3);
  assert.equal(timers.pending, 1);
});

test("autoplay: retime() to a slower delay puts the move off", { skip }, () => {
  const { play, timers, walk, speed } = rig({ delay: 1000 });
  play.start();
  timers.advance(COUNTDOWN);                  // move 1
  timers.advance(600);
  speed.delay = 3000;
  play.retime();
  timers.advance(400);                   // 1000 ms after move 1: the old delay
  assert.equal(walk.index, 1);
  timers.advance(1999);
  assert.equal(walk.index, 1);
  timers.advance(1);
  assert.equal(walk.index, 2, "3000 ms after move 1");
  timers.advance(3000);
  assert.equal(walk.index, 3);
  assert.equal(timers.pending, 1);
});

test("autoplay: retime() to a delay already over moves at once", { skip }, () => {
  const { play, timers, walk, speed } = rig({ delay: 3000 });
  play.start();
  timers.advance(COUNTDOWN);
  timers.advance(2000);
  speed.delay = 500;
  play.retime();
  timers.advance(0);
  assert.equal(walk.index, 2);
  timers.advance(500);
  assert.equal(walk.index, 3);
  assert.equal(timers.pending, 1);
});

test("autoplay: retime() leaves the countdown alone", { skip }, () => {
  const { play, timers, walk, speed } = rig({ delay: 3000 });
  play.start();
  timers.advance(200);
  speed.delay = 500;
  play.retime();
  assert.equal(play.count, 3);
  timers.advance(TICK - 200);
  assert.equal(play.count, 2);
  timers.advance(2 * TICK);
  assert.equal(walk.index, 1);
  assert.equal(play.state, "playing");
  assert.equal(timers.pending, 1);
});

test("autoplay: retime() when idle does nothing", { skip }, () => {
  const { play, timers, walk } = rig();
  play.retime();
  timers.advance(10000);
  assert.equal(walk.index, 0);
  assert.equal(play.state, "idle");
  assert.equal(timers.pending, 0);
});

test("autoplay: stop during the countdown: no move, no timer left", { skip }, () => {
  const { play, timers, walk, changes } = rig();
  play.start();
  timers.advance(TICK + 300);
  play.stop();
  assert.equal(play.state, "idle");
  assert.equal(timers.pending, 0);
  timers.advance(10000);
  assert.equal(walk.index, 0);
  assert.deepEqual(changes, [3, 2, "idle"]);
});

test("autoplay: stop while playing halts at the move it is on", { skip }, () => {
  const { play, timers, walk } = rig({ delay: 1000 });
  play.start();
  timers.advance(COUNTDOWN + 2000);
  assert.equal(walk.index, 3);
  play.stop();
  assert.equal(play.state, "idle");
  assert.equal(timers.pending, 0);
  timers.advance(10000);
  assert.equal(walk.index, 3);
});

test("autoplay: stop when idle changes nothing", { skip }, () => {
  const { play, changes } = rig();
  play.stop();
  assert.equal(play.state, "idle");
  assert.deepEqual(changes, [], "no repaint for nothing");
});

test("autoplay: stops by itself on the last move", { skip }, () => {
  const { play, timers, walk, changes } = rig({ total: 5, index: 2, delay: 1000 });
  play.start();
  timers.advance(COUNTDOWN);                  // move 3
  timers.advance(1000);                  // move 4
  assert.equal(play.state, "playing");
  timers.advance(1000);                  // move 5, the last
  assert.equal(walk.index, 5);
  assert.equal(play.state, "idle", "as the last move is made, not a delay later");
  assert.equal(timers.pending, 0);
  timers.advance(10000);
  assert.equal(walk.index, 5);
  assert.deepEqual(changes, [3, 2, 1, "playing", "idle"]);
});

test("autoplay: one move from the end, it makes that move and stops", { skip }, () => {
  const { play, timers, walk } = rig({ total: 5, index: 4 });
  play.start();
  timers.advance(COUNTDOWN);
  assert.equal(walk.index, 5);
  assert.equal(play.state, "idle");
  assert.equal(timers.pending, 0);
});

test("autoplay: will not start with no move left", { skip }, () => {
  const { play, timers, changes } = rig({ total: 5, index: 5 });
  assert.equal(play.start(), false);
  assert.equal(play.state, "idle");
  assert.equal(timers.pending, 0);
  assert.deepEqual(changes, []);
});

test("autoplay: a countdown that ends with no move left stops", { skip }, () => {
  const { play, timers, walk } = rig({ total: 5, index: 2 });
  play.start();
  walk.index = 5;                        // not through autoplay
  timers.advance(COUNTDOWN);
  assert.equal(play.state, "idle");
  assert.equal(walk.index, 5);
  assert.equal(timers.pending, 0);
});

test("autoplay: a second start while running is ignored", { skip }, () => {
  const { play, timers, walk } = rig({ delay: 1000 });
  play.start();
  timers.advance(TICK / 2);
  assert.equal(play.start(), false, "during the countdown");
  assert.equal(play.count, 3);
  assert.equal(timers.pending, 1);
  timers.advance(COUNTDOWN - TICK / 2);
  assert.equal(walk.index, 1);
  assert.equal(play.start(), false, "while playing");
  assert.equal(timers.pending, 1);
  timers.advance(3000);
  assert.equal(walk.index, 4, "one loop, not two");
});

test("autoplay: stop and start again runs one loop, counting down afresh", { skip }, () => {
  const { play, timers, walk } = rig({ delay: 1000 });
  play.start();
  timers.advance(COUNTDOWN + 1000);
  assert.equal(walk.index, 2);
  play.stop();
  assert.equal(play.start(), true);
  assert.equal(play.state, "countdown");
  assert.equal(play.count, 3);
  assert.equal(timers.pending, 1);
  timers.advance(COUNTDOWN);
  assert.equal(walk.index, 3);
  timers.advance(2000);
  assert.equal(walk.index, 5);
  assert.equal(timers.pending, 1);
});

test("autoplay: countFrom is told, for the announcement", { skip }, () => {
  assert.equal(rig().play.countFrom, 3);
  const five = M.autoplay({ step() {}, canStep: () => true, delay: () => 1000, countFrom: 5,
    setTimer: () => 1, clearTimer() {} });
  assert.equal(five.countFrom, 5);
  five.start();
  assert.equal(five.count, 5);
});

test("autoplay: by default it times on performance.now, not the wall clock", { skip }, () => {
  const timers = fakeTimers();
  const realDateNow = Date.now;
  performance.now = timers.now;          // an own property, over the prototype's
  Date.now = () => -1e12;                // the wall clock set back: must not matter
  try {
    let index = 0;
    const play = M.autoplay({
      step: () => { index++; },
      canStep: () => true,
      delay: () => (index < 1 ? 3000 : speed),
      setTimer: timers.setTimer,
      clearTimer: timers.clearTimer,
    });
    let speed = 3000;
    play.start();
    timers.advance(COUNTDOWN);                // move 1
    timers.advance(400);
    speed = 1000;
    play.retime();
    timers.advance(599);
    assert.equal(index, 1);
    timers.advance(1);
    assert.equal(index, 2, "1000 ms after move 1 on the monotonic clock");
    play.stop();
  } finally {
    delete performance.now;
    Date.now = realDateNow;
  }
});

test("autoplay: a move that stops autoplay ends the loop", { skip }, () => {
  const timers = fakeTimers();
  let index = 0;
  const play = M.autoplay({
    step: () => { index++; if (index === 2) play.stop(); },
    canStep: () => true,
    delay: () => 1000,
    onChange: () => {},
    setTimer: timers.setTimer,
    clearTimer: timers.clearTimer,
    now: timers.now,
  });
  play.start();
  timers.advance(COUNTDOWN + 1000);
  assert.equal(index, 2);
  assert.equal(play.state, "idle");
  assert.equal(timers.pending, 0);
  timers.advance(10000);
  assert.equal(index, 2);
});
