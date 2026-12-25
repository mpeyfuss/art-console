"""Runs on the device: open the test pages one by one and write what happened to a folder.

    python3 check.py folder [name]      only the page called "test <name>", if given

Each page gets 12 seconds once it has loaded, a screenshot and its log. Leave the buttons alone
while it runs: the menu is still there behind the page.
"""

import array
import os
import re
import subprocess
import sys
import time
from pathlib import Path

HOME = Path("/userdata/system/art-browser")
OUT = Path(sys.argv[1])
ENV = os.environ | {"WAYLAND_DISPLAY": "wayland-0", "XDG_RUNTIME_DIR": "/var/run"}


def free_mb() -> int:
    return int(re.search(r"MemAvailable:\s+(\d+)", Path("/proc/meminfo").read_text())[1]) // 1024


def run(*command: str, seconds: float = 5) -> bytes:
    try:
        return subprocess.run(command, env=ENV, capture_output=True, timeout=seconds, check=False).stdout
    except subprocess.TimeoutExpired as e:
        return e.stdout or b""
    except OSError as e:
        return str(e).encode()


def sound_report() -> None:
    """Say who is playing, how loud the device is set, and whether anything reaches the speaker."""
    for title, command in {
        "outputs": ("pactl", "list", "short", "sinks"),
        "playing": ("pactl", "list", "short", "sink-inputs"),
        "volume": ("pactl", "get-sink-volume", "@DEFAULT_SINK@"),
        "mute": ("pactl", "get-sink-mute", "@DEFAULT_SINK@"),
    }.items():
        print(f"  {title}: {run(*command).decode(errors='replace').strip() or 'nothing'}")
    heard = run("parec", "-d", "@DEFAULT_MONITOR@", "--raw", "--format=s16le", "--channels=1", seconds=4.5)
    samples = array.array("h", heard[: len(heard) // 2 * 2]) if len(heard) > 1000 else []
    print(
        f"  loudest sound sent to the output: {max(map(abs, samples)) / 327.67:.0f}%"
        if samples
        else "  couldn't listen in"
    )


def show(page: Path, seconds: float) -> None:
    name = page.stem.replace(" ", "-")
    sound = name == "test-sound"
    log = OUT / f"{name}.log"
    env = ENV | ({"ART_BROWSER_SOUND_LOG": "1"} if sound else {})
    began, loaded = time.monotonic(), None
    with log.open("wb") as f:
        app = subprocess.Popen(["python3", HOME / "open.py", page], stdout=f, stderr=subprocess.STDOUT, env=env)
        while app.poll() is None:
            time.sleep(0.25)
            now = time.monotonic()
            if loaded is None and b"Loaded successfully" in log.read_bytes():
                loaded = now
            if now - (loaded or began) >= (seconds if loaded else 30):
                break
        left, running = free_mb(), app.poll() is None
        if running and sound:
            sound_report()
        if running:
            subprocess.run(["grim", OUT / f"{name}.png"], check=False, env=ENV, stderr=subprocess.DEVNULL)
            app.terminate()
            try:
                app.wait(5)
            except subprocess.TimeoutExpired:
                app.kill()
                app.wait()
    text = log.read_text(errors="replace")
    notes = re.findall(r"SOUND .*|No sound server.*", text)
    rates = re.findall(r"FPS ([\d.]+) at (\S+)", text)
    state = "stayed open" if running else f"closed early (code {app.returncode})"
    opened = f"loaded in {loaded - began:.1f} s" if loaded else "never loaded"
    print(f"{name}: {state}, {opened}, {left} MB free")
    if rates:
        print(f"  frames per second: {', '.join(r for r, _ in rates)} at {rates[0][1]}")
    if notes:
        print("  " + "\n  ".join(notes))
    if not loaded or not running:
        print("  " + "\n  ".join(text.strip().splitlines()[-12:]))
    sys.stdout.flush()


OUT.mkdir(parents=True, exist_ok=True)
for old in [*OUT.glob("*.png"), *OUT.glob("*.log")]:
    old.unlink()
print(f"Free memory before: {free_mb()} MB", flush=True)
for page in sorted((HOME / "pages").glob(f"test {sys.argv[2] if len(sys.argv) > 2 else '*'}.html")):
    show(page, 3 if page.stem == "test sound" else 12)
