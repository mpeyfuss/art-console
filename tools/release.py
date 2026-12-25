#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["cryptography>=44", "pillow>=11"]
# ///
"""Release updates that owners install from the owner page.

    uv run tools/release.py test       # build a signed update to try on your own console
    uv run tools/release.py publish    # build it again and publish it to owners

Both run on GitHub, in .github/workflows/release.yml, from the last commit on main. The signing key is a
secret there, so no computer needs it. "uv run tools/release.py new-key" creates one, and the README says
where to store it.

An update has everything device/deploy.sh sends except art and the not xcopy images. Published ones are
on the "updates" branch, where the owner page looks for them. Consoles only install updates signed with
the key that matches device/page/update.pub.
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
WORKFLOW = "release.yml"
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


def gh(*args: str, check: bool = True, **options) -> str:
    try:
        done = subprocess.run(["gh", *args], cwd=ROOT, stdout=subprocess.PIPE, text=True, check=False, **options)
    except FileNotFoundError:
        sys.exit("This needs the GitHub CLI. Run: brew install gh && gh auth login")
    if check and done.returncode:
        sys.exit("GitHub did not accept that. See the error above.")
    return done.stdout.strip()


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


def start(publish: bool, notes: str | None) -> None:
    """Run the workflow on GitHub, wait for it, and get the file it made."""
    if git("status", "--porcelain"):
        sys.exit("There are uncommitted changes. Commit and push them first.")
    git("fetch", "-q", "origin", "main")
    if git("rev-parse", "HEAD") != git("rev-parse", "FETCH_HEAD"):
        sys.exit("The current commit is not the latest one on main at GitHub. Push or pull first.")
    version = git("log", "-1", "--abbrev=7", "--format=%cs %h")
    if publish:
        if notes is None:
            notes = input("Release notes, one line (shown to owners): ")
        print(f"\nVersion: {version}\nNotes: {notes.strip() or '(none)'}")
        if input("Publish this to owners? [y/N] ").strip().lower() != "y":
            sys.exit("Canceled.")
    answer = gh(
        "workflow", "run", WORKFLOW, "--ref", "main", "-f", f"publish={str(publish).lower()}", "-f", f"notes={notes or ''}"
    )  # fmt: skip
    run = re.search(r"/actions/runs/(\d+)", answer)
    if not run:
        return print("Started. Follow it on GitHub, under Actions.")
    print(f"Running on GitHub: {answer.split()[-1]}")
    if subprocess.run(["gh", "run", "watch", run[1], "--exit-status", "--compact"], cwd=ROOT, check=False).returncode:
        sys.exit(f"The release failed. See why: gh run view {run[1]} --log-failed")
    OUT.mkdir(parents=True, exist_ok=True)
    name = file_name(version)
    (OUT / name).unlink(missing_ok=True)
    gh("run", "download", run[1], "--name", "update", "--dir", str(OUT))
    print(f"\nSaved build/updates/{name}")
    if publish:
        print("Published. Owners see it the next time they open the owner page. GitHub can take 5 minutes to refresh.")
    else:
        print("Not published. To test it, open the owner page and choose Install an update file.")


def file_name(version: str) -> str:
    return f"art-console-{version.replace(' ', '-')}.update"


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


def publish(parent: str, name: str, update: bytes, latest: dict) -> None:
    """Add a commit to the updates branch, without touching the working folder."""

    def blob(data: bytes) -> str:
        done = subprocess.run(
            ["git", "-C", ROOT, "hash-object", "-w", "--stdin"], input=data, stdout=subprocess.PIPE, check=True
        )
        return done.stdout.decode().strip()

    entries = {"latest.json": json.dumps(latest, indent=1).encode() + b"\n", name: update}
    tree = git("mktree", input="".join(f"100644 blob {blob(data)}\t{file}\n" for file, data in entries.items()))
    commit = git("commit-tree", tree, *(["-p", parent] if parent else []), "-m", f"Update {latest['version']}")
    git("push", "-q", "origin", f"{commit}:refs/heads/{BRANCH}")


def ci() -> None:
    """What the workflow runs: build, sign, and publish if asked to."""
    pem, phrase = os.environ.get("UPDATE_KEY", ""), os.environ.get("UPDATE_KEY_PASSPHRASE", "")
    if not pem or not phrase:
        sys.exit("UPDATE_KEY and UPDATE_KEY_PASSPHRASE are not set in the release environment. See the README.")
    if git("status", "--porcelain"):
        sys.exit("There are uncommitted changes.")
    version, built = git("log", "-1", "--abbrev=7", "--format=%cs %h%n%ct").split("\n")
    parent, before = published()
    if before and int(built) <= before["built"]:
        sys.exit(f"{before['version']} is already published. Commit something newer first.")
    server = page_server()
    key = load_key(pem.encode(), phrase)
    files, manifest = collect(version, int(built))
    update = sign(key, pack(files, manifest), server.MAGIC)
    if len(update) > server.BIGGEST_UPDATE:
        sys.exit(f"The update is {len(update) / 1e6:.0f} MB. Consoles accept {server.BIGGEST_UPDATE / 1e6:.0f} MB.")
    images = IMAGES.read_text().strip()
    if before and before.get("images") != images:
        print("The not xcopy images changed. Updates do not include them, so consoles keep the current game.")
    name = file_name(version)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / name).write_bytes(update)
    print(f"Built {name} ({len(update) / 1e6:.1f} MB)")
    if os.environ.get("PUBLISH") != "true":
        return print("Not published.")
    notes = " ".join(os.environ.get("NOTES", "").split())[:300]
    latest = {
        "version": version,
        "built": int(built),
        "file": name,
        "size": len(update),
        "notes": notes,
        "images": images,
    }
    publish(parent, name, update, latest)
    print(f"Published {version}. It replaces {before.get('version', 'nothing')}.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("do", choices=["test", "publish", "new-key", "ci"])
    parser.add_argument("--notes", help="what changed, in one line")
    args = parser.parse_args()
    if args.do in ("test", "publish"):
        start(args.do == "publish", args.notes)
    else:
        {"new-key": new_key, "ci": ci}[args.do]()


if __name__ == "__main__":
    main()
