# LT2 Toolkit

Tools for Roblox's **Lumber Tycoon 2** in one app (formerly LT2 Maze Nav): a window with a tab per feature,
updates from inside the app. The first feature is the **GPS**:

AR navigation arrows over the Roblox **Lumber Tycoon 2** window (macOS, Windows, Linux/X11), with a sat-nav
style HUD for **all of Lumberland**: pick a store, landmark or region (the places on the
[wiki's interactive map](https://lumber-tycoon-2.fandom.com/wiki/Map:Lumberland)), or click any spot on the map, and
it routes you over the ground itself: along the roads where there are roads, across open ground where there aren't,
over the toll bridge, through dynamite-blocked ways (the Taiga entrance, the Rock Bridge into the Swamp) and on the
ferry, with turn-by-turn directions. Inside the Tropics cave maze it switches
to the maze map and routes through whichever maze door is open today, to the **Cavecrawler Cavern**, the **Fine Arts
Shop** or back out. An optional **autopilot** drives the car along the route (so far tested in the maze only).
No game memory is read: everything comes from the picture on screen.

**Position from Roblox's debug stats.** Roblox's built-in debug stats (Shift+F3, "Streaming" page; **fn+Shift+F3** on
a Mac whose top row is media keys) show your character's exact world position. The app reads it off the screen
(`lt2nav/statspanel.py`) and opens the panel itself (Shift+F3, then Shift+1 until the coordinates page) while Roblox
is the active window; turn that off under Display. **The panel has to be on screen**: without it the app has no
position and says so. Read at any display scaling (100-300 %); tested in the game on macOS only so far.

> [!WARNING]
> **Early release, not thoroughly tested.** Expect bugs. The macOS version was used in-game during development;
> the Windows and Linux versions build and pass automated checks but haven't been tried against the real game yet.
> In particular, reading your position from Roblox's debug stats has only been tested in the game on macOS: on
> Windows and Linux it may not work just yet, and without it the app can't navigate.
>
> **Completely vibecoded.** The code was written by an AI coding assistant (Claude), directed and play-tested by
> a human but not reviewed line by line. Read it, and use it, with that in mind.

**[Download the latest version →](https://github.com/lt2wiki/LT2Toolkit/releases/latest)** for macOS (Apple
silicon), Windows 10/11 or Linux (X11). Installation steps, permissions and how to check your download are on the
release page. Once installed, the app updates itself (Settings tab). No account, no analytics; the only network
access is GitHub's releases API, to check for and download updates (the launch check can be turned off). Not affiliated with Roblox Corporation.

## Run from source

```bash
python3.13 -m venv .venv && .venv/bin/pip install -r requirements.txt     # once (map export / tools: requirements-dev.txt)
.venv/bin/pip install --no-deps windows-capture==2.0.1                    # Windows only
.venv/bin/python -m lt2toolkit --dest fineart  # or --dest cavern / --dest entrance / any key in lt2nav/world.py DESTINATIONS
```

`python -m lt2toolkit` (or `python -m lt2nav`) opens the app: a Qt window (`lt2toolkit/app.py`) with a tab per
feature across the top (`lt2toolkit/tabs.py`: the tabs share the width equally, icons only when narrow). It's a plain
desktop app (Dock icon on macOS, taskbar button elsewhere; no menu-bar / tray icon). On macOS closing the window keeps
the features running (the Dock icon brings it back, Cmd-Q quits); on Windows and Linux closing the window quits.

**Themes** (Settings > Appearance): Frutiger day and night, GPS (the map's dark look) and Liquid Glass on macOS
(`NSGlassEffectView` behind the window, `lt2toolkit/macglass.py`). The app's colours are in `lt2toolkit/ui.py`, the
HUD's in `lt2nav/hudtheme.py`; both follow the one `theme` setting, so the overlay changes with the app.

**Adding a feature:** a module in `lt2toolkit/features/` with a `Feature` subclass (`lt2toolkit/feature.py`: id,
title, icon, its settings defaults, `page()` for the tab, `start` / `tick` (30 Hz) / `stop`, Dock-menu entries), and its
class in `lt2toolkit/features/__init__.py`. Icons are inline SVG in `lt2toolkit/icons.py`.

**Updates** (`lt2toolkit/updater.py`): at launch (unless turned off) and on Check now, the app asks GitHub for the
latest release, offers it in the Settings tab if it's newer and has this platform's file, and on "Update and
restart" downloads it, checks it against the release's `SHA256SUMS.txt`, unpacks it beside the installed app, and
a small helper script swaps it in once the app has quit and starts it. Runs from source never update.

**GPS** (`lt2toolkit/features/gps.py` over `lt2nav/`): `lt2nav/controller.py` runs the engine (`lt2nav/worker.py`)
and the overlay: Cocoa windows on macOS (`lt2nav/mac_overlay.py`, inside Qt's event loop), Qt windows on Windows /
Linux (`lt2nav/qt_overlay.py`). The OS-specific capture / keyboard code is in `lt2nav/backends/` (`mac.py`,
`win.py`, `x11.py`).

- The GPS tab turns the whole feature on or off, shows where you are and where you're going, opens the map, turns
  the autopilot on/off, and sets the display options. Destinations are picked on the big map.
- **HUD** (`lt2nav/hud.py`, drawn by both front ends): turn-by-turn box ("Turn left · 60 studs · then keep right",
  `lt2nav/directions.py`: turns at road junctions, leaving / joining a road, clear turns across open ground, and what
  the way needs: "Pay Seranok $100 for the bridge", "Blow up the rock pile (dynamite)", "Cross the Rock Bridge",
  "Drive onto the ferry"; worked out once per route so they hold while you drive), minimap with zoom buttons (heading-up in steps of
  about 1.7x, or the whole map north-up), and a big map (click the minimap; scroll or pinch to zoom, drag to move,
  smaller places named as you zoom in) with a search box in its title bar for every place (the maze's and the wiki's),
  where clicking a spot sets a waypoint and clicking a dot picks a destination; click the maze outline for the maze
  map, "◂ Lumberland" to go back. While the search box is typed in, the HUD window has the keyboard; it hands it
  back to Roblox when you pick a place, press Esc or click the game. Outside the cave the map is the wiki's map of Lumberland; inside it, the maze. The HUD
  sits top right by default (the debug stats fill both bottom corners); drag it and it snaps to the nearest corner,
  drag its inner edges to resize it, and it can be made see-through (Display > Map opacity). Arrows, minimap and directions can each be turned off; settings are kept in
  `settings.json` in the per-user folder.
- The overlay only shows while Roblox is the front app. The arrows are click-through; the HUD window takes clicks
  without taking focus from Roblox (a non-activating panel on macOS, `WS_EX_NOACTIVATE` on Windows, no input focus
  on X11), so the game keeps the keyboard.
- **Screen sharing / streams.** The overlay is visible to Discord / OBS by default (GPS > Show in screen sharing
  and streams). The app's own capture reads only the Roblox window's picture (Quartz on macOS, Windows Graphics Capture
  via `windows-capture` on Windows, XGetImage of the window on Linux), so the overlay never ends up in the frames
  the app reads. Turning visibility off hides the overlay from all capture (on Windows this also switches the
  app back to a screen copy with the overlay excluded).
- `--door N` overrides today's door slot (0-7) if the in-game schedule ever differs.
- First launch: macOS may need **Screen Recording** permission for the terminal/Python.
- Outside an LT2 server (menus, other games) it shows "Waiting for Lumber Tycoon 2…": it reads the Roblox client
  log (places 13822889 and 581154537) to know when you've joined (`lt2nav/gamestate.py`).

**Where files go.** Read-only data comes from the checkout / app bundle; caches and logs go to a
per-user folder in packaged builds (`lt2nav/paths.py`; the checkout folder when run from source).

## Releases

Downloads are this repo's GitHub releases.

1. `git tag v0.1.0 && git push origin v0.1.0`. GitHub Actions (`.github/workflows/build.yml`) builds macOS (arm64),
   Windows and Linux with PyInstaller (`packaging/lt2toolkit.spec`), runs each build's `--selftest`, and attaches the
   archives with SHA-256 checksums and keyless Sigstore signatures.
2. `tools/release.sh v0.1.0` downloads those and creates a **draft** release with
   `SHA256SUMS.txt` and the notes from `packaging/RELEASE_NOTES.md`. Review it, then publish.
No paid signing: the macOS app is ad-hoc signed (users click "Open Anyway" once) and the Windows exe is unsigned
(SmartScreen "Run anyway"); the release notes walk users through both.

## Autopilot

Press **F8** (or LT2 Nav → Autopilot) while the blue route is showing. It presses W/A/S/D in the Roblox window:
- steers toward the route ~12-24 studs ahead, slows for bends, reverses to turn around if the route is behind,
  backs up if it stops making progress;
- learns how hard your car accelerates while driving (in LT2 that depends on the framerate), so it holds a
  steady ~16 studs/s on any machine;
- steers by the car's travel heading from the exact positions, so it doesn't need the arrows to be showing;
- if the position drops out (debug stats closed) it coasts for a second, then stops and waits; it stops when
  Roblox isn't the front app, and switches itself off on arrival;
- **pressing W, A, S, D, an arrow key or space yourself takes over** (switches it off). F8 again resumes.

macOS needs **Accessibility** permission for the app that runs the command (System Settings → Privacy &
Security → Accessibility), both to press keys and to notice F8 / your take-over keys.
Tested in a simulator (`tools/sim_autopilot.py`, positions at 12 Hz with 0.1 s delay); the earlier version also
drove the live game from the maze entrance to the Fine Arts Shop. Keep a hand near the keyboard anyway.

## How it works

1. **Position** (`lt2nav/statspanel.py`): the debug stats' Streaming page is found by matching its label, its text
   size measured from the repeat of the characters (so any display scaling works), and the coordinates read with
   glyph templates of Roblox's font. The travel heading and speed come from successive positions.
2. **Camera** (`lt2nav/vehcam.py`): Lumber Tycoon 2's cars are driven from a `VehicleSeat` and the game has no camera
   scripts of its own, so players see Roblox's standard vehicle camera (`PlayerModule/CameraModule/VehicleCamera`,
   shipped with the Roblox app). It sits behind the car's centre, follows the car's heading through a stiff spring,
   looks down 18° below the car's slope, and pulls in when a wall is in the way. The app copies that: the car's
   heading comes from its positions (turned round while it reverses: a car doesn't turn on the spot, and it only
   reverses with S held), walls are ray-cast in a 3D model of the map built from the place's parts
   (`data/world_parts.json`, `lt2nav/render3d.py`), and the one thing it can't see, the scroll zoom, is a setting
   (Display > Camera distance). No image analysis. Dragging the camera round yourself puts the arrows off until
   Roblox swings it back behind the car (within a couple of seconds of driving).
   On foot players see Roblox's Classic camera instead: it stays where it's put, and W A S D move the character
   relative to it. Its heading is the direction of travel less the direction of the keys held; the left / right
   arrow keys turn it at 120°/s, and on macOS a listen-only event tap follows right-button drags (0.36° per point
   at Camera Sensitivity 1, measured in the game; the GPS tab's Camera sensitivity setting scales it). On foot
   versus driving is told apart by speed: a character reaches walking speed at once, a car goes faster than anyone
   walks.
3. **Routing** (`lt2nav/worldnav.py`, `lt2nav/worldroute.py`, `lt2nav/router.py`): outside the cave, a graph of
   every drivable floor of the map on an 8-stud grid (from a ray-cast scan in Studio: caves, tunnels and the ground
   under bridges too), linked where a car can drive between them (gentle enough slope, headroom, dry; small drops one
   way), with roads cheaper than open ground and cliff edges dearer, then straightened wherever driving straight is
   possible. Added by hand (`data/world_access.json`): the toll bridge, the dynamite boulders, the rocks that pile up
   at the Taiga entrance, the Rock Bridge (where it lands when dynamited, worked out in a Studio play test), the drop
   off the Volcano to it; and the ferry's own numbered route. Places you can't drive to are routed to the nearest
   spot you can ("the rest is on foot"). Inside the cave, shortest drivable routes
   for each of the 8 door slots, precomputed from the place's parts (`lt2nav/voxel.py`, `navgraph.py`). A route
   into or out of the maze joins the two at the maze entrance. Door schedule: `lt2nav/world.py`.
4. **Stabilisation** (`lt2nav/stabilize.py`): the route is one fixed world-space line that is only re-planned when
   you leave it; the ribbon is redrawn at display rate from the camera pose extrapolated between fits; guidance
   turns on/off with hysteresis and fades in.
5. **AR drawing** (`lt2nav/ar.py`): the next ~140 studs of route are projected with the camera into a blue ribbon
   with chevrons and a turn sign; hidden where walls block the view.

Door slot 5 has no cavern route in the map data (Blockade5 is missing); Fine Arts is reachable every day.

## Map data / tools

| Step | Command |
|---|---|
| Export the place's parts, stores and regions (in Studio, via the Studio MCP) | `tools/export_world.luau`, then `tools/build_world.py <export folder>` → `data/world_*.json`, top-surface heights |
| Scan the drivable ground (in Studio; read-only, ray casts only) | `tools/export_ground.luau`, then `tools/build_ground.py <export folder>` → `data/world_layers.npz`, `data/world_gates.json` (the app builds its routing graph from these and `data/world_access.json` on first use, a few seconds) |
| World map picture + places | `tools/georef_wikimap.py <MapLumberland2025.png>` (the wiki's map, lined up with the exported water) and `tools/wiki_markers.json` (the interactive map's markers) → `data/worldmap.jpg`, `data/world_places.json` |
| Debug-stats font | `tools/make_statsfont.py` |
| Live recordings | `tools/live_status.py`, `tools/render_jitter.py` |
| Hold keys in game | `tools/drive.py w:1.5 sa:0.8` (only when Roblox is frontmost) |

Up to 0.3 the app guessed the position and camera from the picture with a neural network (ResNet34 trained on
Studio renders, run with ONNX Runtime). With the exact position from the debug stats, that's no longer needed; the
network, its training tools and the 85 MB model download are gone. They're in the git history (tag `v0.3.1`).

## License

MIT (see `LICENSE`). The packaged apps also contain third-party libraries under their own licenses: see
`packaging/THIRD_PARTY_NOTICES.md`. The map of Lumberland and its place names come from the
[Lumber Tycoon 2 Wiki](https://lumber-tycoon-2.fandom.com/wiki/Map:Lumberland) (CC BY-SA 3.0).
