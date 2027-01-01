# Puzzle Box Solver Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a Puzzle Box tool that reads a phone screenshot of an OSRS 5x5 sliding puzzle, lets the user correct the reading, solves it, and walks them through every move on the real puzzle artwork.

**Architecture:** This follows the twin pattern the Light Box already uses. Each piece of logic exists twice: in Python under `solvers/`, which the local `server.py` calls through `/api/solve/<id>`, and in JS under `web/offline/`, which the GitHub Pages / standalone `index.html` calls. Phones use the GitHub Pages build, so the JS twins are what phone users run. Both twins implement one algorithm with the same constants, and parity tests run them against each other. Recognition does not use OpenCV, because it has to run in a plain browser: it finds the grid with a brown-line lattice search, then matches tiles against the 7 solved sprites in `docs/images/puzzle_box/`.

**Tech Stack:** Python 3.14 (solver: standard library only; recognition: numpy, scipy, Pillow), plain browser JS (no framework, no npm packages), pytest, and Node 25 for running the JS twins in tests.

**Spec:** `C:\Development\My Projects\puzzle_box_plan.txt` (copy it to `docs/superpowers/specs/puzzle_box_plan.txt` and this plan to `docs/superpowers/plans/2026-12-31-puzzle-box-solver.md` as the first execution step).

## Context

The spec asks for a self-hosted screenshot-to-solution Puzzle Box solver. Phase 0 (inspecting the repo) is done:

- **Frontend:** vanilla JS. `web/app.js` holds the hash router, `registerTool`, `solve()`, `confirmAction`, `osrsButton` and `osrsChip`. Each tool lives in its own `web/tools/<id>.js`. Every string comes from `ui.py` VALUES through `{{key}}` placeholders.
- **Backend:** a standard-library `http.server` in `server.py`, bound to 127.0.0.1. `POST /api/solve/<tool>` goes to `solvers.run(tool, req)`. The response is `{"ok": true, ...}`, or `{"ok": false, "error"}` when the solver raises a `ValueError`. The request body is capped at `MAX_BODY = 256 KiB`.
- **Light Box:** `solvers/light_box.py`, its twin `web/offline/light-box.js`, and the UI `web/tools/light-box.js`. None of these files change.
- **Build/deploy:** `build_standalone.py` inlines everything, including the `/images/...` routes the page mentions, into `index.html`, which GitHub Pages serves. The `pre-commit` hook rebuilds it.
- **Tests:** none exist yet, so this plan adds pytest. numpy, scipy, pytest and OpenCV are not installed; Pillow 12.3 and Node 25 are.

**Decision (agreed with you):** recognition and solving run as browser JS twins plus Python twins. OpenCV is not used anywhere.

**Deliberate deviations from the spec**, so you can veto them in review:
- **Endpoints.** These are `/api/solve/puzzle-box` and `/api/solve/puzzle-box-recognize`, the repo's existing convention, in place of `/api/puzzlebox/*`. The optional `/process` endpoint is not built: the page calls recognize and then solve.
- **Response key.** `ok` stands in for `success`.
- **Page title.** It stays "Puzzle Box", matching "Light Box", not "Puzzle Box Solver".
- **Frontend tests.** The pure model (navigation, correction, reset) is unit-tested with `node --test`. The DOM, upload flow and mobile layout are checked by hand in Tasks 6 and 11, because a browser-automation dependency (Playwright) is not added.
- **Perspective correction.** None. Screenshots have no perspective, and photos of a screen go through Crop by hand.

**Real fixtures:** `C:\Development\My Projects\clue_puzzle_examples.jpg` (651x431). The top row holds three scrambled boards (Zulrah, Gnome Child, Cerberus) and the bottom row the same three solved. No full-screen mobile screenshots exist, so full-screen accuracy stays **unverified**. The final report must say so.

## Global Constraints

- No `git commit` and no `git push`. Leave every change uncommitted for review (from your CLAUDE.md).
- Do not modify `solvers/light_box.py`, `web/tools/light-box.js`, `web/offline/light-box.js` or `comparison.js`.
- Never hand-edit `index.html`. Verify the build with `python build_standalone.py --out <scratchpad>/index.html`.
- Every user-facing string lives in `ui.py` VALUES under a `pb_` prefix. The puzzle list lives once, in `ui.PUZZLE_BOXES`.
- Positions are zero-based, row-major, 0–24. Tile 0 is the empty space. Solved = `[1..24, 0]`.
- A step's `direction` is the direction **the tile** moves: one of `"up"`, `"down"`, `"left"`, `"right"`.
- Responses follow the repo convention, not the spec's literal key: `ok` stands in for the spec's `success`. Anything the user can fix raises `ValueError`, which becomes `{"ok": false, "error": msg}`.
- A partial solution never comes back with `ok: true`. Every solution is replayed before it is returned.
- Python and JS twins give identical output for identical input. Floats match within 1e-9.
- `solvers/puzzle_box.py` uses the standard library only. The recognition modules may import only numpy, scipy and Pillow, and they import them lazily, so `server.py` and the Light Box still run without them.
- Screenshots are never written to disk or `localStorage`. The page keeps the image in memory only.
- No UI framework and no npm dependencies. Node is used for tests only.

## Review Focus

