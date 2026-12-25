"""Terminal UI for every script in this project.

    uv run console

Each entry runs one of the scripts in device/, tools/ or preview/, shown as it would be typed. The
script runs on the right, in a terminal of its own (terminal_pane.py), so it can ask for passwords.
"""

import re
import shlex
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

from textual import work
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import ContentSwitcher, Footer, Input, OptionList, Static
from textual.widgets.option_list import Option

from terminal_pane import TerminalPane

ROOT = Path(__file__).resolve().parent.parent
PLAY = "uv run --no-project --python 3.13 --with pygame==2.6.1 python"


class Task(NamedTuple):
    name: str
    about: str
    commands: list[str]  # run in order, stopping at the first that fails
    to: bool = False  # takes --to, for a certain console
    pause: str = ""  # something to do by hand before the last command


GROUPS: dict[str, list[Task]] = {
    "Setup": [
        Task(
            "New console",
            "Flashes Batocera to an SD card, then installs everything on the console over USB and verifies it. "
            "No art is installed.\n\n"
            "Requires an SD card (8 GB or larger), a card reader and a USB-C cable.",
            ["tools/make_card.py", "device/new.sh"],
            pause="Insert the SD card into the console, power it on, and connect it to this Mac over USB.",
        ),
        Task(
            "Flash SD card",
            "Erases an SD card, writes Batocera to it and enables USB access.",
            ["tools/make_card.py"],
        ),
        Task(
            "Install over USB",
            "Installs everything except art on the connected console, then verifies the install.",
            ["device/new.sh"],
        ),
        Task(
            "Enable USB on a card",
            "For an SD card that already has Batocera on it. Insert the card in this Mac first.",
            ["device/usb-card.sh"],
        ),
    ],
    "Console": [
        Task(
            "Update",
            "Deploys the theme, games, settings, owner page and fixes. Does not change the art.",
            ["device/deploy.sh"],
            True,
        ),
        Task(
            "Upgrade Batocera",
            "Downloads the latest stable Batocera release and installs it. Asks for confirmation first.",
            ["device/upgrade.sh"],
            True,
        ),
        Task(
            "Open owner page",
            "Opens http://10.10.10.10 in Safari. Requires USB. Other browsers need Local Network permission in macOS.",
            ["open -a Safari http://10.10.10.10"],
        ),
        Task(
            "Diagnostics",
            "Reports hardware, storage, battery, sleep, USB and service status. Saves to build/probe.txt.",
            ["device/probe.sh"],
            True,
        ),
        Task("SSH shell", "Opens a shell on the console. Type exit to close it.", ["device/ssh.sh"], True),
    ],
    "Deploy": [
        Task("Theme", "Deploys theme/.", ["device/deploy.sh theme"], True),
        Task(
            "Menu systems", "Deploys the Art, Games and Meet systems from systems/.", ["device/deploy.sh systems"], True
        ),
        Task("Menu settings", "Applies device/settings.py.", ["device/deploy.sh settings"], True),
        Task("Owner page", "Builds and deploys device/page/.", ["device/deploy.sh page"], True),
        Task("not xcopy", "Requires Build > not xcopy art.", ["device/deploy.sh games"], True),
        Task("meet", "Deploys games/meet/.", ["device/deploy.sh meet"], True),
        Task("Sleep fix", "Installs scripts that turn Wi-Fi off during sleep.", ["device/deploy.sh sleep"], True),
        Task(
            "USB access", "Enables USB on a console you can already reach over Wi-Fi.", ["device/deploy.sh usb"], True
        ),
    ],
    "Art collection": [
        Task(
            "Build and deploy",
            "Builds collection/ and replaces the art on the console. HTML and SVG works can only be added this way.\n\n"
            "Stops if the art was edited on the owner page.",
            ["tools/build_collection.py", "device/deploy.sh art"],
            True,
        ),
        Task(
            "Build",
            "Converts collection/ to build/art. Requires ffmpeg, and Chrome for HTML and SVG.",
            ["tools/build_collection.py"],
        ),
        Task("Deploy", "Replaces the art on the console with build/art.", ["device/deploy.sh art"], True),
    ],
    "Build": [
        Task("not xcopy art", "Downloads the artwork for not xcopy (580 MB).", ["tools/build_not_xcopy.py"]),
        Task("HTML/SVG browser", "Builds the browser that runs HTML and SVG works.", ["uv run tools/build_browser.py"]),
        Task("Owner page", "Builds device/page/ and downloads ffmpeg.wasm.", ["tools/build_page.py"]),
    ],
    "Release": [
        Task(
            "Build test update",
            "Builds and signs an update on GitHub from the last commit on main, and saves it in build/updates. Install it "
            "from the owner page to test it. Does not publish it.",
            ["tools/release.py test"],
        ),
        Task(
            "Publish update",
            "Builds the update on GitHub and publishes it to owners. Asks for release notes and confirmation first.",
            ["tools/release.py publish"],
        ),
        Task(
            "Create signing key",
            "Creates the key that signs updates. Do this once. The README explains where to store it.",
            ["tools/release.py new-key"],
        ),
    ],
    "Development": [
        Task(
            "Run not xcopy",
            "Runs the game on this Mac. Controls: arrow keys, A, B, X, Y.",
            [f'{PLAY} "build/not-xcopy/not xcopy.pygame"'],
        ),
        Task(
            "Run meet",
            "Runs the game on this Mac. Controls: arrow keys, A, B, X, Y.",
            [f'{PLAY} "games/meet/shake hands.pygame"'],
        ),
        Task(
            "Simulate a meet peer",
            "Broadcasts a second player over Bluetooth, to test meet with one console. Ctrl-C to stop.",
            ["uv run tools/meet_practice.py"],
        ),
        Task("Render theme", "Saves menu screenshots to build/preview. Requires Docker.", ["preview/preview.sh"]),
        Task(
            "Test browser", "Runs the browser test pages on the console. Takes 90 seconds.", ["device/browser.sh"], True
        ),
        Task("Test browser audio", "Plays test tones on the console.", ["device/browser.sh sound"], True),
        Task(
            "Uninstall browser",
            "Removes the browser and all HTML and SVG works from the console.",
            ["device/browser.sh remove"],
            True,
        ),
    ],
}


