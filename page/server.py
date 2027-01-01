"""Runs on the device: the page an owner opens to choose their art.

    python3 server.py             serve it to the computer on the USB cable
    python3 server.py --test DIR  on a computer: http://127.0.0.1:8010, with DIR as /userdata

The console gives the computer on the cable an address, so http://10.10.10.10 opens this page. Only
that computer can use it: nothing is served to Wi-Fi. The page converts pictures and videos in the
browser (www/app.js), so all this does is keep the files and the list that the menu reads.
"""

import base64
import fcntl
import json
import mimetypes
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time
import urllib.request
import xml.etree.ElementTree as ET
from contextlib import contextmanager
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from update import FROM, Refused, Updater

HERE = Path(__file__).resolve().parent
ON_CONSOLE = HERE == Path("/usr/share/art-console/page")
CONSOLE, COMPUTER = "10.10.10.10", "10.10.10.9"  # a network of just these two
WORKS = 81  # the port that HTML works run on while they're converted
MASK, PREFIX = "255.255.255.252", 30
ADAPTER = "02:ac:02:"  # how usb-gadget in art-console-os begins the address of the console's end

EMPTY = "add-your-art.png"  # what Art shows when there's no art
KEEP_FREE = 300 * 1024 * 1024
GAME = Path("/run/art-console/app.pid")  # there while the menu has a game or video open
FILES = {  # what the page may send, and how each really begins
    "work.png": b"\x89PNG\r\n\x1a\n",
    "work.jpg": b"\xff\xd8\xff",
    "work.mp4": None,
    "poster.jpg": b"\xff\xd8\xff",
}
TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".wasm": "application/wasm",
    ".ttf": "font/ttf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
}
# The licenses of the page and the games, and those of the system (art-console-os)
LICENSES = HERE / "licenses", HERE.parent / "licenses"
# {works} is where HTML works run. A browser treats another port as another website. {updates} is where
# the page downloads updates.
POLICY = (
    "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; worker-src 'self' blob:; frame-src {works}; "
    "connect-src 'self' blob: {updates}; img-src 'self' blob:; frame-ancestors 'none'; form-action 'none'; base-uri 'none'"
)


class Problem(Exception):
    """Something to tell the person using the page."""


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60] or "untitled"


def clean(value: object, limit: int = 120) -> str:
    # XML can't hold control characters at all.
    return " ".join(re.sub(r"[\x00-\x1f\x7f\ud800-\udfff\ufffe\uffff]", " ", str(value or "")).split())[:limit]


def year_of(value: object) -> str:
    year = clean(value)
    if year and not re.fullmatch(r"[12]\d{3}", year):
        raise Problem("Enter a four-digit year.")
    return year


# ---------------------------------------------------------------- the art


