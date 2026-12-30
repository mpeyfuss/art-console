#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Write the Art Console OS to a microSD card. Mac only.

    uv run tools/make_card.py --mode production
    uv run tools/make_card.py --mode development
    uv run tools/make_card.py card.img.gz   # or another one, without build metadata

It only offers removable cards, and asks which before it writes. Everything on the card is erased,
except the art and saves on a card from an Art Console. Writing to a card directly needs your Mac's
password.
"""

import argparse
import gzip
import hashlib
import json
import os
import plistlib
import subprocess
import sys
import time
from pathlib import Path
from typing import BinaryIO

ROOT = Path(__file__).resolve().parent.parent
SYSTEM = Path(os.environ.get("ART_CONSOLE_OS", ROOT.parent / "art-console-os"))
SMALLEST = 7_000_000_000  # an "8 GB" card
CHUNK = 4 << 20


def built_image(mode: str) -> Path:
    suffix = "-release" if mode == "production" else ""
    return SYSTEM / "out" / f"art-console-sdcard{suffix}.img.gz"


def verify(image: Path, packed: BinaryIO, mode: str) -> None:
    metadata = image.with_suffix("").with_suffix(".json")
    try:
        info = json.loads(metadata.read_text())
    except (OSError, ValueError):
        sys.exit(f"Cannot read {metadata}. Rebuild the {mode} image first.")
    if not isinstance(info, dict) or info.get("release") is not (mode == "production"):
        sys.exit(f"The build metadata does not identify a {mode} image. Rebuild it first.")
    if hashlib.file_digest(packed, "sha256").hexdigest() != info.get("sha256"):
        sys.exit(f"{image.name} does not match its build checksum. Rebuild it first.")
    packed.seek(0)
    print(f"Verified {mode} image, version {info.get('version', 'unknown')}.")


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


def write(packed: BinaryIO, disk: str, sudo: tuple[str, ...] = ("sudo",)) -> None:
    if sudo:
        print("\nWriting to the card requires your Mac password.")
        if subprocess.run(["sudo", "-v"], check=False).returncode:
            sys.exit("Canceled. Nothing was written.")
    subprocess.run(["diskutil", "unmountDisk", disk], check=True, capture_output=True)
    total, done = os.fstat(packed.fileno()).st_size, -1
    dd = subprocess.Popen(
        [*sudo, "dd", f"of=/dev/r{disk}", f"bs={CHUNK}", "iflag=fullblock"],
        stdin=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        with gzip.open(packed) as whole:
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
    parser = argparse.ArgumentParser(description="Write Art Console OS to an SD card.")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--mode", choices=("production", "development"), help="Verify a local build (CLI default: development)")
    source.add_argument("image", nargs="?", type=Path, help="A custom .img.gz file, without build verification")
    args = parser.parse_args()
    if sys.platform != "darwin":
        sys.exit("This script only runs on macOS.")
    mode = args.mode or "development"
    image = args.image or built_image(mode)
    if not args.image and not image.is_file():
        sys.exit(f"No {mode} image at {image}. Build Art Console OS in {mode} mode first.")
    if not image.name.endswith(".img.gz") or not image.is_file():
        sys.exit(f"{image} is not an .img.gz file.")
    print(f"Image: {image}, built {time.strftime('%d %B, %H:%M', time.localtime(image.stat().st_mtime))}")
    # Keep the verified file open while choosing a card, even if another build replaces its path.
    with image.open("rb") as packed:
        if not args.image:
            verify(image, packed, mode)
        disk = choose()["DeviceIdentifier"]
        write(packed, disk)
    eject(disk)
    print("Next: insert it into the console and power it on. The first start takes a little longer.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit("\nCanceled.")
