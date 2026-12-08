"""A small circle of initials for the learner's side of the chat.

We draw it with Pillow and cache it, because the same name comes up on every rerun.
"""
from __future__ import annotations

import io
import re
from functools import lru_cache

BLUE = (37, 99, 192)
WHITE = (255, 255, 255)


# Two words give two initials. One word gives its first two letters. A blank name falls back to the email, then a question mark.
def initials(name: str = "", email: str = "") -> str:
    source = (name or "").strip() or (email or "").split("@")[0]
    words = [w for w in re.split(r"[\s._-]+", source) if w and w[0].isalnum()]
    if not words:
        return "?"
    if len(words) == 1:
        return words[0][:2].upper()
    return (words[0][0] + words[-1][0]).upper()


@lru_cache(maxsize=64)
# Pillow's default font gained a size argument recently. Older versions raise, and we use the plain font rather than fail the chat.
def avatar_png(text: str, size: int = 96) -> bytes:
    from PIL import Image, ImageDraw, ImageFont

    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)
    draw.ellipse((0, 0, size - 1, size - 1), fill=BLUE)
    try:
        font = ImageFont.load_default(size=int(size * 0.42))
    except TypeError:
        font = ImageFont.load_default()
    label = (text or "?")[:2]
    box = draw.textbbox((0, 0), label, font=font)
    x = (size - (box[2] - box[0])) / 2 - box[0]
    y = (size - (box[3] - box[1])) / 2 - box[1]
    draw.text((x, y), label, fill=WHITE, font=font)
    out = io.BytesIO()
    im.save(out, format="PNG")
    return out.getvalue()
