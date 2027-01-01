# Recording script for Mr. Papers

Mr. Papers ships with generated voice clips in this folder
(`assets\voice\<key>.wav`), voiced by the friendly "Mr. Papers Friendly"
Voice Studio profile. The lines below are the exact script those clips follow.
To record your own version instead, replace a clip and keep the file name in
the left column, for example `ects.wav`.

- **Format:** WAV (PCM), for example 44.1 kHz, 16-bit, mono.
- **Length:** keep each clip short (about 2 to 6 seconds).
- **Delivery:** say the line naturally; it is word for word what the bubble
  shows. For `Tip:` lines you can just say the sentence.
- **File name matters:** the app plays a clip only when the file is named
  exactly as in the left column (`<key>.wav`), so name each recording after
  its key.
- **Missing clips stay silent,** so you can keep only the clips you like.
- After adding clips, run the app from source or rebuild `GPA_Calculator.exe`
  with `build_exe.bat`.

56 clips in total in each voice folder (English and Mandarin share the same file names, including the Asian Mode extra `verdict_strict.wav`).

## Choosing a course and fixing ECTS

| File name | Say this |
| --- | --- |
| `catalog_pick.wav` | Tip: ECTS comes from the course list. If it's wrong for your course, just type the right value - easy fix! |
| `added_from_list.wav` | Added from the course list! Double-click the subject if its ECTS needs changing. I'll keep it our little secret. |
| `code_added.wav` | Found it by code! If the ECTS is wrong, double-click the subject and change it. Teamwork! |
| `ects_edited.wav` | ECTS updated! Your GPA now uses the new value. Nice catch! |
| `ects_fixed.wav` | Fixed! That subject now counts toward your GPA. Look at you, getting things done! |
| `ects_error.wav` | That ECTS value doesn't look right. Type a number like 3, 4.5 or 6, then press Add subject. We'll get it! |
| `zero_ects.wav` | 0 ECTS? No stress! That subject won't change your GPA, so fix the ECTS if it deserves credit. |

## Everyday tips

| File name | Say this |
| --- | --- |
| `greeting.wav` | Yooooo! I'm Mr. Papers, your friendly GPA assistant. Add your first subject and I'll start cheering... I mean helping. |
| `welcome_back.wav` | Yooooo! Welcome back! Mister Papers is here. Let's see how your GPA is doing today. |
| `ects.wav` | Tip: Enter ECTS, not local credit hours. They look alike, but only ECTS decides your GPA. I've got your back! |
| `cgpa.wav` | Your CGPA brings every saved semester together - like a greatest hits album, with way more encores! |
| `edit_hint.wav` | Tip: Double-click a subject to edit it, or press Ctrl+Z to undo. You're doing great - I've got you! |
| `score_mode.wav` | Score mode! Give me a number out of 100 and I'll turn it into a grade for you. Happy to help! |
| `grade_mode.wav` | Grade mode! Pick a letter grade, or switch to score and I'll convert your number out of 100. |
| `undo_empty.wav` | Nothing to undo yet. Remove or edit something first, then try me - I'll be here! |
| `copy_empty.wav` | Add a subject first, then I'll copy your summary. I can't cheer for an empty list... okay, maybe I can. |
| `export_empty.wav` | Add a subject first, then I'll export your grades as a CSV. I believe in you! |

## Target GPA planner

| File name | Say this |
| --- | --- |
| `target_tab.wav` | Type a target GPA and your remaining ECTS. I'll show the average you need - no crystal ball required! |
| `target_reachable.wav` | You're on track for your target GPA! Keep going - I'm cheering for you all the way! |
| `target_secured.wav` | Target secured! Any grades in your remaining ECTS will do. Time to relax a little! |
| `target_achieved.wav` | Target achieved! Your average already meets your goal. Yooooo, look at you go! |
| `target_impossible.wav` | That target is a stretch right now. Lower the target GPA, add remaining ECTS, or invent a time machine! |
| `target_not_enough.wav` | You're a little short of that target. Enter your remaining ECTS and we'll make a plan together! |
| `target_empty.wav` | Add graded ECTS or remaining ECTS and I'll plan your target GPA. I've got a spreadsheet and lots of enthusiasm! |

