<img src="assets/icon.svg" width="64" height="64" alt="">

# Mirror Receiver

Mirror an iPhone, iPad or Mac screen (with sound) to this Windows PC over AirPlay.
It is a small Python window and tray app around the open-source
[UxPlay](https://github.com/FDH2/UxPlay) engine, for personal use.

## Use it

1. Double-click `Mirror Receiver.cmd`.
2. If the window shows **Allow in firewall**, click it and approve the Windows prompt.
3. On the device (same network as the PC): Control Center > Screen Mirroring >
   **Mirror Receiver**.

The mirrored screen opens in its own window, which you can resize.
Alt+Enter switches full screen. Closing the control window leaves the app in the
tray; use **Quit** on the tray icon to exit.

| Feature | Where |
|---|---|
| Receiver name, PIN, start with Windows | General tab |
| 1080p / 2K / 4K, 30 / 60 fps, full screen, sound output | Video and audio tab |
| Black bars (Picture) and delay (Low delay) | Video and audio tab |
| Recording to MP4 | **Recording** button; folder on the Advanced tab |
| Live resolution, frame rate, bitrate | Under the status line |
| YouTube app casting (experimental) | Advanced tab |

Notes:

- An iPad is about 4:3 and most monitors are 16:9, so a maximised window has
  bars. **Picture** chooses what to do: shape the window to the picture (nothing
  lost), fill the screen (for landscape only: crops the top and bottom, and a portrait
  picture loses most of its height; exact in full screen), or
  stretch (nothing lost, but distorted).
- **Low delay** is on by default. Turn it off if sound and picture drift apart.
- The receiver restarts itself after a crash, a network address change or sleep
  (waiting until no device is connected).
- Opening the app again while it is running brings its window forward.
- Turning recording on or off restarts the receiver, so reconnect the device.
- Recordings go to `Videos\Mirror Receiver` by default.
- 2K and 4K use H.265, which only newer Apple devices send.
- The frame rate drops when the device screen is still. That is normal.
- DRM-protected video (Netflix and similar) will not mirror.
- If the video window is black or crashes, try another renderer on the Advanced tab.

## Change it

| File | What it does |
|---|---|
| `app/config.py` | Settings and the engine options they produce |
| `app/ui.py` | Window and tray icon |
| `app/engine.py` | Starts and stops the engine, reads its status |
| `app/watchdog.py` | Decides when to restart the engine |
| `app/system.py` | Autostart, firewall, sound devices |
| `app/videowindow.py` | Shapes the mirror window to the picture |
| `tools/make_icon.py` | Draws the icon in `assets/` |
| `engine/UxPlay/` | Engine source (C/C++) |

Python changes take effect the next time the app starts. After changing engine
source, quit the app and run `setup.cmd`. "Extra engine options" on the Advanced
tab passes any other UxPlay option without code changes.

## Setup and moving

`setup.cmd` downloads the compiler and GStreamer into `runtime/` (about 370 MB
down, 2.4 GB on disk) and builds the engine. Nothing is installed system-wide.
It needs Python 3.13 or later.

If you move the folder, run `setup.cmd` again, then click **Allow in firewall**
again if asked, and re-save "Start with Windows" if you use it.

If `engine/UxPlay` is missing (for example in a fresh clone), setup downloads it
and applies the patch (needs Git).

It does not use `pacman`: this PC has Mandatory ASLR enabled, which stops the
MSYS2 shell from running.

## Engine patch and updates

`engine/gui-status.patch` holds our only changes to UxPlay (commit `dcbeb07`,
version 1.74). It reports connection, PIN and video statistics to the app, turns
off output buffering, and fixes a crash when a device connects with a PIN set
(`lib/raop_handlers.h`). To update the engine, in `engine/UxPlay`:

    git stash
    git pull
    git stash pop

Then run `setup.cmd`.

Settings and `engine.log` are in `%APPDATA%\Mirror Receiver`.

## License

UxPlay is GPL-3.0 (`engine/UxPlay/LICENSE`). Personal use and changes are fine.
If you share the app with others, the GPL requires you to share the source too.
