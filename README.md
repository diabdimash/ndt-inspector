# NDT Data Quality Inspector

Desktop tool for checking the data quality of ultrasonic (UT) wall-thickness
scans of riser pipe joints (Main Tube, Choke/Kill and Booster lines). Built on
[NiceGUI](https://nicegui.io) and packaged as a Windows `.exe` with PyInstaller
(business logic compiled with Cython).

## What it does

1. **Upload** CSV or `.xlsx` grids. Instrument metadata is skipped, the header
   row (including `mm` labels) and the position index column are detected.
2. **Classify** every cell: empty/zero, negative, above 120 % of nominal, or
   below a user-set minimum. Quality % = valid cells ÷ total cells:
   ≥ 90 % GOOD, ≥ 80 % WARNING, otherwise FAIL.
3. **Review** below-minimum cells against the A-scan waveform (draggable
   front/back cursors give a thickness) and mark them *Real* or *Not real*.
   A cell confirmed **Real** is a true thin-wall reading: it counts as valid
   data and is reported separately as "confirmed real".
4. **Store** everything in SQLite at `%APPDATA%\NDTInspector\data.db`
   (presets in `presets.json` next to it).
5. **Export** Excel (summary + per-file sheets, optional cell lists with review
   status) and PDF reports.

## Run from source

```bash
python -m venv .venv
.venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\python main.py
```

Then open <http://localhost:8090>.

## Tests

```bash
.venv\Scripts\python -m pytest
```

## Build the Windows app

`BUILD.bat` (Cython-protected) or `BUILD_TEST.bat` (no compilation). The
protected build needs *Visual Studio Build Tools → Desktop development with
C++*. Every build finishes by running the packaged exe with `--selftest`
(parse a sample, write an Excel and a PDF report), so a bundle with missing
modules fails the build instead of failing in the field.

## Layout

| Path | Purpose |
|---|---|
| `core/grid_parser.py` | CSV/XLSX → grid + position labels |
| `core/cleanliness.py` | Cell classification and quality statistics |
| `core/storage.py` | SQLite persistence (one connection per thread) |
| `core/ascan.py` | Indexes multi-GB A-scan TXT files, reads waveforms |
| `core/presets.py` | Manufacturer nominal thicknesses, pipe-type detection |
| `models.py` | `FileAnalysis`, `PageState` |
| `views/` | NiceGUI pages and dialogs |
| `export/` | Excel and PDF reports |
| `build.py` | Cython + PyInstaller build with self-test |

## Things to verify with real data

* The bundled `samples/sample_BR_issues.csv` (~25.4 mm wall) and
  `samples/sample_CK.csv` (~15.8 mm) do not match the MR-6 presets for those
  lines (Booster 0.5″ = 12.7 mm, Choke/Kill 1.0″ = 25.4 mm). With the presets
  the Booster sample scores 0 % because every cell is "above 120 % of nominal".
  Either the samples or the preset values need checking.
* A-scan lookup maps a grid cell's **row label to the A-scan Y position** and
  its **column label to X**. Confirm this matches your instrument's axes.
