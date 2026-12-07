<p align="center">
  <img src="assets/icon.svg" width="96" height="96" alt="Projection icon">
</p>

<h1 align="center">Projection</h1>

<p align="center">
  An AirPlay screen mirroring receiver for Windows.<br>
  Show your iPad, iPhone or Mac screen on your PC, with no cable and nothing to install on the Apple device.
</p>

<p align="center">
  <img src="assets/screenshot.png" width="648" alt="The Projection window, with the options closed and open">
</p>

Projection is a small window and tray app (Python, with an HTML interface) around the open-source
[UxPlay](https://github.com/FDH2/UxPlay) engine, built for personal use. In the
app, and in your device's Screen Mirroring list, it appears as **Mirror
Receiver**.

## Features

- Screen mirroring over your local network, without Apple's Bonjour
- Optional PIN, either fixed or new for each device
- 1080p, 2K or 4K, at 30 or 60 fps
- Choice of how the picture fits: shape the window, fill, or stretch
- Low-delay mode and sound output selection
- Recording to MP4
- Picture in picture: a small mirror window that stays on top
- Live resolution, frame rate and bitrate
- A frosted-glass window over clouds, or over your own picture
- Tray icon and optional start with Windows
- Restarts itself after a crash, a network change or sleep
- YouTube app casting (experimental)

### Status

Mirroring with a PIN has been tried with an iPad. Sound, recording, 2K/4K,
YouTube casting, iPhone and Mac have not been confirmed on real devices yet.

## Download

Get **Projection-Setup** from the
[latest release](https://github.com/Getnoscope21/Projection/releases/latest) and
run it. Nothing else needs installing on Windows 11 or an up-to-date Windows 10.

The installer is not code-signed, so Windows may say **Windows protected your
PC**. Choose **More info > Run anyway**.

## Use

1. Open **Projection** from the Start menu.
2. If the window mentions the firewall, click **Allow** and approve the Windows
   prompt.
3. On your device, open Control Center > Screen Mirroring and choose
   **Mirror Receiver**.

The mirrored screen opens in its own window. Alt+Enter switches full screen.
Closing the control window leaves the app in the tray; choose **Quit** on the
tray icon to exit. A green dot on that icon means it is receiving.

### Settings

Open **Options**. After a change, press **Save changes**.

| Setting | Where |
|---|---|
| Name, PIN, quality, frame rate, picture fit, sound, low delay, start with Windows, Start menu shortcut | Options |
| Full screen, startup behaviour, recording folder, YouTube casting, renderer, extra engine options | Options > More |
| Engine messages | Options > Log |
| Recording on or off | **Record** button |
| Small always-on-top mirror window | **Picture in picture** button, or the tray menu |

To use your own background, save it as `background.jpg` or `background.png` in
`%APPDATA%\Mirror Receiver` and restart the app.

### Picture fit

An iPad screen is about 4:3 and most monitors are 16:9, so something has to give.

| Option | Result |
|---|---|
| Window matches the picture (default) | No bars and nothing lost, as long as the window is not maximised |
| Fill the screen | Landscape only: crops the top and bottom; exact in full screen |
| Stretch to fill | Nothing lost, but the picture is distorted |
| Leave the window as it is | Black bars where the shapes differ |

## Troubleshooting

| Problem | Try |
|---|---|
| The receiver is not in the list | Put both on the same network (not a guest network) and allow it in the firewall |
| It is listed but will not connect | Turn off VPN and iCloud Private Relay on the device, then check Options > Log |
| Delay | Keep **Low delay** on and use 1080p |
| Sound and picture drift apart | Turn **Low delay** off |
| Black or crashing video window | Pick another video renderer under Options > More |

Good to know:

- Recordings go to `Videos\Mirror Receiver`. Turning recording on or off restarts
  the receiver, so reconnect the device.
- 2K and 4K use H.265, which only newer Apple devices send.
- The frame rate drops when the device screen is still. That is normal.
- DRM-protected video, such as Netflix, will not mirror.
- Settings and `engine.log` are in `%APPDATA%\Mirror Receiver`.

## Build from source

You need Windows 10 or 11 (64-bit), [Python](https://www.python.org/downloads/)
3.13 with the `py` launcher, [Git](https://git-scm.com/download/win) and about
3 GB of free disk space.

```bat
git clone https://github.com/Getnoscope21/Projection.git
cd Projection
setup.cmd
```

`setup.cmd` downloads the compiler and GStreamer into `runtime\` (about 370 MB
to download, 2.4 GB on disk), fetches the UxPlay source, applies this project's
patch, builds the engine, and adds **Projection** to your Start menu. Start the
app from the Start menu or with `Mirror Receiver.cmd`.

To make the installer, install [Inno Setup 6](https://jrsoftware.org/isinfo.php),
then:

```bat
.venv\Scripts\pip install pyinstaller
.venv\Scripts\python tools\package.py
```

## Development

| Path | Purpose |
|---|---|
| `app/config.py` | Settings and the engine options they produce |
| `app/ui.py` | App behaviour, tray icon, and what the page can call |
| `web/` | The window: HTML, CSS, JavaScript and background |
| `app/engine.py` | Starts and stops the engine, reads its status |
| `app/watchdog.py` | Decides when to restart the engine |
| `app/system.py` | Autostart, firewall, sound devices |
| `app/videowindow.py` | Shapes the mirror window to the picture |
| `tools/` | Runtime download, engine build, installer, firewall rule, icon, background, screenshot |
| `engine/gui-status.patch` | Changes to UxPlay |
| `engine/UxPlay/` | Engine source, downloaded by setup (not in this repository) |

Changes to Python or `web/` take effect the next time the app starts. After changing engine
source, quit the app and run `setup.cmd`. **Extra engine options** under
Options > More passes any other UxPlay option without code changes.

If you move the folder, run `setup.cmd` again, allow it in the firewall again if
asked, and re-save **Start with Windows** if you use it.

Setup unpacks the MSYS2 packages itself instead of using `pacman`, because the
MSYS2 shell does not run on PCs with Mandatory ASLR enabled.

### Engine patch

`engine/gui-status.patch` applies to UxPlay commit `dcbeb07` (version 1.74). It:

- reports connection, PIN and video statistics to the app
- turns off output buffering so the app sees them at once
- fixes a crash when a device connects while a PIN is set

To move to a newer UxPlay, run this in `engine\UxPlay`, then run `setup.cmd`:

```bat
git stash
git checkout master
git pull
git stash pop
```

## Credits and license

The AirPlay engine is [UxPlay](https://github.com/FDH2/UxPlay), licensed under
GPL-3.0, and video and sound are handled by
[GStreamer](https://gstreamer.freedesktop.org/). Personal use and changes are
fine. If you share this app with others, the GPL requires you to share the source
too.

Projection is not affiliated with or endorsed by Apple. AirPlay, iPad, iPhone and
Mac are trademarks of Apple Inc.
