# Changelog

All notable changes to NDT Inspector. Versions follow MAJOR.MINOR.PATCH;
the version in `version.py` and the release tag must match.

## 2.5.4

- Text and formatting polish in the app and the Excel and PDF reports.

## 2.5.3

### New logo
- An A-scan echo on a dark teal-to-navy gradient, on the program, the
  installer, the window and taskbar, the sidebar and the PDF reports
  (drawn heavier at small sizes so it stays readable).

### Reports
- Excel: a title and a who/when line, four key figures, and the files as an
  Excel table (banded rows, sort and filter, a data bar on Quality, the
  status coloured); each file's sheet has its settings and cell counts
  side by side and its cells as a table with the review highlighted.
- PDF: each file's cell map marks where its thinnest (dark dot) and
  thickest (white dot) valid readings are, with both values and positions
  under the map. The build checks that the report logo is bundled.

### Install
- Every release also carries the installer as `NDT-Inspector-Setup.exe`, so
  one fixed link always downloads the newest version:
  https://github.com/diabdimash/ndt-inspector-releases/releases/latest/download/NDT-Inspector-Setup.exe

### Security
- Each launch is served under its own host name (`ndt-<random>.localhost`),
  so its access cookie is never sent to other servers on 127.0.0.1 (in a
  browser, other ports of one host share cookies).
- Grid files over 5 million cells (ten times a long joint) and uploads over
  200 MB are refused before they can exhaust memory; a crafted 24 KB file
  used to take 160 MB.
- The window's debugging port only works when running from source.
- Names with a quote can no longer add attributes to the page; an A-scan
  header cannot ask for an absurd number of samples.
- On a shared Windows server an update no longer waits for other users'
  copies; the reviewer name comes from Windows, not an environment variable.

### Performance and disk space
- A file's grid (~14 MB in memory for a long joint) is let go after adding
  files, bulk changes and exports instead of staying in memory.
- The database gives space back when sessions or files are deleted
  (incremental auto-vacuum; switched on once, 0.4 s for a 32 MB database).
- Backups before a database upgrade are compacted and only two are kept,
  newest by date.
- The previous version's backup (~110-170 MB) and staged downloads are
  removed when the app starts; the A-scan index cache holds one file
  (~80 MB for a long joint) instead of three; app.log is kept under 5 MB
  while the app runs.

## 2.5.2

- Setting the threshold of several files no longer opens a floating menu:
  Threshold turns the selection bar itself into the editor (value, Set,
  Remove, Cancel; Enter sets, Esc cancels), with the current values shown.
- The guided tour covers the whole app in 20 steps: the session, the
  selection bar, reports, adding files, the file inspector's Map, Profile
  and Cells, the A-scan review (waveform, cursors, Real / Not real keys,
  the queue), models and pipe presets, updates, data and help. Back works
  across screens.
- Sidebar: Quit and the update button are gone (closing the window quits;
  the version at the bottom checks for updates when clicked), and so are
  the back / forward arrows - every screen has the sidebar and, below a
  session, a breadcrumb or close button; Alt + Left / Right still work.
- The window's title bar and border take the app's colours (Windows 11)
  and the title is just "NDT Inspector".
- Add files uses the full width, lined up with the breadcrumb, with the
  count and the Cancel / Add buttons on one row.
- Going to another screen with a file open closes the file inspector
  instead of leaving it over the new screen.
- Sharp text on every monitor: the window is per-monitor DPI aware, so
  Windows no longer stretches it (blurry) on a screen whose scaling
  differs from the main one.
- Larger on big screens: Settings > Display sets the size (Auto, 90-150 %);
  Auto draws the app larger on large monitors and follows the window to
  another monitor. Ctrl + mouse wheel zooms too, and the size is
  remembered.
- The tour no longer flickers between steps: the card stays put and the
  outline slides to the next part instead of jumping.

## 2.5.1

- Updating takes one click: Install & restart downloads the update, then
  installs it and restarts (Cancel stops the download). Before, the dialog
  asked a second time.
- Excel report made lean: the session name, one line saying who made it
  and when, and one row per file (no key figures, method or sign-off;
  no separate % columns); each file's sheet is its settings and its cells.
  Gridlines are back.
- PDF report: each file's page shows its minimum and maximum valid reading.
- The icon is a crisp 3 x 3 grid up to 48 px (title bar, taskbar, Start
  menu, desktop), drawn on whole pixels so it stays sharp.

