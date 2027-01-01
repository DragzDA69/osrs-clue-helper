#!/usr/bin/env python3
"""Local web app for Clue Helper.

Serves web/index.html and answers its requests by calling the solvers in
clues/, so the page and the Python behind it can never drift apart.

    python server.py             ->  http://127.0.0.1:8000
    python server.py -o          ->  the same, and open the page in a browser
    python server.py --port 9000
    python server.py --lan       ->  also on this network (phones on the same Wi-Fi)

While it is running:

    Ctrl+R   restart -- reloads ui.py and every solver
    Ctrl+O   the same, and reopen the page in a browser
    Ctrl+C   stop

Standard library only. It binds to localhost, so nothing is exposed off
this machine, unless --lan is given: then it listens on every IPv4 interface
and prints the address a phone on the same network opens.
"""

from __future__ import annotations

import importlib
import json
import queue
import socket
import subprocess
import sys
import threading
import time
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

try:
    import msvcrt
except ImportError:   # not Windows: the hotkeys are skipped, Ctrl+C still works
    msvcrt = None

HERE = Path(__file__).resolve().parent
WEB = HERE / "web"
sys.path.insert(0, str(HERE))

import terminal  # noqa: E402
import ui  # noqa: E402  (needs HERE on sys.path first)
import clues  # noqa: E402

MAX_BODY = 256 * 1024
# The most of a refused body that is read before the 413 goes out, and the
# longest that reading it may take, however slowly it arrives.
DRAIN_LIMIT = 16 * 1024 * 1024
DRAIN_SECONDS = 10.0


def style() -> terminal.Style:
    """How standard output looks: colours and a box in a terminal, plain text otherwise."""
    global _style
    if _style is None:
        _style = terminal.Style(sys.stdout)
    return _style


_style: terminal.Style | None = None


def info(message: str) -> None:
    print("  " + style().paint(message, terminal.INK_DIM), flush=True)


def news(message: str, color, mark: str = "") -> None:
    """A line that says the server changed state: running, restarting, stopped."""
    text = (mark + " " + message) if mark and style().box else message
    print("  " + style().paint(text, color, bold=True), flush=True)


def fail(message: str):
    err = terminal.Style(sys.stderr)
    print(err.paint("Error: " + message, terminal.DANGER, bold=True), file=sys.stderr, flush=True)
    raise SystemExit(1)


class LocalHTTPServer(ThreadingHTTPServer):
    # Windows SO_REUSEADDR can bind over a live listener and serve stale pages.
    allow_reuse_address = sys.platform != "win32"

    def server_bind(self) -> None:
        if sys.platform == "win32":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def lan_addresses() -> list[str]:
    """
    This PC's IPv4 addresses, as assigned now (looked up, never hardcoded): first the one its
    network traffic leaves from (the Wi-Fi or Ethernet a phone shares), then any others (e.g. a
    second adapter).
    """
    addresses = []
    try:
        # Picks the interface for an outside address; a UDP "connect" sends nothing.
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("192.0.2.1", 9))
            addresses.append(probe.getsockname()[0])
    except OSError:
        pass
    try:
        addresses += socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        pass
    usable = [address for address in addresses if not address.startswith(("0.", "127.", "169.254."))]
    return list(dict.fromkeys(usable))


def build_static() -> dict:
    routes = {
        "/": (WEB / "index.html", "text/html; charset=utf-8", True),
        "/index.html": (WEB / "index.html", "text/html; charset=utf-8", True),
        "/style.css": (WEB / "style.css", "text/css; charset=utf-8", True),
        "/sounds.js": (WEB / "sounds.js", "text/javascript; charset=utf-8", True),
        "/app.js": (WEB / "app.js", "text/javascript; charset=utf-8", True),
    }
    routes.update({
        "/tools/" + name: (WEB / "tools" / name, "text/javascript; charset=utf-8", True)
        for name in ui.tool_scripts()
    })
    routes.update({
        route: (path, ui.ASSET_TYPES[path.suffix.lower()], False)
        for route, path in ui.assets().items()
    })
    return routes


