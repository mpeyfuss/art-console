# Art Console

A skin and an art collection for the [Anbernic RG SP](https://anbernic.com/products/rg-sp), running on [Batocera](https://batocera.org). The menu is Batocera's own EmulationStation. Nothing here replaces it.

| Folder | What it is |
|---|---|
| `theme/` | The skin, drawn as a spec sheet at 720×480 |
| `systems/` | The Art, Games and Meet rows in the menu |
| `tools/` | Turns a folder of art into something the menu can show |
| `games/` | Games made for this device |
| `device/` | Copy to the device, fix its sleep, and report what's on it |
| `preview/` | Render the skin on your computer |

`spec.md` has the decisions and what is still unproven.

## Buttons

The same everywhere: **A** opens, confirms or interacts, and **B** goes back or closes. X and Y are extras, labeled on screen in the games. **Function + Start** closes any game or live piece.

## Add art

Needs [uv](https://docs.astral.sh/uv/), plus ffmpeg for GIFs and videos and Google Chrome for HTML and SVG.

1. Put images, GIFs, videos, SVGs and HTML in `collection/`. It is ignored by git.
2. Optional: copy `collection.example.toml` to `collection/collection.toml` to set titles, artists, years and order.
3. Build it:

```bash
uv run tools/build_collection.py
```

Batocera's viewer closes when a video ends, so anything shorter than two minutes is repeated to at least that length. Change it with `--min-seconds`.

Videos with sound play it when you open them full screen, and stay silent in the list. This needs **Enable Video Preview Audio** on, under **Start > Sound Settings**, which `device/deploy.sh settings` does.

### HTML and SVG

These run live on the device, listed in Art with everything else. Batocera has no browser, so build a small one first. It's [Cog](https://github.com/Igalia/cog), from Debian's packages, and `device/deploy.sh` copies it over the first time it's needed. It takes about 600 MB of the card.

```bash
uv run tools/build_browser.py
```

- A piece is one `.svg` or `.html` file. If it loads other files, put them all in a folder with an `index.html`.
- **B** closes a piece, as it does images and videos. So does **Function + Start**.
- The background is black unless the piece paints its own. Set `background = "white"` in `collection.toml` to change it.
- SVGs fill the screen. A page made for one fixed size, up to four times the screen, is shrunk to fit. If that guesses wrong, set `size = [1000, 1000]`; `size = [720, 480]` turns it off.
- Pieces can read the buttons as a gamepad or as keys: the D-pad is the arrow keys, A is X, X is Space, Y is Z, Start is Enter and Select is Escape.
- There's no mouse, so A also clicks the middle of the piece.
- If a page reads settings from its address, as many generative works do, put them in `collection.toml`: `query = "seed=123"`.
- Sound is blocked until the first button press, as in any browser, and the speaker barely carries low notes.
- Pieces can use the network. The builder tells you which ones do.
- Not supported: MP4 video inside a page, and fonts the piece doesn't bring itself beyond DejaVu.
- Only add pieces you trust. The browser runs without its usual sandbox.

If one misbehaves, `device/browser.sh` runs test pages, saves screenshots, frame rates and logs to `build/browser/test/`, and adds a **Web** row with those pages. The next `device/deploy.sh` takes the row off. `device/browser.sh remove` deletes the browser.

## not xcopy

Is this picture by [XCOPY](https://xcopy.art), or a remix by someone else? Each one starts close up and pulls back twice. The artist and title come up after every answer. Up and down on the first screen pick a mode, and each keeps its own best score:

- **Classic**: ten pictures. A right answer is worth 3 points, then 2, then 1. The last view is the whole picture, and it waits for you.
- **Hard**: ten pictures, scored the same, but closer up, never shown whole, and with none of the easy ones. After nine seconds it counts as a miss.
- **Streak**: keep going until you miss one. After ten in a row, the views are the ones from Hard.

```bash
uv run tools/build_not_xcopy.py   # downloads the art, about 580 MB, once
device/deploy.sh games
```

It appears under Games, as the only pygame entry: `systems/` points pygame at `/userdata/roms/art-games`, so Batocera's samples aren't listed. If it doesn't, run `device/deploy.sh settings`.

As with art, `device/deploy.sh games` leaves only this project's games in that folder and deletes any others. Saves are kept.

To play on a computer, with the arrow keys, A, B, X and Y:

```bash
uv run --python 3.13 --with pygame==2.6.1 python "build/not-xcopy/not xcopy.pygame"
```

The works, credits and difficulty (1 to 3) are in `games/not-xcopy/works.json`. All of them come from XCOPY's own site: his from [Works](https://xcopy.art/works), the remixes from [Creative Commons](https://xcopy.art/creative-commons). Remix titles are taken from their filenames there, so some may not be the artist's exact title. The close-ups and time limits for each mode are at the top of `games/not-xcopy/not xcopy.pygame`.

## meet

Shake hands with someone else's console over Bluetooth, and keep each other's pictures.

1. In **Edit**, make a picture and pick a name. The first time you open **Shake hands**, it asks for these too.
2. Open **Shake hands**. When another console that has it open is close, that person appears next to you. If there are several, left and right switch between them.
3. Both of you hold **A**. You're friends once each console has heard the other.

**Y** lists your friends. Consoles only broadcast while the meeting screen is open, and what they send is public: the name, the picture, and a made-up number that stays the same for each console. Nothing is signed, so a card can be copied.

The pictures are 24×24 portraits after [CryptoPunks](https://cryptopunks.app), shaded with the dot patterns of terminal block characters. Each one is a single 32-bit code, so that's all a console has to send.

It has its own row on the home screen, and there's nothing to build. `device/deploy.sh meet` copies it over.

With only one console, a Mac can be the other person. Your terminal app needs permission to use Bluetooth:

```bash
uv run tools/meet_practice.py
```

To try it with no console at all, run these in two terminals. On a computer, copies of meet find each other without Bluetooth. The keys are the arrows, A, B, X and Y.

```bash
uv run --python 3.13 --with pygame==2.6.1 python "games/meet/shake hands.pygame"
```

```bash
MEET_SAVE=build/meet-two.json uv run --python 3.13 --with pygame==2.6.1 python "games/meet/shake hands.pygame"
```

## Preview the skin

Needs Docker. The first run compiles EmulationStation and takes a few minutes.

```bash
preview/preview.sh
```

Screenshots land in `build/preview/`. To look at something specific, pass the keys to press: `preview/preview.sh Return Down Down shot:third`. Return confirms, Escape goes back, F1 is Start.

## Set up the device

1. Download the **RG-SP** image from [batocera.org/download](https://batocera.org/download). Images for other models, including the RG34XX SP, are different.
2. Flash it to a spare microSD card. Keep the stock card as it is.
3. Boot, join Wi-Fi in the menu's network settings.
4. Leave the lid open until step 5 is done. Waking with Wi-Fi connected can freeze the device, and step 5 installs the fix (`device/sleep/`).
5. Copy everything over. The default password is `linux`.

```bash
device/deploy.sh
```

This also changes the menu's settings, so there's nothing to turn off by hand: it picks the skin, hides every system except Art, Games and Meet, removes the "All games" and "Favorites" rows, turns off the menu's music and clicks, turns on sound for videos, shows the battery on the home screen, makes A confirm and B go back as they do in the games, keeps left and right from jumping between sections, and stops the back button on the home screen from opening a list of manufacturers. The list is at the top of `device/settings.py`. It's applied again each time you copy everything, so change it there and not on the device. To apply only the settings, use `device/deploy.sh settings`.

The scripts look for a device named `AC1`. For one with another name, say which with `--to`. It works with every script in this section and with `device/browser.sh`:

```bash
device/deploy.sh --to AC2
```

If the name doesn't resolve, use the address: `--to 192.168.1.50`. To change the default for the whole terminal session, `export ART_CONSOLE_HOST=root@AC2.local`.

To see what the device really has (Python, Bluetooth, sleep states, buttons):

```bash
device/probe.sh
```

## Change the skin

Text and colors are at the top of `theme/theme.xml`. The home screen is `theme/views/home.xml` and the list screen is `theme/views/collection.xml`. The [theme reference](https://github.com/batocera-linux/batocera-emulationstation/blob/master/THEMES.md) covers every element, and [bindings](https://github.com/batocera-linux/batocera-emulationstation/blob/master/THEMES_BINDINGS.md) covers the `{game:name}` values.

Then `device/deploy.sh theme` copies only the skin.

The fonts are [Host Grotesk](https://github.com/Element-Type/HostGrotesk) and [Geist Mono](https://github.com/vercel/geist-font), under the SIL Open Font License (copies in `theme/fonts/`). `HostGrotesk-Display` is the semibold with tighter spacing built in, because EmulationStation can't adjust letter spacing. Characters a font doesn't have fall back to EmulationStation's own fonts.

## License

[MIT](LICENSE), except the fonts in `theme/fonts/`, which are under the SIL Open Font License. No artworks are included, and that goes for the art in not xcopy too: XCOPY's own works are CC0, but the remixes may not be.
