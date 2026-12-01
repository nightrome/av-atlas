#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
The CARLA Autonomous Driving Leaderboard, read from the four static JSON files its page loads.

  https://leaderboard.carla.org/leaderboard/             the page (four tables)
  https://leaderboard.carla.org/debug/lb1_sensors.json   Leaderboard 1.0, SENSORS track  -> board carla-leaderboard
  https://leaderboard.carla.org/debug/lb1_map.json       Leaderboard 1.0, MAP track      -> board carla-leaderboard-map
  https://leaderboard.carla.org/debug/lb2_sensors.json   Leaderboard 2.0, SENSORS track  -> board carla-leaderboard-2
  https://leaderboard.carla.org/debug/lb2_map.json       Leaderboard 2.0, MAP track      -> board carla-leaderboard-2-map

The leaderboard is closed, so the files do not change. Each is requested once, with the User-Agent
"av-atlas-leaderboards", and the response is kept in leaderboards/data/raw/_cache/carla/; a rerun reads the cache and makes
no request unless refresh is asked for. One file per board is written to
leaderboards/data/raw/<board id>.carla_leaderboard.json: a list of entries

  {"name", "date", "split", "values", "paper_url", "code_url", "team", "source_url", "notes"}

Each file row is {"team_name", "method_name", "metrics": [...]}. The page prints the metrics in a fixed column order
(driving score, route completion, infraction penalty, then infractions per km); COLUMNS_1 and COLUMNS_2 repeat that order.
The files carry no date and no link to a paper or code, so those fields are null.

Usage:
  python leaderboards/scripts/official/carla.py              # from the cache, one request per missing file
  python leaderboards/scripts/official/carla.py --refresh    # request the four files again
"""
import argparse
import html
import json
import math
import re
import sys
import time
import urllib.error
import urllib.request
from decimal import Decimal
from pathlib import Path

LB = Path(__file__).resolve().parent.parent.parent
CONFIG = LB / "benchmarks.json"
RAW = LB / "data" / "raw"
CACHE = RAW / "_cache" / "carla"

SOURCE_ID = "carla_leaderboard"
PAGE_URL = "https://leaderboard.carla.org/leaderboard/"
FILE_URL = "https://leaderboard.carla.org/debug/%s.json"
USER_AGENT = "av-atlas-leaderboards"
PAUSE = 2.0                      # seconds between two requests

# The scale a column is printed on. A board's metric unit decides the scale of the value that is written.
PERCENT = "percent"              # 0 to 100 (driving score, route completion)
INTERVAL = "interval"            # 0 to 1 (infraction penalty)
RATE = "rate"                    # infractions per km, no upper limit

COLUMNS_1 = [
    ("ds", PERCENT), ("rc", PERCENT), ("ip", INTERVAL),
    ("coll_ped", RATE), ("coll_veh", RATE), ("coll_layout", RATE), ("red_light", RATE), ("stop_sign", RATE),
    ("off_road", RATE), ("route_dev", RATE), ("route_timeout", RATE), ("agent_blocked", RATE),
]
# Leaderboard 2.0 adds three infractions after "Agent blocked"
COLUMNS_2 = COLUMNS_1 + [("yield_emergency", RATE), ("scenario_timeout", RATE), ("min_speed", RATE)]

# board id -> (file name without .json, columns)
BOARDS = {
    "carla-leaderboard": ("lb1_sensors", COLUMNS_1),
    "carla-leaderboard-map": ("lb1_map", COLUMNS_1),
    "carla-leaderboard-2": ("lb2_sensors", COLUMNS_2),
    "carla-leaderboard-2-map": ("lb2_map", COLUMNS_2),
}

DEFAULT_UNIT = "score"           # for a board that benchmarks.json does not have yet: numbers as the page prints them
STAR = re.compile(r"\s*\*+\s*$")
TAG = re.compile(r"<[^>]*>")


# --- reading ---------------------------------------------------------------------------------

def read_url(url):
    """One request, no retries: if the server answers with anything but the file, stop and say so."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return resp.read()
    except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
        raise RuntimeError("%s: %s" % (url, exc)) from exc


def check_shape(data, where):
    if not isinstance(data, dict) or not isinstance(data.get("entries"), list):
        raise ValueError("%s is not a CARLA leaderboard file (no list under 'entries')" % where)
    return data


def source_data(stem, refresh=False, pause_first=False):
    """The parsed file `stem`, from the cache or, when it is missing (or refresh is set), from one request.
    Returns (data, downloaded). Only a response that has the expected shape reaches the cache."""
    path = CACHE / (stem + ".json")
    if path.exists() and not refresh:
        return check_shape(json.loads(path.read_text(encoding="utf-8")), "cached %s (run with --refresh)" % path.name), False
    url = FILE_URL % stem
    if pause_first:
        time.sleep(PAUSE)
    body = read_url(url)
    try:
        data = check_shape(json.loads(body.decode("utf-8")), url)
    except ValueError as exc:                  # also covers a page that is not JSON at all (a bot check, an error page)
        raise ValueError("%s did not return the expected JSON: %s" % (url, exc)) from exc
    CACHE.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body)
    return data, True