STATIC = build_static()

_ui_lock = threading.Lock()
_ui_stamp: tuple[int, int] | None = None

CTRL_C_KEY = "\x03"
CTRL_O_KEY = "\x0f"
CTRL_R_KEY = "\x12"
SPECIAL_KEY_PREFIXES = {"\x00", "\xe0"}   # first half of an arrow/function key


def has_console_keyboard() -> bool:
    return msvcrt is not None and sys.stdin.isatty()


def keyboard_listener(events: "queue.Queue", stop: threading.Event) -> None:
    while not stop.is_set():
        if not msvcrt.kbhit():
            stop.wait(0.05)
            continue
        try:
            key = msvcrt.getwch()
        except OSError:
            break
        if stop.is_set():
            break
        if not key or key in SPECIAL_KEY_PREFIXES:
            continue   # drop the scan-code half, so an arrow key is not a command
        if key == CTRL_R_KEY:
            events.put("restart")
        elif key == CTRL_O_KEY:
            events.put("reopen")
        elif key == CTRL_C_KEY:
            # getwch() swallows the interrupt, so it is forwarded by hand.
            events.put("stop")


def rebuild_standalone() -> None:
    """Rebuilds index.html; its own output is shown only when it fails."""
    info("Rebuilding index.html...")
    try:
        done = subprocess.run(
            [sys.executable, str(HERE / "build_standalone.py")],
            cwd=HERE, capture_output=True, text=True,
        )
    except OSError as exc:
        fail("Could not rebuild the page; server not started.\nDetails: {}".format(exc))
    if done.returncode:
        output = (done.stdout + done.stderr).strip()
        fail("Could not rebuild the page; server not started.\nDetails: {}".format(
            output or "build_standalone.py exited with code {}".format(done.returncode)))


def reload_sources() -> None:
    """Reloads ui.py, then every module under clues/ imported so far, then the package."""
    global _ui_stamp, STATIC
    with _ui_lock:
        _ui_stamp = None
    # ui first: the solvers read their messages from it.
    importlib.reload(ui)
    # The modules before the package: reloading the package starts its record
    # of the loaded modules afresh, after which clues.reload() had nothing to do.
    clues.reload()
    importlib.reload(clues)
    STATIC = build_static()


def render_ui(text: str, where: str) -> str:
    global _ui_stamp
    with _ui_lock:
        stat = Path(ui.__file__).stat()
        stamp = (stat.st_mtime_ns, stat.st_size)
        if stamp != _ui_stamp:
            importlib.invalidate_caches()
            importlib.reload(ui)
            _ui_stamp = stamp
        return ui.render(text, where)


def validate_ui() -> None:
    for path, _, templated in set(STATIC.values()):
        if templated:
            render_ui(path.read_text(encoding="utf-8"), path.name)


