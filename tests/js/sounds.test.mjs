// Unit tests for web/sounds.js, the sound library. tests/test_js.py runs these:
// it renders the library and names it in the environment. Run any other way,
// they are skipped.

import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const { SOUNDS_JS } = process.env;
const skip = SOUNDS_JS ? false : "run through pytest (tests/test_js.py)";
const KEY = "clue-helper.sound";

/* Runs the library in a fresh global, with a fake Audio and localStorage. */
function load({ stored = null, checkbox = null } = {}) {
  const made = [];          // every Audio built
  const errors = [];        // every console.error
  const saved = new Map(stored === null ? [] : [[KEY, stored]]);

  class Audio {
    constructor(src) {
      this.src = src;
      this.error = null;
      this.log = [];
      this.time = 0;
      made.push(this);
    }
    get currentTime() { return this.time; }
    set currentTime(value) { this.time = value; this.log.push("time=" + value); }
    play() { this.log.push("play"); return Promise.reject(new Error("blocked")); }
    pause() { this.log.push("pause"); }
  }

  const context = {
    Audio,
    console: { error: (...args) => errors.push(args) },
    localStorage: {
      getItem: (key) => (saved.has(key) ? saved.get(key) : null),
      setItem: (key, value) => saved.set(key, String(value)),
    },
  };
  if (checkbox) {
    context.document = { getElementById: (id) => (id === "sound" ? checkbox : null) };
  }
  context.window = context;
  vm.runInNewContext(readFileSync(SOUNDS_JS, "utf8"), context, { filename: SOUNDS_JS });
  return { Sounds: context.Sounds, made, errors, saved };
}

test("sounds are off by default, and play does nothing", { skip }, () => {
  const { Sounds, made, errors } = load();
  assert.equal(Sounds.enabled, false);
  Sounds.play(Sounds.LIBRARY.shared.boardReset);
  assert.equal(made.length, 0);
  assert.equal(errors.length, 0);
});

test("a repeat reuses the one Audio and starts it from the beginning", { skip }, () => {
  const { Sounds, made } = load({ stored: "1" });
  const sound = Sounds.LIBRARY.lightBox.press;
  Sounds.play(sound);
  assert.equal(made.length, 1);
  assert.equal(made[0].src, sound);
  assert.equal(made[0].volume, 0.5);
  made[0].time = 3;
  made[0].log.length = 0;
  Sounds.play(sound);
  assert.equal(made.length, 1);
  assert.deepEqual(made[0].log, ["pause", "time=0", "play"]);
});

test("different sounds get their own Audio", { skip }, () => {
  const { Sounds, made } = load({ stored: "1" });
  Sounds.play(Sounds.LIBRARY.puzzleBox.tileMoved);
  Sounds.play(Sounds.LIBRARY.puzzleBox.completed);
  assert.equal(made.length, 2);
  assert.deepEqual(made[0].log, ["pause", "time=0", "play"]);  // left playing
});

test("stop halts one sound, stopAll every sound", { skip }, () => {
  const { Sounds, made } = load({ stored: "1" });
  const { tileMoved, completed } = Sounds.LIBRARY.puzzleBox;
  Sounds.play(tileMoved);
  Sounds.play(completed);
  for (const audio of made) audio.log.length = 0;

  Sounds.stop(tileMoved);
  assert.deepEqual(made[0].log, ["pause", "time=0"]);
  assert.deepEqual(made[1].log, []);

  Sounds.stopAll();
  assert.deepEqual(made[1].log, ["pause", "time=0"]);
  assert.equal(made.length, 2);
});

test("turning sound off stops everything, and the choice is stored", { skip }, () => {
  const { Sounds, made, saved } = load();
  Sounds.setEnabled(true);
  assert.equal(Sounds.enabled, true);
  assert.equal(saved.get(KEY), "1");
  Sounds.play(Sounds.LIBRARY.shared.buttonSelected);
  Sounds.play(Sounds.LIBRARY.shared.buttonDeselected);
  for (const audio of made) audio.log.length = 0;

  Sounds.setEnabled(false);
  assert.equal(Sounds.enabled, false);
  assert.equal(saved.get(KEY), "0");
  for (const audio of made) assert.ok(audio.log.includes("pause"));
});

