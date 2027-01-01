"""Boards for the Puzzle Box tests. A move is the position the empty space goes to."""

from __future__ import annotations

import random

from clues.puzzle_box.solvers.puzzle_box import CELLS, SIZE, SOLVED, is_solvable


def neighbours(position: int) -> list[int]:
    row, column = divmod(position, SIZE)
    steps = ((row - 1, column), (row + 1, column), (row, column - 1), (row, column + 1))
    return [r * SIZE + c for r, c in steps if 0 <= r < SIZE and 0 <= c < SIZE]


def apply_blank_moves(board, moves) -> tuple:
    """`board` after sliding the empty space through `moves`. Each must be adjacent."""
    cells = list(board)
    blank = cells.index(0)
    for target in moves:
        assert target in neighbours(blank), "{} -> {} is not one slide".format(blank, target)
        cells[blank], cells[target] = cells[target], 0
        blank = target
    return tuple(cells)


def scramble(seed: int, moves: int) -> tuple:
    """A random walk of `moves` slides away from the solved board."""
    rng = random.Random(seed)
    blank = SOLVED.index(0)
    walk = []
    for _ in range(moves):
        blank = rng.choice(neighbours(blank))
        walk.append(blank)
    return apply_blank_moves(SOLVED, walk)


def random_solvable(seed: int) -> tuple:
    """A uniform shuffle, with its parity fixed if it came out unsolvable."""
    board = list(range(CELLS))
    random.Random(seed).shuffle(board)
    if not is_solvable(tuple(board)):
        i, j = board.index(CELLS - 1), board.index(CELLS - 2)
        board[i], board[j] = board[j], board[i]
    return tuple(board)
