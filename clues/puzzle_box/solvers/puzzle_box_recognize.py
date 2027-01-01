"""Reading an uploaded Puzzle Box screenshot: id `puzzle-box-recognize`.

The request is {"image": "data:...;base64,...", "crop"?: [x, y, size]} and the
answer is what puzzle_box_vision.recognize_pixels returns, plus "ok". The crop is
in the pixels of the picture as it is viewed, that is after its EXIF rotation.

An upload is whatever a phone's photo library hands over, so it is checked before
it is trusted: the bytes must start like a PNG, JPEG or WebP (the declared type
is ignored), and the size in the header must be within MAX_PIXELS before any
pixel is decoded. The picture stays in memory and is never written anywhere.

numpy, scipy and Pillow are imported inside the functions, so the registry can
read MAX_REQUEST_BYTES, and server.py can run, without them.
"""

from __future__ import annotations

import base64
import io
import warnings

import ui

# The most the server accepts for this tool; the others keep server.MAX_BODY.
MAX_REQUEST_BYTES = 4 * 1024 * 1024
MAX_PIXELS = 4_000_000

FORMATS = ("PNG", "JPEG", "WEBP")

# After a crop by hand, a vision message that says to crop by hand is swapped
# for one about the crop (ui.VALUES keys). The JS twin keeps the same table.
CROP_MESSAGES = {
    "pb_err_no_puzzle": "pb_err_crop_no_puzzle",
    "pb_err_no_blank": "pb_err_crop_no_blank",
}


def _upload(value) -> bytes:
    """The bytes of a base64 data URL."""
    if isinstance(value, str) and value.startswith("data:"):
        _, marker, payload = value.partition(";base64,")
        if marker:
            try:
                return base64.b64decode(payload, validate=True)
            except ValueError:
                pass
    raise ValueError(ui.VALUES["pb_err_bad_upload"])


def _is_supported(data: bytes) -> bool:
    return (data.startswith(b"\x89PNG\r\n\x1a\n")
            or data.startswith(b"\xff\xd8\xff")
            or (data[:4] == b"RIFF" and data[8:12] == b"WEBP"))


class _TooLarge(Exception):
    """The picture's header names more than MAX_PIXELS."""


def _picture(data: bytes):
    """The upload as an upright RGB Pillow image."""
    from PIL import Image, ImageOps

    if not _is_supported(data):
        raise ValueError(ui.VALUES["pb_err_format"])
    try:
        # Pillow has its own, far higher, limits: past the first it only warns,
        # which is made an error here, and past the second open() raises.
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            picture = Image.open(io.BytesIO(data), formats=FORMATS)
        width, height = picture.size
        if width * height > MAX_PIXELS:
            raise _TooLarge
        picture.load()
        return ImageOps.exif_transpose(picture).convert("RGB")
    except (_TooLarge, Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise ValueError(ui.VALUES["pb_err_too_large"]) from None
    except Exception:  # noqa: BLE001 - a damaged file fails in many ways in Pillow
        raise ValueError(ui.VALUES["pb_err_damaged"]) from None


def _crop(value, width: int, height: int):
    """`value` as [x, y, size] inside a width x height picture, or None if absent."""
    if value is None:
        return None
    # type(), not isinstance(): true and false are not numbers of pixels.
    if (isinstance(value, list) and len(value) == 3
            and all(type(v) is int and v >= 0 for v in value)):
        x, y, size = value
        if size > 0 and x + size <= width and y + size <= height:
            return value
    raise ValueError(ui.VALUES["pb_err_bad_crop"])


def solve(request: dict) -> dict:
    try:
        import numpy as np
        import PIL.Image  # noqa: F401
        import scipy.optimize  # noqa: F401 - the vision code imports it late

        from clues.puzzle_box.solvers import puzzle_box_vision as vision
    except ImportError:
        raise ValueError(ui.VALUES["pb_err_needs_packages"]) from None

    picture = _picture(_upload(request.get("image")))
    crop = _crop(request.get("crop"), *picture.size)
    try:
        answer = vision.recognize_pixels(np.asarray(picture), vision.load_references(),
                                         crop=crop)
    except ValueError as exc:
        # The player has just cropped by hand, so don't send them to do that.
        if crop is not None:
            for plain, cropped in CROP_MESSAGES.items():
                if str(exc) == ui.VALUES[plain]:
                    raise ValueError(ui.VALUES[cropped]) from None
        raise
    return {"ok": True, **answer}
