"""A terminal inside tools/console.py, for running scripts that ask questions.

Each script gets a real terminal of its own, so password prompts, progress bars and Ctrl-C work as
they do anywhere else. pyte works out what the screen looks like, and this draws it.
"""

import fcntl
import os
import pty
import select
import signal
import struct
import subprocess
import termios
import threading
import time
from collections.abc import Mapping
from functools import cache
from pathlib import Path

import pyte
from pyte.modes import LNM
from rich.color import Color, ColorParseError
from rich.segment import Segment
from rich.style import Style
from textual import events, work
from textual.geometry import Size
from textual.message import Message
from textual.scroll_view import ScrollView
from textual.selection import Selection
from textual.strip import Strip

HISTORY = 5000  # lines
QUIET = 0.3  # seconds with nothing written before the cursor shows
APPLICATION_KEYS = 1 << 5  # a mode some programs ask for, where the arrows send something else
KEYS = {
    "enter": "\r",
    "tab": "\t",
    "shift+tab": "\x1b[Z",
    "escape": "\x1b",
    "backspace": "\x7f",
    "delete": "\x1b[3~",
    "home": "\x1b[H",
    "end": "\x1b[F",
    "pageup": "\x1b[5~",
    "pagedown": "\x1b[6~",
}
ARROWS = {"up": "A", "down": "B", "right": "C", "left": "D"}
# Readable on white. pyte calls yellow brown.
COLORS = {
    "default": None,
    "white": None,
    "brightwhite": None,
    "brown": "#806000",
    "brightbrown": "#806000",
    "green": "#007000",
    "brightgreen": "#007000",
    "cyan": "#006a80",
    "brightcyan": "#006a80",
    "red": "#c00000",
    "brightred": "#c00000",
    "blue": "#0000c0",
    "brightblue": "#0000c0",
    "magenta": "#900090",
    "brightmagenta": "#900090",
    "black": "#000000",
    "brightblack": "#555555",
}


CHOSEN = Style(color="#000000", bgcolor="#ffe500")  # text selected with the mouse
READABLE = 4.5  # the lowest contrast WCAG allows for text


class Screen(pyte.HistoryScreen):
    """pyte's, with the parts it leaves out."""

    reply = staticmethod(lambda _: None)
    typed = written = 0.0  # when a key was last pressed, and when something was last written
    redrawing = False  # writing the same line over and over, as progress bars do

    def carriage_return(self) -> None:
        super().carriage_return()
        # A shell does this too while you edit a command, but only in answer to a key.
        if time.monotonic() - self.typed > 1:
            self.redrawing = True

    def linefeed(self) -> None:
        super().linefeed()
        self.redrawing = False

    def write_process_input(self, data: str) -> None:
        self.reply(data)  # some programs ask where the cursor is

    def select_graphic_rendition(self, *attrs: int, **kwargs: bool) -> None:
        if not kwargs.get("private"):  # not colors, and pyte fails on it
            super().select_graphic_rendition(*attrs)

    def report_device_status(self, mode: int = 0, **kwargs: bool) -> None:
        if not kwargs.get("private"):
            super().report_device_status(mode)

    def resize(self, lines: int | None = None, columns: int | None = None) -> None:
        """pyte's drops lines from the top even when there's room for them."""
        lines, columns = lines or self.lines, columns or self.columns
        if (extra := self.cursor.y - lines + 1) > 0:
            self.set_margins()
            self.history.top.extend(self.buffer[y] for y in range(extra))
            row, self.cursor.y = self.cursor.y, 0
            self.delete_lines(extra)
            self.cursor.y = row - extra
        for y in [y for y in self.buffer if y >= lines]:
            del self.buffer[y]
        self.lines, self.columns = lines, columns
        self.cursor.x = min(self.cursor.x, columns - 1)
        self.set_margins()


