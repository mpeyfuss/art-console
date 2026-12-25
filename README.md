# Art Console

A theme, an art collection and games for the [Anbernic RG SP](https://anbernic.com/products/rg-sp), running on [Batocera](https://batocera.org) with its standard EmulationStation menu.

| Folder | What it is |
|---|---|
| `theme/` | The EmulationStation theme, designed for 720×480 |
| `systems/` | The Art, Games and Meet rows in the menu |
| `tools/` | The terminal UI, and scripts that flash SD cards and convert art |
| `games/` | Games for the console |
| `device/` | Scripts that deploy to and manage the console, and the owner page |
| `preview/` | Renders the theme on your computer |

See `spec.md` for design decisions and untested areas.

## Buttons

**A** opens, confirms or interacts. **B** goes back or closes. The games label X and Y on screen. **Function + Start** closes any game or HTML/SVG work.

## Owner page

New consoles ship with no art. The owner adds it from a web page served by the console:

1. Wake the console and connect it to a computer with a USB cable.
2. Open **http://10.10.10.10**. On a Mac, use Safari.
3. Drop images, GIFs or videos onto the page.

Files are converted in the browser, so the console does not need internet access. The page can also edit titles, artists and years, reorder and remove works, and reset the console.

- The page is only available over USB, not over Wi-Fi.
- On a Mac, other browsers fail with `ERR_ADDRESS_UNREACHABLE` until they have Local Network permission. Allow it when prompted, or in **System Settings > Privacy & Security > Local Network**, then reload.
- Videos can be up to 10 minutes long.
- HTML and SVG files are not supported on the page. Add them from this repository, as described below.
- Restart the console after **Reset everything**.
- **Software** on the page shows available updates and installs them. See [Publish updates](#publish-updates).

To develop the page without a console, serve it at http://127.0.0.1:8010 with `build/page-test` as storage:

```bash
tools/build_page.py && mkdir -p build/page-test && python3 build/page/server.py --test build/page-test
```

## Add art from this repository

Use this for your own console, or to ship a console with art installed. Requires [uv](https://docs.astral.sh/uv/), ffmpeg for GIFs and videos, and Google Chrome for HTML and SVG.

1. Put images, GIFs, videos, SVGs and HTML in `collection/`. It is ignored by git.
2. Optional: copy `collection.example.toml` to `collection/collection.toml` to set titles, artists, years and order.
3. Build it:

```bash
uv run tools/build_collection.py
```

4. Deploy it. This replaces all art on the console. If the art was edited on the owner page, the script stops; add `--replace` to overwrite it.

```bash
device/deploy.sh art
```

Batocera's viewer closes when a video ends, so videos shorter than two minutes are looped to at least that length. Use `--min-seconds` to change it.

Videos play sound full screen and are muted in the list. This requires **Start > Sound Settings > Enable Video Preview Audio**, which `device/deploy.sh settings` turns on.

### HTML and SVG

HTML and SVG works run live on the console and are listed in Art. Batocera does not include a browser, so build one first. It uses [Cog](https://github.com/Igalia/cog) from Debian packages. `device/deploy.sh art` installs it when needed (600 MB).

```bash
uv run tools/build_browser.py
```

- A work is a single `.svg` or `.html` file, or a folder with an `index.html` and its assets.
- **B** or **Function + Start** closes a work.
- The background is black unless the work sets its own. Set `background = "white"` in `collection.toml` to change it.
- SVGs fill the screen. Pages with a fixed size of up to four times the screen are scaled down to fit. To override the detected size, set `size = [1000, 1000]`. To disable scaling, set `size = [720, 480]`.
- Buttons are available as a gamepad or as keys: the D-pad is the arrow keys, A is X, X is Space, Y is Z, Start is Enter and Select is Escape.
- A also clicks the center of the work.
- To pass URL parameters, set `query = "seed=123"` in `collection.toml`.
- Audio is blocked until the first button press. The speaker has little low-frequency output.
- Works can use the network. The build output lists the ones that do.
- Not supported: MP4 video inside a page, and system fonts other than DejaVu.
- Only add works you trust. The browser runs without a sandbox.

To debug, run `device/browser.sh`. It runs test pages, saves screenshots, frame rates and logs to `build/browser/test/`, and adds a **Web** system with those pages. The next `device/deploy.sh` removes that system. `device/browser.sh remove` uninstalls the browser.

## not xcopy

Guess whether an image is by [XCOPY](https://xcopy.art) or a remix by another artist. Each image starts zoomed in and zooms out twice. The artist and title are shown after each answer. Up and down on the title screen select a mode. Each mode has its own high score:

- **Classic**: ten images. A correct answer scores 3, 2 or 1 points depending on the zoom level. The last level shows the full image with no time limit.
- **Hard**: ten images with the same scoring, tighter crops, no full view and no easy images. Nine seconds per image.
- **Streak**: continues until the first wrong answer. After ten correct answers it uses the Hard crops.

```bash
uv run tools/build_not_xcopy.py   # downloads the art, about 580 MB, once
device/deploy.sh games
```

It is listed under Games. `systems/` points pygame at `/userdata/roms/art-games`, which hides Batocera's sample games. If it is missing, run `device/deploy.sh settings`.

`device/deploy.sh games` deletes any other games in that folder. Saves are preserved.

To run it on a computer (arrow keys, A, B, X, Y):

```bash
uv run --no-project --python 3.13 --with pygame==2.6.1 python "build/not-xcopy/not xcopy.pygame"
```

The works, credits and difficulty (1 to 3) are in `games/not-xcopy/works.json`. The images come from XCOPY's site: originals from [Works](https://xcopy.art/works), remixes from [Creative Commons](https://xcopy.art/creative-commons). Remix titles are taken from filenames and may not match the artist's title. The crops and time limits for each mode are at the top of `games/not-xcopy/not xcopy.pygame`.

## meet

Exchange profile pictures with another console over Bluetooth.

1. In **Edit**, create a picture and choose a name. **Shake hands** also asks for these on first launch.
2. Open **Shake hands** on both consoles. Nearby players appear on screen. Left and right switch between them.
3. Both players hold **A**. Each console saves the other as a friend.

**Y** lists your friends. Consoles broadcast only while the meeting screen is open. The broadcast is public and contains the name, the picture and a random ID that is fixed per console. It is not signed, so it can be copied.

The pictures are 24×24 portraits after [CryptoPunks](https://cryptopunks.app), shaded with the dot patterns of terminal block characters. Each is encoded as a 32-bit number.

It has its own row on the home screen and needs no build step. Deploy it with `device/deploy.sh meet`.

To test with one console, a Mac can act as the second player. Your terminal app needs Bluetooth permission:

```bash
uv run tools/meet_practice.py
```

To test without a console, run these in two terminals. On a computer, instances find each other without Bluetooth. Controls: arrow keys, A, B, X, Y.

```bash
uv run --no-project --python 3.13 --with pygame==2.6.1 python "games/meet/shake hands.pygame"
```

```bash
MEET_SAVE=build/meet-two.json uv run --no-project --python 3.13 --with pygame==2.6.1 python "games/meet/shake hands.pygame"
```

## Preview the theme

Requires Docker. The first run compiles EmulationStation and takes a few minutes.

```bash
preview/preview.sh
```

Screenshots are saved to `build/preview/`. To capture a specific screen, pass the keys to press: `preview/preview.sh Return Down Down shot:third`. Return confirms, Escape goes back, F1 is Start.

## Set up a console

Run the terminal UI on a Mac. It lists every script in this repository and runs them in place:

```bash
uv run console
```

Build the not xcopy artwork once before the first setup: **Build > not xcopy art**.

**Setup > New console** takes a blank SD card to a working console with no art. It requires an SD card (8 GB or larger), a card reader and a USB-C cable. Wi-Fi is not used.

1. `tools/make_card.py` downloads Batocera (2.4 GB, cached), erases the SD card you select, writes the image and enables USB access. It only lists removable disks. Writing requires your Mac password. Use a spare card and keep the stock one.
2. Insert the card into the console, power it on, and connect it over USB. First boot takes a few minutes. Keep the lid open until setup finishes: waking with Wi-Fi connected can freeze a console without the sleep fix (`device/sleep/`).
3. `device/new.sh` installs everything except art and verifies the result. It logs in with Batocera's default password, `linux`, and prompts for a password only if that fails.

To set up several consoles, repeat with one connected at a time. They can share a hostname. Do not clone the card of a used console: the copy would include its Wi-Fi password, SSH keys and Meet identity.

On Linux or Windows, download the **RG-SP** image from [batocera.org/download](https://batocera.org/download) and flash it with any tool. Images for other models, including the RG34XX SP, are different. Then run `device/usb-card.sh` with the path of the card's boot volume.

### Update

Deploys everything except art. Art, scores and Meet friends are preserved.

```bash
device/deploy.sh
```

This also applies the menu settings in `device/settings.py`. They select the theme, hide every system except Art, Games and Meet, remove the "All games" and "Favorites" rows, turn off menu music and sounds, turn on video sound, show the battery on the home screen, set A to confirm and B to go back, stop left and right from switching systems, and disable the manufacturer list on the home screen. Every full deploy applies them again, so edit them in that file rather than on the console. To apply only the settings, run `device/deploy.sh settings`.

### Upgrade Batocera

Downloads the upgrade (2.3 GB) to this computer and installs it over USB or Wi-Fi. The console does not need internet access. Art, games, settings and saves are preserved.

```bash
device/upgrade.sh
```

Pass `butterfly` for the development release, or a version number such as `44`. Downloads are cached in `build/batocera/`.

### Connect over USB

Wake the console and connect its USB-C port to the computer. All scripts use USB when it is available. The computer keeps its own internet connection. macOS may ask you to allow the accessory the first time.

`tools/make_card.py` enables USB access on new cards. For a card that already has Batocera on it, run `device/usb-card.sh`. For a console that is already on Wi-Fi, run:

```bash
device/deploy.sh usb
```

To open a shell on the console:

```bash
device/ssh.sh
```

If the console is not detected, try another cable: some only carry power. You can also run `device/probe.sh` over Wi-Fi to see the USB status on the console.

### Connect over Wi-Fi

Without USB, the scripts connect to the hostname `batocera`, which is the Batocera default. Use `--to` for a different hostname or an IP address:

```bash
device/deploy.sh --to AC2
```

Use `--to usb` to require USB. To change the default for a terminal session, run `export ART_CONSOLE_HOST=root@AC2.local`.

To print a hardware and service report:

```bash
device/probe.sh
```

## Publish updates

Owners install software updates from the owner page. The page checks this repository for a new version, downloads it on the owner's computer and sends it to the console over USB. For a computer without internet access, send the owner the `.update` file and have them use **Install an update file** on the page.

An update contains everything `device/deploy.sh` installs, except the not xcopy images. It does not change the owner's art, scores, Meet profile or Wi-Fi networks. It does apply the menu settings in `device/settings.py` again. If the new version does not start, the console restores the previous one. If power is lost during installation, it continues at the next boot.

To release an update, tag a commit on `main` and push the tag:

```bash
git tag -a v1.2.0 -m "What changed, for owners"
```

```bash
git push origin v1.2.0
```

`.github/workflows/release.yml` then builds and signs the update, creates a GitHub release with the `.update` file, and offers it to owners. The first line of the tag message is shown on the owner page.

To test first, push a pre-release tag such as `v1.2.0-rc.1`. It creates a GitHub pre-release that owners are not offered. Download its `.update` file and install it on your own console with **Install an update file**. Then tag the same commit `v1.2.0`.

After building not xcopy with new images, commit `games/not-xcopy/images.sha256`. Updates do not include the images, and the game is only updated on consoles that have the same ones.

### Signing key

Consoles only install updates signed with your key. Set it up once, before you hand over a console:

1. Create the key. This saves the private key in `~/.config/art-console/update-key.pem`, protected by a passphrase, and the public key in `device/page/update.pub`.

```bash
uv run tools/release.py new-key
```

2. Commit the public key and run `device/deploy.sh` for each console. A console deployed without it cannot install updates.
3. On GitHub, open **Settings > Environments** and create an environment named `release`. Under **Deployment branches and tags**, choose **Selected branches and tags** and add a **tag** rule, `v*`.
4. Add two environment secrets: `UPDATE_KEY`, with the full contents of `update-key.pem`, and `UPDATE_KEY_PASSPHRASE`.
5. Save the private key and passphrase in a password manager, then delete `update-key.pem` from your computer. GitHub cannot show a secret again. Without a backup, a lost key means running `device/deploy.sh` for every console.

Anyone who can push to the repository can publish an update. To require approval for each run, add yourself under **Required reviewers** in the environment.

## Change the theme

Text and colors are at the top of `theme/theme.xml`. The home screen is `theme/views/home.xml` and the list screen is `theme/views/collection.xml`. The [theme reference](https://github.com/batocera-linux/batocera-emulationstation/blob/master/THEMES.md) covers every element, and [bindings](https://github.com/batocera-linux/batocera-emulationstation/blob/master/THEMES_BINDINGS.md) covers the `{game:name}` values.

To deploy only the theme, run `device/deploy.sh theme`.

The fonts are [Host Grotesk](https://github.com/Element-Type/HostGrotesk) and [Geist Mono](https://github.com/vercel/geist-font), under the SIL Open Font License (copies in `theme/fonts/`). `HostGrotesk-Display` is the semibold with tighter spacing built in, because EmulationStation can't adjust letter spacing. Characters a font doesn't have fall back to EmulationStation's own fonts.

## License

[MIT](LICENSE), except the fonts in `theme/fonts/`, which are under the SIL Open Font License. The owner page uses [ffmpeg.wasm](https://github.com/ffmpegwasm/ffmpeg.wasm), which is downloaded at build time and installed on each console. Part of it is licensed under the GPL, so distributing a console requires including that license and a link to the source. `ffmpeg/ABOUT.txt` on the console names the license and links to the source. No artworks are included, and that goes for the art in not xcopy too: XCOPY's own works are CC0, but the remixes may not be.
