# Reorganize into per-clue folders: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.
> On approval, copy this file to `docs/superpowers/plans/2026-12-31-clue-folders.md`, next to the puzzle-box plan.

## Context

Today one clue's files are spread across `docs/images/<clue>/`, `docs/audio/`, `steps/<clue>_steps.json`, `solvers/` and `web/offline/`. The user wants every feature in one folder, `clues/<clue>/{images,solvers,audio}` plus `steps.json`, with a folder set up for every clue, including those not built yet. **Behaviour must not change.** Sounds still all load together when the user turns sound on: the `Sounds.LIBRARY` logic in `web/sounds.js` stays as it is, and only its routes change.

**Tech Stack:** Python 3 stdlib server + pytest; vanilla JS, with node tests run through pytest (`tests/test_js.py`, `conftest.node`).

**Spec:** `c:/temp/claude_directions.txt`, plus the user's answers on 2026-12-31:
- Shared assets (buttons, font, app icons, shared sounds) → `clues/shared/{images,audio}`.
- The offline JS solver twins (`web/offline/*.js`) move to `clues/<clue>/solvers/` beside their Python twins. The UI scripts stay in `web/tools/`.
- Asset URLs **mirror the repo path**: `/clues/light_box/images/light_on.png`.
- `.gitkeep` goes in each empty folder. There is no placeholder `steps.json`: only clues with real step data get one.

## Global Constraints

- **No `git commit` / `git push`.** Leave everything uncommitted. Use `git mv` for moves so history follows; that stages the renames but commits nothing. Each task ends with a "leave uncommitted" step instead of a commit.
- Never hand-edit or rebuild the root `index.html`. Build only with `python build_standalone.py --out <scratch path>`.
- Never start or stop `server.py`; the user runs it.
- Clue folder name = tool id with `-` → `_` (`falo-the-bard` → `falo_the_bard`). The 9 clues: `light_box, puzzle_box, anagram, coordinates, cryptic_clue, falo_the_bard, emote_clue, sherlock, hot_cold`, plus `shared` (which has only `images/` and `audio/`).
- File names inside the folders keep their current names (`light_box_press.mp3`, `light-box.js`, `puzzle_box_vision.py`).
- Out of scope: `comparison.js` stays at the root. In `solvers/` the build would inline it as an offline solver. `tests/fixtures/`, `tools/`, `screenshots/`, `docs/superpowers/` and the historical plan docs stay untouched.

## Target layout

```
clues/
  __init__.py                 the solver registry (was solvers/__init__.py)
  shared/images/              app_icon.png, clue_scroll_(master).png, buttons/, font/
  shared/audio/               btn_selected.wav, btn_deselected.wav, board_reset.wav
  light_box/  __init__.py  images/(7 png)  audio/(press, solved)  solvers/{__init__.py, light_box.py, light-box.js}
  puzzle_box/ __init__.py  images/(8 png)  audio/(tile_moved, completed)
              solvers/{__init__.py, puzzle_box.py, puzzle_box_recognize.py, puzzle_box_vision.py, puzzle-box.js, puzzle-box-recognize.js}
  anagram/        images/empty_scroll.png  audio/.gitkeep  solvers/.gitkeep  steps.json
  coordinates/    images/sextant.png       audio/.gitkeep  solvers/.gitkeep  steps.json
  cryptic_clue/   images/cake_of_guidance.png  …           steps.json
  emote_clue/     images/mime.png          …               steps.json  (from emote_clues_steps.json)
  falo_the_bard/  images/{falo_the_bard,music_cape}.png  … steps.json
  hot_cold/       images/strange_device.png  …             steps.json
  sherlock/       images/{sherlock,kandarin_headgear}.png … steps.json
```
`empty_scroll.png` goes to `anagram/` because the anagram icon is its only user. After the move `docs/` holds only `superpowers/`. `docs/images`, `docs/audio`, `steps/`, `solvers/` and `web/offline/` are gone, `__pycache__` included.

## Review Focus

1. **A stale old-style route** (`"/images/…"`, `"/audio/…"`) left in CSS/JS/ui.py. The new build check only looks for `/clues/…`, so the old route would ship as a broken image with no error. → `test_no_old_style_routes_remain` (Task 1).
2. **Serving non-assets.** Because routes are now repo paths, `GET /clues/light_box/solvers/light_box.py` or `/clues/anagram/steps.json` must still 404. → `test_only_images_and_audio_are_served` (Task 1).
3. **A leftover `solvers/` folder holding only `__pycache__`.** Python imports it as an empty namespace package, so `import solvers` would silently still work. → `test_old_locations_are_gone` grows per task.
4. **Restart (Ctrl+R) reload order** under the new dotted names: solver modules reload before the `clues` package. → the updated `test_restart_reloads_solver_modules_before_the_package` (Task 2).
5. **Two offline scripts with the same file name** in different clue folders. The node fixture and the build look them up by name. → `test_offline_script_names_are_unique` (Task 3).

