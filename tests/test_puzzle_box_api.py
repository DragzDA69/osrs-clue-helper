"""The screenshot endpoint, its upload checks and the per-tool body limits.

The requests go over real HTTP, to a server.py Handler on a port the system
picks (never 8000, where the player's own server may be running).
"""

from __future__ import annotations

import base64
import http.client
import importlib
import io
import json
import random
import socket
import struct
import subprocess
import sys
import threading
import time
import zlib
from pathlib import Path

import pytest
from PIL import Image

import server
import clues
import ui
from boards import random_solvable, scramble
from synthetic import BACKGROUND, render_board

ROOT = Path(__file__).resolve().parent.parent
REAL = ROOT / "tests" / "fixtures" / "puzzle_box" / "real"
TRUTH = json.loads((REAL / "truth.json").read_text(encoding="utf-8"))
FIXTURE = "zulrah_scrambled.png"
RECOGNIZE = "puzzle-box-recognize"
MIB = 1024 * 1024


@pytest.fixture(scope="module")
def port():
    httpd = server.LocalHTTPServer(("127.0.0.1", 0), server.Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield httpd.server_address[1]
    httpd.shutdown()
    httpd.server_close()
    thread.join()


def post_raw(port: int, tool: str, body: bytes) -> tuple[int, dict]:
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
    try:
        connection.request("POST", "/api/solve/" + tool, body,
                           {"Content-Type": "application/json"})
        response = connection.getresponse()
        return response.status, json.loads(response.read())
    finally:
        connection.close()


def post(port: int, tool: str, request: dict) -> dict:
    status, answer = post_raw(port, tool, json.dumps(request).encode("utf-8"))
    assert status == 200
    return answer


def data_url(data: bytes, mime: str = "image/png") -> str:
    return "data:{};base64,{}".format(mime, base64.b64encode(data).decode("ascii"))


def encode(image: Image.Image, kind: str, **options) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, kind, **options)
    return buffer.getvalue()


def recognize(port: int, data: bytes, **extra) -> dict:
    return post(port, RECOGNIZE, {"image": data_url(data), **extra})


def refused(answer: dict, key: str) -> None:
    assert answer == {"ok": False, "error": ui.VALUES[key]}


