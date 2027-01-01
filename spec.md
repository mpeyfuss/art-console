# Art Console spec

An **Anbernic RG SP** that shows a digital art collection offline and plays a few artist-made games. A builder sets one up by writing the image from [art-console-os](https://github.com/mpeyfuss/art-console-os) to an SD card. The collector who receives it adds art with a USB cable and a browser.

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

From reviews, not measured.

## Decisions

1. **Our own system, built from source.** art-console-os has mainline Linux and only the programs we use, so it starts in seconds and nothing else is on screen.
2. **Our own menu.** It draws straight to the screen, with no desktop or launcher under it.
3. **Convert on the computer, not the device.** `tools/build_collection.py` writes files the device can show directly, and the owner page does the same in the browser. Both use the same conversion rules, so change them together.
4. **Consoles ship with no art, and the art belongs to the owner.** It is on its own partition, which writing a new image leaves alone.
5. **A console that is sold has no login.** Only builds without `ART_RELEASE=1` have SSH and a serial console, both over USB.

## Design

The spec sheet from marcopeyfuss.com: black on white, one line weight, Host Grotesk and Geist Mono, and `#FFE500` as the only color. Adjusted for a small, dense screen:

- 2px rules instead of 1px.
- 18px or larger for all text.
- Artist, year and medium have no labels, to save space.

## Sleep

The chip's firmware has no deep sleep, so with the lid closed the console still uses the battery: 44% in 8.4 hours one night, and 15% in a test of about an hour. After 15 minutes of that on battery it turns off. `keys.py` in art-console-os does this.

With the lid open, on battery, the screen goes dark after 5 minutes without a button, and the console turns off 10 minutes later. A work on the screen gets an hour before it goes dark, because it's there to be looked at. It doesn't sleep then, because the buttons may not wake it. Nothing goes dark on the cable.

## Art formats

| Source | On the device |
|---|---|
| Stills | PNG or JPEG, up to 1440×960 |
| Stills 256px or smaller | Treated as pixel art: scaled by whole numbers with hard edges |
| GIFs and videos | H.264 MP4 at up to 720×480, 30 fps |
| SVG and HTML | Converted on the owner page to a still or a video of up to 20 seconds, repeated like other videos |

Works can be zoomed in to four times. Stills are kept at twice the screen's size, so they stay sharp up to 2×. Videos are kept at the screen's size, because the console has to decode them, so they get softer right away.

## Games

Python with pygame, one file each. The console turns its buttons into key presses, so a game also runs on a computer. The menu lets go of the screen while a game is open and keeps its own picture up until the game draws.

One Line, Swing and Paper Cut save a drawing to Art only when the player asks, with `Library.add_print` in `page/server.py`. One Line and Swing draw at 1440×960 and scale the area around the pen down for the screen. Paper Cut keeps a mask of each sheet at screen size, and smooths them into a 1440×960 print at the end. The games, the menu and the owner page take the same file lock before changing the collection. The menu reads the list again when a game closes.

The menu can remove a work, with the owner page's own code. It asks first, and only A confirms, not Start.

## Meeting other consoles

`games/meet/`, on its own row of the home screen. Consoles do not pair or connect. Each one broadcasts a 23-byte card over Bluetooth LE and listens for others.

| Card | Bytes |
|---|---|
| Marker and format | 3 |
| This console's number | 4 |
| Who it's shaking hands with | 4 |
| Picture code | 4 |
| Offer number | 1 |
| Name, up to 10 characters | 7 |

- **A handshake is two cards that name each other.** Both people have to hold A. Each console keeps answering for 5 seconds afterward, so the other one hears it too. The offer number goes up each time a hand is held out, so a new offer in those 5 seconds isn't taken for the old one.
- **Card format 2** added the offer number. Consoles with 1.1.0 use format 1, and don't see the others.
- **One loose signal cutoff** decides who is close enough (`CLOSE` in `handshake.py`).
- **It talks to the chip directly**, not through BlueZ, which listens in bursts and drops repeats. A default BlueZ broadcast reached a Mac only 11 times in 25 seconds; this one repeats about 10 times a second.
- **The lid has to be open**, because the console's sleep stops everything.
- **Picture codes are permanent.** Changing how a trait is drawn changes everyone's friends, so new drawings need a new version in `pfp.py`.

## USB connection

- **The console acts as a USB network adapter** (NCM), which macOS, Windows and Linux know without a driver.
- **Its hardware address** starts with `02:ac:01` on the computer's end, and the rest comes from the SD card's serial number. `tools/console.py` finds the console by it.

## Owner page

The source is in `page/`. art-console-os installs and starts it.

- **Address:** the console serves the page at `http://10.10.10.10` and assigns `10.10.10.9` to the computer over DHCP. It does not advertise a route or DNS servers, so the computer keeps its own internet connection.
- **DHCP retry:** a computer that was connected before the service started may have stopped requesting an address. After 20 seconds without a request, the console drops the link briefly to trigger a new one. It does not do this while someone is connected with SSH.
- **Conversion runs in the browser**, using canvas for images and ffmpeg.wasm for GIFs and videos. The console has 1 GB of memory and a slow CPU. ffmpeg.wasm (35 MB) is served from the console, so no internet access is needed.
- **SVG and HTML works** are converted in the browser too (`www/convert.js`). The console serves an HTML work from port 81, which browsers treat as a different website, so its code cannot reach the page. `www/capture.js` runs inside the work and replaces its clock: while capturing, time moves one frame at a time, so slow works still make smooth video. Works used to run live on the console, which took a 600 MB browser and was slow.
- **Access:** the server accepts requests only from the USB address, checks the Host header, and requires a custom header on changes to block requests from other websites. There is no password, so anyone with the console and a cable has access.
- **Storage:** the page reads and writes `gamelist.xml`, which the menu reads. There is no database.
- **Safari on Macs:** macOS blocks other browsers from local addresses until the user grants Local Network permission. The on-screen instructions recommend Safari.
- **Empty state:** a console with no art shows a card with setup instructions.

## Versions

- **1.0.0** was a theme for Batocera.
- **1.1.0** is the first on our own system, for testing.
- **2.0.0** will be the first official version on our own system. It is not tagged yet.

art-console and art-console-os get the same tag, and the console shows art-console's.

## Updates

The card has two copies of the system. An update is a whole new system, about 330 MB, which the owner page writes over the copy that is not running (`page/update.py`). Art and saves are on their own partition.

- **Signed** with Ed25519, with the key from version 1.0.0. The signature covers a header with the version, build time and hash of the system. The console refuses other keys, other devices and older builds. GitHub makes and signs the file (`.github/workflows/release.yml`), from the tagged code and the system file in `os.json`.
- **Safe to interrupt.** The bootloader only starts the new system once it is complete and has been read back from the card. Its first megabyte is written last.
- **Goes back by itself.** The bootloader tries a new system three times. It counts as working once the menu and the owner page are up (`S95boot-ok` in art-console-os). A system that starts without them restarts the console, for the next try. One that freezes needs the power button.
- **Downloaded by the browser.** The console has no internet, so the owner page looks for updates and passes them on. They are on our own storage, because browsers cannot read files from GitHub releases. It only serves files: the console trusts the signature, not the place.
- **Not the bootloader.** It has no second copy, so updates leave it alone.

Version 1.0.0, a theme for Batocera, had its own signed updates: `tools/release.py`, `device/update/` and `device/page/update.pub` at its tag. Its consoles still look at the `updates` branch, so leave that as it is.

## Untested

- **Owner page with a console** in Firefox and on Windows.
- **SVG and HTML works on a console.** Conversion works in Chrome and in Safari's engine on a computer, but has not been tried over the cable.
- **Writing a card with `tools/make_card.py`.** It has only been tested on a virtual disk.
- **Going back from an update that doesn't start.** Tested in the console's system on a computer, but not with the real bootloader. Installing into both slots, and trying again after the cable was unplugged or the power was cut, worked on a console.
- **Zooming in on a work.** Tested on a computer, with the console's version of mpv, but not how smooth it is on a console.
- **The screen going dark**, and turning off after that, with the lid open.
- **Turning off by itself** after 15 minutes asleep, or at 3%. Turning off after an hour asleep worked on a console, before the time was shortened.

## Possible future work

- **Identity:** a key made by each console, and a list of the ones we made with their edition numbers.
- **Smaller updates**, without the art of name that xcopy when it has not changed.
- **A Wi-Fi screen.** Networks can only be added over SSH now, so Wi-Fi is off in consoles that are sold.
- **Wallet import** on the owner page.
