"""Runs on the device: give not xcopy its picture and details in the menu."""

import os
import sys
import xml.etree.ElementTree as ET

FOLDER = sys.argv[1] if len(sys.argv) > 1 else "/userdata/roms/art-games"
LIST = os.path.join(FOLDER, "gamelist.xml")
GAME = {
    "path": "./not xcopy.pygame",
    "name": "not xcopy",
    "desc": "Ten pictures. Which are by XCOPY, and which are remixes?",
    "image": "./not-xcopy/cover.png",
    "releasedate": "20261223T000000",
    "developer": "Art Console",
    "genre": "Quiz",
}

root = ET.parse(LIST).getroot() if os.path.exists(LIST) else ET.Element("gameList")
game = next((g for g in root.findall("game") if (g.findtext("path") or "").lower() == GAME["path"]), None)
if game is None:
    game = ET.SubElement(root, "game")
for key, value in GAME.items():  # leaves play counts and other games alone
    field = game.find(key)
    if field is None:
        field = ET.SubElement(game, key)
    field.text = value
ET.ElementTree(root).write(LIST + ".part", encoding="utf-8", xml_declaration=True)
os.replace(LIST + ".part", LIST)
