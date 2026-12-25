"""Runs on the device: list the test pages in the Web row, for debugging."""

import shlex
import shutil
import sys
from pathlib import Path

HOME = Path(sys.argv[1] if len(sys.argv) > 1 else "/userdata/system/art-browser")
MENU = Path(sys.argv[2] if len(sys.argv) > 2 else "/userdata/roms/art-web")
LOG = "/userdata/system/logs/art-browser.log"

MENU.mkdir(parents=True, exist_ok=True)
Path(LOG).unlink(missing_ok=True)
for old in [*MENU.glob("*.sh"), *MENU.glob("*.sh.keys")]:
    old.unlink()
for page in sorted((HOME / "pages").glob("*.html")):
    entry = MENU / f"{page.stem}.sh"
    entry.write_text(f"exec python3 {HOME}/open.py {shlex.quote(str(page))} >>{LOG} 2>&1\n")
    shutil.copyfile(HOME / "buttons.keys", f"{entry}.keys")
    print(f"  {entry.stem}")