## Adding, editing and removing subjects

| File name | Say this |
| --- | --- |
| `welcome_done.wav` | Yooooo, ready when you are! I'm Mr. Papers. Add your first subject and let's see what great GPA we're building. |
| `first_subject.wav` | First subject added! Your GPA now updates after every change. Let's go - you've got this! |
| `added.wav` | Added! Watch your GPA and CGPA update live. It's like reality TV, but with better numbers and nicer company! |
| `updated.wav` | Updated! Your GPA has been recalculated. Drumroll, please... |
| `editing.wav` | Edit the fields above, then press Save changes. Press Esc to cancel. Take your time - no pressure! |
| `edit_cancelled.wav` | Edit cancelled - nothing changed. Your GPA lives to see another day, safe and sound! |
| `add_error.wav` | Let's fix that field, then press Add subject again. I'll wait - I'm very patient for a stick figure! |
| `removed.wav` | Subject removed. Press Ctrl+Z to undo if that was a mistake. No worries - I've got your back! |
| `removed_multiple.wav` | Subjects removed. Press Ctrl+Z to undo if that was a mistake. Either way, I'm still on your team! |
| `removed_last.wav` | That was the last subject. Add a new one whenever you're ready - I'll be right here cheering for you! |
| `cleared.wav` | All subjects cleared. Press Ctrl+Z to restore them. Fresh start? I like it! |
| `clear_cancelled.wav` | Phew! Nothing was cleared. Crisis averted, GPA intact - nice one! |
| `undo.wav` | Last change restored. Nice and safe. I'm pretending I wasn't worried for a second there. |

## GPA and CGPA verdicts (friendly roasts and compliments)

| File name | Say this |
| --- | --- |
| `verdict_empty.wav` | No grades yet? Add a subject and give me something to celebrate. I'll be ready! |
| `verdict_elite.wav` | DAAYM! {metric} {value}? I bet you cheated so much to get this! Just kidding... maybe. Legendary! |
| `verdict_good.wav` | Yooooo, {metric} {value}! Solid work - you're climbing fast and making us proud! |
| `verdict_mid.wav` | {metric} {value}? Hey, average is still a start! Let's push it up together - you've got this! |
| `verdict_warn.wav` | {metric} {value}? Hehehe... okay, I have to laugh a little! Shake it off - we can fix this together. |
| `verdict_danger.wav` | {metric} {value}? AHAHAHA! Okay, I'm laughing with you, not at you... mostly. Let's rebuild it together! |

## Semesters, copy, export and import

| File name | Say this |
| --- | --- |
| `new_semester.wav` | New semester, new adventure! Earlier semesters still count toward your CGPA. You've got this! |
| `semester_renamed.wav` | Semester renamed! All its subjects are saved under the new name. Sounds very official! |
| `semester_deleted.wav` | Semester deleted. The remaining semesters still count toward your CGPA. Onward and upward! |
| `semester_delete_cancelled.wav` | Good call! Nothing was deleted. I'd give you a high five, but I'm mostly lines. |
| `copied.wav` | Summary copied! Paste it wherever you keep your notes. Look at you, so organised! |
| `exported.wav` | CSV exported! Open it in Excel or Google Sheets and admire your survival data. Looking good! |
| `imported.wav` | CSV imported! Check each subject's ECTS before you plan ahead. Trust, but verify - you've got this! |
| `import_error.wav` | I couldn't read that CSV. It needs Subject, Grade, Score and ECTS columns. No stress - try again! |

## Hidden-spot lines (only on the secret spot)

| File name | Say this |
| --- | --- |
| `stop.wav` | Hey, easy there! That's not a button. Click me somewhere else, you silly goose! |
| `warning_1.wav` | Warning one of three: please stop poking! Keep it up and I'll have to get firm. |
| `warning_2.wav` | Warning two of three: last chance! One more poke and I'll close the app, okay? |
| `warning_3.wav` | Warning three of three: okay, that's it! Closing the app now. Bye for now - stay awesome! |

## How the verdict clips work

- The five `verdict_*` keys above are the **first** line of each band;
  the table lists that first line with `{metric}` and `{value}` in place.
