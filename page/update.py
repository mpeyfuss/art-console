"""Installs updates that the owner sends from the page.

The card has two copies of the system. An update is a whole new one, which goes over the copy that
isn't running, and then the bootloader is told to start it. If it doesn't start properly in three
tries, the bootloader goes back to the copy that did (boot_ok.py and S95boot-ok in art-console-os).
So the power can go out at any point. Art and saves are on a partition of their own.

A file is MAGIC, a signature, the length of the header, the header (JSON), and the system's
partition, compressed with gzip. The signature covers MAGIC and the header, which has the partition's
hash. tools/release.py makes them.
"""

import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
# Where the page finds updates: latest.json, or test.json for pre-releases, and the files they name.
# It ends with a slash. The console has no internet, so the owner's browser downloads them.
FROM = "https://art-console-cdn.marcopeyfuss.com/"
MAGIC = b"ART-CONSOLE-UPDATE-2\n"
SIGNATURE = 64
START = len(MAGIC) + SIGNATURE + 4  # where the header is
LONGEST_HEADER = 4096
DEVICE = "h700"
PIECE = 1 << 20
NEW = Path("/boot/new-update")  # in a system that hasn't started properly yet
BUSY = Path("/run/art-console/updating")  # there during an update, so keys.py doesn't sleep


class Refused(Exception):
    """Why an update can't be installed, for the owner."""


def signed(data: bytes, signature: bytes, keys: str) -> bool:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    for key in keys.split():
        try:
            Ed25519PublicKey.from_public_bytes(bytes.fromhex(key)).verify(signature, data)
            return True
        except InvalidSignature:
            pass
    return False


def read_header(start: bytes, keys: str) -> tuple[dict, int]:
    """What an update says about itself, once its signature is checked, and where the system begins."""
    if not start.startswith(MAGIC) or len(start) < START:
        raise Refused("This is not an Art Console update.")
    length = int.from_bytes(start[START - 4 : START], "big")
    header = start[START : START + length]
    if length > LONGEST_HEADER or len(header) != length:
        raise Refused("This update is damaged. Download it again.")
    if not signed(MAGIC + header, start[len(MAGIC) : len(MAGIC) + SIGNATURE], keys):
        raise Refused("This update is not signed by the maker of the Art Console, or it is damaged.")
    return json.loads(header), START + length


class Card:
    """The two copies of the system on the console's card."""

    def __init__(self):
        found = re.search(r"root=PARTUUID=(\w+)-0([23])", Path("/proc/cmdline").read_text())
        if not found:
            raise Refused("Could not tell which system is running.")
        self.disk_id, self.running = found[1], "A" if found[2] == "2" else "B"
        self.other = "B" if self.running == "A" else "A"
        self.number = 3 if self.other == "B" else 2
        disk = subprocess.run(["/usr/sbin/cards", "disk", "tf1"], capture_output=True, text=True, check=False).stdout.strip()
        self.target = Path(f"{disk}p{self.number}")
        if not disk or not self.target.is_block_device():
            raise Refused("Could not find the card's second system.")
        if any(line.split()[0] == str(self.target) for line in Path("/proc/mounts").read_text().splitlines()):
            raise Refused("The card's second system is in use. Restart the console and try again.")

    def room(self) -> int:
        return int(Path(f"/sys/class/block/{self.target.name}/size").read_text()) * 512

    def ready(self) -> None:
        """Refuse now if switching systems wouldn't work, before anything is sent or changed."""
        self.tell({})

    def settle(self) -> None:
        """Only start the system that's running, whatever happens to the other."""
        self.tell({"BOOT_ORDER": f"{self.running} {self.other}", f"BOOT_{self.running}_LEFT": "3", f"BOOT_{self.other}_LEFT": "0"})

    def choose(self) -> None:
        """Start the other system from now on."""
        self.tell({"BOOT_ORDER": f"{self.other} {self.running}", f"BOOT_{self.running}_LEFT": "3", f"BOOT_{self.other}_LEFT": "3"})

    def tell(self, values: dict[str, str]) -> None:
        sys.path.insert(0, str(HERE.parent))
        import boot_ok

        with boot_ok.settings() as folder:
            if boot_ok.change(folder, values) is None:
                raise Refused("The console could not read its startup settings, so nothing was changed.")

    def finish(self) -> None:
        """Make the new system start from its own partition. The image is made for the first."""
        folder = Path("/run/art-console/new-system")
        folder.mkdir(parents=True, exist_ok=True)
        subprocess.run(["mount", "-t", "ext4", self.target, folder], check=True, capture_output=True)
        try:
            config = folder / "boot/extlinux/extlinux.conf"
            text, count = re.subn(r"root=PARTUUID=\w+-0\d", f"root=PARTUUID={self.disk_id}-0{self.number}", config.read_text())
            if count != 1:
                raise Refused("This update does not fit this console.")
            config.write_text(text)
            (folder / NEW.relative_to("/")).touch()
            os.sync()
        finally:
            subprocess.run(["umount", folder], check=True, capture_output=True)

    def restart(self) -> None:
        subprocess.run(["/sbin/reboot"], check=False)


class PracticeCard:
    """For server.py --test: writes the system to a file, and restarts nothing."""

    def __init__(self, folder: Path):
        self.target = folder / "new-system.img"
        self.target.touch()

    def room(self) -> int:
        return 1 << 30

    def settle(self) -> None:
        pass

    choose = finish = restart = ready = settle