class Library:
    """The pictures and videos in Art, and the list the menu reads."""

    def __init__(self, userdata: Path):
        self.userdata = userdata
        self.root = userdata / "roms" / "art"
        self.incoming = userdata / "system" / "art-console" / "incoming"
        self.lock = threading.RLock()

    @contextmanager
    def writing(self):
        """The owner page, the menu and the games can all change the list, in separate processes."""
        with self.lock:
            self.root.mkdir(parents=True, exist_ok=True)
            with (self.root / ".library.lock").open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                yield

    def read(self) -> ET.Element:
        file = self.root / "gamelist.xml"
        try:
            return ET.parse(file).getroot()
        except FileNotFoundError:
            return ET.Element("gameList")
        except ET.ParseError:
            # Keep it: it may be the only record of the titles.
            file.replace(file.with_suffix(".broken"))
            return ET.Element("gameList")

    def write(self, games: ET.Element) -> None:
        root = self.root
        (root / "images").mkdir(parents=True, exist_ok=True)
        ET.indent(games, "\t")
        part = root / "gamelist.xml.part"
        ET.ElementTree(games).write(part, encoding="utf-8", xml_declaration=True)
        os.replace(part, root / "gamelist.xml")

    def entries(self) -> list[tuple[str, ET.Element]]:
        """Every work, in the order the console shows them."""
        found = []
        for game in self.read().findall("game"):
            name = (game.findtext("path") or "").removeprefix("./")
            if name and name != EMPTY and (self.root / name).is_file():
                found.append((name, game))
        return sorted(found, key=lambda e: (e[1].findtext("sortname") or "~", e[0]))

    def works(self) -> list[dict]:
        out = []
        for name, game in self.entries():
            image = (game.findtext("image") or "").removeprefix("./")
            out.append(
                {
                    "id": name,
                    "title": game.findtext("name") or name,
                    "artist": game.findtext("developer") or "",
                    "year": (game.findtext("releasedate") or "")[:4],
                    "kind": "video" if name.endswith(".mp4") else "picture",
                    "image": f"/art/{image}" if image else None,
                }
            )
        return out

    def change(self, edit) -> None:
        """Run edit(work_id, game) on every work, and save. It returns False to take one off."""
        games = self.read()
        for game in games.findall("game"):
            name = (game.findtext("path") or "").removeprefix("./")
            if name != EMPTY and edit(name, game) is False:
                games.remove(game)
        self.write(games)

    def number(self) -> None:
        order = {work_id: i for i, (work_id, _) in enumerate(self.entries(), 1)}
        self.change(lambda work_id, game: put(game, "sortname", f"{order.get(work_id, 999):03d}"))

    def upload_folder(self, token: str) -> Path:
        if not re.fullmatch(r"[0-9a-f]{16}", token):
            raise Problem("Invalid upload. Reload the page and try again.")
        return self.incoming / token

    def add(self, token: str, title: str, artist: str, year: str, medium: str) -> None:
        folder = self.upload_folder(token)
        sent = {p.name: p for p in folder.iterdir()} if folder.is_dir() else {}
        work = next((sent[n] for n in ("work.png", "work.jpg", "work.mp4") if n in sent), None)
        if not work or (work.suffix == ".mp4" and "poster.jpg" not in sent):
            raise Problem("Upload incomplete. Try again.")
        title, artist, year = clean(title) or "Untitled", clean(artist), year_of(year)
        with self.writing():
            root = self.root
            (root / "images").mkdir(parents=True, exist_ok=True)
            base = slug = slugify(title)
            count = 2
            while any((root / f"{slug}{end}").exists() for end in (".png", ".jpg", ".mp4")):
                slug, count = f"{base}-{count}", count + 1
            media = root / (slug + work.suffix)
            image = media
            if work.suffix == ".mp4":
                image = root / "images" / f"{slug}.jpg"
                os.replace(sent["poster.jpg"], image)
            os.replace(work, media)
            games = self.read()
            game = ET.SubElement(games, "game")
            put(game, "path", f"./{media.name}")
            put(game, "name", title)
            put(game, "sortname", "999")  # at the end, until they're numbered
            put(game, "image", f"./{image.relative_to(root).as_posix()}")
            put(game, "developer", artist)
            put(game, "genre", clean(medium))
            put(game, "releasedate", year and f"{year}0101T000000")
            self.write(games)
            self.number()
            self.show_hint()
        shutil.rmtree(folder, ignore_errors=True)

    def next_number(self, slug: str) -> int:
        numbers = (re.fullmatch(rf"{slug}-(\d+)\.png", p.name) for p in self.root.glob(f"{slug}-*.png"))
        return 1 + max((int(m[1]) for m in numbers if m), default=0)

    def add_print(self, png: bytes, title: str, medium: str, made: date, about: str) -> int:
        """Add a picture made in a game, and return its number. Commits the PNG before the menu
        entry. Doesn't replace a broken collection with a new one."""
        if ON_CONSOLE and not self.userdata.is_mount():
            raise OSError("Art storage is not mounted")
        root, slug = self.root, slugify(title)
        with self.writing():
            if shutil.disk_usage(root).free < KEEP_FREE + len(png):
                raise OSError("Not enough space")
            file = root / "gamelist.xml"
            games = ET.parse(file).getroot() if file.exists() else ET.Element("gameList")
            for game in games.findall("game"):
                if game.findtext("path") == f"./{EMPTY}":
                    games.remove(game)
            number = self.next_number(slug)
            image = root / f"{slug}-{number:04d}.png"
            game = ET.SubElement(games, "game")
            put(game, "path", f"./{image.name}")
            put(game, "image", f"./{image.name}")
            put(game, "name", f"{title} #{number:04d}")
            put(game, "sortname", f"{len(games):03d}")
            put(game, "genre", medium)
            put(game, "releasedate", made.strftime("%Y%m%dT000000"))
            put(game, "desc", about)
            out = image.open("xb")
            try:
                with out:
                    out.write(png)
                self.write(games)
            except OSError:
                image.unlink(missing_ok=True)
                raise
        return number

    def edit(self, work_id: str, title: str, artist: str, year: str) -> None:
        title, artist, year = clean(title), clean(artist), year_of(year)
        if not title:
            raise Problem("Title is required.")

        def edit(this: str, game: ET.Element) -> None:
            if this == work_id:
                put(game, "name", title)
                put(game, "developer", artist)
                put(game, "releasedate", year and f"{year}0101T000000")

        with self.writing():
            self.must_have([work_id])
            self.change(edit)

    def reorder(self, ids: list[str]) -> None:
        with self.writing():
            if sorted(ids) != sorted(i for i, _ in self.entries()):
                raise Problem("The list is out of date. Reload the page.")
            order = {work_id: i for i, work_id in enumerate(ids, 1)}
            self.change(lambda work_id, game: put(game, "sortname", f"{order.get(work_id, 999):03d}"))

    def remove(self, ids: list[str]) -> None:
        with self.writing():
            self.must_have(ids)
            doomed = {work_id: game for work_id, game in self.entries() if work_id in ids}
            self.change(lambda work_id, _: work_id not in doomed)
            root = self.root.resolve()
            for name, game in doomed.items():
                # Lists from before 1.1.0 also have a video without sound
                for each in filter(None, (name, game.findtext("image"), game.findtext("video"))):
                    path = (root / each).resolve()
                    if root in path.parents and not path.is_dir():  # the list could point somewhere else
                        path.unlink(missing_ok=True)
            self.number()
            self.show_hint()

    def must_have(self, ids: list[str]) -> None:
        if not set(ids) <= {work_id for work_id, _ in self.entries()}:
            raise Problem("This work is no longer on the console. Reload the page.")

    def show_hint(self) -> None:
        """With no art, show how to add some."""
        with self.lock:
            games = self.read()
            old = [g for g in games.findall("game") if (g.findtext("path") or "") == f"./{EMPTY}"]
            hint = self.root / EMPTY
            if self.entries():
                hint.unlink(missing_ok=True)
                if not old:
                    return
                for game in old:
                    games.remove(game)
            else:
                hint.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(HERE / EMPTY, hint)
                if old:
                    return
                game = ET.SubElement(games, "game")
                put(game, "path", f"./{EMPTY}")
                put(game, "name", "Add your art")
                put(game, "desc", f"Connect to a computer and open {CONSOLE}")
                put(game, "image", f"./{EMPTY}")
            self.write(games)


