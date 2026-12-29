#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow>=11"]
# ///
"""Turn a folder of art into an EmulationStation "system".

    uv run tools/build_collection.py            # collection/ -> build/art/

Every image, GIF and video in the source folder becomes one entry. Titles come
from the filename unless collection.toml says otherwise (see
collection.example.toml). Needs ffmpeg and ffprobe on PATH for GIFs and videos.

SVG and HTML files, and folders with an index.html, are skipped. The owner's page
turns those into pictures and videos.

The owner's page converts by the same rules, in device/page/www/app.js. Change
them together.
"""

import argparse
import math
import re
import shutil
import subprocess
import sys
import tomllib
import xml.etree.ElementTree as ET
from pathlib import Path

from PIL import Image, ImageOps

SCREEN = (720, 480)
# Stills are kept at up to 2x the screen so zooming in the viewer stays sharp.
STILL_BOX = (SCREEN[0] * 2, SCREEN[1] * 2)
# At or below this size a still is treated as pixel art: scaled up by whole
# numbers with hard edges, instead of being blurred by the launcher.
PIXEL_ART_MAX = 256

STILLS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}
MOTION = {".gif", ".mp4", ".mov", ".webm", ".mkv", ".m4v"}
WEB = {".svg", ".html", ".htm"}


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "untitled"


def title_from(path: Path) -> str:
    return re.sub(r"[_\s]+", " ", path.stem).strip()


def load_metadata(source: Path) -> tuple[dict, dict[str, dict]]:
    path = source / "collection.toml"
    if not path.exists():
        return {}, {}
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    works = {}
    for work in data.get("artwork", []):
        if "file" not in work:
            sys.exit(f"{path}: every [[artwork]] needs a file")
        if (source / work["file"] / "index.html").is_file():
            continue  # find_art says it's skipped
        if not (source / work["file"]).is_file():
            sys.exit(f"{path}: {work['file']} is listed but does not exist")
        if work["file"] in works:
            sys.exit(f"{path}: {work['file']} is listed twice")
        works[work["file"]] = work
    return data.get("defaults", {}), works


def find_art(source: Path, listed: list[str]) -> list[Path]:
    """Listed works first, in the order given, then everything else by name."""
    # A folder with an index.html is one piece, so what's inside it isn't listed.
    folders = {p.parent for p in source.rglob("index.html") if p.parent != source}

    found = sorted(
        (
            p
            for p in source.rglob("*")
            if p.is_file()
            and p.suffix.lower() in STILLS | MOTION | WEB
            and not any(part.startswith(".") for part in p.relative_to(source).parts)
            and not folders.intersection(p.parents)
        ),
        key=lambda p: str(p.relative_to(source)).lower(),
    )
    skipped = [p for p in found if p.suffix.lower() in WEB]
    found = [p for p in found if p not in skipped]
    for path in sorted([*folders, *skipped]):
        print(f"Skipped {path.relative_to(source)}: add HTML and SVG works on the owner page.")
    order = {name: i for i, name in enumerate(listed)}
    return sorted(found, key=lambda p: order.get(p.relative_to(source).as_posix(), len(order)))


