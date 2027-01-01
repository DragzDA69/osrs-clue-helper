"""The offline JavaScript Puzzle Box solver answers exactly as the Python one does."""

from __future__ import annotations

import pytest

import clues
import ui
from boards import apply_blank_moves, random_solvable, scramble
from clues.puzzle_box.solvers.puzzle_box import SOLVED

SCRIPT, TOOL = "puzzle-box.js", "puzzle-box"

# Every listed box in turn, then none chosen.
PUZZLES = [entry["id"] for entry in ui.PUZZLE_BOXES] + [None]

BOARDS = ([pytest.param(scramble(seed, [1, 5, 20, 100, 1000, 10000][seed % 6]), seed,
                        id="walk-{}".format(seed)) for seed in range(100)]
          + [pytest.param(random_solvable(seed), seed, id="shuffle-{}".format(seed))
             for seed in range(20)]
          + [pytest.param(SOLVED, 0, id="solved"),
             pytest.param(apply_blank_moves(SOLVED, [23]), 1, id="one-move")])


def python_answer(request: dict) -> dict:
    """What server.py would send back for `request`."""
    try:
        return clues.run(TOOL, request)
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}


def replaced(tile: int, other) -> list:
    """The solved board with `tile` overwritten by `other`."""
    return [other if cell == tile else cell for cell in SOLVED]


# No whole floats such as 1.0: JSON.parse cannot tell them from 1.
INVALID = {
    "no-board": {},
    "empty": {"board": []},
    "too-short": {"board": list(range(24))},
    "too-long": {"board": list(range(26))},
    "null-board": {"board": None},
    "number-board": {"board": 25},
    "string-cell": {"board": replaced(1, "x")},
    "fraction-cell": {"board": replaced(1, 1.5)},
    "true-cell": {"board": replaced(1, True)},
    "null-cell": {"board": replaced(1, None)},
    "too-big": {"board": replaced(1, 25)},
    "negative": {"board": replaced(1, -1)},
    "duplicate": {"board": replaced(8, 7)},
    "missing": {"board": replaced(9, 0)},
    "two-spaces-first": {"board": replaced(1, 0)},
    "three-times": {"board": [5 if cell in (8, 9) else cell for cell in replaced(5, 5)]},
    "unsolvable": {"board": [2, 1] + list(SOLVED[2:])},
    "unknown-puzzle": {"board": list(SOLVED), "puzzle": "dragon"},
    "blank-puzzle": {"board": list(SOLVED), "puzzle": ""},
    "number-puzzle": {"board": list(SOLVED), "puzzle": 3},
    "list-puzzle": {"board": list(SOLVED), "puzzle": ["zulrah"]},
}


@pytest.mark.parametrize("board, seed", BOARDS)
def test_js_matches_python(node, board, seed):
    request = {"board": list(board), "puzzle": PUZZLES[seed % len(PUZZLES)]}
    assert node(SCRIPT, TOOL, request) == clues.run(TOOL, request)


@pytest.mark.parametrize("request_", INVALID.values(), ids=INVALID.keys())
def test_js_errors_match(node, request_):
    expected = python_answer(request_)
    assert expected["ok"] is False
    assert node(SCRIPT, TOOL, request_) == expected


def test_js_stage_limit_matches(node, monkeypatch):
    request = {"board": list(random_solvable(0))}
    monkeypatch.setattr(clues.get(TOOL), "MAX_STAGE_STATES", 10)
    expected = python_answer(request)
    assert expected["ok"] is False
    assert node(SCRIPT, TOOL, request,
                append="window.PuzzleBoxSolver.MAX_STAGE_STATES = 10;") == expected
