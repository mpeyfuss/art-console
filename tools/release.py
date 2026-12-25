#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["cryptography>=44", "pillow>=11"]
# ///
"""Release updates that owners install from the owner page. To make one, push a version tag:

    git tag -a v1.2.0 -m "What changed, for owners"
    git push origin v1.2.0

.github/workflows/release.yml then runs the first two of these. Only "new-key" is for your computer.

    uv run tools/release.py build v1.2.0      # sign an update, with the key in UPDATE_KEY
    uv run tools/release.py publish v1.2.0    # create the GitHub release, and offer it to owners
    uv run tools/release.py new-key           # create the signing key

An update has everything device/deploy.sh sends except art and the not xcopy images. Web pages aren't
allowed to download files from GitHub releases, so the owner page gets its copy from the "updates"
branch. Consoles only install updates signed with the key that matches device/page/update.pub.
"""

import argparse
import getpass
import gzip
import hashlib
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import tarfile
from pathlib import Path

import build_page
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parent.parent
PUBLIC = ROOT / "device/page/update.pub"
PRIVATE = Path(os.environ.get("ART_CONSOLE_KEY", Path.home() / ".config/art-console/update-key.pem"))
OUT = ROOT / "build/updates"
BRANCH = "updates"
# Which not xcopy images consoles have. tools/build_not_xcopy.py writes it.
IMAGES = ROOT / "games/not-xcopy/images.sha256"
# Every console was set up with this version of the video converter. It's 33 MB, so updates leave it out
# until it changes.
CONVERTER = "0.13.0"


def page_server():
    """device/page/server.py, which has the format and the address, so they're only written once."""
    spec = importlib.util.spec_from_file_location("page_server", ROOT / "device/page/server.py")
    module = importlib.util.module_from_spec(spec)
    sys.dont_write_bytecode = True
    spec.loader.exec_module(module)
    return module


def git(*args: str, **options) -> str:
    return subprocess.run(
        ["git", "-C", ROOT, *args], check=True, stdout=subprocess.PIPE, text=True, **options
    ).stdout.strip()


