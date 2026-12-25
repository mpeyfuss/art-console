"""Runs on the device: give our games their pictures and details in the menu, and drop games that are gone."""

import os
import sys
import xml.etree.ElementTree as ET

ROMS = sys.argv[1] if len(sys.argv) > 1 else "/userdata/roms"
GAMES = {
    "art-games": [
        {
            "path": "./not xcopy.pygame",
            "name": "not xcopy",
            "desc": "Which pictures are by XCOPY, and which are remixes? Classic, Hard and Streak.",
            "image": "./not-xcopy/cover.png",
            "releasedate": "20261223T000000",
            "developer": "Art Console",
            "genre": "Quiz",
        },
    ],
    "art-meet": [
        {
            "path": "./shake hands.pygame",
            "name": "Shake hands",
            "sortname": "1",  # first, not in alphabetical order
            "desc": "Shake hands with someone else's console and keep their picture.",
            "image": "./meet/cover.png",
            "releasedate": "20261225T000000",
            "developer": "Art Console",
            "genre": "Friends",
        },
        {
            "path": "./edit.pygame",
            "name": "Edit",
            "sortname": "2",
            "desc": "Make the picture and name other people see.",
            "image": "./meet/you.png",
            "releasedate": "20261225T000000",
            "developer": "Art Console",
            "genre": "Portrait",
        },
    ],
}

for folder, games in GAMES.items():
    if not os.path.isdir(os.path.join(ROMS, folder)):
        continue
    file = os.path.join(ROMS, folder, "gamelist.xml")
    root = ET.parse(file).getroot() if os.path.exists(file) else ET.Element("gameList")
    for details in games:
        if not os.path.exists(os.path.join(ROMS, folder, details["path"])):
            continue
        game = next((g for g in root.findall("game") if (g.findtext("path") or "").lower() == details["path"]), None)
        if game is None:
            game = ET.SubElement(root, "game")
        for key, value in details.items():  # leaves play counts and other games alone
            field = game.find(key)
            if field is None:
                field = ET.SubElement(game, key)
            field.text = value
    # After the loop above, which corrects the path of a game that was renamed.
    for game in root.findall("game"):
        if not os.path.exists(os.path.join(ROMS, folder, game.findtext("path") or "")):
            print("Took off the list:", game.findtext("name") or game.findtext("path"))
            root.remove(game)
    ET.ElementTree(root).write(file + ".part", encoding="utf-8", xml_declaration=True)
    os.replace(file + ".part", file)
