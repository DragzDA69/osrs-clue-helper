"""Where a clue's files live: everything for one clue under clues/<clue>/.

    clues/<clue>/images/   its sprites        served at /clues/<clue>/images/...
    clues/<clue>/audio/    its sounds         served at /clues/<clue>/audio/...
    clues/<clue>/solvers/  its Python solver and the JS twin the standalone page runs
    clues/<clue>/steps.json  its step data, where it has any
    clues/shared/          the images and sounds that belong to no one clue

An asset's route is its path in the repo, so a route says where the file is.
"""

from __future__ import annotations

import re

import build_standalone
import server
import ui
from conftest import ROOT

CLUES = ROOT / "clues"
FEATURES = sorted(tool["id"].replace("-", "_") for tool in ui.TOOLS)
# Where these files used to be. git leaves a folder's __pycache__ behind when
# switching branches, so only real files count as the folder still being there.
OLD = ["docs/images", "docs/audio", "steps", "solvers", "web/offline"]
OLD_IMPORT = re.compile(r"^\s*(?:import solvers\b|from solvers\b)", re.M)
OLD_ROUTE = re.compile(r"[\"'(]/(?:images|audio)/")


def test_every_clue_has_its_folders():
    missing = [
        "{}/{}".format(name, part)
        for name in FEATURES for part in ("images", "solvers", "audio")
        if not (CLUES / name / part).is_dir()
    ]
    missing += ["shared/" + part for part in ("images", "audio")
                if not (CLUES / "shared" / part).is_dir()]
    assert FEATURES and not missing, missing


def test_no_folder_is_empty():
    # git keeps no empty folder, so each needs a file, if only a .gitkeep.
    empty = [p.relative_to(ROOT).as_posix() for p in CLUES.glob("*/*")
             if p.is_dir() and not any(p.iterdir())]
    assert not empty, empty


def test_steps_live_with_their_clue():
    assert sorted(p.parent.name for p in CLUES.glob("*/steps.json")) == [
        "anagram", "coordinates", "cryptic_clue", "emote_clue", "falo_the_bard",
        "hot_cold", "sherlock"]


def test_old_locations_are_gone():
    left = [old for old in OLD
            if any(p.is_file() and "__pycache__" not in p.parts for p in (ROOT / old).rglob("*"))]
    assert not left, left


def test_nothing_imports_the_old_solvers_package():
    # A stray solvers/__pycache__ makes `import solvers` an empty namespace
    # package, which would fail only later, when something is looked up in it.
    sources = [p for p in ROOT.rglob("*.py")
               if ".superpowers" not in p.parts and "__pycache__" not in p.parts]
    found = [p.relative_to(ROOT).as_posix() for p in sources
             if OLD_IMPORT.search(p.read_text(encoding="utf-8"))]
    assert not found, found


def test_asset_routes_are_repo_paths():
    found = ui.assets()
    assert found
    for route, path in found.items():
        assert path == ui.asset_path(route) == ROOT / route[1:], route
        assert path.relative_to(CLUES).parts[1] in ("images", "audio"), route


def test_only_images_and_audio_are_served():
    routes = server.build_static()
    clue_routes = [route for route in routes if route.startswith("/clues/")]
    assert clue_routes
    assert not any(route.endswith((".py", ".js", ".json")) for route in clue_routes)
    assert "/clues/light_box/images/light_on.png" in routes
    assert "/images/light_box/light_on.png" not in routes


def test_no_old_style_routes_remain():
    sources = [p for p in (ROOT / "web").rglob("*") if p.suffix in (".js", ".css", ".html")]
    sources += [ROOT / "ui.py"] + sorted(CLUES.rglob("*.js"))
    found = [
        "{}:{}: {}".format(path.relative_to(ROOT).as_posix(), number, line.strip())
        for path in sources
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if OLD_ROUTE.search(line)
    ]
    assert not found, "\n".join(found)


def test_build_flags_unknown_clue_route():
    assert build_standalone.check_assets('url("/clues/light_box/images/nope.png")') == [
        "/clues/light_box/images/nope.png"]


def test_offline_scripts_found():
    # File-name order: the standalone build inlines them in this order.
    assert [p.name for p in ui.offline_scripts()] == [
        "light-box.js", "puzzle-box-recognize.js", "puzzle-box.js"]
    assert ui.offline_script("puzzle-box.js") == CLUES / "puzzle_box" / "solvers" / "puzzle-box.js"


def test_offline_script_names_are_unique():
    # The node fixture and the build find a script by its name alone.
    names = [p.name for p in ui.offline_scripts()]
    assert len(names) == len(set(names)), names
