"""How server.py looks in a terminal: the app's colours, a boxed header,
labelled rows and the tab it runs in.

Standard library only. Everything here asks `Style.on` first: output that is
not a terminal (a file, a pipe, a test), NO_COLOR, TERM=dumb, or a Windows
console that will not take escape sequences all get plain text, laid out the
same way but with no colour and no box.

The colours are the app's own dark theme (--accent, --ink-dim and the rest in
web/style.css), since terminals are mostly dark.
"""

from __future__ import annotations

import os
import re
import sys

# web/style.css, dark theme.
ACCENT = (0x6E, 0xA8, 0xFE)      # --accent
INK = (0xE6, 0xE9, 0xF0)         # --ink
INK_DIM = (0x9A, 0xA3, 0xB5)     # --ink-dim
INK_FAINT = (0x6B, 0x74, 0x89)   # --ink-faint
WILD = (0xF0, 0xB4, 0x5E)        # --wild: warnings, restarts
SUCCESS = (0x3F, 0xB9, 0x50)     # --success
DANGER = (0xF8, 0x51, 0x49)      # --danger, lifted to read on a dark terminal

# The terminal tab: titled for the app and, in Windows Terminal, coloured its
# primary blue (--accent in the light theme, with its white --accent-ink).
# Windows Terminal keeps the tab's text and background colours as palette
# entries 263 and 264, which OSC 4 sets and OSC 104 puts back.
TAB_TITLE = "OSRS Clue Helper"
TAB_COLOR = "2f/6f/e4"
TAB_INK = "ff/ff/ff"
TAB_INK_INDEX = 263
TAB_COLOR_INDEX = 264

ANSI = re.compile(r"\x1b\[[0-9;]*m")
BOX = "╔═╗║╚╝"


def _windows_escapes(stream) -> bool:
    """Turns on escape sequences for a Windows console; False if it will not."""
    try:
        import ctypes
        import msvcrt
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        handle = msvcrt.get_osfhandle(stream.fileno())
        mode = ctypes.c_uint32()
        if not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
        ENABLE_VIRTUAL_TERMINAL_PROCESSING = 0x0004
        if mode.value & ENABLE_VIRTUAL_TERMINAL_PROCESSING:
            return True
        return bool(kernel32.SetConsoleMode(
            handle, mode.value | ENABLE_VIRTUAL_TERMINAL_PROCESSING))
    except (OSError, ValueError, AttributeError, ImportError):
        return False


def _can_encode(stream, text: str) -> bool:
    try:
        text.encode(getattr(stream, "encoding", None) or "ascii")
        return True
    except (UnicodeEncodeError, LookupError):
        return False


class Style:
    """What one output stream can show."""

    def __init__(self, stream) -> None:
        self.stream = stream
        self.windows_terminal = bool(os.environ.get("WT_SESSION"))
        try:
            tty = stream.isatty()
        except (AttributeError, ValueError):
            tty = False
        self.escapes = tty and os.environ.get("TERM") != "dumb" and (
            sys.platform != "win32" or _windows_escapes(stream))
        self.on = self.escapes and "NO_COLOR" not in os.environ
        self.box = self.on and _can_encode(stream, BOX)

    def paint(self, text: str, color=None, bold=False, italic=False) -> str:
        if not self.on or not text:
            return text
        codes = []
        if bold:
            codes.append("1")
        if italic:
            codes.append("3")
        if color:
            codes.append("38;2;{};{};{}".format(*color))
        return "\x1b[{}m{}\x1b[0m".format(";".join(codes), text) if codes else text

    # -- the tab ---------------------------------------------------------------

    def style_tab(self) -> None:
        if not self.escapes:
            return
        self.stream.write("\x1b]0;{}\x07".format(TAB_TITLE))
        if self.windows_terminal:
            self.stream.write("\x1b]4;{};rgb:{}\x07\x1b]4;{};rgb:{}\x07".format(
                TAB_COLOR_INDEX, TAB_COLOR, TAB_INK_INDEX, TAB_INK))
        self.stream.flush()

    def unstyle_tab(self) -> None:
        """Gives the tab its own colours back. The title is left for the shell."""
        if self.escapes and self.windows_terminal:
            self.stream.write("\x1b]104;{};{}\x07".format(TAB_INK_INDEX, TAB_COLOR_INDEX))
            self.stream.flush()


def visible_length(text: str) -> int:
    return len(ANSI.sub("", text))


def header(style: Style, title: str, lines: list[str]) -> str:
    """The box the server opens with: the title, then each line, centred."""
    rows = [style.paint(title.upper(), ACCENT, bold=True)] + [line for line in lines if line]
    if not style.box:
        return "\n".join(ANSI.sub("", row) for row in rows)
    width = max(visible_length(row) for row in rows) + 4
    border = lambda text: style.paint(text, ACCENT, bold=True)  # noqa: E731
    out = [border("╔" + "═" * width + "╗")]
    for row in rows:
        left = (width - visible_length(row)) // 2
        right = width - left - visible_length(row)
        out.append(border("║") + " " * left + row + " " * right + border("║"))
    out.append(border("╚" + "═" * width + "╝"))
    return "\n".join(out)


def rows(pairs: list[tuple[str, str] | None], indent: str = "  ", gap: int = 3) -> str:
    """Labels and values, the values lined up after the widest label. None is a blank line."""
    width = max(visible_length(pair[0]) for pair in pairs if pair)
    return "\n".join(
        "" if pair is None
        else indent + pair[0] + " " * (width - visible_length(pair[0]) + gap) + pair[1]
        for pair in pairs)
