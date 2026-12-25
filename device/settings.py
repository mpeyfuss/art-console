"""Runs on the device: set the menu's own settings, so nobody has to do it by hand.

Only the settings named here change. Edit SHOW and SETTINGS to choose your own.
"""

import os
import sys
import xml.etree.ElementTree as ET

USERDATA = sys.argv[1] if len(sys.argv) > 1 else "/userdata"
SYSTEMS = sys.argv[2] if len(sys.argv) > 2 else "/usr/share/emulationstation/es_systems.cfg"
FILE = os.path.join(USERDATA, "system/configs/emulationstation/es_settings.cfg")

# The systems to list. Every other one Batocera knows is hidden, not deleted.
SHOW = {"art", "games", "meet", "pygame"}

SETTINGS = {
    "audio.bgmusic": False,  # Frontend music
    "EnableSounds": False,  # Navigation sounds
    "VideoAudio": True,  # Video preview audio. Off would also mute videos opened full screen.
    "CollectionSystemsAuto": "",  # The "All games" and "Favorites" rows
    # On the home screen, the back button (A on the RG SP) opens a list to jump by whatever the
    # systems are sorted by. EmulationStation has no switch for that, but a sort it doesn't know
    # has no list, and falls back to sorting by name.
    "SortSystems": "name",
    # List live works among the others, not in a folder.
    "art.FolderViewMode": "never",
    "HiddenSystems": ";".join(
        sorted({s.findtext("name", "") for s in ET.parse(SYSTEMS).getroot().iter("system")} - SHOW - {""})
    ),
}
if os.path.isdir(os.path.join(USERDATA, "themes/art-console")):
    SETTINGS["ThemeSet"] = "art-console"

root = ET.parse(FILE).getroot() if os.path.exists(FILE) else ET.Element("config")
for name, value in SETTINGS.items():
    kind, text = ("bool", str(value).lower()) if isinstance(value, bool) else ("string", value)
    found = [node for node in root if node.get("name") == name]
    for node in found[1:]:
        root.remove(node)
    node = found[0] if found else ET.SubElement(root, kind)
    node.tag = kind
    node.set("name", name)
    node.set("value", text)
ET.indent(root, "\t")
os.makedirs(os.path.dirname(FILE), exist_ok=True)
ET.ElementTree(root).write(FILE + ".part", encoding="utf-8", xml_declaration=True)
os.replace(FILE + ".part", FILE)
