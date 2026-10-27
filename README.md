# NDT Data Quality Inspector

Desktop tool for checking the data quality of ultrasonic (UT) wall-thickness
scans of riser pipe joints (Main Tube, Choke/Kill and Booster lines). Built on
[NiceGUI](https://nicegui.io) and packaged as a Windows `.exe` with PyInstaller
(business logic compiled with Cython).

## What it does

1. **Add files**: drop CSV or `.xlsx` grids, check the pipe type read from
   each file name, then confirm. Instrument metadata is skipped, the header
   row (including `mm` labels) and the position index column are detected.
2. **Classify** every cell: empty/zero, negative, above 120 % of nominal, or
   below a user-set minimum. Quality % = valid cells ÷ total cells:
   ≥ 90 % GOOD, ≥ 80 % WARNING, otherwise FAIL.
3. **Review** below-minimum cells in the review queue: each cell's A-scan
   waveform (draggable front/back cursors give a thickness) and two buttons,
   *Real* or *Not real* (keys R / N), that save and move to the next cell.
   A cell confirmed **Real** is a true thin-wall reading: it counts as valid
   data and is reported separately as "confirmed real".
4. **Store** everything in SQLite at `%LOCALAPPDATA%\NDTInspector\data.db`
   (presets in `presets.json` next to it).
5. **Export** Excel (summary + per-file sheets, optional cell lists with review
   status) and a PDF inspection record (summary with sign-off block, then a
   page per file with its cell map, thin areas and reviewed cells).

On first start a welcome page offers a sample session (bundled sample grids
with a threshold and a matching A-scan) and a one-minute guided tour; both
are also in Settings → Help & about.

## Installing

**First install — the one link to hand out:**
<https://github.com/diabdimash/ndt-inspector-releases/releases/latest/download/NDT-Inspector-Setup.exe>
always downloads the newest installer (each release carries a copy under
this fixed name).

1. Open the link; the browser downloads `NDT-Inspector-Setup.exe` (≈ 45 MB).
2. Run it. Until the program is code-signed, Windows SmartScreen may say
   *"Windows protected your PC"*: click **More info → Run anyway**.
3. Accept the licence, keep the suggested folder, tick the desktop icon if
   wanted, **Install**, then **Finish** — NDT Inspector opens and shows the
   welcome page with the sample session and the tour.

No administrator rights are needed. From then on updates come from inside
the app (a banner, **Install & restart**).

Run `NDT-Inspector-<version>-Setup.exe`. It installs for the current Windows
user only (no administrator rights needed) into
`%LOCALAPPDATA%\Programs\NDT Inspector`, adds NDT Inspector to the Start
menu (and, if ticked, the desktop) and to *Settings → Apps*, where it can be
uninstalled. Uninstalling removes the program but keeps the data in
`%LOCALAPPDATA%\NDTInspector`. Later versions install themselves from inside
the app (see below); running a newer Setup by hand also works. If NDT
Inspector is running, Setup asks you to quit it first.

## Starting and stopping (packaged app)

- **Start:** *NDT Inspector* in the Start menu (or the desktop icon). It
  opens in a window of its own (Microsoft Edge WebView2, part of Windows 11
  and current Windows 10). Without WebView2, or with the environment
  variable `NDT_BROWSER=1`, it opens in the default browser instead.
- **Navigate:** the sidebar is on every screen (icons only in a narrow
  window); its arrows go back and forward, as do Alt+← / Alt+→ and the
  mouse's side buttons.
- **Stop:** close the window, or click the power button at the bottom of the
  sidebar. In a browser, the app stops by itself about 20 seconds after the
  last tab closes; reloading the page is fine.
- **Starting it again while it runs** brings the running copy to the front
  instead of starting a second one.
- The app only answers this browser on this PC: it listens on `127.0.0.1`,
  checks the Host header, and requires a per-launch access key (passed to
  the browser once, then kept in a cookie). Other users on a shared Windows
  server cannot open someone else's copy.
- Logs: `%LOCALAPPDATA%\NDTInspector\logs\app.log`. If the app cannot start,
  a message box points there.
- Data: `%LOCALAPPDATA%\NDTInspector` (database, presets, logs, database
  backups taken before every schema upgrade). Versions before 2.3 used
  `%APPDATA%`; data is moved over automatically once.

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

Then open <http://localhost:8090> (or set `NDT_WINDOW=1` to try the app
window). Before pushing, run the same checks CI runs:

