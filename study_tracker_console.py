#!/usr/bin/env python3
"""Study Log, console edition: an offline study chronometer that lives in your terminal.

Run:   python study_tracker_console.py
Quit:  press Q (the chronometer keeps counting if it is running, because the time is saved in your data)

Everything is kept next to this script, in the same files the web editions use:
    study_data.json   subjects (hours, exam dates), sessions and settings
    study_backups/    one automatic backup per day (the last 14 are kept)

Needs Python 3.8 or newer and a terminal with colours (Windows Terminal, macOS Terminal, iTerm2, GNOME
Terminal, VS Code and so on). No packages to install and no internet connection.

The Minimal and Vista editions (study_tracker.py, study_tracker_vista.py) are the same program as a web page.
Keep them in one folder to switch between the looks, just not two at once.
"""

import argparse
import codecs
import json
import math
import os
import random
import re
import shutil
import signal
import string
import sys
import time
import unicodedata
import urllib.request
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Context, Decimal
from pathlib import Path

SCRIPT_NAME = Path(__file__).name
VERSION = 6
DESIGN = "console"  # the web editions are "minimal" and "vista": same data and features, another look
KEEP_BACKUPS = 14
LONG_SESSION = 3 * 3600
MAX_FILE = 20 * 1024 * 1024

DIFFICULTY = {1: ("Easy", 1.0), 2: ("Medium", 1.3), 3: ("Hard", 1.6)}
RANGES = [("7d", "7 days"), ("30d", "30 days"), ("12m", "12 months"), ("all", "All time")]
COLOUR_NAMES = ["Blue", "Orange", "Teal", "Ochre", "Rose", "Green", "Violet", "Red"]
TABS = [("chrono", "Chronometer"), ("planner", "Planner"), ("stats", "Statistics"), ("sessions", "Sessions"),
        ("subjects", "Subjects")]
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December"]
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


# ---------------------------------------------------------------------------------------------------------
# small helpers (the same wording and rounding as the web editions)
# ---------------------------------------------------------------------------------------------------------

def half_up(x):
    """Round like JavaScript's Math.round (halves go up), not like Python's round. A number too big for a whole
    number (only a data file edited by hand can hold one) is cut to a huge one instead of stopping the program."""
    if x != x:
        return 0
    return int(math.floor(max(-1e18, min(1e18, x)) + 0.5))


EVERY_DIGIT = Context(prec=400)  # room for the digits of any float, so a goal of 1e30 hours is only a long number


def to_fixed(x, digits):
    if not math.isfinite(x):  # a total of more seconds than a number holds (only files edited by hand have one)
        return "nan" if x != x else "inf" if x > 0 else "-inf"
    return str(Decimal(x).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP, context=EVERY_DIGIT))


def plural(n, word):
    return "%d %s%s" % (n, word, "" if n == 1 else "s")


