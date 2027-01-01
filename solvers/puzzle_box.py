"""The Puzzle Box solver: a 5x5 sliding puzzle.

A board is 25 numbers read row by row from the top left, positions 0 to 24.
Each number is the tile sitting there, and 0 is the empty space.

Why boards are checked so strictly
----------------------------------
The board comes from a screenshot reading that the player may have corrected by
hand, so a tile entered twice or left out is an ordinary mistake. It is caught
here, with a message naming the tile, before any solving starts.

Why solvability can be decided up front
---------------------------------------
Only half of all arrangements can be reached by sliding. Count the inversions:
pairs of tiles, ignoring the empty space, where the larger number comes first.
A sideways slide leaves that order alone, and an up or down slide moves one
tile past four others, which changes the count by an even amount because the
width is odd. The solved board has none, so a board can be solved if and only
if its count is even. An odd count usually means two tiles were misread.

Why the board is solved in stages
---------------------------------
Searching the whole board at once is out of reach: it has about 7.8 * 10^24
arrangements. So the tiles go home a few at a time, in the order of STAGES: the
top two rows, then the bottom three a column at a time, then the last 2x2. Each
stage is a breadth-first search that follows only the tiles it is placing and
the empty space, which keeps it to a few thousand states. Its targets are then
locked, and later stages never move them.

The last two tiles of a line are placed together. One at a time, the first would
have to be moved out of the way again to let the second in. The answer is the
shortest for each stage, not for the board as a whole.

The search order is fixed, so a board always gets the same moves. The offline
JavaScript solver has to match them move for move.

Why the answer is replayed
--------------------------
The player follows the steps on a real puzzle, where one wrong slide spoils
every step after it. So the finished list is played through from the given
board, each step checked, and nothing is returned unless it ends solved.
"""

from __future__ import annotations

from collections import deque

import ui

SIZE = 5
CELLS = SIZE * SIZE
SOLVED: tuple[int, ...] = tuple(range(1, CELLS)) + (0,)

# A guard against a runaway search. No stage comes near it.
MAX_STAGE_STATES = 50_000

# How far a tile's position changes -> the way it slid.
DIRECTIONS: dict[int, str] = {-SIZE: "up", SIZE: "down", -1: "left", 1: "right"}

# The offline JavaScript solver sends the same strings.
MESSAGE_ALREADY_SOLVED = "already solved"
MESSAGE_SOLVED_ONE = "solved in 1 move"
MESSAGE_SOLVED_MANY = "solved in {} moves"
ERROR_UNKNOWN_PUZZLE = "That puzzle box isn't one I know. Pick one from the list."

# Tile -> target position, one dict per stage.
STAGES: tuple[dict[int, int], ...] = (
    {1: 0}, {2: 1}, {3: 2}, {4: 3, 5: 4},
    {6: 5}, {7: 6}, {8: 7}, {9: 8, 10: 9},
    {11: 10}, {16: 15, 21: 20},
    {12: 11}, {17: 16, 22: 21},
    {13: 12}, {18: 17, 23: 22},
    {14: 13, 15: 14},
    {19: 18, 20: 19, 24: 23},
)


def _neighbours(position: int) -> tuple[int, ...]:
    """The positions next to `position`, always in the order up, down, left, right."""
    row, column = divmod(position, SIZE)
    steps = ((row - 1, column), (row + 1, column), (row, column - 1), (row, column + 1))
    return tuple(r * SIZE + c for r, c in steps if 0 <= r < SIZE and 0 <= c < SIZE)


NEIGHBOURS: tuple[tuple[int, ...], ...] = tuple(map(_neighbours, range(CELLS)))


class SolverLimitError(ValueError):
    """A stage searched more states than it is allowed to."""


def _name(tile: int) -> str:
    return "tile {}".format(tile) if tile else "the empty space"