test("a stored choice is read back at load", { skip }, () => {
  assert.equal(load({ stored: "1" }).Sounds.enabled, true);
  assert.equal(load({ stored: "0" }).Sounds.enabled, false);
});

test("the switch starts at the stored choice and changes it", { skip }, () => {
  const listeners = {};
  const checkbox = {
    checked: false,
    addEventListener: (type, fn) => { listeners[type] = fn; },
  };
  const { Sounds, saved } = load({ stored: "1", checkbox });
  assert.equal(checkbox.checked, true);
  listeners.change({ target: { checked: false } });
  assert.equal(Sounds.enabled, false);
  assert.equal(saved.get(KEY), "0");
});

test("anything that is not in the LIBRARY plays nothing and is logged", { skip }, () => {
  const { Sounds, made, errors } = load({ stored: "1" });
  const bad = ["/audio/nope.wav", undefined, Sounds.LIBRARY.shared, "boardReset"];
  for (const sound of bad) Sounds.play(sound);
  assert.equal(made.length, 0);
  assert.equal(errors.length, bad.length);
  Sounds.stop("/audio/nope.wav");
  assert.equal(errors.length, bad.length + 1);
});

test("an Audio that failed to load is dropped and rebuilt", { skip }, () => {
  const { Sounds, made } = load({ stored: "1" });
  const sound = Sounds.LIBRARY.shared.boardReset;
  Sounds.play(sound);
  made[0].error = { code: 2 };
  Sounds.play(sound);
  assert.equal(made.length, 2);
  assert.deepEqual(made[1].log, ["pause", "time=0", "play"]);
  Sounds.play(sound);
  assert.equal(made.length, 2);
});

test("LIBRARY is frozen at every level", { skip }, () => {
  const { Sounds } = load();
  const check = (node) => {
    if (typeof node !== "object") return;
    assert.ok(Object.isFrozen(node));
    Object.values(node).forEach(check);
  };
  check(Sounds.LIBRARY);
});

test("every sound in the LIBRARY plays, at any depth", { skip }, () => {
  const { Sounds, made, errors } = load({ stored: "1" });
  const leaves = (node) => (typeof node === "string"
    ? [node] : Object.values(node).flatMap(leaves));
  const all = leaves(Sounds.LIBRARY);
  assert.ok(all.length > 0);
  for (const sound of all) Sounds.play(sound);
  assert.equal(errors.length, 0, JSON.stringify(errors));
  assert.deepEqual(made.map((audio) => audio.src), all);
  for (const audio of made) assert.deepEqual(audio.log, ["pause", "time=0", "play"]);
});

test("a sound nested deeper than one group is known", { skip }, () => {
  // The library's own source, with one group nested a level further down.
  const source = readFileSync(SOUNDS_JS, "utf8").replace(
    /puzzleBox: \{/, "nested: { deeper: { tile: \"/audio/deep.wav\" } },\n    puzzleBox: {");
  assert.notEqual(source, readFileSync(SOUNDS_JS, "utf8"), "the fixture edit applied");
  const made = [];
  const errors = [];
  const context = {
    Audio: class {
      constructor(src) { this.src = src; this.error = null; made.push(this); }
      play() { return undefined; }
      pause() {}
    },
    console: { error: (...args) => errors.push(args) },
    localStorage: { getItem: () => "1", setItem: () => {} },
  };
  context.window = context;
  vm.runInNewContext(source, context, { filename: SOUNDS_JS });
  context.Sounds.play(context.Sounds.LIBRARY.nested.deeper.tile);
  assert.equal(errors.length, 0, JSON.stringify(errors));
  assert.deepEqual(made.map((audio) => audio.src), ["/audio/deep.wav"]);
});