def png_header(width: int, height: int) -> bytes:
    """A PNG that declares its size and then stops: there are no pixels to load."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data)))

    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", b""))


# -- reading ------------------------------------------------------------------

def test_recognize_valid_png(port):
    answer = recognize(port, (REAL / FIXTURE).read_bytes())
    assert answer["ok"] is True
    assert answer["puzzle"] == TRUTH[FIXTURE]["puzzle"]
    assert answer["board"] == TRUTH[FIXTURE]["board"]
    assert set(answer) == {"ok", "puzzle", "board", "blank", "confidence", "uncertain",
                           "puzzleScores", "solvable", "warnings", "crop", "look"}


@pytest.mark.parametrize("kind", ["JPEG", "WEBP"])
def test_recognize_jpeg_and_webp(port, kind):
    picture = Image.open(REAL / FIXTURE).convert("RGB")
    # The declared type is ignored: it says PNG whatever the bytes are.
    answer = recognize(port, encode(picture, kind, quality=95))
    assert answer["ok"] is True
    assert answer["board"] == TRUTH[FIXTURE]["board"]


def test_recognize_with_crop(port):
    truth = TRUTH["cerberus_scrambled.png"]
    answer = recognize(port, (REAL / "examples_source.jpg").read_bytes(), crop=truth["crop"])
    assert answer["ok"] is True
    assert answer["puzzle"] == truth["puzzle"]
    assert answer["board"] == truth["board"]


def test_exif_rotated_jpeg(port):
    upright = Image.open(REAL / FIXTURE).convert("RGB")
    exif = Image.Exif()
    exif[0x0112] = 6   # "turn me 90 degrees clockwise to view"
    stored = upright.transpose(Image.Transpose.ROTATE_90)
    answer = recognize(port, encode(stored, "JPEG", quality=95, exif=exif.tobytes()))
    assert answer["ok"] is True
    assert answer["board"] == TRUTH[FIXTURE]["board"]


def test_crop_is_checked_against_the_upright_picture(port):
    board = scramble(3, 80)
    upright = render_board("troll", board, 1.0, offset=(560, 40), canvas=(900, 400))
    exif = Image.Exif()
    exif[0x0112] = 6
    stored = upright.transpose(Image.Transpose.ROTATE_90)   # 400 x 900
    data = encode(stored, "JPEG", quality=95, exif=exif.tobytes())
    answer = recognize(port, data, crop=[552, 32, 300])     # past x = 400
    assert answer["ok"] is True
    assert answer["board"] == list(board)


# -- refusing uploads ---------------------------------------------------------

@pytest.mark.parametrize("image", [
    "data:image/png;base64,@@@@",
    "data:image/png;base64,iVBOR",
    "data:image/png;base64,iVBO Rw0K",
    "data:image/png;base64,é",
    "data:image/png,plain",
    "iVBORw0KGgo=",
    None,
    7,
])
def test_invalid_base64(port, image):
    refused(post(port, RECOGNIZE, {"image": image}), "pb_err_bad_upload")


def test_no_image_at_all(port):
    refused(post(port, RECOGNIZE, {}), "pb_err_bad_upload")


@pytest.mark.parametrize("data", [
    b"\x89PNG\r\n\x1a\n" + b"this is not the rest of a picture" * 4,
    b"\xff\xd8\xff" + b"\x00" * 64,
    b"RIFF\x40\x00\x00\x00WEBP" + b"\x00" * 64,
    (REAL / FIXTURE).read_bytes()[:2000],
], ids=["png", "jpeg", "webp", "truncated"])
def test_not_an_image(port, data):
    refused(recognize(port, data), "pb_err_damaged")


@pytest.mark.parametrize("data", [
    b"just some notes, renamed to screenshot.png\n",
    b"GIF89a" + b"\x00" * 32,
    b"RIFF\x40\x00\x00\x00WAVEfmt ",
    b"",
], ids=["text", "gif", "wav", "empty"])
def test_text_file_renamed(port, data):
    refused(recognize(port, data), "pb_err_format")


def test_heic_rejected(port):
    answer = recognize(port, b"\x00\x00\x00\x18ftypheic" + b"\x00" * 64)
    refused(answer, "pb_err_format")
    for name in ("PNG", "JPEG", "WebP"):
        assert name in answer["error"]


def test_pixel_limit(port):
    answer = recognize(port, encode(Image.new("RGB", (3000, 3000)), "PNG"))
    refused(answer, "pb_err_too_large")
    assert "too large" in answer["error"]


@pytest.mark.parametrize("side", [3000, 12_000, 30_000],
                         ids=["over-limit", "bomb-warning", "bomb-error"])
def test_pixel_limit_is_read_from_the_header(port, side):
    refused(recognize(port, png_header(side, side)), "pb_err_too_large")


@pytest.mark.parametrize("crop", [
    "0,0,10", [0, 0], [0, 0, 10, 10], [0, 0, True], [0, 0, 10.0], [-1, 0, 10],
    [0, 0, 0], [0, 0, 5000], [200, 0, 100], [0, 200, 100], {"x": 0},
])
def test_bad_crop(port, crop):
    refused(recognize(port, (REAL / FIXTURE).read_bytes(), crop=crop), "pb_err_bad_crop")


@pytest.mark.parametrize("size", [(1, 1), (5, 400), (40, 40)])
def test_tiny_picture_finds_nothing(port, size):
    refused(recognize(port, encode(Image.new("RGB", size, BACKGROUND), "PNG")),
            "pb_err_no_puzzle")


@pytest.mark.parametrize("crop", [[10, 10, 300], [0, 0, 1]])
def test_nothing_found_inside_a_crop(port, crop):
    data = encode(Image.new("RGB", (400, 400), BACKGROUND), "PNG")
    answer = recognize(port, data, crop=crop)
    refused(answer, "pb_err_crop_no_puzzle")
    assert "Crop it by hand" not in answer["error"]


def test_nothing_found_without_a_crop(port):
    answer = recognize(port, encode(Image.new("RGB", (400, 400), BACKGROUND), "PNG"))
    refused(answer, "pb_err_no_puzzle")


def no_blank_png() -> bytes:
    """A troll board whose empty square is noise, at (10, 10), 1:1 with the sprite."""
    board = list(random_solvable(17))
    shot = render_board("troll", board, 1.0, offset=(10, 10), canvas=(320, 320))
    pitch, cell = 50, 46
    row, column = divmod(board.index(0), 5)
    x, y = 10 + 19 + pitch * column, 10 + 18 + pitch * row
    noise = Image.frombytes("RGB", (cell, cell), bytes(
        random.Random(17).randrange(256) for _ in range(cell * cell * 3)))
    shot.paste(noise, (x, y))
    return encode(shot, "PNG")


def test_no_blank_without_a_crop(port):
    refused(recognize(port, no_blank_png()), "pb_err_no_blank")


def test_no_blank_inside_a_crop(port):
    answer = recognize(port, no_blank_png(), crop=[0, 0, 310])
    refused(answer, "pb_err_crop_no_blank")
    assert "Crop the puzzle by hand" not in answer["error"]


@pytest.mark.parametrize("missing", [("numpy",), ("scipy", "scipy.optimize"),
                                     ("PIL", "PIL.Image")], ids=lambda m: m[0])
def test_missing_packages(port, monkeypatch, missing):
    for name in missing:
        monkeypatch.setitem(sys.modules, name, None)
    refused(post(port, RECOGNIZE, {"image": data_url(b"x")}), "pb_err_needs_packages")


def test_registry_reads_the_limit_without_the_packages():
    script = ("import sys, clues\n"
              "assert clues.max_body('puzzle-box-recognize', 1) == 4 * 1024 * 1024\n"
              "print([n for n in ('numpy', 'scipy', 'PIL') if n in sys.modules])\n")
    done = subprocess.run([sys.executable, "-c", script], cwd=ROOT, capture_output=True,
                          encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "[]"


# -- body limits --------------------------------------------------------------

def test_max_body():
    assert clues.max_body(RECOGNIZE, 10) == 4 * MIB
    assert clues.max_body("light-box", 10) == 10
    assert clues.max_body("puzzle-box", 10) == 10
    assert clues.max_body("no-such-tool", 10) == 10


def test_oversized_body(port):
    status, answer = post_raw(port, RECOGNIZE, b"x" * (5 * MIB))
    assert status == 413
    assert answer["ok"] is False


def test_body_under_the_recognize_limit_is_read(port):
    picture = data_url(b"\x00" * (2 * MIB))
    refused(post(port, RECOGNIZE, {"image": picture}), "pb_err_format")


@pytest.mark.parametrize("tool", ["light-box", "puzzle-box", "no-such-tool"])
def test_small_body_limit_unchanged(port, tool):
    status, answer = post_raw(port, tool, b"x" * (300 * 1024))
    assert status == 413
    assert answer["ok"] is False


def raw_post(port: int, tool: str, content_length: str, body_sender=None,
             timeout: float = 20) -> tuple[int, dict]:
    """POSTs over a bare socket, so Content-Length can be anything at all.

    `body_sender(sock)`, if given, runs in a thread while the answer is read, so
    the answer is read as soon as it comes even if the body is still going.
    """
    with socket.create_connection(("127.0.0.1", port), timeout=timeout) as sock:
        sock.sendall(("POST /api/solve/{} HTTP/1.1\r\nHost: 127.0.0.1\r\n"
                      "Content-Type: application/json\r\nContent-Length: {}\r\n\r\n")
                     .format(tool, content_length).encode("latin-1"))
        sender = None
        if body_sender is not None:
            sender = threading.Thread(target=body_sender, args=(sock,), daemon=True)
            sender.start()
        received = b""
        try:
            while True:
                chunk = sock.recv(65536)
                if not chunk:
                    break
                received += chunk
                head, _, body = received.partition(b"\r\n\r\n")
                length = [int(line.split(b":", 1)[1]) for line in head.split(b"\r\n")
                          if line.lower().startswith(b"content-length:")]
                if length and len(body) >= length[0]:
                    break
        except ConnectionError:
            pass   # reset once the answer is in: what was received still counts
        if sender is not None:
            sender.join(timeout)
    head, _, body = received.partition(b"\r\n\r\n")
    return int(head.split(b" ", 2)[1]), json.loads(body)


# "\xb2" is a superscript 2: str.isdigit() takes it, int() does not.
@pytest.mark.parametrize("declared", ["abc", "-5", "1_0", "+3", "1.5", "0x10", "\xb2"])
def test_bad_content_length(port, declared):
    status, answer = raw_post(port, "puzzle-box", declared)
    assert status == 400
    assert answer == {"ok": False, "error": "Bad request."}


def test_good_content_length_with_spaces_still_answers(port):
    body = json.dumps({"board": list(random_solvable(4))})
    status, answer = raw_post(port, "puzzle-box", " {} ".format(len(body)),
                              lambda sock: sock.sendall(body.encode("ascii")))
    assert status == 200
    assert answer["ok"] is True


def test_refused_body_is_drained_for_a_limited_time(port, monkeypatch):
    """A body over the limit that trickles in never hands over the 413 late."""
    monkeypatch.setattr(server, "DRAIN_SECONDS", 1.0)
    answered = threading.Event()

    def trickle(sock):
        # A few bytes every 50 ms: each read is quick, so only the overall
        # deadline can end the draining.
        try:
            while not answered.wait(0.05):
                sock.sendall(b"x" * 100)
        except OSError:
            pass

    started = time.monotonic()
    status, answer = raw_post(port, RECOGNIZE, str(5 * MIB), trickle)
    elapsed = time.monotonic() - started
    answered.set()
    assert status == 413
    assert answer == {"ok": False, "error": "Request too large."}
    assert 0.9 <= elapsed < 6, elapsed


def test_unexpected_solver_error_is_not_shown(port, monkeypatch, capsys):
    def broken(request):
        raise RuntimeError(r"C:\Users\someone\secret\solver.py went wrong")

    monkeypatch.setattr(clues.get("puzzle-box"), "solve", broken)
    answer = post(port, "puzzle-box", {"board": list(random_solvable(4))})
    assert answer == {"ok": False, "error": ui.VALUES["err_solver"]}
    # The details are on the server's console instead.
    assert "secret" in capsys.readouterr().err


def test_restart_reloads_solver_modules_before_the_package(monkeypatch):
    clues.get("puzzle-box")   # loaded, so there is a module to reload
    calls = []

    def reload(module):
        calls.append(module.__name__)
        return module

    monkeypatch.setattr(importlib, "reload", reload)
    monkeypatch.setattr(server, "STATIC", server.STATIC)   # put back afterwards
    server.reload_sources()
    assert "clues.puzzle_box.solvers.puzzle_box" in calls
    assert calls.index("ui") < calls.index("clues.puzzle_box.solvers.puzzle_box") < calls.index("clues")


# -- the other solvers over HTTP ----------------------------------------------

def test_solve_endpoint_ok(port):
    request = {"puzzle": "zulrah", "board": list(random_solvable(4))}
    answer = post(port, "puzzle-box", request)
    assert answer["ok"] is True
    assert answer == clues.run("puzzle-box", request)
    assert answer["totalMoves"] == len(answer["steps"]) > 0


def test_solve_endpoint_invalid_board(port):
    answer = post(port, "puzzle-box", {"board": [1, 1, 2]})
    assert answer["ok"] is False
    assert answer["error"]
    assert "steps" not in answer


def test_solver_limit_over_http(port, monkeypatch):
    monkeypatch.setattr(clues.get("puzzle-box"), "MAX_STAGE_STATES", 10)
    answer = post(port, "puzzle-box", {"board": list(random_solvable(4))})
    assert answer["ok"] is False
    assert "gave up" in answer["error"]
    assert "steps" not in answer


def test_light_box_still_answers(port):
    light_box = clues.get("light-box")
    off = [[0] * light_box.GRID for _ in range(light_box.GRID)]
    lit = [[1] * light_box.GRID for _ in range(light_box.GRID)]
    request = {"state": off, "switches": {light_box.LETTERS[0]: lit}}
    answer = post(port, "light-box", request)
    assert answer["ok"] is True
    assert answer == json.loads(json.dumps(clues.run("light-box", request)))
