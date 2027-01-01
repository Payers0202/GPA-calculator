# Changelog

All notable changes to **GPA Calculator** are listed here. The version string is shown in the window title and header credit.

## [0.9 Beta] - 2027-01-01

### Changed

- Apps now load their course catalog from the hosted catalog server by default, with cached and bundled offline fallbacks.
- Removed Docker deployment files and the optional catalog-server section from the README.
- Renamed the release version to **0.9 Beta**.
- Polished interaction timing, audio playback and repeat-action behaviour.
- Automatic feedback is paced across interactions and never repeats a session tip; the opening greeting no longer appears as an automatic mid-session tip.
- The reward animation now requires at least five courses and a GPA above 3.5.
- Expanded the automated test suite to 326 tests.

## [3.16] - 2026-12-31

### Added

- CSV course-list uploads in the catalog admin panel and API, with merge and replace modes, row-numbered validation and atomic imports.
- Docker deployment support for the catalog server with a persistent data volume.

### Changed

- Polished interaction timing, audio playback and repeat-action behaviour.
- Automatic feedback is paced across interactions and never repeats a session tip; the opening greeting no longer appears as an automatic mid-session tip.
- The reward animation now requires at least five courses and a GPA above 3.5.
- Expanded the automated test suite to 326 tests.

## [3.15] - 2026-12-31

### Changed

- Improved startup and returning-session reliability.
- Refined feedback sequencing and audio timing.

## [3.14] - 2026-12-31

### Changed

- Updated first-run defaults and reduced visual clutter.

## [3.13] - 2026-12-30

### Added

- Localization coverage across labels, tooltips, dialogs, validation messages, CSV feedback, summaries and window titles.

### Fixed

- Import error messages containing colons are now parsed and localized correctly.

## [3.12] - 2026-12-30

### Changed

- General UI consistency, accessibility and test coverage improvements.

## [3.11] - 2026-12-30

### Added

- Optional course catalog server (`catalog_server.py`) with SQLite storage, HTTP API, browser admin panel and ETag support.
- Background catalog sync with local cache and fallback to the bundled CSV.
- 17 catalog server and sync tests.

## [3.10] - 2026-12-30

### Added

- **Export all** for saving every semester in one CSV file.
- Multi-semester **Import CSV** with confirmation and single-step Undo.

### Changed

- Increased the default window size to 1240 × 880.

## [3.9.2] - 2026-12-30

### Fixed

- Corrected ECC211 Engineering Materials to 7 ECTS.

## [3.9.1] - 2026-12-30

### Fixed

- Corrected ECC206 Statics to 7 ECTS.

## [3.9] - 2026-12-30

### Added

- Typed predicted grades with automatic uppercase correction.
- `NA` (not assessed) option, counted like `FF`.

## [3.8.1] - 2026-12-30

### Fixed

- Corrected ECC103 Engineering Drawing I to 4 ECTS.

## [3.8] - 2026-12-30

### Added

- **Import CSV** with flexible headers, separators and encodings, row-numbered errors, replace confirmation and Undo.

## [3.7] - 2026-12-30

### Added

- Redesigned **Target GPA** planner with quick targets, status badges, semester and CGPA tiles, input validation and scrollable layout.

## [3.6] - 2026-12-29

### Added

- Repository setup: screenshots, MIT license, changelog, `.gitignore` and GitHub Actions test workflow.

### Fixed

- Course card action buttons no longer clip at smaller window heights.

## [3.5] - 2026-12-29

### Added

- Live course filtering while typing, with `Up`/`Down`/`Enter`/`Esc` keyboard navigation.

## [3.4] - 2026-12-29

### Added

- Course dropdown backed by a bundled catalog of 624 courses; selecting a course fills its name and ECTS.
- Wider dropdown list and support for subject names up to 90 characters.