def cable() -> str:
    """The adapter of the console on the cable, found the way device/common.sh does."""
    try:
        out = subprocess.run(["ifconfig"], capture_output=True, text=True, timeout=5, check=False).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""
    name, found = "", []
    for line in out.splitlines():
        if line and not line[0].isspace():
            name = line.split(":")[0]
        elif re.match(r"\s+ether 02:ac:01:", line):
            found.append(name)
    return found[0] if len(found) == 1 else "several" if found else ""


def with_target(command: str, task: Task, target: str) -> str:
    return f"{command} --to {shlex.quote(target)}" if task.to and target and command.startswith("device/") else command


class Console(App):
    TITLE = "Art Console"
    CSS = """
    Screen { background: white; color: black; }
    Screen > .screen--selection { background: #ffe500; color: black; }
    #name { padding: 1 2 0 2; text-style: bold; }
    #link { padding: 0 2 1 2; border-bottom: solid black; }
    #tasks { width: 38; height: 1fr; background: white; color: black; border: none; border-right: solid black; padding: 0 1;
        scrollbar-size-vertical: 1; scrollbar-color: black; scrollbar-color-hover: black; scrollbar-color-active: black;
        scrollbar-background: white; scrollbar-background-hover: white; scrollbar-background-active: white; }
    #tasks:disabled { opacity: 100%; }
    #tasks:disabled > .option-list--option { color: #555555; }
    #tasks > .option-list--option-hover { background: #eeeeee; }
    #tasks:focus { background-tint: transparent; border: none; border-right: solid black; }
    #tasks > .option-list--option { color: black; }
    #tasks > .option-list--option-disabled { color: black; text-style: bold; }
    #tasks > .option-list--option-highlighted, #tasks:focus > .option-list--option-highlighted { background: #ffe500; color: black; text-style: none; }
    #side { padding: 1 2; background: white; }
    #title { text-style: bold; }
    #run { background: white; }
    #terminal { height: 1fr; background-tint: transparent; padding: 1 0 0 1; background: white; color: black; scrollbar-size-vertical: 1; scrollbar-size-horizontal: 0;
        scrollbar-color: black; scrollbar-color-hover: black; scrollbar-color-active: black;
        scrollbar-background: white; scrollbar-background-hover: white; scrollbar-background-active: white; }
    #state { height: auto; padding: 0 1; border-top: solid black; }
    #state.asks { background: #ffe500; }
    #about { margin: 1 0; }
    #command { border-top: solid black; padding-top: 1; }
    #to { background: white; color: black; border: solid black; height: 3; margin: 0; }
    #to:focus { border: solid black; background: #ffe500; }
    #to:disabled { opacity: 100%; }
    #to > .input--placeholder { color: #555555; }
    #to > .input--selection, #to > .input--cursor { background: black; color: white; }
    Footer { background: white; color: black; }
    FooterKey, FooterKey .footer-key--key, FooterKey .footer-key--description { background: white; color: black; }
    """
    BINDINGS = [("escape", "back", "Back"), ("t", "target", "Set target"), ("q", "quit", "Quit")]
    ENABLE_COMMAND_PALETTE = False

    def __init__(self) -> None:
        super().__init__()
        self.tasks = {f"{g}-{i}": task for g, group in enumerate(GROUPS.values()) for i, task in enumerate(group)}
        self.adapter = ""

    def compose(self) -> ComposeResult:
        yield Static("Art Console", id="name")
        yield Static("Searching for a console", id="link")
        options: list[Option | None] = []
        for g, (name, group) in enumerate(GROUPS.items()):
            options += [None] if options else []
            options.append(Option(name, disabled=True))
            options += [Option(f"  {task.name}", id=f"{g}-{i}") for i, task in enumerate(group)]
        with Horizontal():
            yield OptionList(*options, id="tasks")
            with ContentSwitcher(initial="side"):
                with VerticalScroll(id="side", can_focus=False):
                    yield Static(id="title")
                    yield Static(id="about", markup=False)
                    yield Static(id="command", markup=False)
                with Vertical(id="run"):
                    yield TerminalPane(ROOT, id="terminal")
                    yield Static(id="state")
        yield Input(placeholder="Target hostname or IP. Default: USB, then batocera over Wi-Fi", id="to")
        yield Footer()

    def on_mount(self) -> None:
        self.theme = "textual-light"  # for anything the CSS above doesn't cover
        self.query_one(OptionList).focus()
        self.look()
        self.set_interval(3, self.look)

    @work(thread=True, exclusive=True)
    def look(self) -> None:
        self.call_from_thread(self.show_link, cable())

    def show_link(self, adapter: str) -> None:
        self.adapter = adapter
        target = self.query_one(Input).value.strip()
        if target and target != "usb":
            text = f"Target: {target}"
        elif adapter == "several":
            text = "Multiple consoles connected over USB. Connect one at a time."
        elif adapter:
            text = f"Connected over USB ({adapter})"
        else:
            text = "No console connected over USB" + ("" if target else ". Target: batocera over Wi-Fi")
        self.query_one("#link", Static).update(text)

    def commands(self, task: Task) -> list[str]:
        target = self.query_one(Input).value.strip()
        return [with_target(command, task, target) for command in task.commands]

    def describe(self) -> None:
        index = self.query_one(OptionList).highlighted_option
        if not index or index.id not in self.tasks:
            return
        task = self.tasks[index.id]
        self.query_one("#title", Static).update(task.name)
        self.query_one("#about", Static).update(task.about)
        self.query_one("#command", Static).update("\n".join(self.commands(task)))

    def on_option_list_option_highlighted(self) -> None:
        self.describe()

    def on_input_changed(self) -> None:
        self.describe()
        self.show_link(self.adapter)

    def on_input_submitted(self) -> None:
        self.query_one(OptionList).focus()

    def action_target(self) -> None:
        self.query_one(Input).focus()

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        task = self.tasks[event.option.id]
        commands = self.commands(task)
        self.query_one(ContentSwitcher).current = "run"
        self.lock(True)
        # Once it's on screen, so the script starts out knowing how wide it is.
        self.call_after_refresh(self.query_one(TerminalPane).run, commands, task.pause)

    def lock(self, locked: bool) -> None:
        """One script at a time."""
        self.query_one(OptionList).disabled = self.query_one(Input).disabled = locked
        self.refresh_bindings()

    def say(self, text: str, asks: bool = False) -> None:
        state = self.query_one("#state", Static)
        state.update(text)
        state.set_class(asks, "asks")

    def on_terminal_pane_working(self) -> None:
        self.say("Running. Ctrl-C to cancel.")

    def on_terminal_pane_waiting(self) -> None:
        self.say("Press Return to continue, or Esc to cancel.", asks=True)

    def on_terminal_pane_finished(self, event: TerminalPane.Finished) -> None:
        if event.code is None:
            result = "Canceled."
        elif event.code:
            result = f"Failed with exit code {event.code}."
        else:
            result = "Done."
        self.say(f"{result} Esc to go back.")
        self.lock(False)
        self.look()

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        busy = self.query_one(TerminalPane).running if self.is_mounted else False
        if action == "back":
            return not busy and self.query_one(ContentSwitcher).current == "run"
        # Quitting would cut the script off partway, and it could be writing a card.
        return not (busy and action in ("target", "quit"))

    def action_back(self) -> None:
        self.query_one(ContentSwitcher).current = "side"
        self.query_one(OptionList).focus()
        self.refresh_bindings()


def main() -> None:
    if not sys.stdout.isatty():
        sys.exit("Run this in a terminal.")
    Console().run()


if __name__ == "__main__":
    main()
