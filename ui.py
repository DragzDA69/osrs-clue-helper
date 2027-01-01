#!/usr/bin/env python3
"""Every user-facing string, tool definition and UI setting, in one place.

The served page and the standalone single-file build are separate documents,
so a label or a timing written into each of them drifts the moment one is
edited. Instead both carry `{{key}}` placeholders, and the values live here:

    server.py             fills them in as it serves a file
    build_standalone.py   fills them in once, when it builds index.html

Change a value here and both pages follow. HTML is allowed in a value -- it is
substituted before the browser ever sees it -- which is what lets a hint keep
its <kbd> tag. Numbers are substituted bare, so a key can be dropped straight
into CSS or JS: `}, {{toast_ms}});`.

TOOLS is the menu. Adding an entry here is all it takes for the home screen to
grow a card and the router to grow a page: the list is rendered into app.js as
JSON, so Python and the browser can never disagree about what tools exist.

Templated files keep their placeholders on disk, so opening web/index.html
straight from the filesystem shows `{{...}}` rather than the copy. Serve it
with server.py, or use the built index.html.

    python ui.py          print every key and its value
"""

from __future__ import annotations

import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
WEB = HERE / "web"
CLUES = HERE / "clues"
# The folders of a clue whose files are served; solvers/ and steps.json never are.
ASSET_FOLDERS = ("images", "audio")
BRAND_LEAD = "Clue"
BRAND_TAIL = "Helper"
TOAST_MS = 2000
TOAST_FADE_MS = 220
ASSET_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".svg": "image/svg+xml",
    ".mp3": "audio/mpeg",
    ".ogg": "audio/ogg",
    ".wav": "audio/wav",
}


def assets() -> dict[str, Path]:
    """Route -> file, for every sprite and sound under clues/<clue>/{images,audio}/.

    A route is the file's path in the repo: clues/light_box/images/light_on.png
    is /clues/light_box/images/light_on.png.
    """
    found: dict[str, Path] = {}
    if not CLUES.is_dir():
        return found
    for path in sorted(CLUES.rglob("*")):
        parts = path.relative_to(CLUES).parts   # (clue, folder, ..., name)
        if (path.is_file() and path.suffix.lower() in ASSET_TYPES
                and len(parts) > 2 and parts[1] in ASSET_FOLDERS):
            found["/" + path.relative_to(HERE).as_posix()] = path
    return found


def asset_path(route: str) -> Path:
    """The file an asset route names: a route is its path in the repo."""
    return HERE / route.lstrip("/")


def offline_scripts() -> list[Path]:
    """Every solver's JS twin, clues/<clue>/solvers/*.js, in file-name order.

    The standalone build inlines them so it can solve with no Python behind it.
    server.py never serves them.
    """
    return sorted(CLUES.glob("*/solvers/*.js"), key=lambda path: path.name)


def offline_script(name: str) -> Path:
    """The offline solver script called `name`, wherever its clue keeps it."""
    for path in offline_scripts():
        if path.name == name:
            return path
    raise KeyError("No offline solver script named '{}'.".format(name))


def tool_scripts() -> list[str]:
    folder = WEB / "tools"
    return sorted(p.name for p in folder.glob("*.js")) if folder.is_dir() else []


def tool_script_tags() -> str:
    return "".join('<script src="/tools/{}"></script>'.format(name)
                   for name in tool_scripts())


# --- the OSRS interface font ------------------------------------------------
GLYPH_DATA = HERE / "tools" / "glyphs.json"


def glyph_symbols() -> str:
    if not GLYPH_DATA.exists():
        return ""
    data = json.loads(GLYPH_DATA.read_text(encoding="utf-8"))

    out = ['<svg xmlns="http://www.w3.org/2000/svg" class="glyph-sheet" aria-hidden="true">']
    for char, glyph in data["glyphs"].items():
        rows = glyph["rows"]
        width, height = len(rows[0]), len(rows)
        segments = []
        for y, row in enumerate(rows):
            x = 0
            while x < len(row):
                if row[x] != "#":
                    x += 1
                    continue
                start = x
                while x < len(row) and row[x] == "#":
                    x += 1
                segments.append("M{} {}h{}v1h-{}z".format(start, y, x - start, x - start))
        out.append('<symbol id="g-{}" viewBox="0 0 {} {}">'
                   '<path d="{}"/></symbol>'.format(
                       symbol_id(char), width, height, "".join(segments)))
    out.append("</svg>")
    return "".join(out)


def symbol_id(char: str) -> str:
    return char if not char.islower() else char.upper() + "-lower"