class Handler(BaseHTTPRequestHandler):
    server_version = "ClueHelper"

    def log_message(self, fmt, *a):  # quieter console
        pass

    # -- helpers --
    def send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, code: int, obj: dict) -> None:
        self.send(code, json.dumps(obj).encode("utf-8"), "application/json")

    # -- routes --
    def do_GET(self) -> None:
        route = self.path.split("?", 1)[0]

        entry = STATIC.get(route)
        if entry is None:
            return self.send(404, b"Not found", "text/plain; charset=utf-8")
        path, ctype, templated = entry
        try:
            body = path.read_bytes()
        except FileNotFoundError:
            return self.send(500, b"Missing file: " + path.name.encode(),
                             "text/plain; charset=utf-8")
        if templated:
            try:
                body = render_ui(body.decode("utf-8"), path.name).encode("utf-8")
            except (KeyError, OSError, UnicodeError) as exc:
                return self.send(500, str(exc).encode(), "text/plain; charset=utf-8")
        return self.send(200, body, ctype)

    def do_POST(self) -> None:
        route = self.path.split("?", 1)[0]
        prefix = "/api/solve/"
        if not route.startswith(prefix):
            return self.send(404, b"Not found", "text/plain; charset=utf-8")
        tool = route[len(prefix):]

        # Whole, non-negative digits only: int() alone would also take "-5",
        # " 7 " and "1_000".
        declared = (self.headers.get("Content-Length") or "0").strip()
        if not (declared.isascii() and declared.isdigit()):
            return self.send_json(400, {"ok": False, "error": "Bad request."})
        length = int(declared)
        if length > clues.max_body(tool, MAX_BODY):
            # Read and drop the body first: closing with it unread resets the
            # connection on Windows, and the page never sees this answer. A
            # sender that trickles is given DRAIN_SECONDS in all, not per read.
            deadline = time.monotonic() + DRAIN_SECONDS
            left = min(length, DRAIN_LIMIT)
            try:
                while left > 0:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        break
                    self.connection.settimeout(min(5.0, remaining))
                    # read1: one read of the socket, so a trickle cannot hold a
                    # single call past the deadline.
                    chunk = self.rfile.read1(min(left, 64 * 1024))
                    if not chunk:
                        break
                    left -= len(chunk)
            except OSError:
                pass   # it stopped sending: answer anyway
            return self.send_json(413, {"ok": False, "error": "Request too large."})

        try:
            try:
                req = json.loads(self.rfile.read(length) or b"{}")
            except json.JSONDecodeError:
                raise ValueError("Malformed request body.") from None
            if not isinstance(req, dict):
                raise ValueError("Malformed request body.")
            return self.send_json(200, clues.run(tool, req))
        except (ValueError, LookupError) as exc:
            return self.send_json(200, {"ok": False, "error": str(exc)})
        except Exception:  # noqa: BLE001 - never kill the server on one request
            # The details (which can name files on this PC) go to the console only.
            traceback.print_exc()
            return self.send_json(200, {"ok": False, "error": ui.VALUES["err_solver"]})


def parse_args(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="Local web app for Clue Helper.")
    ap.add_argument("-p", "--port", type=int, default=8000)
    ap.add_argument("-o", "--open", action="store_true", help="open the page in a browser")
    ap.add_argument("--lan", action="store_true",
                    help="serve on this network too (phones on the same Wi-Fi)")
    return ap.parse_args(argv)


def option_args(args) -> list[str]:
    """The options given, for the header."""
    given = ["--lan"] if args.lan else []
    given += ["--port {}".format(args.port)] if args.port != 8000 else []
    return given + (["--open"] if args.open else [])


def print_header(args) -> None:
    out = style()
    lines = [out.paint("Local web app: the helper page and its solvers", terminal.INK_DIM)]
    if option_args(args):
        lines.append(out.paint("Options: ", terminal.INK_DIM)
                     + out.paint(" ".join(option_args(args)), terminal.INK_FAINT, italic=True))
    print(terminal.header(out, terminal.TAB_TITLE, lines), flush=True)
    print(flush=True)


def print_details(args, url: str, hotkeys: bool, opening: bool) -> None:
    """Where the app is, and the keys that work while it runs."""
    out = style()
    label = lambda text: out.paint(text, terminal.ACCENT, bold=True)  # noqa: E731
    address = lambda text: out.paint(text, terminal.INK, bold=True)  # noqa: E731
    aside = lambda text: out.paint(text, terminal.INK_FAINT, italic=True)  # noqa: E731

    where = [(label("This PC"), address(url))]
    if args.lan:
        found = lan_addresses()
        for i, ip in enumerate(found):
            where.append((label("LAN" if i == 0 else ""),
                          address("http://{}:{}".format(ip, args.port))
                          + ("  " + aside("phones on the same Wi-Fi") if i == 0 else "")))
        if not found:
            where.append((label("LAN"), aside(
                "no network address found: this PC's IPv4 address, port {}".format(args.port))))
    else:
        where.append((label("LAN"), aside("off: ")
                      + out.paint("python server.py --lan", terminal.INK_DIM)
                      + aside(" serves phones on the same Wi-Fi")))
    if opening:
        where.append((label("Browser"), aside("opening the page...")))

    keys = [(label("Ctrl+C"), out.paint("stop", terminal.INK_DIM))]
    if hotkeys:
        keys = [
            (label("Ctrl+R"), out.paint("restart: reload ui.py and every solver", terminal.INK_DIM)),
            (label("Ctrl+O"), out.paint("restart, then open the page again", terminal.INK_DIM)),
        ] + keys

    print(flush=True)
    print(terminal.rows(where + [None] + keys), flush=True)
    print(flush=True)


