"""Profile pictures: 24x24 portraits after CryptoPunks, shaded with a terminal's dot patterns.

A picture is a code: one 32-bit number holding a choice for every trait. Two consoles with the
same code draw the same picture, so meeting someone only has to pass the code along.

Once people have traded codes, the drawing for a version can't change: their pictures would too.
To add or redraw anything after that, raise VERSION and keep drawing the old ones the old way.
"""

import random

VERSION = 1
CELLS, DOTS = 24, 4
SIZE = CELLS * DOTS  # the picture is 96x96; only enlarge it by whole numbers

BLACK, WHITE, GOLD = (0, 0, 0), (255, 255, 255), (255, 229, 0)

# id, name, bits in the code, choices. The order is the order in the code, so it can't change.
TRAITS = [
    ("skin", "Skin", 3, ["Blank", "Light", "Medium", "Deep", "Night", "Gold"]),
    ("top", "Top", 4, ["Bald", "Crop", "Mohawk", "Spikes", "Long", "Curls", "Side part", "Bun", "Beanie", "Cap", "Hood",
                       "Top hat", "Headband", "Headphones", "Crown", "Antenna"]),
    ("hair", "Hair color", 3, ["Black", "White", "Gold", "Gray", "Ash"]),
    ("eyes", "Eyes", 4, ["Open", "Brow", "Closed", "Shades", "Visor", "3D", "Patch", "Round", "Laser", "Prompt", "Crossed",
                         "Wide"]),
    ("mouth", "Mouth", 3, ["Flat", "Smirk", "Smile", "Teeth", "Smoke", "Small", "Gold tooth", "Open"]),
    ("face", "Face", 3, ["Clean", "Beard", "Stubble", "Mustache", "Goatee", "Mole", "Blush"]),
    ("jaw", "Jaw", 2, ["Round", "Narrow", "Square"]),
    ("neck", "Neck", 3, ["Bare", "Tee", "White tee", "Chain", "Collar", "Tie"]),
    ("ear", "Earring", 1, ["None", "Gold"]),
    ("back", "Background", 2, ["Gold", "White", "Black", "Static"]),
]  # fmt: skip

# How often a shuffle lands on each choice, where they shouldn't all be as likely.
ODDS = {
    "skin": [4, 4, 4, 4, 2, 1],
    "hair": [5, 2, 2, 3, 2],
    "face": [6, 2, 2, 2, 2, 1, 1],
    "ear": [3, 1],
    "back": [4, 2, 2, 1],
}


def pack(traits):
    code, at = VERSION, 4
    for key, _, bits, _ in TRAITS:
        code |= traits[key] << at
        at += bits
    return code


def unpack(code):
    """The choices in a code. Any number gives a picture, since a code can come from a stranger."""
    traits, at = {}, 4
    for key, _, bits, names in TRAITS:
        traits[key] = (code >> at & (1 << bits) - 1) % len(names)
        at += bits
    return traits


def shuffle(rng=random):
    return pack({key: rng.choices(range(len(names)), ODDS.get(key))[0] for key, _, _, names in TRAITS})


# ---------------------------------------------------------------- shading

# Which dots of a 4x4 cell are inked, from none to all.
SHADES = {
    0: (0, 0, 0, 0),
    1: (0b1000, 0, 0b0010, 0),
    2: (0b1000, 0b0010, 0b1000, 0b0010),
    4: (0b1010, 0b0101, 0b1010, 0b0101),
    6: (0b0111, 0b1101, 0b0111, 0b1101),
    8: (15, 15, 15, 15),
}

# How dark a color is, 0 to 8, or gold.
SKIN = [0, 1, 2, 4, 8, "gold"]
HAIR = [8, 0, "gold", 4, 6]
STUBBLE = [2, 4, 4, 6, 6, 4]


def fill(level):
    """(paper, ink, dots) for a darkness."""
    return (GOLD, GOLD, SHADES[0]) if level == "gold" else (WHITE, BLACK, SHADES[level])


# ---------------------------------------------------------------- the portrait


