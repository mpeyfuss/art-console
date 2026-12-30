#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["cryptography>=44"]
# ///
"""Release an update that owners install from the owner page.

    git tag -a v2.0.0 -m "Version 2.0.0"               # in both repositories
    ART_RELEASE=1 ../art-console-os/docker/build.sh
    uv run tools/release.py send "What changed, in a sentence, for owners."

"send" uploads the build to a draft release on GitHub and pushes the tag. That starts
.github/workflows/release.yml, which runs "sign" and "publish" with the key only GitHub has. To test
on your own console, tag v2.0.0-rc.1, build without ART_RELEASE, and use send --test. GitHub signs
that too, but it stays a draft, because a development build lets anyone with a cable log in.

Consoles only install updates signed with the key that matches page/update.pub.
"""

import argparse
import gzip
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import zlib
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "page"))
from update import DEVICE, LONGEST_HEADER, MAGIC, SIGNATURE, START, read_header  # noqa: E402

PUBLIC = ROOT / "page/update.pub"
SYSTEM = ROOT.parent / "art-console-os/out"
OUT = ROOT / "build/updates"
PIECE = 1 << 20


def git(*args: str) -> str:
    return subprocess.run(["git", "-C", ROOT, *args], check=True, stdout=subprocess.PIPE, text=True).stdout.strip()


def gh(*args: object) -> None:
    subprocess.run(["gh", "release", *map(str, args)], cwd=ROOT, check=True)


def parse(tag: str) -> tuple[str, bool]:
    """The version in a tag, and whether it's a pre-release."""
    match = re.fullmatch(r"v(\d+\.\d+\.\d+)(-[0-9A-Za-z.-]+)?", tag)
    if not match:
        sys.exit(f"{tag} is not a version tag. Use v2.1.0, or v2.1.0-rc.1 for a pre-release.")
    return tag[1:], bool(match[2])


# ---------------------------------------------------------------- on your computer


def skip(source, count: int) -> None:
    while count:
        count -= len(source.read(min(PIECE, count))) or sys.exit("The card image is too short.")


def pack(image: Path) -> tuple[bytes, str, int]:
    """The system's partition from a card image: compressed, its hash and its size."""
    digest, squeeze, out = hashlib.sha256(), zlib.compressobj(6, wbits=31), io.BytesIO()
    with gzip.open(image) as card:
        table = card.read(512)
        entry = table[446 + 16 : 446 + 32]  # partition 2, the first copy of the system
        start, size = (int.from_bytes(entry[at : at + 4], "little") * 512 for at in (8, 12))
        if table[510:] != b"\x55\xaa" or not start or not size:
            sys.exit(f"{image.name} is not a card image.")
        skip(card, start - 512)
        left = size
        while left:
            data = card.read(min(PIECE, left)) or sys.exit("The card image is too short.")
            digest.update(data)
            out.write(squeeze.compress(data))
            left -= len(data)
    out.write(squeeze.flush())
    return out.getvalue(), digest.hexdigest(), size


def make(about: dict, notes: str, image: Path) -> bytes:
    """An update with zeros where its signature goes."""
    packed, digest, size = pack(image)
    header = {
        "device": DEVICE,
        "version": about["version"],
        "build": about["build"],
        "release": about["release"],
        "notes": notes,
        "image_size": size,
        "image_sha256": digest,
    }
    data = json.dumps(header).encode()
    if len(data) > LONGEST_HEADER:
        sys.exit("The notes are too long.")
    return MAGIC + bytes(SIGNATURE) + len(data).to_bytes(4, "big") + data + packed