def new_key() -> None:
    if PRIVATE.exists():
        sys.exit(f"{PRIVATE} already exists. Consoles trust that key, so it was not replaced.")
    if PUBLIC.exists():
        sys.exit(
            f"{PUBLIC.relative_to(ROOT)} already exists, but its private key is not on this computer. Restore it to {PRIVATE}."
        )
    print("Choose a passphrase for the signing key. You will need it for every release.")
    phrase = getpass.getpass("Passphrase: ")
    if len(phrase) < 8:
        sys.exit("Use at least 8 characters. No key was created.")
    if getpass.getpass("Repeat it: ") != phrase:
        sys.exit("The passphrases do not match. No key was created.")
    key = Ed25519PrivateKey.generate()
    PRIVATE.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with os.fdopen(os.open(PRIVATE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
        f.write(
            key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.BestAvailableEncryption(phrase.encode()),
            )
        )
    raw = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    PUBLIC.write_text(raw.hex() + "\n")
    print(f"\nPrivate key: {PRIVATE}")
    print(f"Public key:  {PUBLIC.relative_to(ROOT)}")
    print("\nBack up both the private key and its passphrase. Without them you cannot publish updates to existing")
    print("consoles. Never commit the private key: anyone who has it can sign software your consoles accept.")
    print("\nNext: commit the public key, then store the private key on GitHub. See the README.")


def load_key(pem: bytes, phrase: str) -> Ed25519PrivateKey:
    try:
        key = serialization.load_pem_private_key(pem, phrase.encode())
    except (ValueError, TypeError):
        sys.exit("The passphrase is incorrect, or the key is damaged.")
    raw = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    if not PUBLIC.exists() or raw.hex() != PUBLIC.read_text().strip():
        sys.exit(f"The key does not match {PUBLIC.relative_to(ROOT)}. Consoles would reject this update.")
    return key


def parse(tag: str) -> tuple[str, bool]:
    """The version in a tag, and whether it's a pre-release."""
    match = re.fullmatch(r"v(\d+\.\d+\.\d+)(-[0-9A-Za-z.-]+)?", tag)
    if not match:
        sys.exit(f"{tag} is not a version tag. Use v1.2.0, or v1.2.0-rc.1 for a pre-release.")
    return tag[1:], bool(match[2])


def order(version: str) -> list[int]:
    return [int(part) for part in version.split("-")[0].split(".")]


def collect(version: str, built: int) -> tuple[dict[str, Path | bytes], dict]:
    """Every file, by where it goes, and what the installer has to know. Matches device/deploy.sh."""
    files: dict[str, Path | bytes] = {}

    def folder(source: str, target: str, skip: tuple[str, ...] = ()) -> None:
        for name in git("ls-files", "-z", source).split("\0"):  # only what's committed
            inside = name.removeprefix(source + "/")
            if name and inside not in skip:
                files[f"{target}/{inside}"] = ROOT / name

    configs, app, meet = (
        "userdata/system/configs/emulationstation",
        "userdata/system/art-console",
        "userdata/roms/art-meet",
    )
    folder("theme", "userdata/themes/art-console")
    folder("device/sleep", f"{configs}/scripts")
    folder("games/meet/meet", f"{meet}/meet")
    for font in ("HostGrotesk-SemiBold", "HostGrotesk-Regular", "GeistMono-Regular"):
        files[f"{meet}/meet/fonts/{font}.ttf"] = ROOT / f"theme/fonts/{font}.ttf"
    for game in sorted((ROOT / "games/meet").glob("*.pygame")):
        files[f"{meet}/{game.name}"] = game
    files[f"{configs}/es_systems_artconsole.cfg"] = ROOT / "systems/es_systems_artconsole.cfg"
    files["userdata/system/services/art_console"] = ROOT / "device/page/art_console"
    files["boot/boot-custom.sh"] = ROOT / "device/usb/boot-custom.sh"
    files["userdata/roms/art-games/not xcopy.pygame"] = ROOT / "games/not-xcopy/not xcopy.pygame"

    build_page.main()
    needs = {}
    for path in sorted(build_page.OUT.rglob("*")):
        name = path.relative_to(build_page.OUT).as_posix()
        if not path.is_file() or name == "version" or path.name == ".DS_Store":
            continue
        if path.parent.name == "ffmpeg" and path.suffix in (".js", ".wasm") and build_page.VERSION == CONVERTER:
            needs[f"{app}/{name}"] = hashlib.sha256(path.read_bytes()).hexdigest()
        else:
            files[f"{app}/{name}"] = path
    files[f"{app}/version"] = f"{version}\n{built}\n".encode()

    return files, {
        "format": 1,
        "version": version,
        "built": built,
        "needs": needs,
        # The game stays as it is on a console with another set of images.
        "only_with": {
            "userdata/roms/art-games/not xcopy.pygame": {
                "userdata/roms/art-games/not-xcopy/works.json": IMAGES.read_text().strip()
            }
        },
        # Folders that are all ours, and what to leave in them.
        "mirrors": {
            "userdata/themes/art-console": [],
            app: ["www/ffmpeg", "incoming"] if needs else ["incoming"],
            f"{meet}/meet": ["you.png"],
        },
    }


def pack(files: dict[str, Path | bytes], manifest: dict) -> bytes:
    inside: dict[str, tuple[bytes, int]] = {}
    manifest = {**manifest, "files": {}}
    for name, source in files.items():
        data = source if isinstance(source, bytes) else source.read_bytes()
        mode = 0o755 if isinstance(source, Path) and source.stat().st_mode & 0o100 else 0o644
        manifest["files"][name] = hashlib.sha256(data).hexdigest()
        inside[f"files/{name}"] = (data, mode)
    inside["install.py"] = ((ROOT / "device/update/install.py").read_bytes(), 0o644)
    for script in ("settings.py", "list_game.py"):
        inside[f"run/{script}"] = ((ROOT / "device" / script).read_bytes(), 0o644)
    inside["manifest.json"] = (json.dumps(manifest, indent=1).encode(), 0o644)
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w") as tar:
        for name, (data, mode) in sorted(inside.items()):
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(data), mode
            tar.addfile(info, io.BytesIO(data))
    return gzip.compress(out.getvalue(), 9, mtime=0)


def sign(key: Ed25519PrivateKey, packed: bytes, magic: bytes) -> bytes:
    return magic + key.sign(magic + packed) + packed


def published() -> tuple[str, dict]:
    """The last commit on the updates branch, and what it offers."""
    if not git("ls-remote", "origin", f"refs/heads/{BRANCH}"):
        return "", {}
    git("fetch", "-q", "origin", f"refs/heads/{BRANCH}")
    commit = git("rev-parse", "FETCH_HEAD")
    return commit, json.loads(git("show", f"{commit}:latest.json"))


def push(parent: str, latest: dict, update: bytes) -> None:
    """Add a commit to the updates branch, without touching the working folder."""

    def blob(data: bytes) -> str:
        done = subprocess.run(
            ["git", "-C", ROOT, "hash-object", "-w", "--stdin"], input=data, stdout=subprocess.PIPE, check=True
        )
        return done.stdout.decode().strip()

    entries = {"latest.json": json.dumps(latest, indent=1).encode() + b"\n", latest["file"]: update}
    tree = git("mktree", input="".join(f"100644 blob {blob(data)}\t{file}\n" for file, data in entries.items()))
    commit = git("commit-tree", tree, *(["-p", parent] if parent else []), "-m", f"Update {latest['version']}")
    git("push", "-q", "origin", f"{commit}:refs/heads/{BRANCH}")


def build(tag: str) -> None:
    """Make the signed update, and what the owner page has to know about it."""
    version, prerelease = parse(tag)
    pem, phrase = os.environ.get("UPDATE_KEY", ""), os.environ.get("UPDATE_KEY_PASSPHRASE", "")
    if not pem or not phrase:
        sys.exit("UPDATE_KEY and UPDATE_KEY_PASSPHRASE are not set in the release environment. See the README.")
    # The checkout doesn't always have the tag's own message.
    git(
        "fetch",
        "-q",
        "--force",
        "origin",
        f"refs/tags/{tag}:refs/tags/{tag}",
        "+refs/heads/main:refs/remotes/origin/main",
    )
    commit = git("rev-parse", f"{tag}^{{commit}}")
    if git("rev-parse", "HEAD") != commit or git("status", "--porcelain"):
        sys.exit(f"This is not a clean checkout of {tag}.")
    if git("merge-base", commit, "origin/main") != commit:
        sys.exit(f"{tag} is not on main. Merge it first, then tag it again.")
    built = int(git("log", "-1", "--format=%ct"))
    _, before = published()
    if before and not prerelease and before["version"] != version:
        newer = order(version) > order(before["version"]) and built >= before["built"]
        if not newer:
            sys.exit(f"{before['version']} is already published, and {version} is not newer.")
    server = page_server()
    key = load_key(pem.encode(), phrase)
    files, manifest = collect(version, built)
    update = sign(key, pack(files, manifest), server.MAGIC)
    if len(update) > server.BIGGEST_UPDATE:
        sys.exit(f"The update is {len(update) / 1e6:.0f} MB. Consoles accept {server.BIGGEST_UPDATE / 1e6:.0f} MB.")
    images = IMAGES.read_text().strip()
    if before and before["images"] != images:
        print("The not xcopy images changed. Updates do not include them, so consoles keep the current game.")
    # The first line of the tag's message is for owners. A tag without one only has the commit's.
    annotated = git("cat-file", "-t", f"refs/tags/{tag}") == "tag"
    notes = git("for-each-ref", "--format=%(contents:subject)", f"refs/tags/{tag}")[:300] if annotated else ""
    name = f"art-console-{version}.update"
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / name).write_bytes(update)
    latest = {"version": version, "built": built, "file": name, "size": len(update), "notes": notes, "images": images}
    (OUT / "latest.json").write_text(json.dumps(latest, indent=1) + "\n")
    print(f"Built {name} ({len(update) / 1e6:.1f} MB)")


