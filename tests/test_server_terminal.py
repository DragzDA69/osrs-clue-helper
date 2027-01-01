"""How server.py looks in a terminal (terminal.py), and what it prints while it runs."""

from __future__ import annotations

import io

import pytest

import server
import terminal


class Tty(io.StringIO):
    encoding = "utf-8"

    def isatty(self) -> bool:
        return True


@pytest.fixture
def console(monkeypatch):
    """A terminal that takes escape sequences, outside Windows Terminal, in colour."""
    monkeypatch.delenv("WT_SESSION", raising=False)
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.delenv("TERM", raising=False)
    monkeypatch.setattr(terminal, "_windows_escapes", lambda stream: True)
    return monkeypatch


# --- the tab -------------------------------------------------------------------

def test_windows_terminal_tab_is_titled_and_coloured_then_given_back(console):
    console.setenv("WT_SESSION", "some-session")
    out = Tty()
    style = terminal.Style(out)
    style.style_tab()
    assert out.getvalue() == (
        "\x1b]0;OSRS Clue Helper\x07"
        "\x1b]4;264;rgb:2f/6f/e4\x07"
        "\x1b]4;263;rgb:ff/ff/ff\x07")

    out.seek(0)
    out.truncate()
    style.unstyle_tab()
    assert out.getvalue() == "\x1b]104;263;264\x07"


def test_a_console_that_will_not_take_escapes_gets_nothing(console):
    console.setattr(terminal.sys, "platform", "win32")
    console.setattr(terminal, "_windows_escapes", lambda stream: False)
    out = Tty()
    style = terminal.Style(out)
    style.style_tab()
    style.unstyle_tab()
    assert out.getvalue() == ""
    assert style.paint("text", terminal.ACCENT, bold=True) == "text"


def test_other_terminals_get_only_the_title(console):
    console.setattr(terminal.sys, "platform", "linux")
    out = Tty()
    style = terminal.Style(out)
    style.style_tab()
    style.unstyle_tab()
    assert out.getvalue() == "\x1b]0;OSRS Clue Helper\x07"


def test_output_that_is_not_a_terminal_gets_nothing(console):
    console.setenv("WT_SESSION", "some-session")
    out = io.StringIO()
    style = terminal.Style(out)
    style.style_tab()
    style.unstyle_tab()
    assert out.getvalue() == ""
    assert not style.on and not style.box


def test_no_color_keeps_the_tab_but_drops_the_colours(console):
    console.setenv("NO_COLOR", "1")
    style = terminal.Style(Tty())
    assert style.escapes and not style.on
    assert style.paint("text", terminal.ACCENT) == "text"


# --- colour and layout ------------------------------------------------------------

def test_paint_uses_the_apps_colours(console):
    style = terminal.Style(Tty())
    assert style.paint("hi", terminal.ACCENT, bold=True) == "\x1b[1;38;2;110;168;254mhi\x1b[0m"
    assert style.paint("hi", italic=True) == "\x1b[3mhi\x1b[0m"
    assert style.paint("hi") == "hi"


def test_header_box_lines_up(console):
    style = terminal.Style(Tty())
    box = terminal.header(style, "Title", [style.paint("a longer line", terminal.INK_DIM), "x"])
    lines = box.splitlines()
    assert len(lines) == 5
    assert len({terminal.visible_length(line) for line in lines}) == 1
    assert "TITLE" in lines[1]


def test_header_without_a_terminal_is_plain_lines():
    style = terminal.Style(io.StringIO())
    assert terminal.header(style, "Title", ["one", "", "two"]) == "TITLE\none\ntwo"


def test_rows_line_up_after_the_widest_label():
    assert terminal.rows([("a", "1"), None, ("long", "2")]) == "  a      1\n\n  long   2"


# --- what the server prints ---------------------------------------------------------

@pytest.fixture
def plain(monkeypatch):
    monkeypatch.setattr(server, "_style", None)   # captured output: no colour, no box
    monkeypatch.setattr(server, "lan_addresses", lambda: ["192.168.1.20", "10.0.0.5"])


def test_details_show_every_lan_address(plain, capsys):
    args = server.parse_args(["--lan", "--port", "9000"])
    server.print_details(args, "http://127.0.0.1:9000", hotkeys=True, opening=False)
    out = capsys.readouterr().out
    assert "This PC   http://127.0.0.1:9000" in out
    assert "LAN       http://192.168.1.20:9000" in out
    assert "          http://10.0.0.5:9000" in out
    for key in ("Ctrl+R", "Ctrl+O", "Ctrl+C"):
        assert key in out
    assert "\x1b" not in out


def test_details_without_lan_say_how_to_turn_it_on(plain, capsys):
    server.print_details(server.parse_args([]), "http://127.0.0.1:8000",
                         hotkeys=False, opening=True)
    out = capsys.readouterr().out
    assert "python server.py --lan" in out
    assert "opening the page" in out
    assert "Ctrl+R" not in out and "Ctrl+C" in out


def test_browser_opens_only_when_asked():
    assert server.parse_args([]).open is False
    assert server.parse_args(["-o"]).open is True
    assert server.parse_args(["--open"]).open is True


def test_header_lists_the_options_given(plain, capsys):
    server.print_header(server.parse_args(["--lan", "--port", "9000", "-o"]))
    out = capsys.readouterr().out
    assert "OSRS CLUE HELPER" in out
    assert "Options: --lan --port 9000 --open" in out
    server.print_header(server.parse_args([]))
    assert "Options" not in capsys.readouterr().out


def test_fail_says_why_on_stderr_and_exits_1(capsys):
    with pytest.raises(SystemExit) as stopped:
        server.fail("it broke")
    assert stopped.value.code == 1
    assert capsys.readouterr().err.strip() == "Error: it broke"
