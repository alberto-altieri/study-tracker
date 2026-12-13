<div align="center">

<img src="docs/logo.svg" width="96" alt="Study Log logo: a stopwatch">

# study-tracker

**A study chronometer and exam planner that runs on your own computer.**<br>
just a single python file that runs fully locally
There are two different looks avaliable, the **Minimal** tracker, the **Vista** chronometer or even the two **Console** versions

![Python 3.8+](https://img.shields.io/badge/python-3.8%2B-2a583c)
![C](https://img.shields.io/badge/C-00599C?logo=c&logoColor=white)
|[Go](https://img.shields.io/badge/Go-00ADD8?logo=Go&logoColor=white&style=for-the-badge)
![Dependencies: none](https://img.shields.io/badge/dependencies-none-0f243a)
![License: MIT](https://img.shields.io/badge/license-MIT-b32228)

[Quick start](#quick-start) | [Features](#features) | [Three looks](#three-looks) | [One program](#all-three-looks-in-one-program) | [How the Planner thinks](#how-the-planner-thinks) | [Your data](#your-data) | [Help](#help)

<br>

<img src="docs/screenshots/chronometer.png" width="900" alt="The Chronometer tab: a large digital timer beside a small stopwatch dial">

</div>

## Why

You sit down to study, and the tracker website will not load. Study Log keeps the whole thing on your machine: a small script serves the page to your browser and saves your hours in a file next to it. It works offline.

It does two jobs: **it times your study sessions** and **it tells you where your hours should go** before each exam. There are no Pomodoro rounds, streak notifications or study "methods".

## Quick start

You need [Python](https://www.python.org/downloads/) 3.8 or newer.

1. Download this project (**Code > Download ZIP** on GitHub) or clone it.
2. In the project folder, run:

   | System | Command |
   | --- | --- |
   | Windows | `py study_tracker.py` |
   | macOS / Linux | `python3 study_tracker.py` |

3. Your browser opens at `http://127.0.0.1:8765`.

Keep the terminal window open while you study. Press `Ctrl+C` in it to stop.

Prefer the glossy glass-and-chrome look? Run `study_tracker_vista.py` the same way. Want it inside the terminal, with no browser at all? Run `study_tracker_console.py`. See [Three looks](#three-looks).

No Python? [One program](#all-three-looks-in-one-program) has all three looks and needs nothing else.

### First five minutes

1. In **Subjects**, add each subject with its planned hours, exam date and difficulty.
2. Press **Start session**, or hit <kbd>Space</kbd> on the Chronometer tab.
3. Open the **Planner** to see what deserves your attention today.

## Features

| Tab | What you get |
| --- | --- |
| **Chronometer** | A large digital timer with a stopwatch dial. Start, pause, save or discard. Today's total and this week at a glance. |
| **Planner** | Which subject to focus on, days left, hours per day and per week, what is left today, and a pace badge. |
| **Statistics** | Totals and averages for 7 days, 30 days, 12 months or all time. Charts by subject, weekday and time of day, records, streaks and a 12-month study calendar. |
| **Sessions** | Your full history. Add a session you forgot to time, fix one or delete it. |
| **Subjects** | A card for each exam with hours against your goal, percent completed, days left, difficulty and when you last studied it. |

Also:

- **Light and dark mode.** It follows your computer until you choose one.
- **Survives a closed tab.** A running session is saved, and keeps counting until you stop it.
- **Catches forgotten timers.** Stop a session longer than 3 hours and it asks how long you really studied.
- **Export and import** your data from the sidebar (the <kbd>B</kbd> and <kbd>I</kbd> keys in the Console edition).

<table>
  <tr>
    <td width="50%"><img src="docs/screenshots/subjects.png" alt="Subjects tab"><br><sub><b>Subjects</b>: progress toward each exam</sub></td>
    <td width="50%"><img src="docs/screenshots/statistics1.png" alt="Statistics tab"><br><sub><b>Statistics</b>: first part</sub></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/screenshots/statistics2.png" alt="Statistics tab"><br><sub><b>Statistics</b>: second part</sub></td>
    <td width="50%"><img src="docs/screenshots/dark.png" alt="Dark mode"><br><sub><b>Dark mode</b>: for late nights</sub></td>
  </tr>
</table>

## Three looks

Study Log comes in three editions. They have the same tabs, the same planner, the same statistics and the same data. Only the look differs.

| | **Minimal** (`study_tracker.py`) | **Vista** (`study_tracker_vista.py`) | **Console** (`study_tracker_console.py`) |
| --- | --- | --- | --- |
| Runs in | Your browser | Your browser | Your terminal. No browser, no server. |
| Feel | Flat, quiet and calm | Glossy glass and chrome, with a wink at the web of the late 1990s | A black screen, thin lines and big block digits |
| Chronometer | A large digital timer beside a small dial | A real-looking metal stopwatch with hour and minute sub-dials, beside a seven-segment LCD display | Big seven-segment digits made of blocks, with a thin square stopwatch beside them |
| Colours | Light and dark | Day and Night. At night the LCD lights up teal. | Black only, in true colour, 256 or 16 colours, or none |
| Everything else | Identical | Identical | Identical |

<div align="center">

<img src="docs/screenshots/vista-chronometer.jpg" width="900" alt="The Vista edition: a metal stopwatch and a seven-segment LCD display"><br>
<sub>The Vista edition</sub>

</div>

### Use the Vista edition

Take `study_tracker_vista.py` from this project and run it the way you run the Minimal one:

| System | Command |
| --- | --- |
| Windows | `py study_tracker_vista.py` |
| macOS / Linux | `python3 study_tracker_vista.py` |

A few things to know:

- **Same data.** Each script keeps `study_data.json` and its backups next to itself. Keep the scripts in one folder and you can switch looks whenever you like. Your subjects, sessions and Day or Night choice come along.
- **One at a time.** Do not run two editions on the same data. The second one refuses to start and tells you which edition is already running. To run both together, give one of them its own file with `--data`.
- **Same options.** `--port`, `--data` and `--no-browser` work as before.
- **Fonts.** The Vista look is built around Segoe UI, which comes with Windows. Elsewhere it uses the closest sans-serif font on your computer (Open Sans, Tahoma, Verdana or DejaVu Sans). The headings use Georgia or a similar serif font.
- **Still offline.** The glass, the chrome and the icons are all drawn by code inside the script. Nothing is downloaded.

### What is in the Vista edition

- **A stopwatch that works like one.** Click the crown on top to start or pause. Click the pusher beside it to stop and save. The red sweep hand makes a full turn every minute, and the small dials count minutes and hours.
- **An LCD display.** Seven-segment digits for hours, minutes and seconds. The colons blink while a session runs, and the screen shows `READY`, `RUN` or `PAUSE` and the subject.
- **Day and Night.** Pick one with the buttons in the toolbar at the top. At night the page turns dark and the display is backlit.
- **A few nods to the old web.** A hit counter with your total hours, a scrolling status line with today's total, your streak and your next exam, a `NEW!` burst on today's sessions, and a "best viewed at 1024 x 768" note.

<table>
  <tr>
    <td width="50%"><img src="docs/screenshots/vista-planner.jpg" alt="Planner tab, Vista edition"><br><sub><b>Planner</b>: glossy meters and pace badges</sub></td>
    <td width="50%"><img src="docs/screenshots/vista-subjects.jpg" alt="Subjects tab, Vista edition"><br><sub><b>Subjects</b>: a card for each exam</sub></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/screenshots/vista-statistics.jpg" alt="Statistics tab, Vista edition"><br><sub><b>Statistics</b>: charts and the study calendar</sub></td>
    <td width="50%"><img src="docs/screenshots/vista-night.jpg" alt="Night scheme, Vista edition"><br><sub><b>Night</b>: a backlit display</sub></td>
  </tr>
</table>

> [!NOTE]
> The Vista look is inspired by Windows Vista's Aero glass and the early web. It uses no Microsoft artwork, fonts or icons, and it is not affiliated with or endorsed by Microsoft.

### Use the Console edition

`study_tracker_console.py` runs inside your terminal. There is no browser, no web page and no server: it draws the whole screen with coloured characters, big digits included.

| System | Command |
| --- | --- |
| Windows | `py study_tracker_console.py` |
| macOS / Linux | `python3 study_tracker_console.py` |

Run it from a terminal window and make the window big. The bar at the bottom of every screen shows the keys that work there. Press <kbd>Q</kbd> to leave.

<div align="center">

<img src="docs/screenshots/console-chronometer.png" width="900" alt="The Console edition: big seven-segment digits made of blocks, with a thin square stopwatch beside them"><br>
<sub>The Console edition, in a window of 160 by 46 characters</sub>

</div>

A few things to know:

- **Window size.** It needs at least 80 columns by 24 rows. In a bigger window the digits, the charts and the cards grow to fill it, and it follows the window as you resize it.
- **Terminal and font.** Any current terminal works, such as Windows Terminal, the Windows console, PowerShell, macOS Terminal, iTerm2 or GNOME Terminal. The font needs line and block characters. Consolas, Cascadia Mono, Menlo and DejaVu Sans Mono have them.
- **Colours.** It uses true colour where your terminal has it and falls back to 256 or 16 colours. The screen is always black, like the classic console, and there is no light mode.
- **Same data.** It keeps `study_data.json` and its backups next to itself, like the other editions, so you can switch looks whenever you like. The light and dark (or Day and Night) choice of the web editions is left alone.
- **One at a time.** Do not run the Console edition and a web edition on the same data together. The Console edition refuses to start if it finds a web edition running, and tells you which one. A web edition cannot see the Console edition, so close the Console window before you start a web one. To run them together, give one of them its own file with `--data`.
- **Quitting does not stop the clock.** Press <kbd>Q</kbd> while a session runs and the chronometer keeps counting. Start Study Log again, in any edition, and the session is still there.
- **Still offline.** Nothing is downloaded or sent anywhere.

### The Console edition in C

`study_tracker_console.c` is the same Console edition rewritten in C: the same screens, keys, options and data file, in one source file with no libraries. It starts in a few milliseconds, uses about 2 MB of memory and almost no CPU. The clock is redrawn the moment each second changes, so it never skips one.

Build it once with any C compiler:

| System | Command |
| --- | --- |
| Windows (MinGW-w64 / MSYS2) | `gcc -O2 -s study_tracker_console.c -o study_tracker_console.exe` |
| Windows (Visual Studio prompt) | `cl /O2 /utf-8 study_tracker_console.c` |
| macOS | `clang -O2 study_tracker_console.c -o study_tracker_console` |
| Linux | `cc -O2 -s study_tracker_console.c -o study_tracker_console` |

Then run `study_tracker_console` (or `study_tracker_console.exe`) from a terminal, with the same options as the Python script. Put the program next to `study_data.json` (it keeps its data next to itself), or point it at the file with `--data`. For the smallest program, build with `-Os` instead of `-O2` (about 130 KB).

The automatic tests build it on Linux, macOS and Windows and keep the programs as downloads. The Windows and macOS builds have not yet been checked on a real machine, so if your compiler complains, please open an issue with its messages.

| | Python | C |
| --- | --- | --- |
| First screen after start | ~130 ms | ~3 ms |
| Memory | ~40 MB | ~2.3 MB |
| A new second shows up | within ~100 ms | within ~3 ms |
| CPU while the clock runs | ~0.8 % | ~0 % |

### All three looks in one program

The `go` folder holds Study Log as one program, written in Go, with all three looks inside: Minimal and Vista in your browser, Console in the terminal window. It needs no Python, keeps the same data file and backups as the scripts, and works the same way: the tests compare it with the Python editions screen by screen and request by request.

Build it once with [Go](https://go.dev/dl/) 1.21 or newer. In the project folder, run:

```text
go build -C go -o ..
```

This makes `study_log.exe` on Windows and `study_log` on macOS and Linux, next to the Python scripts, so it uses the same `study_data.json`. To build for another system, set `GOOS` first, for example `GOOS=windows go build -C go -o ..` on macOS or Linux, or `$env:GOOS="darwin"; go build -C go -o ..` in PowerShell. The automatic tests also build it for Windows, macOS and Linux and keep the programs as downloads.

Double-click it or start it from a terminal. Without options it asks which look you want:

```text
Study Log: which look?

  1  Minimal   a page in your browser
  2  Vista     a page in your browser, in glass and chrome
  3  Console   right here in this window

Type 1, 2 or 3 and press Enter (Enter alone: 3):
```

To skip the question, start it with `--look minimal`, `--look vista` or `--look console`. Each look takes its usual options. See [Options](#options).

- **Both web looks at once.** While a web look runs, the other one is at `http://127.0.0.1:8765/vista` (or `/minimal`). Both pages share one program, so neither can undo the other's changes. Start the program again with the other look and it opens that page instead of a second copy.
- **The same rules.** Only one program at a time on a data file: the Console look refuses to start while a web look (from this program or a script) serves the same file.
- **Quick.** The Console look starts in about 15 ms and never skips a second, close to the C edition. The program is about 10 MB, because it carries everything it needs.
- **Windows.** The Windows program is built and checked automatically, but it has not been run on a real Windows machine yet. If something looks wrong, please open an issue. The program is not signed, so the first time Windows may say it does not know the publisher: choose **More info**, then **Run anyway**.

| | Python | C | Go program |
| --- | --- | --- | --- |
| Looks | one per script | Console | all three |
| First Console screen after start | ~140 ms | ~5 ms | ~13 ms |
| Memory (Console) | ~42 MB | ~2.4 MB | ~14 MB |
| CPU while the clock runs | ~0.6 % | ~0 % | ~0.2 % |


### What is in the Console edition

- **Big digits that fit your window.** Hours, minutes and seconds are drawn as seven-segment digits made of block characters, in the colour of the subject you are studying. With true colour or 256 colours the unlit segments stay faintly visible, like on a real display. The digits are as big as the window allows.
- **A thin frame and a stopwatch that turns once an hour.** The case around the display is a single thin line: green while a session runs, amber while it is paused, grey when it is ready. In a window at least 96 columns wide, a column beside it shows a small square stopwatch above your totals for today and this week. Its hand is a thin staircase of line characters that goes once around the dial every hour: twelve at the start, three after a quarter of an hour, six after half an hour, nine after three quarters. It stays where it is while the session is paused and rests at twelve when there is no session. The frame itself never moves.
- **The same tabs.** Chronometer, Planner, Statistics, Sessions and Subjects, with the same numbers, filters and pace badges as the other editions. The charts, the meters and the 12-month study calendar are drawn with blocks.
- **Dialogs.** Adding or editing a subject or a session opens a dialog over a dimmed page. <kbd>Tab</kbd> moves between the fields, <kbd>Enter</kbd> goes on (and saves at the last one), <kbd>Ctrl</kbd>+<kbd>S</kbd> saves at once and <kbd>Esc</kbd> cancels.

### Keys

<kbd>?</kbd> shows this list inside the program.

| Where | Keys |
| --- | --- |
| Everywhere | <kbd>1</kbd> to <kbd>5</kbd> or <kbd>Tab</kbd> change tab. <kbd>B</kbd> exports a backup file. <kbd>I</kbd> imports one. <kbd>?</kbd> help. <kbd>Q</kbd> quit. |
| Chronometer | <kbd>Space</kbd> start, pause or resume. <kbd>S</kbd> stop and save. <kbd>D</kbd> discard. <kbd>←</kbd> <kbd>→</kbd> choose the subject. <kbd>N</kbd> new subject. |
| Planner | <kbd>↑</kbd> <kbd>↓</kbd> choose. <kbd>Enter</kbd> start a session. <kbd>E</kbd> edit. <kbd>N</kbd> new subject. |
| Statistics | <kbd>←</kbd> <kbd>→</kbd> change the period. <kbd>F</kbd> filter by subject. <kbd>↑</kbd> <kbd>↓</kbd> scroll. |
| Sessions | <kbd>↑</kbd> <kbd>↓</kbd> choose. <kbd>Enter</kbd> or <kbd>E</kbd> edit. <kbd>Del</kbd>, <kbd>Backspace</kbd> or <kbd>X</kbd> delete. <kbd>A</kbd> log a past session. <kbd>F</kbd> filter by subject. <kbd>O</kbd> show older days. |
| Subjects | Arrows choose. <kbd>Enter</kbd> start a session. <kbd>E</kbd> edit. <kbd>Del</kbd>, <kbd>Backspace</kbd> or <kbd>X</kbd> delete. <kbd>N</kbd> new subject. |

<table>
  <tr>
    <td width="50%" valign="top"><img src="docs/screenshots/console-planner.png" alt="Planner tab, Console edition"><br><sub><b>Planner</b>: what to study next</sub></td>
    <td width="50%" valign="top"><img src="docs/screenshots/console-subjects.png" alt="Subjects tab, Console edition"><br><sub><b>Subjects</b>: a card for each exam</sub></td>
  </tr>
  <tr>
    <td width="50%" valign="top"><img src="docs/screenshots/console-statistics.png" alt="Statistics tab, Console edition"><br><sub><b>Statistics</b>: charts and the study calendar</sub></td>
    <td width="50%" valign="top"><img src="docs/screenshots/console-sessions.png" alt="Sessions tab, Console edition"><br><sub><b>Sessions</b>: your full history</sub><br><br><img src="docs/screenshots/console-small.png" alt="The Chronometer in the smallest window, 80 columns by 24 rows"><br><sub><b>The smallest window</b>: 80 columns by 24 rows</sub></td>
  </tr>
</table>

<sub>These pictures show the program's own screen drawn in a monospaced font. In your terminal it uses your terminal's font.</sub>

## How the Planner thinks

No black box, and the same in all three editions. For every subject with planned hours and an exam date:

```text
days left  = days from today to the exam   (today counts, exam day does not)
per day    = (planned hours - hours studied before today) / days left
per week   = per day x 7                   (or the total left, if under a week)
left today = per day - hours studied today
```

The daily share is set at the start of the day, so it does not shrink while you work. If the exam is today, everything still missing is due today.

### Pace badge

The hours per day are adjusted for difficulty: **Easy** x 0.77, **Medium** x 1, **Hard** x 1.23.

| Badge | Adjusted hours per day |
| --- | --- |
| 🟢 On track | under 2 |
| 🟡 Intense pace | 2 to under 4 |
| 🔴 Critical pace | 4 or more |

> **Example:** a 150-hour goal, 0.5 hours done and 40 days left means **3h 44m a day**. At Medium that is an intense pace. Mark it Hard and it turns critical.

Each badge judges **one subject alone**. Check the total for all subjects above the list: four comfortable subjects can still add up to a very long day.

### Which subject comes first

Subjects with work left for today come first, ordered by this score:

```text
score = hours per day x difficulty weight x (1 + 7 / days left)
```

Difficulty weights are 1 (Easy), 1.3 (Medium) and 1.6 (Hard). More hours, a closer exam and a harder subject all push a subject up. Once today's share is done, it moves down.

## Your data

| What | Where |
| --- | --- |
| Subjects, sessions, settings | `study_data.json`, next to the script |
| Automatic backups | `study_backups/`, one per day of use, the last 14 are kept |
| Manual backups | **Export** in the sidebar. In the Console edition, press <kbd>B</kbd> and it suggests a file called `study-log-<date>.json` next to the script. |

To restore a backup, press **Import** and pick the file. In the Console edition, press <kbd>I</kbd> and type where the file is.


**Private by design.** The web editions only listen on `127.0.0.1`, so other devices cannot reach them. They refuse requests coming from other websites, and the page is blocked from contacting anything but the script. The Console edition opens no network port at all. At start-up it only asks `127.0.0.1` whether a web edition is already running. No analytics, no tracking.

## Options

```text
python3 study_tracker.py [--port 8765] [--data PATH] [--no-browser]
```

| Option | Effect |
| --- | --- |
| `--port` | Use another port. If it is busy, the next nine are tried. |
| `--data` | Keep the data somewhere else, for example in a synced folder. Do not run two computers on it at once. |
| `--no-browser` | Start without opening the browser. |

`study_tracker_vista.py` takes the same options.

The Console edition has no server and no browser, so it takes these instead:

```text
python3 study_tracker_console.py [--data PATH] [--colors {auto,24,256,16,0}] [--no-color] [--ascii]
```

| Option | Effect |
| --- | --- |
| `--data` | Keep the data somewhere else, as above. |
| `--colors` | How many colours your terminal can show: `24` (true colour), `256`, `16`, or `0` for none. The default, `auto`, finds out by itself. |
| `--no-color` | No colours at all. Only bold, underline and reverse video are used. Setting the `NO_COLOR` environment variable does the same. |
| `--ascii` | Draw with plain ASCII characters only. It switches on by itself when your terminal cannot show lines and blocks. |

## Help

<details>
<summary><b>The page says "Not saved"</b></summary>

The script has stopped. Start it again and the page will save what is pending. Leave the tab open until the message disappears.
</details>

<details>
<summary><b>"An older copy of Study Log is still running"</b></summary>

Close the window running the old copy (or press <code>Ctrl+C</code> in it), then start the new one.
</details>

<details>
<summary><b>"The Minimal (or Vista) edition of Study Log is already running on this data"</b></summary>

The editions share one data file, so only one of them can use it at a time. Close the window of the one that is running (or press <code>Ctrl+C</code> in it), then start the other. To run both at once, start one of them with <code>--data</code> pointing to a different file.

The Console edition shows this message when it finds a web edition running. A web edition cannot see the Console edition, so close the Console window (press <code>Q</code>) before you start a web one.
</details>

<details>
<summary><b>How do I update?</b></summary>

Close the running copy, replace <code>study_tracker.py</code> (and <code>study_tracker_vista.py</code> or <code>study_tracker_console.py</code>, if you use them) and start it again. Your data file stays where it is. If you use more than one edition, update them all together.
</details>

<details>
<summary><b>Can I use it from my phone?</b></summary>

No. It only accepts connections from the computer it runs on.
</details>

<details>
<summary><b>Why do the fonts look different from the screenshots?</b></summary>

Study Log never downloads anything, so it uses the fonts already on your computer. The Vista screenshots were taken on Linux, where Segoe UI is not installed, so they show a stand-in font. On Windows the Vista edition uses Segoe UI. The Console screenshots are the program's own screen drawn in DejaVu Sans Mono. In a real terminal you get your terminal's font.
</details>

<details>
<summary><b>The Console edition says "Study Log needs a larger window"</b></summary>

Make the terminal window at least 80 columns wide and 24 rows tall. The screen redraws by itself as soon as the window is big enough.
</details>

<details>
<summary><b>Lines and blocks show up as question marks or gaps</b></summary>

Your terminal font probably lacks line and block characters, or the terminal is not set to UTF-8. Use a font such as Consolas, Cascadia Mono, Menlo or DejaVu Sans Mono. If that does not help, start with <code>--ascii</code> and everything is drawn with plain characters.
</details>

<details>
<summary><b>The colours look wrong, or everything is grey</b></summary>

Study Log asks your terminal how many colours it can show, and some terminals answer wrongly. Try <code>--colors 256</code>, or <code>--colors 16</code> for the oldest ones. With <code>--no-color</code> it uses no colours at all and shows the state with bold, underline and reverse video instead.
</details>

## Make it yours

Each edition is a single script. In the web editions it holds the Python code that saves and serves, and the page's styles and script inside the `PAGE` string. The Console edition is Python only, and its look lives in a few named constants and functions. Some easy tweaks:

**Minimal** (`study_tracker.py`)

| Change | Look for |
| --- | --- |
| Colours | `:root{` (light) and `:root[data-theme=dark]{` (dark) |
| Digital clock weight and size | `.readout{` |
| Stopwatch line thickness | `stroke-width` in the `.dial` rules |

**Vista** (`study_tracker_vista.py`)

| Change | Look for |
| --- | --- |
| Colours | `:root{color-scheme:light` (Day) and `:root[data-theme=dark]{` (Night) |
| LCD colours | the `--lcd-` variables in those two blocks |
| LCD digit thickness and spacing | `T` and `ADV` at the top of `function buildLcd` |
| Stopwatch face and metal | the `--d` and `--m` variables, and `function buildDial` for the shapes |
| Scrolling status line | `function tickerText` |

**Minimal and Vista**

| Change | Look for |
| --- | --- |
| Pace limits | `function pace` |
| Language of month and day names | `const LOCALE` |

**Console** (`study_tracker_console.py`)

| Change | Look for |
| --- | --- |
| Colours | `THEME = Theme(`. The 16-colour version is made from it in `_sixteen`. |
| Digit thickness | `DIGIT_WEIGHT`. It is 11 by default. 8 is lighter, 14 is bolder. |
| Digit width and spacing | `digit_width` and `digit_gap` |
| The frame and the stopwatch | `draw_case` and `draw_stopwatch`. The shape and length of the hand, and how long it takes to go round, are in `hand_cells`. |
| Pace limits | `def pace_of` |
| Names of months and days | `MONTHS` and `WEEKDAYS` |
| When Stop asks how long you really studied | `LONG_SESSION` |

Restart the script to see your changes, and reload the page if you use a web edition. A change made in one edition does not appear in the others.

## The inside machinery

```mermaid
flowchart LR
    B["Your browser<br>timer, planner, charts"] <-->|"127.0.0.1 only"| S["study_tracker.py or<br>study_tracker_vista.py<br>Python standard library"]
    S <--> D[("study_data.json")]
    S --> K[("study_backups/")]
    T["Your terminal<br>study_tracker_console.py<br>Python standard library"] <--> D
    T --> K
    C["Your terminal<br>study_tracker_console.c<br>C standard library"] <--> D
    C --> K
    G["study_log (go/)<br>your browser or your terminal<br>Go standard library"] <--> D
    G --> K
```

There is no `requirements.txt` because there is nothing to install. The web page is plain HTML, CSS, JavaScript and SVG, with no frameworks. The Console edition is in Python, and also in plain C99 with no libraries. The one program is Go with its standard library only.

```text
study-log/
├── study_tracker.py          the whole app, Minimal edition
├── study_tracker_vista.py    the whole app, Vista edition
├── study_tracker_console.py  the whole app, Console edition
├── study_tracker_console.c   the same Console edition in C
├── go/                       all three looks in one program, in Go
├── tests/                    tests for every edition
├── docs/                     logo and screenshots
└── .github/workflows/        runs the tests on every push
```

The two web scripts have the same server code, and a test keeps it that way. Only the page inside `PAGE` (and a one-word `DESIGN` tag) differs.

The Console script has no server and no page. It builds each screen as a grid of coloured characters and sends the terminal only the rows that changed, using standard ANSI escape codes, with no curses and no libraries. It reads and writes the same data file and plans with the same rules.

The C file does the same in one source: a JSON reader and writer that keeps unknown keys and numbers exactly as they were, atomic saves with daily backups, a character grid sent to the terminal as a difference from the last frame, and a loop that sleeps until the next moment the screen changes (the next second of the chronometer, the next minute of the clock, or a key). It uses the POSIX terminal on Linux and macOS and the console API on Windows.

The Go program is the same again, in one executable. Its server answers exactly like the Python one and serves the very same pages (`go/pages/`, built into the program), and its Console look is the C edition's design in Go: the same screens, the same loop that sleeps until the next change, and the same test hook. A small menu at the start chooses the look.
