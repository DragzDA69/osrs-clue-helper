"""Every clue's folder, and the registry of the Python behind the tools.

Each clue keeps its solvers in clues/<clue>/solvers/, one module per tool.

A solver module defines `solve(request: dict) -> dict` and is registered here
under the same id the tool carries in ui.py's TOOLS. The page posts to
/api/solve/<id>, and server.py hands the body straight to that function.

The contract both ways is plain JSON:

    request   whatever the tool's page put in the body, already parsed
    response  {"ok": True, ...} on success
              a raised ValueError for anything the user can fix -- the message
              is shown to them as-is, so write it for them

Adding a tool means dropping a module in clues/<clue>/solvers/ and naming it
in MODULES below, as a path under this package.
"""

from __future__ import annotations

import importlib
import sys

# id -> the module under clues/ that answers for it.
MODULES: dict[str, str] = {
    "light-box": "light_box.solvers.light_box",
    "puzzle-box": "puzzle_box.solvers.puzzle_box",
    "puzzle-box-recognize": "puzzle_box.solvers.puzzle_box_recognize",
}

_loaded: dict[str, object] = {}


def reload() -> None:
    """Reloads every module under clues/ imported so far, helpers included.

    Runs before the package itself is reloaded (server.reload_sources), since
    that starts `_loaded` afresh. Sorted, so puzzle_box is reloaded before
    puzzle_box_vision, which imports from it.
    """
    prefix = __name__ + "."
    for name in sorted(sys.modules):
        module = sys.modules[name]
        if name.startswith(prefix) and module is not None:
            importlib.reload(module)
    _loaded.clear()


def get(tool: str):
    if tool not in MODULES:
        raise LookupError("No solver for '{}'.".format(tool))
    if tool not in _loaded:
        _loaded[tool] = importlib.import_module(__name__ + "." + MODULES[tool])
    return _loaded[tool]


def max_body(tool: str, default: int) -> int:
    """The largest request body `tool` takes: its MAX_REQUEST_BYTES, if it names one."""
    try:
        module = get(tool)
    except Exception:  # noqa: BLE001 - unknown or broken: run() reports it
        return default
    return getattr(module, "MAX_REQUEST_BYTES", default)


def run(tool: str, request: dict) -> dict:
    return get(tool).solve(request)
