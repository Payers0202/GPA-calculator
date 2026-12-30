# Changelog

All notable changes to **GPA Calculator** are listed here. The app follows a
simple `3.x` version scheme shown in the window title and in the header credit.

## [3.11] - 2026-12-30

### Added

- Optional **course catalog server** (`catalog_server.py`, standard library
  only): stores courses and their ECTS values in SQLite, seeds a new database
  from `assets\course_catalog.csv`, and serves them over HTTP
  (`GET /api/courses`, `GET /api/health`, ETag/304 support). Adding, editing
  and deleting courses requires the `X-Admin-Key` header (set
  `GPA_ADMIN_KEY` or `--admin-key`; a random key is generated and printed if
  none is given). Invalid requests return clear JSON errors, and a revision
  counter plus timestamp change on every edit.
- Browser **admin panel** at `/admin`: enter the admin key, search courses,
  edit names and ECTS values, delete courses and add new ones. ECTS is
  validated as 0-30 with at most 2 decimals.
- The app now downloads the catalog at launch in a background thread (window
  never blocks), caches it as `courses_cache.json` beside the session file,
  and falls back to the cached copy and then the bundled CSV whenever the
  server is unreachable. Already added subjects keep their ECTS; newly
  picked courses use the updated value. The server URL is configurable via
  `GPA_CATALOG_URL`, `catalog_url.txt` beside the session file, or defaults
  to `http://127.0.0.1:8765`; `off` disables sync.
- 17 new tests in `test_catalog_server.py` (256 total): seeding, JSON/ETag/
  health/admin pages, admin-key enforcement, add/update/delete revisions,
  persistence across restarts, reseed, validation errors, client fetch and
  payload validation, URL config, cache round trips, cache/bundled fallback
  and background sync including failures and closing mid-sync.
- `.gitignore` now excludes server databases (`*.sqlite3*`) and
  `catalog_url.txt`.

### Fixed

- Two course-dropdown test expectations still assumed ECC206 was 6 ECTS;
  they now expect 7, matching the bundled catalog.

## [3.10] - 2026-12-30

### Added

- **Export all** button on the result panel, next to Import CSV, saves every
  semester and its subjects as one CSV file: a leading `Semester` column,
  each semester's `Total` / `GPA` rows and an overall `CGPA` row. Empty
  semesters are written as a name-only row so they survive a round trip.
- **Import CSV recognises one semester or all semesters**: a file with a
  `Semester` (or `Term`) column replaces the whole semester list (with a
  confirmation prompt and a single Undo step), while a file without that
  column - including every earlier Export CSV file - still replaces just the
  active semester. Multi-semester imports are rejected as a whole, with the
  row number, on a blank semester name or any bad subject row.
- 3 new tests (239 total): all-semesters CSV round trip, detection and
  row-numbered errors; the Export all / Import all GUI flow with Undo; and
  updated hover-hint coverage for the Export all button.

### Changed

- Roomier default window size: **1240 x 880** instead of 1050 x 800 (still
  clamped to the screen, and a saved size smaller than the old default is
  treated as "no preference" so existing users get the new roomier size
  without losing their window position). The minimum width is now 1050 px so
  the result-panel buttons, including Export all, always fit.
- The result panel now carries four buttons (Copy summary, Export CSV,
  Import CSV, Export all) with slightly tighter spacing so they stay visible
  at the minimum width.

## [3.9.2] - 2026-12-30

### Fixed

- Corrected the bundled course list: **ECC211 - Engineering Materials** is
  **7 ECTS** (was 6).

## [3.9.1] - 2026-12-30

### Fixed

- Corrected the bundled course list: **ECC206 - Statics** is **7 ECTS**
  (was 6).

## [3.9] - 2026-12-30

### Added

- **Typed predicted grades:** the predicted grade box accepts letters as well
  as the dropdown. `aa` is corrected to `AA`, `na` to `NA`, and so on; an
  unknown code stays as typed and is rejected until corrected.
- **NA grade option:** `NA` (not assessed) is offered in the grade dropdown,
  grading scale and CSV import/export. It counts exactly like `FF`
  (coefficient `0.0`, ECTS grade `F`, no quality points).
- `NA_GRADE_BAND`, `GRADE_OPTIONS` and grade-preview text ("Counts like FF")
  for the new grade.

### Changed

- `GRADE_CODES`, `GRADE_HELP`, the grading-scale table (now includes an `NA`
  row) and the grade-mode tooltip/assistant line were updated for typed input
  and `NA`.

### Tests

- 236 tests (was 234), covering `NA` equivalence to `FF`, lowercase
  auto-correction, unknown-grade rejection, the editable grade box, the
  scale-table row, CSV round trips with `NA`, and the updated tooltip.

## [3.8.1] - 2026-12-30

### Fixed

- Corrected the bundled course list: **ECC103 - Engineering Drawing I** is
  **4 ECTS** (was 5). Picking the course now fills in 4 ECTS. Subjects already
  added to a semester keep the ECTS they were added with - double-click the
  subject (or remove and re-add it) to update an old entry.

