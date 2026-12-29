# Art Console spec

An **Anbernic RG SP** that shows a digital art collection offline and plays a few artist-made games. A builder sets one up from a blank SD card with this repository. The collector who receives it adds art with a USB cable and a browser.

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
4. **Convert on the computer, not the device.** `tools/build_collection.py` writes files the device can show directly, and the owner page does the same in the browser. Both use the same conversion rules, so change them together.
5. **Consoles ship with no art, and the art belongs to the owner.** A normal deploy never changes it.
6. **Stay inside `/userdata`.** The theme, menu entries and art all live there, so OS updates leave them alone. The one exception is the cable's `/boot/boot-custom.sh`, which Batocera's updater skips by name.

## Design

The spec sheet from marcopeyfuss.com: black on white, one line weight, Host Grotesk and Geist Mono, and `#FFE500` as the only color. Adjusted for a small, dense screen:

- 2px rules instead of 1px.
- 18px or larger for all text.
- Artist, year and medium have no labels, to save space.

## Art formats

| Source | On the device |
|---|---|
| Stills | PNG or JPEG, up to 1440×960 so zooming stays sharp |
| Stills 256px or smaller | Treated as pixel art: scaled by whole numbers with hard edges |
| GIFs and videos | H.264 MP4 at up to 720×480, 30 fps |
| SVG and HTML | Converted on the owner page to a still or a video of up to 20 seconds, repeated like other videos |

## Games

TIC-80, PICO-8, pygame and Ports are grouped under one Games row. TIC-80's 240×136 screen fits exactly 3× at 720×408. PICO-8 fits 3× at 384×384.

## Meeting other consoles

`games/meet/`, on its own row of the home screen. Consoles do not pair or connect. Each one broadcasts a 22-byte card over Bluetooth LE and listens for others.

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

## USB connection

- **The console acts as a USB network adapter**, so ssh and rsync work as they do over Wi-Fi. Batocera's kernel supports this, but it is not enabled by default.
- **It starts from `/boot/boot-custom.sh`**, a hook provided by Batocera. The boot partition is readable on a Mac, so it can be added before first boot.
- **Both ends use link-local IPv6 addresses**, which need no configuration and cannot conflict with a home network. The console is always `fe80::1`.
- **The scripts find it by hardware address**, which starts with `02:ac:01` on the computer's end. The rest comes from the SD card's serial number.
- **The adapter's name starts with `p2p`**, which Batocera's network manager ignores. That network manager allows one connection type at a time and could otherwise disable Wi-Fi.

## Owner page

The source is in `device/page/`. It is installed in `/userdata/system/art-console/` and started by a Batocera service.

- **Address:** the console serves the page at `http://10.10.10.10` and assigns `10.10.10.9` to the computer over DHCP. It does not advertise a route or DNS servers, so the computer keeps its own internet connection.
- **DHCP retry:** a computer that was connected before the service started may have stopped requesting an address. After 20 seconds without a request, the console drops the link briefly to trigger a new one. It does not do this while a script is connected.
- **Conversion runs in the browser**, using canvas for images and ffmpeg.wasm for GIFs and videos. The console has 1 GB of memory and a slow CPU. ffmpeg.wasm (35 MB) is served from the console, so no internet access is needed.
- **SVG and HTML works** are converted in the browser too (`www/convert.js`). The console serves an HTML work from port 81, which browsers treat as a different website, so its code cannot reach the page. `www/capture.js` runs inside the work and replaces its clock: while capturing, time moves one frame at a time, so slow works still make smooth video. Works used to run live on the console, which took a 600 MB browser and was slow.
- **Access:** the server accepts requests only from the USB address, checks the Host header, and requires a custom header on changes to block requests from other websites. There is no password, so anyone with the console and a cable has access.
- **Storage:** the page reads and writes the same `gamelist.xml` files as EmulationStation. There is no separate database.
- **Safari on Macs:** macOS blocks other browsers from local addresses until the user grants Local Network permission. The on-screen instructions recommend Safari.
- **Empty state:** EmulationStation hides empty systems, so a console with no art shows a card with setup instructions.

## Updates

Pushing a version tag starts a GitHub Actions workflow that builds and signs an update with `tools/release.py` and creates a GitHub release. The owner page downloads it and sends it to the console, where `device/page/server.py` verifies it and `device/update/install.py` installs it.

- **Signature:** Ed25519. Each console has the public key. The page has no password and the download comes from the internet, so the signature is the only thing that makes an update trusted. Older versions are refused.
- **Private key:** a secret in the repository's `release` environment, which only version tags can use. The workflow pins its actions and Python packages, because they run next to the key.
- **Hosting:** each update is on its GitHub release, and the newest one is also on the `updates` branch, which the owner page reads through `raw.githubusercontent.com`. GitHub does not let other web pages download release files, so the page needs that copy. Opening the page sends one request to GitHub from the owner's computer.
- **Installer:** each update includes its own, so later updates can change how installation works. Files are replaced one at a time and the old ones are kept until the new page answers. Every step can be repeated, so an interrupted installation continues at the next boot.
- **Limits of the rollback:** it covers a page that does not start. It does not detect a broken theme or game, or a USB script that fails at the next boot. Test every update on a console before publishing it.
- **Not included:** the not xcopy images (149 MB, and not in this repository) and the video converter (33 MB, included only when its version changes). A console with different not xcopy images keeps its current version of the game.

## Known problems

- **Waking with Wi-Fi connected freezes the RG SP** on Batocera 44 ([report](https://github.com/batocera-linux/batocera.linux/issues/16679)). The scripts in `device/sleep/` turn Wi-Fi off before sleep and back on after, which fixed it on this unit. Try without them after a Batocera update.

## Untested

- **USB after sleep.** USB works, and Wi-Fi stays connected alongside it. Reconnecting after sleep is untested.
- **Owner page on a console.** A Mac gets an address and loads the page. Still to test: menu refresh after changes, conversion in Safari and Firefox, and Windows.
- **SVG and HTML works on a console.** Conversion works in Chrome and in Safari's engine on a computer, but has not been tried over the cable.
- **Flashing a card.** `tools/make_card.py` has only been tested on a virtual disk.
- **Updates on hardware.** Tested in a Linux container, including power loss and rollback, but not on a console.
- **Setup and upgrades on hardware.** `device/upgrade.sh` and `device/new.sh` have only run against a simulated console.
- **not xcopy on the device.** Played only on a computer so far. Check the buttons, the speed of the animations, and loading between rounds. In Hard, check that three seconds a view is enough on the small screen.
- **meet between two consoles.** One console has shaken hands over Bluetooth, but no two have met. Check that the signal cutoff feels right, and that Bluetooth gamepads still reconnect after leaving meet.
- **Video on the device.** Playback speed and seamless repeats are untested on real hardware.
- **Text size.** Chosen from the pixel density, not from looking at the screen.

## Possible future work

- **Wallet import** on the owner page.
- **Unique passwords.** All consoles use Batocera's default password, which is a risk on Wi-Fi. Batocera can generate one per device (`system.security.enabled`).
