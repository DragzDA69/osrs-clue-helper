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

// --- Web Audio: loaded ahead, a fresh copy on every play ----------------------

/* A decoded sound: one channel at 1000 samples a second, so a 20 ms window is
   20 samples. */
function decoded(url, samples, sampleRate = 1000) {
  return {
    decoded: url,
    numberOfChannels: 1,
    sampleRate,
    length: samples.length,
    getChannelData: () => samples,
  };
}

// A steady tone at `amplitude`: its loudness is exactly the amplitude.
const steady = (amplitude, length = 200) =>
  Float32Array.from({ length }, (_, i) => (i % 2 ? -amplitude : amplitude));

/* The library with a fake Web Audio and fetch beside the fake Audio. `fail`
   is sounds whose fetch fails, `bad` sounds that will not decode. `samples`
   gives a sound's decoded audio; any other is a steady 0.1, which is already
   at the level every sound is brought to. */
function loadWebAudio({ stored = "1", fail = [], bad = [], samples = {}, document = null } = {}) {
  const made = [];
  const fetched = [];
  const contexts = [];
  const saved = new Map(stored === null ? [] : [[KEY, stored]]);

  class Audio {
    constructor(src) { this.src = src; this.error = null; this.log = []; made.push(this); }
    set currentTime(value) { this.log.push("time=" + value); }
    play() { this.log.push("play"); return undefined; }
    pause() { this.log.push("pause"); }
  }
  class AudioContext {
    constructor() {
      this.state = "suspended";
      this.log = [];
      this.voices = [];
      this.gains = [];
      this.destination = { name: "speakers" };
      contexts.push(this);
    }
    resume() { this.log.push("resume"); this.state = "running"; return Promise.resolve(); }
    // The first gain made is the library's volume; every later one levels a sound.
    createGain() {
      const node = { gain: { value: 1 }, connect(to) { this.to = to; } };
      this.gains.push(node);
      if (!this.gain) this.gain = node;
      return node;
    }
    createBuffer() { return { silent: true }; }
    createBufferSource() {
      const voice = {
        buffer: null, log: [],
        connect(to) { this.to = to; },
        start() { this.log.push("start"); },
        stop() { this.log.push("stop"); },
      };
      this.voices.push(voice);
      return voice;
    }
    decodeAudioData(data) {
      return bad.includes(data.url) ? Promise.reject(new Error("bad"))
        : Promise.resolve(data.url in samples
          ? decoded(data.url, ...[].concat(samples[data.url]))
          : decoded(data.url, steady(0.1)));
    }
  }
  const fetch = (url) => {
    fetched.push(url);
    return Promise.resolve({
      ok: !fail.includes(url),
      status: fail.includes(url) ? 404 : 200,
      arrayBuffer: () => Promise.resolve({ url }),
    });
  };

  const context = {
    Audio, AudioContext, fetch,
    console: { error: () => {} },
    localStorage: {
      getItem: (key) => (saved.has(key) ? saved.get(key) : null),
      setItem: (key, value) => saved.set(key, String(value)),
    },
  };
  if (document) context.document = document;
  context.window = context;
  vm.runInNewContext(readFileSync(SOUNDS_JS, "utf8"), context, { filename: SOUNDS_JS });
  // The sounds played, not the silence that unlocks a phone.
  const voices = () => (contexts[0] ? contexts[0].voices.filter((v) => !v.buffer.silent) : []);
  // The gain a sound's copies go through, and what that is set to.
  const trim = (voice) => contexts[0].gains.find((node) => node === voice.to);
  return { Sounds: context.Sounds, made, fetched, contexts, voices, trim };
}

const settle = () => new Promise((resolve) => setImmediate(resolve));

function allSounds(Sounds) {
  const leaves = (node) => (typeof node === "string"
    ? [node] : Object.values(node).flatMap(leaves));
  return leaves(Sounds.LIBRARY);
}

test("web audio: sound left on loads every sound at once, each only once", { skip }, async () => {
  const { Sounds, fetched, made } = loadWebAudio();
  assert.deepEqual(fetched, allSounds(Sounds));
  await settle();
  Sounds.setEnabled(false);
  Sounds.setEnabled(true);
  assert.deepEqual(fetched, allSounds(Sounds), "nothing fetched twice");
  assert.equal(made.length, 0);
});

test("web audio: sound left off loads nothing until it is turned on", { skip }, () => {
  const { Sounds, fetched, contexts } = loadWebAudio({ stored: null });
  assert.deepEqual(fetched, []);
  assert.equal(contexts.length, 0);
  Sounds.setEnabled(true);
  assert.deepEqual(fetched, allSounds(Sounds));
});

test("web audio: turning sound off keeps what is loaded, ready for turning it back on", { skip }, async () => {
  const { Sounds, fetched, voices } = loadWebAudio({ stored: null });
  Sounds.setEnabled(true);
  await settle();
  Sounds.setEnabled(false);
  Sounds.play(Sounds.LIBRARY.lightBox.press);
  assert.equal(voices().length, 0, "nothing plays while off");
  Sounds.setEnabled(true);
  assert.deepEqual(fetched, allSounds(Sounds), "nothing fetched again");
  Sounds.play(Sounds.LIBRARY.lightBox.press);
  assert.equal(voices().length, 1, "plays at once, decoded");
});