APP_ICON = "/clues/shared/images/clue_scroll_(master).png"
APP_ICON_MOBILE = "/clues/shared/images/app_icon.png"
TOOLS: list[dict[str, str]] = [
    {
        "id": "light-box",
        "title": "Light Box",
        "icon": "/clues/light_box/images/light_box.png",
        "blurb": "Work out the switch presses that light every panel.",
    },
    {
        "id": "puzzle-box",
        "title": "Puzzle Box",
        "icon": "/clues/puzzle_box/images/puzzle_box.png",
        "blurb": "Solve the sliding tile puzzle box, move by move.",
    },
    {
        "id": "anagram",
        "title": "Anagram",
        "icon": "/clues/anagram/images/empty_scroll.png",
        "blurb": "Unscramble letters and phrases to find the correct NPC.",
    },
    {
        "id": "coordinates",
        "title": "Coordinates",
        "icon": "/clues/coordinates/images/sextant.png",
        "blurb": "Find the correct location using the given coordinates.",
    },
    {
        "id": "cryptic-clue",
        "title": "Cryptic Clue",
        "icon": "/clues/cryptic_clue/images/cake_of_guidance.png",
        "blurb": "Solve the cryptic clue to find the correct location.",
    },
    {
        "id": "falo-the-bard",
        "title": "Falo the Bard",
        "icon": "/clues/falo_the_bard/images/falo_the_bard.png",
        "blurb": "Find the correct item to bring to Falo the Bard.",
    },
    {
        "id": "emote-clue",
        "title": "Emote Clues",
        "icon": "/clues/emote_clue/images/mime.png",
        "blurb": "Find location and gear needed for an emote clue.",
    },
    {
        "id": "sherlock",
        "title": "Sherlock",
        "icon": "/clues/sherlock/images/sherlock.png",
        "blurb": "Complete Sherlock challenge scrolls.",
    },
    {
        "id": "hot-cold",
        "title": "Hot & Cold",
        "icon": "/clues/hot_cold/images/strange_device.png",
        "blurb": "Follow the hot and cold clues to find the treasure.",
    }
]

# The boxes the game has, each with a picture of its solved state.
PUZZLE_BOXES: list[dict[str, str]] = [
    {"id": ident, "title": title,
     "sprite": "/clues/puzzle_box/images/puzzle_box_{}_solved.png".format(ident)}
    for ident, title in (
        ("castle", "Castle"),
        ("cerberus", "Cerberus"),
        ("gnome_child", "Gnome Child"),
        ("tob", "Theatre of Blood"),
        ("tree", "Tree"),
        ("troll", "Troll"),
        ("zulrah", "Zulrah"),
    )
]

# Where the tiles sit inside a sprite, in its own pixels. All seven share it.
PUZZLE_BOX_SPRITE: dict[str, float] = {
    "width": 284, "height": 283,
    "cellX": 19, "cellY": 18, "pitch": 50, "cell": 46,
    "latticeX": 16.5, "latticeY": 15.5,
}

