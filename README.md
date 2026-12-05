<div align="center">

<img src="docs/logo.svg" width="96" alt="Study Log logo: a stopwatch">

# study-tracker

**A study chronometer and exam planner that runs on your own computer.**<br>
One Python file. Nothing to install. No account, no cloud, no website that is down.

![Python 3.8+](https://img.shields.io/badge/python-3.8%2B-2a583c)
![Dependencies: none](https://img.shields.io/badge/dependencies-none-0f243a)
![License: MIT](https://img.shields.io/badge/license-MIT-b32228)

[Quick start](#quick-start) | [Features](#features) | [How the Planner thinks](#how-the-planner-thinks) | [Your data](#your-data) | [Help](#help)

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

> [!IMPORTANT]
> These files are personal. The included `.gitignore` keeps them out of Git. If you upload files through the GitHub website instead, `.gitignore` does not protect you, so leave them out yourself.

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

Everything is in `study_tracker.py`: the Python code that saves and serves, and the page's styles and script inside the `PAGE` string. Some easy tweaks:

| Change | Look for |
| --- | --- |
| Colours | `:root{` (light) and `:root[data-theme=dark]{` (dark) |
| Digital clock weight and size | `.readout{` |
| Stopwatch line thickness | `stroke-width` in the `.dial` rules |
| Pace limits | `function pace` |
| Language of month and day names | `const LOCALE` |

Restart the script and reload the page to see your changes.

## Under the hood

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