## 2.5.0

- An app icon (a thickness map with one cell below the threshold) on the
  program, the installer, the window, the taskbar and the sidebar.
- PDF report rebuilt as a formal inspection record: a ruled header on every
  page (report number, session, model, date, software, page x of y), the
  key figures, the results per file, the method and limitations and a
  Prepared / Reviewed / Approved sign-off block; then a page per file with
  its settings, cell map, thin areas and the cells below its threshold
  (thinnest first) with their review. Numbers round like Excel's.
- Excel report in the same style: report facts and key figures on the
  Summary sheet, figures stored as numbers (they sort, filter and add up),
  header rows frozen and filtered, every sheet set to print landscape on
  one page width with page numbers.
- First start shows a welcome page: what the app does in four steps, a
  sample session to try everything on (sample grids, a threshold and a
  matching A-scan) and a one-minute guided tour over the real screens.
  Both are in Settings > Help & about, which also shows the licence and
  opens the open-source notices.
- The Threshold menu of the selection bar is laid out properly again
  (current value, Enter to set, Remove only when there is one).

## 2.4.1

- NDT Inspector opens in a window of its own instead of a browser tab, and
  closing the window quits it. Starting it again while it runs brings that
  window to the front. Reports are saved with Windows' Save dialog. PCs
  without Microsoft Edge WebView2 (part of Windows 11 and current Windows
  10) keep using the browser.
- Back and forward arrows at the top of the sidebar (also Alt+Left / Alt+Right
  and the mouse's side buttons), since the window has no browser buttons.
- In a narrow window the sidebar shrinks to icons instead of disappearing,
  so Sessions, Settings, the recent sessions and Quit are always reachable.

## 2.4.0

A new look and a faster review. Data from 2.3 is used as it is.

### Screens
- New layout: a sidebar (sessions, settings, recent sessions, quit) and
  full-width screens instead of stacked cards and pop-ups. Every screen has
  its own address, so the browser's Back / Forward buttons and reloading work.
- Sessions are a table: model, files, average quality, status, last change.
  Tick sessions to delete several at once; search, sort, rename from a row menu.
- Each session has two tabs, **Files** and **Review**. Files shows a summary
  (files, average and lowest quality, status, thinnest valid reading, cells
  below the threshold) above the file table. The table keeps every column
  (type, nominal, quality, status, total, valid, empty, high, < threshold with
  the confirmed-real count, min, max, threshold) and adds a bar showing what
  each file's cells are. "Min thres." is now **Threshold**.
- Tick files to set their pipe type or threshold together, review, export or
  delete them (the old Preset / Bulk Min toolbar is gone).
- One status badge style everywhere (Good / Warning / Fail, Real / Not real).
- A file opens in the **file inspector**. A sidebar holds the file's record:
  **Settings** (pipe type, nominal, threshold, A-scan file - each in a field
  box with a pencil or an arrow, so it is clear they can be changed; an
  unset threshold or A-scan file shows a dashed "Set threshold" / "Link
  A-scan file") and **File** facts that cannot be changed (model, grid,
  cells, SHA-256). Next to it: result cards (quality, cells below the
  threshold, thinnest reading, valid cells) and a bar of what the cells are.
  **Map** lists the thin areas
  (touching cells below the threshold, found automatically, thinnest first)
  and shows every cell of the joint unrolled flat: each square is one cell,
  zoom in or out and scroll along and around the joint; the selected area is
  outlined; hover a cell to read it. Click a cell to **select** it: it stays
  outlined with its row and angle highlighted, and a card shows its reading
  and review with Review A-scan / Profile at this angle. Arrow keys move the
  selection, Enter reviews it. **Shift + drag** picks a block of cells; its
  card shows the block's thinnest reading and cells below the threshold, and
  "Review these N" opens the review with only that block's cells (Show all
  goes back to the whole file). **Profile** follows the wall along the joint, the thinnest
  around it or one angle at a time (the line moves smoothly between angles);
  hover shows position, angle and thickness. **Cells** lists every problem
  cell with its review, and the review log.
- Review: one cell at a time with its waveform; **Real** / **Not real**
  (or R / N) saves and moves to the next open cell; Undo (U); J / K to move.
  Front wall, back wall and the measured thickness are shown apart, with a
  bracket between the cursors; the cursors start where the grid reading puts
  the back wall. The file to review is picked in the header. Reading a large
  A-scan file shows its progress. Long cell lists stay fast.
