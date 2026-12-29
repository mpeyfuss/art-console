#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Write the Art Console OS to a microSD card. Mac only.

    uv run tools/make_card.py               # the image built in ../art-console-os
    uv run tools/make_card.py card.img.gz   # or another one

It only offers removable cards, and asks which before it writes. Everything on the card is erased,
except the art and saves on a card from an Art Console. Writing to a card directly needs your Mac's
password.
"""

import gzip
import os
import plistlib
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SYSTEM = Path(os.environ.get("ART_CONSOLE_OS", ROOT.parent / "art-console-os"))
IMAGE = SYSTEM / "out" / "art-console-sdcard.img.gz"
SMALLEST = 7_000_000_000  # an "8 GB" card
CHUNK = 4 << 20


def diskutil(*args: str) -> dict:
    out = subprocess.run(["diskutil", *args], check=True, capture_output=True).stdout
    return plistlib.loads(out)


def cards() -> list[dict]:
    """Whole, removable disks. Never the Mac's own, and never an external hard drive."""
    found = []
    for name in diskutil("list", "-plist", "physical")["WholeDisks"]:
        info = diskutil("info", "-plist", name)
        if (
            info.get("RemovableMedia")
            and info.get("WholeDisk")
            and not info.get("SystemImage")
            and info.get("WritableMedia")
        ):
            found.append(info)
    return found


def volumes(disk: str) -> list[dict]:
    listed = diskutil("list", "-plist", disk)["AllDisksAndPartitions"]
    return [part for whole in listed for part in whole.get("Partitions", []) + whole.get("APFSVolumes", [])]


def describe(info: dict) -> str:
    names = [v["VolumeName"] for v in volumes(info["DeviceIdentifier"]) if v.get("VolumeName")]
    holds = f"volumes: {', '.join(names)}" if names else "no volumes"
    return f"{info['DeviceIdentifier']}: {info['Size'] / 1e9:.0f} GB, {info.get('MediaName') or 'card'}, {holds}"


def choose() -> dict:
    found = cards()
    if not found:
        print("Insert an SD card. Waiting (Ctrl-C to cancel).")
        while not found:
            time.sleep(2)
            found = cards()
        time.sleep(2)  # its volumes take a moment longer
    print("\nRemovable disks:")
    for info in found:
        print("  " + describe(info))
    print("\nEverything on the selected disk will be erased, except the art and saves of an Art Console. This cannot be undone.")
    answer = input("Disk to erase (for example disk4), or Return to cancel: ").strip()
    chosen = next((i for i in found if i["DeviceIdentifier"] == answer), None)
    if not chosen:
        sys.exit("Canceled. Nothing was written.")
    if chosen["Size"] < SMALLEST:
        sys.exit("The card is too small. 8 GB or larger is required.")
    # It has to be the same card, not another that took its name since.
    now = next((i for i in cards() if i["DeviceIdentifier"] == answer), {})
    if any(now.get(k) != chosen.get(k) for k in ("Size", "MediaName", "IORegistryEntryName")):
        sys.exit("The disk changed since it was listed. Run this again.")
    return chosen


def write(image: Path, disk: str, sudo: tuple[str, ...] = ("sudo",)) -> None:
    if sudo:
        print("\nWriting to the card requires your Mac password.")
        if subprocess.run(["sudo", "-v"], check=False).returncode:
            sys.exit("Canceled. Nothing was written.")
    subprocess.run(["diskutil", "unmountDisk", disk], check=True, capture_output=True)
    total, done = image.stat().st_size, -1
    dd = subprocess.Popen(
        [*sudo, "dd", f"of=/dev/r{disk}", f"bs={CHUNK}", "iflag=fullblock"],
        stdin=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        with image.open("rb") as packed, gzip.open(packed) as whole:
            while data := whole.read(CHUNK):
                # A card takes whole sectors only.
                dd.stdin.write(data.ljust(-(-len(data) // 512) * 512, b"\0"))
                if (percent := packed.tell() * 100 // total) != done:
                    done = percent
                    print(f"\rWriting: {percent}%", end="", flush=True)
        dd.stdin.close()
    except BrokenPipeError:
        pass
    except (OSError, EOFError) as error:
        dd.kill()
        sys.exit(f"\nCould not read the image: {error}. The card is incomplete. Run this again.")
    said = dd.stderr.read().decode().strip()
    print()
    if dd.wait():
        if "not permitted" in said:
            said += "\nAllow your terminal app in System Settings > Privacy & Security > Full Disk Access."
        sys.exit(f"Write failed:\n{said}")


def eject(disk: str) -> None:
    if subprocess.run(["diskutil", "eject", disk], check=False, capture_output=True).returncode:
        print("Card ready, but eject failed. Eject it in Finder before removing it.")
    else:
        print("Card ready and ejected.")


def main() -> None:
    if sys.platform != "darwin":
        sys.exit("This script only runs on macOS.")
    image = Path(sys.argv[1]) if len(sys.argv) > 1 else IMAGE
    if image == IMAGE and not image.is_file():
        sys.exit(f"There is no image at {image}. Build it first, with docker/build.sh in art-console-os.")
    if not image.name.endswith(".img.gz") or not image.is_file():
        sys.exit(f"{image} is not an .img.gz file.")
    print(f"Image: {image}, built {time.strftime('%d %B, %H:%M', time.localtime(image.stat().st_mtime))}")
    disk = choose()["DeviceIdentifier"]
    write(image, disk)
    eject(disk)
    print("Next: insert it into the console and power it on. The first start takes a little longer.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit("\nCanceled.")
