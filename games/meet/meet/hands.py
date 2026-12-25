"""The hands in a handshake, drawn the way the pictures are: cells of terminal dots."""

import pfp
import pygame

# A right hand reaching right. # outline, o skin, c cuff. The arm carries on to the left.
REACH = [
    "...........##........",
    "..........#oo#.......",
    ".........#ooo#.......",
    "######..#oooo#####...",
    "#cccc###oooooooooo##.",
    "#cccc#oooooooooooooo#",
    "#cccc#oooooooo######.",
    "#cccc#ooooooooooooo#.",
    "#cccc#oooooooo#####..",
    "#cccc#oooooooooooo#..",
    "#cccc###ooooo#####...",
    "######..#####........",
]
# The same hand closed around another.
GRIP = [
    ".....................",
    "...........####......",
    ".........##oooo#.....",
    "######..#oooooo#.....",
    "#cccc###oooo###......",
    "#cccc#oooooooo###....",
    "#cccc#ooooooo#ooo#...",
    "#cccc#oooooooo###....",
    "#cccc#ooooooo#ooo#...",
    "#cccc###oooooo###....",
    "######..####ooo#.....",
    "...........####......",
]
CELL = 8
SIZE = (len(REACH[0]) * CELL, len(REACH) * CELL)
SLEEVE = 60  # cells of arm behind the cuff, enough to always reach the edge


def draw(code, grip=False, flip=False):
    """An arm and hand. Its hand is the last SIZE[0] pixels, or the first ones when flipped."""
    traits = pfp.unpack(code)
    skin = pfp.fill(pfp.SKIN[traits["skin"]])
    white = traits["neck"] in (2, 5)
    sleeve = (pfp.WHITE,) * 2 + (pfp.SHADES[0],) if white else (pfp.WHITE, pfp.BLACK, pfp.SHADES[8])
    cuff = (pfp.GOLD,) * 2 + (pfp.SHADES[0],) if traits["skin"] != 5 else (pfp.WHITE,) * 2 + (pfp.SHADES[0],)
    edge = (pfp.BLACK,) * 2 + (pfp.SHADES[0],)
    art = GRIP if grip else REACH
    small = pygame.Surface(((SLEEVE + len(art[0])) * 4, len(art) * 4), pygame.SRCALPHA)
    for y, line in enumerate(art):
        arm = {".": ".", "#": "#" if line.startswith("######") else "s"}[line[0]]
        for x, ch in enumerate(arm * SLEEVE + line):
            if ch == ".":
                continue
            paper, ink, dots = {"#": edge, "o": skin, "c": cuff, "s": sleeve}[ch]
            for j in range(4):
                for i in range(4):
                    small.set_at((x * 4 + i, y * 4 + j), ink if dots[j] & (8 >> i) else paper)
    big = pygame.transform.scale(small, (small.get_width() * CELL // 4, small.get_height() * CELL // 4))
    return pygame.transform.flip(big, True, False) if flip else big