---

### Task 0: Baseline

- [ ] Run `python -m pytest -q` and record the pass/skip counts.
- [ ] Run `python build_standalone.py --out "<scratchpad>/before.html"`. This is the reference for the byte-diff in Task 4.

### Task 1: Folder skeleton, assets, steps and routes

**Files:**
- Create: `tests/test_layout.py`, and `.gitkeep` in each empty `images|solvers|audio` folder
- Move (`git mv`): everything under `docs/images/**`, `docs/audio/*` and `steps/*.json`, per the Target layout
- Modify: `ui.py`, `web/style.css`, `web/sounds.js`, `build_standalone.py`, `solvers/puzzle_box_vision.py` (sprite loading only), `tests/synthetic.py`, `tests/test_puzzle_box_recognize_parity.py` (lines ~191, 204, 314), `tests/test_sounds.py`, `tools/make_glyphs.py` (`SHEET_DIR`), `tools/osrs_buttons.py` (`ART`), `README.md:2`

**Interfaces — Produces (ui.py):**
- `CLUES: Path = HERE / "clues"` (replaces `DOCS`)
- `ASSET_FOLDERS = ("images", "audio")`
- `assets() -> dict[str, Path]`: every file under `clues/*/images/**` or `clues/*/audio/**` with a suffix in `ASSET_TYPES`, keyed by `"/" + path.relative_to(HERE).as_posix()`
- `asset_path(route: str) -> Path`: returns `HERE / route.lstrip("/")`. This is the one place that encodes "a route is a repo path".

- [ ] **Step 1: Write `tests/test_layout.py` (failing)**

```python
FEATURES = sorted(t["id"].replace("-", "_") for t in ui.TOOLS)
OLD = ["docs/images", "docs/audio", "steps"]          # Task 2 adds "solvers", Task 3 "web/offline"

def test_every_clue_has_its_folders():       # images, solvers, audio for all 9; shared has images, audio
def test_no_folder_is_empty():                # every clues/*/* dir has at least one entry (.gitkeep counts)
def test_steps_live_with_their_clue():
    assert sorted(p.parent.name for p in CLUES.glob("*/steps.json")) == [
        "anagram", "coordinates", "cryptic_clue", "emote_clue", "falo_the_bard", "hot_cold", "sherlock"]
def test_old_locations_are_gone():            # not (ROOT / old).exists() for old in OLD
def test_asset_routes_are_repo_paths():       # for route, path in ui.assets(): path == ui.asset_path(route) == ROOT / route[1:]
                                              # and path.relative_to(CLUES).parts[1] in ("images", "audio")
def test_only_images_and_audio_are_served():
    clue_routes = [r for r in server.build_static() if r.startswith("/clues/")]   # /app.js etc. are legit
    assert clue_routes and not any(r.endswith((".py", ".js", ".json")) for r in clue_routes)
    assert "/clues/light_box/images/light_on.png" in server.build_static()
    assert "/images/light_box/light_on.png" not in server.build_static()
def test_no_old_style_routes_remain():        # regex r"[\"'(]/(?:images|audio)/" finds nothing in
                                              # web/**/*.{js,css,html}, ui.py and clues/**/*.js
def test_build_flags_unknown_clue_route():
    assert build_standalone.check_assets('url("/clues/light_box/images/nope.png")') == ["/clues/light_box/images/nope.png"]
```

