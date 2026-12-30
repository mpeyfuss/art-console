"""Run with python -m unittest discover -s tests in the project environment."""

import gzip
import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import console
import make_card


class ConsoleTests(unittest.IsolatedAsyncioTestCase):
    async def test_mode_controls_build_and_write(self):
        with patch.object(console, "cable", return_value=""), patch.object(console.TerminalPane, "run") as run:
            app = console.Console()
            async with app.run_test() as pilot:
                options = app.query_one(console.OptionList)
                for mode, flag in (("production", "ART_RELEASE=1"), ("development", "-u ART_RELEASE")):
                    self.assertIn(mode.title(), str(app.query_one("#name").content))
                    for name, command in (
                        ("Write a card", f"tools/make_card.py --mode {mode}"),
                        ("Art Console OS", f"env {flag} ../art-console-os/docker/build.sh"),
                    ):
                        key = next(k for k, task in app.tasks.items() if task.name == name)
                        options.highlighted = options.get_option_index(key)
                        await pilot.pause()
                        self.assertEqual(app.query_one("#command").content, command)
                        await pilot.press("enter")
                        run.assert_called_with([command], "")
                        await pilot.press("m")
                        self.assertEqual(app.production, mode == "production")
                        app.lock(False)
                        await pilot.press("escape")
                    if app.production:
                        await pilot.press("m")
            self.assertTrue(console.Console().production)


class WriteTests(unittest.TestCase):
    def test_stream_to_simulated_disk(self):
        payload = b"x" * (make_card.CHUNK + 1)
        with (
            tempfile.TemporaryFile() as packed,
            patch("builtins.print"),
            patch.object(make_card.subprocess, "run") as run,
            patch.object(make_card.subprocess, "Popen") as popen,
        ):
            packed.write(gzip.compress(payload))
            packed.seek(0)
            dd = popen.return_value
            dd.wait.return_value = 0
            dd.stderr.read.return_value = b""
            make_card.write(packed, "diskTEST", sudo=())
            run.assert_called_once_with(["diskutil", "unmountDisk", "diskTEST"], check=True, capture_output=True)
            self.assertIn("of=/dev/rdiskTEST", popen.call_args.args[0])
            self.assertEqual(b"".join(call.args[0] for call in dd.stdin.write.call_args_list), payload + bytes(511))
            dd.stdin.close.assert_called_once()


class ImageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.object(make_card, "SYSTEM", Path(tmp.name)))
        self.enterContext(patch.object(sys, "platform", "darwin"))
        self.choose = self.enterContext(patch.object(make_card, "choose", return_value={"DeviceIdentifier": "test"}))
        self.write = self.enterContext(patch.object(make_card, "write"))
        self.enterContext(patch.object(make_card, "eject"))
        self.enterContext(patch("builtins.print"))
        self.out = Path(tmp.name) / "out"
        self.out.mkdir()

    def image(self, name, release):
        image = self.out / f"{name}.img.gz"
        image.write_bytes(name.encode())
        info = {"release": release, "sha256": hashlib.sha256(image.read_bytes()).hexdigest()}
        (self.out / f"{name}.json").write_text(json.dumps(info))
        return image

    def flash(self, *args):
        with patch.object(sys, "argv", ["make_card.py", *args]):
            make_card.main()

    def test_image_selection(self):
        production = self.image("art-console-sdcard-release", True)
        development = self.image("art-console-sdcard", False)
        for mode, expected in (("production", production), ("development", development)):
            with self.subTest(mode=mode):
                self.write.side_effect = lambda f, disk: self.assertEqual(f.read(), expected.read_bytes())
                self.flash("--mode", mode)
                self.assertEqual(self.write.call_args.args[1], "test")
        self.flash()  # standalone default remains development

    def test_no_fallback_or_wrong_metadata(self):
        self.image("art-console-sdcard", False)
        with self.assertRaises(SystemExit):
            self.flash("--mode", "production")
        for release in (False, "true", 1, None):
            self.image("art-console-sdcard-release", release)
            with self.assertRaises(SystemExit):
                self.flash("--mode", "production")
        image = self.image("art-console-sdcard-release", True)
        image.write_bytes(b"changed")
        with self.assertRaises(SystemExit):
            self.flash("--mode", "production")
        (self.out / "art-console-sdcard-release.json").unlink()
        with self.assertRaises(SystemExit):
            self.flash("--mode", "production")
        self.choose.assert_not_called()
        self.write.assert_not_called()

    def test_rebuild_while_choosing_preserves_verified_image(self):
        image = self.image("art-console-sdcard-release", True)
        original = image.read_bytes()

        def replace_image():
            new = self.out / "replacement"
            new.write_bytes(b"changed")
            os.replace(new, image)
            return {"DeviceIdentifier": "test"}

        self.choose.side_effect = replace_image
        self.write.side_effect = lambda f, disk: self.assertEqual(f.read(), original)
        self.flash("--mode", "production")
        self.write.assert_called_once()