def convert_still(src: Path, out_dir: Path, slug: str) -> Path:
    with Image.open(src) as opened:
        img = ImageOps.exif_transpose(opened)
        img = img.convert("RGBA" if img.has_transparency_data else "RGB")
    if max(img.size) <= PIXEL_ART_MAX:
        factor = max(1, min(STILL_BOX[0] // img.width, STILL_BOX[1] // img.height))
        img = img.resize((img.width * factor, img.height * factor), Image.Resampling.NEAREST)
        lossless = True
    else:
        img.thumbnail(STILL_BOX, Image.Resampling.LANCZOS)
        lossless = src.suffix.lower() == ".png"
    if img.mode == "RGBA" or lossless:
        out = out_dir / f"{slug}.png"
        img.save(out, optimize=True)
    else:
        out = out_dir / f"{slug}.jpg"
        img.save(out, quality=92, subsampling=0)
    return out


def run(*args: str) -> str:
    result = subprocess.run(args, check=False, capture_output=True, text=True)
    if result.returncode:
        sys.exit(f"{args[0]} failed:\n{result.stderr.strip()[-1500:]}")
    return result.stdout


def probe(src: Path) -> tuple[float, bool, int]:
    """Duration in seconds, whether there is sound, and the longest side."""
    duration = run(
        "ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(src)
    ).strip()
    streams = run(
        "ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height",
        "-of", "csv=p=0", str(src),
    ).split()  # fmt: skip
    video = next((s.split(",") for s in streams if s.startswith("video")), None)
    if video is None:
        sys.exit(f"{src}: no video stream")
    has_audio = any(s.startswith("audio") for s in streams)
    try:
        seconds = float(duration)
    except ValueError:
        seconds = 0.0
    return seconds, has_audio, max(int(video[1]), int(video[2]))


def convert_motion(
    src: Path, out_dir: Path, images: Path, slug: str, min_seconds: float
) -> tuple[Path, Path, Path]:
    """Return the work, its still, and the video the list plays beside its name."""
    out, poster = out_dir / f"{slug}.mp4", images / f"{slug}.jpg"
    seconds, has_audio, longest = probe(src)
    scaler = "neighbor" if longest <= PIXEL_ART_MAX else "lanczos"
    fit = (
        f"scale={SCREEN[0]}:{SCREEN[1]}:force_original_aspect_ratio=decrease"
        f":force_divisible_by=2:flags={scaler}"
    )
    audio = ["-c:a", "aac", "-b:a", "128k", "-ac", "2"] if has_audio else ["-an"]
    once = out_dir / f".{slug}.once.mp4"
    # A loop of only a few frames can't keep its timing at 30 fps, so encode a
    # couple of seconds of it.
    lead = math.ceil(2 / seconds) if 0 < seconds < 1 else 1
    seconds *= lead
    run(
        "ffmpeg", "-y", "-v", "error", "-stream_loop", str(lead - 1), "-i", str(src),
        "-map", "0:v:0", "-map", "0:a:0?", "-vf", f"{fit},fps=30,format=yuv420p",
        "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-profile:v", "main",
        # Grainy works would otherwise take more than the device can be sure to read and decode.
        "-maxrate", "8M", "-bufsize", "8M",
        *audio, "-movflags", "+faststart", str(once),
    )  # fmt: skip
    # The list plays works silently. The console may remember that a video was
    # muted and keep the work silent when it is opened, so rather than muting it,
    # give the list a copy without sound. The list repeats it by itself.
    preview = out
    if has_audio:
        preview = images / f"{slug}.mp4"
        run(
            "ffmpeg", "-y", "-v", "error", "-i", str(once), "-an", "-c", "copy",
            "-movflags", "+faststart", str(preview),
        )  # fmt: skip
    # Batocera's viewer closes when a video ends, so short loops are repeated.
    # Copying the encoded frames keeps this quick.
    if 0 < seconds < min_seconds:
        repeats = math.ceil(min_seconds / seconds) - 1
        run(
            "ffmpeg", "-y", "-v", "error", "-stream_loop", str(repeats),
            "-i", str(once), "-c", "copy", "-movflags", "+faststart", str(out),
        )  # fmt: skip
        once.unlink()
    else:
        once.rename(out)
    run("ffmpeg", "-y", "-v", "error", "-i", str(out), "-frames:v", "1", "-q:v", "2", str(poster))
    return out, poster, preview


def add_entry(
    gamelist: ET.Element,
    number: int,
    work: dict,
    media: Path,
    poster: Path | None,
    preview: Path | None,
    root: Path,
) -> None:
    game = ET.SubElement(gamelist, "game")

    def put(tag: str, value: object) -> None:
        if value not in (None, ""):
            ET.SubElement(game, tag).text = str(value)

    put("path", f"./{media.relative_to(root).as_posix()}")
    put("name", work["title"])
    put("sortname", f"{number:03d}")  # keeps collection.toml's order
    put("desc", work.get("notes"))
    put("image", f"./{(poster or media).relative_to(root).as_posix()}")
    if preview:
        put("video", f"./{preview.relative_to(root).as_posix()}")
    # EmulationStation has fixed field names; the theme relabels these.
    put("developer", work.get("artist"))
    put("genre", work.get("medium"))
    if year := work.get("year"):
        put("releasedate", f"{int(year):04d}0101T000000")


def main() -> None:
    parser = argparse.ArgumentParser(description="Build the art collection for the device.")
    parser.add_argument("source", nargs="?", type=Path, default=Path("collection"))
    parser.add_argument("output", nargs="?", type=Path, default=Path("build/art"))
    parser.add_argument(
        "--min-seconds", type=float, default=120, help="repeat shorter videos to at least this long"
    )
    args = parser.parse_args()

    if not args.source.is_dir():
        sys.exit(f"{args.source} is not a folder. Create it and add some art.")
    defaults, works = load_metadata(args.source)
    art = find_art(args.source, list(works))
    if not art:
        sys.exit(f"No art found in {args.source}")
    if any(p.suffix.lower() in MOTION for p in art) and not shutil.which("ffmpeg"):
        sys.exit("GIFs and videos need ffmpeg: brew install ffmpeg")

    root = args.output
    marker = root / ".art-console"
    if root.exists():
        if any(root.iterdir()) and not marker.exists():
            sys.exit(f"{root} was not made by this script, so it won't be replaced")
        shutil.rmtree(root)
    (root / "images").mkdir(parents=True)
    marker.touch()

    gamelist = ET.Element("gameList")
    for number, src in enumerate(art, start=1):
        name = src.relative_to(args.source).as_posix()
        work = {"title": title_from(src), **defaults, **works.get(name, {})}
        slug = f"{number:03d}-{slugify(work['title'])}"
        print(f"{number:3d}/{len(art)}  {work['title']}")
        preview = None
        if src.suffix.lower() in MOTION:
            media, poster, preview = convert_motion(src, root, root / "images", slug, args.min_seconds)
        else:
            media, poster = convert_still(src, root, slug), None
        add_entry(gamelist, number, work, media, poster, preview, root)

    ET.indent(gamelist, space="\t")
    ET.ElementTree(gamelist).write(root / "gamelist.xml", encoding="utf-8", xml_declaration=True)
    size = sum(p.stat().st_size for p in root.rglob("*") if p.is_file())
    print(f"{len(art)} works, {size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
