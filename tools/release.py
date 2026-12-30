#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["cryptography>=44"]
# ///
"""Make the updates that owners install from the owner page. To release one, publish a release on GitHub
with a version tag, like v2.1.0. Owners see the first line of its description.

.github/workflows/release.yml then runs get-os, build, sign and publish. An update is a whole system:
the file that os.json names, with the owner page, fonts and games of the tagged code put in. Only
"os" is for your computer. Use it after art-console-os or name that xcopy's art changed:

    ART_RELEASE=1 ../art-console-os/docker/build.sh
    uv run tools/release.py os        # upload the system to a draft release, and write os.json

Consoles only install updates signed with the key that matches page/update.pub. Only GitHub has it.
"""

import argparse
import gzip
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "page"))
from update import DEVICE, FROM, LONGEST_HEADER, MAGIC, SIGNATURE, START, read_header  # noqa: E402

PUBLIC = ROOT / "page/update.pub"
OS = ROOT / "os.json"  # which system updates are made from
WORKS = ROOT / "games/name-that-xcopy/works.json"
SYSTEM = ROOT.parent / "art-console-os/out"
OUT = ROOT / "build/updates"
PIECE = 1 << 20
# What the game says about a work. The rest decides its picture, which is in the system file.
WORDS = ("title", "year", "note", "level", "others", "url")


def run(*command: object, **options) -> str:
    done = subprocess.run([str(c) for c in command], cwd=ROOT, check=True, stdout=subprocess.PIPE, text=True, **options)
    return done.stdout.strip()


def git(*args: str) -> str:
    return run("git", *args)


def sudo(*command: object) -> str:
    return run(*([] if os.geteuid() == 0 else ["sudo"]), *command)


def sha256(file: Path) -> str:
    with file.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def parse(tag: str) -> tuple[str, bool]:
    """The version in a tag, and whether it's a pre-release."""
    match = re.fullmatch(r"v(\d+\.\d+\.\d+)(-[0-9A-Za-z.-]+)?", tag)
    if not match:
        sys.exit(f"{tag} is not a version tag. Use v2.1.0, or v2.1.0-rc.1 for a pre-release.")
    return tag[1:], bool(match[2])


def pictures() -> str:
    """Changes when name that xcopy needs other pictures than the system file has."""
    works = json.loads(WORKS.read_text(encoding="utf-8"))
    kept = sorted(json.dumps({k: v for k, v in work.items() if k not in WORDS}, sort_keys=True) for work in works)
    return hashlib.sha256("\n".join(kept).encode()).hexdigest()


# ---------------------------------------------------------------- on your computer


def copy(source, out, count: int) -> None:
    while count:
        data = source.read(min(PIECE, count)) or sys.exit("The card image is too short.")
        if out:
            out.write(data)
        count -= len(data)


def send_os() -> None:
    build = "ART_RELEASE=1 ../art-console-os/docker/build.sh"
    image = SYSTEM / "art-console-sdcard-release.img.gz"
    try:
        about = json.loads(image.with_suffix("").with_suffix(".json").read_text())
    except FileNotFoundError:
        sys.exit(f"Build the system first: {build}")
    if not about["release"] or sha256(image) != about["sha256"]:
        sys.exit(f"{image.name} is not the build it should be. Run {build}")
    if about["os"].endswith("+"):
        sys.exit(f"art-console-os had changes that are not committed. Commit them, then run {build}")
    OUT.mkdir(parents=True, exist_ok=True)
    file = OUT / f"art-console-os-{about['build']}.img.gz"
    with gzip.open(image) as card, gzip.GzipFile(file, "wb", 6, mtime=0) as out:
        table = card.read(512)
        entry = table[446 + 16 : 446 + 32]  # partition 2, the first copy of the system
        start, size = (int.from_bytes(entry[at : at + 4], "little") * 512 for at in (8, 12))
        if table[510:] != b"\x55\xaa" or not start or not size:
            sys.exit(f"{image.name} is not a card image.")
        copy(card, None, start - 512)
        copy(card, out, size)
    tag = f"os-{about['build']}"
    print(f"Uploading {file.name} ({file.stat().st_size / 1e6:.0f} MB)", flush=True)
    notes = f"The system that updates are made from: art-console-os at {about['os']}. Leave this as a draft."
    # A draft's tag isn't created, so this adds none to the repository.
    run("gh", "release", "create", tag, file, "--draft", "--prerelease", "--target", "main", "--title", tag, "--notes", notes)
    record = {"tag": tag, "file": file.name, "sha256": sha256(file), "size": size, "os": about["os"], "pictures": pictures()}
    OS.write_text(json.dumps(record, indent=1) + "\n")
    print(f"Wrote {OS.name}. Commit it, and the next release uses this system.")


