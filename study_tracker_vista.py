#!/usr/bin/env python3
"""Study Log, Vista edition: the same offline study chronometer, in a glossy glass-and-chrome look.

Run:   python study_tracker_vista.py
Stop:  press Ctrl+C in this window (or close the window)

It keeps its data in the same files as study_tracker.py, so you can switch between the two looks
whenever you like (just not both at once):
    study_data.json   subjects (hours, exam dates), sessions and settings
    study_backups/    one automatic backup per day (the last 14 are kept)

Needs Python 3.8 or newer. No packages to install and no internet connection.
"""

import argparse
import json
import math
import os
import shutil
import sys
import threading
import time
import urllib.request
import webbrowser
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SCRIPT_NAME = Path(__file__).name
VERSION = 6
DESIGN = "vista"  # the Minimal edition (study_tracker.py) has the same data and features with another look
MAX_BODY = 20 * 1024 * 1024
KEEP_BACKUPS = 14
# The page is not allowed to contact anything except this script.
PAGE_POLICY = ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
               "connect-src 'self'; img-src data:; frame-ancestors 'none'")


class Conflict(Exception):
    pass


def check_shape(data):
    if (not isinstance(data, dict) or not isinstance(data.get("rev"), int) or isinstance(data.get("rev"), bool)
            or not isinstance(data.get("subjects"), list) or not isinstance(data.get("sessions"), list)):
        raise ValueError("not a Study Log data file")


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


def finite(x):
    """x with NaN and the infinities as null: JSON has no words for them, so the page could not read them."""
    if isinstance(x, float) and not math.isfinite(x):
        return None
    if isinstance(x, list):
        return [finite(v) for v in x]
    if isinstance(x, dict):
        return {k: finite(v) for k, v in x.items()}
    return x


def read_json(text):
    """JSON text as Python values; ValueError when it is not JSON or is nested too deeply."""
    try:
        data = json.loads(text)
    except RecursionError:
        raise ValueError("nested too deeply") from None
    if too_deep(data):
        raise ValueError("nested too deeply")
    return data


class Store:
    def __init__(self, path):
        self.path = path
        self.backups = path.parent / "study_backups"
        self.lock = threading.Lock()

    def load(self):
        if not self.path.exists():
            return {"rev": 0, "subjects": [], "sessions": [], "timer": None}
        with open(self.path, encoding="utf-8") as handle:
            data = read_json(handle.read())
        check_shape(data)
        return data

    def backup(self):
        """Once a day, keep a copy of the data as it was before that day's first change."""
        target = self.backups / ("%s-%s.json" % (self.path.stem, date.today().isoformat()))
        if not self.path.exists() or target.exists():
            return
        self.backups.mkdir(exist_ok=True)
        shutil.copyfile(self.path, target)
        for old in sorted(self.backups.glob(self.path.stem + "-????-??-??.json"))[:-KEEP_BACKUPS]:
            old.unlink()

    def save(self, data):
        check_shape(data)
        if data.get("version") != VERSION:
            # A tab still open from the older version would drop things it does not know about.
            raise ValueError("this page is from an older version: reload it")
        with self.lock:
            current = self.load()  # raises if the file is damaged, so it is never overwritten
            if data["rev"] != current["rev"]:
                raise Conflict()
            data["rev"] += 1
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.backup()
            temp = self.path.with_suffix(".tmp")
            with open(temp, "w", encoding="utf-8") as handle:
                json.dump(data, handle, ensure_ascii=False, indent=1)
                handle.flush()
                os.fsync(handle.fileno())
            replace_file(temp, self.path)
            return data["rev"]


PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Study Log</title>
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Cdefs%3E%3ClinearGradient id='a' x1='0' y1='0' x2='0' y2='1'%3E%3Cstop offset='0' stop-color='%23fff'/%3E%3Cstop offset='.5' stop-color='%23d3dae3'/%3E%3Cstop offset='1' stop-color='%239aa5b3'/%3E%3C/linearGradient%3E%3C/defs%3E%3Crect x='13' y='1' width='6' height='5' rx='1' fill='url(%23a)' stroke='%234b5562'/%3E%3Ccircle cx='16' cy='18' r='12' fill='url(%23a)' stroke='%233d4653' stroke-width='1.6'/%3E%3Ccircle cx='16' cy='18' r='9' fill='%23fffdf3' stroke='%238c95a2'/%3E%3Cpath d='M16 18v-7' stroke='%23d3261b' stroke-width='2.2' stroke-linecap='round'/%3E%3Ccircle cx='16' cy='18' r='1.8' fill='%23222c3a'/%3E%3C/svg%3E">
<script>
if (!document.documentElement.dataset.theme)
  document.documentElement.dataset.theme = matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