def dur(sec):
    """A length of time in words: 0 min, 40 s, 25 min, 1h 05m."""
    if sec < 1:
        return "0 min"
    if sec < 60:
        return "%d s" % int(sec)
    m = half_up(sec / 60)
    return "%d min" % m if m < 60 else "%dh %02dm" % (m // 60, m % 60)


def hours_text(hours):
    text = to_fixed(hours, 1)
    return (text[:-2] if text.endswith(".0") else text) + " h"


def clock_text(seconds):
    whole = int(seconds)
    return "%02d:%02d:%02d" % (whole // 3600, whole // 60 % 60, whole % 60)


def ymd(day):
    return day.isoformat()


def parse_day(text):
    try:
        return date(int(text[0:4]), int(text[5:7]), int(text[8:10]))
    except (ValueError, TypeError):
        return None


def monday_of(day):
    return day - timedelta(days=day.weekday())


def add_months(day, n):
    """The first day of the month n months after the month of day."""
    index = day.year * 12 + day.month - 1 + n
    return date(index // 12, index % 12 + 1, 1)


def short_day(day):
    return "%d %s %d" % (day.day, MONTHS[day.month - 1][:3], day.year)


def day_name(day, today):
    if day == today:
        return "Today"
    if day == today - timedelta(days=1):
        return "Yesterday"
    text = "%s %d %s" % (WEEKDAYS[day.weekday()], day.day, MONTHS[day.month - 1])
    return text if day.year == today.year else "%s %d" % (text, day.year)


def local_dt(ms):
    """datetime.fromtimestamp(ms / 1000). A moment the system cannot show in local time (Windows knows none before 1970
    or after 3000) or outside the years 1 to 9999 (only a hand-edited file holds one) is shown in UTC, at the nearest
    end of that range."""
    try:
        t = ms / 1000.0 if ms == ms else 0.0
    except OverflowError:  # a whole number too big for a float
        t = math.inf if ms > 0 else -math.inf
    try:
        return datetime.fromtimestamp(t)
    except (OverflowError, OSError, ValueError):
        if -62135596800.0 <= t <= 253402300799.0:
            return datetime(1970, 1, 1) + timedelta(seconds=t)
        return datetime(1, 1, 1) if t < 0 else datetime(9999, 12, 31, 23, 59, 59)


def day_of(session):
    return local_dt(session["start"]).date()


def time_of(ms):
    return local_dt(ms).strftime("%H:%M")


def days_text(days):
    return "Exam passed" if days < 0 else "Exam today" if days == 0 else "%s left" % plural(days, "day")


BASE36 = string.digits + string.ascii_lowercase


def uid():
    n, digits = int(time.time() * 1000), ""
    while n:
        n, r = divmod(n, 36)
        digits = BASE36[r] + digits
    return digits + "".join(random.choice(BASE36) for _ in range(6))


# ---------------------------------------------------------------------------------------------------------
# the data file
# ---------------------------------------------------------------------------------------------------------

class DataError(Exception):
    """The data file cannot be used. Nothing is ever written over it in that case."""


class NoChange(Exception):
    """Raised by a change that turned out to be unnecessary: nothing is saved."""


def is_number(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def too_deep(value, limit=64):
    """Whether JSON values are nested deeper than limit levels. A real data file is 5 deep; Python could not even
    write one that is a few hundred deep back to disk, so such a file is refused when it is read."""
    waiting = [(value, 1)]
    while waiting:
        x, depth = waiting.pop()
        if isinstance(x, (dict, list)):
            if depth > limit:
                return True
            waiting.extend((v, depth + 1) for v in (x.values() if isinstance(x, dict) else x))
    return False


def read_json(text):
    """JSON text as Python values; ValueError when it is not JSON or is nested too deeply."""
    try:
        data = json.loads(text)
    except RecursionError:
        raise ValueError("nested too deeply") from None
    if too_deep(data):
        raise ValueError("nested too deeply")
    return data


def normalize(d, now_ms=None):
    """Tidy loaded or imported data. Anything this version does not use is carried along untouched."""
    def num(x):
        return x if is_number(x) and x >= 0 else 0

    def listing(x):
        return [y for y in x if isinstance(y, dict)] if isinstance(x, list) else []

    def text(x):
        return x if isinstance(x, str) else ""

    def whole(x):
        x = num(x)
        return int(x) if x == int(x) else x

    now_ms = int(time.time() * 1000) if now_ms is None else now_ms
    subjects = []
    for x in listing(d.get("subjects")):
        difficulty = x.get("difficulty")
        if isinstance(difficulty, str) and re.fullmatch(r"[0-9]+", difficulty.strip()):  # ("\u00b2" is a digit to isdigit)
            difficulty = int(difficulty)
        difficulty = int(difficulty) if is_number(difficulty) and int(difficulty) == difficulty else None
        exam = x.get("examDate")
        subjects.append(dict(x, id=text(x.get("id")) or uid(), name=text(x.get("name")) or "Untitled",
                             color=int(num(x.get("color"))) % 8, goalHours=num(x.get("goalHours")) or None,
                             examDate=exam if isinstance(exam, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", exam)
                             and parse_day(exam) else None,
                             difficulty=difficulty if difficulty in DIFFICULTY else None))
    known = {x["id"] for x in subjects}

    def ref(x):
        return x if isinstance(x, str) and x in known else None

    sessions = []
    for x in listing(d.get("sessions")):
        y = dict(x, id=text(x.get("id")) or uid(), subjectId=ref(x.get("subjectId")), start=whole(x.get("start")),
                 seconds=num(x.get("seconds")))
        if y["start"] > 0:
            sessions.append(y)
    t = d.get("timer") if isinstance(d.get("timer"), dict) else None
    timer = None
    if t:
        started = whole(t.get("startedAt")) or None
        timer = dict(t, subjectId=ref(t.get("subjectId")), accumulated=num(t.get("accumulated")), startedAt=started,
                     firstStart=whole(t.get("firstStart")) or started or now_ms)
    out = dict(d, version=VERSION, rev=int(num(d.get("rev"))), subjects=subjects, sessions=sessions, timer=timer)
    if d.get("theme") in ("light", "dark"):
        out["theme"] = d["theme"]
    else:
        out.pop("theme", None)
    return out


def blank_data():
    return {"rev": 0, "version": VERSION, "subjects": [], "sessions": [], "timer": None}


def replace_file(temp, path):
    """os.replace, but a virus scanner or a file-syncing program that holds the file for a moment (on Windows) gets
    about a second to let go of it."""
    for wait in (0.02, 0.04, 0.08, 0.16, 0.32, 0.32, 0.32, None):
        try:
            return os.replace(temp, path)
        except PermissionError:
            if wait is None:
                raise
            time.sleep(wait)


class Store:
    """Reads and writes the data file. Every change is applied to what is on disk right now, so a change made
    by another window (or by a web edition) is never overwritten."""

    def __init__(self, path):
        self.path = Path(path)
        self.backups = self.path.parent / "study_backups"

    def stamp(self):
        try:
            info = self.path.stat()
            return info.st_mtime_ns, info.st_size
        except OSError:
            return None

    def load(self):
        if not self.path.exists():
            return blank_data()
        try:
            with open(self.path, encoding="utf-8") as handle:
                data = read_json(handle.read())
        except (OSError, ValueError) as error:
            raise DataError("%s: %s" % (self.path, error))
        if (not isinstance(data, dict) or not isinstance(data.get("rev"), int) or isinstance(data.get("rev"), bool)
                or not isinstance(data.get("subjects"), list) or not isinstance(data.get("sessions"), list)):
            raise DataError("%s is not a Study Log data file" % self.path)
        if is_number(data.get("version")) and data["version"] > VERSION:
            raise DataError("%s was written by a newer version of Study Log" % self.path)
        return normalize(data)

    def backup(self):
        """Once a day, keep a copy of the data as it was before that day's first change."""
        target = self.backups / ("%s-%s.json" % (self.path.stem, date.today().isoformat()))
        if not self.path.exists() or target.exists():
            return
        self.backups.mkdir(exist_ok=True)
        shutil.copyfile(self.path, target)
        for old in sorted(self.backups.glob(self.path.stem + "-????-??-??.json"))[:-KEEP_BACKUPS]:
            old.unlink()

    def write(self, data):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.backup()
        temp = self.path.with_suffix(".tmp")
        with open(temp, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=1)
            handle.flush()
            os.fsync(handle.fileno())
        replace_file(temp, self.path)

    def update(self, change):
        """Apply change(data) to the data on disk and save it. Returns the data and whatever change returned.
        A change that raises NoChange leaves the file alone."""
        current = self.load()  # raises if the file is damaged, so it is never overwritten
        try:
            outcome = change(current)
        except NoChange as stop:
            return self.load(), stop.args[0] if stop.args else None
        current["rev"] += 1
        self.write(current)
        return current, outcome

    def replace(self, imported):
        """Put imported data in place of everything, keeping the revision counter going."""
        def swap(current):
            keep = current["rev"]
            current.clear()
            current.update(imported, rev=keep)
        return self.update(swap)[0]


# ---------------------------------------------------------------------------------------------------------
# the chronometer
# ---------------------------------------------------------------------------------------------------------

def elapsed(timer, now):
    """Seconds on the chronometer. now is in seconds since 1970."""
    if not timer:
        return 0
    return timer["accumulated"] + (max(0, now - timer["startedAt"] / 1000.0) if timer["startedAt"] else 0)


def timer_start(data, subject_id, now):
    if data["timer"]:
        return False
    ms = int(now * 1000)
    known = any(x["id"] == subject_id for x in data["subjects"])
    data["timer"] = {"subjectId": subject_id if known else None, "accumulated": 0, "startedAt": ms, "firstStart": ms}
    return True


def timer_toggle(data, now):
    t = data["timer"]
    if not t:
        return False
    if t["startedAt"]:
        t["accumulated"] = elapsed(t, now)
        t["startedAt"] = None
    else:
        t["startedAt"] = int(now * 1000)
    return True


def timer_finish(data, seconds, expected_first_start=None):
    """Stop the chronometer. seconds = 0 discards. Returns the saved session, if there is one."""
    t = data["timer"]
    if not t or (expected_first_start is not None and t["firstStart"] != expected_first_start):
        return None
    saved = None
    if seconds >= 1:
        saved = {"id": uid(), "subjectId": t["subjectId"], "start": t["firstStart"], "seconds": seconds}
        if t.get("note"):
            saved["note"] = t["note"]
        data["sessions"].append(saved)
    data["timer"] = None
    return saved


# ---------------------------------------------------------------------------------------------------------
# what the data says: totals, planner and statistics (a port of the web editions' arithmetic)
# ---------------------------------------------------------------------------------------------------------

def total(rows):
    return sum(x["seconds"] for _, x in rows)


def matches(x, subject):
    return not subject or (not x["subjectId"] if subject == "none" else x["subjectId"] == subject)


def per_day(rows):
    out = {}
    for day, x in rows:
        out[day] = out.get(day, 0) + x["seconds"]
    return out


def streaks(rows, today):
    days = {day for day, _ in rows if day <= today}
    best = run = 0
    previous = None
    for day in sorted(days):
        run = run + 1 if previous and previous + timedelta(days=1) == day else 1
        best = max(best, run)
        previous = day
    current, day = 0, today if today in days else today - timedelta(days=1)
    while day in days:
        current += 1
        day -= timedelta(days=1)
    return {"current": current, "best": best}


def hourly(rows):
    """Spreads each session over the clock hours it covered: its first 1000 hours (six weeks), since a session that
    is longer (a chronometer left running for months) says nothing about the time of day anyway."""
    out = [0.0] * 24
    for _, x in rows:
        at, left, guard = x["start"], x["seconds"], 0
        while left > 0 and guard < 1000:
            guard += 1
            d = local_dt(at)
            part = min(left, 3600 - d.minute * 60 - d.second - d.microsecond / 1e6)
            out[d.hour] += part
            left -= part
            at += part * 1000
    return out


def periods(key, rows, first, today):
    """The bars of the main statistics chart: days for 7 and 30 days, months for the other two ranges."""
    if key in ("7d", "30d"):
        n = 7 if key == "7d" else 30
        days = per_day(rows)
        items = []
        for i in range(n):
            day = today + timedelta(days=i - n + 1)
            label = WEEKDAYS[day.weekday()][:3] if n == 7 else (
                "" if (n - 1 - i) % 5 else "%d %s" % (day.day, MONTHS[day.month - 1][:3]))
            items.append({"sec": days.get(day, 0), "name": "%s %d %s" % (WEEKDAYS[day.weekday()][:3], day.day,
                          MONTHS[day.month - 1][:3]), "label": label})
        return {"unit": "day", "items": items}
    sums = {}
    for day, x in rows:
        sums[(day.year, day.month)] = sums.get((day.year, day.month), 0) + x["seconds"]
    back = 11 if key == "12m" else max(5, (today.year - first.year) * 12 + today.month - first.month)
    every = -(-(back + 1) // 12)
    items = []
    for i in range(back + 1):
        day = add_months(today, i - back)
        if (back - i) % every:
            label = ""
        else:
            label = str(day.year) if day.month == 1 else MONTHS[day.month - 1][:3]
        items.append({"sec": sums.get((day.year, day.month), 0), "name": "%s %d" % (MONTHS[day.month - 1], day.year),
                      "label": label})
    return {"unit": "month", "items": items}


def heat_level(sec):
    return 0 if not sec else 1 if sec < 3600 else 2 if sec < 7200 else 3 if sec < 14400 else 4


def outlook(subject, rows, today):
    """Where one subject stands. The daily share is fixed each morning: what was still missing when the day
    began, spread evenly over the days left before the exam."""
    mine = [r for r in rows if r[1]["subjectId"] == subject["id"]]
    done = total(mine)
    done_today = total([r for r in mine if r[0] == today])
    exam = parse_day(subject["examDate"]) if subject["examDate"] else None
    days = (exam - today).days if exam else None
    planned = subject["goalHours"] * 3600 if subject["goalHours"] else None
    left = None if planned is None else max(0, planned - done)
    o = {"x": subject, "done": done, "days": days, "left": left, "perDay": None, "perWeek": None,
         "todayLeft": None, "score": 0}
    o["status"] = ("past" if days is not None and days < 0 else "done" if left == 0
                   else "incomplete" if planned is None or days is None else "active")
    if o["status"] == "active":
        missing = max(0, planned - (done - done_today))
        o["perDay"] = missing / max(1, days)
        o["perWeek"] = o["perDay"] * min(7, max(1, days))
        o["todayLeft"] = min(left, max(0, o["perDay"] - done_today))
        # more hours a day, a closer exam and a harder subject all raise the priority
        o["score"] = o["perDay"] / 3600 * DIFFICULTY[subject["difficulty"] or 2][1] * (1 + 7 / max(1, days))
    return o


def pace_of(o):
    """Hours a day still needed, counted as more for a hard subject and less for an easy one.
    Under 2 is on track, 4 or more is critical."""
    load = o["perDay"] / 3600 * (DIFFICULTY[o["x"]["difficulty"] or 2][1] / DIFFICULTY[2][1])
    return ("hot", "Critical pace") if load >= 4 else ("warm", "Intense pace") if load >= 2 else ("ok", "On track")


def is_open(o):
    return o["todayLeft"] is not None and o["todayLeft"] >= 60


def reason(o):
    when = ("The exam is today" if o["days"] == 0 else "The exam is tomorrow" if o["days"] == 1
            else "The exam is in %d days" % o["days"])
    how = (" and you marked it as hard" if o["x"]["difficulty"] == 3
           else " and you marked it as easy" if o["x"]["difficulty"] == 1 else "")
    return "%s%s. " % (when, how) + ("%s still to do today." % dur(o["todayLeft"]) if o["todayLeft"] >= 60
                                     else "%s still to do in total." % dur(o["left"]))


def plan(subjects, rows, today):
    """Every subject's outlook, plus the active ones in the order to study them."""
    everything = [outlook(x, rows, today) for x in subjects]
    active = sorted((o for o in everything if o["status"] == "active"),
                    key=lambda o: (not is_open(o), -o["score"]))
    return {"all": everything, "active": active}


def build_stats(rows, key, subject, today):
    """Everything the Statistics tab shows. rows are (day, session) pairs in the order of the file."""
    everything = [r for r in rows if matches(r[1], subject)]
    if not everything:
        return None
    first = min([today] + [day for day, _ in everything])
    month_start = add_months(today, -11)
    start = (today - timedelta(days=6) if key == "7d" else today - timedelta(days=29) if key == "30d"
             else month_start if key == "12m" else first)
    shown = [r for r in everything if start <= r[0] <= today]
    begin = first if first > start else start  # averages only count days since you began
    count = (today - begin).days + 1
    total_sec = total(shown)
    active_days = len({day for day, _ in shown})
    longest = max(shown, key=lambda r: r[1]["seconds"]) if shown else None

    change = None
    span = 7 if key == "7d" else 30 if key == "30d" else 0
    if span and first < start:
        earlier = total([r for r in everything if start - timedelta(days=span) <= r[0] < start])
        change = {"span": span, "diff": total_sec - earlier}

    series = periods(key, shown, first, today)
    ids = []
    for _, x in shown:
        if x["subjectId"] not in ids:
            ids.append(x["subjectId"])
    by_subject = sorted(({"id": i, "sec": total([r for r in shown if r[1]["subjectId"] == i])} for i in ids),
                        key=lambda e: -e["sec"])

    wd_sum, wd_count = [0.0] * 7, [0] * 7
    day = begin
    while day <= today:
        wd_count[day.weekday()] += 1
        day += timedelta(days=1)
    for d, x in shown:
        wd_sum[local_dt(x["start"]).weekday()] += x["seconds"]
    monday = monday_of(today)
    weekdays = [{"sec": wd_sum[i] / wd_count[i] if wd_count[i] else 0, "name": WEEKDAYS[i], "label": WEEKDAYS[i][:3]}
                for i in range(7)]
    hours = [{"sec": sec, "name": "%02d:00 to %02d:00" % (i, (i + 1) % 24), "label": "" if i % 6 else "%02d:00" % i}
             for i, sec in enumerate(hourly(shown))]

    days = per_day(everything)
    best = max(days.items(), key=lambda kv: kv[1]) if days else None
    record = max(everything, key=lambda r: r[1]["seconds"])
    return {"first": first, "start": start, "begin": begin, "count": count, "shown": shown, "total": total_sec,
            "active": active_days, "longest": longest, "change": change, "series": series, "by_subject": by_subject,
            "weekdays": weekdays, "hours": hours, "record": record, "best": best, "streaks": streaks(everything, today),
            "all_total": total(everything), "span": span, "monday": monday, "everything": everything}


# ---------------------------------------------------------------------------------------------------------
# colours
# ---------------------------------------------------------------------------------------------------------

BOLD, DIM, UNDER, REV = 1, 2, 4, 8


def rgb(c):
    return (c >> 16) & 255, (c >> 8) & 255, c & 255


def mix(a, b, t):
    """The colour a moved a fraction t of the way to b."""
    (r1, g1, b1), (r2, g2, b2) = rgb(a), rgb(b)
    return (int(r1 + (r2 - r1) * t + 0.5) << 16) | (int(g1 + (g2 - g1) * t + 0.5) << 8) | int(b1 + (b2 - b1) * t + 0.5)


def luminance(c):
    def lin(v):
        v /= 255.0
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = rgb(c)
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def contrast(a, b):
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


# the standard palette of a 16-colour terminal and the 6x6x6 cube of a 256-colour one
ANSI16 = [(0, 0, 0), (205, 0, 0), (0, 205, 0), (205, 205, 0), (0, 0, 238), (205, 0, 205), (0, 205, 205),
          (229, 229, 229), (127, 127, 127), (255, 0, 0), (0, 255, 0), (255, 255, 0), (92, 92, 255), (255, 0, 255),
          (0, 255, 255), (255, 255, 255)]
CUBE = (0, 95, 135, 175, 215, 255)


def distance(a, b):
    """Squared distance between two colours, weighted a little towards what the eye notices."""
    return 2 * (a[0] - b[0]) ** 2 + 4 * (a[1] - b[1]) ** 2 + 3 * (a[2] - b[2]) ** 2


def nearest16(c, count=16):
    target = rgb(c)
    return min(range(count), key=lambda i: distance(ANSI16[i], target))


def nearest256(c):
    target = rgb(c)
    cube = [min(range(6), key=lambda i: abs(CUBE[i] - v)) for v in target]
    best = (distance((CUBE[cube[0]], CUBE[cube[1]], CUBE[cube[2]]), target), 16 + 36 * cube[0] + 6 * cube[1] + cube[2])
    grey = min(range(24), key=lambda i: abs(8 + 10 * i - sum(target) / 3.0))
    if distance((8 + 10 * grey,) * 3, target) < best[0]:
        best = (0, 232 + grey)
    return best[1]


class Colours:
    """Turns colours and attributes into escape sequences for the terminal's colour depth:
    24 (true colour), 256, 16, or 0 (no colour at all: only bold and reverse video are used)."""

    def __init__(self, depth):
        self.depth = depth
        self.cache = {}

    def sgr(self, fg, bg, attrs):
        key = (fg, bg, attrs)
        out = self.cache.get(key)
        if out is None:
            codes = ["0"]
            if attrs & BOLD:
                codes.append("1")
            if attrs & DIM and not self.depth:
                codes.append("2")
            if attrs & UNDER:
                codes.append("4")
            if attrs & REV:
                codes.append("7")
            if self.depth:
                codes.extend(self.pair(fg, bg))
            out = self.cache[key] = "\x1b[" + ";".join(codes) + "m"
        return out

    def pair(self, fg, bg):
        if self.depth == 24:
            return (["38;2;%d;%d;%d" % rgb(fg)] if fg is not None else []) + (
                ["48;2;%d;%d;%d" % rgb(bg)] if bg is not None else [])
        if self.depth == 256:
            f = nearest256(fg) if fg is not None else None
            b = nearest256(bg) if bg is not None else None
            if f is not None and f == b:  # never let the text vanish into its background
                f = 231 if luminance(bg) < 0.4 else 16
            return (["38;5;%d" % f] if f is not None else []) + (["48;5;%d" % b] if b is not None else [])
        f = nearest16(fg) if fg is not None else None
        b = nearest16(bg, 8) if bg is not None else None
        if f is not None and b is not None and f == b:
            f = 15 if luminance(bg) < 0.4 else 0
        out = []
        if f is not None:
            out.append(str(30 + f if f < 8 else 82 + f))
        if b is not None:
            out.append(str(40 + b))
        return out


def detect_depth(choice="auto", env=None):
    """How many colours the terminal can show. choice: auto, 24, 256, 16 or 0."""
    env = os.environ if env is None else env
    if choice != "auto":
        return int(choice)
    if env.get("NO_COLOR"):
        return 0
    if env.get("COLORTERM", "").lower() in ("truecolor", "24bit") or env.get("WT_SESSION"):
        return 24
    if env.get("TERM_PROGRAM") in ("iTerm.app", "vscode", "WezTerm", "Hyper", "ghostty") or env.get("KONSOLE_VERSION"):
        return 24
    term = env.get("TERM", "")
    if term == "dumb":
        return 0
    if "direct" in term or "truecolor" in term:
        return 24
    if "256" in term:
        return 256
    if os.name == "nt":
        return 24  # Windows 10 and newer
    return 16 if term else 0


# ---------------------------------------------------------------------------------------------------------
# the screen buffer: a grid of cells that is drawn into, then sent to the terminal as the smallest change
# ---------------------------------------------------------------------------------------------------------

ZERO_WIDTH = {0x200b, 0x200c, 0x200d, 0x200e, 0x200f, 0x2060, 0xfe0e, 0xfe0f}


def char_width(ch):
    o = ord(ch)
    if o < 0x300:
        return 1 if o >= 32 and o != 127 else 0
    if o in ZERO_WIDTH or unicodedata.combining(ch):
        return 0
    return 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1


def clean(text):
    """Text from the data file with anything that could upset the terminal taken out."""
    return "".join(" " if c in "\t\r\n" else c for c in str(text) if c >= " " and c != "\x7f" and not 0x80 <= ord(c) < 0xa0)


def text_width(text):
    return sum(char_width(c) for c in text)


def clip(text, width, tail="..."):
    """text cut to fit width columns, with ... when something was cut off."""
    if width <= 0:
        return ""
    if text_width(text) <= width:
        return text
    keep = max(0, width - len(tail)) if width > len(tail) else 0
    out, used = "", 0
    for c in text:
        w = char_width(c)
        if used + w > keep:
            break
        out, used = out + c, used + w
    return out + (tail if width > len(tail) else "")[:width]


def fit(text, width, align="<"):
    """text clipped and padded to exactly width columns."""
    text = clip(text, width)
    gap = width - text_width(text)
    if align == ">":
        return " " * gap + text
    if align == "^":
        return " " * (gap // 2) + text + " " * (gap - gap // 2)
    return text + " " * gap


class Canvas:
    """A grid of cells. Every cell is (character, foreground, background, attributes). Drawing outside the
    grid is simply cut off. A colour of None means: keep whatever is already there."""

    def __init__(self, w, h, fg=None, bg=None, grow=False):
        self.w, self.h, self.grow = w, h, grow
        self.base = (" ", fg, bg, 0)
        self.rows = [[self.base] * w for _ in range(h)]

    def stretch(self, y):
        while self.h <= min(y, 4000):
            self.rows.append([self.base] * self.w)
            self.h += 1

    def unpair(self, row, x):
        """Overwriting half of a double-width character blanks the other half."""
        if row[x][0] == "":
            if x > 0:
                row[x - 1] = (" ",) + row[x - 1][1:]
        elif x + 1 < self.w and row[x + 1][0] == "":
            row[x + 1] = (" ",) + row[x + 1][1:]

    def put(self, x, y, text, fg=None, bg=None, attrs=0):
        """Draw text starting at column x of row y. Returns how many columns it took."""
        if y < 0 or x >= self.w:
            return text_width(text)
        if y >= self.h and self.grow:
            self.stretch(y)
        if y >= self.h:
            return text_width(text)
        row, start = self.rows[y], x
        for ch in text:
            cw = char_width(ch)
            if cw == 0:
                if 0 < x <= self.w and row[x - 1][0] != "":
                    old = row[x - 1]
                    row[x - 1] = (old[0] + ch,) + old[1:]
                continue
            if x >= self.w:
                x += cw
                continue
            if x < 0 or (cw == 2 and x + 1 >= self.w):
                if cw == 2 and x + 1 == self.w and x >= 0:  # no room for the second half
                    self.unpair(row, x)
                    old = row[x]
                    row[x] = (" ", fg if fg is not None else old[1], bg if bg is not None else old[2], attrs)
                x += cw
                continue
            old = row[x]
            style = (fg if fg is not None else old[1], bg if bg is not None else old[2], attrs)
            self.unpair(row, x)
            if cw == 2:
                self.unpair(row, x + 1)
            row[x] = (ch,) + style
            if cw == 2:
                row[x + 1] = ("",) + style
            x += cw
        return x - start

    def fill(self, x, y, w, h, bg=None, fg=None, ch=" ", attrs=0):
        for yy in range(max(0, y), y + h):
            self.put(x, yy, ch * w, fg, bg, attrs) if x >= 0 else self.put(0, yy, ch * (w + x), fg, bg, attrs)

    def recolour(self, x, y, w, h, fg=None, bg=None, attrs=None):
        """Change the colours (and optionally the attributes) of a block of cells, keeping the characters."""
        for yy in range(max(0, y), min(self.h, y + h)):
            row = self.rows[yy]
            for xx in range(max(0, x), min(self.w, x + w)):
                c = row[xx]
                row[xx] = (c[0], fg if fg is not None else c[1], bg if bg is not None else c[2],
                           c[3] if attrs is None else attrs)

    def hline(self, x, y, w, ch="\u2500", fg=None, bg=None):
        self.put(x, y, ch * w, fg, bg)

    def vline(self, x, y, h, ch="\u2502", fg=None, bg=None):
        for yy in range(y, y + h):
            self.put(x, yy, ch, fg, bg)

    def box(self, x, y, w, h, fg=None, bg=None, double=False, title="", title_fg=None, attrs=0):
        """A frame. The title sits in the top edge."""
        if w < 2 or h < 2:
            return
        tl, tr, bl, br, hz, vt = "\u2554\u2557\u255a\u255d\u2550\u2551" if double else "\u250c\u2510\u2514\u2518\u2500\u2502"
        self.put(x, y, tl + hz * (w - 2) + tr, fg, bg, attrs)
        self.put(x, y + h - 1, bl + hz * (w - 2) + br, fg, bg, attrs)
        for yy in range(y + 1, y + h - 1):
            self.put(x, yy, vt, fg, bg, attrs)
            self.put(x + w - 1, yy, vt, fg, bg, attrs)
        if title and w > 6:
            label = " %s " % clip(title, w - 6)
            self.put(x + 2, y, label, title_fg if title_fg is not None else fg, bg, attrs | BOLD)

    def blit(self, src, x, y, sx=0, sy=0, w=None, h=None):
        """Copy a block of another canvas onto this one."""
        w = src.w - sx if w is None else w
        h = src.h - sy if h is None else h
        for j in range(h):
            yy = y + j
            if yy < 0 or yy >= self.h or sy + j >= src.h:
                continue
            row = src.rows[sy + j]
            for i in range(w):
                xx = x + i
                if 0 <= xx < self.w and sx + i < src.w:
                    cell = row[sx + i]
                    if cell[0] == "" and i == 0:
                        cell = (" ",) + cell[1:]
                    self.unpair(self.rows[yy], xx)
                    self.rows[yy][xx] = cell

    def dim(self, amount=0.55):
        """Make everything on the grid fainter, as behind a dialog: colours move towards their background and the
        dim attribute is set (a terminal without colours shows that one instead)."""
        for row in self.rows:
            for i, (ch, fg, bg, attrs) in enumerate(row):
                row[i] = (ch, mix(fg, bg, amount) if fg is not None and bg is not None else fg, bg, attrs | DIM)

    def lines(self):
        """The characters on the grid, one string per row (for tests and for plain output)."""
        return ["".join(c[0] for c in row).rstrip() for row in self.rows]


ASCII_FALLBACK = str.maketrans({
    "\u2500": "-", "\u2502": "|", "\u250c": "+", "\u2510": "+", "\u2514": "+", "\u2518": "+", "\u251c": "+",
    "\u2524": "+", "\u252c": "+", "\u2534": "+", "\u253c": "+", "\u2550": "=", "\u2551": "|", "\u2554": "+",
    "\u2557": "+", "\u255a": "+", "\u255d": "+", "\u2560": "+", "\u2563": "+", "\u2566": "+", "\u2569": "+",
    "\u256c": "+", "\u2564": "+", "\u2567": "+", "\u2588": "#", "\u2580": "'", "\u2584": "_", "\u258c": "[",
    "\u2590": "]", "\u2591": ".", "\u2592": ":", "\u2593": "%", "\u25cf": "*", "\u25cb": "o", "\u25a0": "#",
    "\u25a1": "o", "\u25ba": ">", "\u25c4": "<", "\u25b2": "^", "\u25bc": "v", "\u2191": "^", "\u2193": "v",
    "\u2190": "<", "\u2192": ">", "\u00b7": ".", "\u2022": "*", "\u2022": "*", "\u00d7": "x", "\u2026": "~"})


class Screen:
    """What the terminal is showing. Drawing a new canvas sends only the rows that differ."""

    def __init__(self, colours, ascii_only=False):
        self.colours = colours
        self.ascii_only = ascii_only
        self.shown = None

    def forget(self):
        self.shown = None

    @staticmethod
    def plain(ch):
        """One cell in ASCII, taking the same number of columns as before (so nothing after it moves)."""
        base = ch[0].translate(ASCII_FALLBACK)
        return base if base.isascii() else "?" * char_width(ch[0])

    def run(self, row, a, b):
        out, last = [], None
        for x in range(a, b + 1):
            ch, fg, bg, attrs = row[x]
            if ch == "":
                continue
            if self.ascii_only:
                ch = self.plain(ch)
            if (fg, bg, attrs) != last:
                last = (fg, bg, attrs)
                out.append(self.colours.sgr(fg, bg, attrs))
            out.append(ch)
        return "".join(out)

    def draw(self, canvas):
        """The escape sequences that turn what is on the terminal into canvas. Empty if nothing changed."""
        full = self.shown is None or len(self.shown) != canvas.h or len(self.shown[0]) != canvas.w
        out = ["\x1b[0m\x1b[2J"] if full else []
        for y, row in enumerate(canvas.rows):
            old = None if full else self.shown[y]
            if old is not None and old == row:
                continue
            a, b = 0, canvas.w - 1
            if old is not None:
                while a <= b and old[a] == row[a]:
                    a += 1
                while b >= a and old[b] == row[b]:
                    b -= 1
                if a > 0 and row[a][0] == "":
                    a -= 1
                if b + 1 < canvas.w and row[b + 1][0] == "":
                    b += 1
            out.append("\x1b[%d;%dH" % (y + 1, a + 1))
            out.append(self.run(row, a, b))
        self.shown = [list(r) for r in canvas.rows]
        if not out:
            return ""
        text = "".join(out) + "\x1b[0m"
        return text


# ---------------------------------------------------------------------------------------------------------
# the keyboard and the terminal itself
# ---------------------------------------------------------------------------------------------------------

CTRL_KEYS = {"\r": "enter", "\n": "enter", "\t": "tab", "\x7f": "bs", "\x08": "bs", "\x03": "ctrl-c", "\x13": "ctrl-s",
             "\x15": "ctrl-u", "\x01": "ctrl-a", "\x05": "ctrl-e", "\x0c": "ctrl-l", "\x1b": "esc", "\x04": "ctrl-d",
             "\x0b": "ctrl-k", "\x17": "ctrl-w"}
CSI_NAMES = {"A": "up", "B": "down", "C": "right", "D": "left", "H": "home", "F": "end", "Z": "btab", "P": "f1",
             "Q": "f2", "R": "f3", "S": "f4"}
TILDE_NAMES = {"1": "home", "7": "home", "4": "end", "8": "end", "2": "ins", "3": "del", "5": "pgup", "6": "pgdn",
               "11": "f1", "12": "f2", "13": "f3", "14": "f4", "15": "f5"}
WINDOWS_KEYS = {"H": "up", "P": "down", "K": "left", "M": "right", "G": "home", "O": "end", "I": "pgup", "Q": "pgdn",
                "S": "del", "R": "ins", ";": "f1", "\x0f": "btab"}


def parse_keys(buf, flush=False):
    """Turn raw terminal bytes into key names. Returns (keys, the bytes that are not a whole key yet).
    A lone Escape is only reported once flush is true (nothing else arrived right after it)."""
    keys, i, n = [], 0, len(buf)
    while i < n:
        b = buf[i]
        if b == 0x1b:
            if i + 1 >= n:
                if not flush:
                    break
                keys.append("esc")
                i += 1
                continue
            if buf[i + 1] in (0x5b, 0x4f):  # ESC [ ... or ESC O ...
                j = i + 2
                while j < n and not 0x40 <= buf[j] <= 0x7e:
                    j += 1
                if j >= n:
                    if not flush:
                        break
                    keys.append("esc")
                    i += 1
                    continue
                seq = buf[i + 2:j + 1].decode("ascii", "replace")
                final, params = seq[-1], seq[:-1]
                if final == "~":
                    name = TILDE_NAMES.get(params.split(";")[0])
                elif final in "ABCDHFZ" or (final in "PQRS" and buf[i + 1] == 0x4f):
                    name = CSI_NAMES[final]
                else:
                    name = None
                if name:
                    keys.append(name)
                i = j + 1
                continue
            keys.append("esc")  # Escape followed by a letter (Alt+letter): treat the Escape on its own
            i += 1
            continue
        if b < 0x80:
            ch = chr(b)
            keys.append(CTRL_KEYS.get(ch, ch) if b < 32 or b == 127 else ch)
            i += 1
            continue
        size = 2 if b >= 0xc0 and b < 0xe0 else 3 if 0xe0 <= b < 0xf0 else 4 if 0xf0 <= b < 0xf8 else 1
        if i + size > n:
            if not flush:
                break
            i = n
            continue
        try:
            keys.append(buf[i:i + size].decode("utf-8"))
        except UnicodeDecodeError:
            pass
        i += size
    return keys, buf[i:]


class TerminalError(Exception):
    pass


class Terminal:
    """Full-screen mode: its own screen, no cursor, raw keys. Everything is put back as it was on exit."""

    def __init__(self):
        self.windows = os.name == "nt"
        self.pending = b""
        self.saved = None
        self.kernel = None

    # -- size and output
    def size(self):
        try:
            cols, rows = os.get_terminal_size(sys.__stdout__.fileno())
        except (OSError, ValueError, AttributeError):
            cols, rows = shutil.get_terminal_size((80, 24))
        return cols, rows

    def write(self, text):
        sys.stdout.write(text)
        sys.stdout.flush()

    # -- setup and teardown
    def __enter__(self):
        if not (sys.stdin and sys.stdout and sys.stdin.isatty() and sys.stdout.isatty()):
            raise TerminalError("Study Log needs a real terminal window. Start it from a command prompt, "
                                "PowerShell or Terminal window.")
        try:
            sys.stdout.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
        if self.windows:
            import ctypes
            from ctypes import wintypes
            kernel = self.kernel = ctypes.windll.kernel32
            kernel.GetStdHandle.restype = wintypes.HANDLE
            kernel.GetConsoleMode.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
            kernel.SetConsoleMode.argtypes = [wintypes.HANDLE, wintypes.DWORD]
            self.handle = kernel.GetStdHandle(-11)
            mode = wintypes.DWORD()
            if not kernel.GetConsoleMode(self.handle, ctypes.byref(mode)):
                raise TerminalError("This window is not a console that Study Log can draw in.")
            self.saved = mode.value
            if not kernel.SetConsoleMode(self.handle, mode.value | 0x0005):  # processed output + virtual terminal
                raise TerminalError("This console cannot show colours. Study Log needs Windows 10 or newer, "
                                    "ideally in Windows Terminal.")
        else:
            import termios
            self.fd = sys.stdin.fileno()
            self.saved = termios.tcgetattr(self.fd)
            raw = termios.tcgetattr(self.fd)
            raw[0] &= ~(termios.IXON | termios.ICRNL | termios.INLCR | termios.IGNCR | termios.ISTRIP | termios.BRKINT)
            raw[3] &= ~(termios.ECHO | termios.ICANON | termios.ISIG | termios.IEXTEN)
            raw[6][termios.VMIN] = 1
            raw[6][termios.VTIME] = 0
            termios.tcsetattr(self.fd, termios.TCSADRAIN, raw)
        self.write("\x1b[?1049h\x1b[?25l\x1b[?7l\x1b[0m\x1b[2J")
        return self

    def __exit__(self, *error):
        try:
            self.write("\x1b[0m\x1b[?7h\x1b[?25h\x1b[?1049l")
        finally:
            if self.windows:
                if self.saved is not None:
                    self.kernel.SetConsoleMode(self.handle, self.saved)
            elif self.saved is not None:
                import termios
                termios.tcflush(self.fd, termios.TCIFLUSH)
                termios.tcsetattr(self.fd, termios.TCSADRAIN, self.saved)
        return False

    def title(self, text):
        self.write("\x1b]0;%s\x07" % clean(text))

    # -- keys
    def read_keys(self, timeout):
        """Wait up to timeout seconds for keys. Returns a list of key names (maybe empty)."""
        if self.windows:
            import msvcrt
            end, keys = time.time() + timeout, []
            while True:
                while msvcrt.kbhit():
                    ch = msvcrt.getwch()
                    if ch in ("\x00", "\xe0"):
                        keys.append(WINDOWS_KEYS.get(msvcrt.getwch(), "?"))
                    else:
                        keys.append(CTRL_KEYS.get(ch, ch) if ch < " " or ch == "\x7f" else ch)
                if keys or time.time() >= end:
                    return keys
                time.sleep(0.02)
        import select
        ready = select.select([self.fd], [], [], timeout)[0]
        if ready:
            data = os.read(self.fd, 4096)
            if not data:
                return ["ctrl-c"]  # the terminal went away
            self.pending += data
        keys, self.pending = parse_keys(self.pending)
        if self.pending:  # a lone Escape, or a key sequence that is still arriving: give it a moment
            if select.select([self.fd], [], [], 0.04)[0]:
                self.pending += os.read(self.fd, 4096)
            more, self.pending = parse_keys(self.pending, flush=True)
            keys += more
        return keys


# ---------------------------------------------------------------------------------------------------------
# the look: light text and a little colour on a pure black screen, like a console window (colours are 0xRRGGBB)
# ---------------------------------------------------------------------------------------------------------

class Theme:
    def __init__(self, name, **colours):
        self.name = name
        self.__dict__.update(colours)

    def subject(self, index):
        return self.palette[index % 8] if index is not None else self.none


THEME = Theme(
    "black",
    bg=0x000000,        # the whole screen
    text=0xe6e6e6,      # normal text
    title=0xffffff,     # panel titles and headings (they are also bold)
    soft=0xa8a8a8,      # captions and labels
    faint=0x5e5e5e,     # empty bars, rules and dots
    line=0x707070,      # the thin frames
    accent=0xffb000,    # amber: keys, the current tab, the chronometer when it is paused
    sel=0x262626,       # the background of the row you are on
    ghost=0x222222,     # the segments of the digits that are switched off
    ok=0x7fe0a8, warn=0xffcf5a, hot=0xff9c94,           # the pace labels ...
    ok_bg=0x0c2a1b, warn_bg=0x2b2205, hot_bg=0x3a100f,  # ... and what they sit on
    chart=0x3fa66b,     # green: the chronometer while it runs, and bars that belong to no subject
    none=0x8a8a8a,      # a session without a subject
    heat=[0x1c1c1c, 0x2f8a58, 0x37a068, 0x4fc080, 0xa8f0c6],
    palette=[0x4a8fd6, 0xd9742f, 0x1aa38c, 0xbd8a10, 0xd4649c, 0x4f9e38, 0x8f78d6, 0xda585c])


def _sixteen():
    """The same look for a terminal with 16 colours: it cannot show subtle greys or tints, so the subjects get eight
    colours it really has, the pace labels lose their tint and the row you are on is marked by its bar alone."""
    colours = {k: v for k, v in vars(THEME).items() if k != "name"}
    colours.update(ok=0x00ff00, warn=0xffff00, hot=0xff0000, ok_bg=0x000000, warn_bg=0x000000, hot_bg=0x000000,
                   sel=0x000000, chart=0x00cd00, heat=[0x7f7f7f, 0x00cd00, 0x00cd00, 0x00ff00, 0x00ff00],
                   palette=[0x5c5cff, 0xcdcd00, 0x00cdcd, 0xffff00, 0xff00ff, 0x00ff00, 0xcd00cd, 0xff0000])
    return Theme("black16", **colours)


THEME16 = _sixteen()


def theme_for(depth):
    return THEME16 if depth == 16 else THEME


# ---------------------------------------------------------------------------------------------------------
# big digits in the style of a seven-segment display
# ---------------------------------------------------------------------------------------------------------

# How thick the strokes of the digits are, as a percentage of the height of a digit. 8 is light, 11 is medium,
# 14 is bold. The digits always grow to fill the room, and their strokes grow with them.
DIGIT_WEIGHT = 11
MIN_DIGIT_ROWS, MAX_DIGIT_ROWS = 5, 25
SEGMENTS = {"0": "abcdef", "1": "bc", "2": "abged", "3": "abgcd", "4": "fgbc", "5": "afgcd", "6": "afgedc",
            "7": "abc", "8": "abcdefg", "9": "abcdfg"}
FULL = "\u2588"
# A digit is drawn with half blocks, so a "pixel" is one column wide and half a row tall: about square, because a
# character is about twice as tall as it is wide. A digit that is size rows tall has 2 * size pixel rows.
#      a
#    f   b
#      g
#    e   c
#      d


def digit_width(size):
    """Columns of one digit that is size rows tall."""
    return int(half_up(size * 1.1))


def stroke(size):
    """Thickness of the segments in pixels: a pixel is a column wide, so this is also the number of columns."""
    return max(2, int(half_up(DIGIT_WEIGHT / 100.0 * 2 * size)))


def digit_gap(size):
    return 1 + (size >= 9) + (size >= 19)


def colon_width(size):
    return stroke(size)


def clock_width(size, text="00:00:00"):
    """Columns taken by a readout like 01:25:09 in digits that are size rows tall."""
    parts = [colon_width(size) if c == ":" else digit_width(size) for c in text]
    return sum(parts) + digit_gap(size) * (len(text) - 1)


def digit_pixels(ch, size, lit_only=True):
    """One digit or colon as rows of booleans, two for every row of text. With lit_only False every segment
    is on: that is the unlit display behind the digit."""
    h, t = 2 * size, stroke(size)
    if ch == ":":
        grid = [[False] * t for _ in range(h)]
        for top in (h // 4 - t // 2, 3 * h // 4 - t // 2):
            for r in range(top, top + t):
                grid[r] = [True] * t
        return grid
    w = digit_width(size)
    mid = (h - t) // 2  # where the middle bar starts
    grid = [[False] * w for _ in range(h)]
    on = SEGMENTS.get(ch, "") if lit_only else "abcdefg"

    def paint(c0, c1, r0, r1):
        for r in range(r0, r1):
            for c in range(c0, c1):
                grid[r][c] = True
    if "a" in on:
        paint(1, w - 1, 0, t)
    if "g" in on:
        paint(1, w - 1, mid, mid + t)
    if "d" in on:
        paint(1, w - 1, h - t, h)
    if "f" in on:
        paint(0, t, t, mid)
    if "b" in on:
        paint(w - t, w, t, mid)
    if "e" in on:
        paint(0, t, mid + t, h - t)
    if "c" in on:
        paint(w - t, w, mid + t, h - t)
    return grid


def pixel_cell(canvas, x, y, top, low, colours, bg=None):
    """Put the character that shows two pixels, one above the other. Each is 0 (off), 1 (lit) or 2 (unlit); the
    colours say how to draw 1 and 2. An unlit half is always the background, so backgrounds stay grey."""
    if not top and not low:
        return
    if top == low:
        canvas.put(x, y, FULL, colours[top], bg)
    elif not low:
        canvas.put(x, y, "\u2580", colours[top], bg)
    elif not top:
        canvas.put(x, y, "\u2584", colours[low], bg)
    else:  # one half lit and the other one not
        canvas.put(x, y, "\u2580" if top == 1 else "\u2584", colours[1], colours[2])


def glyph(ch, size, lit_only=True):
    """The rows of text of one digit or colon, made of full and half blocks (for the tests and plain output)."""
    pixels = digit_pixels(ch, size, lit_only)
    shapes = {(False, False): " ", (True, False): "\u2580", (False, True): "\u2584", (True, True): FULL}
    return ["".join(shapes[(pixels[2 * r][c], pixels[2 * r + 1][c])] for c in range(len(pixels[0]))) for r in range(size)]


def draw_clock(canvas, x, y, text, size, fg, ghost=None, bg=None):
    """A big readout. The segments that are off are drawn faintly in ghost, like on a real display."""
    colours = {1: fg, 2: ghost}
    for ch in text:
        lit = digit_pixels(ch, size)
        back = digit_pixels(ch, size, lit_only=False) if ghost is not None and ch != ":" else None
        w = len(lit[0])
        for r in range(size):
            for c in range(w):
                pair = []
                for row in (2 * r, 2 * r + 1):
                    pair.append(1 if lit[row][c] else 2 if back and back[row][c] else 0)
                pixel_cell(canvas, x + c, y + r, pair[0], pair[1], colours, bg)
        x += w + digit_gap(size)


# ---------------------------------------------------------------------------------------------------------
# a stopwatch drawn with single thin lines (its outline shows the state, its hand goes once round in an hour)
# ---------------------------------------------------------------------------------------------------------

def stopwatch_width(rows):
    """A character is about twice as tall as it is wide, so 2 * rows - 1 columns look as wide as rows rows are tall."""
    return 2 * rows - 1


# the thin line character that joins a cell to two of its neighbours (Left, Right, Up, Down)
JOIN = {frozenset("LR"): "\u2500", frozenset("UD"): "\u2502", frozenset("LU"): "\u2518",
        frozenset("LD"): "\u2510", frozenset("RU"): "\u2514", frozenset("RD"): "\u250c"}
OPPOSITE = {"L": "R", "R": "L", "U": "D", "D": "U"}


def hand_cells(rows, seconds):
    """The hand as [(across, down, character)], counted from the middle of the stopwatch. It is a thin staircase of
    line characters that points to the time on the chronometer, and it takes an hour to go once round: 0:00 is 12,
    0:15 is 3, 0:30 is 6 and 0:45 is 9. A step walks along the grid, one cell sideways or one cell up or down,
    whichever keeps it closest to the straight line. Where the hand points to 12, 3, 6 or 9 it is one straight line."""
    reach = min((stopwatch_width(rows) - 2) / 2.0, rows - 2.0) - 2.5  # in pixels: a column is 1 wide, a row is 2 tall
    angle = math.radians(int(seconds) % 3600 * 0.1)
    # rounded to a billionth, so that the shape does not depend on the last digit of the sine of this computer
    across = math.floor(reach * math.sin(angle) * 1e9 + 0.5) / 1e9  # in columns
    down = math.floor(-reach * math.cos(angle) / 2.0 * 1e9 + 0.5) / 1e9  # in rows
    ax, ay = abs(across), abs(down)
    sideways, vertical, moves = 0, 0, []
    for _ in range(int(ax + 0.5) + int(ay + 0.5)):
        if ay < 1e-9 or (ax > 1e-9 and (sideways + 0.5) / ax < (vertical + 0.5) / ay):
            sideways += 1
            moves.append("R" if across > 0 else "L")
        else:
            vertical += 1
            moves.append("D" if down > 0 else "U")
    cells, dx, dy = [], 0, 0
    for i, move in enumerate(moves):
        dx += (move == "R") - (move == "L")
        dy += (move == "D") - (move == "U")
        ahead = moves[i + 1] if i + 1 < len(moves) else move
        cells.append((dx, dy, JOIN[frozenset((OPPOSITE[move], ahead))]))
    return cells


def draw_stopwatch(canvas, x, y, rows, outline, hand, seconds=0):
    """A square stopwatch: a thin frame, a mark in the middle of each side, one hand that points to the time on the
    chronometer (it goes once round in an hour and rests at 12 when the time is 0) and a dot in the centre. rows is
    odd (so that there is a middle row). Returns (columns, rows) it took."""
    rows -= 1 - rows % 2
    width = stopwatch_width(rows)
    mid_x, mid_y = width // 2, rows // 2
    canvas.put(x, y, "\u250c" + "\u2500" * (width - 2) + "\u2510", outline)
    canvas.put(x, y + rows - 1, "\u2514" + "\u2500" * (width - 2) + "\u2518", outline)
    canvas.vline(x, y + 1, rows - 2, "\u2502", outline)
    canvas.vline(x + width - 1, y + 1, rows - 2, "\u2502", outline)
    canvas.put(x + mid_x, y, "\u252c", outline)
    canvas.put(x + mid_x, y + rows - 1, "\u2534", outline)
    canvas.put(x, y + mid_y, "\u251c", outline)
    canvas.put(x + width - 1, y + mid_y, "\u2524", outline)
    for dx, dy, ch in hand_cells(rows, seconds):
        canvas.put(x + mid_x + dx, y + mid_y + dy, ch, hand)
    canvas.put(x + mid_x, y + mid_y, "\u25cf", hand)
    return width, rows


# ---------------------------------------------------------------------------------------------------------
# small pieces: meters, bars, charts
# ---------------------------------------------------------------------------------------------------------

LEVEL_GLYPHS = ["\u00b7", "\u2591", "\u2592", "\u2593", "\u2588"]


def meter(canvas, x, y, w, fraction, fg, track):
    """A horizontal bar. The unfilled part is shown as light shading."""
    if w <= 0:
        return
    halves = int(half_up(max(0.0, min(1.0, fraction)) * w * 2))
    full, half = halves // 2, halves % 2
    canvas.put(x, y, "\u2591" * w, track)
    canvas.put(x, y, FULL * full, fg)
    if half and full < w:
        canvas.put(x + full, y, "\u258c", fg, None)


def axis_label(v):
    """0, 15m, 30m, 1h, 1.5h, 2h ... the same labels the web edition puts on its scale."""
    return "0" if not v else "%dm" % (v // 60) if v < 3600 else "%gh" % (v / 3600.0)


def chart_scale(biggest):
    """The step between the lines of the scale, and the top of the scale. A file edited by hand can hold any length:
    past a million years the scale stops (the bars are cut at the top), and its steps grow so that there are at most
    40 lines."""
    biggest = min(biggest, 1e15)
    steps = [900, 1800, 3600, 7200, 18000, 36000, 72000, 180000, 360000, 720000]
    step = next((v for v in steps if biggest / v <= 4), 1800000)
    while biggest / step > 40:
        step *= 10
    return step, max(2, math.ceil(biggest / step)) * step


def bar_chart(canvas, x, y, w, h, items, theme, colour=None, values=False):
    """Vertical bars of study time with a scale on the left and labels underneath.
    Occupies w columns and h rows in total (scale and labels included). Returns the rows left for the bars."""
    items = list(items)
    plot = h - 2  # the labels take the last row, the baseline the one before
    if plot < 3 or w < 12 or not items:
        return 0
    step, top = chart_scale(max([0] + [i["sec"] for i in items]))
    aw = 5
    room = w - aw
    if len(items) > room:
        items = items[-room:]
    slot = room // len(items)
    gap = 1 if slot >= 3 else 0
    bw = min(slot - gap, 10 if len(items) <= 12 else 4 if len(items) <= 31 else 99)
    bw = max(1, bw)
    left = x + aw + (room - slot * len(items)) // 2
    span = slot * len(items)
    canvas.vline(x + aw - 1, y, plot, "\u2502", theme.faint)  # the scale: a line with ticks and labels
    canvas.put(x + aw - 1, y + plot, "\u2514" + "\u2500" * room, theme.faint)
    canvas.put(x, y + plot, "0".rjust(aw - 2), theme.soft)
    for v in range(step, top + 1, step):
        row = y + plot - half_up(v / float(top) * plot)
        canvas.put(left, row, "\u00b7" * span, theme.faint)
        canvas.put(x, row, axis_label(v).rjust(aw - 2), theme.soft)
        canvas.put(x + aw - 1, row, "\u2524", theme.faint)
    ink = theme.chart if colour is None else colour
    centre_end = -99
    for i, item in enumerate(items):
        bx = left + i * slot + (slot - bw) // 2
        level = half_up(min(item["sec"], top) / float(top) * plot * 2)
        if item["sec"] > 0:
            level = max(1, level)
        for r in range(level // 2):
            canvas.put(bx, y + plot - 1 - r, FULL * bw, ink)
        if level % 2:
            canvas.put(bx, y + plot - 1 - level // 2, "\u2584" * bw, ink)
        if values and slot >= 8 and item["sec"] > 0:
            text = dur(item["sec"])
            above = y + plot - 1 - (level + 1) // 2
            canvas.put(left + i * slot + (slot - len(text)) // 2, max(y, above), text, theme.text)
        label = item["label"]
        if label and slot < len(label) + 1 and len(items) <= 12:
            label = label[:max(1, slot - 1)]  # narrow bars: Mon becomes M
        if label:
            lx = left + i * slot + (slot - len(label)) // 2
            lx = max(x + aw, min(lx, x + w - len(label)))
            if lx > centre_end:
                canvas.put(lx, y + plot + 1, label, theme.soft)
                centre_end = lx + len(label)
    return plot


# ---------------------------------------------------------------------------------------------------------
# drawing helpers shared by the tabs
# ---------------------------------------------------------------------------------------------------------

class Page:
    """What a tab drew: a canvas (as tall as its content) and the rows that should stay in view."""

    def __init__(self, canvas, focus=None):
        self.canvas = canvas
        self.focus = focus


def wrap(text, width):
    """text broken into lines of at most width columns (at least one line)."""
    lines, line = [], ""
    for word in clean(text).split(" "):
        if line and text_width(line) + 1 + text_width(word) > width:
            lines.append(line)
            line = ""
        line = word if not line else line + " " + word
    lines.append(line)
    return [clip(x, width) for x in lines] if width > 0 else [""]


def panel(cv, x, y, w, h, th, title="", edge=None, double=False):
    """A thin frame that clears what is behind it. Content goes at (x + 2, y + 1), w - 4 columns wide."""
    cv.fill(x, y, w, h, bg=th.bg)
    cv.box(x, y, w, h, fg=th.line if edge is None else edge, bg=th.bg, double=double, title=title, title_fg=th.title)


def press(cv, x, y, key, rest, th):
    """A quiet hint such as "Press Space to start." with the key in the accent colour. Returns its width."""
    cv.put(x, y, "Press ", th.soft)
    cv.put(x + 6, y, key, th.accent, attrs=BOLD)
    cv.put(x + 6 + text_width(key), y, " " + rest, th.soft)
    return press_width(key, rest)


def press_width(key, rest):
    return 6 + text_width(key) + 1 + text_width(rest)


def tab_label(cv, x, y, text, active, th):
    """The name of a tab or period: the current one is amber, bold and underlined, the others are grey."""
    if active:
        cv.put(x, y, text, th.accent, attrs=BOLD | UNDER)
    else:
        cv.put(x, y, text, th.soft)


def pill(cv, x, y, text, kind, th):
    """The pace label: coloured by how hard the pace is, and always spelled out."""
    bg = {"ok": th.ok_bg, "warm": th.warn_bg, "hot": th.hot_bg}[kind]
    fg = {"ok": th.ok, "warm": th.warn, "hot": th.hot}[kind]
    cv.put(x, y, " %s " % text, fg, bg, BOLD)
    return len(text) + 2


def value_line(cv, x, y, w, name, value, th, strong=True):
    """name on the left in soft text, value on the right."""
    cv.put(x, y, clip(name, w), th.soft)
    shown = clip(value, max(0, w - text_width(name) - 1))
    cv.put(x + w - text_width(shown), y, shown, th.text, attrs=BOLD if strong else 0)


def column_spans(width, parts, gap=1):
    """(x, width) of each of parts equal columns that together fill width."""
    room = width - gap * (parts - 1)
    each, extra = divmod(room, parts)
    spans, x = [], 0
    for i in range(parts):
        size = each + (1 if i < extra else 0)
        spans.append((x, size))
        x += size + gap
    return spans


# ---------------------------------------------------------------------------------------------------------
# the chronometer tab
# ---------------------------------------------------------------------------------------------------------

def timer_state(timer):
    return "ready" if not timer else "running" if timer["startedAt"] else "paused"


def lamp_colour(state, th):
    return {"ready": th.faint, "running": th.chart, "paused": th.accent}[state]


def display_rows(size):
    """Rows the readout takes: the digits, a blank row and the names of the units."""
    return size + 2


def case_height(size, with_summary):
    """Rows the case needs: frame, title, display, subject and message with a blank row between (and a summary)."""
    return 2 + 1 + 1 + display_rows(size) + 1 + 1 + 1 + 1 + (2 if with_summary else 0)


def pick_size(text, w, h, with_summary):
    """The height in rows of the biggest digits that fit a case w columns wide and h rows tall."""
    for rows in range(MAX_DIGIT_ROWS, MIN_DIGIT_ROWS, -1):
        if clock_width(rows, text) + 8 <= w and case_height(rows, with_summary) <= h:
            return rows
    return MIN_DIGIT_ROWS


def draw_case(app, cv, x, y, w, h, with_summary, size=None):
    th = app.theme
    timer = app.data["timer"]
    state = timer_state(timer)
    now_text = clock_text(app.elapsed())
    if size is None:
        size = pick_size(now_text, w, h, with_summary)
    panel(cv, x, y, w, h, th, edge=lamp_colour(state, th) if state != "ready" else th.line)
    # the rows, top to bottom: title, display, subject, message and summary; spare rows go around the display
    blocks = [1, display_rows(size), 1, 1] + ([1] if with_summary else [])
    gaps = [1, 1, 1, 1][:len(blocks) - 1]
    slack = max(0, h - 2 - sum(blocks) - sum(gaps))
    gaps[0] += slack - slack // 2
    gaps[1] += slack // 2
    rows, at = [], y + 1
    for i, height in enumerate(blocks):
        rows.append(at)
        at += height + (gaps[i] if i < len(gaps) else 0)
    title_row, display_y, pick_row, message_row = rows[:4]
    # state strip: the name of the state is always spelled out, the colour only adds to it
    cv.put(x + 3, title_row, "Chronometer", th.soft)
    label = {"ready": "Ready", "running": "Running", "paused": "Paused"}[state]
    cv.put(x + w - 4 - len(label) - 2, title_row, "\u25cf", lamp_colour(state, th) if state != "ready" else th.soft)
    cv.put(x + w - 4 - len(label), title_row, label, th.text, attrs=BOLD)
    # the readout, straight on the black screen: lit in the colour of the subject, switched-off segments barely visible
    cw = clock_width(size, now_text)
    subject = timer["subjectId"] if timer else (app.pick or None)
    lit = th.subject(app.subject_colour(subject)) if subject else th.accent
    if state == "paused":
        lit = mix(lit, th.bg, 0.3)
    elif state == "ready":
        lit = mix(lit, th.bg, 0.45)
    ghost = th.ghost if app.depth in (24, 256) else None
    dx = x + (w - cw) // 2
    draw_clock(cv, dx, display_y, now_text, size, lit, ghost)
    gap = digit_gap(size)
    pair = digit_width(size) * 2 + gap
    step = pair + colon_width(size) + 2 * gap
    for i, name in enumerate(("HOURS", "MIN", "SEC")):
        cv.put(dx + i * step + (pair - len(name)) // 2, display_y + size + 1, name, th.soft)
    # below the display: the subject and one quiet line (the keys are in the footer)
    pick_text = app.pick_label(subject)
    swatch = th.subject(app.subject_colour(subject)) if subject else th.none
    shown = clip(pick_text, w - 16)
    sx = x + (w - (text_width(shown) + 8)) // 2
    cv.put(sx, pick_row, "\u25c4", th.accent, attrs=BOLD)
    cv.put(sx + 2, pick_row, "\u25cf", swatch)
    cv.put(sx + 4, pick_row, shown, th.text, attrs=BOLD)
    cv.put(sx + 5 + text_width(shown), pick_row, "\u25ba", th.accent, attrs=BOLD)
    if state == "ready":
        message, colour = (app.saved, th.ok) if app.saved else ("Press Space to start.", th.soft)
    else:
        message, colour = "Space %s. S stops and saves. D discards." % ("pauses" if state == "running" else "resumes"), th.soft
    cv.put(x + (w - text_width(clip(message, w - 4))) // 2, message_row, clip(message, w - 4), colour)
    if with_summary:
        book = app.summary()
        line = "Today %s   This week %s   Streak %s" % (dur(book["today"]), dur(book["week"]), plural(book["streak"], "day"))
        cv.put(x + (w - text_width(clip(line, w - 4))) // 2, rows[4], clip(line, w - 4), th.soft)


def dial_size(w, h):
    """Rows of the stopwatch beside the chronometer (0 = no room). Today and This week keep 16 rows."""
    rows = min(15, (w - 1) // 2, h - 17)
    rows -= 1 - rows % 2  # an odd number, so that the face has a middle row
    return rows if rows >= 7 else 0


def draw_side(app, cv, x, y, w, h):
    """A thin stopwatch (its outline shows the state and its hand goes once round for every hour on the chronometer),
    then today and this week."""
    th = app.theme
    dial = dial_size(w, h)
    if dial:
        state = timer_state(app.data["timer"])
        outline = lamp_colour(state, th) if state != "ready" else th.line
        _, used = draw_stopwatch(cv, x + (w - stopwatch_width(dial)) // 2, y, dial, outline, th.text,
                                 int(app.elapsed()))
        y, h = y + used + 1, h - used - 1
    summary = app.summary()
    rows = summary["split"]
    shown = max(0, min(len(rows), 5, h - 10))
    more = len(rows) > shown and shown > 0
    ph = min(5 + shown + (1 if more else 0), h - 5)
    panel(cv, x, y, w, ph, th, "Today")
    cv.put(x + 2, y + 1, dur(summary["today"]), th.text, attrs=BOLD)
    cv.put(x + 2, y + 2, clip("%s logged today" % plural(summary["count"], "session"), w - 4), th.soft)
    for i, item in enumerate(rows[:shown]):
        cv.put(x + 2, y + 3 + i, "\u25cf", th.subject(app.subject_colour(item["id"])))
        name = clip(app.name_of(item["id"]), w - 4 - 10)
        cv.put(x + 4, y + 3 + i, name, th.text)
        cv.put(x + w - 2 - len(dur(item["sec"])), y + 3 + i, dur(item["sec"]), th.soft)
    if more:
        cv.put(x + 4, y + 3 + shown, clip("and %d more" % (len(rows) - shown), w - 6), th.faint)
    y2, h2 = y + ph, h - ph
    if h2 < 11:
        h2 = min(h2, 5)  # no room for the chart: the panel is only as tall as its text
    panel(cv, x, y2, w, h2, th, "This week")
    cv.put(x + 2, y2 + 1, dur(sum(i["sec"] for i in summary["week_days"])), th.text, attrs=BOLD)
    cv.put(x + 2, y2 + 2, clip("Last week: %s" % dur(summary["last_week"]), w - 4), th.soft)
    cv.put(x + 2, y2 + 3, clip("Streak: %s" % plural(summary["streak"], "day"), w - 4), th.soft)
    chart_h = h2 - 6
    if chart_h >= 5:
        bar_chart(cv, x + 2, y2 + 5, w - 4, chart_h, summary["week_days"], th)


def view_chrono(app, w, h):
    th = app.theme
    cv = Canvas(w, h, th.text, th.bg)
    side = max(30, min(44, int(w * 0.27))) if w >= 96 else 0
    if side > 30:
        # bigger digits matter more than a roomy side column: give up width when that lets the next size fit
        text = clock_text(app.elapsed())
        if pick_size(text, w - 31, h, False) > pick_size(text, w - side - 1, h, False):
            side = 30
    left = w - side - (1 if side else 0)
    draw_case(app, cv, 0, 0, left, h, with_summary=not side)
    if side:
        draw_side(app, cv, left + 1, 0, side, h)
    return Page(cv)


# ---------------------------------------------------------------------------------------------------------
# empty states and the planner
# ---------------------------------------------------------------------------------------------------------

def empty_state(cv, y, w, th, title, text, key, action):
    inner = min(w, 64)
    x = (w - inner) // 2
    lines = wrap(text, inner - 6)
    height = len(lines) + 6
    panel(cv, x, y, inner, height, th)
    cv.put(x + (inner - text_width(title)) // 2, y + 1, title, th.text, attrs=BOLD)
    for i, line in enumerate(lines):
        cv.put(x + (inner - text_width(line)) // 2, y + 2 + i, line, th.soft)
    press(cv, x + (inner - press_width(key, action)) // 2, y + 3 + len(lines), key, action, th)
    return height


def selection_mark(cv, x, y0, y1, w, th):
    """Highlight the rows of the selected entry: a lighter background and an amber bar on its left edge.
    Call it before drawing the text of those rows."""
    cv.fill(x, y0, w, y1 - y0, bg=th.sel)
    for yy in range(y0, y1):
        cv.put(x, yy, "\u258c", th.accent, th.sel)


def planner_facts(o):
    """The four figures on a ranked subject, as (name, value)."""
    return [("Days left", "Exam today" if o["days"] == 0 else str(o["days"])), ("Per day", dur(o["perDay"])),
            ("Per week" if o["days"] >= 7 else "Before the exam", dur(o["perWeek"])),
            ("Left today", dur(o["todayLeft"]) if is_open(o) else "Done")]


def totals_line(active):
    return "All subjects together: %s left today, %s a day, %s over the coming week." % (
        dur(sum(o["todayLeft"] for o in active)), dur(sum(o["perDay"] for o in active)), dur(sum(o["perWeek"] for o in active)))


def group_info(o):
    """What the planner says about a subject that is not ranked."""
    s = o["x"]
    if o["status"] == "incomplete":
        missing = " and ".join(m for m, absent in (("planned hours", not s["goalHours"]),
                                                  ("an exam date", not s["examDate"])) if absent)
        return "%sNeeds %s." % ("" if o["days"] is None else "%s. " % days_text(o["days"]), missing)
    if o["status"] == "done":
        return "%s studied%s." % (dur(o["done"]), "" if o["days"] is None else ". %s" % days_text(o["days"]))
    return "%s studied, exam on %s." % (dur(o["done"]), short_day(parse_day(s["examDate"])))


def planner_entry(app, cv, x, y, w, o, rank, selected):
    """One ranked subject: its pace, the hours it needs and how far along it is. Returns the rows used."""
    th = app.theme
    s = o["x"]
    iw = w - 4
    wide = iw >= 70
    rows = 4 if wide else 5
    if selected:
        selection_mark(cv, x, y, y + rows, w, th)
    cv.put(x + 2, y, "%d" % rank, th.soft, attrs=BOLD)
    cv.put(x + 5, y, "\u25cf", th.subject(s["color"]))
    level, text = pace_of(o)
    name = clip(s["name"], iw - 12 - len(text))
    cv.put(x + 7, y, name, th.text, attrs=BOLD)
    pill(cv, x + 8 + text_width(name), y, text, level, th)
    facts = planner_facts(o)
    if wide:
        fx = x + 7
        for name, value in facts:
            cv.put(fx, y + 1, name, th.soft)
            cv.put(fx + len(name) + 1, y + 1, value, th.text, attrs=BOLD)
            fx += len(name) + len(value) + 4
        row = y + 2
    else:
        for i, (name, value) in enumerate(facts):
            fx = x + 7 + (i % 2) * ((iw - 5) // 2)
            cv.put(fx, y + 1 + i // 2, name, th.soft)
            cv.put(fx + len(name) + 1, y + 1 + i // 2, value, th.text, attrs=BOLD)
        row = y + 3
    mw = max(10, min(iw // 3, 36))
    meter(cv, x + 7, row, mw, o["done"] / (s["goalHours"] * 3600.0) if s["goalHours"] else 0, th.subject(s["color"]), th.faint)
    cv.put(x + 8 + mw, row, clip("%s of %s studied" % (dur(o["done"]), hours_text(s["goalHours"])), iw - mw - 8), th.soft)
    detail = "Exam on %s. Difficulty: %s." % (short_day(parse_day(s["examDate"])), DIFFICULTY[s["difficulty"] or 2][0].lower())
    cv.put(x + 7, row + 1, clip(detail, iw - 7), th.soft)
    return rows


def planner_order(plan):
    """Every subject in the order the planner lists them: the ones to study first, then the rest."""
    order = list(plan["active"])
    for status in ("incomplete", "done", "past"):
        order += [o for o in plan["all"] if o["status"] == status]
    return order


def view_planner(app, w, h):
    th = app.theme
    cv = Canvas(w, 0, th.text, th.bg, grow=True)
    cv.put(0, 0, "What to study next", th.soft)
    y = 2
    subjects = app.data["subjects"]
    if not subjects:
        empty_state(cv, y, w, th, "No subjects yet",
                    "Add a subject with its planned hours, exam date and difficulty to get a suggestion.", "N", "to add a subject.")
        return Page(cv)
    plan = app.plan()
    active, everything = plan["active"], plan["all"]
    groups = [("Add details to rank these", "incomplete"), ("Planned hours reached", "done"), ("Exam passed", "past")]
    order = planner_order(plan)
    cur = app.cursor["planner"] = max(0, min(app.cursor["planner"], len(order) - 1))
    spans = {}
    busy = app.data["timer"] is not None
    if active:
        first = active[0]
        colour = th.subject(first["x"]["color"])
        btn = press_width("Enter", "to start.")
        lines = wrap(reason(first), max(10, w - 8 - btn))
        height = 4 + len(lines)
        cv.vline(0, y, height, "\u258c", colour)
        cv.put(3, y + 1, "Focus on" if is_open(first) else "Today is covered. To get ahead", th.soft)
        cv.put(3, y + 2, clip(first["x"]["name"], w - btn - 8), th.text, attrs=BOLD | UNDER)
        for i, line in enumerate(lines):
            cv.put(3, y + 3 + i, line, th.text)
        if not busy:
            press(cv, w - btn - 2, y + 2, "Enter", "to start.", th)
        y += height + 1
    if busy:
        cv.put(0, y, clip("A session is already open. Stop or discard it on the Chronometer tab before starting another.", w), th.warn)
        y += 1
    if len(active) > 1:
        for text in wrap(totals_line(active), w):
            cv.put(0, y, text, th.soft)
            y += 1
    if active:
        y += 1
        rows_needed = sum((4 if w - 6 >= 70 else 5) + 1 for _ in active)
        panel(cv, 0, y, w, rows_needed + 1, th, "Ranking")
        ey = y + 1
        for i, o in enumerate(active):
            used = planner_entry(app, cv, 1, ey, w - 2, o, i + 1, cur == i)
            spans[i] = (ey, ey + used)
            ey += used
            if i < len(active) - 1:
                cv.put(2, ey, "\u2500" * (w - 4), th.faint)
            ey += 1
        y = ey + 1
        for text in wrap("The order weighs the hours a day each subject needs, how close its exam is and how hard it is. "
                         "A subject moves down once its hours for today are done.", w):
            cv.put(0, y, text, th.soft)
            y += 1
        for text in wrap("Pace: under 2 h a day is on track, 2 to 4 h is intense, 4 h or more is critical. "
                         "A hard subject counts about a quarter more, an easy one about a quarter less.", w):
            cv.put(0, y, text, th.soft)
            y += 1
        y += 1
    index = len(active)
    for title, status in groups:
        items = [o for o in everything if o["status"] == status]
        if not items:
            continue
        panel(cv, 0, y, w, len(items) + 2, th, title)
        for i, o in enumerate(items):
            s, row = o["x"], y + 1 + i
            if cur == index:
                selection_mark(cv, 1, row, row + 1, w - 2, th)
            spans[index] = (row, row + 1)
            index += 1
            cv.put(3, row, "\u25cf", th.subject(s["color"]))
            cv.put(5, row, clip(s["name"], w // 3), th.text, attrs=BOLD)
            info = group_info(o)
            cv.put(6 + w // 3, row, clip(info, w - 9 - w // 3), th.soft)
        y += len(items) + 3
    return Page(cv, spans.get(cur))


# ---------------------------------------------------------------------------------------------------------
# the statistics tab
# ---------------------------------------------------------------------------------------------------------

def caption(cv, x, y, w, text, th):
    cv.put(x, y, clip(text, w), th.soft)


def peak(items):
    best = items[0]
    for item in items:
        if item["sec"] > best["sec"]:
            best = item
    return best


def draw_calendar(app, cv, x, y, w, rows):
    """The last twelve months, one mark per day, Monday at the top. Returns the rows used."""
    th, today = app.theme, app.today()
    first = monday_of(today) - timedelta(days=7 * 52)
    days = per_day(rows)
    cell = 2 if w - 5 >= 53 * 2 else 1
    gx = x + 4
    sundays = [first + timedelta(days=i * 7 + 6) for i in range(53)]
    end = -1
    for i, day in enumerate(sundays):
        if i and day.month != sundays[i - 1].month and gx + i * cell > end:
            cv.put(gx + i * cell, y, MONTHS[day.month - 1][:3], th.soft)
            end = gx + i * cell + 4
    for r, name in ((0, "Mon"), (2, "Wed"), (4, "Fri")):
        cv.put(x, y + 1 + r, name, th.soft)
    for i in range(53):
        for r in range(7):
            day = first + timedelta(days=i * 7 + r)
            if day > today:
                continue
            level = heat_level(days.get(day, 0))
            cv.put(gx + i * cell, y + 1 + r, LEVEL_GLYPHS[level], th.faint if level == 0 else th.heat[level])
    lx = x
    for level, text in enumerate(["None", "Under 1 h", "1 to 2 h", "2 to 4 h", "4 h or more"]):
        cv.put(lx, y + 9, LEVEL_GLYPHS[level], th.faint if level == 0 else th.heat[level])
        cv.put(lx + 2, y + 9, text, th.soft)
        lx += len(text) + 5
    return 10


def stat_tile(cv, x, y, w, h, th, name, value, note_lines):
    panel(cv, x, y, w, h, th)
    cv.put(x + 2, y + 1, clip(name, w - 4), th.soft)
    cv.put(x + 2, y + 2, clip(value, w - 4), th.text, attrs=BOLD)
    for i, (arrow, line) in enumerate(note_lines):
        cv.put(x + 2, y + 3 + i, clip(line, w - 4), th.soft)
        if arrow:
            cv.put(x + 2, y + 3 + i, line[0], th.ok if line[0] == "\u25b2" else th.warn)


def stat_tiles(model):
    """The five figures at the top of the statistics: (name, value, note, whether the note starts with an arrow)."""
    shown, count, total_sec, change, longest = model["shown"], model["count"], model["total"], model["change"], model["longest"]
    arrow = False
    if change is None:
        note = plural(len(shown), "session")
    elif abs(change["diff"]) < 60:
        note = "Same as the %d days before" % change["span"]
    else:
        note = "%s %s %s than the %d days before" % ("\u25b2" if change["diff"] > 0 else "\u25bc", dur(abs(change["diff"])),
                                                     "more" if change["diff"] > 0 else "less", change["span"])
        arrow = True
    return [("Total time", dur(total_sec), note, arrow),
            ("Daily average", dur(total_sec / count), "over %s" % plural(count, "day"), False),
            ("Days studied", "%d of %d" % (model["active"], count), "%d%% of days" % half_up(model["active"] / float(count) * 100),
             False),
            ("Average session", dur(total_sec / len(shown) if shown else 0), plural(len(shown), "session"), False),
            ("Longest session", dur(longest[1]["seconds"] if longest else 0),
             short_day(longest[0]) if longest else "None in this period", False)]


def view_stats(app, w, h):
    th, today = app.theme, app.today()
    cv = Canvas(w, 0, th.text, th.bg, grow=True)
    if not app.data["sessions"]:
        empty_state(cv, 1, w, th, "Nothing to measure yet", "Time your first session and the statistics will appear here.",
                    "1", "to open the chronometer.")
        return Page(cv)
    x = 0
    for key, text in RANGES:
        tab_label(cv, x, 0, text, key == app.range, th)
        x += len(text) + 3
    chooser = "Subject  \u25c4 %s \u25ba" % app.filter_label(app.stats_subject)
    cv.put(max(x + 2, w - text_width(chooser)), 0, clip(chooser, w - x - 2), th.text)
    model = app.stats()
    if model is None:
        cv.put(0, 2, "No time recorded for this subject yet.", th.soft)
        return Page(cv)
    start = model["start"]
    cv.put(0, 1, short_day(start) if start == today else "%s to %s" % (short_day(start), short_day(today)), th.soft)
    shown, count, sum_ = model["shown"], model["count"], model["total"]
    tiles = stat_tiles(model)
    cols = 5 if w >= 100 else 3
    spans = column_spans(w, cols)
    notes = [[(t[3] and i == 0, line) for i, line in enumerate(wrap(t[2], spans[0][1] - 4)[:3])] for t in tiles]
    tile_h = 4 + max(len(n) for n in notes)
    y = 3
    for i, tile in enumerate(tiles):
        r, c = divmod(i, cols)
        stat_tile(cv, spans[c][0], y + r * tile_h, spans[c][1], tile_h, th, tile[0], tile[1], notes[i])
    y += tile_h * ((len(tiles) + cols - 1) // cols) + 1

    series = model["series"]
    chart_rows = max(10, min(18, (h - 12) * 2 // 3))
    panel(cv, 0, y, w, chart_rows + 2, th, "Study time per %s" % series["unit"])
    bar_chart(cv, 2, y + 1, w - 4, chart_rows, series["items"], th, values=series["unit"] == "day" and len(series["items"]) == 7)
    y += chart_rows + 3

    # by subject and records, side by side when there is room
    side = w >= 90
    spans = column_spans(w, 2, 1) if side else [(0, w), (0, w)]
    by = model["by_subject"]
    by_h = 3 + 2 * max(1, len(by))
    record, best, run = model["record"], model["best"], model["streaks"]
    records = [("Longest session", dur(record[1]["seconds"]), short_day(record[0])),
               ("Best day", dur(best[1]) if best else "None", short_day(best[0]) if best else ""),
               ("Current streak", plural(run["current"], "day"), ""), ("Longest streak", plural(run["best"], "day"), ""),
               ("All-time total", dur(model["all_total"]), "since %s" % short_day(model["first"]))]
    rec_h = 3 + len(records) * (1 if spans[1][1] >= 44 else 2)
    height = max(by_h, rec_h) if side else None
    x0, w0 = spans[0]
    panel(cv, x0, y, w0, height or by_h, th, "By subject")
    caption(cv, x0 + 2, y + 1, w0 - 4, "Share of the time in this period", th)
    for i, entry in enumerate(by):
        row = y + 2 + 2 * i
        cv.put(x0 + 2, row, "\u25cf", th.subject(app.subject_colour(entry["id"])))
        label = "%s (%d%%)" % (dur(entry["sec"]), half_up(entry["sec"] / float(sum_) * 100) if sum_ else 0)
        cv.put(x0 + 4, row, clip(app.name_of(entry["id"]), w0 - 8 - len(label)), th.text)
        cv.put(x0 + w0 - 2 - len(label), row, label, th.soft)
        meter(cv, x0 + 2, row + 1, w0 - 4, entry["sec"] / float(sum_) if sum_ else 0,
              th.subject(app.subject_colour(entry["id"])), th.faint)
    if not by:
        cv.put(x0 + 2, y + 2, "No study time in this period.", th.text)
    if side:
        x1, w1 = spans[1]
        ry = y
    else:
        x1, w1, ry = 0, w, y + by_h + 1
    panel(cv, x1, ry, w1, rec_h if not side else height, th, "Records")
    caption(cv, x1 + 2, ry + 1, w1 - 4, "From all your sessions, whatever the period", th)
    row = ry + 2
    for name, value, when in records:
        if w1 >= 44:
            value_line(cv, x1 + 2, row, w1 - 4, name, value + ("  " + when if when else ""), th)
            row += 1
        else:
            value_line(cv, x1 + 2, row, w1 - 4, name, value, th)
            if when:
                cv.put(x1 + 2, row + 1, when, th.soft)
            row += 2
    y = (y + height + 1) if side else (ry + rec_h + 1)

    # weekday and hour charts
    weekdays, hours = model["weekdays"], model["hours"]
    small = max(9, chart_rows - 4)
    pair = w >= 100
    spans = column_spans(w, 2, 1) if pair else [(0, w), (0, w)]
    panel(cv, spans[0][0], y, spans[0][1], small + 3, th, "By weekday")
    caption(cv, spans[0][0] + 2, y + 1, spans[0][1] - 4,
            "Average per day. %s is your strongest." % peak(weekdays)["name"] if sum_ else "Average per day", th)
    bar_chart(cv, spans[0][0] + 2, y + 2, spans[0][1] - 4, small, weekdays, th, values=True)
    y2 = y if pair else y + small + 4
    panel(cv, spans[1][0], y2, spans[1][1], small + 3, th, "By time of day")
    caption(cv, spans[1][0] + 2, y2 + 1, spans[1][1] - 4,
            "Your busiest hour is %s." % peak(hours)["name"] if sum_ else "Total time in each hour", th)
    bar_chart(cv, spans[1][0] + 2, y2 + 2, spans[1][1] - 4, small, hours, th)
    y = y2 + small + 4

    panel(cv, 0, y, w, 13, th, "Study calendar")
    caption(cv, 2, y + 1, w - 4, "The last 12 months. One mark per day, Monday at the top.", th)
    draw_calendar(app, cv, 2, y + 2, w - 4, model["everything"])
    return Page(cv)


# ---------------------------------------------------------------------------------------------------------
# the sessions tab
# ---------------------------------------------------------------------------------------------------------

def session_list(app):
    """The sessions to show, newest first, as (day, session) pairs, and the days they fall on."""
    flt = app.valid_filter(app.log_subject)
    found = sorted((r for r in app.rows() if matches(r[1], flt)), key=lambda r: -r[1]["start"])
    days = []
    for day, _ in found:
        if not days or days[-1] != day:
            days.append(day)
    return found, days


def view_sessions(app, w, h):
    th, today = app.theme, app.today()
    cv = Canvas(w, 0, th.text, th.bg, grow=True)
    found, days = session_list(app)
    cv.put(0, 0, "%s, %s in total" % (plural(len(found), "session"), dur(total(found))), th.soft)
    chooser = "Subject  \u25c4 %s \u25ba" % app.filter_label(app.log_subject)
    cv.put(max(0, w - text_width(chooser)), 0, clip(chooser, w), th.text)
    y = 2
    if not found:
        text = "No sessions for this subject yet." if app.data["sessions"] else (
            "No sessions yet. Start the chronometer to record your first one.")
        cv.put(0, y, text, th.soft)
        press(cv, 0, y + 2, "A", "to log a past session.", th)
        return Page(cv)
    shown = days[:app.days]
    flat = [r for r in found if r[0] in set(shown)]
    cur = app.cursor["sessions"] = max(0, min(app.cursor["sessions"], len(flat) - 1))
    focus, index = None, 0
    for day in shown:
        entries = [r for r in flat if r[0] == day]
        cv.put(0, y, day_name(day, today), th.title, attrs=BOLD)
        total_text = dur(total(entries))
        cv.put(w - len(total_text), y, total_text, th.soft)
        cv.put(text_width(day_name(day, today)) + 1, y, "\u2500" * max(0, w - len(total_text) - text_width(day_name(day, today)) - 3),
               th.faint)
        y += 1
        for _, x in entries:
            if index == cur:
                selection_mark(cv, 0, y, y + 1, w, th)
                focus = (y, y + 1)
            index += 1
            length = dur(x["seconds"])
            cv.put(2, y, time_of(x["start"]), th.soft)
            cv.put(9, y, "\u25cf", th.subject(app.subject_colour(x["subjectId"])))
            name = clip(app.name_of(x["subjectId"]), w - 26)
            cv.put(11, y, name, th.text)
            lead = w - 2 - len(length) - 13 - text_width(name)
            if lead > 2:
                cv.put(12 + text_width(name), y, "\u00b7" * (lead - 1), th.faint)
            cv.put(w - 2 - len(length), y, length, th.text, attrs=BOLD)
            y += 1
        y += 1
    if len(days) > len(shown):
        cv.put(0, y, "%d older days not shown. Press O to show more." % (len(days) - len(shown)), th.soft)
    return Page(cv, focus)


# ---------------------------------------------------------------------------------------------------------
# the subjects tab
# ---------------------------------------------------------------------------------------------------------

def num_text(x):
    text = to_fixed(x, 1)
    return text[:-2] if text.endswith(".0") else text


def subject_cols(w):
    return 1 if w < 84 else 2 if w < 126 else 3


def subject_lines(app, o):
    """The small facts under a subject card, as (name, value)."""
    s = o["x"]
    last = max([r[1]["start"] for r in app.rows() if r[1]["subjectId"] == s["id"]] or [0])
    details = [("Difficulty", DIFFICULTY[s["difficulty"]][0] if s["difficulty"] else "Not set")]
    if o["status"] == "active":
        details += [("Per day", dur(o["perDay"])), ("Per week" if o["days"] >= 7 else "Before the exam", dur(o["perWeek"]))]
    details.append(("Last studied", day_name(local_dt(last).date(), app.today()) if last else "Not yet"))
    return details


def subject_card(app, cv, x, y, w, h, o, selected):
    th = app.theme
    s = o["x"]
    colour = th.subject(s["color"])
    panel(cv, x, y, w, h, th, edge=th.accent if selected else th.line, double=selected)
    iw = w - 4
    cv.put(x + 2, y + 1, "\u25cf", colour)
    cv.put(x + 4, y + 1, clip(s["name"], iw - 2), th.text, attrs=BOLD)
    goal = s["goalHours"]
    percent = o["done"] * 100 / (goal * 3600) + 1e-9 if goal else 0
    # int() of it, whatever its size (only a file edited by hand holds so much time that it does not fit a number)
    percent = "%d" % percent if math.isfinite(percent) else "inf" if percent > 0 else "0"
    hours = to_fixed(o["done"] / 3600.0, 1) + "h"
    cv.put(x + 2, y + 2, hours, th.text, attrs=BOLD)
    cv.put(x + 3 + len(hours), y + 2, clip("of %sh goal (%s%%)" % (num_text(goal), percent) if goal else "No goal set", iw - len(hours) - 1),
           th.soft)
    meter(cv, x + 2, y + 3, iw, o["done"] / (goal * 3600.0) if goal else 0, colour, th.faint)
    cv.put(x + 2, y + 4, clip("Exam: %s" % s["examDate"] if s["examDate"] else "No exam date", iw), th.soft)
    if s["examDate"]:
        left = days_text(o["days"])
        cv.put(x + w - 2 - len(left), y + 4, left, th.text, attrs=BOLD)
    cv.put(x + 2, y + 5, "\u2500" * iw, th.faint)
    for i, (name, value) in enumerate(subject_lines(app, o)):
        value_line(cv, x + 2, y + 6 + i, iw, name, value, th, strong=False)


def card_height(o):
    return 11 if o["status"] == "active" else 9


def view_subjects(app, w, h):
    th = app.theme
    cv = Canvas(w, 0, th.text, th.bg, grow=True)
    subjects = app.data["subjects"]
    cv.put(0, 0, plural(len(subjects), "subject"), th.soft)
    if not subjects:
        empty_state(cv, 2, w, th, "No subjects yet", 'Add one, such as "Maths Paper 2", to see where your time goes.',
                    "N", "to add a subject.")
        return Page(cv)
    cols = subject_cols(w)
    spans = column_spans(w, cols)
    plan = {o["x"]["id"]: o for o in app.plan()["all"]}
    cur = app.cursor["subjects"] = max(0, min(app.cursor["subjects"], len(subjects) - 1))
    y, focus = 2, None
    for start in range(0, len(subjects), cols):
        group = subjects[start:start + cols]
        height = max(card_height(plan[s["id"]]) for s in group)
        for i, s in enumerate(group):
            selected = start + i == cur
            subject_card(app, cv, spans[i][0], y, spans[i][1], height, plan[s["id"]], selected)
            if selected:
                focus = (y, y + height)
        y += height + 1
    return Page(cv, focus)


# ---------------------------------------------------------------------------------------------------------
# dialogs: forms, questions and notices
# ---------------------------------------------------------------------------------------------------------

def option(cv, x, y, key, name, focused, th):
    """One answer at the bottom of a dialog, such as "Y Replace". The one that Enter would pick has an arrow.
    Returns the columns it took."""
    cv.put(x, y, "\u25ba" if focused else " ", th.accent, attrs=BOLD)
    cv.put(x + 2, y, key, th.accent, attrs=BOLD)
    cv.put(x + 3 + text_width(key), y, name, th.text if focused else th.soft, attrs=BOLD if focused else 0)
    return 3 + text_width(key) + text_width(name)


class Field:
    """One line of a form. kind: text, number, date, time (typed in), or select, choice, colour (picked)."""

    def __init__(self, name, label, kind="text", value="", options=None, required=False, hint=""):
        self.name, self.label, self.kind, self.required, self.hint = name, label, kind, required, hint
        self.options = options or []
        self.text = "" if value is None else str(value)
        self.pos = len(self.text)
        self.index = 0
        for i, (v, _) in enumerate(self.options):
            if str(v) == str(value if value is not None else ""):
                self.index = i

    def picked(self):
        return self.kind in ("select", "choice", "colour")

    def value(self):
        return str(self.options[self.index][0]) if self.picked() and self.options else self.text.strip()

    def shift(self, step):
        """PgUp and PgDn change a date by a day and a time by five minutes."""
        if self.kind == "date":
            day = parse_day(self.text) if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", self.text.strip()) else None
            self.text = ymd((day or date.today()) + timedelta(days=step))
        elif self.kind == "time":
            m = re.fullmatch(r"([0-9]{1,2}):([0-9]{2})", self.text.strip())
            minutes = (int(m.group(1)) * 60 + int(m.group(2)) if m else 0) + 5 * step
            self.text = "%02d:%02d" % (minutes // 60 % 24, minutes % 60)
        self.pos = len(self.text)

    def key(self, k):
        """Handle a key. Returns True when the field used it."""
        if self.picked():
            if k == "left":
                self.index = (self.index - 1) % len(self.options)
            elif k in ("right", " "):
                self.index = (self.index + 1) % len(self.options)
            else:
                return False
            return True
        if k == "left":
            self.pos = max(0, self.pos - 1)
        elif k == "right":
            self.pos = min(len(self.text), self.pos + 1)
        elif k in ("home", "ctrl-a"):
            self.pos = 0
        elif k in ("end", "ctrl-e"):
            self.pos = len(self.text)
        elif k == "bs":
            if self.pos:
                self.text, self.pos = self.text[:self.pos - 1] + self.text[self.pos:], self.pos - 1
        elif k == "del":
            self.text = self.text[:self.pos] + self.text[self.pos + 1:]
        elif k == "ctrl-u":
            self.text, self.pos = self.text[self.pos:], 0
        elif k == "ctrl-k":
            self.text = self.text[:self.pos]
        elif k in ("pgup", "pgdn") and self.kind in ("date", "time"):
            self.shift(1 if k == "pgup" else -1)
        elif len(k) == 1 and k >= " " and k != "\x7f":
            if self.kind == "number" and k == ",":
                k = "."
            allowed = {"number": "0123456789.", "date": "0123456789-", "time": "0123456789:"}.get(self.kind)
            if allowed is not None and k not in allowed:
                return True
            self.text, self.pos = self.text[:self.pos] + k + self.text[self.pos:], self.pos + 1
        else:
            return False
        return True


class Form:
    """A dialog with fields and Save / Cancel. save(values) returns None when done, or a message to show."""

    def __init__(self, title, fields, save, intro="", save_label="Save"):
        self.title, self.fields, self.save, self.intro, self.save_label = title, fields, save, intro, save_label
        self.focus = 0
        self.error = ""

    def count(self):
        return len(self.fields) + 2

    def submit(self):
        values = {}
        for f in self.fields:
            values[f.name] = f.value()
            if f.required and not values[f.name]:
                self.error = "%s is required." % f.label
                self.focus = self.fields.index(f)
                return False
        problem = self.save(values)
        if problem:
            self.error = problem
            return False
        return True

    def key(self, k):
        """Returns True when the dialog should close."""
        n = len(self.fields)
        if k == "esc":
            return True
        if k == "ctrl-s":
            return self.submit()
        if self.focus < n and self.fields[self.focus].key(k):
            self.error = ""
            return False
        if k in ("tab", "down"):
            self.focus = (self.focus + 1) % self.count()
        elif k in ("btab", "up"):
            self.focus = (self.focus - 1) % self.count()
        elif k == "enter":
            if self.focus < n - 1:
                self.focus += 1
            elif self.focus == n + 1:
                return True
            else:
                return self.submit()
        elif k in ("left", "right") and self.focus >= n:
            self.focus = n + 1 if self.focus == n else n
        return False

    def size(self, w, h):
        dw = min(w - 4, 66)
        lines = wrap(self.intro, dw - 6) if self.intro else []
        return dw, 2 + (len(lines) + 1 if lines else 1) + len(self.fields) + 4, lines

    def draw(self, cv, th):
        w, h = cv.w, cv.h
        dw, dh, lines = self.size(w, h)
        x, y = (w - dw) // 2, max(0, (h - dh) // 2)
        panel(cv, x, y, dw, dh, th, self.title, edge=th.accent, double=True)
        row = y + 1
        for line in lines:
            cv.put(x + 3, row, line, th.text)
            row += 1
        row += 1
        label_w = max(len(f.label) for f in self.fields) + 2
        field_w = dw - 6 - label_w
        for i, f in enumerate(self.fields):
            focused = self.focus == i
            cv.put(x + 3, row + i, f.label, th.text if focused else th.soft, attrs=BOLD if focused else 0)
            fx = x + 3 + label_w
            if f.picked():
                self.draw_picker(cv, th, f, fx, row + i, field_w, focused)
            else:
                start = max(0, f.pos - field_w + 1)
                shown = f.text[start:start + field_w]
                if focused:
                    cv.put(fx, row + i, " " * field_w, th.text, th.sel)
                    cv.put(fx, row + i, shown, th.text, th.sel)
                    cv.recolour(fx + f.pos - start, row + i, 1, 1, attrs=REV)
                else:
                    cv.put(fx, row + i, "_" * field_w, th.faint)
                    cv.put(fx, row + i, shown, th.text)
        row += len(self.fields) + 1
        hint = self.fields[self.focus].hint if self.focus < len(self.fields) else ""
        cv.put(x + 3, row, clip(hint, dw - 6), th.soft)
        cv.put(x + 3, row + 1, clip(self.error, dw - 6), th.hot, attrs=BOLD)
        bx = x + 3
        for j, (key, name) in enumerate((("Ctrl+S", self.save_label), ("Esc", "Cancel"))):
            bx += option(cv, bx, y + dh - 2, key, name, self.focus == len(self.fields) + j, th) + 4

    def draw_picker(self, cv, th, f, x, y, w, focused):
        if f.kind == "choice":
            for i, (_, name) in enumerate(f.options):
                mark = "\u25cf" if i == f.index else "\u25cb"
                cv.put(x, y, "%s %s" % (mark, name), th.text if i == f.index else th.soft, attrs=BOLD if i == f.index else 0)
                x += len(name) + 5
        elif f.kind == "colour":
            for i, (_, name) in enumerate(f.options):
                swatch = th.subject(i)
                if i == f.index:
                    cv.put(x, y, "[", th.text, attrs=BOLD)
                    cv.put(x + 1, y, "\u25a0", swatch)
                    cv.put(x + 2, y, "]", th.text, attrs=BOLD)
                else:
                    cv.put(x + 1, y, "\u25a0", swatch)
                x += 3
            cv.put(x + 1, y, f.options[f.index][1], th.text)
        else:
            text = "\u25c4 %s \u25ba" % clip(f.options[f.index][1], w - 4)
            cv.put(x, y, text, th.text, th.sel if focused else None, BOLD if focused else 0)


class Question:
    """A yes or no question. The safe answer (No) is the one Enter gives."""

    def __init__(self, title, text, on_yes, yes_label="Yes", no_label="Cancel"):
        self.title, self.text, self.on_yes, self.yes_label, self.no_label = title, text, on_yes, yes_label, no_label
        self.focus = 1

    def key(self, k):
        if k in ("y", "Y"):
            self.on_yes()
            return True
        if k in ("n", "N", "esc"):
            return True
        if k in ("left", "right", "tab", "btab", "up", "down"):
            self.focus = 1 - self.focus
        elif k in ("enter", " "):
            if self.focus == 0:
                self.on_yes()
            return True
        return False

    def draw(self, cv, th):
        dw = min(cv.w - 4, 60)
        lines = wrap(self.text, dw - 6)
        dh = len(lines) + 6
        x, y = (cv.w - dw) // 2, max(0, (cv.h - dh) // 2)
        panel(cv, x, y, dw, dh, th, self.title, edge=th.accent, double=True)
        for i, line in enumerate(lines):
            cv.put(x + 3, y + 2 + i, line, th.text)
        bx = x + 3
        for j, (key, name) in enumerate((("Y", self.yes_label), ("N", self.no_label))):
            bx += option(cv, bx, y + dh - 2, key, name, self.focus == j, th) + 4


class Notice:
    def __init__(self, title, text):
        self.title, self.text = title, text

    def key(self, k):
        return k in ("enter", "esc", " ", "q")

    def draw(self, cv, th):
        dw = min(cv.w - 4, 60)
        lines = wrap(self.text, dw - 6)
        dh = len(lines) + 6
        x, y = (cv.w - dw) // 2, max(0, (cv.h - dh) // 2)
        panel(cv, x, y, dw, dh, th, self.title, edge=th.accent, double=True)
        for i, line in enumerate(lines):
            cv.put(x + 3, y + 2 + i, line, th.text)
        press(cv, x + 3, y + dh - 2, "Enter", "to close.", th)


HELP = [
    ("Everywhere", [("1 to 5", "Go to a tab (Tab and Shift+Tab also work)"), ("B", "Export a backup file"),
                    ("I", "Import a backup file"), ("?", "This help"), ("Q", "Quit. A running chronometer keeps counting")]),
    ("Chronometer", [("Space", "Start, pause and resume"), ("S", "Stop and save the session"), ("D", "Discard the time"),
                     ("Left, Right", "Choose the subject"), ("N", "New subject")]),
    ("Planner", [("Up, Down", "Choose a subject"), ("Enter", "Start a session on it"), ("E", "Edit it")]),
    ("Statistics", [("Left, Right", "Change the period"), ("F", "Filter by subject"), ("Up, Down", "Scroll")]),
    ("Sessions", [("Up, Down", "Choose a session"), ("Enter or E", "Edit it"), ("Del or X", "Delete it"),
                  ("A", "Log a past session"), ("F", "Filter by subject"), ("O", "Show older days")]),
    ("Subjects", [("Arrows", "Choose a subject"), ("Enter", "Start a session on it"), ("E", "Edit it"),
                  ("Del or X", "Delete it"), ("N", "New subject")]),
]


class Help:
    def __init__(self):
        self.top = 0

    def lines(self):
        out = []
        for title, keys in HELP:
            out.append((title, None))
            out.extend(keys)
            out.append(("", None))
        return out[:-1]

    def key(self, k):
        if k in ("down", "pgdn"):
            self.top += 1 if k == "down" else 8
        elif k in ("up", "pgup"):
            self.top = max(0, self.top - (1 if k == "up" else 8))
        else:
            return k in ("esc", "enter", "q", "?", "h", "f1")
        return False

    def draw(self, cv, th):
        lines = self.lines()
        dw = min(cv.w - 4, 76)
        dh = min(len(lines) + 4, cv.h - 2)
        room = dh - 4
        self.top = max(0, min(self.top, len(lines) - room))
        x, y = (cv.w - dw) // 2, (cv.h - dh) // 2
        panel(cv, x, y, dw, dh, th, "Keys", edge=th.accent, double=True)
        for i, (key, text) in enumerate(lines[self.top:self.top + room]):
            row = y + 2 + i
            if text is None:
                cv.put(x + 3, row, key, th.title, attrs=BOLD)
            elif key:
                cv.put(x + 5, row, key.ljust(13), th.accent, attrs=BOLD)
                cv.put(x + 19, row, clip(text, dw - 22), th.text)
        cv.put(x + 3, y + dh - 2, "Esc closes this help." + ("  Up and Down scroll." if len(lines) > room else ""), th.soft)


# ---------------------------------------------------------------------------------------------------------
# the program
# ---------------------------------------------------------------------------------------------------------

MIN_SIZE = (80, 24)
SHORT_TABS = {"chrono": "Chrono", "planner": "Planner", "stats": "Stats", "sessions": "Sessions", "subjects": "Subjects"}
VIEWS = {"chrono": view_chrono, "planner": view_planner, "stats": view_stats, "sessions": view_sessions,
         "subjects": view_subjects}


class App:
    def __init__(self, store, size=(100, 30), depth=24, clock=None, ascii_only=False, export_dir=None):
        self.store = store
        self.clock = clock or time.time
        self.size = size
        self.depth = depth
        self.ascii_only = ascii_only
        self.export_dir = Path(export_dir) if export_dir else store.path.parent
        self.data = store.load()
        self.stamp = store.stamp()
        self.version = 0
        self.tab = "chrono"
        self.pick = ""
        self.saved = ""
        self.range = "7d"
        self.stats_subject = ""
        self.log_subject = ""
        self.days = 14
        self.cursor = {"planner": 0, "sessions": 0, "subjects": 0}
        self.scroll = {key: 0 for key, _ in TABS}
        self.follow = True
        self.modal = None
        self.message = ("", 0.0)
        self.quit = False
        self.cache = {}
        self.checked = 0.0

    # -- what the data says
    @property
    def theme(self):
        return theme_for(self.depth)  # one look only: the "theme" in the data file belongs to the web editions

    def now(self):
        return self.clock()

    def today(self):
        return date.fromtimestamp(self.now())

    def elapsed(self):
        return elapsed(self.data["timer"], self.now())

    def memo(self, name, key, build):
        hit = self.cache.get(name)
        if hit is None or hit[0] != key:
            hit = self.cache[name] = (key, build())
        return hit[1]

    def rows(self):
        return self.memo("rows", self.version, lambda: [(day_of(x), x) for x in self.data["sessions"]])

    def plan(self):
        today = self.today()
        return self.memo("plan", (self.version, today), lambda: plan(self.data["subjects"], self.rows(), today))

    def stats(self):
        today, flt = self.today(), self.valid_filter(self.stats_subject)
        return self.memo("stats", (self.version, today, self.range, flt),
                         lambda: build_stats(self.rows(), self.range, flt, today))

    def summary(self):
        today = self.today()

        def build():
            rows = self.rows()
            todays = [r for r in rows if r[0] == today]
            ids = []
            for _, x in todays:
                if x["subjectId"] not in ids:
                    ids.append(x["subjectId"])
            split = sorted(({"id": i, "sec": total([r for r in todays if r[1]["subjectId"] == i])} for i in ids),
                           key=lambda e: -e["sec"])
            monday, days = monday_of(today), per_day(rows)
            week = []
            for i in range(7):
                day = monday + timedelta(days=i)
                week.append({"sec": days.get(day, 0), "name": "%s %d %s" % (WEEKDAYS[i][:3], day.day, MONTHS[day.month - 1][:3]),
                             "label": WEEKDAYS[i][:3]})
            last = total([r for r in rows if monday - timedelta(days=7) <= r[0] < monday])
            return {"today": total(todays), "count": len(todays), "split": split, "week_days": week,
                    "week": sum(d["sec"] for d in week), "last_week": last, "streak": streaks(rows, today)["current"]}
        return self.memo("summary", (self.version, today), build)

    def subject(self, subject_id):
        return next((s for s in self.data["subjects"] if s["id"] == subject_id), None) if subject_id else None

    def name_of(self, subject_id):
        s = self.subject(subject_id)
        return clean(s["name"]) if s else "No subject"

    def subject_colour(self, subject_id):
        s = self.subject(subject_id)
        return s["color"] if s else None

    def pick_label(self, subject_id):
        return self.name_of(subject_id)

    def filter_options(self):
        options = [""] + [s["id"] for s in self.data["subjects"]]
        if any(not x["subjectId"] for x in self.data["sessions"]):
            options.append("none")
        return options

    def valid_filter(self, value):
        return value if value in self.filter_options() else ""

    def filter_label(self, value):
        value = self.valid_filter(value)
        return "All subjects" if not value else "No subject" if value == "none" else self.name_of(value)

    # -- saving
    def change(self, fn):
        """Apply fn(data) to what is saved right now, so nothing another window did is lost. Returns fn's result."""
        try:
            data, outcome = self.store.update(fn)
        except DataError as error:
            self.modal = Notice("Not saved", "Your data file could not be read, so nothing was changed. %s" % error)
            return None
        except OSError as error:
            self.modal = Notice("Not saved", "The data file could not be written: %s" % error)
            return None
        self.data, self.stamp = data, self.store.stamp()
        self.version += 1
        return outcome

    def flash(self, text, seconds=4):
        self.message = (text, self.now() + seconds)

    def notice(self, title, text):
        self.modal = Notice(title, text)

    # -- the chronometer
    def go(self, tab):
        self.tab, self.saved, self.follow = tab, "", True

    def apply_timer(self, fn):
        def run(d):
            if not fn(d, self.now()):
                raise NoChange(False)
            return True
        return self.change(run)

    def start(self, subject_id):
        if self.data["timer"]:
            self.flash("A session is already open. Stop or discard it first.")
            return

        def run(d):
            if not timer_start(d, subject_id or None, self.now()):
                raise NoChange(False)
            return True
        if self.change(run):
            self.pick, self.saved = subject_id or "", ""
            self.tab = "chrono"

    def toggle(self):
        if not self.data["timer"]:
            self.start(self.pick)
        else:
            self.apply_timer(timer_toggle)

    def finish(self, seconds, first_start=None):
        timer = self.data["timer"]
        if not timer:
            return
        first = timer["firstStart"] if first_start is None else first_start
        subject = timer["subjectId"]
        saved = self.change(lambda d: timer_finish(d, seconds, first))
        self.saved = "Saved %s to %s." % (dur(seconds), self.name_of(subject)) if saved else ""

    def stop(self):
        timer = self.data["timer"]
        if not timer:
            return
        seconds = half_up(self.elapsed())
        if seconds <= LONG_SESSION:
            return self.finish(seconds)
        first = timer["firstStart"]

        def save(v):
            try:
                minutes = float(v["minutes"])
            except ValueError:
                minutes = 0
            if not minutes > 0:
                return "Enter the number of minutes you really studied."
            self.finish(half_up(minutes * 60), first)

        self.modal = Form("That was a long session", [Field("minutes", "Minutes", "number", half_up(seconds / 60.0),
                          required=True, hint="A number, such as 90")], save, save_label="Save",
                          intro="The chronometer shows %s. How many minutes did you actually study?" % dur(seconds))

    def discard(self):
        if self.data["timer"]:
            self.modal = Question("Discard this time?", "Discard this time? It will not be saved.",
                                  lambda: self.finish(0), yes_label="Discard")

    def choose_subject(self, step):
        timer = self.data["timer"]
        options = [""] + [s["id"] for s in self.data["subjects"]]
        current = (timer["subjectId"] or "") if timer else self.pick
        current = current if current in options else ""
        new = options[(options.index(current) + step) % len(options)]
        self.saved = ""
        if timer:
            def run(d):
                if not d["timer"]:
                    raise NoChange(False)
                d["timer"]["subjectId"] = new or None
                return True
            self.change(run)
        self.pick = new

    # -- subjects
    def edit_subject(self, subject=None):
        taken = [s["color"] for s in self.data["subjects"]]
        free = sorted(range(8), key=lambda c: (taken.count(c), c))[0]
        ident = subject["id"] if subject else None
        fields = [
            Field("name", "Name", value=subject["name"] if subject else "", required=True),
            Field("hours", "Hours planned", "number", value=num_text(subject["goalHours"]) if subject and subject["goalHours"] else "",
                  hint="In total for this subject. Leave empty if you have no plan."),
            Field("exam", "Exam date", "date", value=subject["examDate"] or "" if subject else "",
                  hint="YYYY-MM-DD. PgUp and PgDn change the day. Leave empty if unknown."),
            Field("difficulty", "How hard is it?", "choice", value=str(subject["difficulty"] or 2) if subject else "2",
                  options=[("1", "Easy"), ("2", "Medium"), ("3", "Hard")], hint="Left and Right choose."),
            Field("colour", "Colour", "colour", value=str(subject["color"] if subject else free),
                  options=[(str(i), COLOUR_NAMES[i]) for i in range(8)], hint="Left and Right choose.")]

        def save(v):
            try:
                hours = float(v["hours"]) if v["hours"] else 0
            except ValueError:
                return "Hours planned must be a number."
            if not math.isfinite(hours):  # hundreds of digits: the file would say Infinity, which the web pages refuse
                return "Hours planned must be a smaller number."
            if v["exam"] and not (re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", v["exam"]) and parse_day(v["exam"])):
                return "Write the exam date as YYYY-MM-DD, for example 2027-01-14."
            changes = {"name": v["name"], "color": int(v["colour"]), "goalHours": hours if hours > 0 else None,
                       "examDate": v["exam"] or None, "difficulty": int(v["difficulty"])}

            def run(d):
                if ident:
                    for s in d["subjects"]:
                        if s["id"] == ident:
                            s.update(changes)
                            return ident
                    raise NoChange(False)
                made = dict(changes, id=uid())
                d["subjects"].append(made)
                if self.tab == "chrono" and d["timer"]:
                    d["timer"]["subjectId"] = made["id"]
                return made["id"]
            result = self.change(run)  # (None when it could not be saved: a notice says so already)
            if result is False and ident:
                self.notice("Subject not found", "This subject was deleted in another window.")
            elif not ident and result and self.tab == "chrono":
                self.pick, self.saved = result, ""

        self.modal = Form("Edit subject" if subject else "New subject", fields, save)

    def delete_subject(self, subject):
        n = len([x for x in self.data["sessions"] if x["subjectId"] == subject["id"]])
        text = 'Delete "%s"?%s' % (clean(subject["name"]), (" Its %s will stay in your history as \"No subject\"."
                                                           % plural(n, "session")) if n else "")

        def run(d):
            d["subjects"] = [s for s in d["subjects"] if s["id"] != subject["id"]]
            for x in d["sessions"]:
                if x["subjectId"] == subject["id"]:
                    x["subjectId"] = None
            if d["timer"] and d["timer"]["subjectId"] == subject["id"]:
                d["timer"]["subjectId"] = None

        def yes():
            self.change(run)
            if self.pick == subject["id"]:
                self.pick = ""
        self.modal = Question("Delete subject", text, yes, yes_label="Delete")

    # -- sessions
    def visible_sessions(self):
        found, days = session_list(self)
        keep = set(days[:self.days])
        return [r for r in found if r[0] in keep], days

    def edit_session(self, session=None):
        today = self.today()
        start = local_dt(session["start"]) if session else local_dt(self.now() * 1000)
        shown_date, shown_time = ymd(start.date()), "%02d:%02d" % (start.hour, start.minute)
        flt = self.valid_filter(self.log_subject)
        fields = [
            Field("subject", "Subject", "select", value=(session["subjectId"] or "") if session else (flt if flt not in ("none",) else ""),
                  options=[("", "No subject")] + [(s["id"], clean(s["name"])) for s in self.data["subjects"]],
                  hint="Left and Right choose."),
            Field("date", "Date", "date", value=shown_date, required=True, hint="YYYY-MM-DD. PgUp and PgDn change the day."),
            Field("time", "Start time", "time", value=shown_time, required=True, hint="HH:MM, 24 hours. PgUp and PgDn change it by 5 minutes."),
            Field("minutes", "Length in minutes", "number", value=num_text(round(session["seconds"] / 60.0, 2)) if session else "30",
                  required=True, hint="A number, such as 45")]
        ident = session["id"] if session else None

        def save(v):
            day = parse_day(v["date"]) if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", v["date"]) else None
            clock = re.fullmatch(r"([0-9]{1,2}):([0-9]{2})", v["time"])
            if not day:
                return "Write the date as YYYY-MM-DD."
            if day > today:
                return "The date cannot be in the future."
            if day < date(1970, 1, 2):  # an earlier start would be dropped on loading (and Windows cannot count it)
                return "The date must be 2 January 1970 or later."
            if not clock or int(clock.group(1)) > 23 or int(clock.group(2)) > 59:
                return "Write the time as HH:MM, for example 18:30."
            try:
                minutes = float(v["minutes"])
            except ValueError:
                minutes = 0
            if minutes < 0.1:
                return "The length must be at least 0.1 minutes."
            start_ms = int(datetime(day.year, day.month, day.day, int(clock.group(1)), int(clock.group(2))).timestamp() * 1000)
            seconds = half_up(minutes * 60)
            unchanged = session and v["date"] == shown_date and "%02d:%02d" % (int(clock.group(1)), int(clock.group(2))) == shown_time

            def run(d):
                changes = {"subjectId": v["subject"] or None, "seconds": seconds}
                if ident:
                    for x in d["sessions"]:
                        if x["id"] == ident:
                            x.update(changes, start=x["start"] if unchanged else start_ms)
                            return True
                    raise NoChange(False)
                d["sessions"].append(dict(changes, id=uid(), start=start_ms))
                return True
            if self.change(run) is False and ident:  # (None when it could not be saved: a notice says so already)
                self.notice("Session not found", "This session was deleted in another window.")

        self.modal = Form("Edit session" if session else "Log a past session", fields, save)

    def delete_session(self, session):
        def yes():
            self.change(lambda d: d.__setitem__("sessions", [x for x in d["sessions"] if x["id"] != session["id"]]))
        self.modal = Question("Delete session", "Delete this %s session?" % dur(session["seconds"]), yes, yes_label="Delete")

    # -- backup
    def export(self):
        default = self.export_dir / ("study-log-%s.json" % self.today().isoformat())

        def write(path):
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                with open(path, "w", encoding="utf-8") as handle:
                    json.dump(self.data, handle, ensure_ascii=False, indent=1)
            except OSError as error:
                self.notice("Not exported", "The file could not be written: %s" % error)
                return
            self.flash("Exported to %s" % path, 8)

        def save(v):
            path = typed_path(v["path"])
            if not v["path"].strip():
                return "Type where to save the file."
            if path.is_dir():
                return "That is a folder. Add a file name, for example %s." % default.name
            if path.exists():
                self.modal = Question("Replace this file?", "%s already exists. Replace it?" % path, lambda: write(path),
                                      yes_label="Replace")
            else:
                write(path)
        self.modal = Form("Export a backup", [Field("path", "File", value=str(default), required=True)], save,
                          save_label="Export", intro="Saves everything (subjects, sessions and the chronometer) in one file.")

    def import_file(self):
        def replace(imported):
            def done():
                data = self.store.replace(normalize(imported))
                self.data, self.stamp, self.pick, self.saved = data, self.store.stamp(), "", ""
                self.version += 1
                self.flash("Imported. Everything was replaced.")
            try:
                done()
            except (DataError, OSError) as error:
                self.notice("Not imported", str(error))

        def save(v):
            path = typed_path(v["path"])
            try:
                if path.stat().st_size > MAX_FILE:
                    return "That file is too large to be a Study Log backup."
                with open(path, encoding="utf-8") as handle:
                    imported = read_json(handle.read())
            except (OSError, ValueError):
                return "That file is not a Study Log backup."
            if not isinstance(imported, dict) or not isinstance(imported.get("subjects"), list) \
                    or not isinstance(imported.get("sessions"), list):
                return "That file is not a Study Log backup."
            self.modal = Question("Replace everything?", "Replace everything here with the contents of this file?",
                                  lambda: replace(imported), yes_label="Replace")
        self.modal = Form("Import a backup", [Field("path", "File", required=True)], save, save_label="Import",
                          intro="Type or paste the path of a Study Log backup file. Everything here is replaced by it.")

    # -- keys
    def on_key(self, k):
        if k == "ctrl-c":
            self.quit = True
            return
        if self.modal is not None:
            modal = self.modal
            if modal.key(k) and self.modal is modal:
                self.modal = None
            return
        if k in ("q", "Q"):
            self.quit = True
        elif k in ("?", "f1"):
            self.modal = Help()
        elif k in ("1", "2", "3", "4", "5"):
            self.go(TABS[int(k) - 1][0])
        elif k in ("tab", "btab"):
            keys = [t for t, _ in TABS]
            self.go(keys[(keys.index(self.tab) + (1 if k == "tab" else -1)) % len(keys)])
        elif k in ("b", "B"):
            self.export()
        elif k in ("i", "I"):
            self.import_file()
        else:
            getattr(self, "keys_" + self.tab)(k)

    def keys_chrono(self, k):
        timer = self.data["timer"]
        if k in (" ", "enter"):
            self.toggle()
        elif k in ("s", "S"):
            self.stop()
        elif k in ("d", "D"):
            self.discard()
        elif k in ("left", "right"):
            if self.data["subjects"]:
                self.choose_subject(-1 if k == "left" else 1)
        elif k in ("n", "N"):
            self.edit_subject()

    def move(self, name, step, count):
        self.cursor[name] = max(0, min(count - 1, self.cursor[name] + step))
        self.follow = True

    def page_scroll(self, k):
        page = max(1, self.size[1] - 6)
        key = self.tab
        if k == "pgdn":
            self.scroll[key] += page
        elif k == "pgup":
            self.scroll[key] = max(0, self.scroll[key] - page)
        elif k == "home":
            self.scroll[key] = 0
        elif k == "end":
            self.scroll[key] = 10 ** 6
        self.follow = False

    def keys_planner(self, k):
        order = planner_order(self.plan())
        cur = self.cursor["planner"]
        if k in ("up", "down"):
            self.move("planner", -1 if k == "up" else 1, len(order))
        elif k in ("pgup", "pgdn", "home", "end"):
            self.page_scroll(k)
        elif k in ("n", "N"):
            self.edit_subject()
        elif order and 0 <= cur < len(order):
            o = order[cur]
            if k == "enter" and o["status"] == "active":
                self.start(o["x"]["id"])
            elif k in ("e", "E", "enter"):
                self.edit_subject(o["x"])

    def keys_stats(self, k):
        if k in ("left", "right"):
            keys = [r for r, _ in RANGES]
            self.range = keys[(keys.index(self.range) + (1 if k == "right" else -1)) % len(keys)]
        elif k in ("f", "F"):
            options = self.filter_options()
            current = self.valid_filter(self.stats_subject)
            self.stats_subject = options[(options.index(current) + (1 if k == "f" else -1)) % len(options)]
        elif k in ("up", "down"):
            self.scroll["stats"] = max(0, self.scroll["stats"] + (-2 if k == "up" else 2))
            self.follow = False
        elif k in ("pgup", "pgdn", "home", "end"):
            self.page_scroll(k)

    def keys_sessions(self, k):
        flat, days = self.visible_sessions()
        cur = self.cursor["sessions"]
        if k in ("up", "down"):
            if k == "down" and cur >= len(flat) - 1 and len(days) > self.days:
                self.days += 14
            self.move("sessions", -1 if k == "up" else 1, len(self.visible_sessions()[0]))
        elif k in ("pgup", "pgdn"):
            self.move("sessions", -8 if k == "pgup" else 8, len(flat))
        elif k == "home":
            self.move("sessions", -10 ** 6, len(flat))
        elif k == "end":
            self.move("sessions", 10 ** 6, len(flat))
        elif k in ("a", "A", "n", "N"):
            self.edit_session()
        elif k in ("f", "F"):
            options = self.filter_options()
            current = self.valid_filter(self.log_subject)
            self.log_subject = options[(options.index(current) + (1 if k == "f" else -1)) % len(options)]
            self.days, self.cursor["sessions"], self.follow = 14, 0, True
        elif k in ("o", "O"):
            self.days += 14
        elif flat and 0 <= cur < len(flat):
            x = flat[cur][1]
            if k in ("enter", "e", "E"):
                self.edit_session(x)
            elif k in ("del", "bs", "x", "X"):
                self.delete_session(x)

    def keys_subjects(self, k):
        subjects = self.data["subjects"]
        cols = subject_cols(self.size[0] - 2)
        cur = self.cursor["subjects"]
        if k in ("left", "right"):
            self.move("subjects", -1 if k == "left" else 1, len(subjects))
        elif k in ("up", "down"):
            self.move("subjects", -cols if k == "up" else cols, len(subjects))
        elif k == "home":
            self.move("subjects", -10 ** 6, len(subjects))
        elif k == "end":
            self.move("subjects", 10 ** 6, len(subjects))
        elif k in ("pgup", "pgdn"):
            self.page_scroll(k)
        elif k in ("n", "N"):
            self.edit_subject()
        elif subjects and 0 <= cur < len(subjects):
            s = subjects[cur]
            if k == "enter":
                self.start(s["id"])
            elif k in ("e", "E"):
                self.edit_subject(s)
            elif k in ("del", "bs", "x", "X"):
                self.delete_subject(s)

    # -- drawing
    def footer_keys(self):
        timer = self.data["timer"]
        if self.tab == "chrono":
            keys = [("Space", "Start" if not timer else "Pause" if timer["startedAt"] else "Resume")]
            if timer:
                keys += [("S", "Stop and save"), ("D", "Discard")]
            return keys + [("\u2190 \u2192", "Subject"), ("N", "New subject")]
        return {"planner": [("\u2191 \u2193", "Choose"), ("Enter", "Start"), ("E", "Edit"), ("N", "New subject")],
                "stats": [("\u2190 \u2192", "Period"), ("F", "Subject"), ("\u2191 \u2193", "Scroll")],
                "sessions": [("\u2191 \u2193", "Choose"), ("Enter", "Edit"), ("Del", "Delete"), ("A", "Add"), ("F", "Subject"),
                             ("O", "Older")],
                "subjects": [("Arrows", "Choose"), ("Enter", "Start"), ("E", "Edit"), ("Del", "Delete"),
                             ("N", "New")]}[self.tab]

    def draw_header(self, cv):
        th, w = self.theme, cv.w
        cv.put(1, 0, "STUDY LOG", th.accent, attrs=BOLD)
        x = 12
        for i, (key, name) in enumerate(TABS):
            label = "%d %s" % (i + 1, name if w >= 100 else SHORT_TABS[key])
            tab_label(cv, x, 0, label, key == self.tab, th)
            x += len(label) + 3
        day = self.today()
        parts = []
        stamp = time.strftime("%H:%M", time.localtime(self.now()))
        parts.append(("%s %d %s  %s" % (WEEKDAYS[day.weekday()][:3], day.day, MONTHS[day.month - 1][:3], stamp), th.soft))
        timer = self.data["timer"]
        if timer:
            state = "\u25cf %s" % clock_text(self.elapsed())
            parts.insert(0, (state if timer["startedAt"] else "\u25cb %s paused" % clock_text(self.elapsed()),
                             th.chart if timer["startedAt"] else th.accent))
        right = w - 1
        for text, colour in reversed(parts):
            if right - text_width(text) - 1 > x:
                right -= text_width(text)
                cv.put(right, 0, text, colour, attrs=BOLD if colour != th.soft else 0)
                right -= 3

    def draw_footer(self, cv):
        th, w, y = self.theme, cv.w, cv.h - 1
        text, until = self.message
        if text and self.now() < until:
            cv.put(1, y, clip(text, w - 2), th.text, attrs=BOLD)
            return
        right = [("?", "Help"), ("B", "Backup"), ("Q", "Quit")]
        rw = sum(len(k) + len(v) + 3 for k, v in right)
        x = w - 1 - rw
        for key, name in right:
            cv.put(x, y, key, th.accent, attrs=BOLD)
            cv.put(x + len(key) + 1, y, name, th.soft)
            x += len(key) + len(name) + 3
        x = 1
        for key, name in self.footer_keys():
            width = len(key) + len(name) + 3
            if x + width > w - rw - 2:
                break
            cv.put(x, y, key, th.accent, attrs=BOLD)
            cv.put(x + len(key) + 1, y, name, th.soft)
            x += width

    def draw(self):
        """The whole screen as a canvas."""
        w, h = self.size
        th = self.theme
        cv = Canvas(w, h, th.text, th.bg)
        if w < MIN_SIZE[0] or h < MIN_SIZE[1]:
            lines = ["Study Log needs a larger window.", "It is %d x %d now; it needs at least %d x %d." % (w, h, MIN_SIZE[0], MIN_SIZE[1]),
                     "Make this window bigger (or use a smaller font)."]
            for i, line in enumerate(lines):
                cv.put(max(0, (w - len(line)) // 2), max(0, h // 2 - 1 + i), clip(line, w), th.text if i == 0 else th.soft,
                       attrs=BOLD if i == 0 else 0)
            return cv
        self.draw_header(cv)
        self.draw_footer(cv)
        pad = 1 if h >= 30 else 0
        vx, vy, vw, vh = 1, 1 + pad, w - 2, h - 2 - pad
        page = VIEWS[self.tab](self, vw, vh)
        content = page.canvas
        top = self.scroll[self.tab]
        if content.h <= vh:
            top = 0
        else:
            if self.follow and page.focus:
                a, b = page.focus
                if a < top + (2 if a > 3 else 0):
                    top = max(0, a - 2 if a > 3 else 0)
                if b > top + vh:
                    top = b - vh
            top = max(0, min(top, content.h - vh))
        self.scroll[self.tab] = top
        cv.blit(content, vx, vy, 0, top, vw, vh)
        if content.h > vh:
            thumb = max(1, vh * vh // content.h)
            where = top * (vh - thumb) // max(1, content.h - vh)
            for i in range(vh):
                cv.put(w - 1, vy + i, FULL if where <= i < where + thumb else "\u2591", th.soft if where <= i < where + thumb else th.faint)
        if self.modal is not None:
            cv.dim()  # the page stays visible behind the dialog, but faint
            self.modal.draw(cv, th)
        return cv

    # -- the loop
    def signature(self):
        """What the screen shows that changes by itself as time passes. The seconds on the chronometer change when
        the chronometer says so, which is not at the turn of a clock second: the screen must follow that moment, or
        it would show one second late, then early, and now and then skip one."""
        now = self.now()
        timer = self.data["timer"]
        text, until = self.message
        return (int(self.elapsed()) if timer else 0, int(now // 60), self.today(), bool(text) and now < until)

    def window_title(self):
        timer = self.data["timer"]
        if not timer:
            return "Study Log"
        return "%s%s - Study Log" % ("" if timer["startedAt"] else "Paused ", clock_text(self.elapsed()))

    def check_disk(self):
        """Pick up changes made by another window or edition."""
        if self.modal is not None:
            return False
        stamp = self.store.stamp()
        if stamp == self.stamp:
            return False
        try:
            self.data = self.store.load()
        except DataError as error:
            self.stamp = stamp
            self.flash("The data file cannot be read: %s" % error, 10)
            return True
        self.stamp = stamp
        self.version += 1
        return True

    def run(self, term, screen):
        shown, title, dirty = None, None, True
        while not self.quit:
            size = term.size()
            if size != self.size:
                self.size = size
                screen.forget()
                dirty = True
            if time.time() - self.checked > 1:
                self.checked = time.time()
                dirty = self.check_disk() or dirty
            if dirty or self.signature() != shown:
                shown = self.signature()
                out = screen.draw(self.draw())
                if out:
                    term.write(out)
                text = self.window_title()
                if text != title:
                    title = text
                    term.title(text)
                dirty = False
            for k in term.read_keys(0.1):
                self.on_key(k)
                dirty = True
                if self.quit:
                    break


def typed_path(text):
    """The path somebody typed into a form: quotes around it are taken off and ~ stands for the home folder."""
    path = Path(text.strip().strip("\"'"))
    try:
        return path.expanduser()
    except RuntimeError:  # "~somebody" when nobody of that name exists: keep it as it was typed
        return path


def encodable(text="\u2588\u2500\u25cf"):
    try:
        text.encode(sys.stdout.encoding or "ascii")
        return True
    except (UnicodeEncodeError, LookupError):
        return False


def web_edition_running(path, ports=range(8765, 8775)):
    """The design of a Study Log web edition that is serving this data file right now, or None."""
    for port in ports:
        try:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open("http://127.0.0.1:%d/api/ping" % port, timeout=0.3) as reply:
                info = json.load(reply)
            if info.get("app") == "study-log" and info.get("data") == str(path):
                return info.get("design") or "minimal"
        except Exception:  # nothing there, or not a copy we can talk to
            continue
    return None


def stop_with(message):
    print(message)
    if os.name == "nt" and sys.stdin and sys.stdin.isatty():
        input("Press Enter to close this window.")  # otherwise a double-clicked window vanishes
    sys.exit(1)


def terminate(*_):
    raise SystemExit(0)  # unwinds through "with Terminal()", so the screen and the keyboard are given back


def main(argv=None):
    parser = argparse.ArgumentParser(description="Offline study chronometer for the terminal.")
    parser.add_argument("--data", type=Path, default=Path(__file__).resolve().with_name("study_data.json"),
                        help="where to keep your data")
    parser.add_argument("--colors", choices=["auto", "24", "256", "16", "0"], default="auto",
                        help="how many colours your terminal can show (default: detect)")
    parser.add_argument("--no-color", action="store_true", help="no colours, only bold, underline and reverse video")
    parser.add_argument("--ascii", action="store_true", help="draw with plain ASCII characters only")
    args = parser.parse_args(argv)
    path = args.data.resolve()

    other = web_edition_running(path)
    if other:
        stop_with("The %s edition of Study Log is already running on this data. Close its window "
                  "(or press Ctrl+C in it), then start this one again." % other.capitalize())
    try:
        store = Store(path)
        store.load()
    except DataError as error:
        stop_with("Could not read your data: %s. Nothing has been overwritten." % error)
    depth = 0 if args.no_color else detect_depth(args.colors)
    for name in ("SIGTERM", "SIGHUP"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), terminate)
    app = App(store, size=Terminal().size(), depth=depth, ascii_only=args.ascii or not encodable())
    try:
        with Terminal() as term:
            app.run(term, Screen(Colours(depth), app.ascii_only))
    except TerminalError as error:
        stop_with(str(error))
    except KeyboardInterrupt:
        pass
    timer = app.data["timer"]
    if timer:
        print("The chronometer is still %s (%s). It keeps its time while this window is closed; "
              "start Study Log again to continue." % ("running" if timer["startedAt"] else "paused", clock_text(app.elapsed())))
    else:
        print("Your data is saved in %s" % path)


if __name__ == "__main__":
    main()