## [3.8] - 2026-12-30

### Added

- **Import CSV** on the result panel, next to Export CSV, loads a `.csv` file
  into the active semester:
  - exported files import back unchanged (`Total` / `GPA` footer rows are
    skipped), and hand-made sheets only need a header row with `Subject`,
    `Grade` (or `Score`) and `ECTS` - extra columns such as `Coefficient` and
    `Quality Points` are recalculated;
  - friendly headers (`Course`, `Score (%)`, `ECTS value`), comma / semicolon /
    tab separators, and UTF-8, UTF-16 and Turkish Windows (ANSI) encodings are
    accepted;
  - if the semester already has subjects, the app asks before replacing them;
    **Undo** restores the previous list exactly, including an empty semester;
  - a bad row (unknown grade, missing or invalid ECTS, blank subject, ...)
    rejects the whole file with a message naming the row, so nothing is
    half-imported.
- Two new Mr. Papers lines, `imported` and `import_error` (48 clips in
  `assets\voice\RECORDING_SCRIPT.md`), plus a hover hint on the new button.
- `courses_from_csv` and `read_csv_text` helpers.

### Changed

- Undo entries can now carry a full snapshot of the semester, used by import,
  while removals, Clear and edits keep restoring their removed items as before.

### Tests

- 234 tests (was 226), covering CSV round trips, flexible headers and
  separators, Excel encodings, row-numbered errors, replace confirmation, undo
  of an import, and the new assistant reactions.

## [3.7] - 2026-12-30

### Added

- Redesigned, friendlier **Target GPA** tab:
  - quick-pick target chips (`2.00`, `2.50`, `3.00`, `3.50`, `4.00`) and a
    **Clear** button;
  - result tiles with a plain-language status badge (`ON TRACK`, `SECURED`,
    `TARGET MET`, `OUT OF REACH`, `x.xx SHORT`), a big answer (for example
    `3.67 average needed`) and one explanatory sentence;
  - separate tiles for **THIS SEMESTER** and **ALL SEMESTERS · CGPA** (the
    latter appears once another semester with grades exists);
  - a scrollable planner on short windows so both tiles stay reachable;
  - hover hints on the grade/score toggle, both Target GPA boxes and the
    Copy summary / Export CSV buttons.
- `target_plan_status_label`, `target_plan_hero` and
  `describe_target_plan_tile` helpers, plus `target_gpa.png` and
  `target_gpa_dark.png` README screenshots.

### Changed

- Planner fields now read **TARGET GPA (0.00-4.00)** and **ECTS LEFT TO GRADE**,
  with a hint explaining that remaining ECTS means courses not graded yet.
- Invalid planner input outlines the box that needs fixing in red and points
  to it from the tile, instead of resetting everything to a dash.
- Opening a blank Target GPA tab puts the cursor in the target box.

### Tests

- 226 tests (was 223), covering the new planner tiles, quick picks, Clear,
  invalid-field styling, theme colours and short-window scrolling.

## [3.6] - 2026-12-29

### Added

- 17 more Mr. Papers lines, each tied to a real moment in the app:
  `catalog_pick`, `added_from_list`, `code_added`, `ects_edited`, `ects_fixed`,
  `ects_error`, `score_mode`, `grade_mode`, `edit_cancelled`,
  `removed_multiple`, `removed_last`, `clear_cancelled`, `undo_empty`,
  `semester_renamed`, `semester_delete_cancelled`, `copy_empty` and
  `export_empty`.
- `assets\voice\RECORDING_SCRIPT.md` now lists all 46 clips, grouped by when
  they play.
- Repository-ready extras: screenshots, MIT `LICENSE`, `CHANGELOG.md`,
  `.gitignore`, a Windows test workflow and a contributing section.

### Changed

- The app credit, welcome screen and README now read **Developed by Papers**
  (driven by the `APP_AUTHOR` and `APP_CREDIT` constants in
  `gpa_calculator.py`).

### Fixed

- The Courses card action buttons (Undo, Edit selected, Remove selected, Clear
  all) no longer start clipped until the window is resized. The buttons and
  Mr. Papers are now reserved at the bottom of the card first, and the course
  table takes the remaining height and scrolls.

## [3.5] - 2026-12-29

### Added

- The course dropdown stays open and filters **live** while you type.
- `Up` / `Down` move through the open list, `Enter` picks the highlighted
  course, and `Esc` closes the list.
- When nothing matches, the list hides and comes back when Backspace returns a
  match. Reopening the list after a pick selects the old text so typing starts
  a fresh search.

## [3.4] - 2026-12-29

### Added

- Course dropdown with a bundled catalog of 624 courses (`code, name, ects`).
  Picking a course fills in its name and ECTS; courses not on the list can
  still be typed manually, and a bare course code plus `Enter` fills the
  course in too.
- The open list is widened to fit long course names, and subject names can be
  up to 90 characters.