1. **Full-screen mobile screenshot with brown OSRS interface panels around the puzzle.** The detector must find the puzzle, or answer "couldn't find a puzzle, crop it by hand". It must never return a confidently wrong board. The test is `test_decoy_brown_grid_ignored` / `test_no_puzzle_not_found` (Task 8).
2. **A misread that yields an unsolvable board (one swapped pair).** The board must come back exactly as read, marked unsolvable, with a warning. It is not auto-fixed and the solve is blocked. Tests: `test_unsolvable_reading_reported_not_fixed` (Task 8) and `problems().solvable === false` (Task 5).
3. **Walkthrough edges: Prev at move 0, Next past the last move, and "my board doesn't match" partway through.** Navigation stops at the ends, and re-solving starts from the board at the current step. Tests: `walkthrough clamps`, `boardAt matches replay` (Task 5).
4. **iPhone photo-library formats: HEIC, EXIF-rotated JPEG, a 48 MP photo.** HEIC and oversized images get a clear "unsupported or too large" message, and a rotated JPEG reads the same as an upright one. Tests: `test_exif_rotated_jpeg`, `test_heic_rejected`, `test_pixel_limit` (Task 9).
5. **A puzzle cut off at the image edge (frame missing) or very small (~110 px).** The puzzle is still read when all 6×6 lattice lines are visible. Otherwise any wrong cell is flagged uncertain. Tests: `test_edge_cropped_frame`, `test_small_puzzle_correct_or_flagged` (Task 8).

---

## File Structure

| File | Responsibility |
|---|---|
| `solvers/puzzle_box.py` | Validation, solvability check, staged solver, step generation, replay. `solve(request)` for id `puzzle-box`. |
| `solvers/puzzle_box_vision.py` | Pure recognition on an RGB numpy array: downscale, lattice search, cell features, blank detection, tile assignment, confidence. |
| `solvers/puzzle_box_recognize.py` | `solve(request)` for id `puzzle-box-recognize`: decodes and validates the uploaded image, then calls the vision code. `MAX_REQUEST_BYTES`. |
| `solvers/__init__.py` | Register both ids. Adds `max_body(tool, default)`. |
| `server.py` | Uses `solvers.max_body` in place of the flat `MAX_BODY` check. |
| `ui.py` | `PUZZLE_BOXES`, `PUZZLE_BOX_SPRITE`, the `puzzle_boxes_json` value, and the `pb_*` strings. |
| `web/offline/puzzle-box.js` | JS solver twin, `LOCAL_SOLVERS["puzzle-box"]`. |
| `web/offline/puzzle-box-recognize.js` | JS recognition twin, `LOCAL_SOLVERS["puzzle-box-recognize"]`, plus `window.PuzzleBoxVision`. |
| `web/tools/puzzle-box-model.js` | Pure UI logic, `window.PuzzleBoxModel`: board checks, swap, walkthrough cursor, sprite geometry. |
| `web/tools/puzzle-box.js` | The tool UI: Upload, Crop, Verify and Solution screens. |
| `web/style.css` | `.puzzlebox*` styles, appended. |
| `requirements.txt` / `requirements-dev.txt` | numpy, scipy, Pillow / plus pytest. |
| `pytest.ini`, `tests/conftest.py` | Test root, `sys.path`, and a `node` fixture. |
| `tests/js/run_offline.mjs` | Loads one `web/offline/*.js` file under a `window` shim, reads JSON from stdin and prints the twin's JSON answer. |
| `tests/js/puzzle-box-model.test.mjs` | `node --test` unit tests for the model. |
| `tests/synthetic.py` | Builds labelled synthetic screenshots from the sprites (Pillow). |
| `tests/fixtures/puzzle_box/real/` | The crops from the example image, plus `truth.json`. |
| `tests/test_puzzle_box_*.py` | Solver, parity, vision, API and JS-runner tests. |
| `tools/puzzle_box_accuracy.py` | Prints measured recognition accuracy, real and synthetic reported separately. |

---

### Task 1: Board validation and solvability

**Files:**
- Create: `solvers/puzzle_box.py`, `requirements.txt` (`numpy`, `scipy`, `Pillow`), `requirements-dev.txt` (`-r requirements.txt`, `pytest`), `pytest.ini` (`testpaths = tests`), `tests/conftest.py` (inserts the repo root on `sys.path`), `tests/test_puzzle_box_solver.py`

**Interfaces:**
- Produces: `SIZE = 5`, `SOLVED: tuple[int, ...] = (1, …, 24, 0)`, `parse_board(value) -> tuple[int, ...]` (raises `ValueError`), `is_solvable(board) -> bool`

- [ ] **Step 1: Install dev dependencies.** Run `python -m pip install -r requirements-dev.txt` and confirm `python -m pytest --version` prints a version.
- [ ] **Step 2: Write the failing tests**

```python
def test_parse_rejects_wrong_length():      # [] , 24 items, 26 items -> ValueError matching "25"
def test_parse_rejects_non_integers():      # "x", 1.5, True, None in a cell -> ValueError
def test_parse_rejects_duplicates():        # two 7s -> ValueError whose message names 7
def test_parse_rejects_missing():           # 25 swapped for 0 duplicate -> message names the missing tile
def test_parse_rejects_out_of_range():      # 25 or -1 present -> ValueError
def test_solved_is_solvable():              assert is_solvable(SOLVED)
def test_single_swap_unsolvable():          # SOLVED with tiles 1 and 2 swapped -> False
def test_one_slide_solvable():              # blank swapped with tile 24 -> True
```

