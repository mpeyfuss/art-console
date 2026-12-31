"""Run with the game's Python and pygame, as described in the README."""

import json
import runpy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

try:
    import pygame
except ImportError:
    pygame = None

ROOT = Path(__file__).resolve().parents[1]
FRAME = 1 / 60


@unittest.skipUnless(pygame, "Run with pygame to test Swing")
class SwingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.module = runpy.run_path(str(ROOT / "games/swing/swing.pygame"))
        pygame.font.init()

    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.file = folder / "saves/pygame/swing.save.json"
        self.enterContext(patch.dict(self.module["Game"].__init__.__globals__, SAVE=self.file))
        self.library = self.module["Library"](folder)
        self.screen = pygame.Surface((720, 480))
        self.game = self.module["Game"](self.screen, self.library)

    def fly(self, pins):
        """Play until that many pins, then into an edge."""
        game, pilot = self.game, self.module["pilot"]
        game.run = self.module["Run"](4)
        while game.state == "fly":
            game.update(FRAME, pilot(game.run) if game.run.score < pins else False)
        self.assertEqual(game.run.score, pins)

    def test_a_run_and_its_screens(self):
        game = self.game
        game.draw()
        game.press(pygame.K_a)
        game.draw()
        self.fly(5)
        game.draw()
        self.assertEqual(json.loads(self.file.read_text()), {"best": 5})
        game.press(pygame.K_a)  # still mashing A when it crashes
        self.assertEqual(game.state, "crash")
        while game.state == "crash":
            game.update(0.05, False)
        self.assertTrue(game.record)
        game.draw()
        game.press(pygame.K_x)
        game.draw()
        clean = pygame.transform.smoothscale(game.run.paper, self.screen.get_size())
        self.assertEqual(pygame.image.tobytes(clean, "RGB"), pygame.image.tobytes(self.screen, "RGB"))
        game.press(pygame.K_b)
        game.press(pygame.K_a)
        self.fly(2)
        self.assertFalse(game.record)
        self.assertEqual(self.module["read_best"](), 5)
        self.assertFalse(self.library.root.exists())

    def hook(self):
        """Fly until there's a pin to hook, and hook it as it goes by."""
        run = self.module["Run"](4)
        while not run.pin:
            run.advance(FRAME, self.module["pilot"](run))
            self.assertFalse(run.over)
        return run, run.pin

    def test_a_tap_does_not_score(self):
        run, first = self.hook()
        run.advance(FRAME, True)
        run.advance(FRAME, False)
        self.assertIsNone(run.pin)
        self.assertEqual(run.score, 0)
        self.assertIn(first, run.pins)

    def test_a_pin_wears_out_and_needs_a_new_press(self):
        run, first = self.hook()
        while first in run.pins:
            run.advance(FRAME, True)
            self.assertFalse(run.over)
        self.assertEqual((run.score, len(run.pins)), (1, self.module["PINS"]))
        while not run.over:
            run.advance(FRAME, True)
            self.assertIsNone(run.pin)

    def test_same_flight_at_any_frame_rate(self):
        ends = []
        for step in (1, 7):
            run = self.module["Run"](4)
            for held, pixels in ((False, 140), (True, 210), (False, 35)):
                for _ in range(pixels // step):
                    # In whole pixels, whatever the speed is by now
                    run.fraction = 0.5
                    run.advance(step / run.speed, held)
            ends.append((run.length, round(run.pos.x, 6), round(run.pos.y, 6)))
        self.assertEqual(*ends)

    def test_pause(self):
        game = self.game
        game.press(pygame.K_a)
        game.update(FRAME, True)
        self.assertFalse(game.run.held)  # the press that started it isn't a hook
        game.run = self.module["Run"](4)
        game.update(FRAME, False)
        while not game.run.pin:
            game.update(FRAME, True)
            self.assertEqual(game.state, "fly")
        pin = game.run.pin
        game.press(pygame.K_b)
        game.draw()
        length = game.run.length
        game.update(1, False)
        self.assertEqual(game.run.length, length)
        game.press(pygame.K_a)
        game.update(FRAME, True)
        self.assertIs(game.run.pin, pin)
        game.press(pygame.K_b)
        game.press(pygame.K_b)
        self.assertEqual(game.state, "result")

    def test_save_and_retry(self):
        game = self.game
        game.press(pygame.K_a)
        self.fly(1)
        while game.state == "crash":
            game.update(0.05, False)
        with patch.object(self.library, "write", side_effect=OSError("disk full")), patch("builtins.print"):
            game.press(pygame.K_y)
        self.assertTrue(game.error)
        game.draw()
        self.assertFalse(list(self.library.root.glob("*.png")))
        game.press(pygame.K_y)
        game.press(pygame.K_y)
        game.draw()
        self.assertEqual([w["title"] for w in self.library.works()], ["Swing #0001"])
        saved = pygame.image.load(str(self.library.root / "swing-0001.png"))
        self.assertEqual(saved.get_size(), (1440, 960))

    def test_unreadable_score(self):
        self.file.parent.mkdir(parents=True)
        for text in ("", "[]", '{"best": null}'):
            self.file.write_text(text)
            self.assertEqual(self.module["read_best"](), 0)

    def test_clear_scores_on_the_owner_page(self):
        import server

        self.module["write_best"](7)
        server.reset(self.library, server.Menu(False), "scores")
        self.assertFalse(self.file.exists())


if __name__ == "__main__":
    unittest.main()
