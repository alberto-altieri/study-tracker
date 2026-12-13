#!/usr/bin/env python3
"""Study Log: an offline study chronometer with statistics and an exam planner.

Run:   python study_tracker.py
Stop:  press Ctrl+C in this window (or close the window)

Everything is kept next to this script:
    study_data.json   subjects (hours, exam dates), sessions and settings
    study_backups/    one automatic backup per day (the last 14 are kept)

Needs Python 3.8 or newer. No packages to install and no internet connection.

There is also a Vista edition, study_tracker_vista.py: the same features and the same data file in a
glossy glass-and-chrome look. Keep both in one folder to switch between them (just not both at once).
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
DESIGN = "minimal"  # the Vista edition has the same data and features with another look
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
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Crect x='13' y='1' width='6' height='5' rx='1' fill='%230f243a'/%3E%3Ccircle cx='16' cy='18' r='12' fill='%23fefaf1' stroke='%230f243a' stroke-width='3'/%3E%3Cpath d='M16 18l5-6' stroke='%23b32228' stroke-width='2.5' stroke-linecap='round'/%3E%3C/svg%3E">
<script>
if (!document.documentElement.dataset.theme)
  document.documentElement.dataset.theme = matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
</script>
<style>
:root{color-scheme:light;
 --bg:#fbf5e8;--paper:#fefaf1;--side:#f4ecde;--side-on:#e6ddcc;--ink:#06192c;--soft:#495766;--rule:#d8d0c3;--muted:#eee7db;
 --btn:#0f243a;--btn-ink:#fbf4e8;--green:#2a583c;--red:#b32228;--amber:#9a5b00;--case:#0f243a;--none:#8d8a82;
 --c0:#2f6fb5;--c1:#cb6a2c;--c2:#00917c;--c3:#b58200;--c4:#c4558d;--c5:#3f8a2a;--c6:#6f55b8;--c7:#bb3b40;
 --h0:#ece4d5;--h1:#c3dac6;--h2:#8cb898;--h3:#548e6b;--h4:#2a583c;
 --ok-bg:#d9f0df;--ok-ink:#0d6b47;--warm-bg:#fcedbd;--warm-ink:#855300;--hot-bg:#f9dbd7;--hot-ink:#a51c22;
 --serif:"Source Serif 4","Source Serif Pro",Lora,"Iowan Old Style","Palatino Linotype",Palatino,Georgia,serif;
 --sans:Inter,system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;
 --mono:ui-monospace,"SF Mono","Cascadia Mono",Menlo,Consolas,"DejaVu Sans Mono",monospace}
:root[data-theme=dark]{color-scheme:dark;
 --bg:#0b121a;--paper:#121c26;--side:#0e1720;--side-on:#1b2530;--ink:#f3eee3;--soft:#b4ada0;--rule:#29343f;--muted:#1b2530;
 --btn:#daccb1;--btn-ink:#0b1723;--green:#3fa66b;--red:#e85854;--amber:#e0a243;--case:#daccb1;--none:#7d7a73;
 --c0:#4a8fd6;--c1:#d9742f;--c2:#1aa38c;--c3:#bd8a10;--c4:#d4649c;--c5:#4f9e38;--c6:#8f78d6;--c7:#da585c;
 --h0:#222c36;--h1:#1f4c36;--h2:#2c6d49;--h3:#3fa66b;--h4:#8fe0b0;
 --ok-bg:#12372a;--ok-ink:#82dcb0;--warm-bg:#3d300c;--warm-ink:#f6cd6a;--hot-bg:#46191c;--hot-ink:#ffa39d}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 var(--sans)}
h1{font:500 clamp(32px,5vw,46px)/1.1 var(--serif);margin:0;letter-spacing:-.01em}
h2{font:500 21px/1.3 var(--serif);margin:0;overflow-wrap:anywhere}
p{margin:4px 0}
.eyebrow{font-size:11px;letter-spacing:.18em;text-transform:uppercase;color:var(--soft);margin-bottom:2px}
.soft{color:var(--soft);font-size:13px}
.icon{width:17px;height:17px;flex:none;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
.icon.solid{fill:currentColor}

button,input,select{font:inherit;color:inherit}
input,select{background:var(--paper);border:1px solid var(--rule);border-radius:8px;padding:8px 10px;min-width:0}
.btn{display:inline-flex;align-items:center;justify-content:center;gap:8px;background:var(--paper);border:1px solid var(--rule);border-radius:8px;padding:8px 16px;font-weight:500;cursor:pointer;white-space:nowrap}
.btn:hover{background:var(--muted)}
.btn.primary{background:var(--btn);border-color:var(--btn);color:var(--btn-ink)}
.btn.primary:hover{filter:brightness(1.15)}
.btn.danger{color:var(--red)}
.btn.mini{padding:3px 10px;font-size:13px}
.btn.big{padding:12px 18px}
.btn.square{padding:8px 12px}
.btn:disabled{opacity:.45;cursor:default;filter:none}
:focus-visible{outline:2px solid var(--green);outline-offset:2px}

.app{display:grid;grid-template-columns:230px minmax(0,1fr);min-height:100vh}
aside{background:var(--side);border-right:1px solid var(--rule);display:flex;flex-direction:column;position:sticky;top:0;height:100vh;overflow-y:auto}
.brand{display:flex;align-items:center;gap:11px;padding:16px;border-bottom:1px solid var(--rule)}
.brand svg{width:34px;height:34px;flex:none}
.brand strong{display:block;font:500 18px/1.2 var(--serif)}
.brand span{display:block;font-size:10px;letter-spacing:.14em;text-transform:uppercase;color:var(--soft)}
nav{display:flex;flex-direction:column;gap:2px;padding:10px 8px}
nav button,.side-foot>button{display:flex;align-items:center;gap:12px;border:0;background:none;border-radius:8px;padding:8px 11px;font-size:14px;font-weight:500;color:var(--soft);cursor:pointer;text-align:left}
nav button:hover,.side-foot>button:hover{background:var(--side-on)}
nav button[aria-current=page]{background:var(--side-on);color:var(--ink)}
.side-foot{margin-top:auto;border-top:1px solid var(--rule);padding:10px 8px;display:flex;flex-direction:column}
.side-foot p{font-size:11px;color:var(--soft);padding:6px 11px 0;margin:0}
.side-foot .seg{display:flex;flex-wrap:nowrap;margin:0 3px 6px;background:var(--side-on)}
.side-foot .seg button{flex:1;display:flex;align-items:center;justify-content:center;gap:6px;padding:4px 10px;font-size:13px}
main{width:100%;max-width:1080px;margin:0 auto;padding:38px 40px 64px}
@media (max-width:800px){
 .app{display:block}
 aside{position:static;height:auto;border-right:0;border-bottom:1px solid var(--rule);overflow:visible}
 .brand{padding:10px 14px}
 nav{flex-direction:row;flex-wrap:wrap;padding:6px 8px}
 nav button{padding:6px 9px;gap:7px}
 .side-foot{flex-direction:row;flex-wrap:wrap;align-items:center;padding:4px 8px}
 .side-foot .seg{margin:0 6px 0 3px}
 .side-foot p{display:none}
 main{padding:22px 14px 48px}
}

/* a page header sits on a chronometer scale */
.page{display:flex;justify-content:space-between;align-items:flex-end;gap:14px;flex-wrap:wrap;margin-bottom:26px;padding-bottom:22px;border-bottom:1px solid var(--soft);
 background:repeating-linear-gradient(90deg,var(--soft) 0 1px,transparent 1px 40px) left bottom/100% 11px no-repeat,
  repeating-linear-gradient(90deg,var(--rule) 0 1px,transparent 1px 8px) left bottom/100% 6px no-repeat}
.row{display:flex;gap:8px;align-items:center;flex-wrap:wrap}

.card{background:var(--paper);border:1px solid var(--rule);border-radius:12px;padding:20px 22px;box-shadow:0 1px 3px rgb(6 25 44/.07);min-width:0}
.figure{font:500 34px/1.15 var(--serif);margin:2px 0}
.stack{display:grid;gap:18px;min-width:0}
.bench{display:grid;grid-template-columns:minmax(0,1.7fr) minmax(0,1fr);gap:20px;align-items:start}
@media (max-width:1180px){.bench{grid-template-columns:minmax(0,1fr)}}
.chrono-card{text-align:center}
.card-head{display:flex;justify-content:space-between;align-items:center;gap:12px;text-align:left}
.lamp{width:12px;height:12px;border-radius:50%;background:var(--rule);flex:none}
.lamp.running{background:var(--green);box-shadow:0 0 0 4px color-mix(in srgb,var(--green) 25%,transparent)}
.lamp.paused{background:var(--amber)}

.clockwrap{container-type:inline-size;margin:18px 0 20px}
.clockface{display:flex;align-items:center;gap:14px}
.dial{display:block;flex:none;width:104px;height:auto;user-select:none}
.dial .knob{fill:var(--case)}
.dial .crown{cursor:pointer}
.dial .case{fill:var(--paper);stroke:var(--case);stroke-width:9}
.dial .face{fill:none;stroke:transparent;stroke-width:5}
.dial.running .face{stroke:var(--green)}
.dial .tick{stroke:var(--soft);stroke-width:2;opacity:.45}
.dial .tick.major{stroke:var(--ink);stroke-width:4.5;opacity:1}
.dial .sub{fill:none;stroke:var(--rule);stroke-width:2.5}
.dial .counter{stroke:var(--ink);stroke-width:5;stroke-linecap:round}
.dial .sweep line{stroke:var(--red);stroke-width:4;stroke-linecap:round}
.dial .pin{fill:var(--case)}
.dial.fly .hand{transition:transform .6s cubic-bezier(.55,0,.2,1)}
@media (prefers-reduced-motion:reduce){.dial.fly .hand{transition:none}}
.readout{flex:1;min-width:0;text-align:center;white-space:nowrap;font:400 min(calc((100cqi - 120px)/4.45),120px)/1.1 var(--mono);font-variant-numeric:tabular-nums;letter-spacing:-.05em}
@container (max-width:430px){.clockface{flex-direction:column-reverse;gap:14px}.readout{flex:none;font-size:21cqi}.dial{width:116px}}
.pick,.controls{display:flex;gap:8px;max-width:430px;margin:0 auto 10px}
.controls{flex-wrap:wrap}
.pick select{flex:1}
.controls .btn{flex:1}
.hint{min-height:20px;margin:4px 0 0}
@media (hover:none){.keys{visibility:hidden}}

.split{margin-top:10px}
.line{display:flex;justify-content:space-between;align-items:baseline;gap:12px;border-top:1px solid var(--rule);padding:7px 0}
.line:last-child{padding-bottom:0}
.line>span:first-child{overflow-wrap:anywhere;min-width:0}
.line>:last-child{text-align:right}
.dot{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:8px;flex:none}
.empty{border:1px dashed var(--rule);border-radius:12px;padding:34px 20px;text-align:center;color:var(--soft);background:var(--paper)}
.empty h2{color:var(--ink);margin-bottom:4px}
.empty .btn{margin-top:14px}

.toolbar{display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap;margin-bottom:18px}
.seg{display:inline-flex;flex-wrap:wrap;gap:2px;background:var(--muted);border-radius:10px;padding:4px}
.seg button{border:0;background:none;border-radius:7px;padding:5px 13px;font-size:14px;font-weight:500;color:var(--soft);cursor:pointer}
.seg button[aria-pressed=true]{background:var(--paper);color:var(--ink);box-shadow:0 1px 2px rgb(6 25 44/.18)}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:14px;margin-bottom:18px}
.tiles .card{padding:14px 16px}
.tiles .figure{font-size:27px;white-space:nowrap}
.up{color:var(--green)}
.down{color:var(--amber)}
.pair{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:18px;margin-top:18px;align-items:start}
@media (max-width:920px){.pair{grid-template-columns:minmax(0,1fr)}}
.wide{margin-top:18px}

.chart{margin-top:34px}
.plot{position:relative;height:190px;margin-left:38px}
.chart.small .plot{height:92px}
.gridline{position:absolute;left:0;right:0;border-top:1px solid var(--rule)}
.gridline span{position:absolute;right:100%;top:-8px;margin-right:7px;font-size:11px;line-height:16px;color:var(--soft);white-space:nowrap}
.cols,.xaxis{display:flex;gap:2px}
.cols{position:absolute;inset:0}
.col{flex:1;min-width:0;display:flex;align-items:flex-end;justify-content:center;position:relative}
.bar{width:100%;max-width:24px;background:var(--green);border-radius:4px 4px 0 0}
.col:hover,.col:focus-visible{background:color-mix(in srgb,var(--rule) 45%,transparent)}
.col:hover::after,.col:focus-visible::after{content:attr(data-tip);position:absolute;bottom:100%;margin-bottom:5px;white-space:nowrap;background:var(--btn);color:var(--btn-ink);font-size:12px;padding:3px 8px;border-radius:6px;z-index:3;pointer-events:none}
.col:nth-child(-n+4)::after{left:0}
.col:nth-last-child(-n+4)::after{right:0}
.xaxis{margin:5px 0 0 38px;font-size:11px;color:var(--soft);height:17px}
.xaxis span{flex:1;min-width:0;display:flex;justify-content:center;white-space:nowrap}

.meter{height:8px;border-radius:4px;background:var(--muted);overflow:hidden;margin:5px 0 12px}
.meter div{height:100%;border-radius:0 4px 4px 0}
.calendar{overflow-x:auto;padding-bottom:8px;margin-top:12px}
.months,.heat{display:grid;grid-auto-flow:column;grid-auto-columns:13px;gap:3px;width:max-content}
.months{height:18px;font-size:11px;color:var(--soft);white-space:nowrap;padding-right:20px}
.heat{grid-template-rows:repeat(7,13px)}
.cell{display:inline-block;width:13px;height:13px;border-radius:3px;background:var(--h0)}
.l1{background:var(--h1)}.l2{background:var(--h2)}.l3{background:var(--h3)}.l4{background:var(--h4)}
.legend{display:flex;flex-wrap:wrap;gap:5px 14px;font-size:12px;color:var(--soft);margin-top:4px}
.legend span{display:inline-flex;align-items:center;gap:5px}
details{margin-top:18px}
summary{cursor:pointer}
table{width:100%;border-collapse:collapse;font-size:14px;margin-top:10px}
th,td{text-align:left;padding:5px 8px 5px 0;border-bottom:1px solid var(--rule)}
th:last-child,td:last-child{text-align:right}

.day{margin-bottom:22px}
.day-head{display:flex;justify-content:space-between;align-items:baseline;gap:12px;margin:0 2px 8px}
.log{padding:4px 18px}
.entry{display:grid;grid-template-columns:minmax(0,1fr) 60px 96px auto;gap:14px;align-items:center;padding:9px 0;border-top:1px solid var(--rule)}
.entry:first-child{border-top:0}
.who{display:flex;align-items:center;overflow-wrap:anywhere}
.len{text-align:right;font:500 15px var(--mono);font-variant-numeric:tabular-nums}
@media (max-width:560px){.entry{grid-template-columns:minmax(0,1fr) auto;row-gap:4px}}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(290px,100%),1fr));gap:16px}
.subject{padding:16px 18px 18px;font-size:14px;display:flex;flex-direction:column}
.subject-head{display:flex;align-items:flex-start;gap:2px}
.subject-head h2{flex:1;min-width:0;font-size:20px}
.subject-head .dot{width:13px;height:13px;margin-right:9px}
.link{background:none;border:0;border-radius:6px;padding:2px 6px;color:var(--soft);cursor:pointer;display:inline-flex;align-items:center;min-height:28px}
.link:hover{background:var(--muted);color:var(--ink)}
.link.close:hover{color:var(--red)}
.subject-line{display:flex;justify-content:space-between;align-items:baseline;gap:4px 12px;flex-wrap:wrap;color:var(--soft)}
.subject-line.hours{margin-top:auto;padding-top:12px}
.subject-line.hours strong{font:600 17px var(--mono);color:var(--ink)}
.subject-line strong{font-weight:500;color:var(--ink)}
.subject .meter{height:8px;margin:8px 0 12px}
.details{border-top:1px solid var(--rule);margin-top:12px;padding-top:8px;display:grid;gap:3px}
.subject>.btn{margin-top:14px;width:100%;padding:6px 12px}
.pace{font-size:13px;font-weight:500;line-height:24px;border-radius:999px;padding:0 12px;white-space:nowrap}
.pace.ok{background:var(--ok-bg);color:var(--ok-ink)}
.pace.warm{background:var(--warm-bg);color:var(--warm-ink)}
.pace.hot{background:var(--hot-bg);color:var(--hot-ink)}
.next{display:flex;justify-content:space-between;align-items:center;gap:18px;flex-wrap:wrap;border-left-width:5px;margin-bottom:12px}
.ranked{padding-top:4px;padding-bottom:4px;margin-bottom:12px}
.rank{padding:12px 0;border-top:1px solid var(--rule)}
.rank:first-child{border-top:0}
.rank-head{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.rank-name{flex:1;min-width:140px;display:flex;align-items:center;gap:6px 12px;flex-wrap:wrap}
.rank-name h2{font-size:19px}
.rank-no{font:500 20px var(--serif);color:var(--soft);min-width:18px}
.facts{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px 10px;margin:8px 0 6px}
.rank .meter{height:6px;margin:4px 0}
.other{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:2px 12px;align-items:center;border-top:1px solid var(--rule);padding:8px 0}
.other:last-child{padding-bottom:0}
.other>span:first-child{overflow-wrap:anywhere}
@media (max-width:620px){.facts{grid-template-columns:repeat(2,minmax(0,1fr))}}
.facts dt{font-size:12px;color:var(--soft)}
.facts dd{margin:0;font:500 19px/1.3 var(--serif)}

dialog{max-height:92vh;overflow-y:auto;border:1px solid var(--rule);border-radius:14px;background:var(--paper);color:var(--ink);width:min(440px,92vw);padding:22px;box-shadow:0 20px 50px rgb(0 0 0/.25)}
dialog::backdrop{background:rgb(6 18 30/.5)}
dialog h2{margin-bottom:14px}
.field{display:block;margin-bottom:12px;font-size:13px;color:var(--soft)}
.field>input,.field>select{display:block;width:100%;margin-top:4px;font-size:15px;color:var(--ink)}
fieldset{border:0;padding:0;margin:0 0 14px;font-size:13px;color:var(--soft)}
.choice{margin-top:6px}
.choice label{position:relative;cursor:pointer}
.choice input{position:absolute;opacity:0;pointer-events:none}
.choice span{display:block;padding:5px 18px;border-radius:7px;font-size:14px;font-weight:500}
.choice input:checked+span{background:var(--paper);color:var(--ink);box-shadow:0 1px 2px rgb(6 25 44/.18)}
.choice input:focus-visible+span{outline:2px solid var(--green)}
.swatches{display:flex;flex-wrap:wrap;gap:10px;padding-top:8px}
.swatches input{appearance:none;width:26px;height:26px;border-radius:50%;margin:0;padding:0;border:0;cursor:pointer}
.swatches input:checked{outline:2px solid var(--ink);outline-offset:3px}
dialog .actions{display:flex;justify-content:space-between;margin-top:6px}
#banner{background:var(--red);color:#fff;padding:8px 16px;text-align:center;position:sticky;top:0;z-index:5}
</style>
</head>
<body>
<div id="banner" role="alert" hidden></div>
<div class="app">
  <aside>
    <div class="brand">
      <svg viewBox="0 0 32 32" aria-hidden="true"><rect x="13" y="1" width="6" height="5" rx="1" style="fill:var(--case)"/><circle cx="16" cy="18" r="12" style="fill:var(--paper);stroke:var(--case);stroke-width:3"/><path d="M16 18l5-6" style="stroke:var(--red);stroke-width:2.5;stroke-linecap:round"/></svg>
      <div><strong>Study Log</strong><span>Chronometer</span></div>
    </div>
    <nav id="nav" aria-label="Sections"></nav>
    <div class="side-foot" id="foot"></div>
  </aside>
  <main id="main"></main>
</div>
<script>
"use strict";
const LOCALE = "en-GB";
const LONG_SESSION = 3 * 3600;
const TABS = [["chrono", "Chronometer"], ["planner", "Planner"], ["stats", "Statistics"], ["sessions", "Sessions"], ["subjects", "Subjects"]];
const RANGES = [["7d", "7 days"], ["30d", "30 days"], ["12m", "12 months"], ["all", "All time"]];
const COLOUR_NAMES = ["Blue", "Orange", "Teal", "Ochre", "Rose", "Green", "Violet", "Red"];
const ICONS = {
  chrono: "M12 6a7.5 7.5 0 1 0 0 15a7.5 7.5 0 1 0 0-15zM10 2.5h4M12 2.5V6M12 13.5l3-3.5",
  stats: "M5 20v-8M12 20V4M19 20v-5",
  sessions: "M9 6h11M9 12h11M9 18h11M4 6h.01M4 12h.01M4 18h.01",
  subjects: "M3.5 4.5h8l9 9-7 7-9-9zM8 8.5h.01",
  download: "M12 4v11M7 11l5 5 5-5M5 20h14",
  upload: "M12 16V5M7 9l5-5 5 5M5 20h14",
  play: "M8 5.5l10 6.5-10 6.5z",
  pause: "M8 5h2.5v14H8zM13.5 5H16v14h-2.5z",
  stop: "M7 7h10v10H7z",
  cross: "M6 6l12 12M18 6L6 18",
  plus: "M12 5v14M5 12h14",
  planner: "M5 21V4M5 4.5h12l-2.5 4 2.5 4H5",
  sun: "M12 8a4 4 0 1 0 0 8a4 4 0 1 0 0-8zM12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.5 1.5M17.5 17.5L19 19M19 5l-1.5 1.5M6.5 17.5L5 19",
  moon: "M20 14.5A8 8 0 0 1 9.500 4a8 8 0 1 0 10.5 10.500z"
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
const icon = (name, solid) => s("svg", {viewBox: "0 0 24 24", class: solid ? "icon solid" : "icon", "aria-hidden": "true"},
  s("path", {d: ICONS[name]}));
const button = (text, attrs, iconName, solid) => h("button", {type: "button", ...attrs, class: `btn ${attrs.class || ""}`.trim()},
  iconName && icon(iconName, solid), text);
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
const dot = id => h("span", {class: "dot", style: `background:${colourOf(id)}`});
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
    h("h2", {}, title), rows,
    h("div", {class: "actions"}, button("Cancel", {onclick: () => dialog.close()}),
      h("button", {type: "submit", class: "btn primary"}, "Save"))));
  dialog.addEventListener("close", () => dialog.remove());
  document.body.append(dialog);
  dialog.showModal();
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

/* The dial and the digits are built once and moved into the page, so the hands never jump. */
const CX = 150, CY = 190;
function buildDial() {
  const turn = angle => `rotate(${angle} ${CX} ${CY})`;
  const ticks = Array.from({length: 60}, (_, i) => s("line", {class: i % 5 ? "tick" : "tick major",
    x1: CX, x2: CX, y1: CY - 124, y2: CY - (i % 5 ? 119 : 113), transform: turn(i * 6)}));
  const counter = x => s("line", {class: "hand counter", x1: x, y1: CY, x2: x, y2: CY - 24, style: `transform-origin:${x}px ${CY}px`});
  const small = x => s("circle", {class: "sub", cx: x, cy: CY, r: 32});
  const pin = (x, r) => s("circle", {class: "pin", cx: x, cy: CY, r});
  const minutes = counter(CX - 50), hours = counter(CX + 50);
  const sweep = s("g", {class: "hand sweep", style: `transform-origin:${CX}px ${CY}px`},
    s("line", {x1: CX, y1: CY + 24, x2: CX, y2: CY - 120}));
  const pusher = angle => s("g", {transform: turn(angle)}, s("rect", {class: "knob", x: CX - 7, y: 42, width: 14, height: 11, rx: 2.5}));
  const crown = s("g", {class: "crown", onclick: () => { if (S) toggle(); }}, s("title", {}, "Start or pause"),
    s("rect", {class: "knob", x: CX - 5, y: 40, width: 10, height: 14}),
    s("rect", {class: "knob", x: CX - 13, y: 30, width: 26, height: 12, rx: 3}));
  const node = s("svg", {viewBox: "0 24 300 312", class: "dial", "aria-hidden": "true"},
    pusher(-36), pusher(36), crown,
    s("circle", {class: "case", cx: CX, cy: CY, r: 138}), s("circle", {class: "face", cx: CX, cy: CY, r: 131}),
    ticks, small(CX - 50), small(CX + 50), minutes, hours, pin(CX - 50, 5), pin(CX + 50, 5),
    sweep, pin(CX, 8));
  return {node, sweep, minutes, hours};
}
const dial = buildDial();
const digits = h("span", {id: "clock"});
const readout = h("div", {class: "readout", role: "timer"}, digits);
const calm = matchMedia("(prefers-reduced-motion: reduce)");
const clockText = sec => { const w = Math.floor(sec); return `${pad(Math.floor(w / 3600))}:${pad(Math.floor(w / 60) % 60)}:${pad(w % 60)}`; };
function paint() {
  const sec = elapsed(), whole = Math.floor(sec);
  digits.textContent = clockText(whole);
  dial.sweep.style.transform = `rotate(${((calm.matches ? whole : sec) % 60) * 6}deg)`;
  dial.minutes.style.transform = `rotate(${(sec / 60 % 60) * 6}deg)`;
  dial.hours.style.transform = `rotate(${(sec / 3600 % 12) * 30}deg)`;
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
  h("div", {}, h("div", {class: "eyebrow"}, eyebrow), h("h1", {}, title)), actions.length > 0 && h("div", {class: "row"}, actions));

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

  const card = h("section", {class: "card chrono-card"},
    h("div", {class: "card-head"},
      h("div", {}, h("div", {class: "eyebrow"}, {ready: "Ready", running: "Running", paused: "Paused"}[state]),
        h("h2", {}, !t ? "Begin a session" : t.subjectId ? nameOf(t.subjectId) : "Study session")),
      h("span", {class: `lamp ${state}`})),
    h("div", {class: "clockwrap"}, h("div", {class: "clockface"}, dial.node, readout)),
    h("div", {class: "pick"}, chooser,
      button("", {class: "square", "aria-label": "New subject", title: "New subject", onclick: () => editSubject()}, "plus")),
    h("div", {class: "controls"}, !t ? button("Start session", {class: "primary big", onclick: () => start(chooser.value)}, "play", true) : [
      t.startedAt ? button("Pause", {class: "big", onclick: toggle}, "pause", true)
        : button("Resume", {class: "big", onclick: toggle}, "play", true),
      button("Stop and save", {class: "primary big", onclick: stop}, "stop", true),
      button("Discard", {class: "big danger", onclick: discard}, "cross")]),
    !t && ui.saved ? h("p", {class: "hint", role: "status"}, ui.saved)
      : h("p", {class: "hint soft keys"}, "Space starts and pauses."));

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

  return [header(fmt(today(), {weekday: "long", day: "numeric", month: "long"}), "Chronometer"),
    h("div", {class: "bench"}, card, h("div", {class: "stack"},
      h("section", {class: "card"}, h("div", {class: "eyebrow"}, "Today"),
        h("div", {class: "figure", id: "today-total"}, dur(total(todays))),
        h("p", {class: "soft"}, `${plural(todays.length, "session")} logged today`),
        split.length > 0 && h("div", {class: "split"}, split.map(x =>
          h("div", {class: "line"}, h("span", {}, dot(x.id), nameOf(x.id)), h("span", {}, dur(x.sec)))))),
      h("section", {class: "card"}, h("div", {class: "eyebrow"}, "This week"),
        h("div", {class: "figure"}, dur(week.reduce((sum, x) => sum + x.sec, 0))),
        h("p", {class: "soft"}, `Last week: ${dur(lastWeek)}. Streak: ${plural(run, "day")}.`),
        chart(week, {small: true}))))];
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
  if (!S.sessions.length) return [header("Your study time", "Statistics"), h("div", {class: "empty"},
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
  if (!all.length) return [top, h("div", {class: "empty"}, "No time recorded for this subject yet.")];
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
    !found.length && h("div", {class: "empty"}, S.sessions.length ? "No sessions for this subject yet." : "No sessions yet. Start the chronometer to record your first one."),
    days.slice(0, ui.days).map(day => {
      const rows = found.filter(x => dayOf(x) === day);
      return h("section", {class: "day"},
        h("div", {class: "day-head"}, h("h2", {}, dayName(day)), h("span", {class: "soft"}, dur(total(rows)))),
        h("div", {class: "card log"}, rows.map(x => h("div", {class: "entry"},
          h("span", {class: "who"}, dot(x.subjectId), nameOf(x.subjectId)),
          h("span", {class: "soft", title: "Started at"}, timeOf(x.start)),
          h("span", {class: "len"}, dur(x.seconds)),
          h("span", {class: "row"}, button("Edit", {class: "mini", onclick: () => editSession(x)}),
            button("Delete", {class: "mini danger", onclick: () => {
              if (confirm(`Delete this ${dur(x.seconds)} session?`)) { S.sessions = S.sessions.filter(y => y !== x); commit(); }
            }}))))));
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
  return h("span", {class: `pace ${level}`}, text);
}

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
  if (!S.subjects.length) return [top, h("div", {class: "empty"}, h("h2", {}, "No subjects yet"),
    h("p", {}, "Add a subject with its planned hours, exam date and difficulty to get a suggestion."),
    button("New subject", {class: "primary", onclick: () => editSubject()}, "plus"))];
  const all = S.subjects.map(outlook);
  const open = o => o.todayLeft >= 60;
  const active = all.filter(o => o.status === "active").sort((a, b) => open(b) - open(a) || b.score - a.score);
  const first = active[0];
  const sum = key => active.reduce((n, o) => n + o[key], 0);
  const edit = x => button("Edit", {class: "mini", "aria-label": `Edit ${x.name}`, onclick: () => editSubject(x)});
  const begin = (o, attrs) => button("Start", {...attrs, "aria-label": `Start timing ${o.x.name}`,
    disabled: !!S.timer, onclick: () => start(o.x.id)}, "play", true);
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
  })) : h("div", {class: "empty"}, h("h2", {}, "No subjects yet"),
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
function render() {
  drawnOn = today();
  applyTheme();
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
document.getElementById("foot").append(
  h("div", {class: "seg", role: "group", "aria-label": "Colour theme"}, [["light", "sun", "Light"], ["dark", "moon", "Dark"]]
    .map(([mode, picture, text]) => h("button", {type: "button", "data-mode": mode, "aria-pressed": "false", onclick: () => {
      if (!S) return;
      S.theme = mode;
      applyTheme();
      save();
    }}, icon(picture), text))),
  h("button", {type: "button", onclick: () => S && exportData()}, icon("download"), "Export"),
  h("button", {type: "button", onclick: () => S && importData()}, icon("upload"), "Import"),
  h("p", {}, "Saved on this computer, next to the script."));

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