def publish(tag: str) -> None:
    """Create the GitHub release and, unless it's a pre-release, offer it to owners."""
    version, prerelease = parse(tag)
    latest = json.loads((OUT / "latest.json").read_text())
    if latest["version"] != version:
        sys.exit(f"The last build was {latest['version']}.")
    file = OUT / latest["file"]
    # It exists already if it was made on GitHub's own page, or if this is running again.
    if subprocess.run(["gh", "release", "view", tag], cwd=ROOT, capture_output=True, check=False).returncode:
        command = ["create", tag, file, "--verify-tag", "--title", version, "--notes-from-tag"]
        command += ["--prerelease"] if prerelease else []
    else:
        command = ["upload", tag, file, "--clobber"]
    subprocess.run(["gh", "release", *command], cwd=ROOT, check=True)
    if prerelease:
        return print(f"{version} is a pre-release, so owners are not offered it.")
    parent, before = published()
    if before.get("version") == version:
        return print(f"{version} was already offered to owners.")
    push(parent, latest, file.read_bytes())
    print(f"Owners are now offered {version}. Before, it was {before.get('version', 'nothing')}.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="do", required=True)
    for name in ("build", "publish"):
        commands.add_parser(name, help="run by the release workflow").add_argument("tag")
    commands.add_parser("new-key", help="create the signing key")
    args = parser.parse_args()
    if args.do == "new-key":
        return new_key()
    {"build": build, "publish": publish}[args.do](args.tag)


if __name__ == "__main__":
    main()
