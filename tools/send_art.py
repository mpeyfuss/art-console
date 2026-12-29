#!/usr/bin/env python3
"""Send build/art to the console on the cable, through its owner page.

    uv run tools/build_collection.py            # makes build/art
    python3 tools/send_art.py                   # for a console with no art
    python3 tools/send_art.py --replace         # removes the art that's on it first

macOS asks once whether your terminal app may use the local network. Without that, it can't reach the
console, and Safari still can.
"""

import argparse
import json
import secrets
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ART = Path(__file__).resolve().parent.parent / "build" / "art"


def ask(url: str, method: str = "GET", body: object = None) -> dict:
    """body is a file to send, or anything else as JSON."""
    headers = {"X-Art-Console": "1"}
    if isinstance(body, Path):
        headers["Content-Length"] = str(body.stat().st_size)
        body = body.open("rb")
    elif body is not None:
        body = json.dumps(body).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(url, body, headers, method=method), timeout=300) as answer:
            return json.load(answer)
    except urllib.error.HTTPError as error:
        try:
            problem = json.load(error)["problem"]
        except (ValueError, KeyError):
            problem = str(error)
        sys.exit(f"\nThe console said: {problem}")
    except OSError as error:
        sys.exit(
            f"\nCould not reach {url.split('/api')[0]}: {getattr(error, 'reason', error)}\n"
            "Wake the console and connect it over USB. If it is, allow your terminal app in System Settings > "
            "Privacy & Security > Local Network."
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Send build/art to the console on the cable.")
    parser.add_argument("--replace", action="store_true", help="remove the art on the console first")
    parser.add_argument("--to", default="http://10.10.10.10", help="where the owner page is")
    args = parser.parse_args()
    api = args.to.rstrip("/") + "/api"

    if not (ART / "gamelist.xml").is_file():
        sys.exit("There is no art to send. Run tools/build_collection.py first.")
    works = ET.parse(ART / "gamelist.xml").getroot().findall("game")
    files = [(ART / (work.findtext("path") or ""), ART / (work.findtext("image") or "")) for work in works]
    if missing := [str(file) for pair in files for file in pair if not file.is_file()]:
        sys.exit("Missing, so nothing was sent. Run tools/build_collection.py again:\n  " + "\n  ".join(missing))

    state = ask(f"{api}/state")
    if state["works"] and not args.replace:
        sys.exit(f"The console already has {len(state['works'])} works. Pass --replace to remove them first.")
    size = sum(file.stat().st_size for pair in files for file in set(pair))
    if size > state["free"]:
        sys.exit(f"The art takes {size / 1e6:.0f} MB, and the console has {state['free'] / 1e6:.0f} MB free.")
    for work in state["works"]:
        ask(f"{api}/remove", "POST", {"id": work["id"]})

    for number, (work, (file, image)) in enumerate(zip(works, files, strict=True), 1):
        title = work.findtext("name") or file.stem
        print(f"{number:3d}/{len(works)}  {title}")
        token = secrets.token_hex(8)
        ask(f"{api}/files/{token}/work{file.suffix}", "PUT", file)
        if file.suffix == ".mp4":
            ask(f"{api}/files/{token}/poster.jpg", "PUT", image)
        ask(
            f"{api}/add",
            "POST",
            {
                "token": token,
                "title": title,
                "artist": work.findtext("developer"),
                "year": (work.findtext("releasedate") or "")[:4],
                "medium": work.findtext("genre"),
            },
        )
    print(f"{len(works)} works, {size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
