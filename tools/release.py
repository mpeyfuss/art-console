#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["cryptography>=44"]
# ///
"""Make the update file that owners install from the owner page.

    uv run tools/release.py sign "Notes"    # sign the release build, for owners
    uv run tools/release.py sign --test     # sign the development build, to test on your own console
    uv run tools/release.py new-key         # only for a project that has no key yet

Build the system first, with ART_RELEASE=1 ../art-console-os/docker/build.sh (without ART_RELEASE for
--test). The file goes in build/updates/. Attach it to the GitHub release of the same version: the
owner page looks at the latest one. Consoles only install updates signed with a key in page/update.pub.
"""

import argparse
import getpass
import gzip
import hashlib
import io
import json
import os
import re
import sys
import zlib
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "page"))
from update import DEVICE, LONGEST_HEADER, MAGIC, read_header  # noqa: E402

PUBLIC = ROOT / "page/update.pub"
PRIVATE = Path(os.environ.get("ART_CONSOLE_KEY", Path.home() / ".config/art-console/update-key.pem"))
SYSTEM = ROOT.parent / "art-console-os/out"
OUT = ROOT / "build/updates"
PIECE = 1 << 20


def public(key: Ed25519PrivateKey) -> str:
    return key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()


def new_key() -> None:
    if PRIVATE.exists():
        sys.exit(f"{PRIVATE} already exists. Consoles trust that key, so it was not replaced.")
    if PUBLIC.exists():
        sys.exit(f"{PUBLIC.relative_to(ROOT)} exists, but its private key is not on this computer. Restore it to {PRIVATE}.")
    print("Choose a passphrase for the signing key. You will need it for every release.")
    phrase = getpass.getpass("Passphrase: ")
    if len(phrase) < 8:
        sys.exit("Use at least 8 characters. No key was created.")
    if getpass.getpass("Repeat it: ") != phrase:
        sys.exit("The passphrases do not match. No key was created.")
    key = Ed25519PrivateKey.generate()
    PRIVATE.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    how = serialization.BestAvailableEncryption(phrase.encode())
    with os.fdopen(os.open(PRIVATE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
        f.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, how))
    PUBLIC.write_text(public(key) + "\n")
    print(f"\nPrivate key: {PRIVATE}")
    print(f"Public key:  {PUBLIC.relative_to(ROOT)}")
    print("\nBack up both the private key and its passphrase. Without them, consoles can only be updated by writing")
    print("their cards again. Never commit the private key: anyone who has it can make updates that consoles accept.")


def load_key() -> Ed25519PrivateKey:
    if not PRIVATE.exists():
        sys.exit(f"There is no signing key at {PRIVATE}. Copy it there from your password manager.")
    try:
        key = serialization.load_pem_private_key(PRIVATE.read_bytes(), getpass.getpass("Passphrase: ").encode())
    except (ValueError, TypeError):
        sys.exit("The passphrase is incorrect, or the key is damaged.")
    if public(key) not in PUBLIC.read_text().split():
        sys.exit(f"The key does not match {PUBLIC.relative_to(ROOT)}. Consoles would reject this update.")
    return key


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


def make(key: Ed25519PrivateKey, about: dict, notes: str, image: Path) -> bytes:
    packed, digest, size = pack(image)
    header = {
        "device": DEVICE,
        "version": about["version"],
        "build": about["build"],
        "notes": notes,
        "image_size": size,
        "image_sha256": digest,
    }
    data = json.dumps(header).encode()
    if len(data) > LONGEST_HEADER:
        sys.exit("The notes are too long.")
    update = MAGIC + key.sign(MAGIC + data) + len(data).to_bytes(4, "big") + data + packed
    read_header(update[:8192], public(key))  # as a console will
    return update


def sign(notes: str, test: bool) -> None:
    image = SYSTEM / f"art-console-sdcard{'' if test else '-release'}.img.gz"
    try:
        about = json.loads(image.with_suffix("").with_suffix(".json").read_text())
    except FileNotFoundError:
        sys.exit(f"Build the system first: {'' if test else 'ART_RELEASE=1 '}../art-console-os/docker/build.sh")
    with image.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != about["sha256"]:
            sys.exit(f"{image.name} changed after it was built. Build it again.")
    if not test and not re.fullmatch(r"\d+\.\d+\.\d+", about["version"]):
        sys.exit(f"This build is {about['version']}. Tag the version in both repositories, then build it again.")
    if about["release"] == test:
        sys.exit("This is the wrong kind of build. Build it again.")
    if PUBLIC.read_text().split() != about["keys"]:
        sys.exit(f"This build trusts other keys than {PUBLIC.relative_to(ROOT)}. Build it again.")
    update = make(load_key(), about, notes, image)
    OUT.mkdir(parents=True, exist_ok=True)
    file = OUT / f"art-console-{about['version']}{'-test' if test else ''}.update"
    file.write_bytes(update)
    print(f"{file.relative_to(ROOT)} ({len(update) / 1e6:.0f} MB), version {about['version']}, built {about['build']}")
    if test:
        print("Do not publish it: anyone with a cable can log in to a development build.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="do", required=True)
    commands.add_parser("new-key", help="create the signing key")
    signing = commands.add_parser("sign", help="make a signed update from the last build")
    signing.add_argument("notes", nargs="?", default="", help="what changed, in a sentence, for owners")
    signing.add_argument("--test", action="store_true", help="the development build, for your own console")
    args = parser.parse_args()
    if args.do == "new-key":
        return new_key()
    sign(args.notes, args.test)


if __name__ == "__main__":
    main()