- [ ] **Step 2:** Run `python -m pytest tests/test_layout.py -q`. Expected: FAIL, because `clues/` does not exist.
- [ ] **Step 3: Move and create files.** `git mv` each file to its Target-layout spot. Rename `steps/<x>_steps.json` to `clues/<x>/steps.json`, and `emote_clues_steps.json` to `emote_clue/steps.json`. Add a `.gitkeep` in each empty folder. Remove `docs/images`, `docs/audio` and `steps/` once they are empty.
- [ ] **Step 4: Update routes.**
  - `ui.py`: `APP_ICON`, `APP_ICON_MOBILE`, each `TOOLS[*].icon`, and the `PUZZLE_BOXES` sprite pattern → `/clues/...`
  - `style.css`: 10 `url(...)`
  - `sounds.js`: 7 `LIBRARY` entries, plus the header comment (`docs/audio/` → `clues/*/audio/`)
  - `build_standalone.py`: `ASSET_REFERENCE` becomes `r"/clues/[\w()./-]+?(?:<suffixes>)"`. Also update the `BANNER` and docstring (`clues/*` sprites and sounds) and the fail message ("Nothing under clues/ answers to").
  - `puzzle_box_vision.load_references`, `tests/synthetic.py` (`SPRITES`) and the two parity-test sprite opens → `ui.asset_path(...)` / `ui.CLUES / "puzzle_box" / "images"`
  - The parity test at line 314 asserts `"/clues/" not in source`.
  - `test_sounds.py`: `ROUTE = r'"(/clues/[^"]+?/audio/[^"]+)"'`. Compare library routes with `sorted(r for r in ui.assets() if "/audio/" in r)`. The standalone check asserts `'"/clues/' not in page`. Update the docstring.
  - Tools: `SHEET_DIR = ROOT / "clues" / "shared" / "images" / "font"` and `ART = ROOT / "clues" / "shared" / "images" / "buttons"`.
  - README: `clues/shared/images/clue_scroll_%28master%29.png`.
- [ ] **Step 5:** Run `python -m pytest -q`. Expected: all pass, with the same counts as Task 0 plus the new layout tests.
- [ ] **Step 6:** Leave the changes uncommitted.

### Task 2: Python solvers into `clues/` as a package

**Files:**
- Move (`git mv`): `solvers/__init__.py` → `clues/__init__.py`; `solvers/light_box.py` → `clues/light_box/solvers/`; `solvers/puzzle_box*.py` (3) → `clues/puzzle_box/solvers/`
- Create: empty `__init__.py` in `clues/light_box/`, `clues/light_box/solvers/`, `clues/puzzle_box/` and `clues/puzzle_box/solvers/`. Delete the `.gitkeep` in those two `solvers/` folders.
- Modify: `server.py` (`import clues`, plus `clues.reload/max_body/run` and the docstring), `clues/puzzle_box/solvers/puzzle_box_vision.py` (drop `ROOT`, fix the import), the test modules that `import solvers` / `from solvers.puzzle_box …` (`boards.py`, `test_js.py`, `test_puzzle_box_api.py`, `_parity.py`, `_recognize_parity.py`, `_solver.py`, `_vision.py`, `test_synthetic.py`, and the `conftest.py` docstring), `tools/puzzle_box_accuracy.py`, and the comments that name `solvers/…` in the web JS files

**Interfaces — Produces:** the `clues` package keeps the registry API unchanged: `get(tool)`, `run(tool, request) -> dict`, `max_body(tool, default) -> int`, `reload()`. It has:
```python
MODULES = {
    "light-box": "light_box.solvers.light_box",
    "puzzle-box": "puzzle_box.solvers.puzzle_box",
    "puzzle-box-recognize": "puzzle_box.solvers.puzzle_box_recognize",
}
```
`get` still imports `__name__ + "." + MODULES[tool]`. Full module paths look like `clues.puzzle_box.solvers.puzzle_box`, and vision imports `from clues.puzzle_box.solvers.puzzle_box import is_solvable`.

- [ ] **Step 1: Update the tests first.** Add `"solvers"` to `OLD` in `test_layout.py`. In `test_puzzle_box_api.py::test_restart_reloads_solver_modules_before_the_package`, assert `"clues.puzzle_box.solvers.puzzle_box" in calls` and `calls.index("ui") < calls.index("clues.puzzle_box.solvers.puzzle_box") < calls.index("clues")`. Switch every test import to `clues` / `clues.puzzle_box.solvers.puzzle_box`.
- [ ] **Step 2:** Run `python -m pytest -q`. Expected: FAIL with `ModuleNotFoundError: clues...`
- [ ] **Step 3:** Do the moves and edits listed above. Update the registry docstring's "Adding a tool" note to name `clues/<clue>/solvers/`. Delete the leftover `solvers/` folder, `__pycache__` included.
- [ ] **Step 4:** Run `python -m pytest -q`. Expected: all pass.
- [ ] **Step 5:** Leave the changes uncommitted.

### Task 3: Offline JS solvers beside their Python twins

