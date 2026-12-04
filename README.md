# MockTest Tracker

A polished, fully **offline** Windows desktop app for tracking JEE Main, JEE Advanced and ISI
mock tests — statistics, graphs, history and backups, with no account or internet required.

Built with **Python · PySide6 (Qt) · SQLite · Matplotlib**, packaged with **PyInstaller**.

---

## 1. Quick start

| | |
|---|---|
| **Executable** | `dist/MockTestTracker.exe` |
| **Launch** | Double-click it. No Python installation needed. |
| **Your data** | `%LOCALAPPDATA%\MockTestTracker\mocktest_tracker.db` |
| **Backups** | `%LOCALAPPDATA%\MockTestTracker\backups\` (Settings → Back up database) |

The database lives **outside** the executable, so replacing / updating `MockTestTracker.exe`
never touches your records. Deleting the `.exe` and downloading a newer build keeps all data.

---

## 2. What's implemented

### Categories & navigation (two levels)

**Principal category → subcategory.** Only subcategories accept tests.

```
ISI            → RSM                        (logs Math (Non routine))
JEE Advanced   → Allen Full Mocks            (Maths, Physics, Chemistry)
               → VU Mocks                   (Physics)
JEE Mains      → Allen Full Mocks            (Maths, Physics, Chemistry)
```

- Each principal shows a nested list in the sidebar plus an inline **+ Add subcategory** row.
- **Right-click any principal category** in the sidebar → *Add subcategory…*.
  Right-click a subcategory → *Choose subjects logged…*, *Log a test here…*, Rename, Delete.
- You can create your own principals (sidebar → *+ New principal category*) and any number of
  subcategories under them, choose which subjects each subcategory logs, rename or delete them.
  Built-in categories are protected from deletion; user-created ones delete with confirmation
  (their tests go with them).

### Subjects (4 by default, extendable)
`Maths`, `Physics`, `Chemistry`, `Math (Non routine)` — add your own in
**Settings → Subjects** (or inline from either category dialog). Each subcategory declares which
subjects it logs, and logging a test records a **per-subject breakdown row**
(max marks / obtained / questions / correct / incorrect, unattempted computed).

### Adding / editing a test
Mandatory: subcategory, name, date, total marks, obtained marks, total / correct / incorrect
questions. **Unattempted is computed automatically** (`total − correct − incorrect`) and is
read-only — both on the totals and per subject row.

Optional fields are all free-typed text inputs (no spinner that swallows keyboard input):
**Time taken (min)** — how long *you* took · **Test time (min)** — how long the paper allowed ·
**Percentile** · **Rank ____ / ____** — your rank on the left, total who attempted on the right
(stored as two numbers, shown as `42/12,500`) · remarks.

A **Subject breakdown** table shows one editable row per subject mapped to the chosen
subcategory, with a *Copy totals from subject breakdown* button. The calendar popup is fully
styled in both themes so dates stay legible.

Validation is enforced with readable inline errors:
negative counts rejected · `correct + incorrect ≤ total` · `total marks > 0` · numeric marks ·
valid date · all mandatory fields. **Decimal and negative marks** are fully supported.

Every record can be viewed, edited, duplicated (as a starting point for a new entry), or
deleted after a confirmation dialog. Statistics and graphs update immediately.

### Statistics (per category)
Tests taken · average marks · average % · highest · lowest · latest · average of last 5 ·
average of last 10 · median % · standard deviation · average accuracy · accuracy per test ·
attempt rate · average correct / incorrect / unattempted · best percentile · trend
(recent vs previous window) labelled *Improving / Steady / Declining*.

Comparisons across tests always use **percentages**, never raw marks, because maximum marks
and marking schemes differ.

### Graphs (Matplotlib, real data only)
1. Score progression (marks or %) with a 3-test moving average + best-score callout
2. Correct vs Incorrect vs Unattempted stacked bars
3. Accuracy progression (optionally with attempt rate)
4. Average performance (running average)
5. Category comparison (average % per subject / series)

Every card shows a clean empty state when no tests exist — never fake curves. Period filters:
All time / 30d / 90d / 6m / 12m / This year.

### Subject statistics — outside the mocks section
Sidebar → **SUBJECTS → All subjects** and one entry per subject:

- Per-subject KPIs: tests logged, average %, best, latest, accuracy, consistency (σ), average
  marks, median %, last-5 average, average correct / incorrect / unattempted.
- Two charts: the subject's own score progression, and *Average % by source subcategory*.
- A **“Where these datapoints came from”** table listing every contributing entry:
  date · mock test · subcategory · marks · max · % · correct · incorrect · unattempted.
- All subjects compared: side-by-side bar chart, per-subject cards, and a summary table with a
  *Logged by* column.

Mock-level statistics stay exactly as before, scoped to their own category.

### Test history table
Date · test · category/subject · marks · max · % · correct · incorrect · unattempted, with
search, sorting (date, %, marks, name), row actions menu, and a details dialog that also shows
test time, `rank/participants` and the subject breakdown.

### Data management (Settings)
Backup database · restore from backup (with automatic `.pre-restore.bak` safety copy) ·
export all tests to CSV · import CSV with per-row validation (nothing is imported if any row
is invalid; missing categories are created automatically).

CSV is Excel-friendly (`utf-8-sig`) and accepts common header aliases such as
`marks`, `score`, `max marks`, `category`, `test date`.

### Appearance
Light & dark themes, remembered across restarts, resizable layout, window size restored,
vector icons, keyboard shortcuts (`Ctrl+N` add test, `Ctrl+D` theme, `Ctrl+1/2` jump).

---

## 3. Where data is stored

```
%LOCALAPPDATA%\MockTestTracker\
├── mocktest_tracker.db          <- all tests + categories + settings
├── mocktest_tracker.db-pre-restore.bak   (only after a restore)
└── backups\                     <- default folder for "Back up database"
```

Override the location with the `MOCKTEST_TRACKER_DATA_DIR` environment variable (used by the
test suite and for portable installs).

**Backing up:** Settings → *Back up database* and save the `.db` file anywhere (USB, cloud,
email). To restore, Settings → *Restore from backup*. You can also copy the `.db` file
manually while the app is closed.

---

## 4. Rebuilding the executable

### On Windows (recommended, reproducible)
```bat
build_windows.bat
```
Creates a virtualenv, installs `requirements.txt`, regenerates the icon, runs the test suite,
then builds `dist\MockTestTracker.exe` with `--onefile --windowed`. Requires Python 3.11 x64.

### Manual command
```bat
pip install -r requirements.txt
python build_tools\make_icon.py
pyinstaller --noconfirm --clean --onefile --windowed ^
    --name MockTestTracker --icon assets\app_icon.ico ^
    --add-data "assets;assets" ^
    --hidden-import PySide6.QtSvg ^
    --hidden-import matplotlib.backends.backend_qtagg ^
    --exclude-module tkinter run.py
