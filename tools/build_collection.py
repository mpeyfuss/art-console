#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow>=11", "playwright>=1.50"]
# ///
"""Turn a folder of art into an EmulationStation "system".

    uv run tools/build_collection.py            # collection/ -> build/art/

Every image, GIF and video in the source folder becomes one entry. Titles come
from the filename unless collection.toml says otherwise (see
collection.example.toml). Needs ffmpeg and ffprobe on PATH for GIFs and videos.

SVG and HTML files, and folders with an index.html, run live on the device in
its own browser. They go to build/art-live/, because the device has to start
them differently. Needs Google Chrome, to picture them for the list.

The owner's page converts by the same rules, in device/page/www/app.js. Change
them together.
"""

import argparse
import html
import math
import re
import shlex
import shutil
import subprocess
import sys
import tomllib
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

from PIL import Image, ImageOps
from playwright.sync_api import Browser, sync_playwright
from playwright.sync_api import Error as BrowserError

SCREEN = (720, 480)
# Stills are kept at up to 2x the screen so zooming in the viewer stays sharp.
STILL_BOX = (SCREEN[0] * 2, SCREEN[1] * 2)
# At or below this size a still is treated as pixel art: scaled up by whole
# numbers with hard edges, instead of being blurred by the launcher.
PIXEL_ART_MAX = 256

STILLS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}
MOTION = {".gif", ".mp4", ".mov", ".webm", ".mkv", ".m4v"}
SITE = "http://art.invalid"
LIVE = {".svg", ".html", ".htm"}

BUTTONS = Path(__file__).resolve().parent.parent / "device/browser/buttons.keys"
# How the device starts a live piece. The folder it's in is wherever deploy.sh put it.
LAUNCHER = """\
exec python3 /userdata/system/art-browser/open.py "$(dirname "$0")"/{page} {background} {query} \\
	>>/userdata/system/logs/art-browser.log 2>&1
"""
# There's no mouse on the device, so A (which types X) clicks the middle of the piece.
CLICKER = """
<script>
addEventListener("keydown", e => {
	if (e.code !== "KeyX" || e.repeat) return;
	const at = { clientX: innerWidth / 2, clientY: innerHeight / 2, bubbles: true, cancelable: true, view: window };
	const target = document.elementFromPoint(at.clientX, at.clientY) || document.body;
	for (const type of ["pointerdown", "mousedown", "pointerup", "mouseup", "click"])
		target.dispatchEvent(new (type.startsWith("p") ? PointerEvent : MouseEvent)(type, at));
});
</script>
"""
# Shows a piece made for one fixed size whole, in the middle of the screen.
FRAME = """\
<!doctype html>
<meta charset="utf-8">
<style>
	body {{ margin: 0; overflow: hidden }}
	iframe {{ position: absolute; left: 50%; top: 50%; width: {width}px; height: {height}px; border: 0;
		transform: translate(-50%, -50%) scale({scale:.5f}) }}
</style>
<iframe src="{page}" onload="this.contentWindow.focus()"></iframe>
"""


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "untitled"


def title_from(path: Path) -> str:
    return re.sub(r"[_\s]+", " ", path.stem).strip()


def is_folder_piece(page: Path, source: Path) -> bool:
    return page.name == "index.html" and page.parent != source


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
            work["file"] = f"{work['file'].rstrip('/')}/index.html"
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

    def inside_piece(path: Path) -> bool:
        around = folders.intersection(path.parents)
        return bool(around) and path != min(around, key=lambda f: len(f.parts)) / "index.html"

    found = sorted(
        (
            p
            for p in source.rglob("*")
            if p.is_file()
            and p.suffix.lower() in STILLS | MOTION | LIVE
            and not any(part.startswith(".") for part in p.relative_to(source).parts)
            and not inside_piece(p)
        ),
        key=lambda p: str(p.relative_to(source)).lower(),
    )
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


def fill_screen(svg: str) -> str:
    """Make an SVG scale to the screen, instead of the size in pixels it may ask for."""
    found = re.search(r"""<svg\b(?:[^>"']|"[^"]*"|'[^']*')*>""", svg)
    if not found:
        return svg
    tag = found[0]
    size = {}
    for side in ("width", "height"):
        pattern = rf"""\s{side}\s*=\s*(?:"([^"]*)"|'([^']*)')"""
        if m := re.search(pattern, tag):
            if n := re.fullmatch(r"\s*([\d.]+)(?:px)?\s*", m[1] or m[2] or ""):
                size[side] = n[1]
            tag = re.sub(pattern, "", tag, count=1)
    extra = ' width="100%" height="100%"'
    if not re.search(r"\sviewBox\s*=", tag):
        if len(size) < 2:
            return svg  # nothing says how big the drawing is
        extra += f' viewBox="0 0 {size["width"]} {size["height"]}"'
    return svg[: found.start()] + "<svg" + extra + tag[4:] + svg[found.end() :]


