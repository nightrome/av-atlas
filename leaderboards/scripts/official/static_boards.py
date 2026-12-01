#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Official leaderboards that are a static page or a static file: no login, no script is run, one request per page.

  once_benchmark  https://once-for-auto-driving.github.io/benchmark.html   HTML tables (3D detection, self- and semi-supervised)
  smiyc           https://segmentmeifyoucan.com/leaderboard                the page draws its tables from /assets/leaderboard.json
  idd             https://idd.insaan.iiit.ac.in/evaluation/leader-board/   two HTML tables (semantic and instance segmentation)
  vod             https://viewofdelft-dataset.tudelft.nl/challenge/leaderboard/detection/   one HTML table

fetch() writes one file per board to leaderboards/data/raw/<board_id>.<source_id>.json: a JSON list of entries

  {"name", "date", "split", "values": {metric_id: number}, "paper_url", "code_url", "team", "source_url", "notes"}

(the SegmentMeIfYouCan entries also carry "external_data": true/false/null, the page's OoD-data flag).
Numbers are the ones the page prints; the only change is the scale: a fraction metric that the page prints as a percent is
divided by 100 on the decimal digits (29.84 becomes 0.2984), never by a float division that could add digits.

Every page is cached in leaderboards/data/raw/_cache/static_boards/ (the raw response, as it came), so a rerun makes no request
unless --refresh is given. A request is made only when robots.txt of the host allows the page, with the pause the file asks for
(Crawl-delay) or at least PAUSE seconds between two requests.

  python leaderboards/scripts/official/static_boards.py [--refresh]
"""
import argparse
import html as htmllib
import json
import re
import sys
import time
import urllib.error
import urllib.request
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import urlparse

HERE = Path(__file__).resolve().parent
LB = HERE.parent.parent
RAW = LB / "data" / "raw"
CACHE = RAW / "_cache" / "static_boards"
AGENT = "av-atlas-leaderboards"
HEADERS = {"User-Agent": AGENT}
PAUSE = 2.0

# source id -> what is requested (url), what is cached (file), which page the entries point to (page)
SOURCES = {
    "once_benchmark": {
        "url": "https://once-for-auto-driving.github.io/benchmark.html",
        "page": "https://once-for-auto-driving.github.io/benchmark.html",
        "cache": "once_benchmark.html",
    },
    "smiyc": {
        "url": "https://segmentmeifyoucan.com/assets/leaderboard.json",
        "page": "https://segmentmeifyoucan.com/leaderboard",
        "cache": "smiyc_leaderboard.json",
    },
    "idd": {
        "url": "https://idd.insaan.iiit.ac.in/evaluation/leader-board/",
        "page": "https://idd.insaan.iiit.ac.in/evaluation/leader-board/",
        "cache": "idd_leaderboard.html",
    },
    "vod": {
        "url": "https://viewofdelft-dataset.tudelft.nl/challenge/leaderboard/detection/",
        "page": "https://viewofdelft-dataset.tudelft.nl/challenge/leaderboard/detection/",
        "cache": "vod_detection.html",
    },
}

ONCE_BOARD = "once-detection"
# SegmentMeIfYouCan: page section -> board id, and the split the page scores on
SMIYC_TRACKS = {
    "anomaly_track": "roadanomaly21-anomaly-segmentation",
    "obstacle_track": "roadobstacle21-obstacle-segmentation",
    "laf_no_known": "lostandfound-obstacle-segmentation",
}
# the end of each metric's field name in leaderboard.json (the start names the track: "AnomalyTrack-test-PixBinaryClass-area_PRC")
SMIYC_FIELDS = {
    "aupr": "-PixBinaryClass-area_PRC",
    "fpr95": "-PixBinaryClass-tpr95_fpr",
    "siou_gt": "-sIoU_gt",
    "ppv": "-prec_pred",
    "f1_mean": "-f1_mean",
}
IDD_BOARDS = {"pixel": "idd-semantic-segmentation", "instance": "idd-instance-segmentation"}
IDD_COLUMNS = {
    "mIoU for L3 IDs at 1080p": "miou_l3",
    "mIoU for L2 IDs at 1080p": "miou_l2",
    "mIoU for L1 IDs at 1080p": "miou_l1",
    "AP": "ap",
    "AP 50%": "ap50",
}
VOD_BOARD = "vod-3d-detection"
# The board's metrics are the mean over the three classes (eaa_map, roi_map). The page prints one column per class and no
# mean, so no column maps to a metric and no row is written (the mean is not computed here: a number must be one the page prints).
VOD_METRIC_COLUMNS = {}


# --- text and numbers ---------------------------------------------------------------------------

def text_of(fragment):
    return htmllib.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", fragment or ""))).strip()


NUMBER = re.compile(r"^[+-]?(?:\d+\.?\d*|\.\d+)$")


def is_number(s):
    return bool(NUMBER.match((s or "").strip()))


def percent_to_fraction(s):
    """'29.84' -> 0.2984. The decimal point is moved on the printed digits, so no digit is added or lost."""
    try:
        return float(Decimal(s.strip()) / 100)
    except (InvalidOperation, AttributeError):
        return None


def as_float(s):
    """The number a cell prints ('0.6656' -> 0.6656); None for a dash or text."""
    return float(s.strip()) if is_number(s) else None


def day(s):
    m = re.match(r"\s*(\d{4}-\d{2}-\d{2})", s or "")
    return m.group(1) if m else None


def link_or_none(s):
    s = (s or "").strip()
    return s if s.startswith("http") else None


def entry(name, split, values, source_url, date=None, paper_url=None, code_url=None, team=None, notes=""):
    return {"name": name, "date": date, "split": split, "values": values, "paper_url": paper_url, "code_url": code_url,
            "team": team, "source_url": source_url, "notes": notes}


# --- ONCE: HTML tables --------------------------------------------------------------------------

def parse_once(page):
    """Rows of the result tables that have an mAP column: [{"table", "split", "group", "method", "map"}].
    table is "detection", "self-supervised" or "semi-supervised" (said by the sentence above the table); group is the
    "Small"/"Medium"/"Large" line a row sits under, or None. The domain adaptation table has no mAP column and is left out."""
    rows, pos = [], 0
    for m in re.finditer(r"<table.*?</table>", page, re.S):
        ps = re.findall(r"<p[^>]*>(.*?)</p>", page[pos:m.start()], re.S)
        pos = m.end()
        caption = text_of(ps[-1]).lower() if ps else ""
        if "self-supervised" in caption:
            kind = "self-supervised"
        elif "semi-supervised" in caption:
            kind = "semi-supervised"
        elif "detection models" in caption:
            kind = "detection"
        else:
            continue
        split = "val" if "validation" in caption else "test" if "testing" in caption else "unknown"
        trs = [[text_of(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)] for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", m.group(0), re.S)]
        if not trs or not trs[0] or trs[0][-1].lower() != "map":
            continue
        group = None
        for cells in trs:
            if len(cells) == 1 and cells[0]:                     # "Small", "Medium", "Large": one cell over the whole row
                group = cells[0]
            elif len(cells) > 2 and cells[0] and all(is_number(c) for c in cells[1:]):
                rows.append({"table": kind, "split": split, "group": group if kind != "detection" else None,
                              "method": cells[0], "map": cells[-1]})
    return rows


def entries_once(rows, source_url):
    out = []
    for r in rows:
        v = percent_to_fraction(r["map"])
        if v is None:
            continue
        name, notes = r["method"], "3D detection results table."
        if r["table"] != "detection":
            if r["method"].lower().startswith("baseline"):
                tag = "%s table" % r["table"]
                name = (r["method"][:-1] + ", " + tag + ")") if r["method"].endswith(")") else "%s (%s)" % (r["method"], tag)
                notes = "Baseline row of the page's %s learning table." % r["table"]
            else:
                name = "%s (%s, %s)" % (r["method"], r["table"], r["group"] or "unspecified size")
                notes = "%s learning table, %s group." % (r["table"].capitalize(), r["group"] or "no")
        out.append(entry(name, r["split"], {"map": v}, source_url, notes=notes))
    return out


# --- SegmentMeIfYouCan: leaderboard.json --------------------------------------------------------

def smiyc_value(row, suffix):
    for key, val in row.items():
        if key.endswith(suffix) and isinstance(val, (int, float)) and not isinstance(val, bool):
            return val
    return None


def entries_smiyc(rows, source_url):
    """Entries of one track. The page prints the fractions as percents with two decimals; the file holds them as fractions
    (full precision) and that is what is kept. A method that appears twice in a track (with and without OoD data) gets the flag
    in its name."""
    names = [(r.get("method") or "").strip() for r in rows]
    out = []
    for r, name in zip(rows, names):
        if not name:
            continue
        values = {mid: smiyc_value(r, suffix) for mid, suffix in SMIYC_FIELDS.items()}
        values = {k: v for k, v in values.items() if v is not None}
        if "aupr" not in values:
            continue
        ood = r.get("requires_ood")
        ood = ood if isinstance(ood, bool) else None
        if names.count(name) > 1 and ood is not None:
            name = "%s (%s)" % (name, "with OoD data" if ood else "no OoD data")
        notes = {True: "Uses OoD data (datasets other than Cityscapes) in training or fine-tuning.",
                 False: "Uses no OoD data.", None: ""}[ood]
        e = entry(name, "test", values, source_url, paper_url=link_or_none(r.get("paper")), code_url=link_or_none(r.get("code")), notes=notes)
        e["external_data"] = ood
        out.append(e)
    return out


# --- IDD: two HTML tables -----------------------------------------------------------------------

def idd_references(page):
    """({n: url} of the code links the baseline footnote gives, {n: {"pdf": url, "code": url}} of the reference list)."""
    foot = {}
    for m in re.finditer(r"([A-Za-z0-9-]+)\s*\[(\d+)\]\s*here:\s*<a\s+href=\"([^\"]+)\"", page):
        foot[m.group(2)] = m.group(3)
    refs = {}
    ol = re.search(r"<h2[^>]*>\s*References\s*</h2>.*?<ol>(.*?)</ol>", page, re.S)
    for i, li in enumerate(re.findall(r"<li>(.*?)</li>", ol.group(1), re.S) if ol else [], start=1):
        refs[str(i)] = {text_of(label).strip("[]").lower(): url for url, label in re.findall(r"<a[^>]*href=\"([^\"]+)\"[^>]*>(.*?)</a>", li, re.S)}
    return foot, refs


def parse_idd(page):
    """{"pixel": [row], "instance": [row]}, a row being {"team", "method", "values": {metric_id: number}, "ref"}.
    Dashes ("-") are missing values. "ref" is the [n] of a baseline's method name."""
    out = {}
    for table_id in IDD_BOARDS:
        m = re.search(r"<table id=\"%s\">(.*?)</table>" % table_id, page, re.S)
        if not m:
            continue
        head = [text_of(h) for h in re.findall(r"<th[^>]*>(.*?)</th>", m.group(1), re.S)]
        rows = []
        for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", re.sub(r"<thead>.*?</thead>", "", m.group(1), flags=re.S), re.S):
            cells = [text_of(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
            if len(cells) != len(head):
                continue
            values = {}
            for col, c in zip(head[2:], cells[2:]):
                mid, v = IDD_COLUMNS.get(col), as_float(c)
                if mid and v is not None:
                    values[mid] = v
            ref = re.search(r"\[(\d+)\]\s*$", cells[1])
            rows.append({"team": cells[0], "method": cells[1], "values": values, "ref": ref.group(1) if ref else None})
        out[table_id] = rows
    return out


def entries_idd(rows, primary, source_url, foot=None, refs=None):
    out = []
    for r in rows:
        if primary not in r["values"] or not r["method"]:
            continue
        baseline = r["team"].lower().startswith("baseline")
        method = re.sub(r"\s*\[\d+\]\s*$", "", r["method"])          # "[3]" points to the page's reference list, it is no part of the name
        name, team, notes, paper, code = method, r["team"] or None, "", None, None
        if baseline:
            name, team = "%s (%s)" % (method, r["team"]), None
            notes = "Listed as a baseline; the page says it was run with the code released by the authors."
            refd = (refs or {}).get(r["ref"], {})
            paper, code = link_or_none(refd.get("pdf")), link_or_none((foot or {}).get(r["ref"]) or refd.get("code"))
        out.append(entry(name, "test", dict(r["values"]), source_url, paper_url=paper, code_url=code, team=team, notes=notes))
    return out


# --- View-of-Delft: one HTML table --------------------------------------------------------------

def parse_vod(page):
    """Rows of the leaderboard table as {column header: text}."""
    m = re.search(r"<table id=\"leaderboard-table\".*?</table>", page, re.S)
    if not m:
        return []
    head = [text_of(h) for h in re.findall(r"<th[^>]*>(.*?)</th>", m.group(0), re.S)]
    rows = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", re.sub(r"<thead>.*?</thead>", "", m.group(0), flags=re.S), re.S):
        cells = [text_of(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
        if len(cells) == len(head):
            rows.append(dict(zip(head, cells)))
    return rows


def entries_vod(rows, source_url, metric_columns=None):
    metric_columns = VOD_METRIC_COLUMNS if metric_columns is None else metric_columns
    out = []
    for r in rows:
        values = {mid: as_float(r.get(col)) for col, mid in metric_columns.items()}
        values = {k: v for k, v in values.items() if v is not None}
        if not values:
            continue
        name = ", ".join(x for x in (r.get("Sensors used"), r.get("Radar version")) if x)
        out.append(entry(name, "test", values, source_url, date=day(r.get("Uploaded At")), team=r.get("Research group") or None))
    return out


# --- robots.txt, requests, cache ----------------------------------------------------------------

def crawl_delay(robots_text, agent=AGENT):
    """Seconds asked for by a Crawl-delay line in the group that names `agent`, else in the * group; 0 when there is none."""
    groups, agents, rules = [], [], []
    for raw in (robots_text or "").splitlines():
        line = raw.split("#", 1)[0].strip()
        if ":" not in line:
            continue
        key, value = [x.strip() for x in line.split(":", 1)]
        key = key.lower()
        if key == "user-agent":
            if rules:
                groups.append((agents, rules))
                agents, rules = [], []
            agents.append(value.lower())
        else:
            rules.append((key, value))
    if agents:
        groups.append((agents, rules))
    named = [r for a, r in groups if any(x != "*" and x in agent.lower() for x in a)]
    star = [r for a, r in groups if "*" in a]
    for key, value in (named or star or [[]])[0]:
        if key == "crawl-delay":
            try:
                return float(value)
            except ValueError:
                return 0.0
    return 0.0


def http_get(url, tries=3):
    """(status, bytes). A status of 0 means the request failed."""
    delay = 5.0
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=60) as resp:
                return resp.status, resp.read()
        except urllib.error.HTTPError as exc:
            if exc.code in (429, 500, 502, 503, 504) and attempt < tries - 1:
                time.sleep(delay)
                delay *= 2
                continue
            return exc.code, b""
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if attempt == tries - 1:
                return 0, b""
            time.sleep(delay)
            delay *= 2
    return 0, b""


def read_source(key, refresh, cache_dir, getter, pause, state):
    """The cached response of a source, requested only when it is not cached (or refresh). Returns the text, or None when the
    request was refused by robots.txt or failed (state["problems"] says why)."""
    spec = SOURCES[key]
    path = Path(cache_dir) / spec["cache"]
    if path.exists() and not refresh:
        return path.read_text(encoding="utf-8")
    from check_robots import verdict                       # scripts/check_robots.py: one robots.txt request per host
    host = urlparse(spec["url"])
    robots_url = "%s://%s/robots.txt" % (host.scheme, host.netloc)
    if robots_url not in state["robots"]:
        status, body = getter(robots_url)
        state["robots"][robots_url] = (status, body.decode("utf-8", "replace"))
        state["last"] = time.time()
    status, robots_text = state["robots"][robots_url]
    result = verdict(spec["url"], fetch=lambda _host: (status, robots_text))
    if result["result"] in ("disallowed", "unreadable"):
        state["problems"].append("%s: not requested (%s %s)" % (key, result["result"], result["rule"]))
        return None
    wait = max(pause, crawl_delay(robots_text)) - (time.time() - state["last"])
    if wait > 0:
        time.sleep(wait)
    status, body = getter(spec["url"])
    state["last"] = time.time()
    if status != 200 or not body:
        state["problems"].append("%s: HTTP %s" % (key, status))
        return None
    Path(cache_dir).mkdir(parents=True, exist_ok=True)
    path.write_bytes(body)
    return body.decode("utf-8", "replace")


def write_board(raw_dir, board_id, source_id, entries):
    path = Path(raw_dir) / ("%s.%s.json" % (board_id, source_id))
    Path(raw_dir).mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(entries, ensure_ascii=False, indent=1), encoding="utf-8")
    return path.name


def fetch(refresh=False, raw_dir=RAW, cache_dir=CACHE, getter=http_get, pause=PAUSE):
    """Read the four pages (from the cache unless refresh), write one file per board. Returns {"rows": {file name: number of
    entries}, "problems": [text]}."""
    sys.path.insert(0, str(HERE.parent))
    state = {"robots": {}, "last": 0.0, "problems": []}
    rows = {}

    def get(key):
        return read_source(key, refresh, cache_dir, getter, pause, state)

    page = get("once_benchmark")
    if page is not None:
        found = entries_once(parse_once(page), SOURCES["once_benchmark"]["page"])
        rows[write_board(raw_dir, ONCE_BOARD, "once_benchmark", found)] = len(found)

    body = get("smiyc")
    if body is not None:
        data = json.loads(body)
        for section, board_id in SMIYC_TRACKS.items():
            found = entries_smiyc(data.get(section) or [], SOURCES["smiyc"]["page"])
            rows[write_board(raw_dir, board_id, "smiyc", found)] = len(found)

    page = get("idd")
    if page is not None:
        tables, (foot, refs) = parse_idd(page), idd_references(page)
        for table_id, board_id in IDD_BOARDS.items():
            primary = "miou_l3" if table_id == "pixel" else "ap"
            found = entries_idd(tables.get(table_id, []), primary, SOURCES["idd"]["page"], foot, refs)
            rows[write_board(raw_dir, board_id, "idd", found)] = len(found)

    page = get("vod")
    if page is not None:
        found = entries_vod(parse_vod(page), SOURCES["vod"]["page"])
        rows[write_board(raw_dir, VOD_BOARD, "vod", found)] = len(found)
    return {"rows": rows, "problems": state["problems"]}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--refresh", action="store_true", help="request the pages again instead of reading the cache")
    args = ap.parse_args()
    result = fetch(refresh=args.refresh)
    for name, n in sorted(result["rows"].items()):
        print("%-70s %4d rows" % (name, n))
    for p in result["problems"]:
        print("PROBLEM:", p, file=sys.stderr)
    return 1 if result["problems"] else 0


if __name__ == "__main__":
    sys.exit(main())