test("web audio: a play is a fresh copy, at half volume, woken first", { skip }, async () => {
  const { Sounds, contexts, voices, made, trim } = loadWebAudio();
  await settle();
  const sound = Sounds.LIBRARY.puzzleBox.tileMoved;
  Sounds.play(sound);
  const [ctx] = contexts;
  assert.deepEqual(ctx.log, ["resume"]);
  assert.equal(ctx.gain.gain.value, 0.5);
  assert.equal(ctx.gain.to, ctx.destination);
  assert.equal(voices().length, 1);
  assert.equal(voices()[0].buffer.decoded, sound);
  assert.ok(trim(voices()[0]), "through the gain that levels it");
  assert.equal(trim(voices()[0]).to, ctx.gain);
  assert.deepEqual(voices()[0].log, ["start"]);
  assert.equal(made.length, 0, "no element");
});

test("web audio: fast repeats each play, cutting the last one off", { skip }, async () => {
  const { Sounds, voices } = loadWebAudio();
  await settle();
  const sound = Sounds.LIBRARY.lightBox.press;
  for (let i = 0; i < 5; i++) Sounds.play(sound);
  assert.equal(voices().length, 5);
  for (const voice of voices().slice(0, 4)) assert.deepEqual(voice.log, ["start", "stop"]);
  assert.deepEqual(voices()[4].log, ["start"]);
});

test("web audio: different sounds overlap", { skip }, async () => {
  const { Sounds, voices } = loadWebAudio();
  await settle();
  Sounds.play(Sounds.LIBRARY.puzzleBox.tileMoved);
  Sounds.play(Sounds.LIBRARY.puzzleBox.completed);
  assert.deepEqual(voices().map((v) => v.log), [["start"], ["start"]]);
});

test("web audio: a copy that has ended is not stopped again", { skip }, async () => {
  const { Sounds, voices } = loadWebAudio();
  await settle();
  const sound = Sounds.LIBRARY.shared.boardReset;
  Sounds.play(sound);
  voices()[0].onended();
  Sounds.play(sound);
  assert.deepEqual(voices()[0].log, ["start"]);
});

test("web audio: stop and stopAll stop the copies playing", { skip }, async () => {
  const { Sounds, voices } = loadWebAudio();
  await settle();
  const { tileMoved, completed } = Sounds.LIBRARY.puzzleBox;
  Sounds.play(tileMoved);
  Sounds.play(completed);
  Sounds.stop(tileMoved);
  assert.deepEqual(voices().map((v) => v.log), [["start", "stop"], ["start"]]);
  Sounds.stopAll();
  assert.deepEqual(voices()[1].log, ["start", "stop"]);
  Sounds.play(completed);
  assert.deepEqual(voices()[1].log, ["start", "stop"], "not stopped twice");
});

test("web audio: a sound still loading plays once it has loaded, not through an element", { skip }, async () => {
  const { Sounds, made, voices, trim } = loadWebAudio();
  const sound = Sounds.LIBRARY.shared.buttonSelected;
  Sounds.play(sound);                    // before anything has decoded
  assert.equal(voices().length, 0);
  assert.equal(made.length, 0, "no element");
  await settle();
  assert.equal(voices().length, 1);
  assert.equal(voices()[0].buffer.decoded, sound);
  assert.ok(trim(voices()[0]), "levelled");
  assert.equal(made.length, 0);
});

test("web audio: asked for again while loading, a sound plays once", { skip }, async () => {
  const { Sounds, voices } = loadWebAudio();
  const sound = Sounds.LIBRARY.lightBox.press;
  for (let i = 0; i < 3; i++) Sounds.play(sound);
  await settle();
  assert.equal(voices().length, 1);
});

test("web audio: stopped, or sound turned off, while loading plays nothing", { skip }, async () => {
  const { Sounds, voices } = loadWebAudio();
  const { tileMoved, completed } = Sounds.LIBRARY.puzzleBox;
  const reset = Sounds.LIBRARY.shared.boardReset;
  Sounds.play(tileMoved);
  Sounds.stop(tileMoved);
  Sounds.play(completed);
  Sounds.stopAll();
  await settle();
  assert.equal(voices().length, 0);

  const later = loadWebAudio();
  later.Sounds.play(reset);
  later.Sounds.setEnabled(false);
  await settle();
  assert.equal(later.voices().length, 0);
});

test("web audio: a sound that fails while a play waits for it plays through an element", { skip }, async () => {
  const gone = loadWebAudio({ stored: null }).Sounds.LIBRARY.lightBox.solved;
  const { Sounds, made, voices } = loadWebAudio({ fail: [gone] });
  Sounds.play(gone);
  assert.equal(made.length, 0);
  await settle();
  assert.deepEqual(made.map((audio) => audio.src), [gone]);
  assert.equal(voices().length, 0);
});

