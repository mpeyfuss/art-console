# Art Console spec

A personal prototype: an **Anbernic RG SP** that shows a digital art collection offline and plays a few artist-made games. It is for one person to hack on, not a product to ship.

## Hardware

| | |
|---|---|
| Model | RG SP (August 2026). Not the RG35XXSP or RG34XX SP |
| Screen | 3.4", 720×480, 3:2, about 254 PPI |
| Chip | Allwinner H700, 4× Cortex-A53, Mali-G31 |
| Memory | 1 GB |
| Wireless | Wi-Fi 5, Bluetooth 4.2 |
| Controls | D-pad, ABXY, L1/L2/R1/R2. No sticks |
| Storage | Two microSD slots |

From reviews, not measured. `device/probe.sh` reports what the unit actually has.

## Decisions

1. **Batocera 44, using its RG SP image.** Knulli has no RG SP release. ROCKNIX supports the RG SP and also uses EmulationStation, so it is the fallback.
2. **Skin the launcher, don't write one.** The interface is an EmulationStation theme.
3. **Art is a system in the menu.** Each work is an entry with an image, artist, year and medium. The `imageviewer` platform opens it in EmulationStation's built-in viewer, so there is no gallery app.
4. **Convert on the computer, not the device.** `tools/build_collection.py` writes files the device can show directly.
5. **Stay inside `/userdata`.** The theme, menu entries and art all live there, so OS updates leave them alone.

## Design

The spec sheet from marcopeyfuss.com: black on white, one line weight, Host Grotesk and Geist Mono, and `#FFE500` as the only color. Adjusted for a small, dense screen:

- 2px rules instead of 1px.
- 18px or larger for all text.
- Artist, year and medium have no labels, because the values explain themselves and space is short.

## Art formats

| Source | On the device |
|---|---|
| Stills | PNG or JPEG, up to 1440×960 so zooming stays sharp |
| Stills 256px or smaller | Treated as pixel art: scaled by whole numbers with hard edges |
| GIFs and videos | H.264 MP4 at up to 720×480, 30 fps |
| Generative HTML or SVG | Runs live in its own browser (`tools/build_browser.py`), listed in Art |

## Games

TIC-80, PICO-8, pygame and Ports are grouped under one Games row. TIC-80's 240×136 screen fits exactly 3× at 720×408. PICO-8 fits 3× at 384×384.

## Meeting other consoles

`games/meet/`, on its own row of the home screen. No pairing and no connection: each console repeats a 22-byte card over Bluetooth LE, and listens for others.

| Card | Bytes |
|---|---|
| Marker and format | 3 |
| This console's number | 4 |
| Who it's shaking hands with | 4 |
| Picture code | 4 |
| Name, up to 10 characters | 7 |

- **A handshake is two cards that name each other.** Both people have to hold A. Each console keeps answering for 5 seconds afterward, so the other one hears it too.
- **One loose signal cutoff** decides who is close enough (`CLOSE` in `handshake.py`).
- **It talks to the chip directly**, not through BlueZ, which listens in bursts and drops repeats. A default BlueZ broadcast reached a Mac only 11 times in 25 seconds; this one repeats about 10 times a second.
- **The lid has to be open**, because the console's sleep stops everything.
- **Picture codes are permanent.** Changing how a trait is drawn changes everyone's friends, so new drawings need a new version in `pfp.py`.

## Known problems

- **Waking with Wi-Fi connected freezes the RG SP** on Batocera 44 ([report](https://github.com/batocera-linux/batocera.linux/issues/16679)). The scripts in `device/sleep/` turn Wi-Fi off before sleep and back on after, which fixed it on this unit. Try without them after a Batocera update.

## Still unproven

- **not xcopy on the device.** Played only on a computer so far. Check the buttons, the speed of the animations, and loading between rounds. In Hard, check that three seconds a view is enough on the small screen.
- **meet between two consoles.** One console has shaken hands over Bluetooth, but no two have met. Check that the signal cutoff feels right, and that Bluetooth gamepads still reconnect after leaving meet.
- **Video on the device.** Playback speed and seamless repeats are untested on real hardware.
- **Text size.** Chosen from the pixel density, not from looking at the screen.

## Later, maybe

None of this is started, and the current design doesn't depend on it.

- **Wallet sync:** a server that fetches a collection and produces the same folder `build_collection.py` does.
- **Signed updates and device identity:** only worth it if other people get one.
