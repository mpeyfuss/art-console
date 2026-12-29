"""The card consoles broadcast, and the rules for when two of them have shaken hands.

There is no connection. Each console repeats its card, which names whoever it is shaking hands
with. When two cards name each other, both people held the button, and that's a handshake.
Nothing here is signed, so a card can be copied.
"""

import secrets
import struct
from dataclasses import dataclass

LETTERS = "abcdefghijklmnopqrstuvwxyz0123456789._- "
NAME_LENGTH = 10

MARK = b"AC\x02"  # Art Console, card format 2
CARD = struct.Struct(">3sIIIB7s")  # mark, id, shaking with, picture, offer, name
COMPANY = 0xFFFF  # the Bluetooth company number set aside for things without one

CLOSE = -72  # dBm. Loose on purpose: holding the button is what counts, not distance.
STAY = CLOSE - 12  # once noticed, someone can drift this far without flickering
FORGET = 4.0  # seconds without hearing from someone before they're gone
OFFER = 2.5  # an offer lasts at least this long, so a tap works too
FRESH = 1.5  # how recent the other side's offer has to be
LINGER = 5.0  # keep answering after a handshake, so the other console hears it too


@dataclass
class Card:
    id: int
    peer: int  # who they're shaking hands with, or 0
    code: int  # the picture, see pfp.py
    name: str
    offer: int = 0  # which time they held out their hand, from 0 to 255 and around again


def clean(name):
    """A name with only the letters a card can carry."""
    return "".join(c for c in str(name).lower() if c in LETTERS)[:NAME_LENGTH].strip()


def pack(card):
    number = 0
    for c in reversed(card.name[:NAME_LENGTH]):
        number = number * (len(LETTERS) + 1) + LETTERS.index(c) + 1
    return CARD.pack(MARK, card.id, card.peer, card.code, card.offer, number.to_bytes(7, "big"))


def unpack(data):
    """A card, or None. The bytes come from strangers, so anything odd is dropped."""
    if len(data) != CARD.size or not data.startswith(MARK):
        return None
    _, who, peer, code, offer, packed = CARD.unpack(data)
    number, name = int.from_bytes(packed, "big"), ""
    while number and len(name) < NAME_LENGTH:
        number, n = divmod(number, len(LETTERS) + 1)
        if n == 0:
            return None
        name += LETTERS[n - 1]
    return Card(who, peer, code, name.strip(), offer) if who and not number else None


def to_advert(data):
    """The card as a Bluetooth advertisement, 30 of the 31 bytes allowed."""
    return b"\x02\x01\x06" + bytes([len(data) + 3, 0xFF]) + struct.pack("<H", COMPANY) + data


def from_advert(advert):
    """The card in an advertisement, or None if it's one of the many things that aren't us."""
    at = 0
    while at + 1 < len(advert):
        size, kind = advert[at], advert[at + 1]
        if size == 0:
            break
        value = advert[at + 2 : at + 1 + size]
        if kind == 0xFF and value[:2] == struct.pack("<H", COMPANY):
            return unpack(value[2:])
        if kind in (6, 7) and len(value) == 16:
            # tools/meet_practice.py: a Mac can only broadcast a 16-byte id, so its card is in there.
            whole = value[::-1]
            if whole.startswith(MARK):
                _, who, peer, code, offer = struct.unpack(">3sIIIB", whole)
                return Card(who, peer, code, "practice", offer) if who else None
        at += 1 + size
    return None


@dataclass
class Person:
    card: Card
    seen: float  # last heard close enough
    offered: float = -99.0  # last heard shaking hands with us


class Handshake:
    """Who is nearby, who we're facing, and whether we've shaken hands. Times are in seconds."""

    def __init__(self, me):
        self.me = me
        self.people = {}
        self.target = None
        self.holding, self.until = False, -99.0
        self.last, self.last_until = 0, -99.0
        self.offers = secrets.randbelow(256)  # goes up each time we hold out our hand
        self.settled = {}  # the offer of theirs we last shook on, which can't count again

    def hear(self, card, rssi, now):
        person = self.people.get(card.id)
        if person is None:
            if rssi < CLOSE:
                return
            person = self.people[card.id] = Person(card, now)
        person.card = card
        if rssi >= STAY:
            person.seen = now
        if card.peer != self.me:
            person.offered = -99.0
        elif card.offer != self.settled.get(card.id):
            person.offered = now

    def press(self, now):
        if self.target is not None:
            self.holding, self.until = True, now + OFFER
            self.offers = (self.offers + 1) % 256

    def release(self):
        self.holding = False

    def offering(self, now):
        return self.target is not None and (self.holding or now < self.until)

    def wanted(self, now):
        """Is the person we're facing holding their button for us?"""
        person = self.people.get(self.target)
        return bool(person) and now - person.offered < FRESH

    def turn(self, way):
        """Face someone else, if there's more than one person."""
        ids = list(self.people)
        if len(ids) > 1 and self.target in ids:
            self.target = ids[(ids.index(self.target) + way) % len(ids)]
            self.holding, self.until = False, -99.0

    def peer(self, now):
        """Who our card should say we're shaking hands with."""
        if self.offering(now):
            return self.target
        return self.last if now < self.last_until else 0

    def update(self, now):
        """Call this often. Returns someone's card at the moment the handshake happens."""
        for who in [w for w, p in self.people.items() if now - p.seen > FORGET]:
            del self.people[who]
            self.settled.pop(who, None)
        if self.target not in self.people:
            self.target = None
            self.holding, self.until = False, -99.0
        if not self.offering(now) and not self.wanted(now):
            asking = [w for w, p in self.people.items() if now - p.offered < FRESH]
            if asking:
                self.target = asking[0]
            elif self.target is None and self.people:
                self.target = next(iter(self.people))
        if not (self.offering(now) and self.wanted(now)):
            return None
        person = self.people[self.target]
        self.last, self.last_until = self.target, now + LINGER
        self.settled[self.target] = person.card.offer
        person.offered = -99.0
        self.holding, self.until = False, -99.0
        return person.card
