"""Runs on the device: open a web page or SVG full screen, using the browser from tools/build_browser.py.

    python3 open.py page.html [color] [query]   show it, over that background (B leaves)
    python3 open.py --setup                     one-time preparation, after unpacking
    python3 open.py --forget                    drop anything pages have saved

The browser has its own copy of every library, so it runs with its own folder as "/". The mounts
that needs belong to this process alone and disappear with it.
"""

import ctypes
import os
import re
import shutil
import struct
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent / "root"
MS_RDONLY, MS_REMOUNT, MS_BIND, MS_REC, MS_PRIVATE = 1, 32, 4096, 16384, 1 << 18
libc = ctypes.CDLL(None, use_errno=True)


def mount(source: str, target: Path, flags: int, kind: str | None = None) -> None:
    if libc.mount(os.fsencode(source), os.fsencode(target), kind and kind.encode(), ctypes.c_ulong(flags), None):
        err = ctypes.get_errno()
        raise SystemExit(f"Can't mount {source} on {target}: {os.strerror(err)}")


def enter(run: str, art: Path | None) -> None:
    os.unshare(os.CLONE_NEWNS)
    mount("none", Path("/"), MS_REC | MS_PRIVATE)
    for name in ("dev", "proc", "sys"):
        mount(f"/{name}", ROOT / name, MS_BIND | MS_REC)
    mount("tmpfs", ROOT / "tmp", 0, "tmpfs")
    mount(run, ROOT / "run", MS_BIND | MS_REC)
    if art:
        mount(str(art), ROOT / "art", MS_BIND)
        mount("none", ROOT / "art", MS_REMOUNT | MS_BIND | MS_RDONLY)
    os.chroot(ROOT)
    os.chdir("/")


def screen_size() -> tuple[int, int]:
    try:
        out = subprocess.run(
            ["batocera-resolution", "currentResolution"], check=False, capture_output=True, text=True, timeout=5
        )
        if m := re.search(r"(\d+)x(\d+)", out.stdout):
            return int(m[1]), int(m[2])
    except (OSError, subprocess.TimeoutExpired):
        pass
    return 720, 480


def start_at(size: tuple[int, int], env: dict[str, str]) -> None:
    """Have Cog begin at the screen's size.

    It always begins at 1024x768 and shrinks to fit, with no option to change that, and parts of the
    page can be left drawn where the bigger window had them. So use a copy with the size changed.
    """
    source, name = Path("/usr/lib/aarch64-linux-gnu/cog/modules"), "libcogplatform-wl.so"
    code, old = (source / name).read_bytes(), struct.pack("<4i", 1024, 768, 1024, 768)
    if code.count(old) != 1:
        print("This version of Cog keeps its starting size somewhere else; leaving it at 1024x768")
        return
    copy = Path("/tmp/cog")
    copy.mkdir()
    (copy / name).write_bytes(code.replace(old, struct.pack("<4i", *size, *size)))
    env["COG_MODULEDIR"] = str(copy)


def main() -> None:
    if len(sys.argv) not in (2, 3, 4):
        raise SystemExit(__doc__)
    env = {"HOME": "/home", "PATH": "/usr/bin", "LANG": "C.UTF-8", "XDG_RUNTIME_DIR": "/run"}
    run = os.path.realpath(os.environ.get("XDG_RUNTIME_DIR") or "/var/run")

    if sys.argv[1] == "--forget":
        shutil.rmtree(ROOT / "home", ignore_errors=True)
        (ROOT / "home").mkdir()
        return

    if sys.argv[1] == "--setup":
        enter(run, None)
        for command in (["update-mime-database", "/usr/share/mime"], ["fc-cache"]):
            if os.spawnve(os.P_WAIT, f"/usr/bin/{command[0]}", command, env):
                raise SystemExit(f"{command[0]} failed")
        return

    page = Path(sys.argv[1]).resolve()
    if not page.is_file():
        raise SystemExit(f"No such page: {page}")
    # The network and clock settings can change between runs.
    for name in ("resolv.conf", "localtime", "machine-id"):
        if os.path.exists(f"/etc/{name}"):
            shutil.copyfile(f"/etc/{name}", ROOT / "etc" / name)

    env["WAYLAND_DISPLAY"] = os.environ.get("WAYLAND_DISPLAY") or "wayland-0"
    env["COG_PLATFORM_WL_VIEW_FULLSCREEN"] = "1"
    # WebKit wants to put pages in a sandbox of its own, which needs parts of a full Linux system that
    # aren't here. Without it, a page that breaks out of the browser has the run of the device, so
    # only open pages you trust.
    env["WEBKIT_DISABLE_SANDBOX_THIS_IS_DANGEROUS"] = "1"
    if os.path.exists(f"{run}/pulse/native"):
        env["PULSE_SERVER"] = "unix:/run/pulse/native"
    else:
        print("No sound server found, so pages will be silent")
    if os.environ.get("ART_BROWSER_SOUND_LOG"):  # check.py sets this
        env["GST_DEBUG"] = "2,webkitaudio*:4,pulse*:4"
        env["GST_DEBUG_NO_COLOR"] = "1"
    size = screen_size()
    enter(run, page.parent)
    start_at(size, env)
    sys.stdout.flush()
    os.execve(
        "/usr/bin/cog",
        [
            "cog",
            "--platform=wl",
            f"--bg-color={sys.argv[2] if len(sys.argv) > 2 else 'black'}",
            "--webprocess-failure=exit",
            "--enable-write-console-messages-to-stdout=true",
            # Let a piece load its own scripts, shaders and data from the folder beside it.
            "--allow-file-access-from-file-urls=true",
            "--media-playback-requires-user-gesture=false",
            f"file:///art/{quote(page.name)}" + (f"?{sys.argv[3]}" if any(sys.argv[3:]) else ""),
        ],
        env,
    )


if __name__ == "__main__":
    main()