def write(card, header: dict, source, length: int) -> None:
    """Unpack the system onto the card. Its first piece goes last, so half of one can't be started."""
    size = header["image_size"]
    unpack, digest, done, first = zlib.decompressobj(wbits=31), hashlib.sha256(), 0, b""
    damaged = Refused("This update is damaged. Download it again.")
    with open(card.target, "rb+", buffering=0) as out:

        def put(data: bytes) -> None:
            view = memoryview(data)
            while view:
                view = view[out.write(view) :]

        put(bytes(PIECE))
        os.fsync(out.fileno())
        pending = b""
        while not unpack.eof:
            data = unpack.unconsumed_tail
            if not data:
                data = source.read(min(PIECE, length))
                length -= len(data)
                if length and not data:
                    raise Refused("Connection lost during the update. Nothing was changed. Try again.")
            try:
                more = unpack.decompress(data, PIECE)
            except zlib.error:
                raise damaged from None
            if not data and not more and not unpack.eof:
                raise damaged  # it ends too early
            pending += more
            while len(pending) >= PIECE or (unpack.eof and pending):
                piece, pending = pending[:PIECE], pending[PIECE:]
                digest.update(piece)
                done += len(piece)
                if done > size:
                    raise damaged
                if not first:
                    first = piece
                else:
                    put(piece)
                if done % (32 * PIECE) == 0:
                    os.fsync(out.fileno())  # so the memory doesn't fill up with it
        if length or unpack.unused_data or done != size or digest.hexdigest() != header["image_sha256"]:
            raise damaged
        os.fsync(out.fileno())
        out.seek(0)
        put(first)
        os.fsync(out.fileno())
        # Read it back from the card itself, not from memory
        if hasattr(os, "posix_fadvise"):
            os.posix_fadvise(out.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
        out.seek(0)
        again, left = hashlib.sha256(), size
        while left and (data := out.read(min(PIECE, left))):
            again.update(data)
            left -= len(data)
        if left or again.hexdigest() != header["image_sha256"]:
            raise Refused("The card did not keep the update, so nothing was changed. The card may be failing.")


class Updater:
    def __init__(self, userdata: Path, real: bool):
        self.real, self.lock = real, threading.Lock()
        self.folder = userdata / "system"
        self.note = self.folder / "update.json"  # an update that hasn't started properly. S95boot-ok
        # removes it when it has, so if this system finds it, the update failed.
        self.build = ""
        if real:
            found = re.search(r"^BUILD_ID=(\S+)", Path("/etc/os-release").read_text(), re.MULTILINE)
            self.build = found[1] if found else ""
            BUSY.unlink(missing_ok=True)

    def state(self) -> dict:
        """For the page: this system, whether it's still being tried, and an update that didn't start."""
        try:
            last = json.loads(self.note.read_text())
            failed = str(last["version"]) if self.real and self.build == last["from"] else ""
        except (OSError, ValueError, KeyError, TypeError):
            failed = ""
        settled = not (self.lock.locked() or (self.real and (NEW.exists() or BUSY.exists())))
        return {"updates_from": FROM, "build": self.build, "settled": settled, "update_failed": failed if settled else ""}

    def check(self, start: bytes) -> tuple[dict, int]:
        try:
            keys = (HERE / "update.pub").read_text()
        except OSError:
            raise Refused("This console cannot check updates.") from None
        header, begins = read_header(start, keys)
        if header["device"] != DEVICE:
            raise Refused("This update is for another device.")
        if header["build"] == self.build:
            raise Refused(f"This console already has version {header['version']}.")
        if header["build"] < self.build:
            raise Refused(f"Version {header['version']} is older than the one on this console.")
        return header, begins

    def ready(self, header: dict) -> None:
        """Refuse what can be refused before the page sends the whole update."""
        if self.lock.locked():
            raise Refused("An update is already being installed.")
        card = Card() if self.real else PracticeCard(self.folder)
        if header["image_size"] > card.room():
            raise Refused("This update does not fit this console.")
        try:
            card.ready()
        except (OSError, subprocess.CalledProcessError, StopIteration, ValueError) as error:
            print("update:", repr(error), flush=True)
            raise Refused("The console could not read its startup settings, so nothing was changed.") from error

    def install(self, source, length: int) -> None:
        """Everything but the restart. source is what's being sent."""
        if not self.lock.acquire(blocking=False):
            raise Refused("An update is already being installed.")
        try:
            if self.real:
                BUSY.touch()
            start = source.read(min(START, length))
            if len(start) == START and start.startswith(MAGIC):
                start += source.read(min(int.from_bytes(start[-4:], "big"), LONGEST_HEADER, length - START))
            header, begins = self.check(start)
            card = Card() if self.real else PracticeCard(self.folder)
            if header["image_size"] > card.room():
                raise Refused("This update does not fit this console.")
            self.note.unlink(missing_ok=True)
            card.settle()
            write(card, header, source, length - begins)
            card.finish()
            part = self.note.with_suffix(".part")
            part.write_text(json.dumps({"version": header["version"], "from": self.build}))
            os.replace(part, self.note)
            os.sync()
            card.choose()
        except BaseException as error:
            BUSY.unlink(missing_ok=True)
            self.lock.release()
            print("update:", repr(error), flush=True)
            if isinstance(error, (OSError, subprocess.CalledProcessError, KeyError, ValueError)) and not isinstance(
                error, (ConnectionError, TimeoutError)
            ):
                raise Refused("The update could not be installed. The console keeps the version it has.") from error
            raise
        # Still locked, because the restart is next
        threading.Timer(1.5, card.restart).start()
        if not self.real:
            self.lock.release()