```bash
.venv\Scripts\python -m ruff check .
```

```bash
.venv\Scripts\python -m mypy core export services models.py views app.py main.py release.py build_app.py ui_common.py window_host.py tools
```

```bash
.venv\Scripts\python -m pytest --cov
```

`requirements.lock` pins every package (with hashes) for development, CI and
release builds. To change a dependency, edit `requirements*.txt` and
regenerate the lock:

```bash
.venv\Scripts\python -m piptools compile --generate-hashes --allow-unsafe --strip-extras -o requirements.lock requirements-dev.txt
```

CI (`.github/workflows/ci.yml`) runs lint, type check, tests with coverage
and a dependency vulnerability audit on every push and pull request.

## Build the Windows app

`BUILD.bat` makes the installer, `dist\NDT-Inspector-<version>-Setup.exe`,
the one file to give to users. It compiles the business logic (`core`,
`export`, `services`, `models.py`) with Cython, packages everything with
PyInstaller into `dist\NDT Inspector\`, runs the packaged exe with
`--selftest` (parse a sample, write an Excel and a PDF report, so a bundle
with missing modules fails the build instead of failing in the field), and
wraps that folder in an installer with Inno Setup (`installer\NDT
Inspector.iss`). `LICENSE.txt` (shown by Setup) and `THIRD_PARTY_NOTICES.txt`
(generated from the bundled packages) are installed next to the exe.

It needs *Visual Studio Build Tools → Desktop development with C++* (for
Cython) and [Inno Setup 6](https://jrsoftware.org/isinfo.php)
(`winget install JRSoftware.InnoSetup`). `BUILD_TEST.bat` is a quicker build
without Cython that starts the app afterwards; use it to check a change, not
to ship.

## Releases and automatic updates

Source stays in this private repo. Only the compiled build is published, to
the public releases-only repo
[`diabdimash/ndt-inspector-releases`](https://github.com/diabdimash/ndt-inspector-releases).
Installed apps check it at start-up (and every 6 hours), show a banner when a
newer version exists, and update themselves on **Install & restart**.

**Publishing a release**

1. Bump `version.py` (e.g. `2.4.0`), add a section to `CHANGELOG.md`, commit.
2. `git tag -a v2.4.0 -m "One-line summary users see in the banner"`
3. `git push origin main v2.4.0`

The *Release* GitHub Action then installs the locked dependencies, runs lint,
type check, tests and the vulnerability audit, builds with Cython, runs the
self-test, code-signs the exe (if a certificate is configured), builds and
signs `NDT-Inspector-2.4.0-Setup.exe`, packages
`NDT-Inspector-2.4.0-win64.zip`, signs `latest.json` and publishes all three
to the releases repo. A tag with a suffix (`v2.4.0-rc1`) is published as a
pre-release, which installed apps ignore.

**How an update is applied**

The app downloads the installer to `%LOCALAPPDATA%\NDTInspector\updates`
and checks its size and SHA-256 (both inside the signed manifest). A small
script then waits for the app to exit, backs up the exe and `_internal`
folder, runs the installer silently into the app's own folder, restores the
backup if it fails, and starts the app again. The whole build is replaced
every time, because compiled `.pyd` modules only work with the Python they
were built with. Data in `%LOCALAPPDATA%\NDTInspector` (sessions, reviews,
presets) is never touched. The script logs to `update.log` and the installer
to `setup.log`, both in that `updates` folder.

Copies older than 2.4 were unzipped by hand and do not know the installer:
they read the zip from the same manifest and copy it over their folder as
before. Their next update (2.4 → later) runs the installer into that same
folder, after which they appear in *Settings → Apps* like a fresh install.

Windows limits paths to 260 characters, and the bundle's deepest files sit
about 110 characters below the app folder; the default install folder is
well inside that. A hand-picked very deep folder stops the app from starting.

**Signing key.** Manifests are signed with Ed25519. The public key is
compiled into the app (`core/update_config.py`). The private key is the
`NDT_UPDATE_SIGNING_KEY` Actions secret (created by
`tools/make_signing_key.py`). Keep a backup of it. Without it, no installed
copy will accept a new release.

**Other sources.** Set `NDT_UPDATE_MANIFEST` to a URL or to a `latest.json`
on a network share to use a different update source. Make that `latest.json`
with `python release.py --sign --url-base ""` so the installer and zip are
found next to it.
Copies in a folder the user cannot write to (e.g. `Program Files`) are told
to download the update manually instead.

**One-time setup** (Settings → Secrets and variables → Actions in this repo):

| Secret | Value |
|---|---|
| `NDT_UPDATE_SIGNING_KEY` | contents of the private key file |
| `RELEASES_REPO_TOKEN` | fine-grained token, *Contents: read and write* on the releases repo only |
| `WINDOWS_CERT_PFX_BASE64` *(optional)* | base64 of an Authenticode code-signing `.pfx`; removes the SmartScreen "unknown publisher" warning |
| `WINDOWS_CERT_PASSWORD` *(optional)* | the `.pfx` password |

## Layout

Three layers: the screens (`views/`) call the application services
(`services/`), which use the engine (`core/`) and reports (`export/`). Screens
never touch the database directly (a test enforces this), and their looks
come from one stylesheet, `assets/app.css`.

| Path | Purpose |
|---|---|
| `core/grid_parser.py` | CSV/XLSX → grid + position labels |
| `core/cleanliness.py` | Cell classification and quality statistics |
| `core/storage.py` | SQLite persistence: versioned schema, backups, review history |
| `core/paths.py` | Where app data lives |
| `core/ascan.py` | Indexes multi-GB A-scan TXT files, reads waveforms |
| `core/presets.py` | Manufacturer nominal thicknesses, pipe-type detection |
| `models.py` | `FileAnalysis` and stats conversion (pure data, no database) |
| `services/` | What the screens can do: sessions, files, reviews, presets, reports |
| `views/shell.py` | Page frame: sidebar and the screen area |
| `views/sessions.py`, `session.py` | Sessions list; a session's files, summary and bulk settings |
| `views/file_panel.py` | File record panel: settings, composition, wall map, problems, history |
| `views/review.py`, `waveform.py` | A-scan review queue and the interactive waveform |
| `views/upload.py`, `settings.py` | Add files; models, updates, data, about |
| `views/state.py` | Per-tab UI state and the one-change-at-a-time guard |
| `ui_common.py` | Small UI building blocks (buttons, chips, bars, dialogs) |
| `assets/app.css` | The stylesheet |
| `export/` | Excel and PDF reports, A-scan SVGs |
| `build_app.py` | Cython + PyInstaller build with self-test, then the installer |
| `installer/NDT Inspector.iss` | Inno Setup script for the per-user installer |
| `core/updater.py` | Update check, signed manifest, download, swap |
| `views/updates.py` | Update banner and install dialog |
| `views/lifecycle.py` | Start/stop, single instance, access key |
| `release.py` | Installer + zip + signed `latest.json` for a release |
| `version.py` | The app version (single source) |
| `tools/` | Signing key, third-party notices and app icon (`make_icon.py`) generators |
| `CHANGELOG.md` | What changed in each version |

## Things to verify with real data

* A-scan lookup maps a grid cell's **row label to the A-scan Y position** and
  its **column label to X**. Confirm this matches your instrument's axes.
