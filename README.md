# GPA Calculator

**Developed by Papers**

[![Version](https://img.shields.io/badge/version-0.9_Beta-8E1B3A)](CHANGELOG.md)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Tests: 326](https://img.shields.io/badge/tests-326%20passing-brightgreen)](#tests)

A lightweight desktop app for estimating **semester GPA** and **cumulative GPA** from predicted grades or scores, weighted by each course's **ECTS value**. It runs on the Python standard library, works offline, and loads its course catalog from the catalog server by default.

> **Important:** enter each course's **ECTS value**, not its local credit hours. The app weights every course by ECTS.

## Screenshots

| Light theme | Dark theme |
| --- | --- |
| ![GPA Calculator in the light theme](screenshots/light.png) | ![GPA Calculator in the dark theme](screenshots/dark.png) |
| **Live course search** | **First-run welcome screen** |
| ![Course search filtering live while typing](screenshots/live_course_search.png) | ![Welcome screen on first launch](screenshots/welcome.png) |
| **Target GPA planner (light)** | **Target GPA planner (dark)** |
| ![Target GPA planner in the light theme](screenshots/target_gpa.png) | ![Target GPA planner in the dark theme](screenshots/target_gpa_dark.png) |

## Features

- **Grade or score entry:** use letter grades (`AA` to `FF`, plus `NA`) or scores from 0 to 100. Typed grades are normalised automatically; `NA` counts like `FF`.
- **ECTS weighting:** quality points = grade coefficient × ECTS. Courses with 0 ECTS are kept on the list but do not affect the GPA.
- **Multiple semesters:** save and switch between named semesters; the app calculates the CGPA from all saved results and can plot CGPA progress.
- **Target GPA planner:** calculate the average needed for a target semester GPA or CGPA, with quick targets, validation and clear status feedback.
- **Course catalog:** 624 courses with ECTS values and live filtering while typing. The app loads the latest list from the catalog server by default, with cached and bundled offline fallbacks.
- **Editing and portability:** edit and undo changes, copy a summary, import or export CSV for one semester or all semesters, and keep data in a local session file.
- **Comfortable UI:** light and dark themes, keyboard shortcuts, hover hints, input previews and a responsive 1240 × 880 layout.

## Quick start

### Ready-made Windows app (no Python needed)

Download `GPA_Calculator.exe` from the repository's **Releases** page if a release is published, or build it locally with `build_exe.bat`. It is a single portable file for 64-bit Windows 10/11; no installer is required.

Because the executable is not code-signed, Windows SmartScreen may ask for confirmation the first time. Choose **More info → Run anyway** if you trust the source.

### Run from source

Python **3.10 or newer** is recommended. From the repository folder:

```powershell
python gpa_calculator.py
```

On Windows you can also double-click `run_gpa_calculator.bat`. On Linux, Tkinter may need to be installed separately (`sudo apt install python3-tk`).

## Grading scale

| Score | Grade | Coefficient | ECTS grade |
| :---: | :---: | :---: | :---: |
| 90–100 | AA | 4.0 | A |
| 85–89 | BA | 3.5 | B* |
| 80–84 | BB | 3.0 | B* |
| 75–79 | CB | 2.5 | C* |
| 70–74 | CC | 2.0 | C* |
| 60–69 | DC | 1.5 | D |
| 50–59 | DD | 1.0 | E |
| 49 and below | FF | 0.0 | F |
| No score | NA | 0.0 | F |

A decimal score between two bands uses the lower band.

## Calculation

```text
Quality points = coefficient × ECTS
Semester GPA   = sum(quality points) / sum(ECTS)
CGPA           = sum(quality points in all semesters) / sum(ECTS in all semesters)
```

For example, `BA` in a 4-ECTS course earns `3.5 × 4 = 14.0` quality points. A subject with 0 ECTS adds 0 quality points and 0 ECTS, leaving the GPA unchanged.

Sessions are saved automatically to `%APPDATA%\GpaCalculator\session.json` on Windows (`~/.gpa_calculator/session.json` on Linux and macOS). Deleting that file resets the app, including the welcome screen.

## Build the Windows app

Run `build_exe.bat` from this folder. It installs PyInstaller if needed and writes `dist\GPA_Calculator.exe` with the catalog, icon and runtime assets bundled into one windowed executable.

`dist\` is excluded from git. Attach the built executable to a GitHub **Release** to distribute it. PyInstaller is a build-time tool only; the app itself has no third-party runtime dependencies.

## Tests

```powershell
python -m unittest -v
```

The suite contains **326 tests** (304 application tests and 22 catalog server/sync tests) covering grading, validation, GPA/CGPA calculations, the planner, CSV round trips, course catalog upload and sync, themes, session persistence and UI behaviour.

A GitHub Actions workflow (`.github/workflows/tests.yml`) runs the suite on Windows with Python 3.13 for every push and pull request.

## Project structure

| Path | Purpose |
| --- | --- |
| `gpa_calculator.py` | Calculation logic and Tkinter desktop app |
| `catalog_server.py` | Catalog HTTP server, SQLite store and admin panel |
| `test_gpa_calculator.py` | Application tests |
| `test_catalog_server.py` | Catalog server, cache and sync tests |
| `assets/` | App icon, bundled course catalog and runtime media assets |
| `screenshots/` | Images used in this README |
| `build_exe.bat` | Builds the standalone Windows executable |
| `run_gpa_calculator.bat` | Windows launcher for the source app |
| `run_catalog_server.bat` | Windows launcher for the catalog server |
| `.github/workflows/tests.yml` | GitHub Actions test workflow |
| `CHANGELOG.md` | Version history |
| `LICENSE` | MIT license |
| `.gitignore` | Excludes build output, caches and local runtime data |

## Contributing

Pull requests are welcome. Keep runtime code standard-library only, run the test suite before opening a pull request, and update `CHANGELOG.md` when behaviour changes. The version string lives in `APP_VERSION` in `gpa_calculator.py`.

## Credits and license

**Developed by Papers.** Released under the [MIT License](LICENSE) — Copyright (c) 2026 Papers.
