"""Broadcasts our card and listens for others.

On the console this is Bluetooth LE, by talking to the chip directly (a raw HCI socket). BlueZ
could do it, but it listens in bursts with gaps of seconds and drops repeats, which is too slow for
two people waiting on each other. On a computer it's a stand-in that reaches other copies of the
game on the same machine.

Both have the same shape: say(card bytes), hear() -> [(Card, dBm)], close(), and a problem that
is None while things work.
"""

import errno
import os
import queue
import secrets
import select
import shutil
import socket
import struct
import subprocess
import threading
import time
from pathlib import Path

from handshake import from_advert, to_advert, unpack


def open_air():
    return Bluetooth() if Path("/userdata").is_dir() else ThisComputer()


# HCI commands, from the Bluetooth Core Specification, volume 4, part E, 7.8.
RANDOM_ADDRESS, ADVERT_SETTINGS, ADVERT_DATA, ADVERT_ON = 0x2005, 0x2006, 0x2008, 0x200A
SCAN_SETTINGS, SCAN_ON = 0x200B, 0x200C

EVERY = 160  # broadcast every 100 ms, in units of 0.625 ms. The fastest this kind allows.
SCAN_EVERY, SCAN_FOR = 96, 72  # listen 45 ms of every 60, leaving Wi-Fi some time on the shared chip
QUIET = 5.0  # hearing nothing at all for this long means something else has changed the chip's settings


class Refused(Exception):
    pass


class Bluetooth:
    def __init__(self):
        self.problem = None
        self.heard = queue.SimpleQueue()
        self.data, self.sent = None, None
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def say(self, data):
        self.data = data

    def hear(self):
        out = []
        while not self.heard.empty():
            out.append(self.heard.get())
        return out

    def close(self):
        self.stop.set()
        self.thread.join(4)

    # -- everything below runs on the thread

    def _connect(self):
        s = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_RAW, socket.BTPROTO_HCI)
        try:
            # Only events, and of those only answers to commands (0x0E, 0x0F) and LE reports (0x3E).
            s.setsockopt(0, 2, struct.pack("=IIIHxx", 1 << 4, 1 << 0x0E | 1 << 0x0F, 1 << (0x3E - 32), 0))
            s.bind((0,))
        except OSError:
            s.close()
            raise
        return s

    def _run(self):
        while not self.stop.is_set():
            try:
                self.socket = self._connect()
            except OSError as error:
                self._trouble(error)
                continue
            try:
                self._set_up()
                self.problem = None
                self._listen()
            except (OSError, Refused) as error:
                self._trouble(error)
            finally:
                self._tidy()
                self.socket.close()
        # Turning scanning off also ended any the system does to find its own gamepads. A short scan
        # makes it start that again.
        if shutil.which("bluetoothctl"):
            subprocess.Popen(
                ["bluetoothctl", "--timeout", "1", "scan", "le"],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True,
            )  # fmt: skip

    def _trouble(self, error):
        print(f"Bluetooth: {error!r}", flush=True)
        if getattr(error, "errno", None) == errno.ENETDOWN:
            self.problem = "Bluetooth is off. Turning it on."
            try:
                subprocess.run(["bluetoothctl", "power", "on"], check=False, capture_output=True, timeout=6)
            except (OSError, subprocess.TimeoutExpired):
                pass
        elif getattr(error, "errno", None) == errno.ENODEV:
            self.problem = "No Bluetooth found."
        else:
            self.problem = "Bluetooth isn't answering."
        self.stop.wait(1.5)

    def _command(self, code, data=b"", must=True):
        """Send a command and wait for the chip's answer."""
        self.socket.send(struct.pack("<BHB", 1, code, len(data)) + data)
        end = time.monotonic() + 2
        while (left := end - time.monotonic()) > 0:
            packet = self._read(left)
            if packet is None:
                continue
            status = None
            if packet[1] == 0x0E and len(packet) > 6 and struct.unpack_from("<H", packet, 4)[0] == code:
                status = packet[6]
            elif packet[1] == 0x0F and len(packet) > 6 and struct.unpack_from("<H", packet, 5)[0] == code:
                status = packet[3]
            if status is not None:
                if status and must:
                    raise Refused(f"command {code:#06x} refused with {status:#04x}")
                return status
        raise Refused(f"no answer to command {code:#06x}")

    def _read(self, wait):
        """One packet, or None. LE reports are dealt with here, whoever is waiting."""
        if not select.select([self.socket], [], [], wait)[0]:
            return None
        packet = self.socket.recv(300)
        if len(packet) < 3 or packet[0] != 4:
            return None
        if packet[1] == 0x3E:
            self._reports(packet)
            return None
        return packet

    def _reports(self, packet):
        if len(packet) < 5 or packet[3] != 2:
            return
        self.last = time.monotonic()
        at = 5
        for _ in range(packet[4]):
            if at + 9 > len(packet):
                return
            size = packet[at + 8]
            if at + 10 + size > len(packet):
                return
            card = from_advert(packet[at + 9 : at + 9 + size])
            if card:
                self.heard.put((card, struct.unpack_from("b", packet, at + 9 + size)[0]))
            at += 10 + size

    def _set_up(self):
        self.last = time.monotonic()
        # These are refused if they're already off, which is fine.
        self._command(ADVERT_ON, b"\0", must=False)
        self._command(SCAN_ON, b"\0\0", must=False)
        # A new address each time, so the chip's own can't be used to follow anyone around.
        address = bytearray(secrets.token_bytes(6))
        address[5] |= 0xC0
        self._command(RANDOM_ADDRESS, bytes(address))
        self.sent = None
        self._send_data()
        for kind in (3, 0):  # plain broadcast; if that's refused, the kind that also allows connecting
            settings = struct.pack("<HHBBB6sBB", EVERY, EVERY + 16, kind, 1, 0, bytes(6), 7, 0)
            if not self._command(ADVERT_SETTINGS, settings, must=False) and not self._command(ADVERT_ON, b"\1", must=False):
                break
        else:
            raise Refused("broadcasting was refused")
        self._command(SCAN_SETTINGS, struct.pack("<BHHBB", 0, SCAN_EVERY, SCAN_FOR, 0, 0))
        self._command(SCAN_ON, b"\1\0")

    def _send_data(self):
        data = self.data
        if data and data != self.sent:
            advert = to_advert(data)
            self._command(ADVERT_DATA, bytes([len(advert)]) + advert.ljust(31, b"\0"))
            self.sent = data

    def _listen(self):
        while not self.stop.is_set():
            self._read(0.05)
            self._send_data()
            if time.monotonic() - self.last > QUIET:
                self._set_up()

    def _tidy(self):
        for code, data in ((ADVERT_ON, b"\0"), (SCAN_ON, b"\0\0")):
            try:
                self._command(code, data, must=False)
            except (OSError, Refused):
                pass


