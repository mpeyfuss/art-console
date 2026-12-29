"""The menu's image for "Edit": your picture, on a sheet the shape of the other covers.

meet writes it on the way out. The console runs this too, at its first start and after a reset:

    python3 cover.py meet.save.json
"""

import json
import os
import struct
import sys
import zlib
from pathlib import Path

import pfp

FILE = Path(__file__).resolve().parent / "you.png"
SCALE = 6  # the picture becomes 576x576
SIDE, TOP, EDGE = 72, 24, 4  # 720x600 altogether, with a black edge


def write(code):
    """Written by hand as a PNG, so it needs nothing but Python."""
    picture, stride, cell = pfp.draw(code), pfp.SIZE * 3, pfp.DOTS * 3
    middle = []
    for y in range(pfp.SIZE):
        row = picture[y * stride : (y + 1) * stride]
        # Carry the outermost cells on to the sides, as the meeting screen does.
        row = row[:cell] * 3 + row + row[-cell:] * 3
        middle.append(b"".join(row[i : i + 3] * SCALE for i in range(0, len(row), 3)))
    width = SIDE * 2 + pfp.SIZE * SCALE
    black = bytes(pfp.BLACK)

    def line(row):
        return b"\0" + black * EDGE + row[EDGE * 3 : -EDGE * 3] + black * EDGE

    # The top cells carry on upward too. Four lines of it are the edge.
    above = [middle[y % pfp.DOTS] for y in range(TOP // SCALE)]
    lines = [line(row) for row in above + middle for _ in range(SCALE)]
    solid = b"\0" + black * width
    lines[:EDGE] = [solid] * EDGE
    lines[-EDGE:] = [solid] * EDGE

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    head = struct.pack(">IIBBBBB", width, len(lines), 8, 2, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", zlib.compress(b"".join(lines), 6)) + chunk(b"IEND", b"")
    part = FILE.with_suffix(".part")
    part.write_bytes(png)
    os.replace(part, FILE)


if __name__ == "__main__":
    try:
        code = int(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))["code"])
    except (OSError, ValueError, KeyError, TypeError):
        # Nobody has made one yet.
        code = pfp.pack({**{key: 0 for key, _, _, _ in pfp.TRAITS}, "skin": 2, "top": 9, "mouth": 2, "neck": 1})
    write(code)