def put(game: ET.Element, tag: str, value: object) -> None:
    node = game.find(tag)
    if value in (None, ""):
        if node is not None:
            game.remove(node)
        return
    if node is None:
        node = ET.SubElement(game, tag)
    node.text = str(value)


# ---------------------------------------------------------------- the console


class Menu:
    """The menu, which reads the list again when asked."""

    def __init__(self, real: bool):
        self.real, self.timer, self.lock = real, None, threading.Lock()

    def busy(self) -> bool:
        """Whether a game or a video is open."""
        return self.real and GAME.exists()

    def refresh(self) -> None:
        """Soon, so that several changes in a row refresh it once."""
        with self.lock:
            if self.timer:
                self.timer.cancel()
            self.timer = threading.Timer(2, self.now)
            self.timer.daemon = True
            self.timer.start()

    def now(self) -> None:
        if not self.real:
            return
        try:
            urllib.request.urlopen("http://127.0.0.1:1234/", timeout=10).read()
        except OSError as error:
            print("menu:", error, flush=True)


def listed(folder: Path) -> dict:
    """The programs a folder has the licenses of, and where their source is."""
    try:
        return json.loads(next(folder.glob("*.json")).read_text(encoding="utf-8"))
    except (StopIteration, OSError, ValueError):
        return {"source": "", "programs": []}


def licenses() -> dict:
    page, system = map(listed, LICENSES)
    return {"page": page, "system": system | {"commit": first_line(LICENSES[1] / "commit")}}