class ThisComputer:
    """Other copies of the game on this machine, by multicast that never leaves it."""

    GROUP, PORT = "239.255.65.67", 47067

    def __init__(self):
        self.problem = None
        self.tag = secrets.token_bytes(4)  # to skip our own
        self.data, self.next = None, 0.0
        self.socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        for option in ("SO_REUSEADDR", "SO_REUSEPORT"):
            if hasattr(socket, option):
                self.socket.setsockopt(socket.SOL_SOCKET, getattr(socket, option), 1)
        try:
            self.socket.bind(("", self.PORT))
            here = socket.inet_aton("127.0.0.1")
            self.socket.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, socket.inet_aton(self.GROUP) + here)
            self.socket.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, here)
            self.socket.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 0)
        except OSError as error:
            self.problem = f"No stand-in for Bluetooth: {os.strerror(error.errno or 0)}"
        self.socket.setblocking(False)

    def say(self, data):
        if data != self.data:
            self.data, self.next = data, 0.0

    def hear(self):
        now, out = time.monotonic(), []
        if self.problem:
            return out
        if self.data and now >= self.next:
            self.next = now + 0.1
            try:
                self.socket.sendto(self.tag + self.data, (self.GROUP, self.PORT))
            except OSError:
                pass
        while True:
            try:
                packet = self.socket.recv(64)
            except OSError:
                return out
            card = unpack(packet[4:])
            if card and packet[:4] != self.tag:
                out.append((card, -50))

    def close(self):
        self.socket.close()
