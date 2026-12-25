"""Runs on the device, from inside an update the owner sent: put its files in place.

The page's server (device/page/server.py) has checked the signature and unpacked the update next to
this file. The service (device/page/art_console) starts this, and starts it again at the next boot if
the power went out partway, so every step can be repeated. If the new software doesn't start, the old
files go back.
"""

import fcntl
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import traceback
import urllib.request
from pathlib import Path

NEW = Path(__file__).resolve().parent
WORK = NEW.parent
ROOTS = {"userdata": Path("/userdata"), "boot": Path("/boot")}
SERVICE = ROOTS["userdata"] / "system/services/art_console"
MANIFEST = json.loads((NEW / "manifest.json").read_text())


class Failed(Exception):
    """Something to tell the owner."""


def place(name: str) -> Path:
    root, rest = name.split("/", 1)
    return ROOTS[root] / rest


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else ""


def run(*command: object) -> None:
    done = subprocess.run([str(c) for c in command], capture_output=True, text=True, check=False)
    print("$", *command, "->", done.returncode, done.stdout, done.stderr, flush=True)


def put(source: Path, target: Path) -> None:
    """Replace a file in one step, so it's never half written."""
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    shutil.copyfile(source, part)
    try:
        part.chmod(source.stat().st_mode & 0o777)
    except OSError:
        pass  # exFAT has no permissions
    with part.open("rb+") as f:
        os.fsync(f.fileno())
    os.replace(part, target)


def wanted() -> list[str]:
    """The files to put in place. Some only go with data that isn't in the update."""
    names = []
    for name in MANIFEST["files"]:
        needs = MANIFEST["only_with"].get(name, {})
        if all(sha256(place(other)) == digest for other, digest in needs.items()):
            names.append(name)
        else:
            print("skipped, because its data is different:", name)
    hook = place("boot/boot-custom.sh")
    if hook.exists() and b"\n# art-console:" not in b"\n" + hook.read_bytes():
        names = [name for name in names if not name.startswith("boot/")]
    return [name for name in names if sha256(place(name)) != MANIFEST["files"][name]]


def leftovers() -> list[str]:
    """Files from the old version that the new one doesn't have."""
    found = []
    for folder, keep in MANIFEST["mirrors"].items():
        root = place(folder)
        for path in root.rglob("*"):
            inside = path.relative_to(root).as_posix()
            kept = any(inside == k or inside.startswith(k + "/") for k in keep)
            if path.is_file() and not kept and f"{folder}/{inside}" not in MANIFEST["files"]:
                found.append(f"{folder}/{inside}")
    return found


class Boot:
    """/boot is read-only except while something writes to it."""

    def __init__(self, names):
        self.needed = any(name.startswith("boot/") for name in names)

    def __enter__(self):
        if self.needed:
            run("mount", "-o", "remount,rw", "/boot")

    def __exit__(self, *_):
        os.sync()
        if self.needed:
            run("mount", "-o", "remount,ro", "/boot")


def back_up(names: list[str]) -> None:
    if (WORK / "old.json").exists():
        return  # from before the power went out. By now some of the files are new ones.
    shutil.rmtree(WORK / "old", ignore_errors=True)
    for name in names:
        if place(name).exists():
            put(place(name), WORK / "old" / name)
    (WORK / "old.json.part").write_text(json.dumps(names))
    os.sync()
    os.replace(WORK / "old.json.part", WORK / "old.json")
    os.sync()


def undo() -> None:
    if not (WORK / "old.json").exists():
        return  # nothing was changed yet
    names = json.loads((WORK / "old.json").read_text())
    with Boot(names):
        for name in names:
            if (WORK / "old" / name).exists():
                put(WORK / "old" / name, place(name))
            else:
                place(name).unlink(missing_ok=True)


def start_service() -> None:
    # The variable tells it that this is running, so it doesn't start another one.
    subprocess.run(["bash", SERVICE, "start"], env={**os.environ, "ART_CONSOLE_INSTALLING": "1"}, check=False)


def works() -> bool:
    """Whether the new page answers."""
    end = time.monotonic() + 30
    while time.monotonic() < end:
        try:
            with urllib.request.urlopen("http://10.10.10.10/api/state", timeout=5) as answer:
                if json.load(answer)["software"] == MANIFEST["version"]:
                    return True
        except (OSError, ValueError, KeyError):
            pass
        time.sleep(1)
    return False


def finish(problem: str = "") -> None:
    result = {"version": MANIFEST["version"], "ok": not problem, "problem": problem}
    (WORK / "result.json.part").write_text(json.dumps(result))
    os.replace(WORK / "result.json.part", WORK / "result.json")
    os.sync()
    (WORK / "ready").unlink(missing_ok=True)
    os.sync()
    for name in ("undo", "old.json"):
        (WORK / name).unlink(missing_ok=True)
    for name in ("old", "new"):
        shutil.rmtree(WORK / name, ignore_errors=True)


def go_back(problem: str) -> None:
    (WORK / "undo").write_text(problem)
    os.sync()
    undo()
    start_service()
    finish(problem)


def install() -> None:
    for name, digest in MANIFEST["needs"].items():
        if sha256(place(name)) != digest:
            raise Failed("This update cannot be installed on this console. Contact the person who set it up.")
    new, old = wanted(), leftovers()
    back_up(new + old)
    with Boot(new):
        for name in new:
            put(NEW / "files" / name, place(name))
        for name in old:
            place(name).unlink(missing_ok=True)
    data = ROOTS["userdata"]
    run(sys.executable, "-B", data / "system/art-console/server.py", "--prepare")
    run(sys.executable, "-B", data / "roms/art-meet/meet/cover.py", data / "saves/pygame/meet.save.json")
    run(sys.executable, "-B", NEW / "run/list_game.py")
    start_service()
    if not works():
        raise Failed("The update did not start correctly, so the previous version was restored.")
    # The menu writes its own copy of its settings when it saves, so change them right before it restarts.
    run(sys.executable, "-B", NEW / "run/settings.py")
    run("batocera-es-swissknife", "--restart")
    finish()


def main() -> None:
    lock = (WORK / "lock").open("w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return  # already running
    if (WORK / "undo").exists():
        return go_back((WORK / "undo").read_text())
    try:
        install()
    except Exception as error:
        traceback.print_exc()
        go_back(str(error) if isinstance(error, Failed) else "The update failed, so the previous version was restored.")


if __name__ == "__main__":
    main()