VALUES: dict[str, object] = {
    # -- identity ----------------------------------------------------------
    "app_name": "{} {}".format(BRAND_LEAD, BRAND_TAIL),
    "app_icon": APP_ICON,
    "app_icon_mobile": APP_ICON_MOBILE,
    "brand_lead": BRAND_LEAD,
    "brand_tail": BRAND_TAIL,
    "developer_credit": "Developed by Dragz",
    "app_description_lead": "Old School RuneScape clue scroll solving tools.",
    "app_description_tail": "Pick a tool to begin.",

    # -- home --------------------------------------------------------------
    "home_heading": "Tools",
    "home_hint": "Choose the clue step you are stuck on.",
    "btn_back": "All tools",
    "title_back": "Back to all tools",
    "toggle_sound": "Enable Sounds",

    # -- tool pages --------------------------------------------------------
    "tool_placeholder_heading": "Nothing here yet",
    "tool_placeholder_body": "This tool is still being built. The page, the route and the layout are in place, so the solver can drop straight in.",
    "msg_unknown_tool": "That tool does not exist.",
    # The local server's answer to a solver that failed unexpectedly. The
    # details go to the server's console, never to the page.
    "err_solver": "Something went wrong working that out. Try again, and if it keeps happening, restart the server.",

    # -- light box ---------------------------------------------------------
    "lb_prompt": "Use this step by step interactive light box to mimic lights and levers in game to find the final solution.",
    "lb_enter_start": "Enter your starting combination, then press lever A",
    "lb_step": "Lever {label}: tap every light that is on after pressing it.",
    "lb_step_count": "{n} lit",
    "lb_ready": "All eight levers recorded. Press Solve.",
    "lb_few_title": "Only {n} lit for lever {label}?",
    "lb_few_message": "A lever usually changes more lights than that, so this often means a light was missed.",
    "lb_few_note": "Moving on locks lever {label} in as it stands.",
    "btn_continue": "Continue anyway",
    "lb_solving": "Solving…",
    "lb_answer": "Press the levers in this order to solve:",
    "lb_answer_none": "Every light is already on.",
    "lb_light_label": "Light, row {r}, column {c}",
    "lb_lever_label": "Lever {label}",
    "btn_reset": "Reset",
    "btn_solve": "Solve",

    # -- puzzle box --------------------------------------------------------
    "pb_upload": "Upload Image",
    "pb_upload_hint": "Upload a screenshot of your scrambled puzzle box, or drop one here. You can also enter the board by hand.",
    "pb_enter_hand": "Enter board by hand",
    "pb_reading": "Reading…",
    "pb_shot_alt": "Your screenshot",
    "pb_crop_by_hand": "Crop by hand",
    "pb_crop_hint": "Drag the square over the puzzle box, frame and all. Drag its corner to resize it.",
    "pb_crop_label": "Crop square. Arrow keys move it; Shift and the arrow keys resize it.",
    "pb_crop_read": "Read This Area",
    "pb_retry": "Retry screenshot",
    # Verify's second row, after a reading; each has the long name above as
    # its aria-label.
    "pb_retry_short": "Retry",
    "pb_crop_short": "Crop",
    # Asked once a new screenshot has been chosen through Retry.
    "pb_retry_confirm_title": "Use this screenshot?",
    "pb_retry_confirm_message": "This replaces your current board with a reading of the new screenshot.",
    "pb_retry_confirm": "Use it",
    "pb_what_we_saw": "What we saw",
    "pb_what_we_read": "What we read",
    "pb_saw_label": "The part of your screenshot that was read",
    # Asked before a board that was set up is thrown away for a fresh start.
    "pb_start_over_title": "Start over?",
    "pb_start_over_message": "This clears your board so you can begin again.",
    "pb_start_over_confirm": "Start over",
    # Checked in the page before a screenshot is decoded or sent.
    "pb_err_file_too_big": "That file is too large. Choose a screenshot under 15 MB.",
    "pb_err_too_many_pixels": "That image is too large. Choose one under 30 megapixels, such as an ordinary screenshot.",
    "pb_puzzle_type": "Puzzle type",
    "pb_verify_hint": "Check this matches your puzzle box. Drag one tile onto another, or tap both, to swap them. Tap one tile twice to change it.",
    "pb_picker_title": "Which tile goes here?",
    "pb_empty_space": "Empty space",
    "pb_cell_label": "Row {r}, column {c}: {tile}",
    "pb_tile_label": "Tile {n}",
    "pb_next_tile_label": "Move tile {n} (next move)",
    "pb_duplicates": "Entered more than once: {tiles}",
    "pb_missing": "Missing: {tiles}",
    "pb_unsolvable": "This board cannot be solved. Two tiles are probably the wrong way round.",
    "pb_solving": "Solving…",
    "pb_already_solved": "This puzzle is already solved.",
    "pb_solved": "Puzzle solved!",
    "pb_move_of": "Move {x} of {y}",
    "btn_previous": "Previous",
    "btn_next": "Next",
    "btn_restart": "Restart",
    # Asked before Restart once 3 or more moves have been made.
    "pb_restart_title": "Restart?",
    "pb_restart_message": "This takes you back to the first move.",
    "pb_restart_confirm": "Restart",
    # Cancel on the walkthrough: everything goes, back to the start screen.
    "pb_cancel_puzzle_title": "Cancel this puzzle?",
    "pb_cancel_puzzle_message": "This clears your board, screenshot and solution and takes you back to the start.",
    "pb_cancel_puzzle_confirm": "Clear everything",
    "pb_show_all": "Show All Moves",
    "pb_modify_board": "Modify",
    "pb_modify_board_title": "Go back to the board you solved, to correct it and solve again",
    # Autoplay: makes the moves by itself, at the speed slider's pace.
    "pb_autoplay": "Autoplay",
    "pb_autoplay_stop": "Stop",
    # The countdown on the Autoplay button; {n} is 3, then 2, then 1.
    "pb_autoplay_count": "{n}...",
    # {n} is where the countdown starts (PuzzleBoxModel.autoplay's countFrom).
    "pb_autoplay_starting": "Autoplay starts after a count of {n}.",
    "pb_speed_label": "Autoplay speed",
    "pb_speed_slow": "Slow",
    "pb_speed_medium": "Medium",
    "pb_speed_fast": "Fast",
    # The slider's value as read out: the nearest stop's name, then the time.
    "pb_speed_valuetext": "{speed}, {s} seconds between moves",
    "pb_speed_valuetext_one": "{speed}, 1 second between moves",
    "pb_summary": "Solved in {n} moves.",
    "pb_summary_one": "Solved in 1 move.",
    "pb_next_move": "Slide tile {tile} {direction}",
    "pb_move_label": "Move {n}: tile {tile} {direction}",
    "pb_dir_up": "up",
    "pb_dir_down": "down",
    "pb_dir_left": "left",
    "pb_dir_right": "right",
    # Screenshot reading (solvers/puzzle_box_vision.py and its JS twin).
    "pb_err_no_puzzle": "Couldn't find a puzzle box in this screenshot. Crop it by hand.",
    "pb_err_no_blank": "Couldn't find the empty square. Crop the puzzle by hand, or enter the board by hand.",
    # Screenshot uploads to the local server (solvers/puzzle_box_recognize.py).
    "pb_err_needs_packages": "Reading screenshots on the local server needs numpy, scipy and Pillow: pip install -r requirements.txt",
    "pb_err_bad_upload": "The screenshot didn't upload properly. Choose it again.",
    "pb_err_format": "That file type isn't supported. Upload a PNG, JPEG or WebP screenshot.",
    "pb_err_damaged": "That image couldn't be opened. It may be damaged, so try another screenshot.",
    "pb_err_too_large": "That image is too large. Use one with no more than 4 million pixels, such as an ordinary screenshot.",
    "pb_err_bad_crop": "That crop doesn't fit inside the screenshot. Crop it again.",
    "pb_err_crop_no_puzzle": "Couldn't find the puzzle inside your crop. Try a tighter crop around the puzzle's frame, or enter the board by hand.",
    "pb_err_crop_no_blank": "Couldn't find the empty square inside your crop. Try a tighter crop around the puzzle's frame, or enter the board by hand.",
    # Only the page with no server behind it reads the sprites itself.
    "pb_err_references": "Couldn't load the puzzle pictures needed to read a screenshot. Reload the page and try again.",
    "pb_err_reading": "Something went wrong reading this screenshot. Try again, or enter the board by hand.",
    "pb_warn_unsolvable": "This reading can't be solved. Check the highlighted tiles.",
    "pb_warn_two_blanks": "More than one tile looks like the empty square. Check the highlighted tiles.",
    "pb_warn_puzzle_close": "This might be the {other} puzzle rather than {best}. Check the puzzle type.",

    # -- confirming something that throws work away ------------------------
    "btn_cancel": "Cancel",
    "btn_confirm": "Confirm",
    "msg_cannot_undo": "This cannot be undone.",
    "lb_reset_title": "Reset the board?",
    "lb_reset_message": "Every light and lever goes back to how it started.",
    "btn_confirm_reset": "Reset board",

    # -- shared controls ---------------------------------------------------
    "title_clear": "Clear",
    "msg_copy_failed": "Clipboard blocked by the browser",
    "toast_copied_suffix": " was copied to the clipboard",

    # -- timings (milliseconds; used by both the CSS and the scripts) ------
    "toast_ms": TOAST_MS,
    "toast_fade_ms": TOAST_FADE_MS,

    # -- data the scripts read ---------------------------------------------
    # Substituted into app.js as a bare literal, not inside a quoted string: JSON
    # is valid JS, whereas an apostrophe or quote in a blurb ("Falo the Bard's")
    # would end a string early and take the whole page down. "<" is escaped so no
    # value can close the <script> tag the standalone build inlines app.js into.
    "tools_json": json.dumps(TOOLS, separators=(",", ":")).replace("<", "\\u003c"),
    "puzzle_boxes_json": json.dumps(
        {"puzzles": PUZZLE_BOXES, "sprite": PUZZLE_BOX_SPRITE},
        separators=(",", ":")).replace("<", "\\u003c"),
    # The ids alone, for a script that draws nothing: the build inlines the
    # picture behind every sprite route, once for each place it is named.
    "puzzle_box_ids_json": json.dumps(
        [entry["id"] for entry in PUZZLE_BOXES],
        separators=(",", ":")).replace("<", "\\u003c"),
}

PLACEHOLDER = re.compile("[{]{2}([a-z0-9_]+)[}]{2}")


def render(text: str, where: str = "") -> str:
    values = dict(VALUES,
                  tool_scripts=tool_script_tags(),
                  glyph_symbols=glyph_symbols())
    missing = sorted({m.group(1) for m in PLACEHOLDER.finditer(text)} - set(values))
    if missing:
        raise KeyError("{}: no such value{}: {}".format(
            where or "template", "" if len(missing) == 1 else "s", ", ".join(missing)))
    return PLACEHOLDER.sub(lambda m: str(values[m.group(1)]), text)


if __name__ == "__main__":
    for key, value in dict(
            VALUES,
            tool_scripts=tool_script_tags(),
            glyph_symbols="<svg>...{} glyphs...</svg>".format(
                len(json.loads(GLYPH_DATA.read_text(encoding="utf-8"))["glyphs"]))).items():
        print("{:<24} {}".format(key, value))