**Files:**
- Move (`git mv`): `web/offline/light-box.js` → `clues/light_box/solvers/`; `web/offline/puzzle-box.js` and `puzzle-box-recognize.js` → `clues/puzzle_box/solvers/`
- Modify: `ui.py`, `build_standalone.py` (drop `OFFLINE_DIR`, read through `ui.offline_scripts()`, update the banner line), `tests/conftest.py` (`_node_runner` reads `ui.offline_script(script)`), `tests/test_puzzle_box_recognize_parity.py:304`, `tests/test_sounds.py` (add `ui.offline_scripts()` to the ban scan), `tests/test_layout.py`, and the header comments of the moved files and of `tests/js/run_offline.mjs`

**Interfaces — Produces (ui.py):**
- `offline_scripts() -> list[Path]`: `CLUES.glob("*/solvers/*.js")`, sorted by **file name**. That keeps the inlining order identical to today's (`light-box`, `puzzle-box-recognize`, `puzzle-box`).
- `offline_script(name: str) -> Path`: the one with that file name; raises `KeyError` if none.

- [ ] **Step 1:** Add `"web/offline"` to `OLD`, add `test_offline_script_names_are_unique` (names of `ui.offline_scripts()` have no duplicates), and add `test_offline_scripts_found` (`[p.name for p in ui.offline_scripts()] == ["light-box.js", "puzzle-box-recognize.js", "puzzle-box.js"]`). Run them; expected FAIL.
- [ ] **Step 2:** Do the moves and edits. Delete the empty `web/offline/` folder.
- [ ] **Step 3:** Run `python -m pytest -q`. Expected: all pass, and the node-backed parity tests actually run (not skipped).
- [ ] **Step 4:** Leave the changes uncommitted.

### Task 4: Hooks, docs, end-to-end check

**Files:** `.githooks/pre-commit` (the case pattern becomes `*web/*|*clues/*|*ui.py*|*index.html*|*build_standalone.py*`), `DEVELOPMENT.md` (the 21 references to `docs/images|docs/audio|solvers/|web/offline|/images/|/audio/`: the "How it fits together" tree, the "Adding a tool" steps (1 = sprites in `clues/<clue>/images/`, served at `/clues/<clue>/images/...`; 4 = `clues/<clue>/solvers/<id>.py` + `MODULES`; 5 = JS twin in `clues/<clue>/solvers/<id>.js`), the sound section (`clues/*/audio/`, and `clues/shared/audio/` for shared sounds), and the build section). Also update the server.py docstring line "serves web/ and docs/" → "web/ and clues/".

- [ ] **Step 1:** Make the edits. Then grep `DEVELOPMENT.md README.md server.py build_standalone.py ui.py web clues tests tools` for `docs/images|docs/audio|web/offline|"/images/|"/audio/|from solvers|import solvers`. Expected: no hits.
- [ ] **Step 2: Byte-diff the standalone build.** Run `python build_standalone.py --out "<scratchpad>/after.html"`, then `diff <(tr -d '\r' < before.html) <(tr -d '\r' < after.html)`. Expected: **only the BANNER comment lines differ**, because every route becomes the same data URI and the offline scripts are inlined in the same order. Any other difference is a regression.
- [ ] **Step 3:** Run `python -m pytest -q`. Expected: the Task 0 counts + the new layout tests, all passing, nothing newly skipped.
- [ ] **Step 4:** Run `git status`. Expected: renames (R) for every moved file and new files under `clues/` (`__init__.py`s, `.gitkeep`s). The old folders (`docs/images`, `docs/audio`, `steps`, `solvers`, `web/offline`) must not exist on disk. The root `index.html` is untouched.
- [ ] **Step 5:** Leave everything uncommitted and tell the user. Also say: the root `index.html` is stale until their next server restart or the pre-commit hook rebuilds it, and a phone check of sounds and sprites is worthwhile after their restart.

## Execution

I recommend **Native** execution (I implement every task in this session, then one fresh reviewer checks the branch). The 4 tasks are mechanical moves that depend closely on each other's paths, and the banner-only byte-diff plus the full suite catch any slip, so a fresh subagent and reviewer per task would mostly cost context.

## Verification (end to end)

- The full `python -m pytest -q` suite passes, node tests included (node v25 is on PATH).
- The standalone build differs from the baseline only in its banner (Task 4 Step 2). That proves every sprite and sound still resolves and the page is otherwise byte-identical.
- The user restarts `server.py` (Ctrl+R): the home icons and Light Box sprites load, and Enable Sounds plays the button, light-box and puzzle-box sounds.
