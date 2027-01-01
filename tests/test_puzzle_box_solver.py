"""Board validation, solvability, the staged search and the steps of the Puzzle Box solver."""

from __future__ import annotations

import json
import statistics
import time
import tracemalloc

import pytest

import clues
import ui
from boards import apply_blank_moves, random_solvable, scramble
from clues.puzzle_box.solvers import puzzle_box
from clues.puzzle_box.solvers.puzzle_box import (SIZE, SOLVED, STAGES, SolverLimitError, build_steps,
                                is_solvable, parse_board, place, replay, solve, solve_moves)


def swapped(a: int, b: int) -> list[int]:
    """The solved board with tiles `a` and `b` trading places."""
    board = list(SOLVED)
    i, j = board.index(a), board.index(b)
    board[i], board[j] = board[j], board[i]
    return board


def replaced(tile: int, other) -> list:
    """The solved board with `tile` overwritten by `other`."""
    return [other if cell == tile else cell for cell in SOLVED]


def test_solved_board_layout():
    assert SIZE == 5
    assert SOLVED == tuple(range(1, 25)) + (0,)


def test_parse_returns_a_tuple():
    assert parse_board(list(SOLVED)) == SOLVED


@pytest.mark.parametrize("value", [[], list(range(24)), list(range(26)), None, 25])
def test_parse_rejects_wrong_length(value):
    with pytest.raises(ValueError, match="25"):
        parse_board(value)


@pytest.mark.parametrize("cell", ["x", 1.5, True, None])
def test_parse_rejects_non_integers(cell):
    with pytest.raises(ValueError, match="whole number"):
        parse_board(replaced(1, cell))


def test_parse_rejects_duplicates():
    with pytest.raises(ValueError, match="Tile 7 appears twice"):
        parse_board(replaced(8, 7))


def test_parse_rejects_missing():
    with pytest.raises(ValueError, match="tile 9 is missing"):
        parse_board(replaced(9, 0))


@pytest.mark.parametrize("cell", [25, -1])
def test_parse_rejects_out_of_range(cell):
    with pytest.raises(ValueError, match="not a tile"):
        parse_board(replaced(1, cell))


def test_solved_is_solvable():
    assert is_solvable(SOLVED)


def test_single_swap_unsolvable():
    assert not is_solvable(tuple(swapped(1, 2)))


def test_one_slide_solvable():
    assert is_solvable(tuple(swapped(0, 24)))


def test_vertical_slide_solvable():
    board = tuple(swapped(0, 20))
    assert (board.index(0), board.index(20)) == (19, 24)
    assert is_solvable(board)


def assert_solves(board) -> list[int]:
    """Solves `board` and replays the answer. The replay rejects any non-adjacent move."""
    moves = solve_moves(board)
    assert apply_blank_moves(board, moves) == SOLVED
    return moves


def test_solved_board_needs_no_moves():
    assert solve_moves(SOLVED) == []


def test_one_move_away():
    assert len(assert_solves(apply_blank_moves(SOLVED, [23]))) == 1


def test_several_moves_away():
    assert_solves(scramble(1, 10))


@pytest.mark.parametrize("seed", range(100))
def test_random_walk_boards(seed):
    assert_solves(scramble(seed, [1, 5, 20, 100, 1000, 10000][seed % 6]))


def test_blank_in_every_position():
    for position in range(25):
        board = random_solvable(position)
        row, column = divmod(board.index(0), SIZE)
        to_row, to_column = divmod(position, SIZE)
        walk = []
        while row != to_row:
            row += 1 if to_row > row else -1
            walk.append(row * SIZE + column)
        while column != to_column:
            column += 1 if to_column > column else -1
            walk.append(row * SIZE + column)
        board = apply_blank_moves(board, walk)
        assert board.index(0) == position
        assert_solves(board)


@pytest.mark.parametrize("seed", range(50))
def test_difficult_uniform_scrambles(seed):
    assert_solves(random_solvable(seed))


def test_deterministic():
    board = random_solvable(7)
    assert solve_moves(board) == solve_moves(board)


def test_never_moves_locked_or_diagonal():
    board = random_solvable(3)
    blanks = [board.index(0)] + solve_moves(board)
    for before, after in zip(blanks, blanks[1:]):
        same_row = before // SIZE == after // SIZE
        assert (same_row and abs(before - after) == 1) or abs(before - after) == SIZE

    # The same stages again, to see what each one had locked when it moved.
    current, locked, moves = board, set(), []
    for targets in STAGES:
        stage = place(current, targets, frozenset(locked))
        assert not locked.intersection(stage)
        current = apply_blank_moves(current, stage)
        moves += stage
        locked.update(targets.values())
    assert moves == solve_moves(board)


def test_unsolvable_board_is_refused():
    with pytest.raises(ValueError, match="can't be solved"):
        solve_moves(tuple(swapped(1, 2)))


def test_stage_limit(monkeypatch):
    monkeypatch.setattr(puzzle_box, "MAX_STAGE_STATES", 10)
    with pytest.raises(SolverLimitError):
        solve_moves(random_solvable(0))


