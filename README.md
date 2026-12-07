<div align="center">

<img src="docs/logo.svg" width="96" alt="Study Log logo: a stopwatch">

# study-tracker

**A study chronometer and exam planner that runs on your own computer.**<br>
just a single python file that runs fully locally
There are two different looks avaliable, the **Minimal** tracker and the **Vista** chronometer

![Python 3.8+](https://img.shields.io/badge/python-3.8%2B-2a583c)
![Dependencies: none](https://img.shields.io/badge/dependencies-none-0f243a)
![License: MIT](https://img.shields.io/badge/license-MIT-b32228)

[Quick start](#quick-start) | [Features](#features) | [Two looks](#two-looks) | [How the Planner thinks](#how-the-planner-thinks) | [Your data](#your-data) | [Help](#help)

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
- **Export and import** your data from the sidebar.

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

## Two looks

The tracker comes in two editions. They have the same tabs, the same planner, the same statistics and the same data. Only the look differs.

| | **Minimal** (`study_tracker.py`) | **Vista** (`study_tracker_vista.py`) |
| --- | --- | --- |
| Feel | Flat, quiet and calm | Glossy glass and chrome, with a wink at the web of the late 1990s |
| Chronometer | A large digital timer beside a small dial | A real-looking metal stopwatch with hour and minute sub-dials, beside a seven-segment LCD display |
| Colours | Light and dark | Day and Night. At night the LCD lights up teal. |
| Everything else | Identical | Identical |

<div align="center">

<img src="docs/screenshots/vista-chronometer.jpg" width="900" alt="The Vista edition: a metal stopwatch and a seven-segment LCD display">

</div>

### Use the Vista edition

Take `study_tracker_vista.py` from this project and run it the way you run the Minimal one:

| System | Command |
| --- | --- |
| Windows | `py study_tracker_vista.py` |
| macOS / Linux | `python3 study_tracker_vista.py` |

A few things to know:

- **Same data.** Each script keeps `study_data.json` and its backups next to itself. Keep both scripts in one folder and you can switch looks whenever you like. Your subjects, sessions and Day or Night choice come along.
- **One at a time.** Do not run both editions on the same data. The second one refuses to start and tells you which edition is already running. To run both together, give one of them its own file with `--data`.
- **Same options.** `--port`, `--data` and `--no-browser` work as before.
- **Fonts.** The Vista look is built around Segoe UI, which comes with Windows. Elsewhere it uses the closest sans-serif font on your computer (Open Sans, Tahoma, Verdana or DejaVu Sans). The headings use Georgia or a similar serif font.
- **Still offline.** The glass, the chrome and the icons are all drawn by code inside the script. Nothing is downloaded.

### What is in it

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


## How the Planner thinks

<img src="docs/screenshots/planner.png" alt="Planner tab">

No black box. For every subject with planned hours and an exam date:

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
| Manual backups | **Export** in the sidebar |

To restore a backup, press **Import** and pick the file.

**Private by design.** The script only listens on `127.0.0.1`, so other devices cannot reach it. It refuses requests coming from other websites, and the page is blocked from contacting anything but the script. No analytics, no tracking.

## Options

```text
python3 study_tracker.py [--port 8765] [--data PATH] [--no-browser]
```

| Option | Effect |
| --- | --- |
| `--port` | Use another port. If it is busy, the next nine are tried. |
| `--data` | Keep the data somewhere else, for example in a synced folder. Do not run two computers on it at once. |
| `--no-browser` | Start without opening the browser. |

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
<summary><b>How do I update?</b></summary>

Close the running copy, replace <code>study_tracker.py</code> and start it again. Your data file stays where it is.
</details>

<details>
<summary><b>Can I use it from my phone?</b></summary>

No. It only accepts connections from the computer it runs on.
</details>

<details>
<summary><b>Why do the fonts look different from the screenshots?</b></summary>

Study Log never downloads anything, so it uses the fonts already on your computer.
</details>

## Make it yours

Each edition is a single script: the Python code that saves and serves, and the page's styles and script inside the `PAGE` string. Some easy tweaks:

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

**Both**

| Change | Look for |
| --- | --- |
| Pace limits | `function pace` |
| Language of month and day names | `const LOCALE` |

Restart the script and reload the page to see your changes. A change made in one edition does not appear in the other.

## The inside machinery

```mermaid
flowchart LR
    B["Your browser<br>timer, planner, charts"] <-->|"127.0.0.1 only"| S["study_tracker.py<br>Python standard library"]
    S <--> D[("study_data.json")]
    S --> K[("study_backups/")]
```

There is no `requirements.txt` because there is nothing to install. The page is plain HTML, CSS, JavaScript and SVG, with no frameworks.

```text
study-log/
├── study_tracker.py          the whole app
├── tests/                    server tests
├── docs/                     logo and screenshots
└── .github/workflows/        runs the tests on every push
```

