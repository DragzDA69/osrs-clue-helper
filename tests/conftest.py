"""Puts the repo root on sys.path, so tests import `solvers` the way server.py does.

Also holds the `node` fixture, which runs the offline JavaScript solvers so their
answers can be compared with the Python ones.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import ui  # noqa: E402  (needs the path above)

RUNNER = ROOT / "tests" / "js" / "run_offline.mjs"


def _node_runner(directory: Path):
    executable = shutil.which("node")
    if executable is None:
        pytest.skip("node is not on PATH, so the JavaScript solvers cannot be run")

    def run(script: str, tool: str, payload: dict, append: str = "", stderr: bool = False):
        # The build fills in the {{...}} placeholders, so node gets the file the same way.
        source = (ROOT / "web" / "offline" / script).read_text(encoding="utf-8")
        rendered = directory / script
        rendered.write_text(ui.render(source, script) + "\n" + append, encoding="utf-8")
        done = subprocess.run([executable, str(RUNNER), str(rendered), tool],
                              input=json.dumps(payload), capture_output=True,
                              encoding="utf-8", timeout=120)
        assert done.returncode == 0, done.stderr
        answer = json.loads(done.stdout)
        return (answer, done.stderr) if stderr else answer

    return run


@pytest.fixture
def node(tmp_path):
    """`node(script, tool, payload)` asks `tool` of web/offline/`script` to answer `payload`.

    `append` is extra JavaScript added after the file, for changing a setting.
    `tool` may also be one of run_offline.mjs's modes, such as "--pixels". With
    `stderr=True` it gives (answer, what node wrote to stderr).
    """
    return _node_runner(tmp_path)


@pytest.fixture(scope="module")
def node_module(tmp_path_factory):
    """`node`, shared by a whole test module, for one run whose answer many tests check."""
    return _node_runner(tmp_path_factory.mktemp("node"))