# ---------------------------------------------------------------- on GitHub


def get_os() -> None:
    about = json.loads(OS.read_text())
    run("gh", "release", "download", about["tag"], "--pattern", about["file"], "--dir", OUT, "--clobber")
    if sha256(OUT / about["file"]) != about["sha256"]:
        sys.exit(f"{about['file']} is not the file in {OS.name}.")


@contextmanager
def mounted(image: Path):
    folder = Path(tempfile.mkdtemp())
    sudo("mount", "-t", "ext4", "-o", "loop,noatime", image, folder)
    try:
        yield folder
    finally:
        sudo("umount", folder)
        folder.rmdir()


def fill(system: Path, content: Path, built: str) -> None:
    """Put this repository's part into the system, in place of what it was built with."""
    share, game = system / "usr/share/art-console", "games/name-that-xcopy"
    works = {work["id"]: work for work in json.loads((share / game / "works.json").read_text(encoding="utf-8"))}
    merged = []
    for work in json.loads(WORKS.read_text(encoding="utf-8")):
        old = {k: v for k, v in works[work["id"]].items() if k not in WORDS}
        merged.append(old | {k: v for k, v in work.items() if k not in ("url", "file")})
    (content / game / "fonts").mkdir(parents=True)
    (content / game / "works.json").write_text(json.dumps(merged, ensure_ascii=False), encoding="utf-8")
    for font in (share / game / "fonts").iterdir():
        shutil.copy(ROOT / "fonts" / font.name, content / game / "fonts")
    how = ["-rtc", "--chown=root:root", "--chmod=D755,F644"]
    for folder in ("page", "fonts", "games"):
        # The game's pictures stay
        sudo("rsync", *how, "--delete", f"--exclude=/{Path(game).name}/", f"{content}/{folder}/", share / folder)
    sudo("rsync", *how, f"{content}/{game}/", share / game)
    sudo("sed", "-i", f"s/^BUILD_ID=.*/BUILD_ID={built}/", system / "usr/lib/os-release")
    release = (system / "usr/lib/os-release").read_text()
    if f"BUILD_ID={built}\n" not in release or "VARIANT_ID=release\n" not in release:
        sys.exit("The system is not a release build.")


def for_owners(notes: str) -> str:
    """The first line of a release's description, without Markdown."""
    line = next((line for line in notes.splitlines() if line.strip()), "")
    line = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", line)
    return re.sub(r"[*`]|^[\s#>-]+", "", line).strip()[:300]


def build(tag: str) -> None:
    version, prerelease = parse(tag)
    notes = for_owners(os.environ.get("NOTES", ""))
    commit = git("rev-parse", f"{tag}^{{commit}}")
    if git("rev-parse", "HEAD") != commit or git("status", "--porcelain"):
        sys.exit(f"This is not a clean checkout of {tag}.")
    if not prerelease and git("merge-base", commit, "origin/main") != commit:
        sys.exit(f"{tag} is not on main. Merge it first, then tag it again.")
    if not re.fullmatch(r"https://[a-z0-9.-]+/([\w.-]+/)*", FROM):
        sys.exit("FROM in page/update.py has no address, so consoles could not find updates.")
    about = json.loads(OS.read_text())
    if about["pictures"] != pictures():
        sys.exit(f"name that xcopy's works changed, so {OS.name} needs a new system. Run release.py os.")
    built = time.strftime("%Y%m%d-%H%M%S", time.gmtime())
    image = OUT / "system.img"
    with gzip.open(OUT / about["file"]) as packed, image.open("wb") as out:
        shutil.copyfileobj(packed, out, PIECE)
    if image.stat().st_size != about["size"]:
        sys.exit("The system is not the size it should be.")
    with tempfile.TemporaryDirectory() as temporary:
        content = Path(temporary) / "content"
        subprocess.run([ROOT / "tools/content.sh", content], env={**os.environ, "VERSION": version}, check=True)
        if (content / "page/version").read_text().split("\n")[0] != version:
            sys.exit(f"The owner page does not say it is {version}.")
        with mounted(image) as system:
            fill(system, content, built)
    run("e2fsck", "-fn", image, stderr=subprocess.STDOUT)
    header = {
        "device": DEVICE,
        "version": version,
        "build": built,
        "notes": notes,
        "image_size": image.stat().st_size,
        "image_sha256": sha256(image),
    }
    data = json.dumps(header).encode()
    if len(data) > LONGEST_HEADER:
        sys.exit("The notes are too long.")
    file = OUT / f"art-console-{version}.unsigned"
    with file.open("wb") as out:
        out.write(MAGIC + bytes(SIGNATURE) + len(data).to_bytes(4, "big") + data)
        with image.open("rb") as f, gzip.GzipFile("", "wb", 6, out, mtime=0) as packed:
            shutil.copyfileobj(f, packed, PIECE)
    image.unlink()
    print(f"Built {version} ({file.stat().st_size / 1e6:.0f} MB) on art-console-os {about['os']}")