def portrait(t):
    """24 rows of 24 materials: what each cell is, before it has a color."""
    g = [["back"] * CELLS for _ in range(CELLS)]
    down = 0

    def px(x, y, m, w=1, h=1):
        for j in range(max(y + down, 0), min(y + down + h, CELLS)):
            for i in range(max(x, 0), min(x + w, CELLS)):
                g[j][i] = m

    # Neck and clothes
    px(8, 18, "ink", 7, 6)
    px(9, 18, "skin", 5, 6)
    neck = t["neck"]
    if neck in (1, 2):
        px(4, 22, "ink", 15, 2)
        px(5, 23, "cloth" if neck == 1 else "white", 13)
        px(9, 22, "skin", 5)
        px(10, 23, "skin", 3)
    elif neck == 3:
        px(9, 21, "gold")
        px(10, 22, "gold", 3)
        px(13, 21, "gold")
    elif neck == 4:
        px(6, 21, "cloth", 11, 3)
        px(11, 21, "skin", 2)
        px(12, 22, "white", 1, 2)
    elif neck == 5:
        px(4, 22, "ink", 15, 2)
        px(5, 23, "white", 13)
        px(8, 22, "white", 7)
        px(11, 22, "gold", 1, 2)

    # The head is turned a little to the right.
    down = 2
    px(7, 6, "ink", 11, 12)
    px(6, 7, "ink", 13, 10)
    px(8, 7, "skin", 9, 10)
    px(7, 8, "skin", 11, 8)
    if t["jaw"] == 1:
        px(6, 14, "back", 1, 3)
        px(7, 14, "ink", 1, 2)
        px(7, 16, "back", 1, 2)
        px(8, 16, "ink")
        px(18, 14, "back", 1, 3)
        px(17, 14, "ink", 1, 2)
        px(17, 16, "back", 1, 2)
        px(16, 16, "ink")
    elif t["jaw"] == 2:
        px(7, 16, "skin", 11)
        px(6, 16, "ink")
        px(18, 16, "ink")
    px(9, 17, "skin", 5)
    px(5, 11, "ink", 1, 3)
    px(6, 10, "ink")
    px(6, 14, "ink")
    px(6, 11, "skin", 1, 3)
    if t["ear"]:
        px(5, 14, "gold")
        px(5, 15, "gold")

    # Face
    face, mouth = t["face"], t["mouth"]
    if face == 1:
        px(7, 12, "hair", 1, 4)
        px(8, 14, "hair", 9, 3)
        px(16, 13, "hair", 2, 3)
        px(9, 17, "hair", 7, 2)
        px(10, 15, "skin", 6)
    elif face == 2:
        px(8, 14, "stubble", 9, 3)
        px(9, 17, "stubble", 5)
    elif face == 3:
        px(10, 14, "hair", 6)
        px(9, 15, "hair")
        px(16, 15, "hair")
    elif face == 4:
        px(11, 16, "hair", 4, 2)
    elif face == 5:
        px(9, 14, "mark")
    elif face == 6:
        px(8, 13, "gold", 2)
        px(16, 13, "gold", 2)
    px(13, 12, "mark", 1, 2)
    px(14, 13, "mark")

    px(11, 15, "mark", 4)
    if mouth == 1:
        px(15, 14, "mark")
    elif mouth == 2:
        px(10, 14, "mark")
        px(15, 14, "mark")
    elif mouth == 3:
        px(10, 15, "mark", 6)
        px(11, 15, "white", 1)
        px(13, 15, "white", 1)
        px(15, 15, "white", 1)
    elif mouth == 4:
        px(14, 14, "ink", 7)
        px(14, 16, "ink", 7)
        px(14, 15, "white", 6)
        px(20, 15, "gold")
        px(21, 15, "ink")
        px(21, 12, "smoke")
        px(20, 10, "smoke")
        px(21, 8, "smoke")
    elif mouth == 5:
        px(11, 15, "skin", 4)
        px(12, 15, "mark", 2)
    elif mouth == 6:
        px(13, 15, "gold")
    elif mouth == 7:
        px(11, 14, "mark", 4, 2)
        px(12, 15, "white", 2)

    # Hair and hats
    top = t["top"]
    if top == 1:
        px(7, 5, "hair", 11, 3)
        px(6, 6, "hair", 2, 4)
    elif top == 2:
        px(11, 0, "hair", 4, 7)
        px(10, 2, "hair", 1, 5)
        px(9, 4, "hair", 1, 3)
    elif top == 3:
        px(6, 5, "hair", 13, 3)
        px(5, 7, "hair", 2, 3)
        for x in range(6, 19, 3):
            px(x, 3, "hair", 1, 2)
            px(x + 1, 4, "hair")
    elif top == 4:
        px(6, 4, "hair", 12, 2)
        px(5, 5, "hair", 14, 3)
        px(4, 7, "hair", 3, 12)
        px(7, 8, "hair", 1, 5)
        px(18, 7, "hair", 2, 11)
        px(8, 8, "hair", 4)
    elif top == 5:
        px(5, 3, "hair", 14, 5)
        px(4, 4, "hair", 3, 8)
        px(18, 4, "hair", 2, 7)
        px(7, 2, "hair", 3)
        px(13, 2, "hair", 4)
        px(5, 3, "back")
        px(11, 3, "back")
        px(18, 3, "back")
        px(9, 8, "hair", 2)
        px(13, 8, "hair", 2)
    elif top == 6:
        px(6, 4, "hair", 12, 3)
        px(5, 6, "hair", 3, 4)
        px(7, 7, "hair", 7)
        px(8, 8, "hair", 3)
    elif top == 7:
        px(9, 1, "hair", 5, 3)
        px(10, 4, "hair", 3)
        px(7, 5, "hair", 11, 2)
        px(6, 6, "hair", 2, 3)
    elif top == 8:
        px(6, 3, "ink", 13, 6)
        px(7, 2, "ink", 11)
        px(7, 3, "gold", 11, 3)
        px(7, 7, "white", 11)
        for x in range(8, 18, 2):
            px(x, 7, "ink")
    elif top == 9:
        px(6, 3, "ink", 12, 5)
        px(7, 4, "gold", 10, 3)
        px(7, 7, "ink", 16)
        px(17, 6, "ink", 6)
        px(9, 5, "white", 2)
    elif top == 10:
        px(7, 3, "cloth", 11)
        px(5, 4, "cloth", 14, 2)
        px(4, 6, "cloth", 4, 16)
        px(17, 6, "cloth", 3, 16)
        px(8, 6, "cloth", 9, 2)
        px(8, 18, "cloth", 9, 4)
        px(8, 8, "ink", 9)
        px(7, 9, "ink", 1, 8)
        px(17, 9, "ink", 1, 8)
        px(8, 17, "ink", 9)
        px(10, 18, "white", 1, 3)
        px(14, 18, "white", 1, 3)
    elif top == 11:
        px(7, -2, "cloth", 11, 9)
        px(4, 7, "cloth", 17)
        px(7, 5, "gold", 11, 2)
    elif top == 12:
        px(7, 5, "hair", 11, 3)
        px(6, 6, "hair", 1, 2)
        px(6, 8, "gold", 13, 2)
        px(3, 9, "gold", 3)
        px(3, 10, "gold")
        px(4, 11, "gold")
    elif top == 13:
        px(7, 3, "cloth", 11)
        px(5, 4, "cloth", 3, 6)
        px(17, 4, "cloth", 3, 6)
        px(7, 5, "hair", 10, 3)
        px(4, 10, "ink", 4, 6)
        px(5, 11, "gold", 2, 4)
    elif top == 14:
        px(6, 3, "ink", 13, 5)
        px(7, 4, "gold", 11, 3)
        for x in (7, 12, 17):
            px(x, 2, "ink")
            px(x, 3, "gold")
        for x in (9, 14):
            px(x, 3, "back", 2)
            px(x, 4, "ink", 2)
        px(12, 5, "white")
    elif top == 15:
        px(12, 2, "ink", 1, 4)
        px(11, -1, "ink", 3, 3)
        px(12, 0, "gold")

    # Anything the head's outline doesn't already cover gets an edge of its own.
    down = 0
    around = ((1, 0), (-1, 0), (0, 1), (0, -1))

    def near(x, y, kinds):
        return any(0 <= x + i < CELLS and 0 <= y + j < CELLS and g[y + j][x + i] in kinds for i, j in around)

    every = [(x, y) for y in range(CELLS) for x in range(CELLS)]
    for x, y in [(x, y) for x, y in every if g[y][x] == "back" and near(x, y, {"skin", "stubble", "hair", "white", "gold"})]:
        g[y][x] = "ink"
    # Hair close to the skin's own shade needs a line between them.
    skin, hair = SKIN[t["skin"]], HAIR[t["hair"]]
    alike = skin == hair if "gold" in (skin, hair) else abs(skin - hair) < 3
    if alike:
        for x, y in [(x, y) for x, y in every if g[y][x] == "hair" and near(x, y, {"skin"})]:
            g[y][x] = "mark"

    # Eyes go over the hair and hats.
    down = 2
    eyes = t["eyes"]
    if eyes in (0, 1, 11):
        for x in (9, 14):
            if eyes == 11:
                px(x, 8, "mark", 3)
                px(x, 9, "white", 3, 3)
                px(x + 1, 10, "ink")
            else:
                px(x, 10, "mark", 3)
                px(x, 11, "white", 2)
                px(x + 1, 11, "ink")
                if eyes == 1:
                    px(x, 9, "mark", 3)
                    px(x, 10, "skin", 3)
    elif eyes == 2:
        for x in (9, 14):
            px(x, 11, "mark", 3)
    elif eyes == 3:
        px(6, 10, "ink", 13)
        px(8, 10, "ink", 4, 3)
        px(14, 10, "ink", 4, 3)
        px(9, 11, "white")
        px(15, 11, "white")
    elif eyes == 4:
        px(6, 9, "ink", 14, 4)
        px(8, 10, "gold", 11, 2)
        px(9, 10, "white", 2)
    elif eyes == 5:
        px(6, 9, "ink", 13, 4)
        px(8, 10, "white", 4, 2)
        px(13, 10, "gold", 5, 2)
    elif eyes == 6:
        px(6, 8, "ink", 13)
        px(13, 9, "ink", 5, 3)
        px(14, 12, "ink", 3)
        px(9, 10, "mark", 3)
        px(9, 11, "white", 2)
        px(10, 11, "ink")
    elif eyes == 7:
        px(6, 10, "ink", 3)
        for x in (8, 13):
            px(x, 9, "ink", 5, 4)
            px(x + 1, 10, "white", 3, 2)
            px(x + 2, 11, "ink")
    elif eyes == 8:
        px(8, 9, "ink", 4, 4)
        px(9, 10, "gold", 2, 2)
        px(13, 9, "ink", 11, 4)
        px(14, 10, "gold", 10, 2)
        px(14, 10, "white", 2, 2)
    elif eyes == 9:
        px(6, 8, "ink", 14, 5)
        px(8, 9, "gold")
        px(9, 10, "gold")
        px(8, 11, "gold")
        px(12, 11, "gold", 4)
    elif eyes == 10:
        for x in (9, 14):
            px(x, 9, "white", 3, 3)
            for i, j in ((0, 0), (2, 0), (1, 1), (0, 2), (2, 2)):
                px(x + i, 9 + j, "ink")
    return g