def run(argv=None) -> None:
    args = parse_args(argv)

    missing = [str(p.relative_to(HERE)) for p, _, _ in STATIC.values() if not p.exists()]
    if missing:
        fail("The server cannot start because these app files are missing: {}.".format(
            ", ".join(sorted(set(missing)))))

    url = "http://127.0.0.1:{}".format(args.port)
    host = "0.0.0.0" if args.lan else "127.0.0.1"
    events: "queue.Queue[str]" = queue.Queue()
    stop_keys = threading.Event()
    hotkeys = has_console_keyboard()
    key_thread = None

    open_browser = args.open
    first = True
    style().style_tab()
    print_header(args)
    try:
        while True:
            try:
                validate_ui()
            except (KeyError, OSError, UnicodeError) as exc:
                fail("Could not load the page; server not started.\nDetails: {}".format(exc))
            rebuild_standalone()

            try:
                httpd = LocalHTTPServer((host, args.port), Handler)
            except OSError as exc:
                fail("Could not start the server on port {}. Stop any earlier server, "
                     "or use 'python server.py --port 8001'.\nDetails: {}".format(
                         args.port, exc))

            if hotkeys:
                stop_keys.clear()
                key_thread = threading.Thread(
                    target=keyboard_listener, args=(events, stop_keys), daemon=True)
                key_thread.start()

            threading.Thread(target=httpd.serve_forever, daemon=True).start()

            if first:
                print_details(args, url, hotkeys, open_browser)
                news("Running", terminal.SUCCESS, "●")
                first = False
            else:
                if open_browser:
                    info("Opening the page...")
                news("Running again at {}".format(url), terminal.SUCCESS, "●")
            if open_browser:
                threading.Timer(0.4, webbrowser.open, (url,)).start()
                open_browser = False   # a restart reuses the tab already open

            try:
                action = _next_action(events) if hotkeys else _wait_forever()
            except KeyboardInterrupt:
                action = "stop"

            httpd.shutdown()
            httpd.server_close()
            stop_keys.set()
            if key_thread is not None:
                key_thread.join()

            if action not in ("restart", "reopen"):
                print(flush=True)
                news("Stopped", terminal.INK_DIM, "■")
                return

            # Ctrl+O is Ctrl+R plus the browser hand-off the first run does.
            open_browser = action == "reopen"
            print(flush=True)
            news("Restarting: reloading ui.py and every solver", terminal.WILD, "↻")
            reload_sources()
    finally:
        stop_keys.set()
        if key_thread is not None:
            key_thread.join()
        style().unstyle_tab()


# Before Python 3.14, a wait with no timeout on Windows cannot be interrupted:
# Ctrl+C is only delivered once it returns, so a bare events.get() or
# Event().wait() never stops. Waiting in short slices lets Ctrl+C through on
# every version.
WAIT_SLICE = 0.25


def _next_action(events: "queue.Queue[str]") -> str:
    while True:
        try:
            return events.get(timeout=WAIT_SLICE)
        except queue.Empty:
            continue


def _wait_forever() -> str:
    forever = threading.Event()
    while not forever.wait(WAIT_SLICE):
        pass
    return "stop"


if __name__ == "__main__":
    run()
