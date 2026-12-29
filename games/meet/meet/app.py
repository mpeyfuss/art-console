"""meet: shake hands with someone else's console, and keep their picture.

The menu has an entry for each of the .pygame files in the folder above, and they all run this.
The console turns the buttons into key presses (keys.py in art-console-os), so the same keys work on
a computer. pfp.py draws the pictures, handshake.py has the rules, and air.py is the Bluetooth. On
the console, the fonts are in this folder.
"""

import json
import os
import random
import secrets
import time
from array import array
from datetime import date
from pathlib import Path

import pygame

DATA = Path(__file__).resolve().parent
FONTS = next(p for p in (DATA / "fonts", DATA.parents[2] / "fonts") if p.is_dir())
SAVES = Path("/userdata/saves/pygame")
# MEET_SAVE lets a second copy on the same computer be someone else.
SAVE = Path(os.environ.get("MEET_SAVE") or (SAVES if Path("/userdata/saves").is_dir() else DATA.parent) / "meet.save.json")

import cover
import hands
import pfp
from air import open_air
from handshake import LETTERS, NAME_LENGTH, Card, Handshake, clean, pack

SIZE = (720, 480)
PAPER, INK, HIGHLIGHT = (255, 255, 255), (0, 0, 0), (255, 229, 0)
SHEET = pygame.Rect(8, 8, 704, 464)
BAR = pygame.Rect(10, 412, 700, 58)
SPLIT = 410  # the line between the picture and the list
PANEL = pygame.Rect(412, 10, 298, 400)
FIRST, ROW = 40, 36  # the name's row is a little taller than the traits'

YOU, THEM = pygame.Rect(10, 10, 349, 288), pygame.Rect(361, 10, 349, 288)
STRIP = pygame.Rect(10, 300, 700, 110)  # where the hands meet
SHAKE = 1.7  # seconds of shaking before the news

COLUMNS = 6
DONE = len(LETTERS)  # the last cell, two wide

ACROSS, DOWN = 6, 3  # friends to a page, leaving room for a ten-letter name under each
MOVES = {pygame.K_LEFT: (-1, 0), pygame.K_RIGHT: (1, 0), pygame.K_UP: (0, -1), pygame.K_DOWN: (0, 1)}


class Sounds:
    """A few short tones, made here so there are no sound files."""

    def __init__(self):
        self.on = False
        try:
            pygame.mixer.init(22050, -16, 1, 512, allowedchanges=0)
        except pygame.error:
            return
        self.on = True
        self.near = self.tone([(520, 0.05), (660, 0.07)])
        self.asked = self.tone([(780, 0.05), (780, 0.05)])
        self.shake = self.tone([(440, 0.08), (554, 0.08), (660, 0.08), (554, 0.08), (660, 0.08), (880, 0.3)])

    @staticmethod
    def tone(notes):
        out = array("h")
        for hz, seconds in notes:
            n = int(22050 * seconds)
            for i in range(n):
                out.append(int((1 if (i * hz / 22050) % 1 < 0.5 else -1) * 3200 * (1 - i / n)))
        return pygame.mixer.Sound(buffer=out)

    def play(self, name):
        if self.on:
            getattr(self, name).play()


def draw_button(letter, font):
    """A letter in a circle, 28 pixels across. font is its file.

    Centered by the letter's own shape, because fonts leave uneven room around it, and drawn four
    times as big, so it can sit between pixels.
    """
    big = pygame.Surface((112, 112), pygame.SRCALPHA)
    big.fill((*INK, 0))
    pygame.draw.circle(big, INK, (56, 56), 56, 8)
    img = pygame.font.Font(str(font), 68).render(letter, True, INK)
    shape = img.get_bounding_rect()
    big.blit(img, (56 - shape.w / 2 - shape.x, 56 - shape.h / 2 - shape.y))
    return pygame.transform.smoothscale(big, (28, 28))