def send(notes: str, test: bool) -> None:
    image = SYSTEM / f"art-console-sdcard{'' if test else '-release'}.img.gz"
    build = f"{'' if test else 'ART_RELEASE=1 '}../art-console-os/docker/build.sh"
    try:
        about = json.loads(image.with_suffix("").with_suffix(".json").read_text())
    except FileNotFoundError:
        sys.exit(f"Build the system first: {build}")
    tag = f"v{about['version']}"
    if not re.fullmatch(r"v\d+\.\d+\.\d+(-rc\.\d+)?", tag):
        sys.exit(f"The last build is {about['version']}, which is not a tagged version. Tag it, then run {build}")
    prerelease = parse(tag)[1]
    if test and not prerelease:
        sys.exit("Use a pre-release tag for a test, like v2.0.0-rc.1.")
    if git("rev-parse", "HEAD") != git("rev-parse", f"{tag}^{{commit}}") or git("status", "--porcelain"):
        sys.exit(f"This is not a clean checkout of {tag}.")
    with image.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != about["sha256"] or about["release"] == test:
            sys.exit(f"{image.name} is not the build it should be. Run {build}")
    if PUBLIC.read_text().split() != about["keys"]:
        sys.exit(f"This build trusts other keys than {PUBLIC.relative_to(ROOT)}. Run {build}")
    if git("ls-remote", "origin", f"refs/tags/{tag}"):
        sys.exit(f"{tag} is already on GitHub. Use a new version.")
    OUT.mkdir(parents=True, exist_ok=True)
    file = OUT / f"art-console-{about['version']}.unsigned"
    file.write_bytes(make(about, notes, image))
    print(f"{file.name}: {file.stat().st_size / 1e6:.0f} MB, built {about['build']}", flush=True)
    # GitHub needs a branch for a draft whose tag it doesn't have yet. The tag replaces it.
    options = ["--draft", "--target", "main", "--title", tag, "--notes", notes]
    gh("create", tag, file, *options, *(["--prerelease"] if prerelease else []))
    git("push", "origin", f"refs/tags/{tag}")
    print(f"\nGitHub is signing it: gh run watch\nThen, to get it: gh release download {tag} --pattern '*.update' --dir build/updates")


# ---------------------------------------------------------------- on GitHub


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


def check_system(file: Path, begins: int, header: dict) -> None:
    """The system in the file has to be the one the header describes."""
    digest, size = hashlib.sha256(), 0
    with file.open("rb") as f:
        f.seek(begins)
        try:
            with gzip.open(f) as system:
                while data := system.read(PIECE):
                    digest.update(data)
                    size += len(data)
        except (OSError, EOFError, zlib.error) as error:
            sys.exit(f"The system in this update is damaged: {error}")
    if size != header["image_size"] or digest.hexdigest() != header["image_sha256"]:
        sys.exit("The system in this update is damaged.")


def sign(tag: str) -> None:
    version, prerelease = parse(tag)
    commit = git("rev-parse", f"{tag}^{{commit}}")
    if git("rev-parse", "HEAD") != commit:
        sys.exit(f"This is not a checkout of {tag}.")
    if not prerelease and git("merge-base", commit, "origin/main") != commit:
        sys.exit(f"{tag} is not on main. Merge it first, then tag it again.")
    file = OUT / f"art-console-{version}.unsigned"
    with file.open("rb") as f:
        start = f.read(START + LONGEST_HEADER)
    length = int.from_bytes(start[START - 4 : START], "big")
    data = start[START : START + length]
    if not start.startswith(MAGIC) or len(data) != length:
        sys.exit("This is not an update.")
    header = json.loads(data)
    if header["version"] != version or header["device"] != DEVICE:
        sys.exit(f"This update says it is {header['version']} for {header['device']}, not {version} for {DEVICE}.")
    if not header["release"] and not prerelease:
        sys.exit("This is a development build, so it cannot be released.")
    check_system(file, START + length, header)
    signature = load_key().sign(MAGIC + data)
    with file.open("rb+") as f:
        f.seek(len(MAGIC))
        f.write(signature)
        f.seek(0)
        read_header(f.read(START + LONGEST_HEADER), PUBLIC.read_text())  # as a console will
    file.rename(file.with_suffix(".update"))
    print(f"Signed {version}, built {header['build']}, {'for owners' if header['release'] else 'for testing'}.")


def publish(tag: str) -> None:
    version, prerelease = parse(tag)
    file = OUT / f"art-console-{version}.update"
    with file.open("rb") as f:
        header, _ = read_header(f.read(START + LONGEST_HEADER), PUBLIC.read_text())
    gh("upload", tag, file, "--clobber")
    gh("delete-asset", tag, f"art-console-{version}.unsigned", "--yes")
    if not header["release"]:
        return print("This is a development build, so it stays a draft.")
    gh("edit", tag, "--draft=false", *(["--prerelease"] if prerelease else ["--latest"]))
    print("Published. " + ("Owners are not offered pre-releases." if prerelease else "Owners are now offered it."))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="do", required=True)
    sending = commands.add_parser("send", help="upload the last build, and have GitHub sign it")
    sending.add_argument("notes", nargs="?", default="", help="what changed, in a sentence, for owners")
    sending.add_argument("--test", action="store_true", help="the development build, for your own console")
    for name in ("sign", "publish"):
        commands.add_parser(name, help="run by the release workflow").add_argument("tag")
    args = parser.parse_args()
    if args.do == "send":
        return send(args.notes, args.test)
    {"sign": sign, "publish": publish}[args.do](args.tag)


if __name__ == "__main__":
    main()
