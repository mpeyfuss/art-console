#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow>=11"]
# ///
"""Gather the page the console serves to its owner.

    uv run tools/build_page.py             # -> build/page/

It converts videos in the owner's browser with ffmpeg.wasm, which this downloads once (about 45 MB)
so the console can serve it with no internet. ffmpeg.wasm's converter is GPL, and its parts are listed
in build/page/www/ffmpeg/ABOUT.txt.
"""

import base64
import hashlib
import io
import shutil
import sys
import tarfile
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "device" / "page"
FONTS = ROOT / "theme" / "fonts"
OUT = ROOT / "build" / "page"
SOURCES = ROOT / "build" / "page-sources"
VERSION = "0.13.0"
PACKAGES = {
    "ffmpeg": (
        "sha512-u/Oni6b2l3MuG11V+ymCrnqfNNyX3XdL5zL3E0/NkrE4wMINiiRipwDp8OroNmI4GqXnATX0gGpTNd0k+/ZcEw==",
        ["ffmpeg.js", "43.ffmpeg.js"],
    ),
    "core": (
        "sha512-X1UxYeEXkfL26KLzw6sRw/fOq42rtNDHGyue1sX8gOTGVe5QHTaEgvD7Tu/fgQdoCqONrVHLaV2DZeK8xGJdPQ==",
        ["ffmpeg-core.js", "ffmpeg-core.wasm"],
    ),
}
ABOUT = f"""\
ffmpeg.wasm {VERSION}, unchanged, from https://www.npmjs.com/org/ffmpeg
Source: https://github.com/ffmpegwasm/ffmpeg.wasm

ffmpeg.js, 43.ffmpeg.js: MIT
ffmpeg-core.js, ffmpeg-core.wasm: GPL-2.0-or-later. They contain FFmpeg and x264.
"""


def package(name: str, digest: str) -> bytes:
    file = SOURCES / f"{name}-{VERSION}.tgz"
    if not file.exists():
        SOURCES.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(
            f"https://registry.npmjs.org/@ffmpeg/{name}/-/{name}-{VERSION}.tgz", timeout=120
        ) as r:
            file.write_bytes(r.read())
    data = file.read_bytes()
    if "sha512-" + base64.b64encode(hashlib.sha512(data).digest()).decode() != digest:
        file.unlink()
        sys.exit(f"{file.name} failed its integrity check and was deleted. Run this again.")
    return data


def hint(out: Path) -> None:
    """What Art shows on the console when there's no art."""
    image = Image.new("RGB", (720, 480), "white")
    draw = ImageDraw.Draw(image)

    def write(at: tuple[int, int], text: str, font: str, size: int) -> None:
        face = ImageFont.truetype(FONTS / f"{font}.ttf", size)
        draw.text(at, text, font=face, fill="black", anchor="ls")

    draw.rectangle((8, 8, 711, 471), outline="black", width=2)
    write((22, 104), "Add your art", "HostGrotesk-Display", 100)
    draw.rectangle((8, 138, 711, 139), fill="black")
    write((22, 186), "1  Connect to a computer with a USB cable.", "HostGrotesk-Regular", 26)
    draw.rectangle((8, 208, 711, 209), fill="black")
    write((22, 256), "2  Open this address (use Safari on a Mac):", "HostGrotesk-Regular", 26)
    draw.rectangle((10, 280, 709, 389), fill="#ffe500")
    write((22, 358), "http://10.10.10.10", "HostGrotesk-SemiBold", 68)
    draw.rectangle((8, 390, 711, 391), fill="black")
    write((22, 440), "3  Drop files onto the page.", "HostGrotesk-Regular", 26)
    image.save(out, optimize=True)


def main() -> None:
    packages = {name: package(name, digest) for name, (digest, _) in PACKAGES.items()}
    shutil.rmtree(OUT, ignore_errors=True)
    shutil.copytree(PAGE, OUT, ignore=shutil.ignore_patterns("art_console", "__pycache__", ".*"))
    engine = OUT / "www" / "ffmpeg"
    engine.mkdir()
    for name, data in packages.items():
        with tarfile.open(fileobj=io.BytesIO(data)) as tar:
            for wanted in PACKAGES[name][1]:
                (engine / wanted).write_bytes(tar.extractfile(f"package/dist/umd/{wanted}").read())
    (engine / "ABOUT.txt").write_text(ABOUT)
    (OUT / "www" / "fonts").mkdir()
    for font in ("HostGrotesk-Display", "HostGrotesk-SemiBold", "HostGrotesk-Regular", "GeistMono-Regular"):
        shutil.copy(FONTS / f"{font}.ttf", OUT / "www" / "fonts")
    hint(OUT / "add-your-art.png")
    size = sum(p.stat().st_size for p in OUT.rglob("*") if p.is_file()) / 1e6
    print(f"{size:.0f} MB in {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