def load_config():
    try:
        return json.loads(CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def board_units(board_id, config):
    """{metric id: unit} of a board in benchmarks.json, or None when the board is not (yet) there."""
    for bench in (config or {}).get("benchmarks", []):
        if bench.get("id") == board_id:
            return {m["id"]: m.get("unit") or DEFAULT_UNIT for m in bench.get("metrics", []) if m.get("id")}
    return None


# --- turning a file row into an entry --------------------------------------------------------

def plain_text(text):
    """A name as the page shows it: markup removed, entities decoded, white space collapsed."""
    if text is None:
        return ""
    return re.sub(r"\s+", " ", html.unescape(TAG.sub("", str(text)))).strip()


def to_number(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def on_unit_scale(value, native, unit):
    """The value on the scale of the board's metric. A percent metric stays as printed, a fraction metric is the percent
    divided by 100 and a percent metric fed from a 0-to-1 column is multiplied by 100; the decimal point is shifted
    exactly (no rounding). Rates and everything else stay as printed."""
    v = to_number(value)
    if v is None:
        return None
    if native == PERCENT and unit == "fraction":
        return float(Decimal(repr(v)) / 100)
    if native == INTERVAL and unit == "percent":
        return float(Decimal(repr(v)) * 100)
    return v


def parse_board(data, columns, units=None):
    """The entries of one file. `units` is {metric id: unit} of the board (only these metrics are written, on the
    scale of their unit); None writes every column with the numbers as printed. Returns (entries, skipped), where
    skipped lists the rows left out as {"team", "method", "reason"}.

    A row is left out when it has no driving score, or when every number in it is 0: the page shows a missing value as 0
    (its checkValue turns NaN into 0), so such a row cannot be told from one without a result. A row whose list has
    another length than the page has columns raises ValueError, since the columns would be misread."""
    entries, skipped = [], []
    for row in data.get("entries") or []:
        team_raw, method_raw = plain_text(row.get("team_name")), plain_text(row.get("method_name"))
        marked = bool(STAR.search(team_raw) or STAR.search(method_raw))
        team, method = STAR.sub("", team_raw), STAR.sub("", method_raw)
        who = {"team": team_raw, "method": method_raw}
        metrics = row.get("metrics")
        if not isinstance(metrics, list) or not metrics:
            skipped.append(dict(who, reason="no metrics"))
            continue
        if len(metrics) != len(columns):
            raise ValueError("a row of %r has %d metrics, the page has %d columns" % (team_raw or method_raw, len(metrics), len(columns)))
        numbers = [to_number(v) for v in metrics]
        if numbers[0] is None:
            skipped.append(dict(who, reason="no driving score"))
            continue
        if all(n == 0 for n in numbers if n is not None):
            skipped.append(dict(who, reason="every number is 0 (the page prints a missing value as 0)"))
            continue
        values = {}
        for (metric_id, native), raw in zip(columns, metrics):
            if units is not None and metric_id not in units:
                continue
            v = on_unit_scale(raw, native, (units or {}).get(metric_id, DEFAULT_UNIT))
            if v is not None:
                values[metric_id] = v
        if not values:
            skipped.append(dict(who, reason="none of the board's metrics has a value"))
            continue
        name = method or team or "Anonymous"          # the page shows "Anonymous" for an empty team
        entries.append({
            "name": name,
            "date": None,
            "split": "test",
            "values": values,
            "paper_url": None,
            "code_url": None,
            "team": team if team and team != name else None,
            "source_url": PAGE_URL,
            "notes": "Marked * on the page." if marked else "",
        })
    return entries, skipped


# --- the entry point ---------------------------------------------------------------------------

def fetch(refresh=False):
    """Write leaderboards/data/raw/<board id>.carla_leaderboard.json for the four boards. Returns {board id: rows written}."""
    config = load_config()
    RAW.mkdir(parents=True, exist_ok=True)
    counts = {}
    requested = False
    for board_id, (stem, columns) in BOARDS.items():
        data, downloaded = source_data(stem, refresh=refresh, pause_first=requested)
        requested = requested or downloaded
        entries, skipped = parse_board(data, columns, board_units(board_id, config))
        out = RAW / ("%s.%s.json" % (board_id, SOURCE_ID))
        out.write_text(json.dumps(entries, ensure_ascii=False), encoding="utf-8")
        counts[board_id] = len(entries)
        print("  %s: %d entries%s" % (board_id, len(entries), " (from the page)" if downloaded else " (from the cache)"), flush=True)
        for s in skipped:
            print("    skipped %r %r: %s" % (s["team"], s["method"], s["reason"]), flush=True)
    return counts


def main(argv=None):
    parser = argparse.ArgumentParser(description="Read the CARLA leaderboard's four JSON files into leaderboards/data/raw/.")
    parser.add_argument("--refresh", action="store_true", help="request the four files again instead of using the cache")
    args = parser.parse_args(argv)
    fetch(refresh=args.refresh)


if __name__ == "__main__":
    sys.exit(main())