def convert_live(
    src: Path, source: Path, out_dir: Path, images: Path, slug: str, work: dict, chrome: Browser
) -> tuple[Path, Path]:
    """Return what the device runs and a picture of the piece."""
    folder = out_dir / "pieces" / slug
    if is_folder_piece(src, source):
        shutil.copytree(src.parent, folder, ignore=shutil.ignore_patterns(".*", "node_modules"))
        page = folder / "index.html"
    else:
        folder.mkdir(parents=True)
        page = folder / f"index{src.suffix.lower()}"
        if page.suffix == ".svg":
            svg = src.read_text(encoding="utf-8", errors="surrogateescape")
            page.write_text(fill_screen(svg), encoding="utf-8", errors="surrogateescape")
        else:
            shutil.copyfile(src, page)
    if page.suffix != ".svg":
        with page.open("a", encoding="utf-8") as f:
            f.write(CLICKER)

    # What the piece finds after the ? in its address, such as "seed=123".
    query = str(work.get("query", "")).removeprefix("?")
    background = str(work.get("background", "black"))
    poster = images / f"{slug}.jpg"
    problems, hosts = [], set()
    tab = chrome.new_page(viewport={"width": SCREEN[0], "height": SCREEN[1]})
    tab.on("pageerror", lambda e: problems.append(e.message.splitlines()[0]))
    tab.on(
        "request",
        lambda q: (
            hosts.add(urlsplit(q.url).netloc)
            if q.url.startswith("http") and not q.url.startswith(SITE)
            else None
        ),
    )
    rgb = tab.evaluate(
        """color => {
            if (!CSS.supports("color", color)) return null;
            const x = document.createElement("canvas").getContext("2d");
            x.fillStyle = color; x.fillRect(0, 0, 1, 1);
            return [...x.getImageData(0, 0, 1, 1).data];
        }""",
        background,
    )
    if rgb is None:
        sys.exit(f"{src}: {background} is not a color")
    tab.context.new_cdp_session(tab).send(
        "Emulation.setDefaultBackgroundColorOverride",
        {"color": dict(zip("rgba", [*rgb[:3], rgb[3] / 255], strict=True))},
    )

    # Pages come from a made-up site, not from files, so that a piece can't read the rest of this
    # computer.
    def serve(route) -> None:
        path = (folder / unquote(urlsplit(route.request.url).path).lstrip("/")).resolve()
        if path.is_file() and path.is_relative_to(folder.resolve()):
            route.fulfill(path=path)
        else:
            missing.add(path.name)
            route.fulfill(status=404)

    missing = set()
    tab.route(f"{SITE}/**", serve)

    def show(path: Path, query: str = "") -> None:
        # A piece still waiting on the internet gets pictured as it is.
        tab.goto(f"{SITE}/{quote(path.name)}" + (f"?{query}" if query else ""), wait_until="commit")
        tab.wait_for_timeout(1000 * work.get("wait", 3))

    show(page, query)
    width, height = work.get("size") or (0, 0)
    if not width and page.suffix != ".svg":
        width, height = tab.evaluate(
            """() => ["Width", "Height"].map(side => Math.max(
                document.documentElement["scroll" + side], document.body?.["scroll" + side] ?? 0))"""
        )
        # A little over is only a margin, and something very long is meant to scroll.
        over = max(width / SCREEN[0], height / SCREEN[1])
        if not 1.05 < over < 4:
            width = 0
    if width and (width, height) != SCREEN:
        scale = min(SCREEN[0] / width, SCREEN[1] / height)
        frame = folder / "art-console-frame.html"
        address = quote(page.name) + (f"?{query}" if query else "")
        frame.write_text(
            FRAME.format(page=html.escape(address), width=width, height=height, scale=scale)
        )
        page, query = frame, ""
        show(page)
        print(f"         {width}x{height}, shown at {scale:.0%}")
    tab.screenshot(path=poster, type="jpeg", quality=92)
    tab.close()
    if hosts:
        print(f"         needs the internet: {', '.join(sorted(hosts))}")
    if missing - {"favicon.ico"}:
        print(f"         missing files: {', '.join(sorted(missing - {'favicon.ico'}))}")
    for problem in dict.fromkeys(problems):
        print(f"         error in the page: {problem}")

    run_it = out_dir / f"{slug}.sh"
    run_it.write_text(
        LAUNCHER.format(
            page=shlex.quote(page.relative_to(out_dir).as_posix()),
            background=shlex.quote(background),
            query=shlex.quote(query),
        )
    )
    shutil.copyfile(BUTTONS, f"{run_it}.keys")
    return run_it, poster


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

    live_output = args.output.with_name(args.output.name + "-live")
    for folder in (args.output, live_output):
        marker = folder / ".art-console"
        if folder.exists():
            if any(folder.iterdir()) and not marker.exists():
                sys.exit(f"{folder} was not made by this script, so it won't be replaced")
            shutil.rmtree(folder)
        (folder / "images").mkdir(parents=True)
        marker.touch()

    with sync_playwright() as playwright:
        chrome = None
        if any(p.suffix.lower() in LIVE for p in art):
            try:
                chrome = playwright.chromium.launch(channel="chrome")
            except BrowserError as e:
                sys.exit(f"SVG and HTML pieces need Google Chrome:\n{e.message}")
        lists = {args.output: ET.Element("gameList"), live_output: ET.Element("gameList")}
        for number, src in enumerate(art, start=1):
            name = src.relative_to(args.source).as_posix()
            titled = src.parent if is_folder_piece(src, args.source) else src
            work = {"title": title_from(titled), **defaults, **works.get(name, {})}
            slug = f"{number:03d}-{slugify(work['title'])}"
            print(f"{number:3d}/{len(art)}  {work['title']}")
            root, preview = args.output, None
            if src.suffix.lower() in LIVE:
                root = live_output
                media, poster = convert_live(
                    src, args.source, root, root / "images", slug, work, chrome
                )
            elif src.suffix.lower() in MOTION:
                media, poster, preview = convert_motion(
                    src, root, root / "images", slug, args.min_seconds
                )
            else:
                media, poster = convert_still(src, root, slug), None
            add_entry(lists[root], number, work, media, poster, preview, root)

    size = 0
    for root, gamelist in lists.items():
        ET.indent(gamelist, space="\t")
        ET.ElementTree(gamelist).write(
            root / "gamelist.xml", encoding="utf-8", xml_declaration=True
        )
        size += sum(p.stat().st_size for p in root.rglob("*") if p.is_file())
    live = len(lists[live_output])
    print(f"{len(art)} works{f' ({live} live)' if live else ''}, {size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