def first_line(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8").strip().split("\n")[0]
    except OSError:
        return ""


def state(library: Library) -> dict:
    disk = shutil.disk_usage(library.userdata)
    battery = next((first_line(p) for p in Path("/sys/class/power_supply").glob("*/capacity")), "")
    with library.lock:
        works = library.works()
    return {
        "works": works,
        "free": max(0, disk.free - KEEP_FREE),
        "battery": int(battery) if battery.isdigit() else None,
        "software": first_line(HERE / "version"),
    }


def forget_wifi(userdata: Path) -> None:
    """Wi-Fi is off meanwhile, because it writes its networks back as it stops."""
    subprocess.run(["/etc/init.d/S42wifi", "stop"], capture_output=True, check=False)
    (userdata / "system/wpa_supplicant.conf").unlink(missing_ok=True)
    subprocess.run(["/etc/init.d/S42wifi", "start"], capture_output=True, check=False)


def reset(library: Library, menu: Menu, what: str) -> None:
    if what not in ("scores", "art", "everything"):
        raise Problem("Unknown reset option.")
    if menu.busy():
        raise Problem("Close the game or video open on the console, then try again.")
    saves = library.userdata / "saves" / "pygame"
    if what in ("scores", "everything"):
        for game in ("name-that-xcopy", "swing", "paper-cut"):
            (saves / f"{game}.save.json").unlink(missing_ok=True)
    if what in ("art", "everything"):
        library.remove([work_id for work_id, _ in library.entries()])
    if what == "everything":
        for file in saves.glob("meet.save.json*"):
            file.unlink()
        if menu.real:
            # The menu's picture of the owner
            cover = HERE.parent / "games/meet/cover.py"
            subprocess.run([sys.executable, "-B", cover, saves / "meet.save.json"], capture_output=True, check=False)
            forget_wifi(library.userdata)
        os.sync()


# ---------------------------------------------------------------- the page


class Handler(BaseHTTPRequestHandler):
    library: Library
    menu: Menu
    updater: Updater
    works: str
    hosts: tuple[str, ...]
    clients: tuple[str, ...]
    timeout = 60

    def log_message(self, *args) -> None:
        pass

    def reply(self, status: int, body: bytes, kind: str, cache: str = "no-store") -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.send_header("Content-Security-Policy", POLICY.format(works=self.works, updates=FROM))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def json(self, data: object, status: int = 200) -> None:
        self.reply(status, json.dumps(data).encode(), "application/json")

    def state(self) -> dict:
        return {**state(self.library), **self.updater.state(), "works_at": self.works}

    def allowed(self, changes: bool) -> bool:
        # The Host check stops a website from pointing its own name here, and the header one stops it
        # from sending changes: browsers don't let other sites add that header.
        ok = self.client_address[0] in self.clients and self.headers.get("Host") in self.hosts
        if self.client_address[0] == COMPUTER:
            has_address.set()
        if ok and changes:
            ok = self.headers.get("X-Art-Console") == "1"
        if not ok:
            self.close_connection = True
            self.json({"problem": "This page is only available over USB."}, 403)
        return ok

    def do_GET(self) -> None:
        if not self.allowed(False):
            return
        path = unquote(urlsplit(self.path).path)
        if path == "/api/state":
            return self.json(self.state())
        if path == "/api/licenses":
            return self.json(licenses())
        if path.startswith("/licenses/"):
            # Only names in the lists, so nothing else can be read
            name = path.removeprefix("/licenses/")
            file = next((folder / name for folder in LICENSES for p in listed(folder)["programs"] if p["file"] == name), None)
            if not file or not file.is_file():
                return self.reply(404, b"Not found", "text/plain")
            return self.reply(200, file.read_bytes(), "text/plain; charset=utf-8", "no-cache")
        root, name = HERE / "www", path.lstrip("/") or "index.html"
        if path.startswith("/art/"):
            root, name = self.library.root, path.removeprefix("/art/")
        try:
            file = (root / name).resolve()
            fine = root.resolve() in file.parents and file.is_file() and file.suffix in TYPES
            # Nothing in the art folder may run here. Only its pictures are shown.
            if root.name != "www" and file.suffix not in (".png", ".jpg"):
                fine = False
        except (OSError, ValueError):
            fine = False
        if not fine:
            return self.reply(404, b"Not found", "text/plain")
        cache = "max-age=604800" if "ffmpeg" in file.parts else "no-cache"
        self.reply(200, file.read_bytes(), TYPES[file.suffix], cache)

    def do_PUT(self) -> None:
        if not self.allowed(True):
            return
        self.close_connection = True
        try:
            parts = urlsplit(self.path).path.split("/")
            if parts[1:] == ["api", "update"]:
                if self.menu.busy():
                    raise Problem("Close the game or video open on the console, then try again.")
                self.updater.install(self.rfile, self.size())
                return self.json({})
            if parts[1:3] == ["api", "work"] and len(parts) > 4:
                self.receive_work(parts[3], unquote("/".join(parts[4:])))
                return self.json({})
            if len(parts) != 5 or parts[1:3] != ["api", "files"] or parts[4] not in FILES:
                raise Problem("Unsupported file type.")
            self.receive(self.library.upload_folder(parts[3]), parts[4])
            self.json({})
        except (Problem, Refused) as problem:
            self.drain()
            self.json({"problem": str(problem)}, 400)

    def drain(self) -> None:
        """Read the rest of what's being sent. If the console hangs up while a browser is still sending,
        the page only learns that the connection was lost, and not why."""
        size = self.headers.get("Content-Length", "")
        left = int(size) if size.isdigit() else 0
        try:
            self.connection.settimeout(2)  # some of it was read before, so the end isn't known
            while left > 0 and (data := self.rfile.read1(1 << 20)):
                left -= len(data)
            self.connection.settimeout(self.timeout)
        except OSError:
            pass

    def receive_work(self, token: str, name: str) -> None:
        """One file of an HTML work, to run in the owner's browser while it's converted."""
        folder = self.library.upload_folder(token)
        file = (folder / name).resolve()
        if folder.resolve() not in file.parents or len(name) > 400:
            raise Problem("Invalid upload. Reload the page and try again.")
        if self.headers.get("Content-Length") == "0":
            file.parent.mkdir(parents=True, exist_ok=True)
            return file.write_bytes(b"")
        self.save(file)

    def size(self) -> int:
        try:
            size = int(self.headers.get("Content-Length", ""))
        except ValueError:
            raise Problem("Missing file size.") from None
        if size <= 0:
            raise Problem("The file is empty.")
        return size

    def save(self, part: Path) -> bytes:
        """Keep what's being sent, and return how it begins."""
        left = self.size()
        if left > shutil.disk_usage(self.library.userdata).free - KEEP_FREE:
            raise Problem("Not enough space on the console. Remove some art first.")
        part.parent.mkdir(parents=True, exist_ok=True)
        begins = b""
        try:
            with part.open("wb") as out:
                while left > 0:
                    data = self.rfile.read(min(left, 1 << 20))
                    if not data:
                        raise Problem("Connection lost during upload.")
                    begins = begins or data[:12]
                    out.write(data)
                    left -= len(data)
        except (Problem, OSError):
            part.unlink(missing_ok=True)
            raise
        return begins

    def receive(self, folder: Path, name: str) -> None:
        part = folder / f".{name}"
        begins = self.save(part)
        real = begins[4:8] == b"ftyp" if name.endswith(".mp4") else begins.startswith(FILES[name])
        if not real:
            part.unlink()
            raise Problem("The file contents do not match its type.")
        os.replace(part, folder / name)

    def do_POST(self) -> None:
        if not self.allowed(True):
            return
        try:
            size = int(self.headers.get("Content-Length") or 0)
            if not 0 < size < 1 << 20:
                raise ValueError
            sent = json.loads(self.rfile.read(size))
            library, action = self.library, urlsplit(self.path).path
            if action == "/api/add":
                library.add(str(sent["token"]), sent.get("title"), sent.get("artist"), sent.get("year"), sent.get("medium"))
            elif action == "/api/edit":
                library.edit(str(sent["id"]), sent.get("title"), sent.get("artist"), sent.get("year"))
            elif action == "/api/order":
                library.reorder([str(i) for i in sent["ids"]])
            elif action == "/api/remove":
                library.remove([str(sent["id"])])
            elif action == "/api/work/done":
                shutil.rmtree(library.upload_folder(str(sent["token"])), ignore_errors=True)
                return self.json({})
            elif action == "/api/update/check":
                if self.menu.busy():
                    raise Problem("Close the game or video open on the console, then try again.")
                header, _ = self.updater.check(base64.b64decode(sent["start"]))
                self.updater.ready(header)
                return self.json({"version": header["version"], "build": header["build"], "notes": header["notes"]})
            elif action == "/api/reset":
                reset(library, self.menu, str(sent["what"]))
            else:
                return self.json({"problem": "Not found"}, 404)
            self.menu.refresh()
            self.json(self.state())
        except (Problem, Refused) as problem:
            self.json({"problem": str(problem)}, 400)
        except (ValueError, KeyError, TypeError, AttributeError):
            self.json({"problem": "Invalid request. Reload the page."}, 400)


class WorkHandler(BaseHTTPRequestHandler):
    """Serves an HTML work while it's converted, and nothing else.

    A work is someone else's code. On a port of its own it can use its own files, but it can't read the
    page or send it changes.
    """

    library: Library
    page: str
    hosts: tuple[str, ...]
    clients: tuple[str, ...]
    timeout = 60

    def log_message(self, *args) -> None:
        pass

    def do_GET(self) -> None:
        path = unquote(urlsplit(self.path).path)
        body = None
        if self.client_address[0] in self.clients and self.headers.get("Host") in self.hosts:
            body = self.find(path)
        self.send_response(404 if body is None else 200)
        body = body or b""
        self.send_header("Content-Type", TYPES.get(Path(path).suffix.lower()) or mimetypes.guess_type(path)[0] or "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", f"frame-ancestors {self.page}")
        self.end_headers()
        self.wfile.write(body)

    def find(self, path: str) -> bytes | None:
        if path == "/capture.js":
            return (HERE / "www/capture.js").read_bytes()
        token, _, name = path.lstrip("/").partition("/")
        try:
            folder = self.library.upload_folder(token).resolve()
            file = (folder / name).resolve()
            if folder not in file.parents or not file.is_file():
                return None
        except (Problem, OSError, ValueError):
            return None
        body = file.read_bytes()
        if file.suffix.lower() in (".html", ".htm"):
            # Before any script of its own, but after the doctype, which has to be first.
            start = re.match(rb"\s*(<!doctype[^>]*>)?\s*(<html[^>]*>)?\s*(<head[^>]*>)?", body, re.IGNORECASE).end()
            body = body[:start] + b'<script src="/capture.js"></script>' + body[start:]
        return body


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def server_bind(self) -> None:
        # Without this, it can't start again for a minute after someone used the page.
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        # The address only exists while the cable's adapter does, so don't insist on it.
        if sys.platform == "linux":
            self.socket.setsockopt(socket.IPPROTO_IP, getattr(socket, "IP_FREEBIND", 15), 1)
        socket.socket.bind(self.socket, self.server_address)
        self.server_name, self.server_port = self.server_address[:2]

    def handle_error(self, request, client_address) -> None:
        if not isinstance(sys.exception(), (ConnectionError, TimeoutError)):
            super().handle_error(request, client_address)


# ---------------------------------------------------------------- the computer's address


def dhcp_answer(asked: bytes) -> bytes | None:
    """What to say to a computer asking for an address (RFC 2131). There's only one to give."""
    if len(asked) < 241 or asked[0] != 1 or asked[236:240] != b"\x63\x82\x53\x63":
        return None
    options, i = {}, 240
    while i < len(asked) and asked[i] != 255:
        if asked[i] == 0:
            i += 1
            continue
        if i + 1 >= len(asked):
            return None
        options[asked[i]] = asked[i + 2 : i + 2 + asked[i + 1]]
        i += 2 + asked[i + 1]
    console, computer = socket.inet_aton(CONSOLE), socket.inet_aton(COMPUTER)
    kind = options.get(53)
    if options.get(54, console) != console:
        return None  # it chose another server
    give, extra = computer, [(1, socket.inet_aton(MASK)), (51, struct.pack("!I", 3600))]
    if kind == b"\x01":
        say = 2  # offer
    elif kind == b"\x03":
        wants = options.get(50) or asked[12:16]
        say = 5 if wants == computer else 6  # yes, or no: ask again
        if say == 6:
            give, extra = bytes(4), []
    elif kind == b"\x08":
        say, give, extra = 5, bytes(4), extra[:1]
    else:
        return None
    # No router and no name servers, so the computer keeps using its own internet connection.
    head = struct.pack(
        "!4B4s2s2s4s4s4s4s", 2, 1, 6, 0, asked[4:8], bytes(2), asked[10:12], asked[12:16], give, console, bytes(4)
    )
    body = b"".join(bytes([k, len(v)]) + v for k, v in [(53, bytes([say])), (54, console), *extra])
    return (head + asked[28:44] + bytes(192) + b"\x63\x82\x53\x63" + body + b"\xff").ljust(300, b"\0")


def cable() -> str | None:
    for file in Path("/sys/class/net").glob("*/address"):
        if first_line(file).startswith(ADAPTER):
            return file.parent.name
    return None


has_address = threading.Event()  # the computer on the cable


def ip(*args: str) -> None:
    subprocess.run(["ip", *args], capture_output=True, check=False)


def scripts_connected() -> bool:
    """Whether someone is on the console over the cable, with SSH."""
    try:
        lines = [line.split() for line in Path("/proc/net/tcp6").read_text().splitlines()[1:]]
    except OSError:
        return False
    # Its address starts fe80, the port is 22 and the state is connected.
    return any(line[1].startswith("000080FE") and line[1].endswith(":0016") and line[3] == "01" for line in lines)


def ask_again(name: str) -> None:
    """Look unplugged for a moment, so the computer asks for an address.

    One that was plugged in before this was running has asked already, and given up.
    """
    ip("link", "set", name, "down")
    time.sleep(1)
    ip("link", "set", name, "up")
    # That dropped the console's own addresses. fe80::1 is for SSH.
    ip("-6", "addr", "add", "fe80::1/64", "dev", name)
    ip("addr", "add", f"{CONSOLE}/{PREFIX}", "dev", name)


def look_after_cable() -> None:
    """Keep the console's address on the cable, and give the computer its own. Forever."""
    patience = time.monotonic() + 20
    while True:
        name = cable()
        if not name:
            time.sleep(3)
            continue
        try:
            ip("addr", "add", f"{CONSOLE}/{PREFIX}", "dev", name)
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                s.setsockopt(socket.SOL_SOCKET, getattr(socket, "SO_BINDTODEVICE", 25), name.encode() + b"\0")
                s.bind(("", 67))
                s.settimeout(5)
                until = time.monotonic() + 30  # then check the address is still there
                while time.monotonic() < until and cable() == name:
                    try:
                        answer = dhcp_answer(s.recv(2048))
                    except TimeoutError:
                        plugged_in = first_line(Path(f"/sys/class/net/{name}/carrier")) == "1"
                        if (
                            plugged_in
                            and not has_address.is_set()
                            and time.monotonic() > patience
                            and not scripts_connected()
                        ):
                            patience = time.monotonic() + 300
                            ask_again(name)
                        continue
                    if answer:
                        s.sendto(answer, ("255.255.255.255", 68))
                        has_address.set()
        except OSError as error:
            print("cable:", error, flush=True)
            time.sleep(3)


def main() -> None:
    test = sys.argv[1:2] == ["--test"]
    userdata = Path(sys.argv[2] if test else "/userdata")
    if not test and not userdata.is_mount():
        sys.exit("ART-DATA is not mounted. Cannot store art on the system partition.")
    library = Library(userdata)
    with library.writing():
        library.show_hint()
    shutil.rmtree(library.incoming, ignore_errors=True)  # from uploads that stopped
    Handler.library, Handler.menu = library, Menu(real=not test)
    Handler.updater = Updater(userdata, real=not test)
    address = ("127.0.0.1", 8010) if test else (CONSOLE, 80)
    Handler.hosts = ("127.0.0.1:8010",) if test else (CONSOLE,)
    Handler.clients = ("127.0.0.1",) if test else (COMPUTER, CONSOLE)
    page = f"http://{Handler.hosts[0]}"
    works = ("127.0.0.1", 8011) if test else (CONSOLE, WORKS)
    Handler.works = "http://{}:{}".format(*works)
    WorkHandler.library, WorkHandler.page = library, page
    WorkHandler.hosts, WorkHandler.clients = ("{}:{}".format(*works),), Handler.clients
    try:
        threading.Thread(target=Server(works, WorkHandler).serve_forever, daemon=True).start()
    except OSError as error:
        print("works:", error, flush=True)  # the rest of the page still works
    if not test:
        threading.Thread(target=look_after_cable, daemon=True).start()
    Server(address, Handler).serve_forever()


if __name__ == "__main__":
    main()
