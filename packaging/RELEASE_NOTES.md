**LT2 Toolkit** (formerly LT2 Maze Nav): tools for Lumber Tycoon 2 in one app. Its first feature, **GPS**, gives AR
navigation and a sat-nav style map: all of Lumberland on the roads, and the Tropics cave maze, with an optional
autopilot.

> [!WARNING]
> **Early release, not thoroughly tested.** Expect bugs. The macOS version was used in-game during development;
> the Windows and Linux versions build and pass automated checks but haven't been tried against the real game yet.
> In particular, reading your position from Roblox's debug stats has only been tested in the game on macOS. From
> 0.4 on the app needs it: without the debug stats on screen it can't navigate.
>
> **Completely vibecoded.** The code was written by an AI coding assistant (Claude), directed and play-tested by
> a human but not reviewed line by line. Read it, and use it, with that in mind.

## What's new in 0.6

- **LT2 Maze Nav is now LT2 Toolkit**: a proper window with a tab for each feature across the top, built so more
  tools for the game can be added as tabs. The window resizes freely: the tabs share its width (icons only when
  it's narrow), and the pages go to two columns when it's wide.
- **GPS tab** (what the menu used to do, and more): a switch that turns the whole GPS on or off, where you are and
  where you're going, the next turn, Open map, Autopilot, and the display options.
- **Themes**, in Settings: Frutiger day, Frutiger night, GPS (the dark look of the map) and, on macOS, Liquid Glass.
  The map, minimap and turn-by-turn box over Roblox change with the app.
- **Search the big map**: type in the box next to "Lumberland" or "Maze" to find any place and go there.
- **Move and resize the minimap** like a picture-in-picture video: drag it and it snaps to the nearest corner; drag
  its inner edges to resize it (the turn-by-turn box scales with it).
- **Arrows that work on foot.** The arrows used to assume you were always driving, so walking diagonally or turning
  the camera sent them the wrong way. On foot they now follow Roblox's normal camera: the keys you walk with, the
  left / right arrow keys and, on macOS, dragging with the right mouse button (set **Camera sensitivity** in the GPS
  tab to the same number as in Roblox's settings).
- If the app can't open Roblox's debug stats because macOS hasn't given it Accessibility permission, it now says so
  instead of silently doing nothing.
- The app's window no longer stutters while you resize it on macOS (the GPS stops reading the screen while Roblox
  isn't the front app).
- Minimap zoom goes in even steps, without the jump from the whole map to close up. The big map fills its panel
  with no border, and its buttons line up under the close button.
- **Settings tab**, with **updates from inside the app**: it checks GitHub for a new version when it starts
  (you can turn that off) and **Update and restart** downloads it, checks it against the release's checksums and
  replaces the app. No more trips to GitHub for each version.
- **Smaller downloads**, mostly on Windows and Linux: the builds leave out the parts of Qt and SciPy the app never
  uses (and, on Windows, a 20 MB software OpenGL library), and Linux's Python library no longer carries debug symbols.
- A normal desktop app, with no menu-bar / tray icon: on macOS it's in the Dock (closing the window keeps the GPS
  running; click the Dock icon to bring it back, Cmd-Q to quit), on Windows and Linux in the taskbar (minimise it to
  keep the GPS running; closing it quits).
- The GitHub repository is now **lt2wiki/LT2Toolkit** (old links still lead there).
- **Updating from 0.5 or earlier: install 0.6 by hand once** (it's a new app name). Your settings carry over; on macOS,
  delete the old "LT2 Maze Nav" app and allow Screen Recording (and Accessibility, for the autopilot) for LT2 Toolkit.
  On Windows and Linux the in-app update has only been tested by the automated build checks so far.

## What's new in 0.5.1

Fixes for opening Roblox's debug stats automatically:
- **macOS: Shift+F3 opens the stats again.** Roblox no longer saw the Shift in the app's key presses, so Shift+F3
  did nothing, and Shift+1 (which steps through the stats pages) arrived as a plain 1 and kept equipping and
  unequipping whatever is in your first slot, such as your axe. The keys now reach Roblox the way real ones do.
- **Other text isn't taken for the stats.** Text like the player list in the corner could make the app think a stats
  page was already open, so it stepped through pages instead of opening them (all platforms).
- **It stops on the coordinates page.** While stepping through the pages it could go past the coordinates page
  before noticing it, then loop round again several times (all platforms).

## What's new in 0.5

- **Routes on the ground, not in straight lines.** Outside the maze, routes now follow the actual terrain: roads
  wherever there are roads, open ground where there aren't, never through rocks, water, up cliffs or under low
  ceilings. Caves and tunnels count.
- **Gates and tricks on the way.** Routes go over the toll bridge ("Pay Seranok $100 for the bridge"), through the
  rocks that pile up at the Taiga entrance and the boulders dynamite clears, and into the Swamp across the
  Rock Bridge, which you dynamite down from its ledge below the Volcano's peak. Each is marked on the map and announced.
- **The ferry's real path.** Trips to the Tropics show the ferry crossing as a dashed line along the route the boat
  actually takes.
- **Better turn-by-turn.** Directions are worked out once per route, so they no longer change as you drive. They
  announce turns at junctions, leaving and joining roads (with the side), clear turns across open ground, and
  "then ..." for a manoeuvre that comes right after. Bends in a road aren't announced. The directions box shows
  whenever there's a route, not only while the arrows are up.
- Places no car can reach (a cliff top, the Lost Cave plateau) are routed to the nearest spot you can drive to, with
  "the rest is on foot".
- **Steadier arrows.** The camera pose is smoothed, and yaw and pitch settle when you slow down or stop, so the
  arrows no longer bob while you're standing still. A bad reading of the debug stats can no longer throw your
  position (or the height of the arrows) off: it's checked against the ground and against how far you could have moved.
- **Less memory.** The maze's route data is kept in a compact form and the 3D model in half the space. Captured
  frames are no bigger than needed: on macOS brought from Retina to normal size, on Windows from your display
  scaling back to 100 %.
- **Fixes.** Reading the debug stats copes better when the camera moves (it looks near where the stats were before
  scanning the whole window, and holds your last position for a moment). Large windows (2560 px and wider) read
  correctly again (on Windows and Linux too, which still shrank big windows' frames to 1600 px). After a couple of seconds without a reading, "Position lost for a moment" now gives way to
  "Open the debug stats" as it should. A changed maze never loads an old cached route graph.

## What's new in 0.4

- **All of Lumberland.** The map now covers the whole island, using the
  [Lumber Tycoon 2 Wiki's map](https://lumber-tycoon-2.fandom.com/wiki/Map:Lumberland). Pick any store, landmark,
  region or cave from the wiki's interactive map (menu > Destination, by category), or click anywhere on the big
  map. Routes follow the roads, with turn-by-turn directions and "Take the ferry" where it's needed. The map
  switches to the maze map when you drive into the cave, and routes into and out of the maze join up at the
  entrance.
- **Big map you can zoom and move.** Scroll or pinch to zoom, drag to move, or use the + / − buttons. Smaller
  places (caves, landforms, oddities) are named as you zoom in. Click the maze outline on the Lumberland map to
  open the maze map, and "◂ Lumberland" to go back.
- **No more AI model.** The position comes straight from Roblox's debug stats (Shift+F3), and the camera is worked
  out the way Roblox places it: behind your car, following its heading. If the arrows sit too near or too far,
  match Display > Camera distance to how far you've scrolled out. The app no longer downloads an
  85 MB network or runs one: the download is much smaller and the app never goes online at all. **The debug stats must be on screen** (the app opens them for you). Without them
  you get a message instead of a guess.
- **Movable, see-through HUD.** The map and directions now sit top right (clear of the debug stats); Display > Map position moves them to any corner, and
  Display > Map opacity makes them see-through, so the debug stats behind them stay readable.
- The Model menu is gone (there's no model to pick).

## What's new in 0.3.2

- **Coordinates work in the downloaded app.** In 0.3.1 the downloadable builds left out parts of SciPy that the
  coordinate reader needs, so it crashed as soon as it looked for Roblox's debug stats, and the app never got past
  opening them. Running from source wasn't affected. The builds now include them, and the release self-test reads a
  recorded stats panel at text sizes from 100 to 300 %, so this can't slip through again. Thanks to
  @callmenazab-dot for finding and fixing it (#1).

## What's new in 0.3.1

- **Debug-stats coordinates at any display scaling.** 0.3.0 only found Roblox's stats panel at the text sizes of a
  Mac screen, so on Windows with display scaling at 125, 150 or 175 % (the default on many laptops) the coordinates
  were never read, and the automatic Shift+F3 opened the stats and then closed them again. The app now measures the
  panel's text size from the picture, so any scaling from 100 to 300 % works, and it copes better with how Windows
  draws the text. Tested with real and simulated panels at those sizes; still waiting on a real Windows test.

## What's new in 0.3

- **Exact position from Roblox's debug stats.** Roblox's built-in stats panel (Shift+F3, "Streaming" page) shows
  your character's exact world position. The app reads it off the screen and uses it instead of guessing the
  position from the picture: no more wobbling arrows, wrong places or "Localizing…" while the panel is up. The app
  opens it for you (Shift+F3, then Shift+1 until the coordinates show) when Roblox is the active window; turn that
  off under Display if you'd rather open it yourself. On a Mac keyboard where the top row is media keys, opening
  it by hand is **fn+Shift+F3**. Nothing is read from the game's memory: it's the same screen capture as before.
  **Only tested on macOS so far.**
- **Click to navigate.** Click the minimap to open the big map, then click any drivable spot to set a waypoint
  (or a dot to pick a destination). Clear it from the map or the menu.
- **Turn-by-turn directions** above the minimap ("Turn left · 60 studs"), announced at junctions.
- **Minimap zoom buttons**: three heading-up zoom levels plus the whole maze.
- **Display options**: arrows, minimap and directions can each be turned on or off.
- **Clicking the HUD never takes focus from Roblox**, so the game keeps the keyboard (and the autopilot keeps
  driving).
- **Visible on streams.** On Windows the overlay used to be hidden from screen capture, so it didn't show on
  Discord or OBS streams. It's now visible by default (Display > Visible in screen sharing / streams); the app now
  reads only the Roblox window's own picture (Windows Graphics Capture), so the overlay can't confuse it. On
  Windows 10 a yellow border may appear around the Roblox window while capturing (Windows 11 can hide it).

## Downloads

| System | File |
|---|---|
| macOS 12.3+ on Apple silicon (M1 or newer) | `LT2Toolkit-{{VERSION}}-macOS-arm64.dmg` |
| Windows 10 (version 2004 or newer) / 11, 64-bit | `LT2Toolkit-{{VERSION}}-Windows-x64.zip` |
| Linux x64, X11 session | `LT2Toolkit-{{VERSION}}-Linux-x64.tar.xz` |

Intel Macs aren't supported (the app is only built for Apple silicon).

## First launch

**macOS.** Open the `.dmg` and drag **LT2 Toolkit** onto Applications. The app isn't notarized by Apple, so the first time macOS
says it can't verify it: open **System Settings → Privacy & Security**, scroll down and click **Open Anyway**.
Then allow **Screen Recording** (needed to see the game) and, if you want the autopilot, **Accessibility**.
After an update macOS may ask for these permissions again. Keep the app in Applications: updating in-app needs it there.

**Windows.** Extract the whole zip (don't run it from inside the zip) and start `LT2Toolkit.exe` in the extracted
folder. The app isn't code-signed, so SmartScreen may say "Windows protected your PC": click **More info → Run
anyway**. Play Roblox in a window or in its default (borderless) full screen.

**Linux.** `tar -xJf LT2Toolkit-{{VERSION}}-Linux-x64.tar.xz` and run `LT2Toolkit/LT2Toolkit`. Needs an **X11**
session (Wayland doesn't allow overlays over other apps) with a compositing desktop, and Roblox through Sober.

## Use

Open the **GPS** tab and pick a destination (or click the minimap over Roblox, then a spot on the big map), and
drive. Keep Roblox's debug stats on screen (the app opens them: Shift+F3, Streaming page).
The directions and map guide you along the roads; in the maze the blue arrows show the way through whichever maze
door is open today. **F8** turns the autopilot on and off; pressing
W, A, S, D, an arrow key or space yourself takes back control.

## Check your download

`SHA256SUMS.txt` lists each file's SHA-256:
- macOS / Linux: `shasum -a 256 -c SHA256SUMS.txt --ignore-missing`
- Windows (PowerShell): `Get-FileHash .\LT2Toolkit-{{VERSION}}-Windows-x64.zip` and compare.

Each archive also has a Sigstore signature (`.sigstore.json`) made by the GitHub Actions build. With
[cosign](https://docs.sigstore.dev/cosign/system_config/installation/) you can check a file came from that build:

```
cosign verify-blob <file> --bundle <file>.sigstore.json \
  --certificate-identity-regexp '^https://github.com/lt2wiki/LT2Toolkit/' \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com
```

## Privacy

No account, no analytics. The only network access is one request to GitHub's releases API when the app starts,
to see if there's a new version (Settings > turn it off; Check now asks on demand), and the download when you choose
to update. The app looks at the Roblox window's picture and reads the Roblox client's log file only to tell whether you're in Lumber
Tycoon 2; nothing is saved or sent anywhere.

Not affiliated with Roblox Corporation. Use the autopilot at your own discretion.
