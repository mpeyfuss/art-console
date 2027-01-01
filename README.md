# Art Console

An [Anbernic RG SP](https://anbernic.com/products/rg-sp) that shows a digital art collection and plays a few games about art. It starts straight into its own menu: Art, Games and Meet.

| Repository | What's in it |
|---|---|
| art-console (this one) | The owner page, the games, the fonts, and tools for a Mac |
| [art-console-os](https://github.com/mpeyfuss/art-console-os) | The system: the menu, the buttons, the hardware support, and the build that makes the card image. It takes the page and games from here. |

See `spec.md` for design decisions and untested areas.

Version 1.0.0 was a theme for Batocera. To move a console from it to the Art Console OS, [write its card](#set-up-a-console) again. That erases the card, so add the art again afterward.

## Buttons

**A** opens, confirms or interacts. **B** goes back or closes. The games label X and Y on screen. **Menu + Start** closes any game. **Menu + volume** changes the brightness.

While a work is showing, hold **R2** to zoom in, up to four times, and **L2** to zoom out. The arrows move around a work that's zoomed in, and **B** shows all of it again. **L1** and **R1** always go to the previous and next work, as the arrows do when it isn't zoomed in. **A** pauses a video.

Close the lid to sleep. After 15 minutes asleep on battery, the console turns off, and an unfinished game is lost. The power button turns it on and off. It also turns off when the battery is down to 3%.

On battery, the screen goes dark after 5 minutes without a button press, or an hour while a work is showing. Any button brings it back. After 10 more minutes, the console turns off.

## Owner page

New consoles ship with no art. The owner adds it from a web page served by the console:

1. Wake the console and connect it to a computer with a USB cable.
2. Open **http://10.10.10.10**. On a Mac, use Safari.
3. Drop images, GIFs or videos onto the page.

Files are converted in the browser, so the console does not need internet access. The page can also edit titles, artists and years, reorder and remove works, and reset the console.

- The page is only available over USB, not over Wi-Fi.
- On a Mac, other browsers fail with `ERR_ADDRESS_UNREACHABLE` until they have Local Network permission. Allow it when prompted, or in **System Settings > Privacy & Security > Local Network**, then reload.
- Videos can be up to 10 minutes long.
- SVG and HTML works are converted to a still or an animation. See [SVG and HTML works](#svg-and-html-works).

To remove a work without a computer, select it in **Art** on the console, press **X**, then **A**.

To develop the page without a console, serve it at http://127.0.0.1:8010 with `build/page-test` as storage:

```bash
tools/build_page.py && mkdir -p build/page-test && python3 build/page/server.py --test build/page-test
```

### SVG and HTML works

The console only shows images and videos. An SVG that does not move becomes an image right away. For anything else, the page runs the work and asks for a **Still** or an **Animation** of 5, 10 or 20 seconds. It is captured from the moment you select **Convert**, without sound.

- For an HTML work with several files, drop the folder that has its `index.html`.
- Enter **URL parameters**, such as `seed=123`, if the work needs them, then select **Restart**.
- Canvas, WebGL, SVG and images are captured. Text and CSS effects are not: record the screen and add the video instead.
- A page that only shows a GIF becomes that GIF.
- Works run on the owner's computer and can use its internet connection. They cannot change anything on the console.

## Set up a console

This needs a Mac with [uv](https://docs.astral.sh/uv/) and Docker, an SD card of 8 GB or larger, and a card reader.
Use a blank card for a new installation. The OS leaves an unrecognized data partition alone if its first MiB contains data or cannot be read.

For the [terminal menu](#terminal-menu), follow steps 1 and 2, then build and write the card in the menu. The command-line example below builds a development image.

1. Put this repository and art-console-os in the same folder.
2. Build name that xcopy. The first time, this downloads about 620 MB of art. It needs Google Chrome:

```bash
uv run tools/build_name_that_xcopy.py
```

3. Build the card image. The first build takes hours, and later ones a minute or so:

```bash
../art-console-os/docker/build.sh
```

4. Write it to a card. The script only lists removable disks, and asks which one before it writes:

```bash
uv run tools/make_card.py
```

5. Put the card in the console and turn it on.

For a console that goes to someone else, build with `ART_RELEASE=1`, and write that image instead. Any other build lets anyone with a cable log in:

```bash
ART_RELEASE=1 ../art-console-os/docker/build.sh
```

```bash
uv run tools/make_card.py --mode production
```

Never copy the card of a used console. The copy would include its Wi-Fi password and Meet profile.

Writing a newer image to a console's card keeps its art, scores, friends and Wi-Fi networks. Owners can also update from the owner page, without taking the card out.

## Release an update

The owner page looks for a new version when it opens. When the owner selects **Install**, the page downloads it and passes it to the console, which checks its signature, installs it, and restarts. If the new version does not start in three tries, the console goes back to the one it had.

To release one:

1. Merge to `main`.
2. On GitHub, open **Releases** and select **Draft a new release**.
3. Create a tag with the new version, like `v2.1.0`, on `main`.
4. Describe what changed. Owners see the first line.
5. Select **Publish release**.

GitHub then puts the owner page, fonts and games of the tagged code into a finished system file, signs the result, attaches it to the release, and uploads it to the update storage. Owners are offered it within a few minutes.

To test first, use a tag like `v2.1.0-rc.1` and select **Set as a pre-release**. Only consoles that already have a pre-release are offered it. For the others, download the file from the release and select **Choose file** on the owner page. Anyone can download it.

### Update storage

Updates are too large for the page to read from GitHub, so they are on storage that speaks Amazon's S3 language, like Cloudflare R2. Set it up once:

1. Create a bucket that anyone can read, on a domain of your own. Consoles remember the address, so choose one you will keep.
2. Allow `GET` requests from any website (CORS), so the owner page can read it.
3. Put the address in `FROM` in `page/update.py`, ending with a slash.
4. Create a key that can only write to that bucket. In GitHub's `release` environment, add it as the secrets `UPDATES_KEY_ID` and `UPDATES_SECRET_KEY`, and add the variables `UPDATES_ENDPOINT` and `UPDATES_BUCKET`.

### System file

The system file is built on a Mac, because building Linux takes hours, and is too large for git. `os.json` names it and has its checksum. Make a new one after changing art-console-os, or adding or removing works in name that xcopy, and commit `os.json`:

```bash
ART_RELEASE=1 ../art-console-os/docker/build.sh
```

```bash
uv run tools/release.py os
```

This uploads it to a draft release. Keep that draft: releases are built from it.

Updates are signed with the same key as version 1.0.0. The key is only in the repository's `release` environment on GitHub, which only version tags can use. Its public half is `page/update.pub`. GitHub cannot show the key, so keep the copy in your password manager: without one, consoles can only be updated by writing their cards again.

Updates cannot replace the bootloader.

## Terminal menu

Start the terminal menu with

```bash
uv run console
```

Every session starts in **Production**. Press **M** to switch between Production and Development. The heading shows the current mode. Select **Build → Art Console OS**, then **Console → Write a card** in the same mode.

| Mode | Image in `art-console-os/out/` | USB login |
| --- | --- | --- |
| Production | `art-console-sdcard-release.img.gz` | Disabled |
| Development | `art-console-sdcard.img.gz` | Passwordless root |

Before asking for a disk, the writer checks the build mode and checksum against the JSON file beside the image. A missing or mismatched build stops the write. The standalone `tools/make_card.py` still defaults to development. Use `--mode production` to write a production card from the command line.

## Add art from this repository

Use this for your own console, or to ship one with art on it. GIFs and videos require ffmpeg.

1. Put images, GIFs and videos in `collection/`. It is ignored by git. SVG and HTML works are skipped: add those on the owner page.
2. Optional: copy `collection.example.toml` to `collection/collection.toml` to set titles, artists, years, mediums and order.
3. Convert it, and send it to the console on the cable. If the console already has art, the script stops; add `--replace` to remove that first.

```bash
uv run tools/build_collection.py
```

```bash
tools/send_art.py
```

Videos shorter than two minutes are looped to at least that length, so the console seldom starts one over. Use `--min-seconds` to change it.

## name that xcopy

Each picture is by [XCOPY](https://xcopy.art). Pick its title from two: Y for the left one, A for the right. Each picture starts zoomed in and zooms out twice. Up and down on the title screen select a mode. Each mode has its own high score:

- **Classic**: ten pictures. A correct answer scores 3, 2 or 1 points depending on the zoom level. The last level shows the full picture with no time limit.
- **Hard**: ten pictures with the same scoring, tighter crops, no full view and no easy titles. Ten seconds per picture.
- **Streak**: continues until the first wrong answer. After ten correct answers it uses the Hard crops.

The pictures are not in this repository. `uv run tools/build_name_that_xcopy.py` downloads them, about 620 MB, once. It needs Google Chrome, to capture the works that are SVGs.

To run it on a computer (arrow keys, A, B, X, Y):

```bash
uv run --no-project --python 3.13 --with pygame==2.6.1 python "build/name-that-xcopy/name that xcopy.pygame"
```

The 183 works are in `games/name-that-xcopy/works.json`, from [XCOPY's site](https://xcopy.art/works), and are all CC0. Each has two wrong titles in `others`, which are the titles of other works in the list, and a level for how hard it is to guess: 1 if the picture gives it away, 3 if you have to know the work. Works with their title written in them are left out. The crops and time limits for each mode are at the top of `games/name-that-xcopy/name that xcopy.pygame`.

## One Line

Make a drawing with one continuously moving pen. Use up and down to preview Plotter, Ribbon, Echo, Symmetry or Interference. Press **A** to start.

- **Left / Right** steer. Hold **A** as you steer to turn more tightly. The pen bounces off the edges.
- Catch a yellow dot to refill some ink and change the stroke. The bar at the top turns red when ink runs low.
- **B** lifts the pen. Running out of ink also ends the drawing.
- **X** shows the piece full screen. **Y** resumes an unfinished drawing while there's ink left. **A** saves the finished print to Art as a 1440×960 PNG, without the controls. Use **B** to go back.

On a Mac, choose **Game testing → Run One Line** in `uv run console`, or run the game directly. Prints go in `build/one-line/roms/art/`.

```bash
uv run --no-project --python 3.13 --with pygame==2.6.1 python "games/one-line/one line.pygame"
```

## Swing

A pen flies across a board of pins. Swing from one to the next for as long as you can.

- Hold **A** to hook the nearest pin within reach, which is yellow, and swing around it. Let go to fly off.
- A pin counts once you have swung around it a little. Each one makes the pen faster and adds a new pin.
- A pin lets go by itself after a turn and a half. The ring around it shows how much is left.
- Touching an edge ends the run. **B** pauses.
- After a run, **X** shows the drawing full screen and **Y** saves it to Art as a 1440×960 PNG. The best score is kept.

On a Mac, choose **Game testing → Run Swing** in `uv run console`, or run the game directly. Prints and the best score go in `build/swing/`. How it feels is set by the numbers at the top of the file.

```bash
uv run --no-project --python 3.13 --with pygame==2.6.1 python "games/swing/swing.pygame"
```

## Paper Cut

Steer a blade through folded paper. Every cut is mirrored around the sheet, and whatever it cuts loose falls away and shows the next color. Up and down on the title screen select 4, 5, 6 or 8 folds. Each has its own best score.

- **Left / Right** steer. Hold **A** as you steer to turn more tightly. The blade bounces off the edge of the sheet.
- Close a loop to cut out a piece, by meeting your own cut or its mirror image. A piece that's too big stays put.
- Loops around yellow dots score, and sharpen the blade. Two dots in one cut are worth four points, and three are worth nine.
- There are seven sheets. The run ends when the blade goes into a hole through all of them, or gets blunt. It turns red when it's heading for a hole. **B** pauses.
- After a run, **X** shows the paper full screen and **Y** saves it to Art as a 1440×960 PNG.

On a Mac, choose **Game testing → Run Paper Cut** in `uv run console`, or run the game directly. Prints and the best scores go in `build/paper-cut/`. How it feels is set by the numbers at the top of the file.

```bash
uv run --no-project --python 3.13 --with pygame==2.6.1 python "games/paper-cut/paper cut.pygame"
```

The tests of One Line, Swing and Paper Cut run without a display.

```bash
uv run --no-project --python 3.13 --with pygame==2.6.1 python -m unittest discover -s tests -p "test_[ops]*.py"
```

## meet

Exchange profile pictures with another console over Bluetooth.

1. In **Edit**, create a picture and choose a name. **Shake hands** also asks for these on first launch.
2. Open **Shake hands** on both consoles. Nearby players appear on screen. Left and right switch between them.
3. Both players hold **A**. Each console saves the other as a friend.

**Y** lists your friends. Bluetooth is only on while **Shake hands** is open. The broadcast is public and contains the name, the picture and a random ID that is fixed per console. It is not signed, so it can be copied.

The pictures are 24×24 portraits after [CryptoPunks](https://cryptopunks.app), shaded with the dot patterns of terminal block characters. Each is encoded as a 32-bit number.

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

## Fonts

[Host Grotesk](https://github.com/Element-Type/HostGrotesk) and [Geist Mono](https://github.com/vercel/geist-font), under the SIL Open Font License (copies in `fonts/`). `HostGrotesk-Display` is the semibold with tighter spacing built in.

## License

[MIT](LICENSE), except the fonts in `fonts/`, which are under the SIL Open Font License. The owner page uses [ffmpeg.wasm](https://github.com/ffmpegwasm/ffmpeg.wasm), which is downloaded at build time and installed on each console. Part of it is under the GPL, so distributing a console requires including its licenses and offering its source. The console lists the licenses of everything on it at http://10.10.10.10/licenses.html, with links to the source.

After changing ffmpeg.wasm's version, run this and commit `page/licenses/`. The second command uploads the source to GitHub:

```bash
python3 tools/licenses.py
```

```bash
python3 tools/licenses.py publish
```

The system's licenses are in art-console-os. No artworks are included in this repository. The ones that name that xcopy downloads are CC0.
