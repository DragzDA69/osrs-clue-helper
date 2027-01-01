# Development notes

How Clue Helper is put together and how to work on it. For what the app does
and how to use it, see [README.md](README.md).

It runs two ways from one set of sources:

- **Locally**, with a small Python server that does the heavy calculation.
- **On GitHub Pages**, as a single self-contained `index.html` that works
  offline — including saved to an iOS home screen.

## Running it

```
python server.py                 ->  http://127.0.0.1:8000
python server.py -o              ->  the same, and open the page in a browser
python server.py --port 9000
python server.py --lan           ->  also on this network, for a phone on the same Wi-Fi
```

While it runs: `Ctrl+R` restarts (reloading `ui.py` and every solver),
`Ctrl+O` does the same and reopens the browser, `Ctrl+C` stops.

In a terminal it opens with a boxed header (and the options given), then lists
where the app is — this PC, and with `--lan` every network address a phone can
open — and the keys, in the app's own dark-theme colours (`web/style.css`).
Restarting, stopping and errors each get a line of their own colour, and
`build_standalone.py`'s output is shown only when the build fails.
`terminal.py` holds all of it, standard library only. Output that is not a
terminal, `NO_COLOR`, `TERM=dumb` or a Windows console that will not take
escape sequences get the same lines as plain text, with no box.

The terminal tab is titled **OSRS Clue Helper** while it runs, and in Windows
Terminal it is coloured the app's primary blue (`#2f6fe4`, white text) through
the tab's palette entries, 264 and 263; stopping the server gives the tab its
own colours back. `TAB_TITLE` and `TAB_COLOR` in `terminal.py`.

Most edits need only a browser refresh: files in `web/` are read on every
request, and `ui.py` is reloaded as soon as it changes. Restart for what the
server loads once — a change to a solver in `clues/<clue>/solvers/`, and any *new* file (a
tool script, an image, a sound), because the list of what it serves is built at
start.

