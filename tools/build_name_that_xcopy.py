#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow>=11", "numpy>=2", "playwright>=1.50"]
# ///
"""Build the name that xcopy game.

    uv run tools/build_name_that_xcopy.py       # -> build/name-that-xcopy/

Downloads each work listed in games/name-that-xcopy/works.json once, into
build/name-that-xcopy-sources/, and shrinks it for the 720x480 screen. All of it is
by XCOPY and CC0, but it's too big to keep in git. A few works are SVGs, which are
captured in Google Chrome.
"""

import io
import json
import shutil
import sys
import urllib.request
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps
from playwright.sync_api import Error as ChromeError
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
GAME = ROOT / "games" / "name-that-xcopy"
SOURCES = ROOT / "build" / "name-that-xcopy-sources"
OUT = ROOT / "build" / "name-that-xcopy"
FONTS = ["HostGrotesk-Display", "HostGrotesk-SemiBold", "HostGrotesk-Regular", "GeistMono-Regular"]

LONGEST = 600  # pixels, so a close-up is still sharp enough
MAX_FRAMES = 24
# An SVG has no frames, so take these. Most of them repeat after 0.16 or 0.32 seconds.
SVG_FRAMES, SVG_MS = 16, 80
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


def is_svg(work: dict) -> bool:
    with (SOURCES / work["id"]).open("rb") as file:
        return b"http://www.w3.org/2000/svg" in file.read(500)


def capture(works: list[dict]) -> None:
    """Turn each SVG into a WebP beside it, once. Its clock is stopped and moved by hand."""
    wanted = [w for w in works if is_svg(w) and not (SOURCES / f"{w['id']}.webp").exists()]
    if not wanted:
        return
    with sync_playwright() as p:
        try:
            chrome = p.chromium.launch(channel="chrome")
        except ChromeError:
            sys.exit("Google Chrome is needed to capture the SVG works. Install it, then run this again.")
        page = chrome.new_page(viewport={"width": LONGEST, "height": LONGEST})
        page.route("http*://**", lambda route: route.abort())  # they're complete, so nothing is fetched
        for work in wanted:
            # Chrome goes by the end of the name
            file = SOURCES / f"{work['id']}.svg"
            shutil.copy(SOURCES / work["id"], file)
            page.goto(file.as_uri())
            page.evaluate("""() => {
                const svg = document.documentElement
                svg.style.width = "100vw"
                svg.style.height = "100vh"
                svg.pauseAnimations()
            }""")
            frames = []
            for i in range(SVG_FRAMES):
                page.evaluate(
                    """ms => {
                        document.documentElement.setCurrentTime(ms / 1000)
                        for (const a of document.getAnimations()) { a.pause(); a.currentTime = ms }
                    }""",
                    i * SVG_MS,
                )
                frames.append(Image.open(io.BytesIO(page.screenshot())).convert("RGB"))
            file.unlink()
            part = SOURCES / f"{work['id']}.part"
            frames[0].save(part, "WEBP", save_all=True, append_images=frames[1:], duration=SVG_MS, lossless=True)
            part.replace(file.with_suffix(".webp"))
        chrome.close()


def check(works: list[dict]) -> None:
    """Each work needs two wrong titles, and they have to be of other works in the game."""
    ids = {w["id"] for w in works}
    for work in works:
        others = work["others"]
        if len(set(others)) != 2 or work["id"] in others or not set(others) <= ids:
            sys.exit(f"{work['id']}: others has to name two other works in the list")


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
    captured = SOURCES / f"{work['id']}.webp"
    with Image.open(captured if captured.exists() else SOURCES / work["id"]) as source:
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
    sheet.save(OUT / "name-that-xcopy" / "art" / f"{work['id']}.jpg", quality=88, subsampling=0)
    best = max(frames, key=lambda f: np.asarray(f.convert("L")).std())
    ImageOps.fit(best, (164, 164)).save(OUT / "name-that-xcopy" / "thumbs" / f"{work['id']}.jpg", quality=88)
    shown = {k: v for k, v in work.items() if k not in ("url", "file")}
    return {"focus": focus_point(best), **shown, "size": list(size), "ms": ms}


def cover() -> None:
    """The picture shown beside the game in the menu."""
    image = Image.new("RGB", (720, 600), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 719, 599), outline="black", width=4)
    font = ImageFont.truetype(ROOT / "fonts" / "HostGrotesk-Display.ttf", 148)
    draw.text((28, 142), "name that", font=font, fill="black", anchor="ls")
    draw.text((28, 290), "xcopy", font=font, fill="black", anchor="ls")
    known = ("right-click-and-save-as-guy", "last-selfie", "max-pain", "hope")
    for i, name in enumerate(known):
        with Image.open(OUT / "name-that-xcopy" / "thumbs" / f"{name}.jpg") as thumb:
            image.paste(thumb.resize((178, 178)), (4 + i * 178, 418))
    draw.rectangle((0, 350, 719, 417), fill="#ffe500", outline="black", width=4)
    image.save(OUT / "name-that-xcopy" / "cover.png")


def main() -> None:
    works = json.loads((GAME / "works.json").read_text(encoding="utf-8"))
    check(works)
    SOURCES.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(6) as pool:
        problems = [p for p in pool.map(download, works) if p]
    if problems:
        sys.exit("Couldn't download:\n  " + "\n  ".join(problems))

    capture(works)
    shutil.rmtree(OUT, ignore_errors=True)
    data = OUT / "name-that-xcopy"
    for folder in ("art", "thumbs", "fonts"):
        (data / folder).mkdir(parents=True)
    with ProcessPoolExecutor(4) as pool:
        built = list(pool.map(prepare, works))
    (data / "works.json").write_text(json.dumps(built, ensure_ascii=False), encoding="utf-8")
    for font in FONTS:
        shutil.copy(ROOT / "fonts" / f"{font}.ttf", data / "fonts")
    shutil.copy(GAME / "name that xcopy.pygame", OUT)
    cover()
    size = sum(p.stat().st_size for p in OUT.rglob("*") if p.is_file()) / 1e6
    print(f"{len(built)} works, {size:.0f} MB in {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
