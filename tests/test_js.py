"""Runs the JavaScript unit tests (`tests/js/*.test.mjs`) under `node --test`.

The files under test carry {{...}} placeholders, so they are rendered into a
temporary folder first, and a real solver answer is written beside them. The
node tests find both through environment variables.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess

import pytest

import solvers
import ui
from boards import scramble
from conftest import ROOT


def test_node_unit_tests(tmp_path):
    executable = shutil.which("node")
    if executable is None:
        pytest.skip("node is not on PATH, so the JavaScript tests cannot be run")

    source = (ROOT / "web" / "tools" / "puzzle-box-model.js").read_text(encoding="utf-8")
    model = tmp_path / "puzzle-box-model.js"
    model.write_text(ui.render(source, model.name), encoding="utf-8")

    library = tmp_path / "sounds.js"
    library.write_text(ui.render(
        (ROOT / "web" / "sounds.js").read_text(encoding="utf-8"), library.name),
        encoding="utf-8")

    board = list(scramble(3, 80))
    fixture = tmp_path / "solution.json"
    fixture.write_text(json.dumps({
        "board": board,
        "solution": solvers.run("puzzle-box", {"board": board}),
        "puzzles": ui.PUZZLE_BOXES,
        "sprite": ui.PUZZLE_BOX_SPRITE,
    }), encoding="utf-8")

    # A glob, not the folder: node 25 takes a folder argument for a module to run.
    done = subprocess.run(
        [executable, "--test", "--test-reporter=tap", "tests/js/*.test.mjs"], cwd=ROOT,
        env=dict(os.environ, PB_MODEL_JS=str(model), PB_SOLUTION_JSON=str(fixture),
                 SOUNDS_JS=str(library)),
        capture_output=True, encoding="utf-8", timeout=60)
    output = done.stdout + done.stderr
    assert done.returncode == 0, output

    # Each test skips itself when its variable is missing, so a renamed variable
    # would skip them all and node would still pass: the counts must show they ran.
    summary = tap_summary(done.stdout)
    assert summary.get("skipped") == 0, output
    assert summary.get("pass", 0) > 0, output
    assert summary.get("fail") == 0, output


def tap_summary(tap: str) -> dict[str, int]:
    """The counts at the end of node's TAP report: "# pass 12" -> {"pass": 12}."""
    return {match.group(1): int(match.group(2))
            for match in re.finditer(r"^# (\w+) (\d+)$", tap, re.MULTILINE)}
