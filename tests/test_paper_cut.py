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


@unittest.skipUnless(pygame, "Run with pygame to test Paper Cut")
class PaperCutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.module = runpy.run_path(str(ROOT / "games/paper-cut/paper cut.pygame"))
        pygame.font.init()

    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.file = folder / "saves/pygame/paper-cut.save.json"
        self.enterContext(patch.dict(self.module["Game"].__init__.__globals__, SAVE=self.file))
        self.library = self.module["Library"](folder)
        self.screen = pygame.Surface((720, 480))
        self.game = self.module["Game"](self.screen, self.library)

    def loop(self, folds=6):
        """A run with one small loop cut around a dot, away from the folds."""
        run = self.module["Run"](folds, 1)
        middle = self.module["MIDDLE"]
        run.direction = pygame.Vector2(1, 0).rotate(90 / folds + 90)
        run.pos = middle + pygame.Vector2(170, 0).rotate(90 / folds)
        run.sector = run.find_sector()
        # The blade goes around this point
        center = run.pos + run.direction.rotate(90) * (57.3 / self.module["TIGHT"])
        run.dots = [center, middle + (0, 200), middle - (0, 200)]
        while not run.fallen:
            run.step(self.module["TIGHT"])
            self.assertLess(run.length, 200)
        return run, center

    def test_a_loop_falls_and_scores(self):
        for folds in self.module["FOLDS"]:
            with self.subTest(folds=folds):
                run, center = self.loop(folds)
                self.assertEqual((run.score, run.pieces, len(run.dots)), (1, 2 * folds, 3))
                for copy in run.copies(center):
                    self.assertTrue(run.at(run.layers[0], copy))
                    self.assertFalse(run.at(run.layers[1], copy))
                self.assertFalse(run.at(run.layers[0], self.module["MIDDLE"]))
                self.assertIsNone(run.over)

    def test_dots_together_are_worth_more(self):
        run, center = self.loop()
        run.dots = [center, center + (3, 3), self.module["MIDDLE"] + (0, 200)]
        run.score, run.fallen = 0, []
        while not run.fallen:
            run.step(self.module["TIGHT"])
        self.assertEqual(run.score, 4)

    def test_the_table_ends_the_run(self):
        run, _ = self.loop()
        run.table.fill()
        run.safe = True  # the hole opened under the blade
        run.step(0)
        self.assertIsNone(run.over)
        run.table.clear()
        run.step(0)
        run.table.fill()
        self.assertTrue(run.risky(0, False))
        run.step(0)
        self.assertEqual(run.over, "Cut through")

    def test_a_blade_gets_blunt_and_stays_on_the_paper(self):
        run = self.module["Run"](4, 2)
        while not run.over:
            run.step(0)
            run.dots = []
            self.assertLessEqual(run.pos.distance_to(self.module["MIDDLE"]), self.module["RADIUS"] + 2)
        self.assertIn(run.over, ("Blunt blade", "Cut through"))

    def test_same_cut_at_any_frame_rate(self):
        ends = []
        for step in (1, 7):
            run = self.module["Run"](5, 4)
            for steer, tight, pixels in ((1, True, 210), (0, False, 70), (-1, False, 140)):
                for _ in range(pixels // step):
                    # In whole pixels, whatever the speed is by now
                    run.fraction = 0.5
                    run.advance(step / run.speed, steer, tight)
            ends.append((run.length, run.pieces, run.score, round(run.pos.x, 6), round(run.pos.y, 6)))
        self.assertEqual(*ends)
        self.assertEqual(ends[0][0], 420)

    def test_a_run_and_its_screens(self):
        game = self.game
        game.draw()
        game.press(pygame.K_DOWN)
        self.assertEqual(game.folds, 8)
        game.draw()
        game.press(pygame.K_a)
        game.run, _ = self.loop(8)
        game.update(FRAME, 1, True)
        self.assertTrue(game.scraps)
        game.draw()
        game.press(pygame.K_b)
        length = game.run.length
        game.update(1, 0, False)
        self.assertEqual((game.state, game.run.length), ("pause", length))
        game.draw()
        game.press(pygame.K_a)
        game.run.sharp = 1
        game.update(FRAME, 1, True)
        game.update(FRAME, 1, True)
        self.assertEqual(game.state, "crash")
        game.press(pygame.K_a)  # still holding on when it ends
        self.assertEqual(game.state, "crash")
        game.draw()
        while game.state == "crash":
            game.update(0.05, 0, False)
        self.assertTrue(game.record)
        self.assertEqual(json.loads(self.file.read_text())["best"]["8"], 1)
        self.assertEqual(self.module["read_best"](), {4: 0, 5: 0, 6: 0, 8: 1})
        game.draw()
        game.press(pygame.K_x)
        game.draw()
        self.assertEqual(pygame.image.tobytes(game.print, "RGB"), pygame.image.tobytes(self.screen, "RGB"))
        self.assertFalse(self.library.root.exists())

    def test_save_and_retry(self):
        game = self.game
        game.press(pygame.K_a)
        game.press(pygame.K_b)
        game.press(pygame.K_b)
        with patch.object(self.library, "write", side_effect=OSError("disk full")), patch("builtins.print"):
            game.press(pygame.K_y)
        self.assertTrue(game.error)
        game.draw()
        self.assertFalse(list(self.library.root.glob("*.png")))
        game.press(pygame.K_y)
        game.press(pygame.K_y)
        game.draw()
        self.assertEqual([w["title"] for w in self.library.works()], ["Paper Cut #0001"])
        saved = pygame.image.load(str(self.library.root / "paper-cut-0001.png"))
        self.assertEqual(saved.get_size(), (1440, 960))

    def test_unreadable_score(self):
        self.file.parent.mkdir(parents=True)
        for text in ("", "[]", '{"best": null}', '{"best": {"6": null}}'):
            self.file.write_text(text)
            self.assertEqual(self.module["read_best"]()[6], 0)

    def test_clear_scores_on_the_owner_page(self):
        import server

        self.module["write_best"]({6: 7})
        self.assertEqual(self.module["read_best"]()[6], 7)
        server.reset(self.library, server.Menu(False), "scores")
        self.assertFalse(self.file.exists())


if __name__ == "__main__":
    unittest.main()
