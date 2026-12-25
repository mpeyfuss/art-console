#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Turn a blank microSD card into one that starts an RG SP and answers on the cable. Mac only.

    uv run tools/make_card.py               # downloads Batocera once, into build/batocera/ (about 2.4 GB)
    uv run tools/make_card.py card.img.gz   # or use an image you have

It erases the card, so it only offers removable ones and asks which before it writes. Writing to a
card directly needs your Mac's password. After this: card in the console, console on the cable, and
device/new.sh.
"""

import gzip
import hashlib
import plistlib
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BOARD = "anbernic-rg-sp"
SITE = f"https://mirrors.o2switch.fr/batocera/{BOARD}/stable/last/"
STORE = ROOT / "build" / "batocera" / BOARD / "images"
SMALLEST = 7_000_000_000  # an "8 GB" card
CHUNK = 4 << 20


def diskutil(*args: str) -> dict:
    out = subprocess.run(["diskutil", *args], check=True, capture_output=True).stdout
    return plistlib.loads(out)


def fetch(url: str) -> str:
    with urllib.request.urlopen(url, timeout=30) as r:
        return r.read().decode()


def md5_of(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "md5").hexdigest()


def newest_image() -> Path:
    try:
        names = sorted(set(re.findall(rf'href="(batocera-h700-{BOARD}-\d[\w.-]*\.img\.gz)"', fetch(SITE))))
        if len(names) != 1:
            sys.exit(f"Found {len(names)} images at {SITE}, expected 1. Pass an image file instead.")
        md5 = fetch(SITE + names[0] + ".md5").split()[0]
    except OSError as error:
        kept = sorted(STORE.glob("*.img.gz"), key=lambda p: p.stat().st_mtime)
        if not kept:
            sys.exit(f"Could not reach the download server: {error}")
        print(f"Could not reach the download server. Using the cached image {kept[-1].name}.")
        return kept[-1]
    image = STORE / names[0]
    if not image.exists():
        STORE.mkdir(parents=True, exist_ok=True)
        part = image.with_name(image.name + ".part")
        print(f"Downloading {image.name}")
        if subprocess.run(
            ["curl", "-fL", "-C", "-", "--progress-bar", SITE + image.name, "-o", part], check=False
        ).returncode and not (
            part.exists() and md5_of(part) == md5  # it was already whole
        ):
            sys.exit("Download interrupted. Run this again to resume.")
        if md5_of(part) != md5:
            part.unlink()
            sys.exit("Checksum mismatch. The download was deleted. Run this again.")
        part.rename(image)
    return image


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
    print("\nThe selected disk will be erased. This cannot be undone.")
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


def boot_volume(disk: str) -> Path:
    for _ in range(15):
        subprocess.run(["diskutil", "mountDisk", disk], check=False, capture_output=True)
        for volume in volumes(disk):
            where = Path(volume.get("MountPoint") or "/nowhere")
            if (where / "batocera-boot.conf").is_file() or (where / "boot" / "batocera").is_file():
                return where
        time.sleep(2)
    sys.exit("The card was written, but its boot volume did not mount. Reinsert the card and run device/usb-card.sh")


def finish(disk: str) -> None:
    subprocess.run([ROOT / "device" / "usb-card.sh", boot_volume(disk)], check=True, stdout=subprocess.DEVNULL)
    if subprocess.run(["diskutil", "eject", disk], check=False, capture_output=True).returncode:
        print("Card ready, but eject failed. Eject it in Finder before removing it.")
    else:
        print("Card ready and ejected.")


def main() -> None:
    if sys.platform != "darwin":
        sys.exit("This script only runs on macOS.")
    image = Path(sys.argv[1]) if len(sys.argv) > 1 else newest_image()
    if not image.name.endswith(".img.gz") or not image.is_file():
        sys.exit(f"{image} is not an .img.gz file.")
    print(f"Image: {image.name}")
    disk = choose()["DeviceIdentifier"]
    write(image, disk)
    finish(disk)
    print("Next: insert it into the console, power it on, and connect it to this Mac over USB.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit("\nCanceled.")
