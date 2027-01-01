"""Terminal UI for every script in this project.

    uv run console

Each entry runs a script, shown as it would be typed. The script runs on the right, in a terminal of its own (terminal_pane.py), so it can ask for passwords.
"""

import re
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

from textual import work
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import ContentSwitcher, Footer, OptionList, Static
from textual.widgets.option_list import Option

from terminal_pane import TerminalPane

ROOT = Path(__file__).resolve().parent.parent
PLAY = "uv run --no-project --python 3.13 --with pygame==2.6.1 python"


class Task(NamedTuple):
    name: str
    about: str
    commands: list[str]  # run in order, stopping at the first that fails
    pause: str = ""  # something to do by hand before the last command


def groups(production: bool) -> dict[str, list[Task]]:
    mode = "production" if production else "development"
    release = "ART_RELEASE=1" if production else "-u ART_RELEASE"
    access = "USB login is disabled." if production else "Anyone with a USB cable can log in as root."
    return {
        "Console": [
            Task(
                "Write a card",
                f"Write the {mode} image to an SD card (8 GB or larger). {access}\n\n"
                "Rewriting an Art Console card keeps its art and saves.",
                [f"tools/make_card.py --mode {mode}"],
            ),
            Task(
                "Open owner page",
                "Opens http://10.10.10.10 in Safari. Requires USB. Other browsers need Local Network permission in macOS.",
                ["open -a Safari http://10.10.10.10"],
            ),
            Task(
                "SSH shell",
                "Opens a shell on the console over USB. Type exit to close it. The version to sell has no login.",
                ["ssh -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null root@10.10.10.10"],
            ),
        ],
        "Art collection": [
            Task(
                "Build and send",
                "Converts collection/ and replaces the art on the connected console with it.",
                ["tools/build_collection.py", "tools/send_art.py --replace"],
            ),
            Task(
                "Build",
                "Converts collection/ to build/art. Requires ffmpeg.",
                ["tools/build_collection.py"],
            ),
            Task(
                "Send",
                "Sends build/art to the connected console. Stops if it already has art.",
                ["tools/send_art.py"],
            ),
        ],
        "Build": [
            Task(
                "name that xcopy",
                "Builds the game. Downloads its art the first time (620 MB). Requires Google Chrome.",
                ["tools/build_name_that_xcopy.py"],
            ),
            Task("Owner page", "Builds page/ and downloads ffmpeg.wasm.", ["tools/build_page.py"]),
            Task(
                "Art Console OS",
                f"Build the {mode} image in ../art-console-os using Docker. {access}\n\n"
                "The first build takes hours.",
                [f"env {release} ../art-console-os/docker/build.sh"],
            ),
            Task(
                "Upload the system for updates",
                "Uploads the last build to sell to a draft release on GitHub, and names it in os.json. GitHub makes "
                "updates from it. Only needed after art-console-os or the works in name that xcopy changed.",
                ["tools/release.py os"],
            ),
        ],
        "Game testing": [
            Task(
                "Run name that xcopy",
                "Runs the game on this Mac. Controls: arrow keys, A, B, X, Y.",
                [f'{PLAY} "build/name-that-xcopy/name that xcopy.pygame"'],
            ),
            Task(
                "Run One Line",
                "Steer with left and right, hold A for tight turns, B to finish. Saves in build/one-line/roms/art.",
                [f'{PLAY} "games/one-line/one line.pygame"'],
            ),
            Task(
                "Run Swing",
                "Hold A to hook a pin, let go to fly, B to pause. Saves in build/swing.",
                [f'{PLAY} "games/swing/swing.pygame"'],
            ),
            Task(
                "Run Paper Cut",
                "Steer with left and right, hold A for tight turns, B to pause. Saves in build/paper-cut.",
                [f'{PLAY} "games/paper-cut/paper cut.pygame"'],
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
        ],
    }


def cable() -> str:
    """The adapter of the console on the cable. Its address is set by usb-gadget in art-console-os."""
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
    Footer { background: white; color: black; }
    FooterKey, FooterKey .footer-key--key, FooterKey .footer-key--description { background: white; color: black; }
    """
    BINDINGS = [("m", "toggle_mode", "Switch mode"), ("escape", "back", "Back"), ("q", "quit", "Quit")]
    ENABLE_COMMAND_PALETTE = False

    def __init__(self) -> None:
        super().__init__()
        self.set_mode(production=True)

    def set_mode(self, production: bool) -> None:
        self.production = production
        self.groups = groups(production)
        self.tasks = {f"{g}-{i}": task for g, group in enumerate(self.groups.values()) for i, task in enumerate(group)}

    def heading(self) -> str:
        return "Art Console    " + ("Production" if self.production else "Development") + " mode"

    def action_toggle_mode(self) -> None:
        self.set_mode(not self.production)
        self.query_one("#name", Static).update(self.heading())
        self.describe()

    def compose(self) -> ComposeResult:
        yield Static(self.heading(), id="name")
        yield Static("Searching for a console", id="link")
        options: list[Option | None] = []
        for g, (name, group) in enumerate(self.groups.items()):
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
        if adapter == "several":
            text = "Multiple consoles connected over USB. Connect one at a time."
        elif adapter:
            text = f"Connected over USB ({adapter})"
        else:
            text = "No console connected over USB"
        self.query_one("#link", Static).update(text)

    def describe(self) -> None:
        index = self.query_one(OptionList).highlighted_option
        if not index or index.id not in self.tasks:
            return
        task = self.tasks[index.id]
        self.query_one("#title", Static).update(task.name)
        self.query_one("#about", Static).update(task.about)
        self.query_one("#command", Static).update("\n".join(task.commands))

    def on_option_list_option_highlighted(self) -> None:
        self.describe()

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        task = self.tasks[event.option.id]
        self.query_one(ContentSwitcher).current = "run"
        self.lock(True)
        # Once it's on screen, so the script starts out knowing how wide it is.
        self.call_after_refresh(self.query_one(TerminalPane).run, task.commands, task.pause)

    def lock(self, locked: bool) -> None:
        """One script at a time."""
        self.query_one(OptionList).disabled = locked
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
        if action == "toggle_mode":
            return not busy and self.query_one(ContentSwitcher).current == "side"
        if action == "back":
            return not busy and self.query_one(ContentSwitcher).current == "run"
        # Quitting would cut the script off partway, and it could be writing a card.
        return not (busy and action == "quit")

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