test("web audio: a sound that fails to fetch or decode plays through an element", { skip }, async () => {
  const probe = loadWebAudio({ stored: null }).Sounds.LIBRARY;
  const gone = probe.lightBox.solved;
  const broken = probe.shared.boardReset;
  const { Sounds, made, voices, fetched } = loadWebAudio({ fail: [gone], bad: [broken] });
  await settle();
  Sounds.play(gone);
  Sounds.play(broken);
  assert.deepEqual(made.map((audio) => audio.src), [gone, broken]);
  assert.equal(voices().length, 0);
  assert.equal(fetched.filter((url) => url === gone).length, 1, "not fetched again");
});

test("web audio: a tap anywhere wakes sound and, the first time, plays silence", { skip }, async () => {
  const listeners = {};
  const document = {
    getElementById: () => null,
    addEventListener: (type, fn, options) => { listeners[type] = { fn, options }; },
  };
  const { contexts } = loadWebAudio({ document });
  for (const type of ["pointerdown", "touchend", "keydown"]) {
    assert.ok(listeners[type], type);
    assert.equal(listeners[type].options.capture, true);
  }
  const [ctx] = contexts;
  listeners.pointerdown.fn();
  assert.deepEqual(ctx.log, ["resume"]);
  assert.equal(ctx.voices.length, 1);
  assert.deepEqual(ctx.voices[0].buffer, { silent: true });
  assert.deepEqual(ctx.voices[0].log, ["start"]);
  ctx.state = "suspended";               // the phone put the page away
  listeners.touchend.fn();
  assert.deepEqual(ctx.log, ["resume", "resume"]);
  assert.equal(ctx.voices.length, 1, "silence only once");
});

test("web audio: with sound off a tap wakes nothing", { skip }, () => {
  const listeners = {};
  const document = {
    getElementById: () => null,
    addEventListener: (type, fn) => { listeners[type] = fn; },
  };
  const { contexts } = loadWebAudio({ stored: null, document });
  listeners.pointerdown();
  assert.equal(contexts.length, 0);
});

// --- levelling: every sound brought to the same loudness ---------------------

/* The gain each named sound was given, once everything has decoded. */
async function levelled(samples) {
  const { Sounds, voices, trim } = loadWebAudio({ samples: samples(loadWebAudio({ stored: null }).Sounds.LIBRARY) });
  await settle();
  return (sound) => {
    Sounds.play(sound);
    return trim(voices().at(-1)).gain.value;
  };
}

const near = (actual, expected) =>
  assert.ok(Math.abs(actual - expected) < 1e-6, `${actual} is not ${expected}`);

test("levelling: a loud sound is turned down and a quiet one up, to the same level", { skip }, async () => {
  let loud, quiet;
  const gain = await levelled((lib) => {
    ({ press: loud } = lib.lightBox);
    ({ tileMoved: quiet } = lib.puzzleBox);
    return { [loud]: steady(0.5), [quiet]: steady(0.05) };
  });
  near(gain(loud), 0.2);                 // 0.5 down to 0.1
  near(gain(quiet), 2);                  // 0.05 up to 0.1
});

test("levelling: a sound already at the level is left alone", { skip }, async () => {
  let sound;
  const gain = await levelled((lib) => {
    sound = lib.shared.boardReset;
    return {};                           // every sound a steady 0.1
  });
  near(gain(sound), 1);
});

test("levelling: a quiet tail does not make a sound count as softer", { skip }, async () => {
  let sound;
  const gain = await levelled((lib) => {
    sound = lib.puzzleBox.completed;
    const tail = new Float32Array(1000).fill(0.0005);
    return { [sound]: Float32Array.from([...steady(0.1, 100), ...tail]) };
  });
  near(gain(sound), 1);
});

test("levelling: a nearly silent sound is raised by 12 dB at most", { skip }, async () => {
  let sound;
  const gain = await levelled((lib) => {
    sound = lib.shared.buttonSelected;
    return { [sound]: steady(0.001) };
  });
  near(gain(sound), 10 ** (12 / 20));
});

test("levelling: a sound is never raised past full scale", { skip }, async () => {
  // A click: one sample at 0.8 in every 400, silence between. Its loudness
  // (0.04) asks for 2.5 times, but its peak allows only 1.25.
  let sound;
  const gain = await levelled((lib) => {
    sound = lib.shared.buttonDeselected;
    const clicks = Float32Array.from({ length: 4000 }, (_, i) => (i % 400 ? 0 : 0.8));
    return { [sound]: [clicks, 20000] };
  });
  near(gain(sound), 1.25);
});

test("levelling: silence is left as it is", { skip }, async () => {
  let sound;
  const gain = await levelled((lib) => {
    sound = lib.lightBox.solved;
    return { [sound]: new Float32Array(100) };
  });
  near(gain(sound), 1);
});