class TerminalPane(ScrollView, can_focus=True):
    """Runs commands one after another, stopping at the first that fails."""

    class Waiting(Message):
        """There's something to do by hand before the last command."""

    class Working(Message):
        """A command started."""

    class Finished(Message):
        def __init__(self, code: int | None) -> None:
            super().__init__()
            self.code = code  # None if it was stopped before a command

    def __init__(self, folder: Path, **kwargs) -> None:
        super().__init__(**kwargs)
        self.folder = folder
        self.running = self.waiting = False
        self.answer = threading.Event()
        self.go_on = False
        self.at_end = True
        self.fd: int | None = None
        self.clear()

    # ------------------------------------------------------------ running

    def clear(self) -> None:
        columns, lines = self.shape()
        self.terminal = Screen(columns, lines, history=HISTORY, ratio=0.5)
        self.terminal.set_mode(LNM)  # for what this writes itself. Commands send both characters
        self.terminal.reply = self.send
        self.stream = pyte.ByteStream(self.terminal)

    def shape(self) -> tuple[int, int]:
        size = self.scrollable_content_region.size
        return (size.width or 80, size.height or 24)

    def run(self, commands: list[str], pause: str = "") -> None:
        if self.running:
            return
        self.running = True
        self.clear()
        self.at_end = True
        self.screen.clear_selection()
        self.focus()
        self.run_all(commands, pause)

    @work(thread=True)
    def run_all(self, commands: list[str], pause: str) -> None:
        code: int | None = 0
        try:
            for number, command in enumerate(commands):
                if pause and number == len(commands) - 1:
                    self.answer.clear()
                    self.waiting = True
                    self.write(f"\n\x1b[1m{pause}\x1b[0m\n")
                    self.post_message(self.Waiting())
                    self.answer.wait()
                    self.waiting = False
                    if not self.go_on:
                        code = None
                        break
                self.write(("\n" if number else "") + f"\x1b[1m$ {command}\x1b[0m\n")
                self.post_message(self.Working())
                code = self.run_one(command)
                if code:
                    break
        finally:
            self.running = False
            self.post_message(self.Finished(code))

    def run_one(self, command: str) -> int:
        ours, theirs = pty.openpty()
        self.fd = ours
        self.tell_size()

        def in_the_child() -> None:
            fcntl.ioctl(0, termios.TIOCSCTTY, 0)  # where ssh and sudo ask for passwords
            signal.signal(signal.SIGINT, signal.SIG_DFL)

        try:
            process = subprocess.Popen(
                command,
                shell=True,
                cwd=self.folder,
                stdin=theirs,
                stdout=theirs,
                stderr=theirs,
                start_new_session=True,
                preexec_fn=in_the_child,
                env={**os.environ, "TERM": "xterm-256color"},
            )
            os.close(theirs)
            # Until the command ends, not until its output does: ssh can leave a helper holding that open.
            while True:
                ended = process.poll() is not None
                if select.select([ours], [], [], 0 if ended else 0.1)[0]:
                    try:
                        data = os.read(ours, 65536)
                    except OSError:
                        data = b""
                    if data:
                        self.write(data)
                        continue
                    process.wait()
                    break
                if ended:
                    break
            return process.returncode
        finally:
            self.fd = None
            os.close(ours)

    def write(self, data: str | bytes) -> None:
        self.app.call_from_thread(self.show, data.encode() if isinstance(data, str) else data)

    def send(self, text: str) -> None:
        if self.fd is not None:
            try:
                os.write(self.fd, text.encode())
            except OSError:
                pass  # it just ended

    def tell_size(self) -> None:
        if self.fd is not None:
            size = struct.pack("HHHH", self.terminal.lines, self.terminal.columns, 0, 0)
            try:
                fcntl.ioctl(self.fd, termios.TIOCSWINSZ, size)
            except OSError:
                pass

    # ------------------------------------------------------------ keys

    def on_key(self, event: events.Key) -> None:
        if not self.running:
            return  # the app has Escape, and Ctrl-C copies
        event.stop()
        event.prevent_default()
        key = event.key
        if self.waiting:
            if key in ("enter", "escape", "ctrl+c"):
                self.go_on = key == "enter"
                self.answer.set()
            return
        self.terminal.typed = time.monotonic()
        self.terminal.redrawing = False
        if key in ARROWS:
            self.send(("\x1bO" if APPLICATION_KEYS in self.terminal.mode else "\x1b[") + ARROWS[key])
        elif key in KEYS:
            self.send(KEYS[key])
        elif len(key) == 6 and key.startswith("ctrl+") and key[-1].isalpha():
            self.send(chr(ord(key[-1]) & 0x1F))
        elif event.character:
            self.send(event.character)
        self.to_the_end()

    def on_paste(self, event: events.Paste) -> None:
        event.stop()
        if self.running and not self.waiting:
            self.send(event.text)

    def on_resize(self) -> None:
        columns, lines = self.shape()
        if (columns, lines) != (self.terminal.columns, self.terminal.lines):
            at_end = self.at_end
            self.terminal.resize(lines, columns)
            self.tell_size()
            self.measure()
            if at_end:
                self.to_the_end()

    # ------------------------------------------------------------ drawing

    def show(self, data: bytes) -> None:
        at_end = self.at_end
        self.stream.feed(data)
        self.terminal.written = time.monotonic()
        self.set_timer(QUIET + 0.05, self.refresh)  # to bring the cursor back
        self.measure()
        if at_end:
            self.to_the_end()
        self.at_end = at_end

    def watch_scroll_y(self, old: float, new: float) -> None:
        super().watch_scroll_y(old, new)
        self.at_end = new >= self.max_scroll_y - 1  # scroll up to stay on something

    def to_the_end(self) -> None:
        self.scroll_to(y=self.max_scroll_y, animate=False, force=True, immediate=True)

    def measure(self) -> None:
        """Work out how long it all is now."""
        used = max([y for y, line in self.terminal.buffer.items() if line] + [self.terminal.cursor.y])
        self.virtual_size = Size(self.terminal.columns, len(self.terminal.history.top) + used + 1)
        self.refresh()

    def line(self, y: int) -> Mapping[int, pyte.screens.Char]:
        above = len(self.terminal.history.top)
        return self.terminal.history.top[y] if y < above else self.terminal.buffer[y - above]

    def text(self, y: int) -> str:
        line = self.line(y)
        return "".join(line[x].data for x in range(self.terminal.columns)).rstrip()

    def get_selection(self, selection: Selection) -> tuple[str, str] | None:
        return selection.extract("\n".join(self.text(y) for y in range(self.virtual_size.height))), "\n"

    def cursor_at(self) -> tuple[int, int] | None:
        """Where to draw the cursor. Not while something is being written, where it would jump about."""
        terminal, now = self.terminal, time.monotonic()
        if not self.running or self.waiting or not self.has_focus or terminal.cursor.hidden or terminal.redrawing:
            return None
        if now - terminal.written < QUIET and now - terminal.typed > 1:
            return None
        return min(terminal.cursor.x, terminal.columns - 1), len(terminal.history.top) + terminal.cursor.y

    def render_line(self, y: int) -> Strip:
        y += self.scroll_offset.y
        width, base = self.size.width, self.rich_style
        if y >= self.virtual_size.height:
            return Strip.blank(width, base)
        terminal, line = self.terminal, self.line(y)
        cursor = self.cursor_at()
        span = self.text_selection.get_span(y) if self.text_selection else None
        segments = []
        for x in range(terminal.columns):
            char = line[x]
            style = base + style_of(char)
            if span and span[0] <= x and (x < span[1] or span[1] == -1):
                style = CHOSEN
            if cursor == (x, y):
                style += Style(reverse=True)
            segments.append(Segment(char.data, style))
        return Strip(Segment.simplify(segments)).adjust_cell_length(width, base).apply_offsets(0, y)


@cache
def contrast(one: str, two: str) -> float:
    def brightness(color: str) -> float:
        parts = [c / 255 for c in Color.parse(color).get_truecolor()]
        red, green, blue = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in parts)
        return 0.2126 * red + 0.7152 * green + 0.0722 * blue

    dark, light = sorted((brightness(one), brightness(two)))
    return (light + 0.05) / (dark + 0.05)


@cache
def style_of(char: pyte.screens.Char) -> Style:
    def color(name: str) -> str | None:
        return COLORS[name] if name in COLORS else f"#{name}"

    try:
        text, back = color(char.fg) or "#000000", color(char.bg) or "#ffffff"
        if char.reverse:
            text, back = back, text
        if contrast(text, back) < READABLE:
            text = max("#000000", "#ffffff", key=lambda c: contrast(c, back))
        return Style(
            color=text,
            bgcolor=back,
            bold=char.bold or None,
            italic=char.italics or None,
            underline=char.underscore or None,
            strike=char.strikethrough or None,
        )
    except ColorParseError:
        return Style()
