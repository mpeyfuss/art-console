"""Run with the game's Python and pygame, as described in the README."""

import runpy
import tempfile
import unittest
from collections import defaultdict
from pathlib import Path
from unittest.mock import patch

try:
    import pygame
except ImportError:
    pygame = None

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(pygame, "Run with pygame to test One Line")
class OneLineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.module = runpy.run_path(str(ROOT / "games/one-line/one line.pygame"))
        pygame.font.init()

    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.library = self.module["Library"](Path(folder))
        self.screen = pygame.Surface((720, 480))
        self.game = self.module["Game"](self.screen, self.library)

    def test_all_pens_and_clean_preview(self):
        game = self.game
        for mode in range(5):
            with self.subTest(mode=mode):
                game.mode = mode
                game.draw()
                game.press(pygame.K_a)
                keys = defaultdict(int)
                for _ in range(40):
                    game.update(0.05, keys)
                self.assertEqual(game.drawing.dots, 1)
                keys[pygame.K_RIGHT] = True
                for _ in range(10):
                    game.update(0.05, keys)
                self.assertEqual(game.drawing.turns, 1)
                game.draw()
                game.press(pygame.K_b)
                game.draw()
                game.press(pygame.K_x)
                game.draw()
                paper = game.drawing.brush.paper
                clean = pygame.transform.smoothscale(paper, self.screen.get_size())
                self.assertEqual(pygame.image.tobytes(clean, "RGB"), pygame.image.tobytes(self.screen, "RGB"))
                game.press(pygame.K_b)
                game.press(pygame.K_y)
                self.assertEqual(game.state, "draw")
                game.press(pygame.K_b)
                game.press(pygame.K_b)
                self.assertEqual(game.state, "discard")
                game.press(pygame.K_a)
                self.assertEqual(game.state, "menu")
        self.assertFalse(self.library.root.exists())

    def test_ink_and_boundaries(self):
        self.game.start()
        d = self.game.drawing
        d.pos.update(703, 240)
        d.direction.update(1, 0)
        d.target.update(500, 240)
        d.advance(1, 0, False)
        self.assertLess(d.direction.x, 0)
        self.assertEqual(d.ink, self.module["CAPACITY"] - self.module["SPEED"])
        d.ink = 300
        d.advance(1, 0, False)
        self.assertEqual(d.ink, 300 + self.module["REFILL"] - self.module["SPEED"])
        self.assertEqual(d.dots, 1)
        d.ink = 2
        self.game.update(0.05, defaultdict(int))
        self.assertEqual(d.ink, 0)
        self.game.press(pygame.K_y)
        self.assertEqual(self.game.state, "proof")

    def test_save_alongside_uploads_and_retry(self):
        root = self.library.root
        root.mkdir(parents=True)
        file = root / "gamelist.xml"
        file.write_text("<gameList><game><path>./add-your-art.png</path></game></gameList>")
        game = self.game
        game.start()
        game.drawing.advance(1, 1, True)
        game.press(pygame.K_b)
        with patch.object(self.library, "write", side_effect=OSError("disk full")), patch("builtins.print"):
            game.press(pygame.K_a)
        self.assertTrue(game.error)
        self.assertFalse(list(root.glob("one-line-*.png")))
        game.press(pygame.K_a)
        self.assertTrue(game.saved)
        self.assertEqual(len(self.library.read()), 1)
        image = root / "one-line-0001.png"
        self.assertTrue(image.read_bytes().startswith(b"\x89PNG"))
        saved = pygame.image.load(str(image))
        self.assertEqual(saved.get_size(), (1440, 960))
        self.assertEqual(pygame.image.tobytes(saved, "RGB"), pygame.image.tobytes(game.drawing.brush.paper, "RGB"))
        self.library.edit(image.name, "First print", "Me", "2026")
        token = "a" * 16
        folder = self.library.upload_folder(token)
        folder.mkdir(parents=True)
        (folder / "work.png").write_bytes(image.read_bytes())
        self.library.add(token, "Other art", "", "", "")
        game.press(pygame.K_a)
        game.drawing.advance(1, -1, False)
        game.press(pygame.K_b)
        game.press(pygame.K_a)
        self.assertEqual([w["title"] for w in self.library.works()], ["First print", "Other art", "One Line #0002"])

    def test_broken_list_is_preserved(self):
        self.library.root.mkdir(parents=True)
        file = self.library.root / "gamelist.xml"
        file.write_text("<gameList>")
        self.game.start()
        self.game.press(pygame.K_b)
        with patch("builtins.print"):
            self.game.press(pygame.K_a)
        self.assertTrue(self.game.error)
        self.assertEqual(file.read_text(), "<gameList>")
        self.assertFalse(list(self.library.root.glob("one-line-*.png")))
