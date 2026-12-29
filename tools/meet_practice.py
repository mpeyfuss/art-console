#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["bleak>=1"]
# ///
"""Be someone for a console to shake hands with, from a Mac.

    uv run tools/meet_practice.py

Open Meet > Shake hands on the console, near this Mac. "practice" appears, and holds out a hand when you do.
macOS has to allow the terminal app to use Bluetooth. If this stops with "Abort trap", turn that on
in System Settings > Privacy & Security > Bluetooth. Control-C stops it.
"""

import asyncio
import struct
import sys
import time
from pathlib import Path

if sys.platform != "darwin":
    sys.exit("This script only runs on macOS.")

import libdispatch
import objc
from bleak import BleakScanner
from CoreBluetooth import CBAdvertisementDataServiceUUIDsKey, CBPeripheralManager, CBUUID
from Foundation import NSData, NSObject

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "games" / "meet" / "meet"))
import pfp
from handshake import COMPANY, MARK, Handshake, unpack

ME = 0x50414C31  # the same each time, so it's one friend in the list and not many
WAIT = 0.8  # seconds before holding a hand out, about what a person takes
PICTURE = pfp.pack(
    {"skin": 5, "top": 15, "hair": 0, "eyes": 9, "mouth": 1, "face": 0, "jaw": 2, "neck": 5, "ear": 0, "back": 2}
)
STATES = {
    1: "Bluetooth is restarting",
    2: "this Mac can't broadcast",
    3: "macOS hasn't allowed this terminal app to use Bluetooth",
    4: "Bluetooth is off",
}


def card_id(peer: int, offer: int) -> bytes:
    """Macs only let programs broadcast ids of 16 bytes, so the card goes in one of those."""
    return struct.pack(">3sIIIB", MARK, ME, peer, PICTURE, offer)


class Broadcast(NSObject):
    """Repeats the card. CoreBluetooth calls these methods on a queue of its own."""

    def init(self):
        self = objc.super(Broadcast, self).init()
        self.state, self.error = 0, None
        queue = libdispatch.dispatch_queue_create(b"meet.practice", None)
        self.manager = CBPeripheralManager.alloc().initWithDelegate_queue_(self, queue)
        return self

    def peripheralManagerDidUpdateState_(self, manager):
        self.state = manager.state()

    def peripheralManagerDidStartAdvertising_error_(self, _manager, error):
        self.error = error and str(error.localizedDescription())

    @objc.python_method
    def say(self, peer: int, offer: int) -> None:
        data = card_id(peer, offer)
        uuid = CBUUID.UUIDWithData_(NSData.dataWithBytes_length_(data, len(data)))
        self.manager.stopAdvertising()
        self.manager.startAdvertising_({CBAdvertisementDataServiceUUIDsKey: [uuid]})


async def main() -> None:
    shake, said, asked, near = Handshake(ME), None, None, None

    def heard(_device, advert):
        card = unpack(advert.manufacturer_data.get(COMPANY, b""))
        if card:
            shake.hear(card, advert.rssi, time.monotonic())

    out = Broadcast.alloc().init()
    for _ in range(50):
        if out.state == 5:
            break
        await asyncio.sleep(0.1)
    else:
        sys.exit(f"Could not start: {STATES.get(out.state, 'Bluetooth did not become ready')}.")

    async with BleakScanner(heard):
        print("Broadcasting. Open Shake hands on the console, near this Mac.", flush=True)
        while True:
            now = time.monotonic()
            friend = shake.update(now)
            if friend:
                print(f"Handshake complete: {friend.name or 'unnamed player'}", flush=True)
            if shake.target != near:
                near = shake.target
                print(f"Found: {shake.people[near].card.name or 'unnamed player'}" if near else "Player out of range", flush=True)
            if not shake.wanted(now):
                asked = None
            elif not shake.offering(now):
                asked = asked or now
                if now - asked > WAIT:
                    print("Handshake requested. Accepting.", flush=True)
                    shake.press(now)
            if (card := (shake.peer(now), shake.offers)) != said:
                said = card
                out.say(*card)
            if out.error:
                sys.exit(f"Could not start broadcasting: {out.error}")
            await asyncio.sleep(0.03)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