- Add files: files are checked before they are stored; a file whose name
  does not say its pipe type must be given one, unreadable files are listed
  and skipped.
- Settings: models and pipe types (edit, add, delete, reset a built-in model
  to its standard values), updates, data folder, about.

### Installing and updates
- NDT Inspector now comes as an installer, `NDT-Inspector-2.4.0-Setup.exe`.
  It installs for the current user without administrator rights (into
  `%LOCALAPPDATA%\Programs\NDT Inspector`), adds a Start-menu entry, an
  optional desktop icon and an uninstall entry in Settings > Apps.
  Uninstalling keeps your data. Setup asks you to quit the app if it is
  running.
- In-app updates download the new installer and run it silently in the
  app's folder; if it fails, the previous version is restored. Copies
  unzipped by hand before 2.4 update from the zip as before, and their next
  update moves them onto the installer.

### Code
- Screens use a new service layer (`services/`) and never the database
  directly; models no longer read or write the database.
- All styling lives in `assets/app.css`; screens only attach classes.
- Tests cover every screen with NiceGUI's simulated user; coverage rose from
  62% to over 80%.
- Moving data from the old roaming folder skips downloaded updates (their
  long paths could make the move fail) and copies the database last.

## 2.3.0

Everything found in the October 2026 code review. Data and settings move
automatically on first start.

### Results
- CSV / Excel parsing: a trailing delimiter no longer adds a fake empty
  column; row positions are recognised from the header (uneven spacing,
  single-row files, blank top-left cell); Excel sheets are read in full even
  when the file's size tag is wrong; dates and metadata lines no longer
  break or pollute the grid; `;`-separated files with decimal commas and
  Windows-1252 files are supported.
- A-scan: a cell only shows a scan within half a raster step of its
  position (otherwise the viewer says so and reviewing is disabled);
  non-numeric labels are refused; header numbers with thousands separators
  parse; the viewer shows which scan position it displays and warns about
  default velocity or inconsistent timing.
- Apply / Set can no longer change another session's files; only one bulk
  change runs at a time; Set with an empty box asks for a value.
- A session whose model was deleted still opens; models in use cannot be
  deleted.

### Reports and traceability
- Reports state the software version, who generated them, the method and
  thresholds, and that quality means data quality, not pipe integrity.
- Each upload records the file's SHA-256 (shown in Excel reports).
- Reviews record the reviewer and the minimum in force; every Real / Not
  real / clear is kept in a review history. Excel lists reviewer, time and
  measured thickness for below-minimum cells.
- Excel text is never stored as a live formula; characters Excel cannot
  store are removed.

### Reliability
- The detail dialog no longer closes itself; values typed in the table are
  no longer lost; upload "Done" waits for files still processing; heavy
  work runs off the UI thread; memory is released when dialogs close.
- Database: schema versioning, an automatic backup before every upgrade,
  upgrades and multi-row writes are all-or-nothing, and a failed upgrade
  stops start-up with a clear message.
- Data moves from `%APPDATA%` (roaming) to `%LOCALAPPDATA%\NDTInspector`.
- Presets: built-ins are merged under your values (new built-ins arrive with
  updates), saves are atomic, all tabs share one presets list.

### Security
- NiceGUI 2.24 to 3.18 (fixes 14 published advisories).
- The app answers only this browser: a per-launch access key, localhost
  Host check, and one running copy per Windows log-on.
- Updates: pre-releases sort correctly; Cancel stops a download; the update
  script handles any characters in paths, waits for every running copy,
  never skips files, restarts the old version if an update is cancelled,
  and failed updates are reported on the next start.

### Project
- Hash-pinned `requirements.lock`; CI on every push (lint, types, tests,
  coverage, vulnerability audit); release builds install only locked
  versions and support Authenticode signing.
- ruff and mypy configured and clean; 84 tests including UI smoke tests and
  real runs of the update script.
- `LICENSE.txt` and `THIRD_PARTY_NOTICES.txt` ship with every build.
- `build.py` renamed to `build_app.py`.

## 2.2.0
- No console window; the app stops when the last browser tab closes or from
  the Quit button; starting it again opens the running copy.
- Server bound to 127.0.0.1.

## 2.1.0
- First release with signed automatic updates.