def load_key() -> Ed25519PrivateKey:
    pem, phrase = os.environ.get("UPDATE_KEY", ""), os.environ.get("UPDATE_KEY_PASSPHRASE", "")
    if not pem or not phrase:
        sys.exit("UPDATE_KEY and UPDATE_KEY_PASSPHRASE are not set in the release environment.")
    try:
        key = serialization.load_pem_private_key(pem.encode(), phrase.encode())
    except (ValueError, TypeError):
        sys.exit("The passphrase is incorrect, or the key is damaged.")
    raw = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    if raw.hex() not in PUBLIC.read_text().split():
        sys.exit(f"The key does not match {PUBLIC.relative_to(ROOT)}. Consoles would reject this update.")
    return key


def sign(tag: str) -> None:
    """Put the signature in the update that "build" made."""
    file = OUT / f"art-console-{parse(tag)[0]}.unsigned"
    with file.open("rb+") as f:
        start = f.read(START + LONGEST_HEADER)
        header = start[START : START + int.from_bytes(start[START - 4 : START], "big")]
        signature = load_key().sign(MAGIC + header)
        f.seek(len(MAGIC))
        f.write(signature)
        f.seek(0)
        read_header(f.read(START + LONGEST_HEADER), PUBLIC.read_text())  # as a console will
    file.rename(file.with_suffix(".update"))
    print(f"Signed {file.stem}")


def publish(tag: str) -> None:
    version, prerelease = parse(tag)
    file = OUT / f"art-console-{version}.update"
    with file.open("rb") as f:
        header, _ = read_header(f.read(START + LONGEST_HEADER), PUBLIC.read_text())
    if prerelease:  # in case that wasn't selected, because owners are offered the latest release that isn't one
        run("gh", "release", "edit", tag, "--prerelease")
    run("gh", "release", "upload", tag, file, "--clobber")
    listed = {k: header[k] for k in ("version", "build", "notes")} | {"file": file.name, "size": file.stat().st_size}
    latest = OUT / ("test.json" if prerelease else "latest.json")
    latest.write_text(json.dumps(listed, indent=1) + "\n")
    # The list goes last, so it never names a file that isn't there yet
    store(file, "application/octet-stream", "public, max-age=31536000, immutable")
    store(latest, "application/json", "no-cache")
    print(f"{version} is now offered to {'consoles with a pre-release' if prerelease else 'owners'}.")


def store(file: Path, kind: str, cache: str) -> None:
    """Upload a file to where FROM is. The keys are in the environment, as AWS's tool expects them."""
    where = os.environ["UPDATES_ENDPOINT"], f"s3://{os.environ['UPDATES_BUCKET']}/{file.name}"
    run("aws", "s3", "cp", "--only-show-errors", "--endpoint-url", where[0], "--content-type", kind, "--cache-control", cache, file, where[1])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="do", required=True)
    commands.add_parser("os", help="upload the system that updates are made from")
    commands.add_parser("get-os", help="run by the release workflow")
    for name in ("build", "sign", "publish"):
        commands.add_parser(name, help="run by the release workflow").add_argument("tag")
    args = parser.parse_args()
    if args.do in ("os", "get-os"):
        return {"os": send_os, "get-os": get_os}[args.do]()
    {"build": build, "sign": sign, "publish": publish}[args.do](args.tag)


if __name__ == "__main__":
    main()
