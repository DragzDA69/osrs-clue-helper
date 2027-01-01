"use strict";

/* The sound library: everything about sound is defined here and nowhere else.
 *
 * A tool picks a sound from Sounds.LIBRARY, a directory of every file in
 * docs/audio/, and hands it to Sounds.play():
 *
 *     Sounds.play(Sounds.LIBRARY.shared.boardReset);
 *
 * Which file a name stands for, how it plays, and whether sound is on at all
 * (the Enable Sounds switch) are this file's business. It loads before app.js.
 */

(function () {
  /* Grouped by the feature that owns each sound; `shared` is for any of them. */
  const LIBRARY = deepFreeze({
    shared: {
      buttonSelected: "/audio/btn_selected.wav",
      buttonDeselected: "/audio/btn_deselected.wav",
      boardReset: "/audio/board_reset.wav",
    },
    lightBox: {
      press: "/audio/light_box_press.mp3",
      solved: "/audio/light_box_solved.mp3",
    },
    puzzleBox: {
      tileMoved: "/audio/puzzle_box_tile_moved.wav",
      completed: "/audio/puzzle_box_completed.wav",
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

  const players = new Map();   // one Audio element per sound, reused

  function player(sound) {
    let source = players.get(sound);
    // One that failed to load stays failed, so it is replaced.
    if (!source || source.error) {
      source = new Audio(sound);
      source.preload = "auto";
      source.volume = 0.5;
      players.set(sound, source);
    }
    return source;
  }

  function rewind(source) {
    source.pause();
    source.currentTime = 0;
  }

  /* Asking for a sound that is still playing cuts it off and starts it again, so
     fast repeats never pile up. Different sounds may overlap. */
  function play(sound) {
    if (!isKnown(sound) || !enabled) return;
    const source = player(sound);
    rewind(source);
    const started = source.play();
    if (started) started.catch(() => {});
  }

  function stop(sound) {
    if (!isKnown(sound)) return;
    const source = players.get(sound);
    if (source) rewind(source);
  }

  function stopAll() {
    for (const source of players.values()) rewind(source);
  }

  function setEnabled(on) {
    enabled = Boolean(on);
    if (!enabled) stopAll();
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

  // The switch starts where the remembered choice left it, not where the
  // markup does.
  const toggle = typeof document === "undefined" ? null : document.getElementById("sound");
  if (toggle) {
    toggle.checked = enabled;
    toggle.addEventListener("change", (event) => setEnabled(event.target.checked));
  }
})();