- At runtime `{metric}` becomes `GPA` or `CGPA` and `{value}` becomes
  the live number with two decimals, for example `GPA 3.75`.
- Each band also rotates through two more friendly lines:

  - **`verdict_elite`**
    - DAAYM! {metric} {value}? I bet you cheated so much to get this! Just kidding... maybe. Legendary!
    - Look at that {metric} {value}! DAAYM, you're making the rest of us look lazy. Keep shining!
    - {metric} {value}? Yooooo, are you secretly grading the professors? Huge respect!
  - **`verdict_good`**
    - Yooooo, {metric} {value}! Solid work - you're climbing fast and making us proud!
    - {metric} {value}! DAAYM, that's a great score. A little more and you'll be legendary!
    - {metric} {value}. Nice job! You're making the curve look bad in the best way. Keep going!
  - **`verdict_mid`**
    - {metric} {value}? Hey, average is still a start! Let's push it up together - you've got this!
    - {metric} {value}. Not bad at all! A few more wins and you'll be flying. I believe in you!
    - {metric} {value}. Welcome to Club Mid - great company, and the next level is super close!
  - **`verdict_warn`**
    - {metric} {value}? Hehehe... okay, I have to laugh a little! Shake it off - we can fix this together.
    - {metric} {value}. AHAHAHA, oh no! But hey, everyone starts somewhere. Let's turn it around!
    - {metric} {value}? Hahaha, that's a rough one! Don't worry, I'm cheering for your comeback!
  - **`verdict_danger`**
    - {metric} {value}? AHAHAHA! Okay, I'm laughing with you, not at you... mostly. Let's rebuild it together!
    - {metric} {value}. Hahaha, wow! Good news: it can only go up from here. Let's hit those books!
    - {metric} {value}? Laughter is the best medicine, right? Come on, let's give that GPA a glow-up!

- The app plays `verdict_<band>.wav` whenever any line of that band is
  shown, so one recording per band covers all three lines.

## How the hidden-spot lines are used

- Each poke on Mr. Papers' hidden spot (his hip area) plays the next line:
  `stop`, then `warning_1`, `warning_2`, `warning_3`.
- After `warning_3` the app closes itself once that clip has finished
  (about 5 seconds with the bundled `warning_3.wav`, or 4 seconds if the
  clip is missing).
- One more poke while the goodbye is showing closes the app at once.

## Asian Mode (Mandarin Chinese)

Asian Mode (`亚洲模式`, button at the bottom-right of Mr. Papers' own window)
switches the whole app - and Mr. Papers, now called **论文先生** - to Mandarin
Chinese. In Asian Mode he wears a big triangular conical straw hat and a long
flowing mustache and goatee. It uses the **same keys** and the **same
`<key>.wav` files** listed above: if you record an English clip for a key, that
clip plays in both languages. Mandarin-only verdicts are kept in the app's
`ASSISTANT_TIPS_ZH` / `ASSISTANT_VERDICT_TEMPLATES_ZH` tables and do not need
extra recordings.

- Every key above has a Mandarin counterpart with the same key name
  (`greeting`, `ects`, `verdict_elite`, `stop`, `warning_1` ... `warning_3`,
  etc.), and the hidden-spot sequence still plays `stop`, `warning_1`,
  `warning_2`, `warning_3` and closes the app after `warning_3`.
- **Strict 4.00 rule:** in Asian Mode the five English verdict bands collapse
  into two. A GPA/CGPA of `4.00` or above uses `verdict_elite.wav` with one of
  three rotating perfect-score compliments; anything below `4.00` uses the
  extra key `verdict_strict.wav` with one of three rotating strict roasts.
  There is no Mandarin `verdict_good`, `verdict_mid`, `verdict_warn`,
  `verdict_danger` or `verdict_empty` verdict path - `verdict_strict` replaces
  them all, and the normal `verdict_empty`-style "no grades yet" line is still
  available as a tip in Mandarin.
- Optional extra recording: `verdict_strict.wav` covers the strict roast in
  Asian Mode (a bundled Mandarin clip is included). If it is missing, those
  lines are shown silently like any other missing clip.
- The English lines in the table above are unchanged and stay the source of
  truth for recordings; Mandarin text is documented by key in the app rather
  than duplicated here.