Bound to localhost, and standard library only apart from reading Puzzle Box
screenshots (see [Dependencies](#dependencies)). `--lan` listens on every IPv4
interface instead and prints this PC's LAN address(es) to open on the phone;
the first run may raise a Windows Firewall prompt — allow it on private
networks.

## Dependencies

The server and the solvers need only Python's standard library, with one
exception: reading a Puzzle Box screenshot on the local server needs numpy,
scipy and Pillow. They are imported only when a screenshot arrives, so
everything else runs without them, and the upload answers with a message saying
what to install.

```
pip install -r requirements.txt       # what screenshot reading needs
pip install -r requirements-dev.txt   # the same, plus pytest
```

The built `index.html` needs none of them: it reads screenshots in the browser.
The page uses no npm packages.

## Running the tests

```
python -m pytest
```

Node is needed for the tests of the JavaScript: the twins checked against the
Python, and the `node --test` files in `tests/js/`. Without `node` on the PATH
those tests are skipped, so a pass without it says nothing about the JS. With
it, `tests/test_js.py` also fails if node skipped any of its tests or passed
none, which is what a renamed environment variable would cause.

## How it fits together

```
ui.py               every label, every tool, every timing — one definition
web/index.html      the shell: header, home menu, tool page
web/style.css       the theme
web/sounds.js       the sound library: every sound, and playing them
web/app.js          the router, the menu, toasts, the solver bridge
web/tools/*.js      one file per tool's UI
server.py           serves web/ and clues/, answers /api/solve/<tool>
terminal.py         how server.py looks in a terminal: colours, box, tab
build_standalone.py bundles all of the above into index.html
index.html          GENERATED — never edit it by hand
comparison.js       the original solver, the reference the ports follow
clues/              one folder per clue, every clue whether built yet or not:
  __init__.py         the solver registry, MODULES
  <clue>/images/      that clue's sprites
  <clue>/audio/       that clue's sounds
  <clue>/solvers/     its Python solver, and the same solver in JS for the
                      page with no Python
  <clue>/steps.json   its step data, for the clues that have any
  shared/images/      what no one clue owns: the app's icons (app_icon.png is
                      the Home Screen one), buttons/, and font/, the interface
                      font as a sprite sheet
  shared/audio/       the sounds any clue may play
docs/superpowers/   plans and specs
screenshots/        the README's pictures; the site never loads them
tests/              pytest, and the node tests in tests/js/
tools/              build-time and measuring scripts; nothing the site needs at runtime
```

`web/index.html` and the scripts carry `{{key}}` placeholders. `server.py`
fills them in as it serves a file; `build_standalone.py` fills them in once
when it builds `index.html`. Change a value in `ui.py` and both pages follow.

Values go in exactly as written, with no escaping, so mind where a placeholder
sits. Inside a quoted JS string a value must not contain that quote (or a
backslash, or a line break): an apostrophe in a value placed in `'...'` ends the
string early and takes the whole page down. That is why the tool list goes in as
a bare literal, `const TOOLS = {{tools_json}};`, and not inside
`JSON.parse('...')` — JSON is valid JS, so any blurb is safe, and `ui.py`
escapes `<` so none can close the `<script>` the standalone build inlines it
into.

Because the placeholders stay on disk, opening `web/index.html` straight from
the filesystem shows `{{...}}` rather than the copy. Use `server.py`, or the
built `index.html`.

## Adding a tool

1. Its folder, `clues/<clue>/` (the id with `_` for `-`), already exists with
   `images/`, `audio/` and `solvers/`. Put its sprites in `images/`. Anything
   under a clue's `images/` or `audio/` is served at its own path in the repo —
   `clues/light_box/images/light_on.png` is `/clues/light_box/images/light_on.png`
   — with no code change. Nothing else in `clues/` is served.
2. Add an entry to `TOOLS` in `ui.py` — `id`, `title`, `icon`, `blurb`. That
   alone gives it a card on the home screen and a page at `#/<id>`, showing a
   placeholder.
3. Write `web/tools/<id>.js`, ending with
   `registerTool("<id>", { mount(page, tool) { ... } })`. `mount` is handed the
   tool's own empty element and may return a teardown function.
4. If it needs Python, add `clues/<clue>/solvers/<clue>.py` with
   `solve(request) -> dict`, give that folder and `clues/<clue>/` an empty
   `__init__.py`, and name it in `clues.MODULES` (`"<clue>.solvers.<clue>"`). The page reaches it with
   `await solve("<id>", payload)`, which posts to the server when one is there
   and calls `window.LOCAL_SOLVERS["<id>"]` in the standalone build.
5. For that standalone build to solve anything, the solver needs a twin in
   `clues/<clue>/solvers/<id>.js` answering in the same shape. Its file name
   must not match another clue's: scripts are found by name. `server.py` never serves
   those, so locally the Python always answers. The two are separate
   implementations of one algorithm: change one, change both.
6. Add it to the **Tools** table in `README.md`, linked to a section of its own.
   A placeholder section is fine until the tool is built.

## The Light Box request

The solver is sent one request, `{ state, switches }`, and the start step added
nothing to it:

- Every lever has a `before` and an `after` — the board before and after it was
  pulled. Their difference is exactly the lights that lever toggles.
- The first reading is the **starting combination**. The player enters it and
  locks it in by pressing lever A — a box need not begin dark, so it cannot be
  assumed — and then enters A's own reading.
  The start is lever A's `before`; every later `before` is the previous lever's
  `after`. It is never sent on its own: it is already inside A's mask.
- `state` is the board after H, the one the answer is worked out from.

`light_box.py` and `light-box.js` in `clues/light_box/solvers/` read that identically, and
agree field for field on the same request. The shape follows `comparison.js`,
which asks for the starting board first and then once after each lever.

## The Puzzle Box requests

A board is 25 whole numbers read row by row from the top left (positions 0 to
24). Each is the tile sitting there, `0` is the empty space, and solved is
`1..24, 0`. Both requests answer `{ "ok": true, ... }`, or
`{ "ok": false, "error": "..." }` for anything the player can fix. The page
calls `puzzle-box-recognize` and then, once the board has been checked,
`puzzle-box`.

### `puzzle-box`: solving

```
{ "board": [25 numbers], "puzzle": "zulrah" }
```

`puzzle` is optional, and otherwise one of the ids in `ui.PUZZLE_BOXES`. The
answer is

```
{ "ok": true, "puzzle", "totalMoves", "message", "steps": [
    { "step", "tile", "from", "to", "direction", "boardBefore", "boardAfter" } ] }
```

`step` counts from 1. `direction` is the way the **tile** slides: `up`, `down`,
`left` or `right`. A board that repeats or omits a tile, or cannot be solved, is
refused. The answer is replayed from the given board before it is returned.
The search goes in stages (`STAGES`), so solutions are short per stage, not the
shortest overall: 100 seeded boards took 159 to 262 moves (median 214.5) and 3
to 37 ms in Python. A stage gives up past `MAX_STAGE_STATES` (50,000).

### `puzzle-box-recognize`: reading a screenshot

```
{ "image": "data:image/jpeg;base64,...", "crop": [x, y, size] }
```

`crop` is optional: whole, non-negative numbers, a square inside the picture as
viewed (after EXIF rotation). The answer is

```
{ "ok": true,
  "puzzle": "zulrah", "board": [25], "blank": position,
  "confidence": [25], "uncertain": [positions],
  "puzzleScores": [ { "puzzle", "cost" } ],     lowest cost first
  "solvable": true, "warnings": [strings],
  "crop": [x, y, size],                         the grid that was read
  "look": "game" | "sprite" }
```

An unsolvable reading comes back as read, with `solvable: false` and a warning.
It is never altered to make it solvable.

The returned `crop` is rounded to 1 decimal place, and runs off the picture's
edge when the frame was cut off, so as it stands it is not a valid request
`crop`. The page fits it inside the picture in whole pixels
(`PuzzleBoxModel.fitCrop`) before using it as the starting square of a crop by
hand.

Limits:

| Limit | Value | Where |
|---|---|---|
| File types | PNG, JPEG, WebP, told apart by their first bytes | both twins |
| Picture size | 4,000,000 pixels | `MAX_PIXELS`, both twins |
| Request body | 4 MiB (other tools: 256 KiB), then HTTP 413 | `MAX_REQUEST_BYTES`, local server only |
| Refused body | read and dropped for at most 10 s before the 413 | `DRAIN_SECONDS`, `server.py` |
| `Content-Length` | whole digits only, or HTTP 400 | `server.py` |
| Chosen file | 15 MiB and 30 megapixels | the page, `PuzzleBoxModel.UPLOAD` |

The page shrinks a picture to at most 1600 px on its long side and re-encodes it
as JPEG before sending it, so crops are in the pixels of that smaller picture.
The image is held in memory only. A failure while preparing it that is not one
of the page's own messages (`pb_err_file_too_big`, `pb_err_too_many_pixels`,
`pb_err_damaged`, `pb_err_format`) is shown as `pb_err_damaged`, and the
original goes to the console.

A local server answers an unexpected solver failure with `err_solver` and prints
the traceback to its own console, so no path on the PC reaches the page.

## Reading a Puzzle Box screenshot

`clues/puzzle_box/solvers/puzzle_box_vision.py` finds the grid by its brown lines and matches
each cell against the seven solved sprites. A scrambled board is drawn as small
bordered tiles with wide brown gaps and a solved one with thin lines, so every
cell is sampled for both looks and the look the sprites match better wins. Its
JS twin must keep every constant below equal. They were tuned on the real crops
in `tests/fixtures/puzzle_box/real/` (the authority) and checked on the
synthetic renders of `tests/synthetic.py` plus a 224-case stress run (scales
0.4-3.0, JPEG quality none/85/70/50: no wrong cell, 29 of 5600 cells flagged).
"Plan" is the plan's starting value; "–" means it is not in the plan.

| Constant | Plan | Value | Purpose | Measured margin / evidence |
|---|---|---|---|---|
| `WORK_MAX_SIDE` | 800 | 800 | k = ceil(long side / 800) | 1600x900 -> k = 2 |
| `BROWN_R_MIN`, `BROWN_R_MAX` | 25, 130 | 25, 130 | brown mask: red range | black border (10,3,0) and ToB red stay out |
| `BROWN_G_MIN`, `BROWN_G_MAX` | 0.3, 0.8 | 0.3, **1.0** | brown mask: G / R range | JPEG chroma bleed gives thin-line pixels like (53,49,1), (46,52,16); at 0.8 two half-size JPEG sprite renders found no grid (S 0.33-0.35, weakest band 0.04) |
| `BROWN_B_SLOPE`, `BROWN_B_OFFSET` | 0.5, 12 | 0.5, 12 | brown mask: B <= 0.5 G + 12 | plan value, not measured |
| `PITCH_MIN_SHARE` | 0.2 | 0.2 | smallest grid: 5 p >= 0.2 x shorter side | smaller puzzles need a crop by hand |
| (pitch range top) | min / 5 | (min + 2 `COARSE_MAX`) / 5 | lets the outer lines overhang the edge | an edge-trimmed grid spans 250 px in a 248 px picture |
| `COARSE_MAX` | 4 | 4 | largest coarse reduction C | C = 4 on 1600x900 screenshots |
| `COARSE_PITCH_MIN` | – | 4 | C = clamp(floor(smallest pitch / 4), 1, 4) | a fixed 4 left a hand crop of a small puzzle with 2-3 coarse px per pitch; C = 2 on sprites and the 651 px composite, 1 for a small crop |
| `BAND_SHARE` | 0.04 | **0.02** | line band half-thickness h = round(0.02 p) | at 0.04 a 5 px band round a 3 px line read ~0.45 brown and a half-pitch grid outscored the true one (0.35 vs 0.31); at 0.02 the band fits inside both the sprite line (0.08 p) and the game gap (0.135 p) |
| `BAND_MIN_WORK` | 1 | 1 | minimum h at work resolution (coarse minimum is 0) | plan value, not measured |
| `EDGE_SLACK_COARSE` | – | 1 | lines may sit 1 coarse px outside the searched area | edge-trimmed frames |
| `TOP_CANDIDATES` | 5 | 5 | coarse grids kept after NMS | the composite's 6 boards: 5 kept, best correct |
| `REFINE_POSITION_STEP` | 0.5 | 0.5 | refine x0, y0 over +-C in these steps | plan value, not measured |
| `REFINE_PITCH_STEP` | 0.25 | 0.25 | refine pitch over +-C in these steps | plan value, not measured |
| `FIT_WINDOW` | – | 0.1 | line-fit window +-0.1 p round each inner line | covers the +-2 px flat top of S at p = 37 |
| `FIT_FLOOR` | – | 0.5 | centroid of the profile's excess over 0.5 x the window peak | a 0.74-scale game render: argmax alone was 1.7 px out, the fit is within 1 px |
| `FIT_PEAK_MIN` | – | 0.1 | a window counts as a line only if its peak >= 0.1 | castle at half size + JPEG: vertical lines peak ~0.2-0.3 |
| `LATTICE_MIN` | 0.35 | 0.35 | accept S >= 0.35 | lowest puzzle S 0.46; highest non-puzzle S 0.267 (light-box screenshot), mobile.png 0.11 |
| `LINE_MIN` | – | **0.1** | every one of the 12 line bands >= 0.1 brown | the synthetic decoy grid scores S **0.757** with a missing line (0.0): only this rejects it. Lowest puzzle weakest band **0.152** (trimmed frame at 0.8); highest non-puzzle candidate **0.098** |
| `CROP_SPAN` | 0.6, 1.05 | 0.6, 1.05 | with a hand crop, 5 p spans 0.6-1.05 of its side | manual-crop test |
| `FEATURE_SIZE` | 12 | 12 | 12 x 12 x 3 bins per cell | plan value, not measured |
| `LOOKS` "game" | – | 3.5/37, 30/37 | art offset from line centre, art width (pitches) | measured on the real scrambled crops: 5/37 gap, 1/37 border, 30/37 art |
| `LOOKS` "sprite" | – | 2/50, 46/50 | same, solved board and sprite | sprite cell 46 px on a 50 px pitch |
| `ART_INSET` | 0.15 p | **0.03 of the art** | left out on every side of the art | twins differ near their edges. Real: lowest margin 0.071 and highest correct cost 0.074 (0.048 and 0.114 at 0.12) |
| `BLANK_MAX` | 0.35 | 0.35 | empty square needs b <= 0.35 | highest empty b 0.126 real, 0.177 synthetic; lowest other b **0.39** (ToB tile 2, 0.4 scale q50) and **0.40-0.41** (ToB tile 18): crossing only adds a warning and flags |
| `BLANK_COLOUR_SCALE`, `BLANK_STD_SCALE` | 100, 50 | 100, 50 | b = distance / 100 + std / 50 | plan value, not measured |
| `COLOUR_SCALE` | 100 | 100 | cost colour term min(1, distance / 100) | plan value, not measured |
| `FLAT_NORM` | – | 1e-6 | flat feature: centred norm < 1e-6 x sqrt(432); its NCC is 0 | reproducible cost for (nearly) flat cells. The 432 values include the channels, so only a grey cell (R = G = B everywhere) is flat; the parity case `flat-cell` paints one |
| `COST_MAX` | 0.30 | 0.30 | flag a cell whose cost > 0.30 | highest correct cost 0.074 real, 0.211 synthetic; noise cells 0.53-0.95 |
| `MARGIN_MIN` | 0.03 | 0.03 | flag a margin to the best non-twin rival < 0.03 | lowest correct margin 0.071 real, 0.047 synthetic, 0.066 at 0.4 scale |
| `PUZZLE_MARGIN` | 0.10 | 0.10 | warn when the runner-up puzzle's total < 1.10 x best | runner-up always >= 8.7 x best |
| `TWIN_COST` | – | 0.08 | candidate twin pairs: sprite-vs-sprite cost < 0.08 | castle 6/10 0.027, 21/24 0.053, next 0.141. Tree has many near pairs: 0.006 ... 0.079 (7/13), then **0.081** (22/23), a thin gap. Other puzzles' closest pair 0.106 |
| `TWIN_SEPARATION` | – | 0.4 | flag a twin pair whose z differ by < 0.4 (ideal 1.0) | over 862 twin decisions at 0.4-0.6 scale, the 2 wrong ones had a separation of 0.10 or less; lowest in the test grid 0.507 |

### Porting it to JS: orders that must be reproduced

- `R(v)` is `Math.floor(v + 0.5)`, not `Math.round` (they differ at
  0.49999999999999994).
- **downscale**: sum each k x k block, then divide once by k*k.
- **Integral images** hold whole-number counts (the coarse one has C x C block
  sums, with each pixel standing for C^2), so every box sum is exact.
- **S**: for step 0..10 (k = step / 2), push the vertical band, then the
  horizontal one, to `lines` (even step) or `mids` (odd); sum each list in that
  order, starting from 0.
- **Coarse search**: pitch ascending, then y0, then x0 (x0 fastest), keeping
  S > 0; the first index of the largest S wins. **NMS**: a grid stays alive
  only if its squared centre distance is strictly greater (`>`) than
  max(p_j, p_picked)^2.
- **Refinement**: pitch offset outermost, then y, then x; points with pitch < 2
  are dropped; the first maximum of S wins. Then the line fit; the score and
  weakest band are those of that grid point, not of the fitted lines.
- **Line fit**: centroids and means are sequential left-to-right sums over the
  window, and over lines in k order, the vertical axis first. Python's `sum()`
  of floats is compensated, so the module uses explicit loops.
- **`_area_weights`**: bin j spans `low + (high-low)*j/count` to
  `low + (high-low)*(j+1)/count`; pixels `R(low)..R(high)`, clamped to the picture.
- **Features**: `tall[j][x][ch] = sum over y of Wy[j][y]*img[y][x][ch]`
  (y ascending), then `out[j][l][ch] = sum over x of tall[j][x][ch]*Wx[l][x]`
  (x ascending).
- **Reductions** (`_seq_sum`: plain left-to-right): the mean colour of each
  feature over its 144 bins; NCC (flatten bin row, bin column, channel with the
  channel fastest; mean of 432, centred values, norms and dot products); the
  twin z; the Hungarian total (rows in order). Distances are `sqrt((dR^2 + dG^2) + dB^2)`.
  The **std** is the population std, in two passes (mean, then the sum of squared
  deviations / 144), and the three channels' stds are averaged as ((R + G) + B) / 3.
- **Hungarian**: mirror scipy 1.18's `linear_sum_assignment`
  (`rectangular_lsap.cpp`, a shortest augmenting path, Crouse 2016), as
  `hungarian()` in `puzzle-box-recognize.js`, beside it, does step for step.
  Rows are augmented in order. The `remaining` columns start in reverse order
  (`nc - 1 .. 0`) and a chosen one is removed by moving the last one into its
  place. The path cost is `((minVal + cost) - u[i]) - v[j]`. A column takes over
  when `cost < lowest || (cost == lowest && row4col[j] == -1)`: among equal
  costs the first in `remaining` order wins, unless a later one is unassigned,
  so the **last** unassigned tied column wins. Then `u[cur] += minVal`, every
  other visited row `u[i] += minVal - shortestPathCost[col4row[i]]` (rows
  ascending), every visited column `v[j] -= minVal - shortestPathCost[j]`, and
  the path is flipped back to the current row. Verified against scipy 1.18.1
  on 3000 matrices, most of them full of exact ties, with no difference
  (preferring the first unassigned tied column instead differs on about half),
  and kept so by `test_js_hungarian_matches_scipy`.
- **Twins**: candidate pairs are sorted by (cost, t, u) and taken greedily,
  skipping a pair whose tile is already taken; settle them in t, then u, order.
  Each pair re-reads the current board positions (pairs are disjoint, so order
  cannot matter).
- **Ranking**: stable ascending sort of the puzzle totals (ties keep
  `PUZZLE_BOXES` order); the look is the first in `LOOKS` order whose total
  for the winner equals the best exactly.
- Warnings come in this order: two blanks, puzzle close, unsolvable.
- **Squares**: Python's `x ** 2` on a float is the C library's `pow()`, which
  on Windows differs from `x * x` in about 1 in 2000 cases. The one float `** 2`
  (`_fit_lines`, `(k - k_mean) ** 2`) is exact for every value it can take, so the
  twin multiplies. Write `x * x` in any new Python code here.
- **Uploads** (`puzzle_box_recognize.py`): base64 is accepted only as Python's
  `b64decode(validate=True)` does (the alphabet, at most two `=`, a length that
  is a whole number of quads). The pixel limit is read from the PNG, JPEG or
  WebP header before decoding, then checked again on the decoded picture. After
  a crop by hand, `CROP_MESSAGES` swaps each "crop by hand" message for one about
  the crop, on both sides.
- **Decoding in the browser**: the intent is Pillow's pixels, upright by the
  EXIF rotation and with no colour conversion (`createImageBitmap` with
  `imageOrientation: "from-image"`, `colorSpaceConversion: "none"`, a canvas
  in `srgb`). Whether real browsers give exactly that has **not been verified
  on devices**. An engine that throws a `TypeError` for `"from-image"` is asked
  again without it (older engines applied the EXIF rotation by default), and a
  page canvas stands in when there is no `OffscreenCanvas` or its 2D context is
  null. Each canvas is emptied once read. In the twin, a failure that is not
  one of its `pb_` messages reaches the player as `pb_err_reading`, and the
  original goes to the console.

### Checking it

```
python tools/puzzle_box_accuracy.py
python tools/puzzle_box_contact_sheet.py <scrambled.png> <solved.png> [--out DIR]
```

`puzzle_box_accuracy.py` prints measured accuracy, with the real crops and the
synthetic renders reported apart. `puzzle_box_contact_sheet.py` is for adding a
real fixture: given crops of the whole board, scrambled and solved, it proposes
the board and draws a sheet for a person to confirm it by. Both need
`requirements.txt`.

Not verified: full-screen mobile screenshots (there are no fixtures), real
captures of any puzzle but Zulrah, Gnome Child and Cerberus, and how phone
browsers decode an upload. The Theatre of Blood sprite is of lower fidelity than
the others.

## Offline (Phase 7) assessment

Nothing more was built for offline use.

- In the standalone build, both solving and screenshot recognition already run
  on the device, from the JS twins. No screenshot is sent anywhere.
- The existing iOS **Add to Home Screen** flow is the offline route, and
  `index.html` carries its assets inside it.
- A service worker or IndexedDB would add only an install prompt and control
  over caching. They are a recommendation for later, not part of this build.
  Without a service worker, reopening with no signal relies on the browser
  still holding the page, which has not been tested on a device for this build.

## The page around a tool

The shell draws everything outside a tool's body; a tool's `mount` is handed
only the body.

- **The header** at the top is the app's. It reads the same on every page — a
  tool names itself in its own title instead — and only the browser tab's title
  follows the page.
- **A tool's title** — its icon and name from `TOOLS`, centred — stays pinned to
  the top of the window while a long page scrolls under it. The home screen's
  "Tools" title is left to scroll away with its page.

## Sound

`web/sounds.js` is the sound library, and everything about sound is defined in
it: the file paths, playing and stopping, and the on/off setting. A tool only
picks a sound from the library and calls it:

```js
Sounds.play(Sounds.LIBRARY.shared.boardReset);
```

**Nothing sound-related is defined per feature.** `tests/test_sounds.py` reads
every other script under `web/`, every offline solver script under `clues/`,
`web/index.html` and `ui.py` line by line, and fails on an `/audio/` route, `new Audio` or `new window.Audio`,
`createElement("audio")`, an `<audio>` tag, an `AudioContext`, or a sound setting
kept in `localStorage`. (`ui.py`'s MIME types, such as `"audio/mpeg"`, have no
`/` in front and are allowed.) It matches those spellings only, so it is a
guard against the usual ways in, not a proof.

`Sounds.LIBRARY` is a frozen directory of every file in a clue's `audio/` folder
(`shared` ones in `clues/shared/audio/`):

| Sound | File | Used for |
| --- | --- | --- |
| `shared.buttonSelected` | `btn_selected.wav` | Light Box: a lever pulled |
| `shared.buttonDeselected` | `btn_deselected.wav` | not used yet |
| `shared.boardReset` | `board_reset.wav` | Light Box: Reset |
| `lightBox.press` | `light_box_press.mp3` | a bulb tapped |
| `lightBox.solved` | `light_box_solved.mp3` | not used yet |
| `puzzleBox.tileMoved` | `puzzle_box_tile_moved.wav` | a step along the solution |
| `puzzleBox.completed` | `puzzle_box_completed.wav` | the last step |

To add a sound, drop the file in its clue's `audio/` folder, or in
`clues/shared/audio/` if more than one feature could use it, add one `LIBRARY`
entry (under `shared` for the shared ones) and call `Sounds.play(...)`.
Restart `server.py`, which lists the files it serves when it starts.

The rest of `window.Sounds`:

- `stop(sound)` and `stopAll()`.
- `enabled` and `setEnabled(on)`. Sounds are off until the **Enable Sounds**
  switch is turned on, and the choice is remembered in `localStorage` under
  `clue-helper.sound` (`"1"` is on). The earlier key, `clue-helper.mute`, held
  the opposite meaning and is deliberately never read.

Playback behaves the same for every tool:

- Asking for a sound that is still playing stops it and starts it again from the
  beginning, so at most one copy of a sound plays at a time.
- Different sounds may overlap.
- Every sound is levelled to the same loudness, so files mastered louder or
  softer than the rest need no editing. Once a sound is decoded its loudness is
  measured (the mean power of its 20 ms windows within 20 dB of its loudest, so
  a quiet tail does not count against it) and it gets its own gain to bring it
  to −20 dBFS, boosted by at most 12 dB and never past full scale. The volume
  switch's 0.5 applies on top, to all of them alike. A sound played through an
  `<audio>` element (one that would not load, or no Web Audio) cannot be
  measured and plays as its file is.
- Every sound is loaded, decoded and measured once, when sound is turned on (or
  as the page opens, if it was left on). Turning sound off keeps them loaded, so
  turning it back on loads nothing again; a page reload starts over. A sound asked
  for while it is still loading waits the few milliseconds for it rather than
  playing unlevelled; asking again, stopping it or turning sound off meanwhile
  takes the wait back.
- While the switch is off nothing plays, and turning it off stops whatever is
  playing.

## OSRS buttons and the interface font

The game's interface font is RuneScape Plain 12, from
[RuneStar/fonts](https://github.com/RuneStar/fonts) (CC0). `tools/make_glyphs.py`
renders it at 16px -- the size at which it lands on its own pixel grid -- into
`tools/glyphs.json`, and `ui.py` turns that into one hidden `<svg>` of symbols
in the page. Any character can then be set in the game's font, in any colour,
from CSS:

```js
page.append(rsGlyph("Q"));                       // one character
page.append(osrsButton("A", { toggle: true }));  // a lever
```

A button is three background sprites in total -- `btn_bg.svg`,
`btn_bg_hover.svg`, `btn_bg_selected.svg`, built by `tools/osrs_buttons.py` --
with the glyph laid over the middle. A new label costs a character of markup,
not three more files. Everything scales from `--btn-px`, one game pixel, so the
button and its letter stay on the same grid at any size.

## The generated page

`index.html` is built from `web/`, `clues/` and `ui.py`. It carries only the
assets the page actually refers to, so an unused sprite under `clues/` costs it
nothing, and a reference to a file that is not there fails the build rather
than shipping a broken image. It is rebuilt and staged
automatically by the `pre-commit` hook, and `pre-push` refuses to push one that
does not match its sources. Install the hooks once per clone:

```
git config core.hooksPath .githooks
```

Or build it by hand: `python build_standalone.py`.