def parse_board(value) -> tuple[int, ...]:
    if not isinstance(value, (list, tuple)) or len(value) != CELLS:
        raise ValueError("The board must be a list of {} tiles.".format(CELLS))

    for position, tile in enumerate(value):
        where = "Row {}, column {}".format(position // SIZE + 1, position % SIZE + 1)
        # bool is an int to Python, but True is not tile 1.
        if type(tile) is not int:
            raise ValueError("{} must be a whole number from 0 to {}.".format(where, CELLS - 1))
        if not 0 <= tile < CELLS:
            raise ValueError("{}: {} is not a tile. Tiles are 1 to {}, and 0 is the empty space."
                             .format(where, tile, CELLS - 1))

    # 25 in-range numbers: one can only be missing if another is repeated.
    for tile in value:
        count = value.count(tile)
        if count > 1:
            missing = next(other for other in range(CELLS) if other not in value)
            times = "twice" if count == 2 else "{} times".format(count)
            message = "{} appears {} and {} is missing.".format(_name(tile), times, _name(missing))
            raise ValueError(message[0].upper() + message[1:])

    return tuple(value)


def is_solvable(board: tuple[int, ...]) -> bool:
    tiles = [tile for tile in board if tile]
    inversions = sum(first > later
                     for index, first in enumerate(tiles)
                     for later in tiles[index + 1:])
    return inversions % 2 == 0


def place(board: tuple[int, ...], targets: dict[int, int],
          locked: frozenset[int]) -> list[int]:
    """The fewest blank moves that put every tile in `targets` on its position.

    The empty space never enters a `locked` position. Returns the position it
    moves to at each step.
    """
    goal = tuple(targets.values())
    # A state is where each target tile is, then where the empty space is.
    start = tuple(board.index(tile) for tile in targets) + (board.index(0),)
    if start[:-1] == goal:
        return []

    came_from = {start: None}
    queue = deque([start])
    while queue:
        state = queue.popleft()
        blank = state[-1]
        for target in NEIGHBOURS[blank]:
            if target in locked:
                continue
            # A followed tile on `target` slides into the space the blank left.
            following = tuple(blank if position == target else position
                              for position in state[:-1]) + (target,)
            if following in came_from:
                continue
            came_from[following] = state
            if len(came_from) > MAX_STAGE_STATES:
                raise SolverLimitError("The solver gave up: this arrangement took too long "
                                       "to search.")
            if following[:-1] == goal:
                moves = []
                while following != start:
                    moves.append(following[-1])
                    following = came_from[following]
                return moves[::-1]
            queue.append(following)

    raise RuntimeError("No way to place tiles {} was found.".format(list(targets)))


def solve_moves(board: tuple[int, ...]) -> list[int]:
    """The position the empty space moves to at each step of solving `board`."""
    if not is_solvable(board):
        raise ValueError("This arrangement can't be solved. Two tiles are probably the wrong "
                         "way round, so check the board.")

    cells = list(board)
    blank = cells.index(0)
    locked: set[int] = set()
    moves: list[int] = []
    for targets in STAGES:
        for target in place(tuple(cells), targets, frozenset(locked)):
            cells[blank], cells[target] = cells[target], 0
            blank = target
            moves.append(target)
        locked.update(targets.values())
    return moves


def build_steps(board: tuple[int, ...], blank_moves: list[int]) -> list[dict]:
    """The blank moves from `solve_moves` as the slides the player makes."""
    cells = list(board)
    blank = cells.index(0)
    steps = []
    for number, target in enumerate(blank_moves, 1):
        tile = cells[target]
        before = cells[:]
        cells[blank], cells[target] = tile, 0
        steps.append({
            "step": number,
            "tile": tile,
            "from": target,
            "to": blank,
            "direction": DIRECTIONS[blank - target],
            "boardBefore": before,
            "boardAfter": cells[:],
        })
        blank = target
    return steps


def replay(board: tuple[int, ...], steps: list[dict]) -> tuple[int, ...]:
    """Plays `steps` from `board`. Raises unless every one is legal and it ends solved."""
    cells = list(board)
    for number, step in enumerate(steps, 1):
        blank = cells.index(0)
        source = step["from"]
        legal = (source in NEIGHBOURS[blank]
                 and step["to"] == blank
                 and step["tile"] == cells[source]
                 and step["direction"] == DIRECTIONS[blank - source]
                 and step["boardBefore"] == cells)
        if legal:
            cells[blank], cells[source] = cells[source], 0
        if not legal or step["boardAfter"] != cells:
            raise RuntimeError("Step {} is not a legal slide.".format(number))

    if tuple(cells) != SOLVED:
        raise RuntimeError("The steps do not end on the solved board.")
    return tuple(cells)


def solve(request: dict) -> dict:
    puzzle = request.get("puzzle")
    if puzzle is not None and puzzle not in [entry["id"] for entry in ui.PUZZLE_BOXES]:
        raise ValueError(ERROR_UNKNOWN_PUZZLE)

    board = parse_board(request.get("board"))
    steps = build_steps(board, solve_moves(board))
    replay(board, steps)

    total = len(steps)
    if not total:
        message = MESSAGE_ALREADY_SOLVED
    elif total == 1:
        message = MESSAGE_SOLVED_ONE
    else:
        message = MESSAGE_SOLVED_MANY.format(total)
    return {"ok": True, "puzzle": puzzle, "totalMoves": total, "steps": steps,
            "message": message}