def colors(t, g):
    """What each material looks like for these choices: (paper, ink, dots)."""
    skin, hair, back = SKIN[t["skin"]], HAIR[t["hair"]], t["back"]
    black, white, gold = (WHITE, BLACK, SHADES[8]), (WHITE, WHITE, SHADES[0]), (GOLD, GOLD, SHADES[0])
    return {
        "back": [gold, white, black, (BLACK, WHITE, SHADES[1])][back],
        "ink": black,
        "cloth": black,
        "white": white,
        "gold": gold if skin != "gold" else white,
        "skin": fill(skin),
        "hair": fill(hair),
        "stubble": (GOLD if skin == "gold" else WHITE, BLACK, SHADES[STUBBLE[t["skin"]]]),
        "mark": white if skin == 8 else black,
        "smoke": white if back > 1 else black,
        "rim": white,
    }


def draw(code):
    """The picture as 96x96 RGB bytes."""
    t = unpack(code)
    g = portrait(t)
    if t["back"] > 1:
        # On black, dark shapes get a light rim instead of an outline nobody can see.
        dark = {"cloth"} | ({"hair"} if HAIR[t["hair"]] in (6, 8) else set()) | ({"skin"} if SKIN[t["skin"]] == 8 else set())
        rim = []
        for y in range(CELLS):
            for x in range(CELLS):
                here = {g[j][i] for i, j in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)) if 0 <= i < CELLS and 0 <= j < CELLS}
                if "back" in here and (g[y][x] in dark or (g[y][x] == "ink" and here & dark)):
                    rim.append((x, y))
        for x, y in rim:
            g[y][x] = "rim"
    look = colors(t, g)
    out = bytearray()
    for row in g:
        cells = [look[m] for m in row]
        for j in range(DOTS):
            for paper, ink, dots in cells:
                for bit in (8, 4, 2, 1):
                    out += bytes(ink if dots[j] & bit else paper)
    return bytes(out)
