#!/usr/bin/env python3
"""Measures how accurately the Puzzle Box screenshot reader reads.

    python tools/puzzle_box_accuracy.py

REAL and SYNTHETIC results are printed apart and never added together. The real
ones are the game crops in tests/fixtures/puzzle_box/real/, checked by eye. The
synthetic ones are drawn from the sprites by tests/synthetic.py, so they show
how reading copes with scaling and JPEG, not with a real phone.

Needs requirements.txt. The boards are seeded, so every run draws the same ones.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

import numpy as np  # noqa: E402  (these need the paths above)
from PIL import Image  # noqa: E402

import ui  # noqa: E402
from boards import random_solvable  # noqa: E402
from clues.puzzle_box.solvers import puzzle_box_vision as vision  # noqa: E402
from synthetic import render_board  # noqa: E402

REAL = ROOT / "tests" / "fixtures" / "puzzle_box" / "real"
SCALES = (0.5, 0.8, 1.5, 3.0)
QUALITIES = (95, 85, 70)
BOARDS = 5


class Tally:
    """Counts over a set of pictures. A picture that can't be read has every cell wrong."""

    def __init__(self) -> None:
        self.boards = self.boards_right = self.puzzles_right = self.not_read = 0
        self.cells = self.cells_right = self.flags = self.silent = 0

    def add(self, result: dict | None, puzzle: str, board) -> None:
        self.boards += 1
        self.cells += len(board)
        if result is None:
            self.not_read += 1
            return
        wrong = {i for i, tile in enumerate(board) if result["board"][i] != tile}
        uncertain = set(result["uncertain"])
        self.cells_right += len(board) - len(wrong)
        self.boards_right += not wrong
        self.puzzles_right += result["puzzle"] == puzzle
        self.flags += len(uncertain)
        self.silent += len(wrong - uncertain)

    def lines(self) -> list[str]:
        def share(part: int, whole: int) -> str:
            return "{}/{} ({:.2f}%)".format(part, whole, 100 * part / whole)

        return [
            "  cells read correctly:     " + share(self.cells_right, self.cells),
            "  boards read correctly:    " + share(self.boards_right, self.boards),
            "  puzzle type correct:      " + share(self.puzzles_right, self.boards),
            "  pictures not read at all: {}".format(self.not_read),
            "  cells flagged uncertain:  {}".format(self.flags),
            "  wrong cells NOT flagged:  {}".format(self.silent),
        ]


def read(image: Image.Image, references: dict) -> dict | None:
    try:
        return vision.recognize_pixels(np.asarray(image.convert("RGB")), references)
    except ValueError:
        return None


def real(references: dict) -> None:
    truth = json.loads((REAL / "truth.json").read_text(encoding="utf-8"))
    tally = Tally()
    for name in sorted(truth):
        with Image.open(REAL / name) as picture:
            tally.add(read(picture, references), truth[name]["puzzle"], truth[name]["board"])
    print("REAL fixtures ({} crops from one image of the game)".format(len(truth)))
    print("\n".join(tally.lines()))


def synthetic(references: dict) -> None:
    total = Tally()
    by_scale = {scale: Tally() for scale in SCALES}
    by_quality = {quality: Tally() for quality in QUALITIES}
    seed = 0
    for entry in ui.PUZZLE_BOXES:
        for scale in SCALES:
            for quality in QUALITIES:
                for _ in range(BOARDS):
                    seed += 1
                    board = random_solvable(seed)
                    shot = render_board(entry["id"], board, scale, offset=(20, 20),
                                        canvas=(round(284 * scale) + 40,
                                                round(283 * scale) + 40),
                                        jpeg_quality=quality)
                    result = read(shot, references)
                    for tally in (total, by_scale[scale], by_quality[quality]):
                        tally.add(result, entry["id"], board)
    print("SYNTHETIC renders ({} puzzles x {} scales x {} JPEG qualities x {} boards)".format(
        len(ui.PUZZLE_BOXES), len(SCALES), len(QUALITIES), BOARDS))
    print("\n".join(total.lines()))
    for title, groups in (("scale", by_scale), ("JPEG quality", by_quality)):
        print("  by {}:".format(title))
        for key, tally in groups.items():
            print("    {:>4}: cells {}/{}, boards {}/{}, flagged {}".format(
                key, tally.cells_right, tally.cells, tally.boards_right, tally.boards,
                tally.flags))


def main() -> None:
    references = vision.load_references()
    real(references)
    print()
    synthetic(references)
    print()
    print("Full-screen mobile screenshots: NOT TESTED (no fixtures)")


if __name__ == "__main__":
    main()