def test_performance(capsys):
    boards = [random_solvable(seed) for seed in range(100)]
    counts, times = [], []
    for board in boards:
        start = time.perf_counter()
        moves = solve_moves(board)
        times.append(time.perf_counter() - start)
        counts.append(len(moves))

    # A second pass, because tracing allocations slows the solver it would be timing.
    tracemalloc.start()
    try:
        for board in boards:
            solve_moves(board)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()

    with capsys.disabled():
        print("\nmoves min/median/max: {}/{}/{}".format(
            min(counts), statistics.median(counts), max(counts)))
        print("time ms min/median/max: {:.1f}/{:.1f}/{:.1f}".format(
            min(times) * 1000, statistics.median(times) * 1000, max(times) * 1000))
        print("tracemalloc peak: {:.2f} MB".format(peak / 1e6))

    assert max(times) < 1.0
    assert peak < 50e6


def test_solve_already_solved():
    assert solve({"board": list(SOLVED)}) == {
        "ok": True, "puzzle": None, "totalMoves": 0, "steps": [], "message": "already solved"}


def test_step_schema_one_move():
    board = apply_blank_moves(SOLVED, [23])
    answer = solve({"board": list(board), "puzzle": "zulrah"})
    assert answer == {
        "ok": True,
        "puzzle": "zulrah",
        "totalMoves": 1,
        "steps": [{"step": 1, "tile": 24, "from": 24, "to": 23, "direction": "left",
                   "boardBefore": list(board), "boardAfter": list(SOLVED)}],
        "message": "solved in 1 move",
    }


def test_message_counts_moves():
    answer = solve({"board": list(apply_blank_moves(SOLVED, [23, 22]))})
    assert answer["message"] == "solved in 2 moves"


def test_direction_is_tile_motion():
    # A tile at 18 moving into a blank at 23.
    step = build_steps(apply_blank_moves(SOLVED, [23]), [18])[0]
    assert (step["tile"], step["from"], step["to"], step["direction"]) == (19, 18, 23, "down")


@pytest.mark.parametrize("start, direction", [(7, "down"), (17, "up"), (11, "right"),
                                              (13, "left")])
def test_every_direction(start, direction):
    board = apply_blank_moves(SOLVED, [23, 22, 17, 12])
    assert build_steps(board, [start])[0]["direction"] == direction


@pytest.mark.parametrize("seed", range(100))
def test_replay_every_random_board(seed):
    board = scramble(seed, 1000)
    steps = solve({"board": list(board)})["steps"]
    assert replay(board, steps) == SOLVED
    previous = list(board)
    for number, step in enumerate(steps, 1):
        assert step["step"] == number
        assert step["boardBefore"] == previous
        previous = step["boardAfter"]
    assert previous == list(SOLVED)


def test_replay_rejects_tampered():
    board = random_solvable(5)
    steps = solve({"board": list(board)})["steps"]
    middle = len(steps) // 2
    with pytest.raises(RuntimeError):
        replay(board, steps[:middle] + steps[middle + 1:])
    with pytest.raises(RuntimeError):
        replay(board, steps[:-1])


@pytest.mark.parametrize("key, value", [
    ("tile", 0), ("from", 0), ("to", 0), ("direction", "up"),
    ("boardBefore", list(SOLVED)), ("boardAfter", [0] * 25),
])
def test_replay_rejects_a_wrong_field(key, value):
    board = apply_blank_moves(SOLVED, [23])
    step = dict(build_steps(board, [24])[0], **{key: value})
    with pytest.raises(RuntimeError):
        replay(board, [step])


def test_replay_rejects_a_jump():
    # A tile two cells from the space, with every other field consistent with it.
    board = apply_blank_moves(SOLVED, [23, 22])
    after = list(board)
    after[22], after[24] = after[24], 0
    step = {"step": 1, "tile": board[24], "from": 24, "to": 22, "direction": "left",
            "boardBefore": list(board), "boardAfter": after}
    with pytest.raises(RuntimeError, match="not a legal"):
        replay(board, [step])


def test_solve_checks_its_own_steps(monkeypatch):
    monkeypatch.setattr(puzzle_box, "solve_moves", lambda board: [])
    with pytest.raises(RuntimeError):
        solve({"board": list(apply_blank_moves(SOLVED, [23]))})


def test_solve_errors_are_ok_false():
    with pytest.raises(ValueError, match="25"):
        clues.run("puzzle-box", {"board": [1]})
    with pytest.raises(ValueError, match="can't be solved"):
        clues.run("puzzle-box", {"board": swapped(1, 2)})


@pytest.mark.parametrize("puzzle", ["dragon", "", 3, ["zulrah"]])
def test_solve_rejects_unknown_puzzle(puzzle):
    with pytest.raises(ValueError, match="puzzle box"):
        solve({"board": list(SOLVED), "puzzle": puzzle})


def test_solve_accepts_every_listed_puzzle():
    for entry in ui.PUZZLE_BOXES:
        assert solve({"board": list(SOLVED), "puzzle": entry["id"]})["puzzle"] == entry["id"]
    assert solve({"board": list(SOLVED), "puzzle": None})["puzzle"] is None


def test_limit_never_partial(monkeypatch):
    monkeypatch.setattr(puzzle_box, "MAX_STAGE_STATES", 10)
    with pytest.raises(SolverLimitError):
        solve({"board": list(random_solvable(0))})


def test_puzzle_box_list_reaches_the_page():
    assert [entry["id"] for entry in ui.PUZZLE_BOXES] == [
        "castle", "cerberus", "gnome_child", "tob", "tree", "troll", "zulrah"]
    assets = ui.assets()
    assert all(entry["sprite"] in assets for entry in ui.PUZZLE_BOXES)
    assert json.loads(ui.VALUES["puzzle_boxes_json"]) == {
        "puzzles": ui.PUZZLE_BOXES, "sprite": ui.PUZZLE_BOX_SPRITE}
