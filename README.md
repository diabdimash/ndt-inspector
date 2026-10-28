# NDT Inspector

Windows app for checking the quality of ultrasonic (UT) wall thickness data
from riser joints (Main Tube, Choke/Kill and Booster lines) before it goes
into a report.

You load the thickness grids exported by the scanner, the app scores how much
of each joint holds a usable reading, and you go through the thin spots on the
A-scan and mark each one as real or not. At the end you export an Excel file
and a PDF report.

It is written in Python with [NiceGUI](https://nicegui.io), compiled with
Cython and packaged with PyInstaller and Inno Setup.

## How it works

1. Add CSV or .xlsx grids to a session. The pipe type is taken from the file
   name (MT, CK, BR and so on) and can be changed before the files are saved.
   Header rows, mm labels and the position column are picked up automatically.
2. Each cell is classed as valid, empty or zero, negative, high (above 120% of
   nominal) or below the threshold you set. Quality is valid cells divided by
   all cells: 90% or more is GOOD, 80% or more is WARNING, anything lower is
   FAIL.
3. Cells below the threshold go into a review queue. For each one you see the
   A-scan waveform with front and back wall cursors, and you mark it Real or
   Not real (keys R and N). A cell confirmed as real is a genuine thin reading:
   it counts as valid and is listed separately in the reports.
4. Export an Excel workbook (summary plus a sheet per file) or a PDF report
   (summary with a sign-off block, then a page per file with its cell map, thin
   areas and reviewed cells).

Everything is stored locally in SQLite in `%LOCALAPPDATA%\NDTInspector`.

The first time the app starts it shows a short welcome page with a sample
session and a guided tour. Both can be opened again later from
Settings > Help & about.

## Installing

Send people this link. It always points to the newest installer:

https://github.com/diabdimash/ndt-inspector-releases/releases/latest/download/NDT-Inspector-Setup.exe

Run the downloaded file. Until the exe is code signed, Windows SmartScreen may
show "Windows protected your PC"; click More info, then Run anyway. No admin
rights are needed.

The app installs for the current user into
`%LOCALAPPDATA%\Programs\NDT Inspector` and shows up in the Start menu and in
Settings > Apps, where it can be uninstalled. Uninstalling keeps the data
folder. If the app is running, the installer asks you to close it first.

After that, new versions are offered inside the app and install with one
click (Install & restart).

## Using the packaged app

- It opens in its own window (Microsoft Edge WebView2, which comes with
  Windows 11 and current Windows 10). On a PC without WebView2, or with the
  environment variable `NDT_BROWSER=1`, it opens in the default browser.
- Close the window to quit. Starting it again while it is running just brings
  the open window to the front.
- Alt+Left / Alt+Right and the mouse side buttons go back and forward.
- Settings > Display changes the size. Auto makes it bigger on large screens,
  and Ctrl + mouse wheel works too.
- The local server only listens on 127.0.0.1 and needs a key that changes on
  every start, so other users on a shared Windows server cannot open your
  copy.
- Logs are in `%LOCALAPPDATA%\NDTInspector\logs\app.log`.
- Versions before 2.3 kept their data in `%APPDATA%`; it is moved over once,
  automatically.

## Development

```bash
python -m venv .venv
```

```bash
.venv\Scripts\python -m pip install --require-hashes -r requirements.lock
```

```bash
.venv\Scripts\python main.py
```

Then open http://localhost:8090, or set `NDT_WINDOW=1` to run it in the app
window instead.

Checks (the same ones CI runs):

```bash
.venv\Scripts\python -m ruff check .
```

```bash
.venv\Scripts\python -m mypy core export services models.py views app.py main.py release.py build_app.py ui_common.py window_host.py tools
```

```bash
.venv\Scripts\python -m pytest --cov
```

`requirements.lock` pins every package with hashes. To change a dependency,
edit the `requirements*.txt` files and rebuild the lock:

```bash
.venv\Scripts\python -m piptools compile --generate-hashes --allow-unsafe --strip-extras -o requirements.lock requirements-dev.txt
```

## Building

`BUILD.bat` produces `dist\NDT-Inspector-<version>-Setup.exe`, which is the
only file users need. It compiles `core`, `export`, `services` and
`models.py` with Cython, packages the app with PyInstaller, runs the packaged
exe with `--selftest` (parses a sample and writes an Excel and a PDF, so a
broken bundle fails here and not on someone's PC) and then builds the
installer from `installer\NDT Inspector.iss`.

You need Visual Studio Build Tools (Desktop development with C++) for Cython
and [Inno Setup 6](https://jrsoftware.org/isinfo.php)
(`winget install JRSoftware.InnoSetup`). `BUILD_TEST.bat` skips Cython and is
handy for a quick check, but don't ship from it.

## Releases and updates

The source stays in this private repo. Only the built app goes to the public
[ndt-inspector-releases](https://github.com/diabdimash/ndt-inspector-releases)
repo, which installed copies check at start and every 6 hours.

To release:

1. Bump `version.py` and add a section to `CHANGELOG.md`, then commit.
2. `git tag -a v2.5.4 -m "One line that users will see in the update banner"`
3. `git push origin main v2.5.4`

The Release workflow then runs the checks, builds with Cython, runs the self
test, signs the exe if a certificate is set up, builds the installer, signs
the update manifest and publishes the installer (also as
`NDT-Inspector-Setup.exe`), a zip and `latest.json`. Tags with a suffix, like
`v2.5.4-rc1`, become pre-releases, which installed apps ignore.

How an update is installed: the app downloads the installer into
`%LOCALAPPDATA%\NDTInspector\updates` and checks its size and SHA-256 against
the signed manifest. A small script waits for the app to close, backs up the
current version, runs the installer silently over it, puts the backup back if
anything fails and restarts the app. User data is never touched. The script
writes `update.log` and the installer writes `setup.log` in the same folder.

Copies older than 2.4 were unzipped by hand. They still update from the zip
listed in the same manifest, and their next update after that goes through the
installer.

The manifest is signed with Ed25519. The public key is built into the app
(`core/update_config.py`) and the private key is the `NDT_UPDATE_SIGNING_KEY`
Actions secret, made with `tools/make_signing_key.py`. Keep a backup of that
key: without it no installed copy will accept a new release.

To update from somewhere else, for example a network share, set
`NDT_UPDATE_MANIFEST` to a URL or a path to a `latest.json` built with
`python release.py --sign --url-base ""`.

Secrets needed in this repo (Settings > Secrets and variables > Actions):

| Secret | What it is |
|---|---|
| `NDT_UPDATE_SIGNING_KEY` | the private key file's contents |
| `RELEASES_REPO_TOKEN` | fine-grained token with Contents read/write on the releases repo |
| `WINDOWS_CERT_PFX_BASE64` (optional) | base64 of a code signing .pfx, removes the SmartScreen warning |
| `WINDOWS_CERT_PASSWORD` (optional) | password for the .pfx |

## Code layout

Screens (`views/`) only talk to `services/`, which use the engine in `core/`
and the report writers in `export/`. A test makes sure no screen touches the
database directly. All styling is in `assets/app.css`.

| Path | What's in it |
|---|---|
| `core/grid_parser.py` | reads CSV/XLSX into a grid with position labels |
| `core/cleanliness.py` | cell classes and quality figures |
| `core/storage.py` | SQLite: schema versions, backups, review history |
| `core/ascan.py` | indexes large A-scan TXT files and reads waveforms |
| `core/presets.py` | nominal thicknesses per model, pipe type from file names |
| `core/updater.py` | update check, signed manifest, download, install |
| `models.py` | `FileAnalysis` and stats conversion |
| `services/` | sessions, files, reviews, presets, reports, the sample session |
| `views/` | the screens: sessions, session, file inspector, review, upload, settings, tour |
| `views/lifecycle.py` | start and stop, single instance, access key, window |
| `window_host.py` | set-up of the app window process (DPI, zoom) |
| `export/` | Excel and PDF reports |
| `installer/NDT Inspector.iss` | Inno Setup script |
| `build_app.py`, `release.py` | build with self test, release packaging |
| `tools/` | signing key, third-party notices, app icon |

## Still to confirm with real data

The A-scan lookup assumes a grid cell's row label is the A-scan Y position
and its column label is X. Check that this matches your instrument.