class Meet:
    def __init__(self, screen, rng=random, air=open_air, start="meeting"):
        self.screen, self.rng = screen, rng
        self.fonts, self.pictures = {}, {}
        self.buttons = {}
        self.sounds = Sounds()
        self.open_air, self.air, self.shook = air, None, None
        first = not self.load()
        if first:
            self.store()
        self.past = []
        self.row = 0  # 0 is the name, then the traits
        self.letter, self.friend, self.t = 0, 0, 0.0
        self.parting = False  # asking whether to remove a friend
        self.reach = [0.0, 0.0]  # how far each hand is out, 0 to 1
        self.running = True
        self.start = start  # leaving the picture maker goes back to where you came from
        self.go("making" if first else start)

    def load(self):
        """Read the save, keeping whatever in it makes sense. False if there isn't one."""
        self.name, self.code, self.id, self.friends = "", pfp.shuffle(self.rng), 0, []
        try:
            saved = json.loads(SAVE.read_text(encoding="utf-8"))
            if not isinstance(saved, dict):
                raise ValueError("not a save")
        except FileNotFoundError:
            saved = None
        except (OSError, ValueError) as error:
            print(f"Couldn't read the save, so it's kept as {SAVE.name}.broken: {error}", flush=True)
            try:
                os.replace(SAVE, SAVE.with_name(SAVE.name + ".broken"))
            except OSError:
                pass
            saved = None
        whole = lambda n: isinstance(n, int) and 0 < n < 1 << 32
        if saved:
            self.name = clean(saved.get("name", ""))
            self.code = saved["code"] if whole(saved.get("code")) else self.code
            self.id = saved["id"] if whole(saved.get("id")) else 0
            for f in saved.get("friends") or []:
                if isinstance(f, dict) and whole(f.get("id")) and whole(f.get("code")):
                    times = f["times"] if whole(f.get("times")) else 1
                    self.friends.append({**f, "name": clean(f.get("name", "")), "times": times})
        # Says which console this is. Made up, so it means nothing anywhere else.
        self.id = self.id or secrets.randbelow((1 << 32) - 1) + 1
        return saved is not None

    def store(self):
        try:
            SAVE.parent.mkdir(parents=True, exist_ok=True)
            part = SAVE.with_name(SAVE.name + ".part")
            with open(part, "w", encoding="utf-8") as f:
                json.dump({"name": self.name, "code": self.code, "id": self.id, "friends": self.friends}, f)
                f.flush()
                os.fsync(f.fileno())
            os.replace(part, SAVE)
        except OSError as error:
            print(f"Couldn't save: {error}", flush=True)

    def go(self, scene):
        self.scene, self.t = scene, 0.0
        # Only broadcast while meeting people.
        if scene in ("meeting", "met"):
            if self.air is None:
                self.air, self.shake = self.open_air(), Handshake(self.id)
                self.facing = self.asking = None
        elif self.air:
            self.close()

    def close(self):
        if self.air:
            self.air.close()
            self.air = None

    # -- meeting

    def update(self, dt, now):
        self.t += dt
        if not self.air:
            return
        for card, rssi in self.air.hear():
            if card.id == self.id:  # a copied memory card. Become someone else; the friends stay.
                self.id = secrets.randbelow((1 << 32) - 1) + 1
                self.store()
                self.shake = Handshake(self.id)
                break
            self.shake.hear(card, rssi, now)
        if self.scene == "meeting":
            card = self.shake.update(now)
            if card:
                self.befriend(card)
            else:
                self.notice(now)
        self.air.say(pack(Card(self.id, self.shake.peer(now), self.code, self.name, self.shake.offers)))
        # Hands move toward where they should be.
        both = self.scene == "met"
        out = (both or self.shake.offering(now), both or self.shake.wanted(now))
        for i in (0, 1):
            step = dt * (6 if out[i] else 3)
            self.reach[i] = min(1.0, self.reach[i] + step) if out[i] else max(0.0, self.reach[i] - step)

    def notice(self, now):
        """Sounds for someone arriving, or holding out their hand."""
        facing, asking = self.shake.target, self.shake.wanted(now)
        if facing and facing != self.facing:
            self.sounds.play("near")
        elif asking and not self.asking:
            self.sounds.play("asked")
        self.facing, self.asking = facing, asking

    def befriend(self, card):
        today = date.today().isoformat()
        friend = next((f for f in self.friends if f["id"] == card.id), None)
        if friend is None:
            friend = {"id": card.id, "times": 0, "first": today}
            self.friends.insert(0, friend)
        friend.update(name=card.name, code=card.code, times=friend["times"] + 1, last=today)
        self.store()
        self.shook = card
        self.sounds.play("shake")
        self.go("met")

    # -- input

    def press(self, key):
        if self.scene in ("making", "typing"):
            self.t = 0.0  # keep the cursor lit while it moves
        getattr(self, "press_" + self.scene)(key)

    def lift(self, key):
        if key == pygame.K_a and self.air:
            self.shake.release()

    def press_meeting(self, key):
        if key == pygame.K_a:
            self.shake.press(time.monotonic())
        elif key in (pygame.K_LEFT, pygame.K_RIGHT):
            self.shake.turn(MOVES[key][0])
        elif key == pygame.K_y and self.friends:
            self.friend = 0
            self.go("friends")
        elif key in (pygame.K_b, pygame.K_ESCAPE):
            self.running = False

    def press_met(self, key):
        # Not while the hands are still shaking: the button that did it may still be bouncing.
        if self.t > SHAKE + 0.4 and key in (pygame.K_a, pygame.K_b, pygame.K_ESCAPE):
            self.go("meeting")

    def press_friends(self, key):
        if self.parting:
            if key in (pygame.K_a, pygame.K_b, pygame.K_ESCAPE):
                self.parting = False
                if key == pygame.K_a:
                    del self.friends[self.friend]
                    self.store()
                    self.friend = max(0, min(self.friend, len(self.friends) - 1))
                    if not self.friends:
                        self.go("meeting")
            return
        if key in MOVES:
            to = self.friend + MOVES[key][0] + MOVES[key][1] * ACROSS
            if 0 <= to < len(self.friends):
                self.friend = to
            elif MOVES[key][1] > 0 and self.friend // ACROSS < (len(self.friends) - 1) // ACROSS:
                self.friend = len(self.friends) - 1  # the row below is shorter
        elif key == pygame.K_x:
            self.parting = True
        elif key in (pygame.K_b, pygame.K_y, pygame.K_ESCAPE):
            self.go("meeting")

    def press_making(self, key):
        dx, dy = MOVES.get(key, (0, 0))
        if dy:
            self.row = (self.row + dy) % (len(pfp.TRAITS) + 1)
        elif self.row == 0 and key == pygame.K_a:
            self.letter = DONE if self.name else 0
            self.go("typing")
        elif self.row and (dx or key == pygame.K_a):
            trait, _, _, names = pfp.TRAITS[self.row - 1]
            traits = pfp.unpack(self.code)
            traits[trait] = (traits[trait] + (dx or 1)) % len(names)
            self.code = pfp.pack(traits)
            self.store()
        elif key == pygame.K_x:
            self.past = [*self.past[-49:], self.code]
            self.code = pfp.shuffle(self.rng)
            self.store()
        elif key == pygame.K_y and self.past:
            self.code = self.past.pop()
            self.store()
        elif key in (pygame.K_b, pygame.K_ESCAPE):
            if self.start == "making":
                self.running = False
            else:  # the first time someone opens Shake hands
                self.go("meeting")

    def press_typing(self, key):
        if key in MOVES:
            self.letter = self.move(*MOVES[key])
        elif key == pygame.K_b:
            if self.name:
                self.name = self.name[:-1]
            else:
                self.store()
                self.go("making")
        elif key in (pygame.K_RETURN, pygame.K_ESCAPE) or (key == pygame.K_a and self.letter == DONE):
            self.name = " ".join(self.name.split())
            self.store()
            self.go("making")
        elif key == pygame.K_a and len(self.name) < NAME_LENGTH:
            self.name += LETTERS[self.letter]
            if len(self.name) == NAME_LENGTH:
                self.letter = DONE

    def move(self, dx, dy):
        """Where the cursor goes on the letter grid. Edges wrap; Done covers the last two cells."""
        rows = (len(LETTERS) + 2) // COLUMNS
        x, y = self.letter % COLUMNS, self.letter // COLUMNS
        if self.letter == DONE and dx > 0:
            x += 1
        x, y = (x + dx) % COLUMNS, (y + dy) % rows
        return min(y * COLUMNS + x, DONE)

    # -- drawing

    def text(self, text, face, px, pos, color=INK, anchor="topleft"):
        if (face, px) not in self.fonts:
            self.fonts[face, px] = pygame.font.Font(str(FONTS / f"{face}.ttf"), px)
        img = self.fonts[face, px].render(text, True, color)
        rect = img.get_rect(**{anchor: pos})
        self.screen.blit(img, rect)
        return rect

    def width(self, text, face, px):
        return self.text(text, face, px, (0, -200)).w

    def picture(self, code, size, wide=False, flip=False):
        """A picture enlarged by a whole number. wide carries its edges on to fill a meeting panel."""
        key = (code, size, wide, flip)
        if key not in self.pictures:
            if len(self.pictures) > 80:
                self.pictures.clear()
            img = pygame.image.frombuffer(pfp.draw(code), (pfp.SIZE, pfp.SIZE), "RGB")
            if wide:
                cell, more = pfp.DOTS, 3
                panel = pygame.Surface((pfp.SIZE + 2 * more * cell, pfp.SIZE))
                panel.blit(img, (more * cell, 0))
                for i in range(more):
                    panel.blit(img, (i * cell, 0), (0, 0, cell, pfp.SIZE))
                    panel.blit(img, (pfp.SIZE + (more + i) * cell, 0), (pfp.SIZE - cell, 0, cell, pfp.SIZE))
                img = panel
            img = pygame.transform.scale(img, (img.get_width() * size, img.get_height() * size))
            self.pictures[key] = pygame.transform.flip(img, True, False) if flip else img
        return self.pictures[key]

    def hand(self, code, grip, flip):
        key = (code, "grip" if grip else "reach", flip)
        if key not in self.pictures:
            self.pictures[key] = hands.draw(code, grip, flip).convert_alpha()
        return self.pictures[key]

    def rule(self, x, y, w, h):
        pygame.draw.rect(self.screen, INK, (x, y, w, h))

    def button(self, letter, x, label, side="left"):
        """A button and what it does. x is the outer edge."""
        y, way = BAR.centery, 1 if side == "left" else -1
        if letter not in self.buttons:
            self.buttons[letter] = draw_button(letter, FONTS / "HostGrotesk-SemiBold.ttf")
        self.screen.blit(self.buttons[letter], (x + way * 14 - 14, y - 14))
        self.text(label, "HostGrotesk-SemiBold", 24, (x + way * 38, y), anchor="mid" + side)

    def draw(self):
        self.screen.fill(PAPER)
        getattr(self, "draw_" + self.scene)()
        pygame.draw.rect(self.screen, INK, SHEET, 2)
        self.rule(8, 410, 704, 2)

    def draw_panel(self, box, code, name, right=False, smile=False):
        if smile:
            traits = pfp.unpack(code)
            if traits["mouth"] in (0, 1, 5):
                code = pfp.pack({**traits, "mouth": 2})
        img = self.picture(code, 3, wide=True, flip=right)
        self.screen.blit(img, box, ((img.get_width() - box.w) // 2, 0, *box.size))
        if name:
            w = self.width(name, "GeistMono-Regular", 22) + 22
            tag = pygame.Rect(box.right - w if right else box.x, box.bottom - 36, w, 36)
            pygame.draw.rect(self.screen, PAPER, tag)
            self.rule(tag.x - 2 if right else tag.x, tag.y - 2, w + 2, 2)
            self.rule(tag.x - 2 if right else tag.right, tag.y - 2, 2, 38)
            self.text(name.replace(" ", "\u00a0"), "GeistMono-Regular", 22, tag.center, anchor="center")

    def draw_hands(self, theirs, grip=0, shift=0):
        """Your hand from the left, theirs from the right. Returns the gap between the fingertips."""
        ease = lambda k: k * k * (3 - 2 * k)
        self.screen.set_clip(STRIP)
        y = STRIP.y + 7
        mine, other = 178 + round(ease(self.reach[0]) * 160), 542 - round(ease(self.reach[1]) * 160)
        if grip:
            mine, other = 360 + 52, 360 - 52
        if theirs is not None:
            img = self.hand(theirs, False, True)
            self.screen.blit(img, (other, y + shift))
        img = self.hand(self.code, bool(grip), False)
        self.screen.blit(img, (mine - img.get_width(), y + shift))
        self.screen.set_clip(None)
        return mine, other

    def say(self, words, box, face="HostGrotesk-SemiBold", px=22):
        """Text in the middle of a space, on as many lines as it takes."""
        lines = [""]
        for word in words.split():
            trial = (lines[-1] + " " + word).strip()
            if lines[-1] and self.width(trial, face, px) > box.w:
                lines.append(word)
            else:
                lines[-1] = trial
        step = round(px * 1.25)
        for i, line in enumerate(lines):
            y = box.centery + round((i - (len(lines) - 1) / 2) * step)
            self.text(line, face, px, (box.centerx, y), anchor="center")

    def draw_meeting(self):
        now = time.monotonic()
        person = self.shake.people.get(self.shake.target)
        self.draw_panel(YOU, self.code, self.name)
        self.rule(359, 8, 2, 292)
        self.rule(8, 298, 704, 2)
        if person:
            card = person.card
            self.draw_panel(THEM, card.code, card.name or "no name", right=True)
            if len(self.shake.people) > 1:
                self.arrow(THEM.x + 12, THEM.y + 24, -1, 14)
                self.arrow(THEM.right - 12, THEM.y + 24, 1, 14)
            offering, wanted = self.shake.offering(now), self.shake.wanted(now)
            if wanted and not offering:
                pygame.draw.rect(self.screen, HIGHLIGHT, STRIP)
            left, right = self.draw_hands(card.code)
            name = card.name or "them"
            words = f"Waiting for {name}" if offering else "Hold A to shake back" if wanted else "Hold A to shake hands"
            if right - left > 120:
                self.say(words, pygame.Rect(left + 8, STRIP.y, right - left - 16, STRIP.h))
        else:
            self.draw_hands(None)
            x = THEM.x + 24
            if self.air.problem:
                self.say(self.air.problem, THEM.inflate(-48, 0), px=26)
            else:
                end = self.text("> looking", "GeistMono-Regular", 26, (x, THEM.y + 118), anchor="midleft").right
                if self.t % 1 < 0.6:
                    pygame.draw.rect(self.screen, INK, (end + 3, THEM.y + 104, 15, 28))
                self.text("Open Meet on another", "HostGrotesk-Regular", 21, (x, THEM.y + 152))
                self.text("console and bring it close.", "HostGrotesk-Regular", 21, (x, THEM.y + 179))
        self.button("B", 22, "Quit")
        if self.friends:
            self.button("Y", 142, f"Friends {len(self.friends)}")
        if person:
            self.button("A", 698, "Shake", "right")

    def draw_met(self):
        card, shaking = self.shook, self.t < SHAKE
        self.draw_panel(YOU, self.code, self.name, smile=True)
        self.draw_panel(THEM, card.code, card.name or "no name", right=True, smile=True)
        self.rule(359, 8, 2, 292)
        self.rule(8, 298, 704, 2)
        pygame.draw.rect(self.screen, HIGHLIGHT, STRIP)
        beat = (0, -8, 0, 8)[int(self.t * 11) % 4] if shaking else 0
        self.draw_hands(card.code, grip=1, shift=beat)
        if not shaking:
            friend = next(f for f in self.friends if f["id"] == card.id)
            times = friend["times"]
            news = "You're friends now" if times == 1 else f"You've met {times} times"
            self.text(news, "HostGrotesk-SemiBold", 24, (22, BAR.centery), anchor="midleft")
            self.button("A", 698, "Done", "right")

    def draw_friends(self):
        page = self.friend // (ACROSS * DOWN)
        start = page * ACROSS * DOWN
        for i, friend in enumerate(self.friends[start : start + ACROSS * DOWN]):
            col, row = i % ACROSS, i // ACROSS
            x, y = 10 + 700 * col // ACROSS, 10 + 400 * row // DOWN
            cell = pygame.Rect(x, y, 10 + 700 * (col + 1) // ACROSS - x, 10 + 400 * (row + 1) // DOWN - y)
            if start + i == self.friend:
                pygame.draw.rect(self.screen, HIGHLIGHT, cell)
            frame = pygame.Rect(0, 0, pfp.SIZE + 4, pfp.SIZE + 4)
            frame.midtop = (cell.centerx, cell.y + 4)
            pygame.draw.rect(self.screen, INK, frame)
            self.screen.blit(self.picture(friend["code"], 1), (frame.x + 2, frame.y + 2))
            name = (friend["name"] or "no name").replace(" ", "\u00a0")
            self.text(name, "GeistMono-Regular", 18, (cell.centerx, (frame.bottom + cell.bottom) // 2), anchor="center")
        friend = self.friends[self.friend]
        if self.parting:
            name = friend["name"] or "no name"
            self.button("B", 22, "Keep")
            self.text(f"Remove {name}?", "HostGrotesk-SemiBold", 24, BAR.center, anchor="center")
            self.button("A", 698, "Remove", "right")
            return
        times = "Met once" if friend["times"] == 1 else f"Met {friend['times']} times"
        try:
            day = date.fromisoformat(friend["last"])
            times += f", {day:%b} {day.day}"
        except (KeyError, TypeError, ValueError):
            pass
        self.button("B", 22, "Back")
        self.button("X", 142, "Remove")
        self.text(times, "GeistMono-Regular", 18, (698, BAR.centery + 1), anchor="midright")

    def draw_you(self):
        self.screen.blit(self.picture(self.code, 4), (18, 18))
        self.rule(SPLIT, 8, 2, 402)

    def draw_name(self, y, cursor):
        x = PANEL.x + 12
        if self.name:
            x = self.text(self.name.replace(" ", "\u00a0"), "GeistMono-Regular", 24, (x, y), anchor="midleft").right
        if cursor and self.t % 1 < 0.6 and len(self.name) < NAME_LENGTH:
            pygame.draw.rect(self.screen, INK, (x + 1, y - 13, 14, 26))

    def draw_making(self):
        self.draw_you()
        x, y = PANEL.topleft
        traits = pfp.unpack(self.code)
        for i in range(len(pfp.TRAITS) + 1):
            h = ROW if i else FIRST
            if i == self.row:
                pygame.draw.rect(self.screen, HIGHLIGHT, (x, y, PANEL.w, h))
            middle = y + h // 2
            if i == 0:
                if self.name:
                    self.draw_name(middle, False)
                else:
                    self.text("Add your name", "HostGrotesk-SemiBold", 22, (x + 12, middle), anchor="midleft")
                self.rule(SPLIT, y + h - 2, 302, 2)
            else:
                trait, label, _, names = pfp.TRAITS[i - 1]
                self.text(label, "HostGrotesk-SemiBold", 20, (x + 12, middle), anchor="midleft")
                right = PANEL.right - 12
                if i == self.row:
                    self.arrow(right, middle, 1)
                value = self.text(names[traits[trait]], "GeistMono-Regular", 18, (right - 18, middle), anchor="midright")
                if i == self.row:
                    self.arrow(value.left - 18, middle, -1)
            y += h
        # The first time, B goes on to meeting people.
        self.button("B", 22, "Back" if self.start == "making" else "Done")
        self.button("X", 142, "Shuffle")
        if self.past:
            self.button("Y", 290, "Undo")
        name = "Edit name" if self.name else "Add name"
        self.button("A", 698, "Change" if self.row else name, "right")

    def arrow(self, tip, y, way, size=9):
        back, half = tip - way * size, size * 7 // 9
        if size > 9:  # over a picture
            pygame.draw.circle(self.screen, PAPER, ((tip + back) // 2, y), size + 3)
            pygame.draw.circle(self.screen, INK, ((tip + back) // 2, y), size + 3, 2)
        pygame.draw.polygon(self.screen, INK, [(tip, y), (back, y - half), (back, y + half)])

    def draw_typing(self):
        self.draw_you()
        x, y = PANEL.topleft
        self.draw_name(y + 24, True)
        self.text(f"{len(self.name)}/{NAME_LENGTH}", "GeistMono-Regular", 18, (PANEL.right - 12, y + 24), anchor="midright")
        self.rule(SPLIT, y + 48, 302, 2)
        top, rows = y + 50, (len(LETTERS) + 2) // COLUMNS
        for i in range(DONE + 1):
            # Whole pixels that still fill the panel: 298 doesn't divide by six.
            col, row = i % COLUMNS, i // COLUMNS
            left, right = PANEL.w * col // COLUMNS, PANEL.w * (col + (2 if i == DONE else 1)) // COLUMNS
            box = pygame.Rect(x + left, top + 350 * row // rows, right - left, 350 // rows)
            if i == self.letter:
                pygame.draw.rect(self.screen, HIGHLIGHT, box)
            if i == DONE:
                self.text("Done", "HostGrotesk-SemiBold", 22, box.center, anchor="center")
            elif LETTERS[i] == " ":  # a space, drawn as the usual open box
                cx, cy = box.center
                pygame.draw.lines(self.screen, INK, False, [(cx - 9, cy), (cx - 9, cy + 6), (cx + 8, cy + 6), (cx + 8, cy)], 2)
            else:
                self.text(LETTERS[i], "GeistMono-Regular", 26, box.center, anchor="center")
        self.button("B", 22, "Delete" if self.name else "Back")
        if self.letter == DONE:
            self.button("A", 698, "Done", "right")
        elif len(self.name) < NAME_LENGTH:
            self.button("A", 698, "Add", "right")


def main(start="meeting"):
    pygame.display.init()
    pygame.font.init()
    pygame.display.set_caption("meet")
    try:
        # A window on a computer, so two copies can be side by side.
        full = pygame.FULLSCREEN if Path("/userdata").is_dir() else 0
        screen = pygame.display.set_mode(SIZE, full | pygame.SCALED)
    except pygame.error:
        screen = pygame.display.set_mode(SIZE)
    pygame.mouse.set_visible(False)
    pygame.key.set_repeat(350, 110)
    clock = pygame.time.Clock()
    meet = Meet(screen, start=start)
    held = set()
    while meet.running:
        dt = min(clock.tick(30) / 1000, 0.1)
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                meet.running = False
            elif event.type == pygame.KEYUP:
                held.discard(event.key)
                meet.lift(event.key)
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_F4 and event.mod & pygame.KMOD_ALT:
                    meet.running = False
                elif event.key in MOVES or event.key not in held:  # only directions repeat
                    meet.press(event.key)
                held.add(event.key)
        meet.update(dt, time.monotonic())
        meet.draw()
        pygame.display.flip()
    meet.close()
    try:
        cover.write(meet.code)  # before leaving, so the menu finds it when it comes back
    except OSError as error:
        print(f"Couldn't update the menu's picture: {error}", flush=True)
    pygame.quit()
