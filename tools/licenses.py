#!/usr/bin/env python3
"""Collect the licenses of what the owner page and the games include, and the source of ffmpeg.wasm.

    python3 tools/licenses.py            page/licenses/, and build/source-ffmpeg-wasm-VERSION.tar.gz
    python3 tools/licenses.py publish    uploads that file to a release on GitHub, where consoles link to

Run it after changing ffmpeg.wasm's version in build_page.py, and commit page/licenses/. The system's
licenses are in art-console-os.
"""

import json
import re
import shutil
import subprocess
import sys
import tarfile
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "page" / "licenses"
WORK = ROOT / "build" / "source"
VERSION = "0.13.0"
# The commit that npm's record of the build names (its "provenance")
COMMIT = "3146581ad86e22caa3e2d689a90fc8886edc5125"
REPO = "mpeyfuss/art-console"
NAME = f"source-ffmpeg-wasm-{VERSION}"
# What ffmpeg-core.wasm is built from: license, and the files that hold it
PARTS = {
    "ffmpeg.wasm": ("MIT, GPL-2.0+ (core)", ["LICENSE", "packages/core/LICENSE"]),
    "FFmpeg": ("GPL-2.0+", ["LICENSE.md", "COPYING.GPLv2", "COPYING.LGPLv2.1"]),
    "x264": ("GPL-2.0+", ["COPYING"]),
    "libvpx": ("BSD-3-Clause", ["LICENSE", "PATENTS"]),
    "lame": ("LGPL-2.0+", ["COPYING", "LICENSE"]),
    "ogg": ("BSD-3-Clause", ["COPYING"]),
    "theora": ("BSD-3-Clause", ["COPYING", "LICENSE"]),
    "opus": ("BSD-3-Clause", ["COPYING"]),
    "vorbis": ("BSD-3-Clause", ["COPYING"]),
    "zlib": ("Zlib", ["LICENSE"]),
    "libwebp": ("BSD-3-Clause", ["COPYING", "PATENTS"]),
    "freetype": ("FTL or GPL-2.0+", ["LICENSE.TXT", "docs/FTL.TXT", "docs/GPLv2.TXT"]),
    "fribidi": ("LGPL-2.1+", ["COPYING"]),
    "harfbuzz": ("MIT", ["COPYING"]),
    "libass": ("ISC", ["COPYING"]),
    "zimg": ("WTFPL", ["COPYING"]),
    "dav1d": ("BSD-2-Clause", ["COPYING"]),
}
UNUSED = {"x265"}  # only in the version with threads
OURS = [
    ("Art Console", "", "MIT", ["LICENSE"]),
    ("Host Grotesk", "", "OFL-1.1", ["fonts/OFL-HostGrotesk.txt"]),
    ("Geist Mono", "", "OFL-1.1", ["fonts/OFL-Geist.txt"]),
]


def git(*words: object) -> None:
    subprocess.run(["git", "-c", "advice.detachedHead=false", *map(str, words)], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


def fetch(name: str, url: str, commit: str) -> None:
    to = WORK / NAME / name
    if url.endswith(".tar.gz"):
        to.mkdir(parents=True)
        with urllib.request.urlopen(url, timeout=120) as answer, tarfile.open(fileobj=answer, mode="r|gz") as tar:
            tar.extractall(to, filter="data")
        for file in next(to.iterdir()).iterdir():
            file.rename(to / file.name)
        return
    git("init", "-q", to)
    git("-C", to, "fetch", "-q", "--depth=1", url, commit)
    git("-C", to, "checkout", "-q", "FETCH_HEAD")
    if (to / ".gitmodules").exists():
        git("-C", to, "remote", "add", "origin", url)
        git("-C", to, "submodule", "update", "-q", "--init", "--recursive", "--depth=1")


def versions(recipe: str) -> dict[str, tuple[str, str, str]]:
    """What the build's Dockerfile pins: the version its comment names, the address and the commit."""
    found = {}
    for stage in re.split(r"^FROM ", recipe, flags=re.MULTILINE):
        for url, commit in re.findall(r"(https://\S+?\.git)#([0-9a-f]{40})", stage):
            name = url.rsplit("/", 1)[1].removesuffix(".git").removesuffix("_git")
            said = re.search(r"^# (?:release-|VER-|n|v)?(\d[\d.-]*)", stage, re.MULTILINE)
            found[name] = (said[1].replace("-", ".") if said else commit[:10], url, commit)
        for url, version in re.findall(r"(https://\S+/opus-([\d.]+)\.tar\.gz)", stage):
            found["opus"] = (version, url, "")
    return found


def text(folder: Path, files: list[str]) -> str:
    line = "=" * 72
    return "\n".join(f"{line}\n{f}\n{line}\n\n{(folder / f).read_text('utf-8', 'replace').strip()}\n" for f in files if (folder / f).exists())


def main() -> None:
    if f'VERSION = "{VERSION}"' not in (ROOT / "tools/build_page.py").read_text():
        sys.exit("ffmpeg.wasm's version differs from the one in build_page.py.")
    shutil.rmtree(WORK, ignore_errors=True)
    WORK.mkdir(parents=True)
    fetch("ffmpeg.wasm", "https://github.com/ffmpegwasm/ffmpeg.wasm.git", COMMIT)
    parts = versions((WORK / NAME / "ffmpeg.wasm/Dockerfile").read_text())
    if parts.keys() - UNUSED != PARTS.keys() - {"ffmpeg.wasm"}:
        sys.exit(f"ffmpeg.wasm is now built from: {', '.join(sorted(parts))}. Update PARTS.")
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(lambda name: fetch(name, *parts[name][1:]), parts.keys() - UNUSED))
    shutil.rmtree(OUT, ignore_errors=True)
    OUT.mkdir()
    programs = []

    def add(name: str, version: str, license: str, folder: Path, files: list[str]) -> None:
        said = text(folder, files)
        if not said:
            sys.exit(f"{name} has no license text.")
        file = f"{name.replace(' ', '-')}.txt"
        (OUT / file).write_text(said, encoding="utf-8")
        programs.append({"name": name, "version": version, "license": license, "file": file})

    for name, version, license, files in OURS:
        add(name, version, license, ROOT, files)
    for name, (license, files) in PARTS.items():
        add(name, parts[name][0] if name in parts else VERSION, license, WORK / NAME / name, files)
    listed = {"source": f"https://github.com/{REPO}/releases/tag/{NAME}", "programs": programs}
    (OUT / "page.json").write_text(json.dumps(listed, indent=1) + "\n")
    file = ROOT / "build" / f"{NAME}.tar.gz"
    with tarfile.open(file, "w:gz", compresslevel=6) as tar:
        tar.add(WORK / NAME, NAME, filter=lambda i: None if Path(i.name).name == ".git" else i.replace(uid=0, gid=0, uname="", gname="", deep=False))
    shutil.rmtree(WORK)
    print(f"{len(programs)} licenses, and {file.relative_to(ROOT)} ({file.stat().st_size / 1e6:.0f} MB)")


def publish() -> None:
    file = ROOT / "build" / f"{NAME}.tar.gz"
    if not file.exists():
        sys.exit(f"{file.name} is missing. Run this without publish first.")
    notes = "The source of the video converter on the owner page: ffmpeg.wasm and everything it is built from."
    subprocess.run(["gh", "release", "create", NAME, file, "--repo", REPO, "--target", "main", "--latest=false", "--title", NAME, "--notes", notes], check=True)


if __name__ == "__main__":
    if sys.argv[1:] == ["publish"]:
        publish()
    elif sys.argv[1:]:
        sys.exit(__doc__)
    else:
        main()