```
Or use the provided spec: `pyinstaller --noconfirm MockTestTracker.spec`
(produces a one-folder build — handy when debugging).

### Run from source
```bash
python -m venv .venv && .venv\Scripts\activate
pip install -r requirements.txt
python run.py
```

### Tests
```bash
pip install -r requirements-dev.txt
python -m pytest tests -q      # 67 tests: statistics, database, CSV, backups, UI smoke
```

---

## 5. Project layout

```
mocktest_tracker/
├── config.py            persistent paths (LOCALAPPDATA), bundled asset resolution
├── database.py          schema, migrations, validation, CRUD, backup/restore
├── stats.py             all statistics (pure functions, unit-tested)
├── io_csv.py            CSV export / tolerant, validating import
├── main.py              entry point (QApplication bootstrap)
└── ui/
    ├── theme.py         light / dark palettes + full Qt stylesheet
    ├── icons.py         inline-SVG icon set (crisp, theme-recoloured)
    ├── widgets.py       StatCard, DataTable, EmptyState, Toast, Sparkline…
    ├── charts.py        Matplotlib canvases + ChartCard with empty states
    ├── dialogs.py       TestDialog, TestDetailDialog, NewCategoryDialog
    ├── app_state.py     database handle, theme, signal bus
    ├── main_window.py   sidebar + stacked pages
    └── pages/           dashboard.py, category.py, settings.py
tests/                   pytest suite
build_tools/             make_icon.py, screenshot.py (dev visual check)
assets/                  app_icon.png / .ico
```

Design decisions worth knowing:
- Derived values (%, accuracy, unattempted) are **never stored** — they are computed, so an
  edit can never leave stale statistics behind.
- Schema changes go through a numbered migration table, so future versions can upgrade an
  existing database safely.
- Charts are drawn by pure renderer functions, making them testable without a GUI.

---

## 6. Status

- ✅ 93 automated tests passing (statistics, schema v2, migration v1→v2, CSV, backup, UI)
- ✅ Schema v2: principals, subcategories, subjects, per-subject breakdown, time/test time,
  rank + participants
- ✅ Existing v1 databases upgrade automatically on first open (tests are re-homed onto the new
  subcategories, nothing is lost)
- ⚠️ `dist/MockTestTracker.exe` currently holds the **v1 build**. Re-run `build_windows.bat` on
  Windows to package these v2 changes — the build script regenerates the icon, runs the full
  test suite, then produces a new single-file exe.
- ⚠️ A final double-click check on real Windows is recommended.