</script>
<style>
:root{color-scheme:light;
 --ui:"Segoe UI","Open Sans",Tahoma,Verdana,"DejaVu Sans",sans-serif;
 --head:Georgia,"Times New Roman",Gelasio,"Liberation Serif",serif;
 --mono:"Lucida Console","Courier New","Liberation Mono",monospace;
 /* ink and paper */
 --ink:#18212f;--soft:#546178;--navy:#0c2e78;--link:#0a3cbf;--link-hover:#c43a00;
 --page:#fff;--well:#f2f6fc;--well-2:#e4edf9;--rule:#aebdd3;--rule-soft:#d4deee;
 --strip-1:#f9fbfe;--strip-2:#d9e6f6;--strip-3:#cddff4;--strip-line:#a6bbd9;--strip-ink:#12337f;
 --pane-1:#f8fbff;--pane-2:#dae7f7;
 --sel-1:#f4faff;--sel-2:#cde3fa;--sel-line:#84b1e4;
 /* the glass of the window frame */
 --glass-1:rgba(176,212,252,.8);--glass-2:rgba(92,146,224,.86);--glass-edge:rgba(255,255,255,.75);
 --glass-ink:#08193a;--glass-glow:#fff;--frame-line:rgba(6,24,58,.72);--sheen:rgba(255,255,255,.22);
 /* glossy buttons: top, upper middle, lower middle, bottom */
 --bt-1:#fcfcfc;--bt-2:#eeeeee;--bt-3:#dcdcdc;--bt-4:#cbcbcb;--bt-line:#6c7176;--bt-ink:#101010;
 --bh-1:#eff9ff;--bh-2:#dbf1fd;--bh-3:#bfe7fd;--bh-4:#a2d8f7;--bh-line:#3879ad;
 --bp-1:#d4eaf8;--bp-2:#b9def3;--bp-3:#8ac7ea;--bp-4:#5cade0;--bp-line:#2b628c;
 --pr-1:#3578bf;--pr-2:#1d66b1;--pr-3:#12569c;--pr-4:#104c8d;--pr-line:#0a3a70;
 --go-1:#298822;--go-2:#197314;--go-3:#156b12;--go-4:#12600f;--go-line:#0b440a;
 --ghost:#fff;
 /* subjects, series and the study calendar */
 --c0:#2f6fb5;--c1:#cb6a2c;--c2:#00917c;--c3:#b58200;--c4:#c4558d;--c5:#3f8a2a;--c6:#6f55b8;--c7:#bb3b40;--none:#8d93a0;
 --h0:#e9eff8;--h1:#93b8e8;--h2:#5c97dc;--h3:#2a6bc0;--h4:#0f438a;
 --bar-1:#7bb7f6;--bar-2:#3d8be0;--bar-3:#2a72cd;--bar-line:#1b559f;
 --up:#1f7a1f;--down:#a15600;--danger:#b3261a;
 --ok-1:#f2fcec;--ok-2:#d2f1c5;--ok-line:#68b658;--ok-ink:#176a17;
 --warm-1:#fffce3;--warm-2:#fbe99a;--warm-line:#d9ad00;--warm-ink:#7a5600;
 --hot-1:#fff1ef;--hot-2:#fac6bd;--hot-line:#dc5649;--hot-ink:#a01212;
 --tip:#ffffe1;--tip-line:#767676;--tip-ink:#111;
 --arrow:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='10' height='6'%3E%3Cpath d='M0 0h10L5 6z' fill='%23324a73'/%3E%3C/svg%3E");
 /* the stopwatch */
 --m1:#ffffff;--m2:#c3cad3;--m3:#f4f6f9;--m4:#8a94a0;--m5:#dfe4ea;--m6:#a4adb8;--case-line:#4b5562;
 --d1:#ffffff;--d2:#f6f4ea;--d3:#dedbcb;--d-ink:#1c2430;--d-soft:#5d6675;--d-sub:#e6e3d5;--d-sub2:#f9f8f2;--d-red:#d8281c;--d-hand:#222c3a;--d-hand2:#4a586c;--d-well:#262d37;
 /* the digital display */
 --lcd-1:#ccd9b7;--lcd-2:#b0c19a;--lcd-ink:#19230f;--lcd-ghost:rgba(25,35,15,.085);--lcd-shadow:rgba(25,35,15,.26);--lcd-glow:transparent;--lcd-case-1:#6f767f;--lcd-case-2:#383d44;--lcd-case-3:#202429}
:root[data-theme=dark]{color-scheme:dark;
 --ink:#e6edf8;--soft:#9eafc8;--navy:#a8cdff;--link:#86bbff;--link-hover:#ffb27a;
 --page:#141b27;--well:#1a2333;--well-2:#212d42;--rule:#37486a;--rule-soft:#26344d;
 --strip-1:#2d3c58;--strip-2:#1f2c44;--strip-3:#1a263c;--strip-line:#3d5075;--strip-ink:#b9d6ff;
 --pane-1:#18212f;--pane-2:#101722;
 --sel-1:#2a3c5c;--sel-2:#223250;--sel-line:#4f74ad;
 --glass-1:rgba(40,60,100,.82);--glass-2:rgba(14,24,48,.9);--glass-edge:rgba(150,190,255,.38);
 --glass-ink:#eef5ff;--glass-glow:#02112e;--frame-line:rgba(0,0,0,.85);--sheen:rgba(150,190,255,.1);
 --bt-1:#5d697e;--bt-2:#47536a;--bt-3:#323d52;--bt-4:#283245;--bt-line:#0b111c;--bt-ink:#eef3fb;
 --bh-1:#6f8fbf;--bh-2:#4f74a9;--bh-3:#37588a;--bh-4:#2d4c7a;--bh-line:#8db8f2;
 --bp-1:#4f78b0;--bp-2:#3b63a0;--bp-3:#27508c;--bp-4:#1f4478;--bp-line:#0a1a33;
 --pr-1:#3377c6;--pr-2:#2a76c9;--pr-3:#1d61b7;--pr-4:#1a55a3;--pr-line:#0a2a57;
 --go-1:#2c8625;--go-2:#1f7819;--go-3:#1b6a16;--go-4:#175e12;--go-line:#0b3a08;
 --ghost:#0d1420;
 --c0:#4a8fd6;--c1:#d9742f;--c2:#1aa38c;--c3:#bd8a10;--c4:#d4649c;--c5:#4f9e38;--c6:#8f78d6;--c7:#da585c;--none:#7e8799;
 --h0:#1d2738;--h1:#25508a;--h2:#3478c8;--h3:#5aa0f0;--h4:#b5dcff;
 --bar-1:#6aaaf0;--bar-2:#3a86dd;--bar-3:#2a6fc8;--bar-line:#0e3a78;
 --up:#6fd073;--down:#f0b14d;--danger:#ff8c82;
 --ok-1:#1b3d2a;--ok-2:#12311f;--ok-line:#3c8a4f;--ok-ink:#8ee3a8;
 --warm-1:#46380f;--warm-2:#352a09;--warm-line:#a98617;--warm-ink:#f6d36d;
 --hot-1:#4f1d20;--hot-2:#3c1316;--hot-line:#c0524a;--hot-ink:#ffaba3;
 --arrow:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='10' height='6'%3E%3Cpath d='M0 0h10L5 6z' fill='%23b9d6ff'/%3E%3C/svg%3E");
 --m1:#d6dde6;--m2:#7b8591;--m3:#b2bac6;--m4:#4a535e;--m5:#8d97a4;--m6:#5b6571;--case-line:#06090e;
 --d1:#222c3e;--d2:#151d2b;--d3:#0b111b;--d-ink:#e9eff8;--d-soft:#9fb1c9;--d-sub:#0d1420;--d-sub2:#1a2434;--d-red:#ff5a3c;--d-hand:#e7f3ff;--d-hand2:#bcd2ea;--d-well:#05080d;
 --lcd-1:#3fc3a8;--lcd-2:#2aa58f;--lcd-ink:#02221b;--lcd-ghost:rgba(2,34,27,.14);--lcd-shadow:rgba(180,255,240,.35);--lcd-glow:rgba(150,255,230,.55);--lcd-case-1:#4b5360;--lcd-case-2:#262c36;--lcd-case-3:#12161c}

*{box-sizing:border-box}
html{background:var(--page)}
body{margin:0;min-height:100vh;color:var(--ink);font:14px/1.45 var(--ui);overflow-wrap:break-word}
::-webkit-scrollbar{width:16px;height:16px}
::-webkit-scrollbar-track{background:linear-gradient(90deg,var(--well-2),var(--page))}
::-webkit-scrollbar-thumb{border:1px solid var(--strip-line);border-radius:3px;background:linear-gradient(90deg,var(--strip-1),var(--strip-3) 50%,var(--strip-2) 51%,var(--strip-1))}
::-webkit-scrollbar-corner{background:var(--well-2)}
h1,h2,h3,p{margin:0}
p{margin:4px 0}
a,.link{color:var(--link)}
.soft{color:var(--soft);font-size:13px}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%);white-space:nowrap}
.icon{width:18px;height:18px;flex:none;display:inline-block;vertical-align:middle}
:focus-visible{outline:2px solid #2f80e0;outline-offset:2px}
hr{border:0;border-top:1px solid var(--rule);border-bottom:1px solid var(--ghost);height:0;margin:14px 0}

/* ---------- the page ---------- */
.defs{position:absolute;width:0;height:0;overflow:hidden}
.client{display:flex;flex-direction:column;min-height:100vh;background:var(--page)}
.commandbar{display:flex;align-items:center;gap:6px 12px;flex-wrap:wrap;padding:5px 12px;border-bottom:1px solid var(--strip-line);
 background:linear-gradient(#fdfeff,var(--strip-1) 45%,var(--strip-2) 52%,var(--strip-1))}
:root[data-theme=dark] .commandbar{background:linear-gradient(var(--strip-1),var(--strip-2) 50%,var(--strip-3) 52%,var(--strip-2))}
.cmds{display:flex;align-items:center;gap:6px;flex:1;min-width:0;flex-wrap:wrap}
.tools{display:flex;align-items:center;gap:8px;margin-left:auto}
.commandbar .cb-note{margin-left:auto;padding-right:6px;font-size:12px;color:var(--soft)}
.cbtn{display:inline-flex;align-items:center;gap:7px;min-height:26px;padding:2px 11px 2px 8px;border:1px solid transparent;border-radius:3px;background:none;color:var(--ink);font:inherit;cursor:pointer}
.cbtn:hover{border-color:var(--sel-line);background:linear-gradient(var(--sel-1),var(--sel-2));box-shadow:inset 0 0 0 1px rgba(255,255,255,.55)}
.cbtn:active{background:var(--sel-2)}
.split-pane{display:grid;grid-template-columns:216px minmax(0,1fr);flex:1}
.pane{background:linear-gradient(90deg,var(--pane-1),var(--pane-2));border-right:1px solid var(--strip-line)}
.pane-in{position:sticky;top:0;padding-bottom:14px}
.brand{display:flex;align-items:center;gap:11px;padding:16px 14px 12px}
.brand .icon{width:46px;height:46px;filter:drop-shadow(0 2px 2px rgba(20,40,80,.4))}
.brand strong{display:block;font:700 21px/1.1 var(--head);font-style:italic;color:var(--navy);text-shadow:1px 1px 0 var(--ghost),2px 2px 2px rgba(12,46,120,.22)}
.brand span{display:block;font-size:11px;line-height:1.25;color:var(--soft);margin-top:2px}
nav{display:flex;flex-direction:column;gap:2px;padding:6px 8px 8px;border-top:1px solid var(--strip-line);box-shadow:inset 0 1px 0 var(--ghost)}
nav button{display:flex;align-items:center;gap:10px;min-height:36px;padding:4px 10px;border:1px solid transparent;border-radius:3px;background:none;
 color:var(--link);font:inherit;font-size:14px;text-align:left;cursor:pointer;text-decoration:underline;text-decoration-color:color-mix(in srgb,var(--link) 40%,transparent);text-underline-offset:3px}
nav button .icon{width:22px;height:22px}
nav button:hover{border-color:var(--sel-line);background:linear-gradient(var(--sel-1),var(--sel-2));color:var(--link-hover)}
nav button[aria-current=page]{border-color:var(--sel-line);background:linear-gradient(var(--sel-1),var(--sel-2) 48%,var(--sel-line) 160%);
 color:var(--ink);font-weight:600;text-decoration:none;box-shadow:inset 0 0 0 1px rgba(255,255,255,.35)}
.widgets{padding:0 8px;display:grid;gap:12px}
.widget{border:1px solid var(--strip-line);border-radius:3px;background:var(--page);box-shadow:inset 0 0 0 1px var(--ghost)}
.widget h3{padding:3px 9px;font:700 12px var(--ui);color:var(--strip-ink);background:linear-gradient(var(--strip-1),var(--strip-2));border-bottom:1px solid var(--strip-line);border-radius:2px 2px 0 0}
.widget .w-body{padding:9px 8px;text-align:center}
.widget .w-note{margin-top:7px;font-size:11px;line-height:1.3;color:var(--soft)}
.odo{display:inline-flex;border:2px inset #8b95a5;border-radius:3px;background:#000;box-shadow:0 1px 0 var(--ghost)}
.odo span{display:grid;place-items:center;width:21px;height:30px;font:700 20px var(--mono);color:#f4f4f4;background:linear-gradient(#323232,#000 52%,#1d1d1d);border-right:1px solid #505050}
.odo span:last-child{border-right:0}
.widget .stamp{font:600 13px var(--ui);color:var(--ink)}
main{min-width:0;padding:22px max(26px,calc((100% - 1000px) / 2)) 36px;background:var(--page)}
.statusbar{position:sticky;bottom:0;z-index:5;display:flex;align-items:center;gap:12px;height:28px;padding:0 10px;border-top:1px solid var(--strip-line);font-size:12px;color:var(--soft);
 background:linear-gradient(var(--strip-1),var(--strip-2))}
.ticker{flex:1;min-width:0;overflow:hidden;height:20px;line-height:19px;border:1px solid var(--strip-line);border-radius:2px;background:var(--page);box-shadow:inset 0 1px 2px rgba(0,0,0,.12);color:var(--ink);white-space:nowrap}
.track{display:inline-flex;animation:slide linear infinite;will-change:transform}
.track span{white-space:pre}
.ticker:hover .track{animation-play-state:paused}
@keyframes slide{to{transform:translateX(-50%)}}
.best{white-space:nowrap}
#banner{position:sticky;top:0;z-index:20;padding:8px 16px;text-align:center;color:#fff;font-weight:600;background:linear-gradient(#e85a4a,#c0301f 50%,#a82414 52%,#c43322);border-bottom:1px solid #6b120a}

/* ---------- page headings and panels ---------- */
.row{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.page{display:flex;justify-content:space-between;align-items:flex-end;gap:12px;flex-wrap:wrap;margin:0 0 18px;padding:0 0 10px;border-bottom:1px solid var(--rule);box-shadow:0 1px 0 var(--ghost)}
h1{font:700 30px/1.12 var(--head);color:var(--navy);text-shadow:1px 1px 0 var(--ghost),2px 2px 3px rgba(12,46,120,.22)}
.page .eyebrow{margin-top:3px;font-size:13px;color:var(--soft)}
h2{font:700 17px/1.3 var(--ui);color:var(--navy);overflow-wrap:anywhere}
.card{--pad:16px;position:relative;min-width:0;padding:var(--pad);background:var(--page);border:1px solid var(--strip-line);border-radius:5px;
 box-shadow:inset 0 0 0 1px var(--ghost),0 1px 3px rgba(20,50,100,.2)}
.card>.eyebrow:first-child,.card>h2:first-child,.card>.subject-head:first-child{display:block;margin:calc(var(--pad)*-1) calc(var(--pad)*-1) 12px;padding:6px var(--pad);
 font:700 13px/1.35 var(--ui);color:var(--strip-ink);text-shadow:0 1px 0 var(--ghost);border-radius:4px 4px 0 0;
 background:linear-gradient(var(--strip-1) 0,var(--strip-2) 49%,var(--strip-3) 51%,var(--strip-2));border-bottom:1px solid var(--strip-line)}
.card>h2:first-child{font-size:14px}
.figure{font:700 27px/1.15 var(--ui);color:var(--navy);margin:2px 0;text-shadow:1px 1px 0 var(--ghost)}
.stack{display:grid;gap:16px;min-width:0}
.duo{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px;margin-top:16px;align-items:start}
@media (max-width:860px){.duo{grid-template-columns:minmax(0,1fr)}}
.dot{display:inline-block;flex:none;width:12px;height:12px;margin-right:8px;border-radius:50%;vertical-align:-1px;border:1px solid rgba(0,0,0,.4);
 background:radial-gradient(circle at 32% 26%,rgba(255,255,255,.95) 0 14%,rgba(255,255,255,0) 44%),radial-gradient(circle at 50% 118%,rgba(255,255,255,.5),rgba(255,255,255,0) 58%),var(--orb)}
.line{display:flex;justify-content:space-between;align-items:baseline;gap:12px;padding:6px 0;border-top:1px dotted var(--rule)}
.line:first-child{border-top:0}
.line>span:first-child{min-width:0;overflow-wrap:anywhere}
.line>:last-child{text-align:right}
.split{margin-top:8px}
.up{color:var(--up)}.down{color:var(--down)}
.empty{display:flex;align-items:flex-start;gap:14px;padding:20px 22px;border:1px solid var(--strip-line);border-radius:5px;background:linear-gradient(var(--well),var(--page));box-shadow:inset 0 0 0 1px var(--ghost)}
.empty .icon{width:40px;height:40px}
.empty h2{margin-bottom:3px}
.empty .btn{margin-top:12px}
.empty>div{min-width:0}
.burst{display:inline-block;padding:5px 9px 4px;font:italic 700 11px/1 var(--ui);letter-spacing:.02em;color:#c00000;background:#ffe500;
 clip-path:polygon(50% 0,60% 14%,78% 6%,80% 24%,98% 28%,88% 44%,100% 58%,82% 66%,86% 86%,66% 82%,54% 100%,42% 84%,24% 94%,22% 74%,4% 70%,14% 52%,0% 38%,18% 32%,20% 12%,38% 20%);
 transform:rotate(-8deg);vertical-align:middle}

/* ---------- buttons and fields ---------- */
button,input,select{font:inherit;color:inherit}
.btn{display:inline-flex;align-items:center;justify-content:center;gap:7px;min-height:30px;padding:4px 16px;border:1px solid var(--bt-line);border-radius:4px;cursor:pointer;white-space:nowrap;
 color:var(--bt-ink);text-shadow:0 1px 0 rgba(255,255,255,.55);font-weight:500;
 background:linear-gradient(var(--bt-1) 0,var(--bt-2) 49%,var(--bt-3) 51%,var(--bt-4) 100%);
 box-shadow:inset 0 0 0 1px rgba(255,255,255,.7),0 1px 2px rgba(0,0,0,.22)}
:root[data-theme=dark] .btn{text-shadow:0 -1px 0 rgba(0,0,0,.5);box-shadow:inset 0 0 0 1px rgba(255,255,255,.14),0 1px 2px rgba(0,0,0,.5)}
.btn:hover{border-color:var(--bh-line);background:linear-gradient(var(--bh-1) 0,var(--bh-2) 49%,var(--bh-3) 51%,var(--bh-4) 100%);
 box-shadow:inset 0 0 0 1px rgba(255,255,255,.65),0 0 6px rgba(70,160,235,.65)}
.btn:active{border-color:var(--bp-line);background:linear-gradient(var(--bp-1) 0,var(--bp-2) 49%,var(--bp-3) 51%,var(--bp-4) 100%);box-shadow:inset 0 2px 4px rgba(0,0,0,.35)}
.btn.primary,.btn.go{color:#fff;text-shadow:0 -1px 0 rgba(0,0,0,.45);font-weight:600}
.btn.primary{border-color:var(--pr-line);background:linear-gradient(var(--pr-1) 0,var(--pr-2) 49%,var(--pr-3) 51%,var(--pr-4) 100%);box-shadow:inset 0 0 0 1px rgba(255,255,255,.35),0 1px 2px rgba(0,0,0,.3)}
.btn.go{border-color:var(--go-line);background:linear-gradient(var(--go-1) 0,var(--go-2) 49%,var(--go-3) 51%,var(--go-4) 100%);box-shadow:inset 0 0 0 1px rgba(255,255,255,.4),0 1px 2px rgba(0,0,0,.3)}
.btn.go .icon path{fill:#fff;stroke:#d9f7d3}
.btn.primary .icon path{stroke:#fff}
.btn.primary:hover,.btn.go:hover{filter:brightness(1.05) saturate(1.1);box-shadow:inset 0 0 0 1px rgba(255,255,255,.5),0 0 7px rgba(90,190,255,.8)}
.btn.primary:active,.btn.go:active{filter:brightness(.9);box-shadow:inset 0 2px 5px rgba(0,0,0,.45)}
.btn.danger{color:var(--danger)}
.btn.mini{min-height:24px;padding:1px 10px;font-size:13px}
.btn.big{min-height:40px;padding:6px 20px;font-size:15px}
.btn.square{padding:4px 10px}
.btn:disabled,.btn:disabled:hover{cursor:default;filter:none;color:#8a8f96;border-color:#a9aeb4;text-shadow:none;box-shadow:none;background:linear-gradient(#f6f6f6,#e9e9e9)}
:root[data-theme=dark] .btn:disabled{color:#6f7b8f;border-color:#2b3548;background:linear-gradient(#2c3648,#232c3b)}
.link{display:inline-flex;align-items:center;gap:4px;min-height:26px;padding:1px 4px;border:0;border-radius:3px;background:none;color:var(--link);cursor:pointer;text-decoration:underline;text-underline-offset:2px}
.link:hover{color:var(--link-hover)}
.link.close{text-decoration:none;color:var(--danger)}
.link:disabled{color:var(--soft);cursor:default}
input,select{min-width:0;padding:5px 9px;color:var(--ink);background:var(--page);border:1px solid var(--bt-line);border-radius:3px;box-shadow:inset 0 1px 3px rgba(0,0,0,.16)}
:root[data-theme=dark] input,:root[data-theme=dark] select{border-color:#52668c;background:#0d1522}
input:focus,select:focus{outline:none;border-color:#3a8ae6;box-shadow:0 0 0 2px rgba(70,150,240,.45),inset 0 1px 3px rgba(0,0,0,.16)}
select{appearance:none;-webkit-appearance:none;min-height:30px;padding-right:30px;cursor:pointer;
 background:var(--arrow) no-repeat right 10px center,linear-gradient(var(--bt-1),var(--bt-3));background-color:var(--page)}
:root[data-theme=dark] select{background:var(--arrow) no-repeat right 10px center,linear-gradient(#27324a,#1a2336)}
.seg{display:inline-flex;flex-wrap:wrap;gap:0;border:1px solid var(--bt-line);border-radius:4px;overflow:hidden;box-shadow:0 1px 2px rgba(0,0,0,.2)}
.seg button{min-height:28px;padding:3px 14px;border:0;border-left:1px solid var(--bt-line);cursor:pointer;color:var(--bt-ink);font-weight:500;text-shadow:0 1px 0 rgba(255,255,255,.5);
 background:linear-gradient(var(--bt-1) 0,var(--bt-2) 49%,var(--bt-3) 51%,var(--bt-4) 100%)}
:root[data-theme=dark] .seg button{text-shadow:0 -1px 0 rgba(0,0,0,.5)}
.seg button:first-child{border-left:0}
.seg button:hover{background:linear-gradient(var(--bh-1) 0,var(--bh-2) 49%,var(--bh-3) 51%,var(--bh-4) 100%)}
.seg button[aria-pressed=true]{color:#fff;text-shadow:0 -1px 0 rgba(0,0,0,.5);background:linear-gradient(var(--pr-4),var(--pr-3) 48%,var(--pr-2) 52%,var(--pr-1));box-shadow:inset 0 2px 4px rgba(0,0,0,.4)}
.seg button:focus-visible{outline-offset:-3px}
.tools .seg{border-color:rgba(8,30,70,.7);background:rgba(255,255,255,.25)}
.tools .seg button{display:inline-flex;align-items:center;gap:6px;min-height:26px;padding:2px 11px 2px 8px;font-size:13px}
.tools .seg .icon{width:16px;height:16px}

/* ---------- the chronometer ---------- */
.chrono-card{--pad:0;padding:0;overflow:hidden;container-type:inline-size;border-color:var(--frame-line);box-shadow:0 0 0 1px var(--glass-edge),0 3px 10px rgba(10,40,100,.3)}
.chrono-card .card-head{display:flex;align-items:center;gap:12px;padding:6px 14px 7px;border-radius:4px 4px 0 0;
 background:linear-gradient(180deg,var(--glass-1),var(--glass-2));box-shadow:inset 0 0 0 1px var(--glass-edge);position:relative}
.chrono-card .card-head::before{content:"";position:absolute;inset:0;border-radius:inherit;pointer-events:none;background:linear-gradient(113deg,transparent 0 30%,var(--sheen) 30% 58%,transparent 58%)}
.card-head>div{display:flex;align-items:center;gap:12px;min-width:0;position:relative}
.card-head h2{font:600 17px/1.3 var(--ui);color:var(--glass-ink);text-shadow:0 0 8px var(--glass-glow),0 0 3px var(--glass-glow);min-width:0}
.card-head .eyebrow{display:inline-flex;align-items:center;gap:7px;padding:1px 10px 1px 7px;border-radius:11px;font:600 12px/20px var(--ui);color:#26313f;
 background:linear-gradient(#fff,#dfe6ee);border:1px solid rgba(10,30,70,.5);box-shadow:inset 0 0 0 1px rgba(255,255,255,.7)}
.card-head .eyebrow::before{content:"";width:10px;height:10px;border-radius:50%;border:1px solid rgba(0,0,0,.45);background:radial-gradient(circle at 35% 30%,#fff 0,#b6bec9 45%,#7c8794);box-shadow:inset 0 -1px 2px rgba(0,0,0,.25)}
.chrono-card[data-state=running] .eyebrow::before{background:radial-gradient(circle at 35% 30%,#e8ffd8 0,#58d63f 45%,#1f8d14);box-shadow:0 0 6px 2px rgba(80,230,60,.65)}
.chrono-card[data-state=paused] .eyebrow::before{background:radial-gradient(circle at 35% 30%,#fff6c2 0,#f4c21c 45%,#b98200);box-shadow:0 0 5px 1px rgba(245,190,30,.6)}
.chrono-body{display:grid;grid-template-columns:minmax(0,25rem) minmax(0,1fr);gap:26px;align-items:center;padding:20px 24px 22px;
 background:radial-gradient(ellipse at 30% 0,var(--well) 0,var(--page) 70%)}
.dial-box{width:100%;max-width:25rem;margin:0 auto}
.console{display:grid;grid-template-columns:minmax(0,1fr);gap:14px;min-width:0}
@container (max-width:860px){.chrono-body{grid-template-columns:minmax(0,20rem) minmax(0,1fr);gap:22px;padding:18px 20px 20px}}
@container (max-width:640px){.chrono-body{grid-template-columns:minmax(0,1fr);gap:18px;padding:16px 14px 18px}.dial-box{max-width:20rem}.console{width:100%;max-width:32rem;margin:0 auto}}
.pick,.controls{display:flex;gap:8px}
.controls{flex-wrap:wrap}
.pick select{flex:1}
.controls .btn{flex:1 1 auto}
.hint{min-height:22px;margin:0;font-size:13px}
.hint.saved{display:inline-flex;align-items:center;gap:7px;justify-self:start;padding:3px 10px;color:var(--tip-ink);background:var(--tip);border:1px solid var(--tip-line);border-radius:3px;box-shadow:1px 1px 3px rgba(0,0,0,.28)}
:root[data-theme=dark] .hint.saved{color:#111}
@media (hover:none){.keys{visibility:hidden}}

/* the stopwatch */
.dial{position:relative;width:100%;aspect-ratio:420/440;user-select:none}
.dial svg{position:absolute;inset:0;width:100%;height:100%;overflow:visible}
.dial .hand,.dial .glass{pointer-events:none}
.dial .hand{will-change:transform}
.dial.fly .hand{transition:transform .6s cubic-bezier(.55,0,.2,1)}
@media (prefers-reduced-motion:reduce){.dial.fly .hand{transition:none}}
.dial .drop{fill:rgba(0,16,44,.45);filter:url(#v-blur)}
.dial .ring-line{fill:none;stroke:var(--case-line);stroke-width:11.5}
.dial .ring{fill:none;stroke:url(#v-case);stroke-width:8.6}
.dial .ring-edge{fill:none;stroke:var(--case-line);stroke-width:.9;opacity:.8}
.dial .case{fill:url(#v-case);stroke:var(--case-line);stroke-width:1.6}
.dial .case-hi{fill:none;stroke:rgba(255,255,255,.7);stroke-width:1.2}
.dial .knurl{fill:none;stroke:rgba(0,0,0,.3);stroke-width:1.5}
.dial .bezel{fill:url(#v-bezel);stroke:var(--case-line);stroke-width:1.1}
.dial .well{fill:var(--d-well);stroke:rgba(0,0,0,.6);stroke-width:1}
.dial .dial-face{fill:url(#v-dial)}
.dial .dial-shade{fill:url(#v-shade)}
.dial .turn{fill:none;stroke:var(--d-ink);stroke-width:.7;opacity:.06}
.dial .tick-s,.dial .tick-f,.dial .tick-m{fill:none;stroke:var(--d-ink)}
.dial .tick-f{stroke-width:.8;opacity:.75}
.dial .tick-s{stroke-width:1.8}
.dial .tick-m{stroke-width:3.4}
.dial .track{fill:none;stroke:var(--d-ink);stroke-width:.9}
.dial .num{fill:var(--d-ink);font:700 21px var(--ui);text-anchor:middle;dominant-baseline:central}
.dial .snum{fill:var(--d-ink);font:700 10px var(--ui);text-anchor:middle;dominant-baseline:central}
.dial .brand-t{fill:var(--d-ink);font:700 italic 17px var(--head);letter-spacing:.04em;text-anchor:middle}
.dial .cap{fill:var(--d-soft);font:600 8.5px var(--ui);letter-spacing:.16em;text-anchor:middle}
.dial .sub{fill:url(#v-sub);stroke:rgba(0,0,0,.45);stroke-width:1.2}
.dial .sub-hi{fill:none;stroke:rgba(255,255,255,.65);stroke-width:1}
.dial .sub-tick{fill:none;stroke:var(--d-ink);stroke-width:1.2}
.dial .crown .cap-body,.dial .pusher .cap-body{fill:url(#v-crown);stroke:var(--case-line);stroke-width:1.1}
.dial .crown .ridge{stroke:rgba(0,0,0,.32);stroke-width:1.3}
.dial .crown,.dial .pusher{cursor:pointer}
.dial .crown:active{transform:translate(0,3px)}
.dial .pusher:active{transform:translate(0,3px)}
.dial .needle{stroke:var(--d-red);stroke-width:2.3;stroke-linecap:round}
.dial .tail{stroke:var(--d-red);stroke-width:5;stroke-linecap:round}
.dial .weight{fill:var(--d-red)}
.dial .hub{fill:url(#v-case);stroke:var(--case-line);stroke-width:1}
.dial .hub-dot{fill:var(--d-red);stroke:rgba(0,0,0,.4);stroke-width:.6}
.dial .blade{fill:url(#v-steel);stroke:rgba(0,0,0,.55);stroke-width:.7}
.dial .shade *{fill:rgba(0,12,32,.3);stroke:rgba(0,12,32,.3)}
.dial .shade .hub{stroke-width:0}
.dial .glare{fill:url(#v-glass)}
.dial .rim{fill:none;stroke:url(#v-rim);stroke-width:2.4}

/* the digital display */
.lcd{min-width:0;padding:9px;border-radius:13px;background:linear-gradient(var(--lcd-case-1),var(--lcd-case-2) 20%,var(--lcd-case-3));
 box-shadow:inset 0 1px 0 rgba(255,255,255,.35),0 3px 8px rgba(0,0,0,.4),0 0 0 1px #0d1014}
.lcd-screen{position:relative;overflow:hidden;padding:9px 18px 9px;border-radius:7px;background:linear-gradient(var(--lcd-1),var(--lcd-2));
 box-shadow:inset 0 3px 9px rgba(0,0,0,.45),inset 0 0 0 1px rgba(0,0,0,.5),0 1px 0 rgba(255,255,255,.25),0 0 26px var(--lcd-glow)}
.lcd-screen::after{content:"";position:absolute;inset:0;pointer-events:none;background:linear-gradient(168deg,rgba(255,255,255,.2) 0 24%,rgba(255,255,255,0) 24.2%)}
.lcd-top,.lcd-foot{display:flex;align-items:center;gap:12px;font:700 11px/1.2 var(--mono);letter-spacing:.1em;color:var(--lcd-ink);white-space:nowrap}
.lcd-top{justify-content:space-between;margin-bottom:6px}
.lcd-top .anns{display:flex;gap:12px}
.ann{opacity:.13}
.ann.on{opacity:1}
.lcd-sub{min-width:0;overflow:hidden;text-overflow:ellipsis;text-transform:uppercase;opacity:.85}
.lcd-foot{display:grid;margin-top:5px;font-size:10px;text-align:center;opacity:.7}
.lcd-foot span:nth-child(1){grid-column:1}
.lcd-foot span:nth-child(2){grid-column:3}
.lcd-foot span:nth-child(3){grid-column:5}
.readout{position:relative}
.digits{display:block;width:100%;height:auto;overflow:visible}
.digits .fg{fill:var(--lcd-ghost)}
.digits .sh{fill:none}
.digits .on .fg{fill:var(--lcd-ink)}
.digits .on .sh{fill:var(--lcd-shadow)}
:root[data-theme=dark] .digits .on .sh{filter:blur(3.5px)}

/* ---------- statistics ---------- */
.toolbar{display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap;margin-bottom:16px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(168px,1fr));gap:12px;margin-bottom:16px}
.tiles .card{--pad:12px}
.tiles .figure{font-size:24px;white-space:nowrap}
.pair{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px;margin-top:16px;align-items:start}
@media (max-width:980px){.pair{grid-template-columns:minmax(0,1fr)}}
.wide{margin-top:16px}
.chart{margin-top:32px}
.plot{position:relative;height:190px;margin-left:42px;border-left:1px solid var(--rule);border-bottom:1px solid var(--rule);background:linear-gradient(var(--page),var(--well))}
.chart.small .plot{height:92px}
.gridline{position:absolute;left:0;right:0;border-top:1px dotted var(--rule)}
.gridline span{position:absolute;right:100%;top:-8px;margin-right:7px;font-size:11px;line-height:16px;color:var(--soft);white-space:nowrap}
.cols,.xaxis{display:flex;gap:2px}
.cols{position:absolute;inset:0}
.col{flex:1;min-width:0;display:flex;align-items:flex-end;justify-content:center;position:relative}
.bar{position:relative;width:100%;max-width:26px;min-height:0;border:1px solid var(--bar-line);border-bottom:0;border-radius:3px 3px 0 0;
 background:linear-gradient(90deg,var(--bar-1),var(--bar-2) 40%,var(--bar-3) 60%,var(--bar-2))}
.bar::after{content:"";position:absolute;inset:0 50% 0 0;background:linear-gradient(90deg,rgba(255,255,255,.38),rgba(255,255,255,.05))}
.col:hover,.col:focus-visible{background:color-mix(in srgb,var(--sel-line) 25%,transparent)}
.col:hover::after,.col:focus-visible::after{content:attr(data-tip);position:absolute;bottom:100%;margin-bottom:6px;white-space:nowrap;color:var(--tip-ink);background:var(--tip);
 border:1px solid var(--tip-line);font-size:12px;padding:2px 8px;border-radius:2px;z-index:3;pointer-events:none;box-shadow:1px 1px 3px rgba(0,0,0,.3)}
.col:nth-child(-n+4)::after{left:0}
.col:nth-last-child(-n+4)::after{right:0}
.xaxis{margin:5px 0 0 42px;font-size:11px;color:var(--soft);height:17px}
.xaxis span{flex:1;min-width:0;display:flex;justify-content:center;white-space:nowrap}
.meter{position:relative;height:16px;margin:6px 0 10px;border:1px solid #76849b;border-radius:3px;overflow:hidden;
 background:linear-gradient(#c6cfdc,#eef2f7 40%,#fff);box-shadow:inset 0 1px 3px rgba(0,0,0,.3)}
:root[data-theme=dark] .meter{border-color:#0a0f18;background:linear-gradient(#05080d,#101826 50%,#1a2536)}
.meter>div{position:relative;height:100%;border-right:1px solid rgba(0,0,0,.4)}
.meter>div::after{content:"";position:absolute;inset:0;background:linear-gradient(rgba(255,255,255,.62) 0 48%,rgba(255,255,255,.08) 50%,rgba(0,0,0,.18) 100%)}
.calendar{overflow-x:auto;padding-bottom:8px;margin-top:12px}
.months,.heat{display:grid;grid-auto-flow:column;grid-auto-columns:13px;gap:3px;width:max-content}
.months{height:18px;font-size:11px;color:var(--soft);white-space:nowrap;padding-right:20px}
.heat{grid-template-rows:repeat(7,13px)}
.cell{display:inline-block;width:13px;height:13px;border-radius:2px;background:var(--h0);box-shadow:inset 0 0 0 1px rgba(10,40,90,.14)}
.l1{background:var(--h1)}.l2{background:var(--h2)}.l3{background:var(--h3)}.l4{background:var(--h4)}
.legend{display:flex;flex-wrap:wrap;gap:5px 14px;font-size:12px;color:var(--soft);margin-top:4px}
.legend span{display:inline-flex;align-items:center;gap:5px}
details{margin-top:16px}
summary{cursor:pointer;color:var(--link);text-decoration:underline}
table{width:100%;border-collapse:collapse;font-size:13px;margin-top:10px;border:1px solid var(--rule)}
th,td{text-align:left;padding:4px 10px;border:1px solid var(--rule-soft)}
th{color:var(--strip-ink);background:linear-gradient(var(--strip-1),var(--strip-2))}
th:last-child,td:last-child{text-align:right}

/* ---------- sessions ---------- */
.day{margin-bottom:20px}
.day-head{display:flex;align-items:center;gap:10px;margin:0 0 6px}
.day-head h2{flex:1;display:flex;align-items:center;gap:10px;font-size:15px}
.day-head h2::after{content:"";order:5;flex:1;height:1px;background:linear-gradient(90deg,var(--rule),transparent)}
.log{--pad:0;padding:0;overflow:hidden}
.lh,.entry{display:grid;grid-template-columns:minmax(0,1fr) 62px 92px auto;gap:12px;align-items:center;padding:6px 12px}
.lh{font-weight:700;font-size:13px;color:var(--strip-ink);background:linear-gradient(var(--strip-1),var(--strip-2) 50%,var(--strip-3) 52%,var(--strip-2));border-bottom:1px solid var(--strip-line)}
.lh span{position:relative}
.lh span+span::before{content:"";position:absolute;left:-7px;top:-5px;bottom:-5px;border-left:1px solid var(--strip-line)}
.lh .r,.entry .len{text-align:right}
.lh .acts{min-width:112px}
.entry{border-top:1px solid var(--rule-soft)}
.lh+.entry{border-top:0}
.entry:nth-child(even){background:var(--well)}
.entry:hover{background:linear-gradient(var(--sel-1),var(--sel-2));box-shadow:inset 0 0 0 1px var(--sel-line)}
.who{display:flex;align-items:center;min-width:0;overflow-wrap:anywhere}
.len{font:700 14px var(--mono);font-variant-numeric:tabular-nums}
.entry .row{gap:2px;min-width:112px}
@media (max-width:620px){.lh{display:none}.entry{grid-template-columns:minmax(0,1fr) auto;row-gap:2px}}

/* ---------- subjects ---------- */
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(280px,100%),1fr));gap:16px}
.subject{--pad:14px;font-size:13.5px;display:flex;flex-direction:column}
.card>.subject-head:first-child{display:flex;align-items:center;gap:2px;padding-top:4px;padding-bottom:4px}
.subject-head h2{flex:1;min-width:0;display:flex;align-items:center;font-size:15px;color:var(--strip-ink)}
.subject-head .dot{width:14px;height:14px;margin-right:9px}
.subject-line{display:flex;justify-content:space-between;align-items:baseline;gap:4px 12px;flex-wrap:wrap;color:var(--soft)}
.subject-line.hours{margin-top:auto;padding-top:4px}
.subject-line.hours strong{font:700 20px var(--ui);color:var(--navy)}
.subject-line strong{font-weight:600;color:var(--ink)}
.details{margin-top:10px;display:grid;border:1px solid var(--rule);border-radius:3px}
.details .subject-line{padding:4px 9px;border-top:1px solid var(--rule-soft)}
.details .subject-line:first-child{border-top:0}
.details .subject-line:nth-child(odd){background:var(--well)}
.subject>.btn{margin-top:14px;width:100%}

/* ---------- planner ---------- */
.next{--pad:16px;display:flex;justify-content:space-between;align-items:center;gap:18px;flex-wrap:wrap;margin-bottom:14px;border-left-width:6px;
 background:linear-gradient(var(--well),var(--page) 60%)}
.next .eyebrow{font:600 13px var(--ui);color:var(--soft)}
.next .figure{font:700 28px/1.15 var(--head);color:var(--navy)}
.next p{margin-top:2px}
.ranked{--pad:0;padding:0;margin-bottom:12px}
.rank{padding:12px 16px 14px;border-top:1px solid var(--rule-soft)}
.rank:first-child{border-top:0}
.rank:nth-child(even){background:linear-gradient(var(--page),var(--well))}
.rank-head{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.rank-name{flex:1;min-width:150px;display:flex;align-items:center;gap:6px 12px;flex-wrap:wrap}
.rank-name h2{font-size:17px;display:flex;align-items:center}
.rank-no{font:700 24px var(--head);font-style:italic;color:var(--soft);min-width:22px;text-shadow:1px 1px 0 var(--ghost)}
.facts{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));margin:10px 0 6px;border:1px solid var(--rule);border-radius:3px;overflow:hidden}
.facts>div{padding:6px 10px;border-left:1px solid var(--rule-soft);background:linear-gradient(var(--page),var(--well))}
.facts>div:first-child{border-left:0}
.facts dt{font-size:12px;color:var(--soft)}
.facts dd{margin:0;font:700 18px/1.3 var(--ui);color:var(--navy)}
.rank .meter{height:12px;margin:6px 0 4px}
@media (max-width:640px){.facts{grid-template-columns:repeat(2,minmax(0,1fr))}.facts>div:nth-child(3){border-left:0}.facts>div:nth-child(n+3){border-top:1px solid var(--rule-soft)}}
.other{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:2px 12px;align-items:center;border-top:1px dotted var(--rule);padding:7px 0}
.other:first-child{border-top:0}
.other>span:first-child{overflow-wrap:anywhere}
.pace{display:inline-flex;align-items:center;gap:6px;height:26px;padding:0 12px 0 5px;border:1px solid;border-radius:13px;font-size:13px;font-weight:600;white-space:nowrap;
 box-shadow:inset 0 0 0 1px rgba(255,255,255,.45)}
.pace .icon{width:18px;height:18px}
.pace.ok{color:var(--ok-ink);border-color:var(--ok-line);background:linear-gradient(var(--ok-1),var(--ok-2))}
.pace.warm{color:var(--warm-ink);border-color:var(--warm-line);background:linear-gradient(var(--warm-1),var(--warm-2))}
.pace.hot{color:var(--hot-ink);border-color:var(--hot-line);background:linear-gradient(var(--hot-1),var(--hot-2))}

/* ---------- dialogs ---------- */
dialog{width:min(470px,94vw);max-height:92vh;padding:0 8px 8px;overflow:visible;color:var(--ink);border:1px solid var(--frame-line);border-radius:9px 9px 5px 5px;
 background:linear-gradient(var(--glass-1),var(--glass-2) 80%);box-shadow:inset 0 0 0 1px var(--glass-edge),0 20px 60px rgba(0,10,40,.6)}
dialog::backdrop{background:rgba(4,22,56,.5);-webkit-backdrop-filter:blur(2px);backdrop-filter:blur(2px)}
.dlg-title{display:flex;align-items:center;justify-content:space-between;gap:10px;height:34px;padding-left:4px}
.dlg-title h2{font:600 15px var(--ui);color:var(--glass-ink);text-shadow:0 0 9px var(--glass-glow),0 0 4px var(--glass-glow);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.dlg-x{align-self:flex-start;width:46px;height:20px;padding:0;margin-right:-2px;cursor:pointer;color:#fff;font:700 13px/18px var(--ui);text-shadow:0 -1px 0 rgba(0,0,0,.5);
 border:1px solid #5c0f08;border-top:0;border-radius:0 0 6px 6px;background:linear-gradient(#eba79c,#d4604f 46%,#bf2d19 52%,#d65a3e);box-shadow:inset 0 0 0 1px rgba(255,255,255,.4)}
.dlg-x:hover{filter:brightness(1.15)}
.dlg-panel{max-height:calc(92vh - 60px);overflow:auto;border:1px solid var(--frame-line);border-radius:3px;background:var(--page)}
.dlg-body{padding:16px 18px 6px}
.field{display:block;margin-bottom:12px;font-size:13px;color:var(--soft)}
.field>input,.field>select{display:block;width:100%;margin-top:4px;font-size:14px;color:var(--ink)}
fieldset{margin:0 0 12px;padding:6px 12px 10px;font-size:13px;color:var(--soft);border:1px solid var(--rule);border-radius:3px}
legend{padding:0 5px;color:var(--strip-ink);font-weight:600}
.choice{margin-top:4px}
.choice label{position:relative;cursor:pointer}
.choice input{position:absolute;opacity:0;pointer-events:none}
.choice span{display:block;min-height:28px;padding:4px 18px;font-size:13px;font-weight:500;border-left:1px solid var(--bt-line);color:var(--bt-ink);text-shadow:0 1px 0 rgba(255,255,255,.5);
 background:linear-gradient(var(--bt-1) 0,var(--bt-2) 49%,var(--bt-3) 51%,var(--bt-4) 100%)}
:root[data-theme=dark] .choice span{text-shadow:0 -1px 0 rgba(0,0,0,.5)}
.choice label:first-child span{border-left:0}
.choice input:checked+span{color:#fff;text-shadow:0 -1px 0 rgba(0,0,0,.5);background:linear-gradient(var(--pr-4),var(--pr-3) 48%,var(--pr-2) 52%,var(--pr-1));box-shadow:inset 0 2px 4px rgba(0,0,0,.4)}
.choice input:focus-visible+span{outline:2px solid #2f80e0;outline-offset:-3px}
.swatches{display:flex;flex-wrap:wrap;gap:10px;padding-top:6px}
.swatches input{appearance:none;-webkit-appearance:none;width:26px;height:26px;margin:0;padding:0;border-radius:50%;cursor:pointer;border:1px solid rgba(0,0,0,.45);
 box-shadow:inset 0 -3px 5px rgba(0,0,0,.22),0 1px 2px rgba(0,0,0,.3);
 background-image:radial-gradient(circle at 32% 26%,rgba(255,255,255,.95) 0 14%,rgba(255,255,255,0) 46%),radial-gradient(circle at 50% 120%,rgba(255,255,255,.5),rgba(255,255,255,0) 58%)}
.swatches input:checked{outline:2px solid var(--ink);outline-offset:3px}
dialog .actions{display:flex;justify-content:space-between;gap:10px;padding:10px 14px;border-top:1px solid var(--rule);background:linear-gradient(var(--well),var(--well-2))}

/* ---------- small windows ---------- */
@media (max-width:900px){
 .split-pane{display:block}
 .pane{border-right:0;border-bottom:1px solid var(--strip-line)}
 .pane-in{position:static;padding-bottom:6px}
 .brand{padding:10px 12px 6px}
 .brand .icon{width:36px;height:36px}
 .brand strong{font-size:19px}
 nav{flex-direction:row;flex-wrap:wrap;padding:4px 8px 6px}
 nav button{min-height:32px;gap:7px;padding:3px 9px}
 nav button .icon{width:20px;height:20px}
 .widgets{display:none}
 main{padding:16px 14px 28px}
 .commandbar .cb-note{display:none}
}
@media (max-width:560px){
 .best{display:none}
 h1{font-size:25px}
 .tools .seg button span{display:none}
}
@media (prefers-reduced-motion:reduce){.track{animation:none!important}.ticker{text-overflow:ellipsis}}
</style>
</head>
<body>
<svg class="defs" width="0" height="0" aria-hidden="true" focusable="false">
<defs>
<linearGradient id="v-silver" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff"/><stop offset=".48" stop-color="#d6dce4"/><stop offset=".52" stop-color="#b9c2ce"/><stop offset="1" stop-color="#e6eaf0"/></linearGradient>
<linearGradient id="v-blue" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#a9d5ff"/><stop offset=".48" stop-color="#4a9cf0"/><stop offset=".52" stop-color="#2a7ae0"/><stop offset="1" stop-color="#1b5fc0"/></linearGradient>
<linearGradient id="v-green" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#bff4ae"/><stop offset=".48" stop-color="#5fd04c"/><stop offset=".52" stop-color="#38b32d"/><stop offset="1" stop-color="#26901f"/></linearGradient>
<linearGradient id="v-red" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ffb4a8"/><stop offset=".48" stop-color="#ee5c4a"/><stop offset=".52" stop-color="#d23a28"/><stop offset="1" stop-color="#a81c10"/></linearGradient>
<linearGradient id="v-orange" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ffe3a6"/><stop offset=".48" stop-color="#fbb23a"/><stop offset=".52" stop-color="#f29010"/><stop offset="1" stop-color="#cf7000"/></linearGradient>
<linearGradient id="v-yellow" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fffcc4"/><stop offset=".48" stop-color="#fbe64e"/><stop offset=".52" stop-color="#f3cc12"/><stop offset="1" stop-color="#d8a800"/></linearGradient>
<linearGradient id="v-case" x1="0" y1="0" x2="1" y2="1"><stop offset="0" style="stop-color:var(--m1)"/><stop offset=".18" style="stop-color:var(--m2)"/><stop offset=".36" style="stop-color:var(--m3)"/><stop offset=".62" style="stop-color:var(--m4)"/><stop offset=".82" style="stop-color:var(--m5)"/><stop offset="1" style="stop-color:var(--m6)"/></linearGradient>
<linearGradient id="v-bezel" x1="1" y1="1" x2="0" y2="0"><stop offset="0" style="stop-color:var(--m1)"/><stop offset=".2" style="stop-color:var(--m2)"/><stop offset=".4" style="stop-color:var(--m3)"/><stop offset=".65" style="stop-color:var(--m4)"/><stop offset=".85" style="stop-color:var(--m5)"/><stop offset="1" style="stop-color:var(--m6)"/></linearGradient>
<linearGradient id="v-crown" x1="0" y1="0" x2="1" y2="0"><stop offset="0" style="stop-color:var(--m4)"/><stop offset=".22" style="stop-color:var(--m5)"/><stop offset=".42" style="stop-color:var(--m1)"/><stop offset=".72" style="stop-color:var(--m2)"/><stop offset="1" style="stop-color:var(--m4)"/></linearGradient>
<radialGradient id="v-dial" cx=".5" cy=".4" r=".75"><stop offset="0" style="stop-color:var(--d1)"/><stop offset=".6" style="stop-color:var(--d2)"/><stop offset="1" style="stop-color:var(--d3)"/></radialGradient>
<radialGradient id="v-shade" cx=".5" cy=".5" r=".5"><stop offset=".84" stop-color="#000" stop-opacity="0"/><stop offset="1" stop-color="#000" stop-opacity=".3"/></radialGradient>
<linearGradient id="v-sub" x1="0" y1="0" x2="0" y2="1"><stop offset="0" style="stop-color:var(--d-sub)"/><stop offset="1" style="stop-color:var(--d-sub2)"/></linearGradient>
<linearGradient id="v-steel" x1="0" y1="0" x2="1" y2="0"><stop offset="0" style="stop-color:var(--d-hand2)"/><stop offset=".5" style="stop-color:var(--d-hand)"/><stop offset="1" style="stop-color:var(--d-hand2)"/></linearGradient>
<linearGradient id="v-glass" x1="0" y1="0" x2=".5" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".78"/><stop offset=".5" stop-color="#fff" stop-opacity=".08"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>
<linearGradient id="v-rim" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".95"/><stop offset=".45" stop-color="#fff" stop-opacity=".05"/><stop offset=".6" stop-color="#fff" stop-opacity="0"/><stop offset="1" stop-color="#fff" stop-opacity=".4"/></linearGradient>
<filter id="v-blur" x="-20%" y="-20%" width="140%" height="140%"><feGaussianBlur stdDeviation="9"/></filter>
</defs>
</svg>
<div id="banner" role="alert" hidden></div>
<div class="client">
  <div class="commandbar">
    <div class="cmds" id="foot"></div>
    <div class="tools" id="tools"></div>
  </div>
  <div class="split-pane">
    <aside class="pane">
      <div class="pane-in">
        <div class="brand"><span id="brand-icon"></span><div><strong>Study Log</strong><span>Chronometer and exam planner</span></div></div>
        <nav id="nav" aria-label="Sections"></nav>
        <div class="widgets" id="widgets"></div>
      </div>
    </aside>
    <main id="main"></main>
  </div>
  <footer class="statusbar">
    <div class="ticker" aria-hidden="true"><div class="track" id="ticker"></div></div>
    <span class="best">Best viewed at 1024 x 768 or larger. No cookies, no internet.</span>
  </footer>
</div>
<script>
"use strict";
const LOCALE = "en-GB";
const LONG_SESSION = 3 * 3600;
const TABS = [["chrono", "Chronometer"], ["planner", "Planner"], ["stats", "Statistics"], ["sessions", "Sessions"], ["subjects", "Subjects"]];
const RANGES = [["7d", "7 days"], ["30d", "30 days"], ["12m", "12 months"], ["all", "All time"]];
const COLOUR_NAMES = ["Blue", "Orange", "Teal", "Ochre", "Rose", "Green", "Violet", "Red"];
const ART = {
  chrono: `<rect x="9.6" y="1.4" width="4.8" height="3.2" rx=".9" fill="url(#v-silver)" stroke="#5a6470" stroke-width=".8"/><circle cx="12" cy="14" r="8.8" fill="url(#v-silver)" stroke="#4d5764" stroke-width="1"/><circle cx="12" cy="14" r="6.7" fill="#fffdf3" stroke="#8c95a2" stroke-width=".7"/><path d="M12 14V9" stroke="#d3261b" stroke-width="1.5" stroke-linecap="round"/><path d="M12 14l2.9 1.7" stroke="#222c3a" stroke-width="1.2" stroke-linecap="round"/><circle cx="12" cy="14" r="1.2" fill="#222c3a"/><path d="M18 5.4l1.7-1.7" stroke="#5a6470" stroke-width="2.2" stroke-linecap="round"/><path d="M6.6 11.2c1-2.3 3.2-3.5 5.4-3.4" fill="none" stroke="#fff" stroke-width="1.2" stroke-linecap="round" opacity=".85"/>`,
  planner: `<rect x="2.8" y="4.2" width="18.4" height="17.4" rx="2.2" fill="#fff" stroke="#6a7a92"/><path d="M2.8 6.4a2.2 2.2 0 0 1 2.2-2.2h14a2.2 2.2 0 0 1 2.2 2.2V9.6H2.8z" fill="url(#v-red)" stroke="#8c1d12" stroke-width=".8"/><rect x="6.4" y="2" width="2.2" height="4.2" rx="1" fill="url(#v-silver)" stroke="#55606d" stroke-width=".6"/><rect x="15.4" y="2" width="2.2" height="4.2" rx="1" fill="url(#v-silver)" stroke="#55606d" stroke-width=".6"/><g fill="#b4c0d2"><rect x="5.4" y="11.6" width="3" height="2.4"/><rect x="10.5" y="11.6" width="3" height="2.4"/><rect x="15.6" y="11.6" width="3" height="2.4"/><rect x="5.4" y="16" width="3" height="2.4"/><rect x="15.6" y="16" width="3" height="2.4"/></g><rect x="10.5" y="16" width="3" height="2.4" fill="url(#v-green)" stroke="#1f7a19" stroke-width=".5"/>`,
  stats: `<path d="M3 21h18" stroke="#5d6a7e" stroke-width="1.2" stroke-linecap="round"/><rect x="4" y="12" width="4.4" height="9" rx=".8" fill="url(#v-blue)" stroke="#1b4f9e" stroke-width=".8"/><rect x="9.8" y="5" width="4.4" height="16" rx=".8" fill="url(#v-green)" stroke="#1f7a19" stroke-width=".8"/><rect x="15.6" y="9" width="4.4" height="12" rx=".8" fill="url(#v-orange)" stroke="#a05a00" stroke-width=".8"/>`,
  sessions: `<rect x="4.2" y="2.6" width="15.6" height="19" rx="1.8" fill="#fff" stroke="#6a7a92"/><rect x="4.2" y="2.6" width="3.6" height="19" rx="1.2" fill="url(#v-blue)" stroke="#1b4f9e" stroke-width=".8"/><path d="M10 8h7M10 12h7M10 16h5" stroke="#8fa3c2" stroke-width="1.3" stroke-linecap="round"/>`,
  subjects: `<path d="M2.5 21.4h19" stroke="#5d6a7e" stroke-width="1.2" stroke-linecap="round"/><rect x="3.6" y="6" width="5" height="15" rx=".9" fill="url(#v-blue)" stroke="#1b4f9e" stroke-width=".8"/><rect x="9.4" y="3.4" width="5" height="17.6" rx=".9" fill="url(#v-red)" stroke="#8c1d12" stroke-width=".8"/><rect x="15.2" y="7.4" width="5" height="13.6" rx=".9" fill="url(#v-green)" stroke="#1f7a19" stroke-width=".8"/><path d="M4.8 9h2.6M10.6 7h2.6M16.4 10.4h2.6" stroke="#fff" stroke-width=".9" opacity=".8"/>`,
  download: `<path d="M12 2.8v9" stroke="#1f62c2" stroke-width="3" stroke-linecap="round"/><path d="M6.6 9.4L12 15l5.4-5.6z" fill="url(#v-blue)" stroke="#1b4f9e" stroke-width=".9" stroke-linejoin="round"/><path d="M4 16.2v3.6h16v-3.6" fill="none" stroke="#5d6a7e" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/>`,
  upload: `<path d="M12 21.2v-9" stroke="#2a9a23" stroke-width="3" stroke-linecap="round"/><path d="M6.6 14.6L12 9l5.4 5.6z" fill="url(#v-green)" stroke="#1f7a19" stroke-width=".9" stroke-linejoin="round"/><path d="M4 7.8V4.2h16v3.6" fill="none" stroke="#5d6a7e" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/>`,
  play: `<path d="M7 4.5l12 7.5-12 7.5z" fill="url(#v-green)" stroke="#1f7a19" stroke-width="1.1" stroke-linejoin="round"/>`,
  pause: `<rect x="5.6" y="4.5" width="4.8" height="15" rx="1.1" fill="url(#v-blue)" stroke="#1b4f9e" stroke-width=".9"/><rect x="13.6" y="4.5" width="4.8" height="15" rx="1.1" fill="url(#v-blue)" stroke="#1b4f9e" stroke-width=".9"/>`,
  stop: `<rect x="5.5" y="5.5" width="13" height="13" rx="2.2" fill="url(#v-red)" stroke="#8c1d12" stroke-width="1"/>`,
  cross: `<path d="M6.5 6.5l11 11M17.5 6.5l-11 11" stroke="#c0291b" stroke-width="3.2" stroke-linecap="round"/>`,
  plus: `<path d="M12 5v14M5 12h14" stroke="#2a9a23" stroke-width="3.6" stroke-linecap="round"/>`,
  sun: `<circle cx="12" cy="12" r="4.8" fill="url(#v-yellow)" stroke="#a88300"/><path d="M12 2.4v2.6M12 19v2.6M2.4 12H5M19 12h2.6M5.2 5.2L7 7M17 17l1.8 1.8M18.8 5.2L17 7M7 17l-1.8 1.8" stroke="#e5a800" stroke-width="1.9" stroke-linecap="round"/>`,
  moon: `<path d="M19.6 14.8A8.4 8.4 0 0 1 9.2 4.4a8.4 8.4 0 1 0 10.4 10.4z" fill="url(#v-silver)" stroke="#59667a"/><path d="M17.4 3.6l.7 1.6 1.6.7-1.6.7-.7 1.6-.7-1.6-1.6-.7 1.6-.7z" fill="#fff2a0" stroke="#c9a400" stroke-width=".4"/>`,
  ok: `<path d="M12 2.4l8 2.8v6.2c0 5-3.4 8.5-8 10.2-4.6-1.7-8-5.2-8-10.2V5.2z" fill="url(#v-green)" stroke="#1f7a19" stroke-linejoin="round"/><path d="M8 12.2l2.9 3L16.4 9" fill="none" stroke="#fff" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>`,
  warm: `<path d="M12 2.4l8 2.8v6.2c0 5-3.4 8.5-8 10.2-4.6-1.7-8-5.2-8-10.2V5.2z" fill="url(#v-orange)" stroke="#a05a00" stroke-linejoin="round"/><path d="M12 7.2v5.6" stroke="#fff" stroke-width="2.6" stroke-linecap="round"/><circle cx="12" cy="16.2" r="1.5" fill="#fff"/>`,
  hot: `<path d="M12 2.4l8 2.8v6.2c0 5-3.4 8.5-8 10.2-4.6-1.7-8-5.2-8-10.2V5.2z" fill="url(#v-red)" stroke="#8c1d12" stroke-linejoin="round"/><path d="M8.8 8.8l6.4 6.4M15.2 8.8l-6.4 6.4" stroke="#fff" stroke-width="2.4" stroke-linecap="round"/>`,
  info: `<circle cx="12" cy="12" r="9.6" fill="url(#v-blue)" stroke="#1b4f9e" stroke-width="1.2"/><circle cx="12" cy="7.6" r="1.6" fill="#fff"/><path d="M12 11v6.4" stroke="#fff" stroke-width="2.6" stroke-linecap="round"/>`,
  saved: `<circle cx="12" cy="12" r="9.6" fill="url(#v-green)" stroke="#1f7a19" stroke-width="1.2"/><path d="M7.4 12.4l3.3 3.4 6-7" fill="none" stroke="#fff" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>`
};
const DIFFICULTY = {1: {name: "Easy", weight: 1}, 2: {name: "Medium", weight: 1.3}, 3: {name: "Hard", weight: 1.6}};
let S = null;
const ui = {tab: "chrono", pick: "", range: "7d", statsSubject: "", logSubject: "", days: 14, saved: "", flyback: false};

/* ---------- helpers ---------- */
function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  let value;
  for (const [k, v] of Object.entries(attrs || {})) {
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className = v;
    else if (k === "value" && tag !== "option") value = v;
    else if (v !== false && v != null) el.setAttribute(k, v === true ? "" : v);
  }
  for (const c of kids.flat(Infinity)) if (c != null && c !== false) el.append(c instanceof Node ? c : String(c));
  if (value !== undefined) el.value = value;
  return el;
}
function s(tag, attrs, ...kids) {
  const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v); else el.setAttribute(k, v);
  }
  el.append(...kids.flat(Infinity));
  return el;
}
const svgFrom = markup => { const holder = document.createElement("template"); holder.innerHTML = markup; return holder.content.firstElementChild; };
const icon = name => svgFrom(`<svg viewBox="0 0 24 24" class="icon" aria-hidden="true" focusable="false">${ART[name]}</svg>`);
const button = (text, attrs, iconName) => h("button", {type: "button", ...attrs, class: `btn ${attrs.class || ""}`.trim()},
  iconName && icon(iconName), text);
const uid = () => Date.now().toString(36) + Math.random().toString(36).slice(2, 8);
const pad = n => String(n).padStart(2, "0");
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
const ymd = d => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const today = () => ymd(new Date());
const parseDay = day => { const [y, m, d] = day.split("-").map(Number); return new Date(y, m - 1, d); };
const addDays = (day, n) => { const d = parseDay(day); d.setDate(d.getDate() + n); return ymd(d); };
const daysBetween = (a, b) => Math.round((parseDay(b) - parseDay(a)) / 864e5);
const mondayOf = day => addDays(day, -((parseDay(day).getDay() + 6) % 7));
const fmt = (day, options) => parseDay(day).toLocaleDateString(LOCALE, options);
const shortDay = day => fmt(day, {day: "numeric", month: "short", year: "numeric"});
const dayName = day => day === today() ? "Today" : day === addDays(today(), -1) ? "Yesterday"
  : fmt(day, {weekday: "long", day: "numeric", month: "long",
      year: day.slice(0, 4) === today().slice(0, 4) ? undefined : "numeric"});
const timeOf = ms => new Date(ms).toLocaleTimeString(LOCALE, {hour: "2-digit", minute: "2-digit"});
function dur(sec) {
  if (sec < 1) return "0 min";
  if (sec < 60) return `${Math.floor(sec)} s`;
  const m = Math.round(sec / 60);
  return m < 60 ? `${m} min` : `${Math.floor(m / 60)}h ${pad(m % 60)}m`;
}
const total = list => list.reduce((sum, x) => sum + x.seconds, 0);
const dayOf = x => ymd(new Date(x.start));
function perDay(list) {
  const out = new Map();
  for (const x of list) out.set(dayOf(x), (out.get(dayOf(x)) || 0) + x.seconds);
  return out;
}
function streaks(list) {
  const days = new Set(list.map(dayOf).filter(d => d <= today()));
  let best = 0, run = 0, previous = null;
  for (const d of [...days].sort()) {
    run = previous && addDays(previous, 1) === d ? run + 1 : 1;
    best = Math.max(best, run);
    previous = d;
  }
  let current = 0, d = days.has(today()) ? today() : addDays(today(), -1);
  while (days.has(d)) { current++; d = addDays(d, -1); }
  return {current, best};
}
const subjectOf = id => S.subjects.find(x => x.id === id) || null;
const nameOf = id => subjectOf(id) ? subjectOf(id).name : "No subject";
const colourOf = id => subjectOf(id) ? `var(--c${subjectOf(id).color})` : "var(--none)";
const dot = id => h("span", {class: "dot", style: `--orb:${colourOf(id)}`});
const matches = (x, filter) => !filter || (filter === "none" ? !x.subjectId : x.subjectId === filter);
const validFilter = f => !f || subjectOf(f) || (f === "none" && S.sessions.some(x => !x.subjectId)) ? f : "";
function subjectFilter(value, pick) {
  const options = [["", "All subjects"], ...S.subjects.map(x => [x.id, x.name])];
  if (S.sessions.some(x => !x.subjectId)) options.push(["none", "No subject"]);
  return h("select", {"aria-label": "Filter by subject", value, onchange: e => {
      pick(e.target.value);
      document.querySelector("select[aria-label='Filter by subject']").focus();
    }}, options.map(([v, text]) => h("option", {value: v}, text)));
}

/* Tidy loaded or imported data. Anything this version does not use is carried along untouched. */
function normalize(d) {
  const isObject = x => x !== null && typeof x === "object" && !Array.isArray(x);
  const list = x => Array.isArray(x) ? x.filter(isObject) : [];
  const text = x => typeof x === "string" ? x : "";
  const num = x => Number.isFinite(x) && x >= 0 ? x : 0;
  const subjects = list(d.subjects).map(x => ({...x, id: text(x.id) || uid(), name: text(x.name) || "Untitled",
    color: Math.floor(num(x.color)) % 8, goalHours: num(x.goalHours) || null,
    examDate: /^\d{4}-\d{2}-\d{2}$/.test(x.examDate) ? x.examDate : null,
    difficulty: DIFFICULTY[x.difficulty] ? Number(x.difficulty) : null}));
  const known = new Set(subjects.map(x => x.id));
  const ref = id => known.has(id) ? id : null;
  const t = isObject(d.timer) ? d.timer : null;
  return {...d, version: 6, rev: num(d.rev), subjects,
    theme: d.theme === "light" || d.theme === "dark" ? d.theme : undefined,
    sessions: list(d.sessions).map(x => ({...x, id: text(x.id) || uid(), subjectId: ref(x.subjectId),
      start: num(x.start), seconds: num(x.seconds)})).filter(x => x.start > 0),
    timer: t ? {...t, subjectId: ref(t.subjectId), accumulated: num(t.accumulated), startedAt: num(t.startedAt) || null,
      firstStart: num(t.firstStart) || num(t.startedAt) || Date.now()} : null};
}

/* ---------- saving ---------- */
function banner(message) { const b = document.getElementById("banner"); b.textContent = message; b.hidden = !message; }
async function load() {
  const r = await fetch("/api/data", {cache: "no-store"});
  const body = await r.json();
  if (!r.ok) throw new Error(body.error);
  S = normalize(body);
}
let saving = false, dirty = false, saves = 0;  // saves: how many saves have gone through
async function save() {
  dirty = true;
  if (saving) return;
  saving = true;
  while (dirty) {
    dirty = false;
    try {
      const r = await fetch("/api/data", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(S)});
      if (r.status === 409) {
        document.querySelectorAll("dialog").forEach(d => d.close());
        await load();
        ui.saved = "";
        render();
        if (!document.hidden) alert("Your data changed in another tab, so this page was reloaded. Please redo your last change.");
        dirty = false;
        break;
      }
      if (!r.ok) throw Object.assign(new Error((await r.json().catch(() => ({}))).error || ""), {server: true});
      S.rev = (await r.json()).rev;
      saves++;
      banner("");
    } catch (e) {
      dirty = true;
      banner(e.server && e.message ? `Not saved: ${e.message}. Retrying...`
        : "Not saved. Check that the script is still running. Retrying...");
      setTimeout(() => { saving = false; save(); }, 3000);
      return;
    }
  }
  saving = false;
}
const commit = () => { save(); render(); };

/* ---------- dialogs ---------- */
function formDialog(title, fields, onSave) {
  const read = {};
  const rows = fields.map(f => {
    if (f.type === "choice") {
      const group = h("div", {class: "seg choice"}, f.options.map(([v, text]) => h("label", {},
        h("input", {type: "radio", name: f.name, value: v, checked: v === f.value}), h("span", {}, text))));
      read[f.name] = () => group.querySelector("input:checked").value;
      return h("fieldset", {}, h("legend", {}, f.label), group);
    }
    if (f.type === "colour") {
      const swatches = h("div", {class: "swatches"}, COLOUR_NAMES.map((name, i) => h("input", {type: "radio", name: "colour",
        value: String(i), "aria-label": name, title: name, style: `background:var(--c${i})`, checked: i === f.value})));
      read[f.name] = () => swatches.querySelector("input:checked").value;
      return h("fieldset", {}, h("legend", {}, f.label), swatches);
    }
    const el = f.type === "select" ? h("select", {}, f.options.map(([v, text]) => h("option", {value: v}, text)))
      : h("input", {type: f.type || "text", min: f.min, max: f.max, step: f.step});
    el.value = f.value ?? "";
    el.required = !!f.required;
    read[f.name] = () => el.value.trim();
    return h("label", {class: "field"}, f.label, el);
  });
  const dialog = h("dialog", {}, h("form", {onsubmit: e => {
      e.preventDefault();
      const out = {};
      for (const key in read) out[key] = read[key]();
      if (fields.some(f => f.required && !out[f.name])) return;
      dialog.close();
      onSave(out);
    }},
    h("div", {class: "dlg-title"}, h("h2", {}, title),
      h("button", {type: "button", class: "dlg-x", "aria-label": "Close", title: "Close", onclick: () => dialog.close()}, "\u00d7")),
    h("div", {class: "dlg-panel"}, h("div", {class: "dlg-body"}, rows),
      h("div", {class: "actions"}, button("Cancel", {onclick: () => dialog.close()}),
        h("button", {type: "submit", class: "btn primary"}, "Save")))));
  dialog.addEventListener("close", () => dialog.remove());
  document.body.append(dialog);
  dialog.showModal();
  // the first field gets the cursor, not the close button in the title bar
  (dialog.querySelector(".dlg-body input:not([type=radio]), .dlg-body select") || dialog.querySelector(".dlg-body input"))?.focus();
}

/* ---------- the chronometer ---------- */
const running = () => !!(S && S.timer && S.timer.startedAt);
function elapsed() {
  const t = S && S.timer;
  return t ? t.accumulated + (t.startedAt ? Math.max(0, Date.now() - t.startedAt) / 1000 : 0) : 0;
}
function start(subjectId) {
  if (S.timer) return;
  const id = subjectOf(subjectId) ? subjectId : null;
  S.timer = {subjectId: id, accumulated: 0, startedAt: Date.now(), firstStart: Date.now()};
  ui.pick = id || ""; ui.saved = ""; ui.tab = "chrono";
  commit();
}
function toggle() {
  const t = S.timer;
  if (!t) return start(ui.pick);
  if (t.startedAt) { t.accumulated = elapsed(); t.startedAt = null; } else t.startedAt = Date.now();
  commit();
}
function finish(seconds) {  // seconds = 0 discards
  const t = S.timer;
  if (seconds >= 1) {
    S.sessions.push({id: uid(), subjectId: t.subjectId, start: t.firstStart, seconds, ...(t.note ? {note: t.note} : {})});
    ui.saved = `Saved ${dur(seconds)} to ${nameOf(t.subjectId)}.`;
  }
  S.timer = null;
  ui.flyback = true;
  commit();
}
function stop() {
  const timer = S.timer, seconds = Math.round(elapsed());
  if (seconds <= LONG_SESSION) return finish(seconds);
  formDialog("That was a long session", [{name: "minutes", type: "number", min: 1, step: "any", required: true,
    label: `The chronometer shows ${dur(seconds)}. How many minutes did you actually study?`, value: Math.round(seconds / 60)}],
    v => { if (S.timer === timer && Number(v.minutes) > 0) finish(Math.round(Number(v.minutes) * 60)); });
}
function discard() { if (confirm("Discard this time? It will not be saved.")) finish(0); }

/* The stopwatch and the digital display are built once and moved into the page, so the hands never jump. */
const DW = 420, DH = 440, CX = 210, CY = 252, SUBX = 58, SUBR = 36;
const rad = deg => deg * Math.PI / 180;
const at = (cx, cy, r, deg) => [cx + r * Math.sin(rad(deg)), cy - r * Math.cos(rad(deg))];
const rnd = n => Math.round(n * 100) / 100;
function tickPath(cx, cy, r1, r2, count, keep) {
  let d = "";
  for (let i = 0; i < count; i++) {
    if (keep && !keep(i)) continue;
    const [x1, y1] = at(cx, cy, r1, i * 360 / count), [x2, y2] = at(cx, cy, r2, i * 360 / count);
    d += `M${rnd(x1)} ${rnd(y1)}L${rnd(x2)} ${rnd(y2)}`;
  }
  return d;
}
function buildDial() {
  const circle = (cls, r, cx = CX, cy = CY) => s("circle", {class: cls, cx, cy, r});
  const path = (cls, d) => s("path", {class: cls, d});
  const label = (cls, x, y, str) => s("text", {class: cls, x: rnd(x), y: rnd(y)}, str);

  const crown = s("g", {class: "crown", onclick: () => { if (S) toggle(); }}, s("title", {}, "Start or pause"),
    s("rect", {class: "cap-body", x: CX - 12, y: 60, width: 24, height: 22}),
    s("rect", {class: "cap-body", x: CX - 25, y: 42, width: 50, height: 24, rx: 4}),
    path("ridge", Array.from({length: 9}, (_, i) => `M${CX - 20 + i * 5} 46V62`).join("")));
  const pusher = s("g", {transform: `rotate(38 ${CX} ${CY})`}, s("g", {class: "pusher", onclick: () => { if (S && S.timer) stop(); }},
    s("title", {}, "Stop and save"),
    s("rect", {class: "cap-body", x: CX - 6, y: 62, width: 12, height: 18}),
    s("rect", {class: "cap-body", x: CX - 10, y: 50, width: 20, height: 16, rx: 3})));

  const numerals = Array.from({length: 12}, (_, i) => {
    const [x, y] = at(CX, CY, 113, i * 30);
    return label("num", x, y, String(i ? i * 5 : 60));
  });
  const register = (cx, marks, names) => [circle("sub", SUBR, cx), circle("sub-hi", SUBR - 1.4, cx), marks,
    names.map(([deg, str]) => { const [x, y] = at(cx, CY, SUBR - 14.5, deg); return label("snum", x, y, str); })];
  const hoursDial = register(CX - SUBX, [path("sub-tick major", tickPath(CX - SUBX, CY, SUBR - 7, SUBR - 1.6, 12))],
    [[0, "12"], [90, "3"], [180, "6"], [270, "9"]]);
  const minutesDial = register(CX + SUBX, [path("sub-tick", tickPath(CX + SUBX, CY, SUBR - 4.5, SUBR - 1.6, 60, i => i % 5)),
    path("sub-tick major", tickPath(CX + SUBX, CY, SUBR - 7.5, SUBR - 1.6, 60, i => !(i % 5)))],
    [[0, "60"], [90, "15"], [180, "30"], [270, "45"]]);

  const face = s("svg", {viewBox: `0 0 ${DW} ${DH}`, class: "face", focusable: "false"},
    s("circle", {class: "drop", cx: CX, cy: CY + 12, r: 176}),
    circle("ring-line", 23, CX, 34), circle("ring", 23, CX, 34),
    crown, pusher,
    circle("case", 176), circle("case-hi", 174.6), path("knurl", tickPath(CX, CY, 164, 173, 120)),
    circle("bezel", 160), circle("well", 153), circle("dial-face", 150), circle("dial-shade", 150),
    circle("track", 147), circle("track", 139),
    path("tick-s", tickPath(CX, CY, 140.5, 146.5, 60, i => i % 5)),
    path("tick-m", tickPath(CX, CY, 133, 146.5, 60, i => !(i % 5))),
    numerals,
    label("brand-t", CX, CY - 68, "STUDY LOG"), label("cap", CX, CY - 53, "CHRONOMETER"),
    hoursDial, minutesDial,
    label("cap", CX - SUBX, CY + 51, "HOURS"), label("cap", CX + SUBX, CY + 51, "MINUTES"),
    label("cap", CX, CY + 94, "OFFLINE"));

  // every hand is its own layer, so turning it never repaints the dial; the shadows keep one light direction
  const layer = (cls, ox, oy, ...kids) => s("svg", {class: `hand ${cls}`, viewBox: `0 0 ${DW} ${DH}`, focusable: "false",
    style: `transform-origin:${rnd(ox / DW * 100)}% ${rnd(oy / DH * 100)}%`}, ...kids);
  const blade = (cx, len, wid, tail) => s("path", {class: "blade",
    d: `M${cx - wid} ${CY + tail}L${cx - wid * .55} ${CY - len + 9}L${cx} ${CY - len}L${cx + wid * .55} ${CY - len + 9}L${cx + wid} ${CY + tail}Z`});
  const pivot = cx => s("circle", {class: "hub", cx, cy: CY, r: 4.6});
  const hoursHand = () => [blade(CX - SUBX, 23, 3.4, 7), pivot(CX - SUBX)];
  const minutesHand = () => [blade(CX + SUBX, 30, 2.6, 8), pivot(CX + SUBX)];
  const sweepHand = () => [s("line", {class: "tail", x1: CX, y1: CY + 38, x2: CX, y2: CY + 6}),
    s("line", {class: "needle", x1: CX, y1: CY + 38, x2: CX, y2: CY - 143}),
    s("circle", {class: "weight", cx: CX, cy: CY + 30, r: 6.5}), s("circle", {class: "hub", cx: CX, cy: CY, r: 10})];
  const hours = layer("hours", CX - SUBX, CY, hoursHand()), hoursShade = layer("shade", CX - SUBX, CY, hoursHand());
  const minutes = layer("minutes", CX + SUBX, CY, minutesHand()), minutesShade = layer("shade", CX + SUBX, CY, minutesHand());
  const sweep = layer("sweep", CX, CY, sweepHand(), s("circle", {class: "hub-dot", cx: CX, cy: CY, r: 4.2}));
  const sweepShade = layer("shade", CX, CY, sweepHand());

  const glass = s("svg", {class: "glass", viewBox: `0 0 ${DW} ${DH}`, focusable: "false"},
    s("defs", {}, s("clipPath", {id: "v-dialclip"}, s("circle", {cx: CX, cy: CY, r: 148}))),
    s("ellipse", {class: "glare", cx: CX - 14, cy: CY - 104, rx: 138, ry: 70, transform: `rotate(-14 ${CX - 14} ${CY - 104})`,
      "clip-path": "url(#v-dialclip)"}),
    circle("rim", 149.2));

  const node = h("div", {class: "dial", "aria-hidden": "true"}, face, hoursShade, minutesShade, sweepShade, hours, minutes, sweep, glass);
  const pairs = [[hours, hoursShade], [minutes, minutesShade], [sweep, sweepShade]];
  const set = (...angles) => pairs.forEach(([hand, shade], i) => {
    hand.style.transform = `rotate(${angles[i]}deg)`;
    shade.style.transform = `translate(2.6px,3.6px) rotate(${angles[i]}deg)`;
  });
  return {node, sweep, set};
}
const dial = buildDial();

/* A seven-segment display: all segments are drawn faintly, and the ones that are lit get their ink. */
function buildLcd() {
  const T = 9, H = T / 2, G = 2.4, XL = 8, XR = 50, YT = 7, YM = 51, YB = 95, SLANT = 12.3, ADV = 66, CADV = 26;
  const hex = (x1, x2, y) => [[x1, y], [x1 + H, y - H], [x2 - H, y - H], [x2, y], [x2 - H, y + H], [x1 + H, y + H]];
  const vex = (x, y1, y2) => [[x, y1], [x + H, y1 + H], [x + H, y2 - H], [x, y2], [x - H, y2 - H], [x - H, y1 + H]];
  const points = shape => shape.map(p => p.join(",")).join(" ");
  const SHAPES = {a: hex(XL + G, XR - G, YT), g: hex(XL + G, XR - G, YM), d: hex(XL + G, XR - G, YB),
    f: vex(XL, YT + G, YM - G), b: vex(XR, YT + G, YM - G), e: vex(XL, YM + G, YB - G), c: vex(XR, YM + G, YB - G)};
  const LIT = ["abcdef", "bc", "abdeg", "abcdg", "bcfg", "acdfg", "acdefg", "abc", "abcdefg", "abcdfg"];
  const svg = s("svg", {class: "digits", "aria-hidden": "true", focusable: "false"});
  const clock = h("span", {id: "clock", class: "sr"});
  const foot = h("div", {class: "lcd-foot", "aria-hidden": "true"}, h("span", {}, "HR"), h("span", {}, "MIN"), h("span", {}, "SEC"));
  let shape = "", cells = [], colons = [], lastText = "", lastBlink = null;

  function build(pattern) {
    shape = pattern; cells = []; colons = [];
    let x = 0;
    const kids = [];
    for (const ch of pattern) {
      const group = s("g", {transform: `translate(${x + SLANT} 0) skewX(-7)`});
      if (ch === "d") {
        const segs = {};
        for (const [name, poly] of Object.entries(SHAPES)) {
          segs[name] = s("g", {class: "sg"}, s("polygon", {class: "sh", points: points(poly), transform: "translate(1.8 2.4)"}),
            s("polygon", {class: "fg", points: points(poly)}));
          group.append(segs[name]);
        }
        cells.push(segs);
        x += ADV;
      } else {
        for (const y of [30, 70]) {
          const dotAt = {x: CADV / 2 - 6, y: y - 6, width: 12, height: 12, rx: 1.5};
          const dotOn = s("g", {class: "sg"}, s("rect", {class: "sh", ...dotAt, transform: "translate(1.8 2.4)"}), s("rect", {class: "fg", ...dotAt}));
          colons.push(dotOn); group.append(dotOn);
        }
        x += CADV;
      }
      kids.push(group);
    }
    svg.replaceChildren(...kids);
    svg.setAttribute("viewBox", `-4 -4 ${x + SLANT + 8} 108`);
    const widths = pattern.split(":").map(part => part.length * ADV);
    foot.style.gridTemplateColumns = `${widths[0]}fr ${CADV}fr ${widths[1]}fr ${CADV}fr ${widths[2]}fr`;
  }
  function show(text, blink) {
    const pattern = text.replace(/\d/g, "d");
    if (pattern !== shape) { build(pattern); lastText = ""; lastBlink = null; }
    if (text !== lastText) {
      [...text].filter(ch => ch !== ":").forEach((ch, i) => {
        for (const name in cells[i]) cells[i][name].classList.toggle("on", LIT[+ch].includes(name));
      });
      lastText = text;
      clock.textContent = text;
    }
    const lit = !blink || Number(text.slice(-1)) % 2 === 0;  // the colons blink while it runs
    if (lit !== lastBlink) { for (const c of colons) c.classList.toggle("on", lit); lastBlink = lit; }
  }
  const subject = h("span", {class: "lcd-sub"});
  const legend = [["ready", "READY"], ["running", "RUN"], ["paused", "PAUSE"]].map(([key, text]) => h("span", {class: "ann", "data-for": key}, text));
  const state = (mode, name) => {
    for (const a of legend) a.classList.toggle("on", a.dataset.for === mode);
    subject.textContent = name;
  };
  const node = h("div", {class: "lcd"}, h("div", {class: "lcd-screen"},
    h("div", {class: "lcd-top", "aria-hidden": "true"}, h("div", {class: "anns"}, legend), subject),
    h("div", {class: "readout", role: "timer", "aria-label": "Elapsed time"}, clock, svg), foot));
  return {node, show, state};
}
const lcd = buildLcd();
const calm = matchMedia("(prefers-reduced-motion: reduce)");
const clockText = sec => { const w = Math.floor(sec); return `${pad(Math.floor(w / 3600))}:${pad(Math.floor(w / 60) % 60)}:${pad(w % 60)}`; };
function paint() {
  const sec = elapsed(), whole = Math.floor(sec);
  lcd.show(clockText(whole), running() && !calm.matches);
  dial.set((sec / 3600 % 12) * 30, (sec / 60 % 60) * 6, ((calm.matches ? whole : sec) % 60) * 6);
}
let frame = 0;
function animate() {
  cancelAnimationFrame(frame);
  paint();
  if (running() && ui.tab === "chrono") frame = requestAnimationFrame(animate);
}
let drawnOn = "";  // the day the page was last drawn for
setInterval(() => {
  if (S && drawnOn !== today() && !document.querySelector("dialog")) render();
  document.title = !S || !S.timer ? "Study Log"
    : `${running() ? "" : "Paused "}${clockText(elapsed())} - Study Log`;
}, 500);

/* ---------- pages ---------- */
const views = {};
const header = (eyebrow, title, ...actions) => h("header", {class: "page"},
  h("div", {}, h("h1", {}, title), h("div", {class: "eyebrow"}, eyebrow)), actions.length > 0 && h("div", {class: "row"}, actions));
const empty = (...kids) => h("div", {class: "empty"}, icon("info"), h("div", {}, kids));

function chart(items, {small = false, focusable = false} = {}) {
  // a file edited by hand can hold any length: past a million years the scale stops (the bars are cut at the top)
  const max = Math.min(1e15, Math.max(0, ...items.map(x => x.sec)));
  const steps = [900, 1800, 3600, 7200, 18000, 36000, 72000, 180000, 360000, 720000];
  let step = steps.find(v => max / v <= 4) || 1800000;
  while (max / step > 40) step *= 10;  // only such lengths get here: at most 40 lines on the scale
  const top = Math.max(2, Math.ceil(max / step)) * step;
  const label = v => !v ? "0" : v < 3600 ? `${v / 60}m` : `${v / 3600}h`;
  const lines = [];
  for (let v = 0; v <= top; v += step) {
    if (small && v && v !== top) continue;
    lines.push(h("div", {class: "gridline", style: `bottom:${v / top * 100}%`}, h("span", {}, label(v))));
  }
  return h("div", {class: small ? "chart small" : "chart"},
    h("div", {class: "plot"}, lines, h("div", {class: "cols"}, items.map(x => {
      const tip = `${x.name}: ${dur(x.sec)}`;
      return h("div", {class: "col", "data-tip": tip, tabindex: focusable ? 0 : null, "aria-label": focusable ? tip : null},
        h("div", {class: "bar", style: `height:${Math.min(x.sec, top) / top * 100}%`}));
    }))),
    h("div", {class: "xaxis", "aria-hidden": "true"}, items.map(x => h("span", {}, x.label))));
}

views.chrono = () => {
  const t = S.timer, state = !t ? "ready" : t.startedAt ? "running" : "paused";
  const picked = t ? t.subjectId || "" : subjectOf(ui.pick) ? ui.pick : "";
  let byMouse = false;
  const chooser = h("select", {id: "subject", "aria-label": "Subject", value: picked,
      onpointerdown: () => { byMouse = true; }, onkeydown: () => { byMouse = false; },
      onchange: e => {
        ui.pick = e.target.value; ui.saved = "";
        if (S.timer) { S.timer.subjectId = ui.pick || null; save(); }
        render();
        if (!byMouse) document.getElementById("subject").focus();
      }},
    h("option", {value: ""}, "No subject"), S.subjects.map(x => h("option", {value: x.id}, x.name)));
  dial.node.classList.toggle("running", state === "running");
  lcd.state(state, nameOf(picked));

  const card = h("section", {class: "card chrono-card", "data-state": state},
    h("div", {class: "card-head"}, h("div", {},
      h("div", {class: "eyebrow"}, {ready: "Ready", running: "Running", paused: "Paused"}[state]),
      h("h2", {}, !t ? "Begin a session" : t.subjectId ? nameOf(t.subjectId) : "Study session"))),
    h("div", {class: "chrono-body"},
      h("div", {class: "dial-box"}, dial.node),
      h("div", {class: "console"}, lcd.node,
        h("div", {class: "pick"}, chooser,
          button("", {class: "square", "aria-label": "New subject", title: "New subject", onclick: () => editSubject()}, "plus")),
        h("div", {class: "controls"}, !t ? button("Start session", {class: "go big", onclick: () => start(chooser.value)}, "play") : [
          t.startedAt ? button("Pause", {class: "big", onclick: toggle}, "pause")
            : button("Resume", {class: "go big", onclick: toggle}, "play"),
          button("Stop and save", {class: "primary big", onclick: stop}, "stop"),
          button("Discard", {class: "big danger", onclick: discard}, "cross")]),
        !t && ui.saved ? h("p", {class: "hint saved", role: "status"}, icon("saved"), ui.saved)
          : h("p", {class: "hint soft keys"}, "Space starts and pauses."))));

  const todays = S.sessions.filter(x => dayOf(x) === today());
  const split = [...new Set(todays.map(x => x.subjectId))]
    .map(id => ({id, sec: total(todays.filter(x => x.subjectId === id))})).sort((a, b) => b.sec - a.sec);
  const monday = mondayOf(today()), days = perDay(S.sessions);
  const week = Array.from({length: 7}, (_, i) => {
    const day = addDays(monday, i);
    return {sec: days.get(day) || 0, name: fmt(day, {weekday: "short", day: "numeric", month: "short"}), label: fmt(day, {weekday: "short"})};
  });
  const lastWeek = total(S.sessions.filter(x => dayOf(x) >= addDays(monday, -7) && dayOf(x) < monday));
  const run = streaks(S.sessions).current;

  return [header(fmt(today(), {weekday: "long", day: "numeric", month: "long"}), "Chronometer"), card,
    h("div", {class: "duo"},
      h("section", {class: "card"}, h("div", {class: "eyebrow"}, "Today"),
        h("div", {class: "figure", id: "today-total"}, dur(total(todays))),
        h("p", {class: "soft"}, `${plural(todays.length, "session")} logged today`),
        split.length > 0 && h("div", {class: "split"}, split.map(x =>
          h("div", {class: "line"}, h("span", {}, dot(x.id), nameOf(x.id)), h("span", {}, dur(x.sec)))))),
      h("section", {class: "card"}, h("div", {class: "eyebrow"}, "This week"),
        h("div", {class: "figure"}, dur(week.reduce((sum, x) => sum + x.sec, 0))),
        h("p", {class: "soft"}, `Last week: ${dur(lastWeek)}. Streak: ${plural(run, "day")}.`),
        chart(week, {small: true})))];
};

/* ----- statistics ----- */
function periods(range, list, first) {
  if (range === "7d" || range === "30d") {
    const n = range === "7d" ? 7 : 30, days = perDay(list);
    return {unit: "day", items: Array.from({length: n}, (_, i) => {
      const day = addDays(today(), i - n + 1);
      return {sec: days.get(day) || 0, name: fmt(day, {weekday: "short", day: "numeric", month: "short"}),
        label: n === 7 ? fmt(day, {weekday: "short"}) : (n - 1 - i) % 5 ? "" : fmt(day, {day: "numeric", month: "short"})};
    })};
  }
  const sums = new Map();
  for (const x of list) { const m = dayOf(x).slice(0, 7); sums.set(m, (sums.get(m) || 0) + x.seconds); }
  const now = new Date(), start = parseDay(first);
  const back = range === "12m" ? 11 : Math.max(5, (now.getFullYear() - start.getFullYear()) * 12 + now.getMonth() - start.getMonth());
  const every = Math.ceil((back + 1) / 12);
  return {unit: "month", items: Array.from({length: back + 1}, (_, i) => {
    const day = ymd(new Date(now.getFullYear(), now.getMonth() - back + i, 1));
    return {sec: sums.get(day.slice(0, 7)) || 0, name: fmt(day, {month: "long", year: "numeric"}),
      label: (back - i) % every ? "" : day.slice(5, 7) === "01" ? day.slice(0, 4) : fmt(day, {month: "short"})};
  })};
}
function hourly(list) {  // spreads each session over the clock hours it covered: its first 1000 hours (six weeks)
  const out = Array(24).fill(0);
  for (const x of list) {
    let at = x.start, left = x.seconds;
    for (let guard = 0; left > 0 && guard < 1000; guard++) {
      const d = new Date(at);
      const part = Math.min(left, 3600 - d.getMinutes() * 60 - d.getSeconds() - d.getMilliseconds() / 1000);
      out[d.getHours()] += part; left -= part; at += part * 1000;
    }
  }
  return out;
}
function calendar(list) {
  const first = addDays(mondayOf(today()), -7 * 52), days = perDay(list), cells = [];
  for (let d = first; d <= today(); d = addDays(d, 1)) {
    const sec = days.get(d) || 0;
    const level = !sec ? 0 : sec < 3600 ? 1 : sec < 7200 ? 2 : sec < 14400 ? 3 : 4;
    cells.push(h("div", {class: `cell l${level}`, title: `${shortDay(d)}: ${dur(sec)}`}));
  }
  const sundays = Array.from({length: 53}, (_, i) => addDays(first, i * 7 + 6));
  const months = sundays.map((d, i) => h("span", {}, i && d.slice(5, 7) !== sundays[i - 1].slice(5, 7) ? fmt(d, {month: "short"}) : ""));
  return h("section", {class: "card wide"}, h("h2", {}, "Study calendar"),
    h("p", {class: "soft"}, "The last 12 months. One square per day, Monday at the top."),
    h("div", {class: "calendar"}, h("div", {class: "months"}, months), h("div", {class: "heat"}, cells)),
    h("div", {class: "legend"}, ["None", "Under 1 h", "1 to 2 h", "2 to 4 h", "4 h or more"].map((text, i) =>
      h("span", {}, h("i", {class: `cell l${i}`}), text))));
}

views.stats = () => {
  if (!S.sessions.length) return [header("Your study time", "Statistics"), empty(
    h("h2", {}, "Nothing to measure yet"), h("p", {}, "Time your first session and the statistics will appear here."),
    button("Open the chronometer", {class: "primary", onclick: () => { ui.tab = "chrono"; render(); }}))];
  ui.statsSubject = validFilter(ui.statsSubject);
  const all = S.sessions.filter(x => matches(x, ui.statsSubject));
  const first = all.reduce((min, x) => dayOf(x) < min ? dayOf(x) : min, today());
  const startDay = ui.range === "7d" ? addDays(today(), -6) : ui.range === "30d" ? addDays(today(), -29)
    : ui.range === "12m" ? ymd(new Date(new Date().getFullYear(), new Date().getMonth() - 11, 1)) : first;
  const top = [
    header(startDay === today() ? shortDay(startDay) : `${shortDay(startDay)} to ${shortDay(today())}`, "Statistics"),
    h("div", {class: "toolbar"},
      h("div", {class: "seg", role: "group", "aria-label": "Period"}, RANGES.map(([key, text]) =>
        h("button", {type: "button", "aria-pressed": String(ui.range === key), onclick: e => {
          ui.range = key; render();
          if (!e.detail) document.querySelector("main .seg [aria-pressed=true]").focus();
        }}, text))),
      subjectFilter(ui.statsSubject, v => { ui.statsSubject = v; render(); }))];
  if (!all.length) return [top, empty("No time recorded for this subject yet.")];
  const list = all.filter(x => dayOf(x) >= startDay && dayOf(x) <= today());
  const from = first > startDay ? first : startDay;  // averages only count days since you began
  const count = daysBetween(from, today()) + 1;
  const sum = total(list), active = new Set(list.map(dayOf)).size;
  const longestOf = items => items.reduce((best, x) => !best || x.seconds > best.seconds ? x : best, null);
  const longest = longestOf(list);

  let change = null;
  const span = ui.range === "7d" ? 7 : ui.range === "30d" ? 30 : 0;
  if (span && first < startDay) {
    const diff = sum - total(all.filter(x => dayOf(x) >= addDays(startDay, -span) && dayOf(x) < startDay));
    change = Math.abs(diff) < 60 ? h("p", {class: "soft"}, `Same as the ${span} days before`)
      : h("p", {class: "soft"}, h("span", {class: diff > 0 ? "up" : "down"}, diff > 0 ? "▲ " : "▼ "),
          `${dur(Math.abs(diff))} ${diff > 0 ? "more" : "less"} than the ${span} days before`);
  }
  const tile = (name, value, ...below) => h("div", {class: "card"}, h("div", {class: "eyebrow"}, name),
    h("div", {class: "figure"}, value), below);
  const note = text => h("p", {class: "soft"}, text);
  const tiles = h("div", {class: "tiles"},
    tile("Total time", dur(sum), change || note(plural(list.length, "session"))),
    tile("Daily average", dur(sum / count), note(`over ${plural(count, "day")}`)),
    tile("Days studied", `${active} of ${count}`, note(`${Math.round(active / count * 100)}% of days`)),
    tile("Average session", dur(list.length ? sum / list.length : 0), note(plural(list.length, "session"))),
    tile("Longest session", dur(longest ? longest.seconds : 0), note(longest ? shortDay(dayOf(longest)) : "None in this period")));

  const series = periods(ui.range, list, first);
  const bySubject = [...new Set(list.map(x => x.subjectId))]
    .map(id => ({id, sec: total(list.filter(x => x.subjectId === id))})).sort((a, b) => b.sec - a.sec);

  const weekdaySum = Array(7).fill(0), weekdayCount = Array(7).fill(0);
  for (let d = from; d <= today(); d = addDays(d, 1)) weekdayCount[(parseDay(d).getDay() + 6) % 7]++;
  for (const x of list) weekdaySum[(new Date(x.start).getDay() + 6) % 7] += x.seconds;
  const monday = mondayOf(today());
  const weekdays = weekdaySum.map((value, i) => ({sec: weekdayCount[i] ? value / weekdayCount[i] : 0,
    name: fmt(addDays(monday, i), {weekday: "long"}), label: fmt(addDays(monday, i), {weekday: "short"})}));
  const hours = hourly(list).map((sec, i) => ({sec, name: `${pad(i)}:00 to ${pad((i + 1) % 24)}:00`, label: i % 6 ? "" : `${pad(i)}:00`}));
  const peak = items => items.reduce((best, x) => x.sec > best.sec ? x : best, items[0]);

  const record = longestOf(all), best = [...perDay(all)].sort((a, b) => b[1] - a[1])[0], run = streaks(all);
  const line = (name, value, when) => h("div", {class: "line"}, h("span", {}, name),
    h("span", {}, h("strong", {}, value), when && h("div", {class: "soft"}, when)));

  return [top,
    tiles,
    h("section", {class: "card"}, h("h2", {}, `Study time per ${series.unit}`), chart(series.items, {focusable: true}),
      h("details", {}, h("summary", {class: "soft"}, "Show as a table"),
        h("table", {}, h("tr", {}, h("th", {}, series.unit === "day" ? "Day" : "Month"), h("th", {}, "Time")),
          series.items.map(x => h("tr", {}, h("td", {}, x.name), h("td", {}, dur(x.sec))))))),
    h("div", {class: "pair"},
      h("section", {class: "card"}, h("h2", {}, "By subject"), h("p", {class: "soft"}, "Share of the time in this period"),
        bySubject.length ? bySubject.map(x => h("div", {},
          h("div", {class: "row", style: "justify-content:space-between;margin-top:8px"}, h("span", {}, dot(x.id), nameOf(x.id)),
            h("span", {class: "soft"}, `${dur(x.sec)} (${Math.round(x.sec / sum * 100) || 0}%)`)),
          h("div", {class: "meter"}, h("div", {style: `width:${sum ? x.sec / sum * 100 : 0}%;background:${colourOf(x.id)}`}))))
          : h("p", {}, "No study time in this period.")),
      h("section", {class: "card"}, h("h2", {}, "Records"), h("p", {class: "soft"}, "From all your sessions, whatever the period"),
        h("div", {class: "split"},
          line("Longest session", record ? dur(record.seconds) : "None", record && shortDay(dayOf(record))),
          line("Best day", best ? dur(best[1]) : "None", best && shortDay(best[0])),
          line("Current streak", plural(run.current, "day")),
          line("Longest streak", plural(run.best, "day")),
          line("All-time total", dur(total(all)), all.length ? `since ${shortDay(first)}` : null)))),
    h("div", {class: "pair"},
      h("section", {class: "card"}, h("h2", {}, "By weekday"),
        h("p", {class: "soft"}, sum ? `Average per day. ${peak(weekdays).name} is your strongest.` : "Average per day"),
        chart(weekdays)),
      h("section", {class: "card"}, h("h2", {}, "By time of day"),
        h("p", {class: "soft"}, sum ? `Your busiest hour is ${peak(hours).name}.` : "Total time in each hour"),
        chart(hours))),
    calendar(all)];
};

/* ----- sessions ----- */
function editSession(x) {
  const d = x ? new Date(x.start) : new Date();
  formDialog(x ? "Edit session" : "Log a past session", [
    {name: "subject", label: "Subject", type: "select", value: x ? x.subjectId || "" : subjectOf(ui.logSubject) ? ui.logSubject : "",
      options: [["", "No subject"], ...S.subjects.map(y => [y.id, y.name])]},
    {name: "date", label: "Date", type: "date", required: true, max: today(), value: ymd(d)},
    {name: "time", label: "Start time", type: "time", required: true, value: `${pad(d.getHours())}:${pad(d.getMinutes())}`},
    {name: "minutes", label: "Length in minutes", type: "number", min: 0.1, step: "any", required: true,
      value: x ? +(x.seconds / 60).toFixed(2) : 30}
  ], v => {
    const startMs = new Date(`${v.date}T${v.time}`).getTime(), seconds = Math.round(Number(v.minutes) * 60);
    if (!(startMs > 0) || !(seconds > 0)) return;
    const unchanged = x && v.date === ymd(d) && v.time === `${pad(d.getHours())}:${pad(d.getMinutes())}`;
    const fields = {subjectId: v.subject || null, start: unchanged ? x.start : startMs, seconds};
    if (x) Object.assign(x, fields); else S.sessions.push({id: uid(), ...fields});
    commit();
  });
}
views.sessions = () => {
  ui.logSubject = validFilter(ui.logSubject);
  const found = S.sessions.filter(x => matches(x, ui.logSubject)).sort((a, b) => b.start - a.start);
  const days = [...new Set(found.map(dayOf))];
  return [header(`${plural(found.length, "session")}, ${dur(total(found))} in total`, "Sessions",
      subjectFilter(ui.logSubject, v => { ui.logSubject = v; ui.days = 14; render(); }),
      button("Log a past session", {class: "primary", onclick: () => editSession()}, "plus")),
    !found.length && empty(S.sessions.length ? "No sessions for this subject yet." : "No sessions yet. Start the chronometer to record your first one."),
    days.slice(0, ui.days).map(day => {
      const rows = found.filter(x => dayOf(x) === day);
      return h("section", {class: "day"},
        h("div", {class: "day-head"}, h("h2", {}, dayName(day), day === today() && h("span", {class: "burst"}, "NEW!")),
          h("span", {class: "soft"}, dur(total(rows)))),
        h("div", {class: "card log"},
          h("div", {class: "lh", "aria-hidden": "true"}, h("span", {}, "Subject"), h("span", {}, "Started"),
            h("span", {class: "r"}, "Length"), h("span", {class: "acts"}, "Actions")),
          rows.map(x => h("div", {class: "entry"},
            h("span", {class: "who"}, dot(x.subjectId), nameOf(x.subjectId)),
            h("span", {class: "soft", title: "Started at"}, timeOf(x.start)),
            h("span", {class: "len"}, dur(x.seconds)),
            h("span", {class: "row"}, h("button", {type: "button", class: "link", onclick: () => editSession(x)}, "Edit"),
              h("button", {type: "button", class: "link danger", onclick: () => {
                if (confirm(`Delete this ${dur(x.seconds)} session?`)) { S.sessions = S.sessions.filter(y => y !== x); commit(); }
              }}, "Delete"))))));
    }),
    days.length > ui.days && button("Show older days", {onclick: () => { ui.days += 14; render(); }})];
};

/* ----- planner ----- */
const hoursText = hours => `${+hours.toFixed(1)} h`;
const daysText = days => days < 0 ? "Exam passed" : days === 0 ? "Exam today" : `${plural(days, "day")} left`;
const progress = o => h("div", {class: "meter"},
  h("div", {style: `width:${o.x.goalHours ? Math.min(100, o.done / (o.x.goalHours * 3600) * 100) : 0}%;background:${colourOf(o.x.id)}`}));

/* Pace: the hours a day still needed (hours left over days left), counted as more for a hard subject
   and less for an easy one. Under 2 is on track, 4 or more is critical. */
function pace(o) {
  const load = o.perDay / 3600 * (DIFFICULTY[o.x.difficulty || 2].weight / DIFFICULTY[2].weight);
  const [level, text] = load >= 4 ? ["hot", "Critical pace"] : load >= 2 ? ["warm", "Intense pace"] : ["ok", "On track"];
  return h("span", {class: `pace ${level}`}, icon(level), text);
}
const isOpen = o => o.todayLeft >= 60;
const rank = all => all.filter(o => o.status === "active").sort((a, b) => isOpen(b) - isOpen(a) || b.score - a.score);

/* Where one subject stands. The daily share is fixed each morning: what was still missing when the day
   began, spread evenly over the days left before the exam. */
function outlook(x) {
  const list = S.sessions.filter(y => y.subjectId === x.id);
  const done = total(list), doneToday = total(list.filter(y => dayOf(y) === today()));
  const days = x.examDate ? daysBetween(today(), x.examDate) : null;
  const planned = x.goalHours ? x.goalHours * 3600 : null;
  const left = planned === null ? null : Math.max(0, planned - done);
  const o = {x, done, days, left, perDay: null, perWeek: null, todayLeft: null, score: 0};
  o.status = days !== null && days < 0 ? "past" : left === 0 ? "done" : planned === null || days === null ? "incomplete" : "active";
  if (o.status === "active") {
    const missing = Math.max(0, planned - (done - doneToday));
    o.perDay = missing / Math.max(1, days);
    o.perWeek = o.perDay * Math.min(7, Math.max(1, days));
    o.todayLeft = Math.min(left, Math.max(0, o.perDay - doneToday));
    // more hours a day, a closer exam and a harder subject all raise the priority
    o.score = o.perDay / 3600 * DIFFICULTY[x.difficulty || 2].weight * (1 + 7 / Math.max(1, days));
  }
  return o;
}
function reason(o) {
  const when = o.days === 0 ? "The exam is today" : o.days === 1 ? "The exam is tomorrow" : `The exam is in ${o.days} days`;
  const how = o.x.difficulty === 3 ? " and you marked it as hard" : o.x.difficulty === 1 ? " and you marked it as easy" : "";
  return `${when}${how}. ` + (o.todayLeft >= 60 ? `${dur(o.todayLeft)} still to do today.` : `${dur(o.left)} still to do in total.`);
}
views.planner = () => {
  const top = header("What to study next", "Planner");
  if (!S.subjects.length) return [top, empty(h("h2", {}, "No subjects yet"),
    h("p", {}, "Add a subject with its planned hours, exam date and difficulty to get a suggestion."),
    button("New subject", {class: "primary", onclick: () => editSubject()}, "plus"))];
  const all = S.subjects.map(outlook);
  const open = isOpen;
  const active = rank(all);
  const first = active[0];
  const sum = key => active.reduce((n, o) => n + o[key], 0);
  const edit = x => button("Edit", {class: "mini", "aria-label": `Edit ${x.name}`, onclick: () => editSubject(x)});
  const begin = (o, attrs) => button("Start", {...attrs, "aria-label": `Start timing ${o.x.name}`,
    disabled: !!S.timer, onclick: () => start(o.x.id)}, "play");
  const fact = (name, value) => h("div", {}, h("dt", {}, name), h("dd", {}, value));
  const others = (title, status, text) => {
    const items = all.filter(o => o.status === status);
    return items.length > 0 && h("section", {class: "card wide"}, h("h2", {}, title), h("div", {class: "split"},
      items.map(o => h("div", {class: "other"}, h("span", {}, dot(o.x.id), o.x.name), edit(o.x),
        h("span", {class: "soft"}, text(o))))));
  };
  return [top,
    first && h("section", {class: "card next", style: `border-left-color:${colourOf(first.x.id)}`},
      h("div", {},
        h("div", {class: "eyebrow"}, open(first) ? "Focus on" : "Today is covered. To get ahead"),
        h("div", {class: "figure", id: "suggestion"}, first.x.name),
        h("p", {}, reason(first))),
      begin(first, {class: "primary big"})),
    S.timer && h("p", {class: "soft"}, "A session is already open. Stop or discard it on the Chronometer tab before starting another."),
    active.length > 1 && h("p", {class: "soft", id: "totals"},
      `All subjects together: ${dur(sum("todayLeft"))} left today, ${dur(sum("perDay"))} a day, ${dur(sum("perWeek"))} over the coming week.`),
    first && h("section", {class: "card ranked wide"}, active.map((o, i) => h("article", {class: "rank"},
      h("div", {class: "rank-head"}, h("span", {class: "rank-no"}, i + 1),
        h("div", {class: "rank-name"}, h("h2", {}, dot(o.x.id), o.x.name), pace(o)),
        h("span", {class: "row"}, begin(o, {class: "mini"}), edit(o.x))),
      h("dl", {class: "facts"},
        fact("Days left", o.days === 0 ? "Exam today" : String(o.days)),
        fact("Per day", dur(o.perDay)),
        fact(o.days >= 7 ? "Per week" : "Before the exam", dur(o.perWeek)),
        fact("Left today", open(o) ? dur(o.todayLeft) : "Done")),
      progress(o),
      h("p", {class: "soft"}, `${dur(o.done)} of ${hoursText(o.x.goalHours)} studied. Exam on ${shortDay(o.x.examDate)}. `
        + `Difficulty: ${DIFFICULTY[o.x.difficulty || 2].name.toLowerCase()}.`)))),
    first && h("p", {class: "soft"}, "The order weighs the hours a day each subject needs, how close its exam is and how hard it is. "
      + "A subject moves down once its hours for today are done."),
    first && h("p", {class: "soft"}, "Pace: under 2 h a day is on track, 2 to 4 h is intense, 4 h or more is critical. "
      + "A hard subject counts about a quarter more, an easy one about a quarter less."),
    others("Add details to rank these", "incomplete", o => {
      const missing = [!o.x.goalHours && "planned hours", !o.x.examDate && "an exam date"].filter(Boolean).join(" and ");
      return `${o.days === null ? "" : `${daysText(o.days)}. `}Needs ${missing}.`;
    }),
    others("Planned hours reached", "done", o => `${dur(o.done)} studied${o.days === null ? "" : `. ${daysText(o.days)}`}.`),
    others("Exam passed", "past", o => `${dur(o.done)} studied, exam on ${shortDay(o.x.examDate)}.`)];
};

/* ----- subjects ----- */
function editSubject(x) {
  const used = c => S.subjects.filter(y => y.color === c).length;
  const free = [0, 1, 2, 3, 4, 5, 6, 7].sort((a, b) => used(a) - used(b) || a - b)[0];
  formDialog(x ? "Edit subject" : "New subject", [
    {name: "name", label: "Name", required: true, value: x ? x.name : ""},
    {name: "hours", label: "Hours planned, in total", type: "number", min: 0, step: "any", value: x && x.goalHours},
    {name: "exam", label: "Exam date", type: "date", value: x && x.examDate},
    {name: "difficulty", label: "How hard is it?", type: "choice", value: String(x && x.difficulty || 2),
      options: Object.entries(DIFFICULTY).map(([key, d]) => [key, d.name])},
    {name: "colour", label: "Colour", type: "colour", value: x ? x.color : free}
  ], v => {
    const fields = {name: v.name, color: Number(v.colour), goalHours: Number(v.hours) > 0 ? Number(v.hours) : null,
      examDate: v.exam || null, difficulty: Number(v.difficulty)};
    if (x) Object.assign(x, fields);
    else {
      const made = {id: uid(), ...fields};
      S.subjects.push(made);
      if (ui.tab === "chrono") { ui.pick = made.id; ui.saved = ""; if (S.timer) S.timer.subjectId = made.id; }
    }
    commit();
  });
}
function deleteSubject(x) {
  const n = S.sessions.filter(y => y.subjectId === x.id).length;
  if (!confirm(`Delete "${x.name}"?${n ? ` Its ${plural(n, "session")} will stay in your history as "No subject".` : ""}`)) return;
  S.subjects = S.subjects.filter(y => y !== x);
  S.sessions.forEach(y => { if (y.subjectId === x.id) y.subjectId = null; });
  if (S.timer && S.timer.subjectId === x.id) S.timer.subjectId = null;
  commit();
}
views.subjects = () => [
  header(plural(S.subjects.length, "subject"), "Subjects",
    button("New subject", {class: "primary", onclick: () => editSubject()}, "plus")),
  S.subjects.length ? h("div", {class: "grid"}, S.subjects.map(x => {
    const o = outlook(x);
    const percent = x.goalHours && Math.floor(o.done * 100 / (x.goalHours * 3600) + 1e-9);
    const last = S.sessions.reduce((max, y) => y.subjectId === x.id ? Math.max(max, y.start) : max, 0);
    const detail = (name, value) => h("div", {class: "subject-line"}, h("span", {}, name), h("strong", {}, value));
    return h("article", {class: "card subject"},
      h("div", {class: "subject-head"}, h("h2", {}, dot(x.id), x.name),
        h("button", {type: "button", class: "link", "aria-label": `Edit ${x.name}`, onclick: () => editSubject(x)}, "Edit"),
        h("button", {type: "button", class: "link close", "aria-label": `Delete ${x.name}`, title: "Delete",
          onclick: () => deleteSubject(x)}, icon("cross"))),
      h("div", {class: "subject-line hours"}, h("strong", {}, `${(o.done / 3600).toFixed(1)}h`),
        h("span", {}, x.goalHours ? `of ${+x.goalHours.toFixed(1)}h goal (${percent}%)` : "No goal set")),
      progress(o),
      h("div", {class: "subject-line"}, h("span", {}, x.examDate ? `Exam: ${x.examDate}` : "No exam date"),
        x.examDate && h("strong", {}, daysText(o.days))),
      h("div", {class: "details"},
        detail("Difficulty", x.difficulty ? DIFFICULTY[x.difficulty].name : "Not set"),
        o.status === "active" && [detail("Per day", dur(o.perDay)),
          detail(o.days >= 7 ? "Per week" : "Before the exam", dur(o.perWeek))],
        detail("Last studied", last ? dayName(ymd(new Date(last))) : "Not yet")),
      button("Start session", {disabled: !!S.timer, onclick: () => start(x.id)}, "play"));
  })) : empty(h("h2", {}, "No subjects yet"),
    h("p", {}, "Add one, such as “Maths Paper 2”, to see where your time goes."))
];

/* ---------- backup ---------- */
function exportData() {
  const url = URL.createObjectURL(new Blob([JSON.stringify(S, null, 1)], {type: "application/json"}));
  const a = h("a", {href: url, download: `study-log-${today()}.json`});
  document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
function importData() {
  h("input", {type: "file", accept: ".json", onchange: async e => {
    try {
      const d = JSON.parse(await e.target.files[0].text());
      if (!Array.isArray(d.subjects) || !Array.isArray(d.sessions)) throw new Error();
      if (!confirm("Replace everything here with the contents of this file?")) return;
      S = {...normalize(d), rev: S.rev};
      ui.saved = ""; ui.pick = "";
      commit();
    } catch (err) { alert("That file is not a Study Log backup."); }
  }}).click();
}

/* ---------- page ---------- */
const systemDark = matchMedia("(prefers-color-scheme: dark)");
function applyTheme() {  // the saved choice wins; until you choose, it follows the computer
  const root = document.documentElement;
  if (S) root.dataset.theme = S.theme || (systemDark.matches ? "dark" : "light");
  for (const b of document.querySelectorAll("[data-mode]")) b.setAttribute("aria-pressed", String(b.dataset.mode === root.dataset.theme));
}
systemDark.addEventListener("change", applyTheme);
/* The window around the pages: title, address bar, hit counter and the scrolling status line. */
const odo = h("div", {class: "odo", role: "img"}), stamp = h("div", {class: "stamp"});
const ticker = document.getElementById("ticker");
let tickerShown = "";
function tickerText() {
  const todays = S.sessions.filter(x => dayOf(x) === today());
  const all = S.subjects.map(outlook);
  const items = [S.sessions.length ? "Welcome back to your Study Log!" : "Welcome to your Study Log!", `Today: ${dur(total(todays))} in ${plural(todays.length, "session")}`];
  const run = streaks(S.sessions).current;
  if (run > 0) items.push(`Streak: ${plural(run, "day")}`);
  const first = rank(all)[0];
  if (first) items.push(`Focus on ${first.x.name}`);
  const soon = all.filter(o => o.days !== null && o.days >= 0).sort((a, b) => a.days - b.days)[0];
  if (soon) items.push(`Next exam: ${soon.x.name} ${soon.days === 0 ? "today" : soon.days === 1 ? "tomorrow" : `in ${soon.days} days`}`);
  return items.join("   ★   ") + "   ★   ";
}
function paintTicker() {
  const text = tickerText();
  if (text === tickerShown) return;  // the same words keep scrolling instead of starting over
  tickerShown = text;
  const half = () => h("span", {}, text.repeat(Math.max(1, Math.ceil(1500 / (text.length * 6.5)))));
  ticker.replaceChildren(half(), half());
  ticker.style.animationDuration = `${Math.max(30, text.length * 0.32)}s`;
}
function renderChrome() {
  const hours = Math.min(999999, Math.floor(total(S.sessions) / 3600));
  odo.replaceChildren(...String(hours).padStart(6, "0").split("").map(c => h("span", {}, c)));
  odo.setAttribute("aria-label", `${plural(hours, "hour")} studied in total`);
  const last = S.sessions.reduce((max, x) => Math.max(max, x.start), 0);
  stamp.textContent = last ? shortDay(ymd(new Date(last))) : "Not yet";
  paintTicker();
}
function render() {
  drawnOn = today();
  applyTheme();
  renderChrome();
  for (const b of document.querySelectorAll("#nav button")) b.setAttribute("aria-current", b.dataset.tab === ui.tab ? "page" : "false");
  document.getElementById("main").replaceChildren(...[views[ui.tab]()].flat(Infinity).filter(Boolean));
  const grid = document.querySelector(".calendar");
  if (grid) grid.scrollLeft = grid.scrollWidth;
  if (ui.flyback && ui.tab === "chrono") {  // hands sweep back to zero after stop or discard
    dial.node.getBoundingClientRect();
    dial.node.classList.add("fly");
    setTimeout(() => dial.node.classList.remove("fly"), 700);
  }
  ui.flyback = false;
  if (running()) dial.node.classList.remove("fly");
  animate();
}
document.getElementById("nav").append(...TABS.map(([key, text]) => h("button", {type: "button", "data-tab": key, onclick: e => {
  if (!S) return;
  if (e.detail) e.currentTarget.blur();  // after a mouse click, Space should work the chronometer again
  ui.tab = key; ui.saved = "";
  render();
  window.scrollTo(0, 0);
}}, icon(key), text)));
document.getElementById("brand-icon").append(icon("chrono"));
document.getElementById("tools").append(
  h("div", {class: "seg", role: "group", "aria-label": "Colour theme"}, [["light", "sun", "Day"], ["dark", "moon", "Night"]]
    .map(([mode, picture, text]) => h("button", {type: "button", "data-mode": mode, "aria-pressed": "false", onclick: () => {
      if (!S) return;
      S.theme = mode;
      applyTheme();
      save();
    }}, icon(picture), h("span", {}, text)))));
document.getElementById("foot").append(
  h("button", {type: "button", class: "cbtn", onclick: () => S && exportData()}, icon("download"), "Export"),
  h("button", {type: "button", class: "cbtn", onclick: () => S && importData()}, icon("upload"), "Import"),
  h("span", {class: "cb-note"}, "Saved on this computer, next to the script."));
document.getElementById("widgets").append(
  h("section", {class: "widget"}, h("h3", {}, "Hours studied"),
    h("div", {class: "w-body"}, odo, h("p", {class: "w-note"}, "in total, since you began"))),
  h("section", {class: "widget"}, h("h3", {}, "Last updated"), h("div", {class: "w-body"}, stamp)));

document.addEventListener("keydown", e => {
  if (!S || ui.tab !== "chrono" || e.code !== "Space" || e.repeat || e.ctrlKey || e.metaKey || e.altKey) return;
  if (document.querySelector("dialog") || (e.target.closest && e.target.closest("input,select,button,a,summary,[tabindex]"))) return;
  e.preventDefault();
  toggle();
});
window.addEventListener("beforeunload", e => { if (dirty || saving) e.preventDefault(); });
document.addEventListener("visibilitychange", async () => {
  if (document.hidden || saving || dirty || !S || document.querySelector("dialog")) return;
  const rev = S.rev, before = S, count = saves;
  try {
    const d = await (await fetch("/api/data", {cache: "no-store"})).json();
    // (a save that went through meanwhile makes this answer older than what the page has)
    if (d.rev !== rev && S === before && saves === count && !dirty && !saving) { S = normalize(d); render(); }
  } catch (e) { banner("The script is not running. Start it again to keep saving."); }
});
load().then(render).catch(e => banner(`Could not read your data: ${e.message}. Nothing has been overwritten.`));
</script>
</body>
</html>
"""


def page_for(store):
    """The page, already in the saved colour theme so it never flashes the other one."""
    try:
        with store.lock:
            theme = store.load().get("theme")
    except (OSError, ValueError):
        theme = None
    if theme in ("light", "dark"):
        return PAGE.replace('<html lang="en">', '<html lang="en" data-theme="%s">' % theme, 1)
    return PAGE


def make_handler(store):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, status, body, kind, extra=()):
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            for name, value in extra:
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

        def send_json(self, status, value):
            self.reply(status, json.dumps(value).encode("utf-8"), "application/json; charset=utf-8")

        def local_request(self):
            """Reject requests that other websites try to send to this server."""
            port = self.server.server_address[1]
            hosts = {"127.0.0.1:%d" % port, "localhost:%d" % port}
            origin = self.headers.get("Origin")
            return (self.headers.get("Host") in hosts
                    and (origin is None or origin in {"http://" + h for h in hosts}))

        def do_GET(self):
            if not self.local_request():
                return self.send_json(403, {"error": "forbidden"})
            if self.path == "/":
                return self.reply(200, page_for(store).encode("utf-8"), "text/html; charset=utf-8",
                                  [("Content-Security-Policy", PAGE_POLICY)])
            if self.path == "/api/ping":
                return self.send_json(200, {"app": "study-log", "version": VERSION, "design": DESIGN,
                                            "data": str(store.path)})
            if self.path == "/api/data":
                try:
                    with store.lock:  # (not while a save replaces the file: Windows would refuse the save)
                        data = store.load()
                    return self.send_json(200, finite(data))
                except (OSError, ValueError) as error:
                    return self.send_json(500, {"error": "%s (%s)" % (error, store.path)})
            self.send_json(404, {"error": "not found"})

        def do_POST(self):
            if not self.local_request() or self.headers.get("Content-Type") != "application/json":
                return self.send_json(403, {"error": "forbidden"})
            if self.path != "/api/data":
                return self.send_json(404, {"error": "not found"})
            try:
                length = int(self.headers.get("Content-Length", ""))
                if not 0 < length <= MAX_BODY:
                    raise ValueError("the data is empty or too large")
                data = read_json(self.rfile.read(length).decode("utf-8"))
                self.send_json(200, {"rev": store.save(data)})
            except Conflict:
                self.send_json(409, {"error": "changed elsewhere"})
            except ValueError as error:
                self.send_json(400, {"error": str(error)})
            except OSError as error:
                self.send_json(500, {"error": str(error)})

    return Handler


class Server(ThreadingHTTPServer):
    # On Windows, address reuse would let two copies share one port.
    allow_reuse_address = os.name != "nt"


def running_copy(port):
    """Details of a Study Log already listening on this port, or None."""
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open("http://127.0.0.1:%d/api/ping" % port, timeout=1) as reply:
            info = json.load(reply)
        return info if info.get("app") == "study-log" else None
    except Exception:  # whatever is on that port, it is not a copy we can talk to
        return None


def stop_with(message):
    print(message)
    if os.name == "nt" and sys.stdin and sys.stdin.isatty():
        input("Press Enter to close this window.")  # otherwise a double-clicked window vanishes
    sys.exit(1)


def port_number(text):
    port = int(text)
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError("a port is a number from 1 to 65535")
    return port


def main():
    parser = argparse.ArgumentParser(description="Offline study chronometer.")
    parser.add_argument("--port", type=port_number, default=8765)
    parser.add_argument("--data", type=Path, default=Path(__file__).resolve().with_name("study_data.json"),
                        help="where to keep your data")
    parser.add_argument("--no-browser", action="store_true", help="do not open the browser")
    args = parser.parse_args()
    store = Store(args.data.resolve())

    server = None
    for port in range(args.port, min(args.port + 10, 65536)):
        try:
            server = Server(("127.0.0.1", port), make_handler(store))
            break
        except OSError:
            other = running_copy(port)
            if other and other.get("data") == str(store.path):
                theirs = other.get("design") or "minimal"  # copies from before the Vista edition are minimal
                if theirs != DESIGN:
                    stop_with("The %s edition of Study Log is already running on this data. Close its window "
                              "(or press Ctrl+C in it), then start this one again." % theirs.capitalize())
                if other.get("version") != VERSION:
                    stop_with("An older copy of Study Log is still running. Close its window "
                              "(or press Ctrl+C in it), then start this one again.")
                url = "http://127.0.0.1:%d/" % port
                print("Study Log is already running at " + url)
                if not args.no_browser:
                    webbrowser.open(url)
                return
    if server is None:
        stop_with("No free port found. Try: python %s --port 9000" % SCRIPT_NAME)

    url = "http://127.0.0.1:%d/" % server.server_address[1]
    print("Study Log is running at " + url)
    print("Your data is saved in " + str(store.path))
    print("Keep this window open while you use it. Press Ctrl+C to stop.")
    if sys.stdout:
        sys.stdout.flush()
    if not args.no_browser:
        threading.Timer(0.3, webbrowser.open, [url]).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
