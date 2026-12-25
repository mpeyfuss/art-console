#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow>=11", "numpy>=2"]
# ///
"""Build the not xcopy game.

    uv run tools/build_not_xcopy.py             # -> build/not-xcopy/

Downloads each work listed in games/not-xcopy/works.json once, into
build/not-xcopy-sources/, and shrinks it for the 720x480 screen. The art isn't
kept in git: XCOPY's is CC0, but the remixes belong to the artists who made them.
"""

import hashlib
import json
import shutil
import sys
import urllib.request
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

ROOT = Path(__file__).resolve().parent.parent
GAME = ROOT / "games" / "not-xcopy"
SOURCES = ROOT / "build" / "not-xcopy-sources"
OUT = ROOT / "build" / "not-xcopy"
FONTS = ["HostGrotesk-Display", "HostGrotesk-SemiBold", "HostGrotesk-Regular", "GeistMono-Regular"]

# Everything gets the same resolution. Most remixes are 600px and XCOPY's files go
# up to 4096px, so otherwise the sharp close-ups would always be his.
LONGEST = 600
MAX_FRAMES = 24
Image.MAX_IMAGE_PIXELS = None


def download(work: dict) -> str | None:
    path = SOURCES / work["id"]
    if path.exists():
        return None
    request = urllib.request.Request(work["file"], headers={"User-Agent": "Mozilla/5.0"})
    for _ in range(3):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                part = path.with_suffix(".part")
                part.write_bytes(response.read())
                part.replace(path)
                return None
        except OSError as error:
            problem = error
    return f"{work['id']}: {problem}"


def focus_point(image: Image.Image) -> list[float]:
    """Where the close-up looks: the busiest area, leaning toward the middle."""
    small = np.asarray(image.convert("L").resize((64, 64)), dtype=float)
    edges = np.abs(np.gradient(small)[0]) + np.abs(np.gradient(small)[1])
    size = 24
    sums = np.pad(edges, ((1, 0), (1, 0))).cumsum(0).cumsum(1)
    windows = sums[size:, size:] - sums[:-size, size:] - sums[size:, :-size] + sums[:-size, :-size]
    centers = (np.arange(windows.shape[0]) + size / 2) / 64
    pull = 1 - 0.9 * ((centers[:, None] - 0.45) ** 2 + (centers[None, :] - 0.5) ** 2)
    y, x = np.unravel_index((windows * pull).argmax(), windows.shape)
    return [round(float(centers[x]), 2), round(float(centers[y]), 2)]


def prepare(work: dict) -> dict:
    with Image.open(SOURCES / work["id"]) as source:
        count = getattr(source, "n_frames", 1)
        k = LONGEST / max(source.size)
        size = (round(source.width * k), round(source.height * k))
        keep = sorted({i * count // min(count, MAX_FRAMES) for i in range(min(count, MAX_FRAMES))})
        frames, ms = [], []
        for i in range(count):
            source.seek(i)
            duration = source.info.get("duration", 100)
            if duration < 20:  # browsers slow these down, so that's how they're known
                duration = 100
            if i in keep:
                image = ImageOps.exif_transpose(source) if count == 1 else source
                rgba = image.convert("RGBA")
                flat = Image.new("RGB", rgba.size, "black")
                flat.paste(rgba, mask=rgba.getchannel("A"))
                frames.append(flat.resize(size, Image.Resampling.LANCZOS, reducing_gap=2))
                ms.append(0)
            else:
                source.load()  # later frames build on this one
            ms[-1] += round(duration)
    sheet = Image.new("RGB", (size[0], size[1] * len(frames)))
    for i, frame in enumerate(frames):
        sheet.paste(frame, (0, i * size[1]))
    sheet.save(OUT / "not-xcopy" / "art" / f"{work['id']}.jpg", quality=88, subsampling=0)
    best = max(frames, key=lambda f: np.asarray(f.convert("L")).std())
    ImageOps.fit(best, (164, 164)).save(OUT / "not-xcopy" / "thumbs" / f"{work['id']}.jpg", quality=88)
    shown = {k: v for k, v in work.items() if k not in ("url", "file")}
    return {"focus": focus_point(best), **shown, "size": list(size), "ms": ms}


def cover(works: list[dict]) -> None:
    """The picture shown beside the game in the menu."""
    image = Image.new("RGB", (720, 600), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 719, 599), outline="black", width=4)
    font = ImageFont.truetype(ROOT / "theme" / "fonts" / "HostGrotesk-Display.ttf", 176)
    draw.text((28, 150), "not", font=font, fill="black", anchor="ls")
    draw.text((28, 290), "xcopy", font=font, fill="black", anchor="ls")
    for i, work in enumerate([w for w in works if w["xcopy"]][:4]):
        with Image.open(OUT / "not-xcopy" / "thumbs" / f"{work['id']}.jpg") as thumb:
            image.paste(thumb.resize((178, 178)), (4 + i * 178, 418))
    draw.rectangle((0, 350, 719, 417), fill="#ffe500", outline="black", width=4)
    image.save(OUT / "not-xcopy" / "cover.png")


def main() -> None:
    works = json.loads((GAME / "works.json").read_text(encoding="utf-8"))
    SOURCES.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(6) as pool:
        problems = [p for p in pool.map(download, works) if p]
    if problems:
        sys.exit("Couldn't download:\n  " + "\n  ".join(problems))

    shutil.rmtree(OUT, ignore_errors=True)
    data = OUT / "not-xcopy"
    for folder in ("art", "thumbs", "fonts"):
        (data / folder).mkdir(parents=True)
    with ProcessPoolExecutor(4) as pool:
        built = list(pool.map(prepare, works))
    (data / "works.json").write_text(json.dumps(built, ensure_ascii=False), encoding="utf-8")
    # For tools/release.py: updates only change the game on consoles that have these images. Commit it.
    digest = hashlib.sha256((data / "works.json").read_bytes()).hexdigest()
    (GAME / "images.sha256").write_text(digest + "\n")
    for font in FONTS:
        shutil.copy(ROOT / "theme" / "fonts" / f"{font}.ttf", data / "fonts")
    shutil.copy(GAME / "not xcopy.pygame", OUT)
    cover(works)
    size = sum(p.stat().st_size for p in OUT.rglob("*") if p.is_file()) / 1e6
    print(f"{len(built)} works, {size:.0f} MB in {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
