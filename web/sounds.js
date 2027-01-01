"use strict";

/* The sound library: everything about sound is defined here and nowhere else.
 *
 * A tool picks a sound from Sounds.LIBRARY, a directory of every file in
 * each clue's audio folder (clues/<clue>/audio/), and hands it to Sounds.play():
 *
 *     Sounds.play(Sounds.LIBRARY.shared.boardReset);
 *
 * Which file a name stands for, how it plays (loaded ahead, see play()), and
 * whether sound is on at all (the Enable Sounds switch) are this file's
 * business. It loads before app.js.
 */

(function () {
  /* Grouped by the feature that owns each sound; `shared` is for any of them. */
  const LIBRARY = deepFreeze({
    shared: {
      buttonSelected: "/clues/shared/audio/btn_selected.wav",
      buttonDeselected: "/clues/shared/audio/btn_deselected.wav",
      boardReset: "/clues/shared/audio/board_reset.wav",
    },
    lightBox: {
      press: "/clues/light_box/audio/light_box_press.mp3",
      solved: "/clues/light_box/audio/light_box_solved.mp3",
    },
    puzzleBox: {
      tileMoved: "/clues/puzzle_box/audio/puzzle_box_tile_moved.wav",
      completed: "/clues/puzzle_box/audio/puzzle_box_completed.wav",
    },
  });

  function deepFreeze(node) {
    for (const child of Object.values(node)) {
      if (typeof child === "object") deepFreeze(child);
    }
    return Object.freeze(node);
  }

  // Every sound in the LIBRARY, however deeply its groups are nested.
  function leaves(node) {
    return typeof node === "string" ? [node] : Object.values(node).flatMap(leaves);
  }

  const known = new Set(leaves(LIBRARY));

  function isKnown(sound) {
    if (known.has(sound)) return true;
    console.error("Not a sound from Sounds.LIBRARY:", sound);
    return false;
  }

  /* Sounds are off until the switch is turned on, and the choice is remembered.
     The key is new on purpose: the one it replaced (clue-helper.mute) stored the
     opposite meaning, so reading it back would flip anyone's saved choice. */
  const STORAGE_KEY = "clue-helper.sound";
  let enabled = false;
  try {
    enabled = localStorage.getItem(STORAGE_KEY) === "1";
  } catch {}

  const VOLUME = 0.5;

  /* Every sound is levelled to the same loudness, whatever its file was
     mastered at: the files come from different places and differ by 15 dB or
     more. A sound's loudness is the mean power of its 20 ms windows that are
     within GATE_DB of its loudest, so a quiet tail or a gap does not make a
     sound count as softer than it sounds. It is then turned up or down to
     LEVEL_DB -- but never up by more than MAX_BOOST_DB (a nearly silent file
     stays quiet rather than being made all hiss), and never so far that its
     peak would pass full scale. VOLUME then applies to all of them alike.

     Only Web Audio can measure a sound, so a sound played through an element
     (not decoded yet, one that would not decode, or no Web Audio at all)
     plays as its file is. */
  const LEVEL_DB = -20;
  const GATE_DB = 20;
  const WINDOW_SECONDS = 0.02;
  const MAX_BOOST_DB = 12;

  const fromDb = (db) => 10 ** (db / 20);

  // The gain that brings decoded audio to LEVEL_DB: 1 for silence.
  function levelGain(buffer) {
    const channels = [];
    for (let c = 0; c < buffer.numberOfChannels; c++) channels.push(buffer.getChannelData(c));
    const length = buffer.length;
    const size = Math.max(1, Math.round(buffer.sampleRate * WINDOW_SECONDS));
    const powers = [];
    let loudest = 0;
    let peak = 0;
    for (let from = 0; from < length; from += size) {
      const to = Math.min(length, from + size);
      let sum = 0;
      for (const data of channels) {
        for (let i = from; i < to; i++) {
          const sample = data[i];
          sum += sample * sample;
          const magnitude = Math.abs(sample);
          if (magnitude > peak) peak = magnitude;
        }
      }
      const power = sum / ((to - from) * channels.length);
      if (power > loudest) loudest = power;
      powers.push(power);
    }
    if (!(loudest > 0)) return 1;
    const floor = loudest * 10 ** (-GATE_DB / 10);
    const counted = powers.filter((power) => power >= floor);
    const mean = counted.reduce((a, b) => a + b, 0) / counted.length;
    const rms = Math.sqrt(mean);
    return Math.min(fromDb(LEVEL_DB) / rms, fromDb(MAX_BOOST_DB), 1 / peak);
  }

  /* How a sound is played. Where the browser has Web Audio, every sound is
     fetched, decoded and measured once: when sound is turned on, or as the
     page loads if it was left on. Turning sound off keeps them, so turning it
     back on needs nothing loaded again. Each play
     starts a fresh copy of the decoded sound: nothing to load, seek or wait
     for, so taps as fast as a finger can go each make their sound, phones
     included. An <audio> element restarted as quickly drops plays on phones
     (iOS most of all) until the taps stop.

     A play that comes in while its sound is still loading waits for it, a
     matter of milliseconds, rather than going out unlevelled through an
     element. A sound that cannot be loaded plays through an element instead,
     which is also all there is in a browser without Web Audio. */

  let Context = typeof window.AudioContext === "function" ? window.AudioContext
    : typeof window.webkitAudioContext === "function" ? window.webkitAudioContext
    : null;
  if (typeof fetch !== "function") Context = null;

  let context = null;          // one for the page, made when first needed
  let output = null;           // the volume every sound goes through
  const buffers = new Map();   // sound -> its decoded audio
  const trims = new Map();     // sound -> the gain that levels it, into output
  const loading = new Map();   // sound -> the fetch and decode under way
  const failed = new Set();    // sounds Web Audio could not load
  const voices = new Map();    // sound -> the copy of it now playing
  const waiting = new Map();   // sound -> the play waiting for it to load

  function audioContext() {
    if (!context && Context) {
      try {
        context = new Context();
        output = context.createGain();
        output.gain.value = VOLUME;
        output.connect(context.destination);
      } catch {
        context = null;
        Context = null;        // no Web Audio after all: elements from now on
      }
    }
    return context;
  }

  // A page's sound starts suspended until a tap or key, and phones suspend it
  // again when the page is put away; the next one wakes it.
  function wake() {
    if (context && context.state !== "running") {
      const woken = context.resume();
      if (woken) woken.catch(() => {});
    }
  }

  // Old Safari returns nothing from decodeAudioData and only calls back.
  function decode(data) {
    return new Promise((resolve, reject) => {
      const decoded = context.decodeAudioData(data, resolve, reject);
      if (decoded && typeof decoded.then === "function") decoded.then(resolve, reject);
    });
  }

  function load(sound) {
    if (!audioContext() || buffers.has(sound) || loading.has(sound) || failed.has(sound)) return;
    const job = fetch(sound)
      .then((response) => {
        if (!response.ok) throw new Error("HTTP " + response.status);
        return response.arrayBuffer();
      })
      .then(decode)
      .then((buffer) => {
        const trim = context.createGain();
        trim.gain.value = levelGain(buffer);
        trim.connect(output);
        trims.set(sound, trim);
        buffers.set(sound, buffer);
      })
      .catch(() => failed.add(sound))
      .finally(() => loading.delete(sound));
    loading.set(sound, job);
  }

  function preload() {
    for (const sound of known) load(sound);
  }

  function silence(sound) {
    waiting.delete(sound);
    const voice = voices.get(sound);
    if (!voice) return;
    voices.delete(sound);
    try {
      voice.stop();
    } catch {}
  }

  function playDecoded(sound, buffer) {
    silence(sound);            // a repeat cuts the last one off
    const voice = context.createBufferSource();
    voice.buffer = buffer;
    voice.connect(trims.get(sound));
    voice.onended = () => {
      if (voices.get(sound) === voice) voices.delete(sound);
    };
    voice.start(0);
    voices.set(sound, voice);
  }

  const players = new Map();   // one Audio element per sound, reused

  function player(sound) {
    let source = players.get(sound);
    // One that failed to load stays failed, so it is replaced.
    if (!source || source.error) {
      source = new Audio(sound);
      source.preload = "auto";
      source.volume = VOLUME;
      players.set(sound, source);
    }
    return source;
  }

  function rewind(source) {
    source.pause();
    source.currentTime = 0;
  }

  function playElement(sound) {
    const source = player(sound);
    rewind(source);
    const started = source.play();
    if (started) started.catch(() => {});
  }

  /* Asking for a sound that is still playing cuts it off and starts it again, so
     fast repeats never pile up. Different sounds may overlap. */
  function play(sound) {
    if (!isKnown(sound) || !enabled) return;
    if (audioContext()) {
      wake();
      const buffer = buffers.get(sound);
      if (buffer) {
        playDecoded(sound, buffer);
        return;
      }
      load(sound);
      const job = loading.get(sound);
      if (job) {
        playOnceLoaded(sound, job);
        return;
      }
    }
    playElement(sound);
  }

  /* Only the latest ask waits: asking again, stopping the sound or turning
     sound off while it loads takes the earlier one back. */
  function playOnceLoaded(sound, job) {
    const ticket = {};
    waiting.set(sound, ticket);
    job.then(() => {
      if (waiting.get(sound) !== ticket) return;
      waiting.delete(sound);
      if (!enabled) return;
      const buffer = buffers.get(sound);
      if (buffer) playDecoded(sound, buffer);
      else playElement(sound);             // it would not load after all
    });
  }

  function stop(sound) {
    if (!isKnown(sound)) return;
    silence(sound);
    const source = players.get(sound);
    if (source) rewind(source);
  }

  function stopAll() {
    waiting.clear();
    for (const sound of [...voices.keys()]) silence(sound);
    for (const source of players.values()) rewind(source);
  }

  function setEnabled(on) {
    enabled = Boolean(on);
    if (enabled) preload();    // only what is not loaded already
    else stopAll();            // what is loaded stays loaded
    try {
      localStorage.setItem(STORAGE_KEY, enabled ? "1" : "0");
    } catch {}
  }

  window.Sounds = Object.freeze({
    LIBRARY,
    play,
    stop,
    stopAll,
    setEnabled,
    get enabled() { return enabled; },
  });

  // Sound left on last time is loaded now, ready for the first tap.
  if (enabled) preload();

  if (typeof document === "undefined") return;

  // The switch starts where the remembered choice left it, not where the
  // markup does.
  const toggle = document.getElementById("sound");
  if (toggle) {
    toggle.checked = enabled;
    toggle.addEventListener("change", (event) => setEnabled(event.target.checked));
  }

  /* Wakes the page's sound at the start of every tap or key, before the
     button it lands on asks for a sound, so that sound is not the one lost
     to waking it. The first also plays a moment of silence, which is what
     older iPhones take as leave to play at all. */
  let unlocked = false;
  function unlock() {
    if (!enabled || !context) return;
    wake();
    if (unlocked) return;
    unlocked = true;
    try {
      const hush = context.createBufferSource();
      hush.buffer = context.createBuffer(1, 1, 22050);
      hush.connect(context.destination);
      hush.start(0);
    } catch {}
  }
  if (typeof document.addEventListener === "function") {
    for (const type of ["pointerdown", "touchend", "keydown"]) {
      document.addEventListener(type, unlock, { capture: true, passive: true });
    }
  }
})();
