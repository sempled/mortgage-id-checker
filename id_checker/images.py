"""Validating an upload before it goes anywhere else."""

import hashlib
import io
import warnings
from dataclasses import dataclass

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_PIXELS = 50_000_000
MIN_SHORT_EDGE = 300
# Largest long edge that current Claude models see at full resolution.
MAX_LONG_EDGE = 2576
ACCEPTED_FORMATS = ("JPEG", "PNG", "WEBP")


class ImageError(ValueError):
    """The upload cannot be used. The message is safe to show to the user."""


@dataclass(frozen=True)
class PreparedImage:
    jpeg: bytes
    """Re-encoded pixels, without the original's metadata such as GPS location."""
    source_sha256: str


def prepare(upload: bytes) -> PreparedImage:
    if not upload:
        raise ImageError("The file is empty.")
    if len(upload) > MAX_UPLOAD_BYTES:
        raise ImageError("The file is larger than 10 MB.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            image = Image.open(io.BytesIO(upload), formats=ACCEPTED_FORMATS)
            if image.width * image.height > MAX_PIXELS:
                raise ImageError("The image has too many pixels.")
            pixels = ImageOps.exif_transpose(image).convert("RGB")
    except ImageError:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError) as error:
        raise ImageError("Upload a JPEG, PNG or WebP image.") from error
    except (OSError, SyntaxError, ValueError) as error:
        raise ImageError("The image is damaged and could not be opened.") from error
    if min(pixels.size) < MIN_SHORT_EDGE:
        raise ImageError("The image is too small to read. Use one at least 300 pixels high.")

    pixels.thumbnail((MAX_LONG_EDGE, MAX_LONG_EDGE))
    output = io.BytesIO()
    pixels.save(output, "JPEG", quality=92)
    return PreparedImage(output.getvalue(), hashlib.sha256(upload).hexdigest())
