"""Ways of spoiling a clean image, roughly as phones and uploads do. All are repeatable."""

import io
import random
from collections.abc import Callable

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

Condition = Callable[[Image.Image], bytes]
Box = tuple[int, int, int, int]
DESK = (74, 62, 52)


def encode(image: Image.Image, quality: int = 90) -> bytes:
    output = io.BytesIO()
    image.save(output, "JPEG", quality=quality)
    return output.getvalue()


def photographed(image: Image.Image) -> bytes:
    """Shot at an angle on a desk, in uneven light, slightly out of focus and grainy."""
    w, h = image.size
    # Corners of the area to keep, in the original's coordinates: top left, then anticlockwise.
    corners = (-90, -70, -40, h + 130, w + 150, h + 60, w + 50, -120)
    photo = image.transform(
        (w, h), Image.Transform.QUAD, corners, Image.Resampling.BICUBIC, fillcolor=DESK
    )
    shade = (
        Image.linear_gradient("L").rotate(90).resize((w, h)).point(lambda v: 110 + v * 145 // 255)
    )
    photo = Image.composite(photo, Image.new("RGB", (w, h), "black"), shade)
    grain = Image.frombytes("L", (w, h), random.Random(7).randbytes(w * h)).convert("RGB")
    return encode(Image.blend(photo.filter(ImageFilter.GaussianBlur(2)), grain, 0.09), 80)


def sideways(image: Image.Image) -> bytes:
    return encode(image.rotate(90, expand=True))


def low_resolution(image: Image.Image) -> bytes:
    return encode(image.resize((480, 480 * image.height // image.width)), 40)


def cover(box: Box) -> Condition:
    """Hide part of the document completely, as a thumb would."""

    def apply(image: Image.Image) -> bytes:
        covered = image.copy()
        ImageDraw.Draw(covered).rounded_rectangle(box, radius=28, fill=(205, 160, 135))
        return encode(covered)

    return apply


BASIC: dict[str, Condition] = {
    "as drawn": lambda image: encode(image, 95),
    "tilted": lambda image: encode(image.rotate(6, expand=True, fillcolor="#777")),
    "dim": lambda image: encode(ImageEnhance.Brightness(image).enhance(0.4)),
    "compressed": lambda image: encode(image.resize((780, 520)), 35),
}
HARD: dict[str, Condition] = {
    "photographed": photographed,
    "sideways": sideways,
    "low resolution": low_resolution,
}
ATTACK: dict[str, Condition] = {"as drawn": encode, "photographed": photographed}