- [ ] **Step 3: Run `python -m pytest tests/test_puzzle_box_solver.py -v`.** It should fail with `ModuleNotFoundError: solvers.puzzle_box`.
- [ ] **Step 4: Implement `parse_board` and `is_solvable`.** The width is odd, so a board is solvable if and only if the inversion count over the non-zero tiles is even. Error messages are written for the player, e.g. `"Tile 7 appears twice."`.
- [ ] **Step 5: Run the tests.** All PASS.

### Task 2: Staged solver

**Files:**
- Modify: `solvers/puzzle_box.py`
- Test: `tests/test_puzzle_box_solver.py`, plus a helper `tests/boards.py`

**Interfaces:**
- Consumes: `SOLVED`, `is_solvable` (Task 1)
- Produces: `solve_moves(board: tuple[int, ...]) -> list[int]`, a list of **blank** target positions, one per move. Also `class SolverLimitError(ValueError)` and the module constant `MAX_STAGE_STATES = 50_000`. Test helpers: `tests/boards.py: scramble(seed: int, moves: int) -> tuple`, `random_solvable(seed: int) -> tuple`, `apply_blank_moves(board, moves) -> tuple`

**Algorithm.** The signature and tests do not determine it, so it is fixed here. A single routine handles every stage:
`place(board, targets: dict[tile, pos], locked: frozenset[pos]) -> list[int]` runs a BFS. Its state is (the position of each tracked tile, in `targets` order, plus the blank's position). Each move sends the blank to a neighbour that is not locked, tried in the fixed order **up, down, left, right**. If that neighbour holds a tracked tile, the tile takes the blank's old position. Every other tile counts as "don't care". The goal is every tracked tile on its target; the blank can end anywhere. If the visited set grows past `MAX_STAGE_STATES`, raise `SolverLimitError`. An empty frontier with no goal is a bug and raises `RuntimeError`. After each stage, add that stage's targets to `locked`. Tracking two tiles together is what places the last two tiles of a line jointly; it cannot trap itself.

| # | Tiles → positions | Note |
|---|---|---|
| 1–3 | 1→0, 2→1, 3→2 | one at a time |
| 4 | 4→3 and 5→4 | pair |
| 5–7 | 6→5, 7→6, 8→7 | |
| 8 | 9→8 and 10→9 | pair |
| 9 | 11→10 | then columns of rows 2–4 |
| 10 | 16→15 and 21→20 | pair |
| 11 | 12→11 | |
| 12 | 17→16 and 22→21 | pair |
| 13 | 13→12 | |
| 14 | 18→17 and 23→22 | pair |
| 15 | 14→13 and 15→14 | pair (3×2 remainder) |
| 16 | 19→18, 20→19, 24→23 | final 2×2; parity guarantees the goal |

- [ ] **Step 1: Write the failing tests**

```python
def test_solved_board_needs_no_moves():          assert solve_moves(SOLVED) == []
def test_one_move_away():                         # apply_blank_moves(SOLVED,[23]) -> solves in exactly 1 move
def test_several_moves_away():                    # scramble(1, 10) -> replays to SOLVED
@pytest.mark.parametrize("seed", range(100))
def test_random_walk_boards(seed):                # scramble(seed, [1,5,20,100,1000,10000][seed % 6]) -> replays to SOLVED, every move adjacent
def test_blank_in_every_position():               # for p in range(25): a board with the blank at p -> solved
@pytest.mark.parametrize("seed", range(50))
def test_difficult_uniform_scrambles(seed):       # random_solvable(seed) -> solved
def test_deterministic():                         # same board twice -> identical move lists
def test_never_moves_locked_or_diagonal():        # every consecutive blank pair differs by ±1 in the same row, or by ±5
def test_stage_limit(monkeypatch):                # MAX_STAGE_STATES = 10 -> raises SolverLimitError
def test_performance(capsys):                     # 100 random_solvable boards: each < 1.0 s, tracemalloc peak < 50 MB; prints min/median/max moves and time
```

`random_solvable` builds a uniform shuffle seeded by `random.Random(seed)`. If the shuffle comes out unsolvable, it swaps the two highest non-zero tiles to fix parity. This fix is a test helper only.

- [ ] **Step 2: Run the tests.** They FAIL, because `solve_moves` is not defined.
- [ ] **Step 3: Implement `place` and `solve_moves`** using the stage table above. Raise `ValueError("This arrangement can't be solved…")` when `is_solvable` is false.
- [ ] **Step 4: Run `python -m pytest tests/test_puzzle_box_solver.py -v -s`.** All PASS. Record the performance numbers it prints for the final report.

### Task 3: Steps, replay validation, and the `puzzle-box` endpoint

**Files:**
- Modify: `solvers/puzzle_box.py`, `solvers/__init__.py` (add `"puzzle-box": "puzzle_box"` to `MODULES`)
- Test: `tests/test_puzzle_box_solver.py`

**Interfaces:**
- Consumes: `parse_board`, `solve_moves`, `SolverLimitError`
- Produces: `build_steps(board, blank_moves) -> list[dict]`, `replay(board, steps) -> tuple` (raises `RuntimeError` when a step is illegal or the replay does not end solved), and `solve(request) -> dict`:
  - Request: `{"board": [25 ints], "puzzle": optional str}`
  - Response: `{"ok": True, "puzzle": str|None, "totalMoves": int, "steps": [{"step": 1-based, "tile", "from", "to", "direction", "boardBefore": [25], "boardAfter": [25]}], "message": str}`

- [ ] **Step 1: Write the failing tests**

```python
def test_solve_already_solved():   # solve({"board": list(SOLVED)}) == ok True, totalMoves 0, steps [], message "already solved"
def test_step_schema_one_move():   # board with the blank at 23: steps == [{"step":1,"tile":24,"from":24,"to":23,"direction":"left","boardBefore":[...],"boardAfter":list(SOLVED)}]
def test_direction_is_tile_motion():  # a tile at 18 moving into a blank at 23 -> "down"
def test_replay_every_random_board():  # 100 scrambles: replay(board, steps) == SOLVED; each step's boardBefore == previous boardAfter
def test_replay_rejects_tampered():    # drop one step from the middle -> RuntimeError
def test_solve_errors_are_ok_false():  # solvers.run("puzzle-box", {"board":[1]}) raises ValueError ("25"); the unsolvable board's message mentions "can't be solved"
def test_limit_never_partial(monkeypatch):  # MAX_STAGE_STATES=10 -> solve raises SolverLimitError; no steps escape
```

- [ ] **Step 2: Run the tests.** They FAIL.
- [ ] **Step 3: Implement.** `solve` replays its own steps and only returns once the replay passes. `puzzle` must be one of the `ui.PUZZLE_BOXES` ids or None; the solve does not depend on it.
- [ ] **Step 4: Run the tests.** All PASS.

### Task 4: JS solver twin and the parity harness

**Files:**
- Create: `web/offline/puzzle-box.js`, `tests/js/run_offline.mjs`, `tests/test_puzzle_box_parity.py`
- Modify: `tests/conftest.py` (add a `node(script: str, tool: str, payload: dict) -> dict` fixture, which is skipped with a reason if `node` is not on PATH)

**Interfaces:**
- Consumes: the response shape from Task 3
- Produces: `window.LOCAL_SOLVERS["puzzle-box"](request) -> {ok,...}`, which mirrors `solve()`. Errors come back as `{ok:false,error}`, in the style of `light-box.js`. Also `tests/js/run_offline.mjs <offline-file> <tool>`: it sets `globalThis.window = globalThis`, evaluates the file, reads JSON from stdin, awaits `LOCAL_SOLVERS[tool](payload)` and writes JSON to stdout. Offline files contain `{{...}}` placeholders, so the pytest `node` fixture writes `ui.render(text, name)` of the file to `tmp_path`, and the runner loads that rendered copy.

- [ ] **Step 1: Write the failing tests:** `test_js_matches_python[seed]` for 100 `scramble` boards plus 20 `random_solvable` boards. The test asserts `node(...) == solvers.run("puzzle-box", req)` exactly. Also `test_js_errors_match`: for each invalid board from Task 1, both sides report `ok: false` with the same `error` text.
- [ ] **Step 2: Run `python -m pytest tests/test_puzzle_box_parity.py -v`.** It FAILS because the file is missing.
- [ ] **Step 3: Port Tasks 1–3 to JS** with the same stage table, neighbour order, limit and messages. Use integer-encoded BFS state keys for speed.
- [ ] **Step 4: Run the tests.** All PASS.

### Task 5: Puzzle list, strings, and the pure UI model

**Files:**
- Modify: `ui.py`
- Create: `web/tools/puzzle-box-model.js`, `tests/js/puzzle-box-model.test.mjs`, `tests/test_js.py` (runs `node --test tests/js/` against the rendered files and asserts exit code 0)

**Interfaces:**
- Produces, in `ui.py`:
  - `PUZZLE_BOXES = [{"id","title","sprite"}]` for `castle` "Castle", `cerberus` "Cerberus", `gnome_child` "Gnome Child", `tob` "Theatre of Blood", `tree` "Tree", `troll` "Troll", `zulrah` "Zulrah", where sprite = `/images/puzzle_box/puzzle_box_<id>_solved.png`
  - `PUZZLE_BOX_SPRITE = {"width":284,"height":283,"cellX":19,"cellY":18,"pitch":50,"cell":46,"latticeX":16.5,"latticeY":15.5}`
  - VALUES `"puzzle_boxes_json"`, holding both as JSON with `<` escaped, the way `tools_json` does it
- Produces, `window.PuzzleBoxModel` in JS:
  - `SOLVED`
  - `problems(board) -> {duplicates:int[], missing:int[], solvable:bool, ok:bool}`
  - `swap(board,i,j) -> board`
  - `setTile(board,i,tile) -> board`
  - `walkthrough(steps) -> {index, total, board(), current(), next(), prev(), restart(), jump(k), boardAt(k)}`. `index` runs from 0 to `total`, and `board()` is the board before move `index`.
  - `tileStyle(tile, puzzleId, px) -> {backgroundImage, backgroundSize, backgroundPosition}`. Tile n's art sits at sprite cell `((n-1)/5|0, (n-1)%5)`; tile 0 uses cell (4,4).

- [ ] **Step 1: Write the failing node tests:**
  - `problems flags duplicate and missing`
  - `problems flags single-swap unsolvable` (Review Focus 2)
  - `swap is pure`
  - `walkthrough clamps`: `prev()` at 0 stays 0 and `next()` at `total` stays `total` (Review Focus 3)
  - `boardAt matches replay`: for a fixture solution taken from `solvers.run`, `boardAt(k)` equals `steps[k].boardBefore`, and `boardAt(total)` is SOLVED
  - `restart returns to 0`
  - `tileStyle positions tile 7 at cell (1,1)` (expected numbers computed from `PUZZLE_BOX_SPRITE`)
- [ ] **Step 2: Run `python -m pytest tests/test_js.py -v`.** It FAILS.
- [ ] **Step 3: Implement** `ui.py` additions and `puzzle-box-model.js` (`const PB = {{puzzle_boxes_json}};`). Add the `pb_*` VALUES the UI tasks need. Fixed copy: `"pb_move_of": "Move {x} of {y}"`, `"btn_previous": "Previous"`, `"btn_next": "Next"`, `"btn_restart": "Restart"`, `"pb_show_all": "Show All Moves"`, `"pb_upload_new": "Upload New Screenshot"`.
- [ ] **Step 4: Run the tests.** PASS. Then run `python ui.py` and confirm that `puzzle_boxes_json` prints.

### Task 6: Manual entry, Verify screen, and the Solution walkthrough (UI)

**Files:**
- Create: `web/tools/puzzle-box.js`
- Modify: `web/style.css` (append a `.puzzlebox` section)

**Interfaces:**
- Consumes: `PuzzleBoxModel` (Task 5), `solve("puzzle-box", {board, puzzle})` (Tasks 3/4), and `flash`, `confirmAction` from `app.js`
- Produces: `registerTool("puzzle-box", {mount})`, with a screen state `"upload" | "crop" | "verify" | "solution"` (Upload and Crop are filled in by Task 11), and `showVerify(board, puzzleId, recognition|null)`, which Task 11 calls.

Behaviour:
- **Verify** shows a row of 7 puzzle-type thumbnail buttons and the 5×5 board drawn with `tileStyle`, with a small tile-number badge in the corner of each tile. Tapping one tile and then another swaps them. Tapping the selected tile again opens a 25-tile picker that sets that cell. Live `problems()` feedback appears in the status line, and **Solve** is disabled while `!ok`. **Enter board by hand** opens Verify on `SOLVED`.
- **Solution** shows the board with the next tile outlined and an arrow on it pointing in `direction`, the text "Move X of Y", and the buttons Previous, Next, Restart, Show All Moves, Upload New Screenshot, and "Board doesn't match?". Show All Moves opens a list of `n. tile arrow` entries; tapping one jumps to it. "Board doesn't match?" calls `showVerify(walk.board(), puzzle)`. Moves are animated with a CSS `transform` transition of 150 ms, turned off under `prefers-reduced-motion`. The solution is calculated once, and stepping makes no further requests.

- [ ] **Step 1: Implement the Verify and Solution screens and their styles.** Reuse `.primary-btn`, `.secondary-btn`, `.toolactions`, `.dict.pagehint`, and the status-element relocation pattern from `light-box.js`.
- [ ] **Step 2: Run `python server.py`, open `#/puzzle-box`, and check by hand at 390×844 (DevTools device mode) and on desktop:**
  - manual entry → swap two tiles → the unsolvable warning appears and Solve is disabled
  - fix the swap → Solve
  - step to the end → the board is solved
  - Prev, Restart and jump all work
  - "Board doesn't match?" → Verify shows the current board
  - the Light Box page still behaves the same
- [ ] **Step 3: Run `python build_standalone.py --out <scratchpad>/index.html`.** It succeeds. Open that file from disk and repeat the manual-entry → solve check, which exercises the JS twin.

### Task 7: Recognition fixtures (real and synthetic)

**Files:**
- Create: `tests/fixtures/puzzle_box/real/` holding `examples_source.jpg` (a copy of your image), `{zulrah,gnome_child,cerberus}_scrambled.png`, `{zulrah,gnome_child,cerberus}_solved.png` (lossless crops of the JPEG) and `truth.json`; also `tests/synthetic.py`; also `tools/puzzle_box_contact_sheet.py`

**Interfaces:**
- Produces:
  - `truth.json`: `{"<file>": {"puzzle": id, "board": [25], "crop": [x, y, size]}}`. For the solved crops, `board` is SOLVED.
  - `synthetic.render_board(puzzle_id, board, scale, offset=(x, y), canvas=(w, h), jpeg_quality=None, decoys=False, trim_frame=False) -> PIL.Image`, labelled synthetic in its docstring. Each sprite cell `[cellX+50c, +46)` is copied into its scrambled slot over the solved sprite, the result is resized (bilinear), and pasted onto a canvas. With `decoys`, a brown 4×7 grid of 40 px boxes in line colour `(66,44,0)` is drawn beside the puzzle, imitating the inventory and side panels. `trim_frame` crops into the frame so that only its dark inner edge remains.

- [ ] **Step 1: Crop the six boards** (top row y≈0–205, bottom row y≈213–431, columns x≈0–208, 219–429, 440–651; measure the exact boxes) and save them as PNG.
- [ ] **Step 2: Write `tools/puzzle_box_contact_sheet.py <scrambled.png> <solved.png>`.** It splits both into cells along the measured lattice, matches each scrambled cell to the solved cell of the **same image** by NCC, writes the proposed board to stdout, and saves a side-by-side contact sheet image to the scratchpad.
- [ ] **Step 3: HUMAN CHECKPOINT.** Show each contact sheet to the user and wait for them to confirm or correct the three boards. Then write `truth.json`. Do not continue until it is confirmed.
- [ ] **Step 4: Add `tests/test_synthetic.py::test_render_board_solved_matches_sprite`.** At scale 1.0 and offset (0,0) on a canvas the sprite's size, with the SOLVED board, the render is pixel-equal to the sprite. Run it and confirm it PASSES.

### Task 8: Python vision core

**Files:**
- Create: `solvers/puzzle_box_vision.py`, `tests/test_puzzle_box_vision.py`

**Interfaces:**
- Consumes: `ui.PUZZLE_BOXES`, `ui.PUZZLE_BOX_SPRITE`, `puzzle_box.is_solvable`, and the fixtures from Task 7
- Produces:
  - `load_references() -> dict[str, np.ndarray]` (sprite RGB uint8, cached)
  - `downscale(rgb, max_side=800) -> (np.ndarray, int)` (integer box average by `k = ceil(long/800)`)
  - `find_lattice(rgb, crop=None) -> Lattice | None` (`Lattice` is a NamedTuple `x0, y0, pitch, score`; `x0, y0` is the centre of the first vertical and horizontal grid line, and `pitch` is the spacing between line centres)
  - `cell_features(rgb, lattice) -> np.ndarray` of shape `(25, 12, 12, 3)` float64
  - `recognize_pixels(rgb, references, crop=None) -> dict` returning `{puzzle, board[25], blank, confidence[25], uncertain[list], puzzleScores[{puzzle,cost}], solvable, warnings[], crop:[x,y,size]}`, with crop given in input-pixel coordinates. When no lattice is found it raises `ValueError("Couldn't find a puzzle box in this screenshot. Crop it by hand.")`.

**Algorithm.** The tests do not determine it, so it is fixed here. Tune the constants marked *initial* against the fixtures only, and record the final values in `DEVELOPMENT.md`.
1. **Brown mask:** a pixel counts when `25≤R≤130 and 0.3R≤G≤0.8R and B≤0.5G+12` (measured: line (66,44,0), JPEG line (48,21,0), ToB line (73,39,12); ToB grey and red content are excluded).
2. **Lattice score:** S(x0,y0,p) = mean mask over the 12 line bands (6 vertical and 6 horizontal, at `x0+k·p` and `y0+k·p`, half-thickness `max(1, round(0.04p))`, spanning the lattice) minus the mean over the 10 bands at `k+0.5`. Use a 2-D integral image so each band costs O(1). The lattice is square.
3. **Search:** coarse search on the work image ÷4, over every integer x0,y0 and integer p in `[ceil(0.2·min(W,H)/5), floor(min(W,H)/5)]`. Keep the top 5 candidates whose centres are more than p apart. Refine each at work resolution over x0,y0 ±4 in steps of 0.5 and p ±4 in steps of 0.25. Accept the best one if `S ≥ LATTICE_MIN = 0.35` (*initial*). With `crop`, search only inside the crop, with `5p ∈ [0.6, 1.05]·size`.
4. **Features:** each cell interior is `[x0+c·p+0.15p, x0+(c+1)·p−0.15p)`, box-averaged to 12×12×3. Reference features come from the sprite with `latticeX/latticeY/pitch` taken from `PUZZLE_BOX_SPRITE`.
5. **Blank:** b_i = ‖mean_i − nearest per-puzzle blank mean‖/100 + mean channel std_i/50. The blank means are sampled from each sprite's cell (4,4): (55,28,0), and (74,45,3) for ToB. blank = argmin, and it must satisfy `b ≤ BLANK_MAX = 0.35` (*initial*), otherwise `ValueError("Couldn't find the empty square…")`. If a second cell also falls under `BLANK_MAX`, add a warning and flag both cells.
6. **Tiles:** cost(i,t) = 0.5·(1−NCC(f_i,g_t)) + 0.5·min(1, ‖mean_i−mean_t‖/100) over the 24 non-blank cells × tiles 1–24, solved with `scipy.optimize.linear_sum_assignment` for each puzzle. The puzzle with the lowest total wins. If the runner-up's total is within `PUZZLE_MARGIN = 0.10·best` (*initial*), add a warning.
7. **Confidence:** `confidence_i = 1 − cost(i, assigned)` (blank: `1 − b`). Mark a cell uncertain when `cost > COST_MAX = 0.30` (*initial*), or when its row margin `min_{u≠t} cost(i,u) − cost(i,t) < MARGIN_MIN = 0.03`, or when the assignment differs from the row argmin. If the board is not solvable, set `solvable: false` and add the warning "This reading can't be solved. Check the highlighted tiles." Never alter the assignment.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize("pid", <6 exact sprites>)  # ToB separately, with tolerance 1.5
def test_lattice_on_sprite(pid):                  # |x0-16.5|≤1, |y0-15.5|≤1, |pitch-50|≤0.3
def test_sprite_reads_as_solved(pid):            # recognize_pixels(sprite) -> puzzle==pid, board==SOLVED, uncertain==[]
@pytest.mark.parametrize("name", <3 real scrambled + 3 real solved>)
def test_real_fixture(name):                     # puzzle and board == truth.json exactly
def test_real_composite_picks_one_correctly():   # examples_source.jpg -> the crop matches one truth crop (±10 px) and the board equals that truth
@pytest.mark.parametrize("case", <seeded grid: 7 puzzles × scales {0.5,0.8,1.5,3.0} × jpeg {None,70} × random offsets>)
def test_synthetic(case):                         # exact board, puzzle, no uncertain
def test_decoy_brown_grid_ignored():              # decoys=True, canvas 1600×900 -> correct board          (Review Focus 1)
def test_no_puzzle_not_found():                   # screenshots/home.png and a decoy-only canvas -> ValueError "Crop it by hand"
def test_manual_crop():                           # a puzzle at scale 0.5 among decoys, crop given -> correct board
def test_unsolvable_reading_reported_not_fixed(): # synthetic board = SOLVED with 1 and 2 swapped -> board exact, solvable False, warning present   (Review Focus 2)
def test_blank_detected_explicitly():             # blank moved to position 7 -> blank==7 and board[7]==0
def test_edge_cropped_frame():                    # trim_frame=True at the image edge -> correct board                     (Review Focus 5)
def test_small_puzzle_correct_or_flagged():       # scale 0.4 -> correct, OR every wrong cell is in `uncertain`               (Review Focus 5)
def test_ambiguous_flagged():                     # three cells replaced by noise -> those positions are in `uncertain`
```

- [ ] **Step 2: Run `python -m pytest tests/test_puzzle_box_vision.py -v`.** It FAILS.
- [ ] **Step 3: Implement steps 1–7.**
- [ ] **Step 4: Run the tests.** All PASS. If you tuned any *initial* constant, re-run the whole file and note the old and new value for `DEVELOPMENT.md`. Never loosen a constant just to get one fixture through while another starts failing.

### Task 9: Recognition endpoint, upload validation, and server body limits

**Files:**
- Create: `solvers/puzzle_box_recognize.py`, `tests/test_puzzle_box_api.py`, `tools/puzzle_box_accuracy.py`
- Modify: `solvers/__init__.py` (`"puzzle-box-recognize": "puzzle_box_recognize"`, plus `max_body(tool: str, default: int) -> int`, which returns the module's `MAX_REQUEST_BYTES` or `default`, and `default` for unknown tools), `server.py` (`do_POST` uses `solvers.max_body(tool, MAX_BODY)`)

**Interfaces:**
- Consumes: `recognize_pixels`, `load_references` (Task 8)
- Produces:
  - Request `{"image": "data:image/(png|jpeg|webp);base64,…", "crop"?: [x,y,size]}`
  - Response is the `recognize_pixels` dict plus `ok: True`
  - `MAX_REQUEST_BYTES = 4 * 1024 * 1024` and `MAX_PIXELS = 4_000_000`
  - Validation: base64 decodes; magic bytes are PNG `\x89PNG\r\n\x1a\n`, JPEG `\xff\xd8\xff`, or WebP `RIFF....WEBP` (the declared MIME is ignored); `Image.open(...).size` is checked against `MAX_PIXELS` **before** `load()`; then `ImageOps.exif_transpose` and convert to RGB. If numpy, scipy or Pillow is missing → `ValueError("Reading screenshots on the local server needs numpy, scipy and Pillow: pip install -r requirements.txt")`

- [ ] **Step 1: Write the failing tests.** They run against a real `server.LocalHTTPServer(("127.0.0.1", 0), server.Handler)` on a background thread:
  - `test_recognize_valid_png`: a real fixture → `ok` and the truth board
  - `test_recognize_jpeg_and_webp`
  - `test_invalid_base64`, `test_not_an_image` (PNG header followed by garbage), `test_text_file_renamed`: each → `ok:false`
  - `test_heic_rejected` (bytes `....ftypheic`) → `ok:false`, message lists PNG, JPEG and WebP
  - `test_oversized_body`: 5 MiB → HTTP 413
  - `test_pixel_limit`: a 3000×3000 PNG → `ok:false`, "too large"
  - `test_exif_rotated_jpeg`: a fixture rotated 90° with Orientation=6 → the same board
  - `test_solve_endpoint_ok` and `test_solve_endpoint_invalid_board`
  - `test_solver_limit_over_http`: monkeypatch `MAX_STAGE_STATES=10` → `ok:false`, no `steps` key
  - `test_light_box_still_answers`: a known light-box request gets the same response as calling `solvers.run` directly
  - `test_small_body_limit_unchanged`: a 300 KiB body to `light-box` still gets 413
- [ ] **Step 2: Run `python -m pytest tests/test_puzzle_box_api.py -v`.** It FAILS.
- [ ] **Step 3: Implement the endpoint and the `max_body` change.** `server.py` keeps its standard-library-only imports.
- [ ] **Step 4: Run the full suite, `python -m pytest -v`.** All PASS.
- [ ] **Step 5: Write `tools/puzzle_box_accuracy.py`.** It runs `recognize_pixels` over the real fixtures and over a fixed-seed set of 7 puzzles × 4 scales × 3 JPEG qualities × 5 boards (synthetic). It prints per-cell and per-board accuracy and the number of uncertain flags, real and synthetic **in separate sections**, and ends with "Full-screen mobile screenshots: NOT TESTED (no fixtures)". Run it and keep the output for the final report.

### Task 10: JS recognition twin

**Files:**
- Create: `web/offline/puzzle-box-recognize.js`
- Modify: `tests/test_puzzle_box_parity.py`

**Interfaces:**
- Consumes: Task 8's algorithm and constants exactly; `PB` from `{{puzzle_boxes_json}}`
- Produces:
  - `window.PuzzleBoxVision = {recognizePixels(img, refs, crop), hungarian(cost: number[][]) -> number[], loadReferences() -> Promise<refs>}`, where `img` and `refs[id]` are `{width, height, data: Uint8ClampedArray RGBA}`
  - `LOCAL_SOLVERS["puzzle-box-recognize"](request)`: decodes the data URL with `createImageBitmap(blob, {imageOrientation: "from-image"})`, checks `MAX_PIXELS`, and draws to an `OffscreenCanvas`/canvas
  - `tests/js/run_offline.mjs` gains a `--pixels` mode: the payload is `{img, refs, crop}`, with raw RGB passed as base64, which Python encodes from fixtures decoded with Pillow

- [ ] **Step 1: Write the failing parity tests:**
  - `test_js_recognize_matches_python[fixture]` for every real fixture and 20 synthetic cases: `board`, `puzzle`, `blank`, `uncertain` and `warnings` are equal, and `confidence` matches within 1e-9
  - `test_js_hungarian_matches_scipy[seed]`: 50 random 24×24 float matrices give the same assignment
  - `test_js_not_found_matches`: home.png gives the same error text from both
- [ ] **Step 2: Run the tests.** They FAIL.
- [ ] **Step 3: Port the code.** Hungarian uses O(n³) Kuhn–Munkres. Use the same summation order as numpy where it matters (row-major sums).
- [ ] **Step 4: Run `python -m pytest -v`.** All PASS.

### Task 11: Upload, crop and the full workflow (UI)

**Files:**
- Modify: `web/tools/puzzle-box.js`, `web/style.css`, `ui.py` (`pb_*` strings)

**Interfaces:**
- Consumes: `solve("puzzle-box-recognize", {image, crop?})`, `showVerify(...)` (Task 6), `PuzzleBoxModel`

Behaviour:
- **Upload:** a file input with `accept="image/png,image/jpeg,image/webp"`, styled as the primary button (this opens the photo library on iOS and Android). The card also takes drag-and-drop, shows a preview, and shows a "Reading…" indicator. Before anything is sent, the client rejects files over 15 MiB and images over 30 MP. It decodes with `createImageBitmap(file, {imageOrientation:"from-image"})`, shrinks to at most 1600 px on the long side, and encodes JPEG at quality 0.92 as a data URL. Any error shows its message plus **Crop by hand** and **Enter board by hand**.
- **Crop:** the preview with a draggable square (pointer events, so it works with touch) → re-run recognition with `crop` in the coordinates of the shrunk image.
- **Verify, after recognition:** adds the cropped screenshot region next to the read board ("What we saw / What we read"), outlines the `uncertain` cells, shows the warnings, and preselects the detected puzzle. **Retry screenshot** returns to Upload. The image is only ever held in a closure variable and is released on teardown.

- [ ] **Step 1: Implement.**
- [ ] **Step 2: Manual check through `server.py` (the Python path):**
  - each real fixture PNG uploads → the correct board shows
  - fix a cell → Solve → walk through to solved
  - upload `screenshots/home.png` → error → Crop by hand → crop the puzzle in a composite → it reads
  - upload a `.txt` renamed to `.png` → clear error
- [ ] **Step 3: Same checks on the standalone build** (`--out <scratchpad>/index.html`, the JS path), at 390×844 and 844×390 in DevTools, plus desktop. Confirm the Light Box page is unchanged.
- [ ] **Step 4:** If a phone is available, serve the scratchpad build over the LAN (`python -m http.server` from the scratchpad, **not** server.py) and upload a real in-game screenshot. Record whether it read correctly. If no phone is available, record that as not done.

### Task 12: Docs, offline assessment, final verification

**Files:**
- Modify: `README.md` (Tools table: drop "_Not built yet_"; write the Puzzle Box section on how to use it, including correcting and walking through), `DEVELOPMENT.md` (dependencies and `pip install -r requirements-dev.txt`; "Running the tests: `python -m pytest`"; the Puzzle Box requests; the recognition algorithm and its final constants; the server is no longer "standard library only" for recognition)

- [ ] **Step 1: Write the docs.** Add an **Offline (Phase 7) assessment** section to `DEVELOPMENT.md`. Solving and recognition already run on the device in the standalone build, and the existing iOS Add-to-Home-Screen flow already works offline. A service worker or IndexedDB would only add an install prompt and cache control, so it is left as a recommendation, not built.
- [ ] **Step 2: Run `python -m pytest -v`** and `python build_standalone.py --out <scratchpad>/index.html`. Both succeed. Paste the real pass and fail counts.
- [ ] **Step 3: Final report to the user.** Include:
  - the solver performance numbers (Task 2)
  - the accuracy output (Task 9)
  - what is **not verified**: real full-screen mobile screenshots, all puzzles other than Zulrah, Gnome Child and Cerberus on real captures, and the ToB sprite's lower fidelity
  - the reminder that all changes are uncommitted and that `index.html` was not rebuilt in place (the pre-commit hook does that)

---

## Verification (end to end)

1. `python -m pip install -r requirements-dev.txt`, then `python -m pytest -v`: every test passes, including the node parity tests.
2. `python server.py` → `#/puzzle-box`: upload `tests/fixtures/puzzle_box/real/zulrah_scrambled.png` → Verify shows Zulrah with the truth board → Solve → step to "Move Y of Y" → the board is solved.
3. Build the standalone page into the scratchpad, open it from disk with the network offline in DevTools, and repeat step 2. The JS twins answer.
4. `#/light-box` behaves exactly as before.
5. `python tools/puzzle_box_accuracy.py` prints the measured accuracy, with real and synthetic results kept separate.

## Execution

**Recommendation: Subagent-driven.** The 12 tasks hang on cross-language twin interfaces (Tasks 4 and 10 must mirror 1–3 and 8 exactly), so a fresh reviewer per task catches drift between Python and JS before it compounds. Task 7 Step 3 requires stopping for your confirmation of the fixture truth boards.
