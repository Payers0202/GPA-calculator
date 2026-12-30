# GPA Calculator

**Developed by Papers** (credited on the right-hand side of the app header and on the welcome screen).

[![Version](https://img.shields.io/badge/version-3.11-8E1B3A)](CHANGELOG.md)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Tests: 256](https://img.shields.io/badge/tests-256%20passing-brightgreen)](#tests)

A simple desktop app that estimates a semester GPA from **predicted grades or
scores** weighted by each course's **ECTS value**. It is styled in burgundy and
white and includes a **Light / Dark** theme switch. Subjects with **0 ECTS** are
allowed and do not affect the GPA at all.

> **Important:** enter the **ECTS value** of each course, not its local credit
> hours. The weight of a subject is its ECTS value; local weekly credit hours
> are a different scale and will not give the right result. The app shows this
> reminder under the Add subject button, on the welcome screen and on the
> Grading scale tab.

It also **remembers previous semesters**: keep a named list of semesters, switch
between them at any time, and the app combines all of them to show your
**CGPA** automatically. A friendly **welcome screen** explains the app on the
very first launch. Along the way you can **plan a target GPA** in the
**Target GPA** tab - one-click target presets, a big plain-language answer and
a clear status badge - **edit** courses and **undo** removals, preview the
quality points and projected GPA while you type, and **copy a summary**,
**export CSV** (one semester or every semester at once) or **import CSV**.

Small touches make it a pleasure to use: the GPA and CGPA **count up smoothly**
to their new values, a slim **gold 0-4.00 meter** beside the GPA fills to match
your result, the welcome preview counts up once, and compact controls show
**hover hints** (the semester buttons, grade/score toggle, Target GPA boxes and
Copy / Export / Import / Export all buttons) with their keyboard shortcuts. The
window opens at a roomier **1240 x 880** by default so nothing feels cramped,
and still fits smaller laptop screens.

A friendly **stick-man assistant** named **Mr. Papers** lives at the bottom of
the Courses card. He wears a mortarboard to match the app logo, reacts to what
you do with tips and encouragement, and can speak them out loud once you add
your own recorded voice clips (see [Meet Mr. Papers](#meet-mr-papers)).

It uses only the Python standard library (Tkinter), so there is nothing extra
to install to run the source. `build_exe.bat` packages it into a single-file
Windows application, so anyone can use it **without installing Python**.

Subjects can be picked from a built-in **course dropdown** - choose a course
and its name and designated **ECTS value** fill in for you - or typed in by
hand when a course is not on the list. The course list can stay bundled with
the app or come from an optional **course catalog server** (with an admin
panel and offline cache), so ECTS values can be corrected without rebuilding
the app.

## Screenshots

| Light theme | Dark theme |
| --- | --- |
| ![GPA Calculator in the light theme](screenshots/light.png) | ![GPA Calculator in the dark theme](screenshots/dark.png) |

![The course dropdown filtering live while typing](screenshots/live_course_search.png)

| Target GPA planner (light) | Target GPA planner (dark) |
| --- | --- |
| ![The Target GPA planner with a reachable target](screenshots/target_gpa.png) | ![The Target GPA planner in the dark theme](screenshots/target_gpa_dark.png) |

*The course dropdown stays open and narrows the list live as you type. The
first-run welcome screen is in
[`screenshots/welcome.png`](screenshots/welcome.png).*

## Run it

### Option A - ready-made Windows app (no Python needed)

Build the single file **`dist\GPA_Calculator.exe`** with **`build_exe.bat`**
(see [Build the Windows app yourself](#build-the-windows-app-yourself)), or
download it from the repository's **Releases** page if a release is published.
Copy it to any modern 64-bit Windows PC and double-click it. There is nothing
else to install.

- It is a single portable file: no installer, no Python, no extra folders.
- The first launch takes a few seconds while the app unpacks itself into a
  temporary folder; later launches are a little faster.
- Windows SmartScreen may ask for confirmation the first time because the file
  is not code-signed. Choose **More info -> Run anyway** if you trust the
  sender.
- The window icon, colours and fonts are bundled inside the `.exe`.
- `dist\` is build output and is listed in `.gitignore`; the executable is not
  stored in the repository. Attach it to a GitHub **Release** to share a
  ready-to-run copy.

### Option B - run from source

Python 3.10 or newer is recommended. From the repository folder:

```powershell
cd gpa_calculator
python gpa_calculator.py
```

On Windows you can also double-click **`run_gpa_calculator.bat`**.

> Downloading the project as a ZIP? Extract it first, then open a terminal in
> the extracted `gpa_calculator` folder and run the commands above.

> On Linux, Tkinter may need to be installed separately, for example
> `sudo apt install python3-tk`.

## How to use it

### Your first launch

The first time the app starts it shows a short welcome screen: what the app
does, the three steps for getting started, the ECTS reminder, and a preview of
what your semester will look like. Press **Start with my 1st Semester** (or
**Enter**) and the calculator opens with an empty **1st Semester** ready for
your first subject. You only see the welcome screen once - after that the app
opens straight into your saved semesters. Deleting the session file brings it
back.

### Meet Mr. Papers

At the bottom of the **Courses this semester** card, between the course table
and the action buttons, sits **Mr. Papers**, a small **stick-man assistant**: a
burgundy stick figure with dot eyes and a smile, wearing a mortarboard cap with
a tassel. He is drawn live in code (no picture files), so he stays crisp at
every size, and he has four poses:

| Pose | When you see it |
| --- | --- |
| **Wave hello** | Your first launch, a new semester, or when you finish the welcome screen |
| **Give a tip** (with a little gold lightbulb) | Everyday tips such as the ECTS reminder, editing and undo hints |
| **Thumbs up** (with gold sparkles) | Praise: a subject added, undo, copy/export/import, a reachable target |
| **Thinking** (with a question mark) | Something needs attention: a 0-ECTS subject, a missing field, an unreachable target |
| **Folded arms** (with a frown) | Only when someone pokes his hidden spot: the stop line and the three warnings |

His speech bubble sits to the right of the mascot and changes with what you are
doing:

- **Empty calculator:** he waves, introduces himself as Mr. Papers, and reminds
  you to add your first subject.
- **After adding a subject:** a quick reaction (first subject added, updated,
  removed, cleared, undo, and so on), then he settles on the ECTS reminder:
  *Enter the ECTS value of each course, not its local credit hours.*
- **A 0-ECTS subject in the list:** he thinks it over and reminds you that
  0-ECTS subjects do not affect your GPA.
- **A second semester with grades:** he celebrates your running CGPA.
- **Target GPA tab:** he reacts live to the plan. A reachable, secured or
  achieved target gets a thumbs up; an unreachable target or one that needs
  more remaining ECTS gets the thinking pose. With nothing entered yet he
  explains what to type. Target tips only appear while the **Target GPA** tab
  is open.
- **Course list and ECTS:** picking a course from the list reminds you that
  its ECTS can be changed if it is wrong, and adding it, finding a course by
  its code, fixing its ECTS, raising a 0-ECTS subject above 0, or entering an
  invalid ECTS each get their own short line.
- **Errors and actions:** a validation error, switching between grade and
  score, editing, saving, cancelling an edit, removing one subject, several
  subjects or the last one, clearing, cancelling Clear, undo (including when
  there is nothing to undo), copy and export (including with an empty list),
  importing a CSV (or a file that could not be read), creating, renaming and
  deleting semesters (or cancelling a delete) each get their own short line.

**Click Mr. Papers** (the mascot or the bubble) to cycle through four
general tips: the ECTS reminder, the edit/undo hint, the CGPA tip and his
greeting. Hovering shows the hint *"Click Mr. Papers for another tip"*, and
the cursor turns into a hand. The next time you change something in the
calculator, he goes back to the tip that fits the screen.

The assistant follows the theme: in **Light** mode he is burgundy with a white,
burgundy-outlined bubble, as in the approved mockup; in **Dark** mode he turns
soft rose with a wine-tinted bubble. His tip is kept when you switch themes.

**A hidden spot (a little easter egg):** poking Mr. Papers in his hip area,
between the top of his legs, is not appreciated. The first poke makes him fold
his arms and say *Stop!*; every further poke on the same spot steps through
three different warnings. After *Warning three of three* the app closes itself
once the warning has had time to finish (about four seconds when there is no
recording for that line). One more poke while the goodbye is still showing
closes the app at once. Clicks anywhere else on Mr. Papers or his bubble keep
cycling the normal tips, and the count starts over the next time the app opens.

#### Giving the assistant a voice

The assistant is silent until you give him a voice. Every tip has a stable
**key**, and a recorded clip is matched to it by file name:

```text
assets\voice\<key>.wav
```

For example, `assets\voice\ects.wav` is played whenever the ECTS tip appears.
Clips must be **WAV** files (Windows plays them with the built-in `winsound`
module); MP3, M4A and other formats are not read directly. Playback is
optional and fails silently when a clip is missing, when running on a system
other than Windows, or in scripts and tests without a session. Only one clip
plays at a time: a new tip stops the previous clip. A clip plays when its tip
**appears**, not on every repaint or theme switch. The very first greeting clip
waits until the window is visible.

The keys and the words the assistant shows for them are:

| Key | Assistant line |
| --- | --- |
| `greeting` | Hi! I'm Mr. Papers, your GPA assistant. Add your first subject above and I'll keep watch. |
| `ects` | Tip: Enter the ECTS value of each course, not its local credit hours. |
| `zero_ects` | 0 ECTS subjects don't affect your GPA. If this one should count, check its ECTS value. |
| `catalog_pick` | Tip: ECTS comes from the course list. If it's wrong for your course, type the right value in the ECTS box. |
| `score_mode` | Score mode! Type your grade out of 100 and I'll convert it to a letter grade. |
| `grade_mode` | Grade mode! Type or pick a letter grade, or switch to score to enter a number. |
| `cgpa` | Your CGPA combines every saved semester. Click New semester to add another. |
| `edit_hint` | Tip: Double-click a subject to edit it, or press Ctrl+Z to undo a removal. |
| `target_tab` | Type a target GPA and remaining ECTS. I'll tell you the average you need. |
| `target_reachable` | You're on track for your target GPA. Keep it up! |
| `target_secured` | Target secured! Any grades in the remaining ECTS will do. |
| `target_achieved` | Target achieved! Your average already meets your goal. |
| `target_impossible` | That target is out of reach. Try a lower target GPA or more remaining ECTS. |
| `target_not_enough` | You're a little short of that target. Enter your remaining ECTS so I can plan it. |
| `target_empty` | Add graded ECTS or remaining ECTS and I'll plan your target GPA. |
| `welcome_done` | Ready when you are! I'm Mr. Papers. Add your first subject above to get started. |
| `first_subject` | First subject added! Your GPA now updates after every change. |
| `added_from_list` | Added from the course list! Double-click the subject if its ECTS ever needs changing. |
| `added` | Added! Watch your GPA and CGPA update live. |
| `code_added` | Found it by code! If the ECTS is wrong, double-click the subject and change it. |
| `updated` | Updated! Your GPA has been recalculated. |
| `ects_edited` | ECTS updated! Your GPA now uses the new value. You can change it again any time. |
| `ects_fixed` | Fixed! That subject now counts toward your GPA. |
| `editing` | Edit the fields above, then press Save changes. Press Esc to cancel. |
| `edit_cancelled` | Edit cancelled. Nothing was changed. |
| `add_error` | Let's fix that field, then press Add subject again. I'll wait. |
| `ects_error` | That ECTS value doesn't look right. Type a number like 3, 4.5 or 6, then press Add subject. |
| `removed` | Subject removed. Press Ctrl+Z to undo if that was a mistake. |
| `removed_multiple` | Subjects removed. Press Ctrl+Z to undo if that was a mistake. |
| `removed_last` | That was the last subject. Add a new one whenever you're ready. |
| `cleared` | All subjects cleared. Press Ctrl+Z to restore them. |
| `clear_cancelled` | Phew! Nothing was cleared. |
| `undo` | Last change restored. Nice and safe. |
| `undo_empty` | Nothing to undo yet. Remove or edit a subject first. |
| `new_semester` | New semester started! Earlier semesters still count toward your CGPA. |
| `semester_renamed` | Semester renamed! All of its subjects are saved under the new name. |
| `semester_deleted` | Semester deleted. The remaining semesters still count toward your CGPA. |
| `semester_delete_cancelled` | Good call! Nothing was deleted. |
| `copied` | Summary copied! Paste it wherever you keep your notes. |
| `copy_empty` | Add a subject first, then I'll copy your summary for you. |
| `exported` | CSV exported! Open it in Excel or Google Sheets. |
| `export_empty` | Add a subject first, then I'll export your grades as a CSV file. |
| `imported` | CSV imported! Check each subject's ECTS value before you plan ahead. |
| `import_error` | I couldn't read that CSV. It needs Subject, Grade, Score and ECTS columns. |
| `stop` | Stop! That's not a button. Click me somewhere else. |
| `warning_1` | Warning one of three: I said stop! Keep poking me and you'll be sorry. |
| `warning_2` | Warning two of three: Last chance! One more click and I'll close the app. |
| `warning_3` | Warning three of three: That's it! Closing the app now. Goodbye. |

The last four are the hidden-spot lines from above. `warning_3.wav` also decides
how long the app waits before closing (its length plus half a second, at least
2.5 seconds). `assets\voice\RECORDING_SCRIPT.md` is a ready-to-use checklist of
all 48 lines to record.

No voice clips are bundled yet, so the assistant is silent out of the box.
Drop the WAV files into `assets\voice\` and run the app from source, or rebuild
`GPA_Calculator.exe` with `build_exe.bat` (it bundles `assets\voice`
automatically when the folder exists) so the clips travel inside the single
`.exe`.

> The approved design previews are kept in `design\stickman_concept.png`
> (the four poses) and `design\assistant_mockup.png` (how he looks in the app).
> They are reference images only; the app never loads them at runtime.

### Adding subjects

At the top of the **Add a subject** card, use the **By grade / By score**
toggle to choose how you want to enter predictions:

- **By grade** (default): type or pick a predicted grade - `AA`, `BA`, `BB`,
  `CB`, `CC`, `DC`, `DD`, `FF`, or `NA`. Typing is forgiving: letters are
  corrected to uppercase (`aa` becomes `AA`, `na` becomes `NA`), and an
  unknown code stays as typed and is rejected until you fix it. `NA`
  (not assessed) counts exactly like `FF`.
- **By score**: type a predicted score from 0 to 100; the app converts it to
  the matching grade using the table below.

Then, for each subject:

1. Choose the **course** from the **Course (pick or type)** dropdown. Each entry
   reads `CODE - Name (N ECTS)`, and clicking one fills in its subject name and
   designated **ECTS value** for you. You can also type in the box:
   - Typing part of a code or name filters the list **live**. You can type
     first and then open the list, or open the list first and keep typing: the
     list stays open and narrows with every character (for example
     `machine learning`, `MTH 201` or `calculus`). If nothing matches, the
     list hides until Backspace brings a match back. Clearing the box shows
     every course again.
   - **Click** a course to pick it, or move through the open list with
     **Up / Down** and press **Enter**. **Esc** closes the list.
   - Typing a course code on its own (for example `MTH201`) and pressing
     **Enter** while the list is closed fills in that course's name and ECTS,
     just like picking it.
   - A course that is **not on the list is fine**: type any subject name by
     hand and enter its ECTS value yourself, exactly as before. Leaving the
     name blank still becomes `Subject 1`, `Subject 2`, ...
2. Type or choose the **predicted grade**, or enter the **predicted score**.
   The predicted grade, coefficient, ECTS grade and score range preview below the
   fields, and the matching row in the grading scale is highlighted. Once you
   enter the ECTS value, the preview also shows the **quality points** that
   subject will add and the **projected GPA** after adding it.
3. Check the **ECTS value** for that subject - the ECTS printed for the course
   in the official course catalogue or transcript, **not** its local weekly
   credit hours. A course picked from the list fills in its designated ECTS
   automatically; you can still change it if your programme lists a different
   value. Use `0` only for a subject with no ECTS weight, or one that should
   not count: it is listed, but adds nothing to the totals and does not change
   your GPA. At least one subject must have ECTS above 0 before a GPA is shown.
4. Click **Add subject** or press **Enter**.
5. Repeat for every subject. The predicted GPA, total ECTS and total quality
   points update automatically.

The course list lives in `assets\course_catalog.csv` (624 courses, columns
`code,name,ects`) and is bundled inside the `.exe`. It is optional: if the file
is missing or unreadable the dropdown is simply empty and manual entry works
as usual. ECTS values are the ones designated in the course list; always follow
your own transcript if it differs. The list can also come from an optional
[course catalog server](#course-catalog-server) so courses and ECTS values can
be updated without shipping a new `.exe`.

Scores entered in **By score** mode are kept with the subject, so the course
table shows both the score and the grade it maps to (for example `BA · 88`).

### Course catalog server

The optional `catalog_server.py` (same folder as the app, standard library
only) stores the courses and their ECTS values in a small SQLite database and
serves them over HTTP. The app downloads the list when it launches, saves a
local cache, and keeps working offline if the server cannot be reached.

**Run it locally**

```powershell
python catalog_server.py
```

- On Windows you can also double-click **`run_catalog_server.bat`** instead.
- Opens `http://127.0.0.1:8765` and creates `catalog.sqlite3` seeded from
  `assets\course_catalog.csv` the first time it runs. Later starts keep your
  edits; deleting the database file starts again from the CSV seed, or run
  `python catalog_server.py --reseed` to reload the seed into an existing
  database.
- The admin panel is at `http://127.0.0.1:8765/admin` and the JSON API at
  `/api/courses`. Only the admin key can change courses, so only the holder
  of the key can edit them.
- Set the admin key yourself with `--admin-key` or the `GPA_ADMIN_KEY`
  environment variable. If you do not, a random key is generated and printed
  in the terminal for that run (it changes on every restart).
- Options: `--host` (default `127.0.0.1`), `--port` (default `8765`, or
  `$PORT`), `--db` (default `catalog.sqlite3`, or `GPA_CATALOG_DB`), `--seed`
  (default `assets\course_catalog.csv`, or `GPA_CATALOG_SEED`), `--reseed`,
  `--quiet`. Only standard Python 3.10+ is needed; no packages to install.

**Editing courses**

Open `/admin` in a browser, paste the admin key and click **Use key** (it is
kept only for that browser tab). You can search the list, change a course's
name or ECTS and click **Save**, **Delete** a course, or add a new one with
the **Add a course** form. Saved changes update the server's revision number
and are included the next time the app refreshes its catalog (normally the
next launch). Validation matches the app: ECTS `0`-`30` with at most 2
decimals, code up to 24 characters, name up to 80 characters, and the
`CODE - Name` label must fit in 90 characters.

**Connect the app to a server**

The app uses this URL, in order of priority:

1. `GPA_CATALOG_URL` environment variable, for example
   `setx GPA_CATALOG_URL "https://gpa-catalog.example.com"` (open a new
   terminal/app afterward), or
2. a plain text file `catalog_url.txt` beside the session file
   (`%APPDATA%\GpaCalculator\catalog_url.txt` on Windows) containing just the
   URL, or
3. the default `http://127.0.0.1:8765` (the local server above).

Set the value to `off` (or `none`/`disabled`) to turn server sync off. Only
`http://` and `https://` URLs are accepted; anything else disables sync.
`setx` and `catalog_url.txt` both work for the packaged `.exe` too.

**Offline cache and fallback**

At startup the app loads, in order:

1. the last downloaded catalog, cached as `courses_cache.json` next to the
   session file (`%APPDATA%\GpaCalculator\courses_cache.json` on Windows),
2. otherwise the bundled `assets\course_catalog.csv`.

Then, in the background (so the window never freezes), it asks the server for
the latest list. If the download succeeds, the dropdown and cache update
immediately; if it fails - no internet, wrong URL, server down - nothing
changes and the cached or bundled list stays in use. Already added subjects
keep the ECTS they were added with; a course re-picked from the dropdown uses
the latest ECTS from the list.

**API summary**

| Method | Path | Auth | What it does |
| --- | --- | --- | --- |
| `GET` | `/api/courses` | none | All courses as JSON (`code`, `name`, `ects`, `revision`, `updated_at`, ETag/304 supported) |
| `GET` | `/api/health` | none | Status, course count and revision |
| `PUT` | `/api/courses/<code>` | `X-Admin-Key` header | Add or update one course; body `{"name": "...", "ects": 7}` (201 new, 200 updated) |
| `DELETE` | `/api/courses/<code>` | `X-Admin-Key` header | Delete one course |
| `GET` | `/admin` | none to open; key to edit | Browser admin panel |

Errors are JSON `{"error": "..."}` with a matching HTTP status (`400`
validation, `401`/`403` admin key, `404` missing course, `413` body too
large). Example:

```powershell
$headers = @{ "X-Admin-Key" = "your-admin-key" }
Invoke-RestMethod -Method Put -Uri "http://127.0.0.1:8765/api/courses/ECC206" `
  -Headers $headers -ContentType "application/json" `
  -Body '{"name": "Statics", "ects": 7}'
```

**Deploying the server**

`catalog_server.py` is a normal Python program, so it runs on any VPS or
Python-friendly host (Render, Fly.io, Railway, PythonAnywhere, etc.). Copy
`catalog_server.py` and `assets\course_catalog.csv` (or point `--seed` at your
own CSV), then:

- start it with `python catalog_server.py --host 0.0.0.0` - many hosts pass
  the port in the `PORT` environment variable, which the server already uses;
- set `GPA_ADMIN_KEY` to a long secret in the host's environment settings
  (never share it or put it in the URL);
- store SQLite on a persistent disk and set `GPA_CATALOG_DB` to a path there
  (for example `/data/catalog.sqlite3`), because free instances without a
  disk may wipe local files on restart;
- run a single instance (SQLite on one disk) and back up the `.sqlite3` file
  if edits matter;
- serve it over HTTPS (most hosts provide this automatically), then put that
  URL in `catalog_url.txt` or `GPA_CATALOG_URL` for your users.

On a home or campus Wi-Fi you can instead run
`python catalog_server.py --host 0.0.0.0` on one PC and set the app URL to
`http://<that-pc's-IP>:8765`; allow port 8765 through Windows Firewall while
the server is running. Use HTTPS or keep it on a trusted network, since the
admin key travels in the request header.

### Several semesters

The toolbar under the header keeps every semester you have entered:

- **New semester** stores the current semester and opens the next empty one
  (`2nd Semester`, `3rd Semester`, ...). Add at least one subject to the
  current semester first.
- **‹ / ›** or the dropdown switch between semesters instantly. Each semester
  keeps its own subjects, semester GPA, ECTS and quality points.
- **Rename** gives a semester a friendlier name such as `Fall 2026` or
  `Spring 2027` (up to 40 characters; names must be unique).
- **Delete** removes the semester you are looking at after asking for
  confirmation, and can be used as long as at least one semester remains.
- The summary on the right of the toolbar shows the number of semesters, the
  total ECTS across all of them and the running CGPA.

Every semester is counted in the CGPA, so starting a new semester never loses
the grades you entered before. **Edit**, **Undo** and the form apply to the
semester you are currently viewing; switching semesters clears the undo history
so an undo can never change the wrong semester. **Copy summary** and **Export
CSV** work on the active semester (the copy also includes your CGPA when one is
available), **Export all** saves every semester in one file, and **Import
CSV** recognises whether a file holds one semester or all of them.

### Keyboard shortcuts and hover hints

| Shortcut | What it does |
| --- | --- |
| **Enter** | Start from the welcome screen, add the subject, or save an edit |
| **Esc** | Cancel an edit in progress |
| **Ctrl+Z** | Undo the last removal, clearing or edit |
| **Delete** | Remove the selected course from the table |
| **Alt+Left / Alt+Right** | Switch to the previous / next semester |
| **Ctrl+N** | Keep this semester and start a new one |

The **‹** and **›** semester buttons, the semester dropdown, the New / Rename /
Delete buttons, the grade/score toggle, the Target GPA boxes and the Copy /
Export / Import buttons show a short hover hint after a moment, so the small
controls explain themselves. The shortcuts are ignored while the welcome screen
is showing, and the semester shortcuts pause while you are editing a subject.

### Motion, gently

The app uses small, quick animations that never get in your way:

- **GPA count-up:** when a subject is added, edited or removed, the big semester
  GPA eases up (or down) to its new value instead of jumping.
- **Gold GPA meter:** a slim bar under the GPA fills to `GPA / 4.00`, so you can
  see at a glance how close to the top of the scale you are. It is repainted in
  both Light and Dark themes.
- **CGPA count-up:** the cumulative GPA number eases to its new value too.
- **Welcome preview:** the sample `3.85` on the welcome card counts up once.

Animations only run while the window is visible. If the window is hidden or
minimised they jump straight to their final values, which also keeps automated
tests and scripts fast and deterministic.

### Edit, undo, copy, export and import

- **Edit a course:** select a row and click **Edit selected**, or double-click
  the row. The form fills with that subject (`Save changes` replaces `Add
  subject`). Press **Enter** to save or **Esc** / **Cancel edit** to cancel.
- **Undo:** **Remove selected**, **Clear all**, edits and CSV imports can be
  reversed with **Undo** (or **Ctrl+Z**). Undo also puts a removed course back
  in its original position.
- **Copy summary:** copies a plain-text course list with totals and the
  predicted GPA to the clipboard.
- **Export CSV:** saves the course table (including the original scores, when
  entered) plus totals and GPA as a `.csv` file that opens in Excel.
- **Export all:** saves every semester and its subjects as one `.csv` file
  with an extra **Semester** column first, plus each semester's `Total` /
  `GPA` rows and an overall `CGPA` row. Empty semesters are kept as a row with
  only their name, so a round trip restores the whole list, including which
  semester was active.
- **Import CSV:** loads a `.csv` file and works out automatically whether it
  is for **one semester** or **all semesters**:
  - A file **without** a `Semester` column - such as an **Export CSV** file or
    your own sheet with a header row naming `Subject`, `Grade` (or `Score`)
    and `ECTS` - replaces the subjects of the active semester only, exactly as
    before.
  - A file **with** a `Semester` column - such as an **Export all** file, or
    your own sheet naming `Semester` (or `Term`) - replaces **every**
    semester with the ones in the file, in the order they appear. Empty
    semester rows are kept.
  - Exported blank lines and `Total` / `GPA` / `CGPA` footer rows are skipped.
    Extra columns such as `Coefficient`, `ECTS Grade` and `Quality Points` are
    ignored and recalculated from the grade and ECTS, so you can fix a grade
    in Excel and import it back. Headings are not case-sensitive (`Score (%)`
    and `Course` work too); comma, semicolon and tab separated files are
    accepted, as are UTF-8, UTF-16 and Turkish Windows (ANSI) text files. A
    subject with a grade and a score keeps both; with only a score the grade
    is worked out from the grading table.
  - If there are already subjects (or extra semesters) to replace, the app
    asks before replacing them, and **Undo** (or `Ctrl+Z`) brings the previous
    list back - even when the import started from an empty semester or
    replaced the whole semester list. A semester import is one undo step.
  - A file with a bad row (unknown grade, missing ECTS, negative or
    non-numeric ECTS, blank subject, blank semester name, ...) is rejected as
    a whole with a message naming the row, so your data is never left
    half-imported.
- **Delete key:** removes the selected row.

### Cumulative GPA

The result panel shows **CUMULATIVE GPA**, computed automatically from every
semester you have saved:

```text
CGPA = sum(quality points of every saved semester)
       / sum(ECTS of every saved semester)
```

- With **one semester** there is nothing to combine yet, so the value shows
  `—` with the hint `Start a new semester to see your CGPA.`
- From the **second semester** on, the CGPA combines all saved semesters
  automatically. The note under the value reads, for example,
  `All 3 semesters · 90 ECTS`.
- The CGPA is calculated by adding quality points and ECTS, never by averaging
  rounded semester GPAs, so it matches the cumulative figure on an official
  record.
- There are no manual "previous GPA" fields: enter earlier semesters into the
  app if you want them counted, and the CGPA stays exact.

For example, a `3.83` semester with 30 ECTS (115 quality points) plus a `3.95`
semester with 30 ECTS (118.5 quality points) gives `233.5 / 60 = 3.89`.
Subjects with 0 ECTS never affect the CGPA. The note explains any case where
no CGPA can be shown (for example, only 0-ECTS subjects so far).

### Target GPA planner

The bottom-right card has two tabs: **Grading scale** (default) and **Target
GPA**. The Target GPA tab answers questions such as *"I want to finish with a
3.50 CGPA - what average do I need in the ECTS I still have to take?"*

**The two boxes**

- **TARGET GPA (0.00-4.00)** - the GPA you are aiming for.
- **ECTS LEFT TO GRADE** - the ECTS of the courses you have not graded yet.
  The hint under the tiles repeats this in plain words: *Remaining ECTS = the
  courses you haven't graded yet.*
- **TRY** - one click on `2.00`, `2.50`, `3.00`, `3.50` or `4.00` fills the
  target box; the chip matching the value in the box lights up. **Clear**
  empties both boxes and goes back to the starting hint.
- Opening a blank Target GPA tab puts the cursor straight in the Target GPA
  box. Both boxes show a short hover hint explaining what to type.

**The result tiles**

Each plan appears as a soft-tinted tile with a caption, a status badge, a big
answer, one plain sentence and the detail underneath:

- **THIS SEMESTER** - what you need for the **active semester** on its own.
- **ALL SEMESTERS · CGPA** - what you need for the **cumulative** GPA across
  every saved semester. This tile appears once another semester with grades
  exists.

| Status badge | Big answer | Meaning | Sentence under it |
| --- | --- | --- | --- |
| `ON TRACK` | `3.67` *average needed* | Reachable in the ECTS left | `in your remaining 30 ECTS to reach your 3.50 target.` |
| `SECURED` | `Any grades` *you've already secured it* | Even the lowest grades keep the target | `even the lowest grades in your remaining 4 ECTS keep you at 3.00 or above.` |
| `TARGET MET` | `Reached` *your average is 3.60* | No ECTS left and already there | `You have no ECTS left to grade.` |
| `OUT OF REACH` | `Not reachable` *best possible is 3.00* | Even straight A's cannot reach it | `even straight A's in your remaining 30 ECTS.` |
| `0.30 SHORT` | `0.30 short` *your average is 3.20* | No ECTS left and below target | `Enter the ECTS you still have to grade to close the gap.` |

The big answer and badge are accent-coloured for `ON TRACK`, `SECURED` and
`TARGET MET`, red for `OUT OF REACH`, and muted when more ECTS are needed.
Before anything is typed, the tile simply says *Type a target GPA and the ECTS
you still have to grade.*

The maths is:

```text
required average = (target x (graded ECTS + remaining ECTS) - quality points so far)
                   / remaining ECTS
```

Example: 30 ECTS graded at 100 quality points (3.33) and a target of 3.50 with
30 ECTS remaining needs `(3.50 x 60 - 100) / 30 = 3.67` in the remaining
courses.

**When a box needs fixing:** an invalid value (target outside 0-4.00, a target
missing while ECTS left is filled in, or non-numeric / negative ECTS) outlines
the box that needs fixing in red and shows the reason just below the tiles, for
example `Target GPA must be between 0 and 4.` or `Remaining ECTS cannot be
negative.` If both boxes are wrong, both are outlined and the tile reads *Fix
the highlighted box above to see your plan.*

**Short windows:** if the window is too short to show both tiles at once, the
planner scrolls with the mouse wheel or its slim scrollbar instead of clipping
the controls.

The full CGPA sentence reads, for example, *Need a 3.21 average in your
remaining 12 ECTS to reach 3.50.* The target and ECTS-left values are
remembered with your session; leaving both blank (or pressing **Clear**) keeps
the planner neutral.

### Saving your session

The app saves everything when you close it and restores it next time you open
it: every semester and its subjects, which semester was active, your welcome
screen status, the theme choice, window size/position, and the Target GPA
planner fields. On Windows the file is
`%APPDATA%\GpaCalculator\session.json` (on Linux and macOS it is
`~/.gpa_calculator/session.json`). Delete that file to start completely fresh
(the welcome screen will appear again).

Sessions created by older versions of the app are upgraded automatically: the
old single course list becomes your `1st Semester`, and you go straight to the
calculator without seeing the welcome screen again. Old `previous_gpa` and
`previous_credits` entries in a saved session are simply ignored, because the
CGPA is now always calculated from saved semesters.

You can switch modes between subjects; courses added in either mode count
together in the same semester GPA. Switching modes clears the prediction
field so a value hidden in the other mode cannot be added by mistake. Already
added courses are kept.

To change the list, select a row and click **Remove selected** (or press
**Delete**), or use **Clear all** to start over.

## Theme: Light and Dark

Use the **Theme: Light / Dark** switch in the top-right of the header to change
the appearance at any time. The whole window is repainted instantly, and your
courses, typed values, selected row and preview are kept. On first launch the
app starts in the **Light** theme; after that it remembers the theme you last
used.

| | Light (default) | Dark |
| --- | --- | --- |
| Page background | warm white `#F6F0F2` | near-black plum `#141013` |
| Cards | white `#FFFFFF` | plum charcoal `#1F1820` |
| Header bar | burgundy `#8E1B3A` | deep burgundy `#6E1430` |
| Result panel | deep wine `#5E1025` | dark wine `#32101E` |
| Primary buttons / selected controls | burgundy `#8E1B3A` | lifted burgundy `#BE3455` |
| Preview text | burgundy | soft rose |
| Highlighted scale row | rose `#F5DEE5` | muted wine `#47202D` |

Text colours meet the WCAG AA contrast ratio (at least 4.5:1) against their
backgrounds in both themes; the automated tests check the main text pairs,
including the red ECTS notice. The mortarboard emblem in the header and the
window icon are drawn in the app's burgundy palette.

## Grading scale

| Score | Grade | Coefficient | ECTS Grade |
| :---: | :---: | :---: | :---: |
| 90-100 | AA | 4.0 | A |
| 85-89 | BA | 3.5 | B* |
| 80-84 | BB | 3.0 | B* |
| 75-79 | CB | 2.5 | C* |
| 70-74 | CC | 2.0 | C* |
| 60-69 | DC | 1.5 | D |
| 50-59 | DD | 1.0 | E |
| 49 and below | FF | 0.0 | F |
| No score | NA | 0.0 | F |

A decimal score that falls between two bands uses the lower band (89.5 is BA,
84.5 is BB, and so on). `NA` (not assessed) has no score range and is treated
exactly like `FF`: coefficient `0.0` and ECTS grade `F`.

## How the GPA is calculated

Each subject earns quality points equal to its grade coefficient multiplied by
its **ECTS value**:

```text
Quality points = coefficient x ECTS
Semester GPA   = sum(quality points) / sum(ECTS)
```

Example:

| Subject | Predicted grade | Coefficient | ECTS | Quality points |
| --- | :---: | :---: | :---: | :---: |
| Calculus | BA (or score 88) | 3.5 | 4 | 14.0 |
| Physics | BB (or score 81) | 3.0 | 3 | 9.0 |
| Writing | CC (or score 73) | 2.0 | 2 | 4.0 |
| **Total** | | | **9** | **27.0** |

**GPA = 27.0 / 9 = 3.00**

Because ECTS is used as the weight, a 5-ECTS course affects the GPA more than a
2-ECTS course.

### Why ECTS and not local credit hours

Many universities list two numbers for a course: a local weekly credit hour
value and an **ECTS value**. The GPA on the official record weights each course
by its ECTS value, so the app asks for **ECTS**. Entering local credit hours
instead can give a very different result.

The automated tests include a reference transcript check with two 30-ECTS
semesters (115 and 118.5 quality points):

| Semester | ECTS | Quality points | GPA |
| --- | :---: | :---: | :---: |
| First | 30 | 115.0 | 3.83 |
| Second | 30 | 118.5 | 3.95 |
| **Cumulative** | **60** | **233.5** | **3.89** |

Feeding that fixture's smaller local credit hours into the same formula gives
3.76, 3.97 and 3.86 instead — none of them right. That is exactly why the app
reminds you: **enter the ECTS value of each course, not its local credit
hours.**

### 0-ECTS subjects

A subject with **0 ECTS** is allowed in the app. It is shown in the course list
with its grade, but its quality points are `0 x coefficient = 0` and it adds
`0` to the ECTS total, so it **does not change the GPA or the totals at all**:

```text
Calculus  BA  4 ECTS  -> 14.0 quality points
Seminar   AA  0 ECTS  ->  0.00 quality points (not counted)
GPA = 14.0 / 4 = 3.50   (the same 3.50 as without the seminar)
```

Be careful with courses that have a local credit hour value of `0` but a real
ECTS value on the record: they **do count** in the GPA. Enter their ECTS
value, not `0`. Use `0` only for a subject that really has no ECTS weight.

If the list currently contains only 0-ECTS subjects, the GPA shows `—` (with 0
total ECTS and 0.00 quality points) until a credit-bearing subject is added.
Negative ECTS values are rejected.

### Input rules

- **Grade mode:** the grade must be one of `AA`, `BA`, `BB`, `CB`, `CC`, `DC`,
  `DD`, `FF`, or `NA`. Type it in the predicted grade box (lowercase is
  corrected automatically: `aa` becomes `AA`) or pick it from the dropdown.
  Unknown codes are not accepted.
- **Score mode:** scores can be whole numbers or decimals from 0 to 100. A
  decimal score that falls between two table rows (for example 89.5) is placed
  in the lower band (BA for 89.5); anything below 50 is FF.
- **ECTS value:** must be the course's ECTS value. It can be 0 or more, may be
  a decimal (for example 1.5), and is capped at 30 per subject to catch typos.
  Negative values are rejected.
- **Comma decimals are accepted** (`3,5` is read as `3.5`) in scores, ECTS
  values and the Target GPA planner fields. Only plain decimals are allowed -
  scientific notation such as `1e2`, `nan` and `inf` are rejected.
- **Subject names** can be up to 90 characters (long enough for a full
  `CODE - Course name` label from the course list).
- **Target GPA** must be between `0` and `4.00`; **ECTS left to grade**
  (remaining ECTS) can be `0` to `1000`.

## Tests

The calculation, palette and GUI tests use the built-in `unittest` module:

```powershell
cd gpa_calculator
python -m unittest -v
```

A GitHub Actions workflow (`.github/workflows/tests.yml`) runs the same suite
on Windows for every push and pull request.

The suite has 256 tests (239 in `test_gpa_calculator.py` and 17 catalog
server/sync tests in `test_catalog_server.py`) and covers the grading table
(including `NA` counting
like `FF` and typed grade auto-correction), strict input validation
(including comma decimals), the optional course catalog and Course dropdown
(course list loading, ECTS values, live filtering while typing, keyboard
selection, picking a course, entering a course code, manual entry of courses
not on the list), GPA maths (including 0-ECTS subjects that leave the GPA
unchanged), both input modes, the GUI
workflow, editing and undo, the live quality-points/projected-GPA preview,
copy/CSV export and CSV import (one-semester and all-semesters round trips,
automatic detection of the two formats, flexible headers, encodings,
row-numbered errors, replace confirmation and undo), automatic cumulative GPA,
creating and switching semesters,
renaming and deleting semesters, the first-run welcome screen, multi-semester
session save/restore and legacy session upgrade, the Target GPA planner (helper
maths, status badges and tile wording, live UI, quick-pick chips, Clear,
red-outlined invalid boxes, theme colours and the short-window scrollbar), the
ECTS disclaimer and rebrand checks, the GPA meter
and count-up animations, keyboard shortcuts, hover hints, the stick-man
assistant (initial greeting, contextual and reaction tips, target-planner
tips, click-to-cycle, the hidden-spot stop/warning sequence and self-close,
theme repainting, bubble wrapping and the optional voice-clip hook), the
Light / Dark theme switch (colour repainting, readability contrast checks and
confirmation that switching keeps your data), and regression checks modelled
on a real transcript (fall 3.83, spring 3.95, C.G.P.A 3.89).

## Build the Windows app yourself

`dist\GPA_Calculator.exe` is built with [PyInstaller](https://pyinstaller.org)
in one-file, windowed mode, with `assets\app.ico` as the window icon and
bundled `assets\app.ico` for the taskbar/window icon at runtime. The header
emblem itself is drawn in code, so no image file is needed for it. The course
dropdown list (`assets\course_catalog.csv`) is bundled in the same file.

The easiest way to build it is to run **`build_exe.bat`** from this folder.
It installs PyInstaller if needed and writes the new executable to `dist\`.
`dist\` is listed in `.gitignore`, so the binary stays out of git; attach it to
a GitHub **Release** if you want to publish a ready-to-run copy.

To run the same build by hand:

```powershell
cd gpa_calculator
python -m pip install pyinstaller
python -m PyInstaller --noconfirm --clean --onefile --windowed `
  --name "GPA_Calculator" `
  --icon "$PWD\assets\app.ico" `
  --add-data "$PWD\assets\app.ico;assets" `
  --add-data "$PWD\assets\course_catalog.csv;assets" `
  --distpath "$PWD\dist" `
  --workpath "$env:TEMP\gpa_build" `
  --specpath "$env:TEMP\gpa_build" `
  "$PWD\gpa_calculator.py"
```

Notes:

- Build on Windows for Windows; the `.exe` is 64-bit and works on Windows 10
  and 11 without Python installed.
- `assets\app.ico` is a multi-size icon (16 to 256 px) with the burgundy
  mortarboard emblem on a white disc. If you replace it, also update `--icon` /
  `--add-data` (or just keep the same file name).
- `build_exe.bat` bundles `assets\course_catalog.csv` (the Course dropdown
  list) and the app icon automatically. For a manual build keep the
  `--add-data "$PWD\assets\course_catalog.csv;assets"` option shown above; if
  the file is left out the app still runs and the dropdown is simply empty.
- Recorded assistant voice clips go in `assets\voice\` as `<key>.wav` files
  (see [Giving the assistant a voice](#giving-the-assistant-a-voice)).
  `build_exe.bat` adds `--add-data "assets\voice;assets\voice"` automatically
  when that folder contains at least one `.wav` file; for a manual build add
  that option yourself, for example
  `--add-data "$PWD\assets\voice;assets\voice"`. The app still runs fine
  without the folder.
- PyInstaller is only a build-time tool. The app source still depends on
  nothing outside the Python standard library.

## Repository layout

| Path | Purpose |
| --- | --- |
| `gpa_calculator.py` | Grading rules, GPA maths, Target GPA planner, themes and Tkinter GUI |
| `catalog_server.py` | Optional course catalog server (HTTP API + SQLite + admin page) |
| `test_gpa_calculator.py` | Unit, palette and GUI tests (239 tests) |
| `test_catalog_server.py` | Catalog server, download, cache and sync tests (17 tests) |
| `assets\app.ico` | App / window icon (multi-size, burgundy mortarboard) |
| `assets\course_catalog.csv` | Course dropdown list: `code,name,ects` for 624 courses (ECTS values used when a course is picked) |
| `assets\voice\` | Folder for recorded assistant clips, `<key>.wav` (none bundled yet); `RECORDING_SCRIPT.md` lists every line |
| `design\stickman_concept.png` | Four-pose character sheet of Mr. Papers (reference only) |
| `design\assistant_mockup.png` | In-app placement mockup of Mr. Papers (reference only) |
| `screenshots\` | Screenshots used in this README (light, dark, welcome, live course search, Target GPA light/dark) |
| `build_exe.bat` | Builds `dist\GPA_Calculator.exe` with PyInstaller |
| `run_gpa_calculator.bat` | Windows double-click launcher for the source version |
| `run_catalog_server.bat` | Windows double-click launcher for the catalog server |
| `.github\workflows\tests.yml` | GitHub Actions workflow that runs the test suite on Windows |
| `CHANGELOG.md` | Version history |
| `LICENSE` | MIT License (Copyright (c) 2026 Papers) |
| `.gitignore` | Keeps build output, caches and local session files out of git |
| `README.md` | This guide |

`dist\GPA_Calculator.exe` is generated by `build_exe.bat` and is not tracked in
git (see [Build the Windows app yourself](#build-the-windows-app-yourself)).

## Contributing

Pull requests are welcome. A few ground rules keep the project easy to
maintain:

- Keep the app and catalog server **standard-library only** at runtime
  (Tkinter and friends); PyInstaller and Pillow are build/screenshot tools,
  not runtime dependencies.
- Run `python -m unittest -v` before opening a pull request - all 256 tests
  should pass (or be skipped only when Tkinter has no display).
- If you add or change a Mr. Papers line, update
  `assets\voice\RECORDING_SCRIPT.md` and the key table in this README together.
- The version lives in `APP_VERSION` in `gpa_calculator.py`; the title test
  expects the same number in the window title.

## Credits

**Developed by Papers.**

## License

Released under the [MIT License](LICENSE) - Copyright (c) 2026 Papers. You are
free to use, modify and share the app; see [`LICENSE`](LICENSE) for the full
text.
