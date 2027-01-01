"""The sound library, web/sounds.js: it lists every sound in clues/*/audio/, it is
the only place in the page that knows about sound, and the standalone build
inlines each sound once."""

from __future__ import annotations

import re

import pytest

import build_standalone
import ui
from conftest import ROOT

WEB = ROOT / "web"
LIBRARY_FILE = WEB / "sounds.js"
ROUTE = re.compile(r'"(/clues/[^"]+?/audio/[^"]+)"')

# What only the sound library may do: name a sound's route, make an audio
# element or context, or keep the sound setting. "/audio/" is a route; ui.py's
# MIME types ("audio/mpeg") have no slash in front, so they do not match.
BANNED = re.compile(
    r"/audio/"
    r"|new\s+(?:window\.)?Audio\b"
    r"|createElement\(\s*[\"']audio[\"']"
    r"|<audio\b"
    r"|AudioContext"
    r"|playSound"
    r"|localStorage.*sound",
    re.IGNORECASE)


def library_routes() -> list[str]:
    return ROUTE.findall(LIBRARY_FILE.read_text(encoding="utf-8"))


def test_library_and_audio_folder_match():
    routes = library_routes()
    files = sorted(route for route in ui.assets() if "/audio/" in route)
    assert sorted(routes) == files


@pytest.mark.parametrize("line", [
    'const s = "/audio/board_reset.wav";',
    "new Audio(src)",
    "const a = new window.Audio(src);",
    'document.createElement("audio")',
    "document.createElement( 'audio' )",
    '<audio src="x.wav"></audio>',
    "<AUDIO controls>",
    "new AudioContext()",
    "new webkitAudioContext()",
    'localStorage.setItem("clue-helper.sound", "1")',
])
def test_the_ban_catches(line):
    assert BANNED.search(line)


@pytest.mark.parametrize("line", [
    '    ".mp3": "audio/mpeg",',
    '    ".wav": "audio/wav",',
    '    "toggle_sound": "Enable Sounds",',
    "Sounds.play(Sounds.LIBRARY.puzzleBox.tileMoved);",
])
def test_the_ban_lets_through(line):
    assert not BANNED.search(line)


def test_nothing_about_sound_is_defined_outside_the_library():
    scanned = [p for p in WEB.rglob("*.js") if p != LIBRARY_FILE]
    scanned += [WEB / "index.html", ROOT / "ui.py"] + ui.offline_scripts()
    found = [
        "{}:{}: {}".format(path.relative_to(ROOT).as_posix(), number, line.strip())
        for path in scanned
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if BANNED.search(line)
    ]
    assert not found, "\n".join(found)


def test_standalone_inlines_each_sound_once(tmp_path):
    out = tmp_path / "page.html"
    build_standalone.main(["--out", str(out)])
    page = out.read_text(encoding="utf-8")

    assert '"/clues/' not in page
    assert 'src="/sounds.js"' not in page
    routes = library_routes()
    assert routes
    for route in routes:
        uri = build_standalone.data_uri(ui.assets()[route])
        assert page.count(uri) == 1, route
    # The library has to run before anything that plays through it.
    assert page.index("window.Sounds") < page.index("window.registerTool")
