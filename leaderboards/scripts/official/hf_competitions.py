#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Reads the public leaderboards of four Hugging Face competition Spaces (the open-source "Competitions" app) and writes
one file of normalised entries per board:

  leaderboards/data/raw/<board_id>.hf_competition.json

  navsim-planning         AGC2024-P/e2e-driving-navtest   NAVSIM v1, navtest
  navsim-v2-navhard       AGC2025/e2e-driving-navhard     NAVSIM v2, navhard two-stage
  navsim-v2-challenge     AGC2025/e2e-driving-2025        NAVSIM v2 challenge 2025, private_test_hard_two_stage
  drivelm-driving-qa      AGC2024/driving-with-language-official

How the table is read
  The app's page fills the Leaderboard tab with one request, POST <space host>/leaderboard with the JSON body
  {"lb": "public"} (competitions/templates/index.html in the open-source app). The answer is {"response": "<markdown table>"}
  that the page renders with a markdown library. This script sends that single request once per board, with the
  User-Agent "av-atlas-leaderboards", no login and no token, and never asks for the private leaderboard. The raw answer is
  kept in leaderboards/data/raw/_cache/hf_competitions/<space host label>.json, so a rerun sends nothing unless
  fetch(refresh=True) / --refresh is given. A redirect (to a login page, say) or an answer that is no table stops that board.

The table
  One row per team: the team's best submission by the app's scoring column, scores rounded to four decimals by the app,
  "submission_datetime" of that submission. The team column is "id" (the team name) or "team_name". A team links its
  repository or paper through the team name: the submission instructions of the NAVSIM leaderboard ask for
  TEAM_NAME = "<a href=Link/to/repository>Method name</a>", and because the page renders the cell as markdown a cell
  can also hold [name](url) or **bold**. The cell is therefore read as markup: link text becomes the name, links are
  sorted into code (a repository on a code host), paper (arXiv, OpenReview, DOI and the like) and project page (anything
  else). Only http(s) links are kept.

Numbers stay as the table prints them. A metric whose unit differs from the column's own scale is moved by exact decimal
arithmetic (percent column into a fraction metric and the reverse), never by float division.
"""
import argparse
import html
import json
import re
import sys
import time
import urllib.error
import urllib.request
from decimal import Decimal
from pathlib import Path

LB = Path(__file__).resolve().parent.parent.parent
RAW = LB / "data" / "raw"
CACHE = RAW / "_cache" / "hf_competitions"
AGENT = "av-atlas-leaderboards"
PAUSE = 3.0
SOURCE_ID = "hf_competition"

# the stage sub-scores of the NAVSIM v2 two-stage tables: (short id, column prefix)
STAGE_PARTS = [
    ("nc", "no_at_fault_collisions"),
    ("dac", "drivable_area_compliance"),
    ("ddc", "driving_direction_compliance"),
    ("tlc", "traffic_light_compliance"),
    ("ep", "ego_progress"),
    ("ttc", "time_to_collision_within_bound"),
    ("lk", "lane_keeping"),
    ("hc", "history_comfort"),
    ("ec", "two_frame_extended_comfort"),
]


def two_stage_metrics():
    """(metric id, column, scale of the column, unit of the board's metric) for the EPDMS tables, 0-100 as printed."""
    out = [("epdms", "extended_pdm_score_combined", "percent", "score")]
    for stage, suffix in (("s1", "stage_one"), ("s2", "stage_two")):
        for short, column in STAGE_PARTS:
            out.append(("%s_%s" % (short, stage), "%s_%s" % (column, suffix), "percent", "score"))
    return out


# "metrics": (metric id, column of the table, scale the column is printed in, unit of the board's metric).
# The scale is "percent" (0-100) or "fraction" (0-1); a metric of unit "score" keeps the scale it is printed in.
BOARDS = [
    {
        "board_id": "navsim-planning",
        "space": "AGC2024-P/e2e-driving-navtest",
        "host": "agc2024-p-e2e-driving-navtest.hf.space",
        "split": "test",
        "name_column": "id",
        "primary": "pdms",
        "seeds_column": "num_seeds",
        "metrics": [
            ("pdms", "avg_seeds_score", "percent", "score"),
            ("nc", "avg_seeds_no_at_fault_collisions", "percent", "score"),
            ("dac", "avg_seeds_drivable_area_compliance", "percent", "score"),
            ("ddc", "avg_seeds_driving_direction_compliance", "percent", "score"),
            ("ep", "avg_seeds_ego_progress", "percent", "score"),
            ("ttc", "avg_seeds_time_to_collision_within_bound", "percent", "score"),
            ("comf", "avg_seeds_comfort", "percent", "score"),
        ],
    },
    {
        "board_id": "navsim-v2-navhard",
        "space": "AGC2025/e2e-driving-navhard",
        "host": "agc2025-e2e-driving-navhard.hf.space",
        "split": "test",
        "name_column": "id",
        "primary": "epdms",
        "metrics": two_stage_metrics(),
    },
    {
        "board_id": "navsim-v2-challenge",
        "space": "AGC2025/e2e-driving-2025",
        "host": "agc2025-e2e-driving-2025.hf.space",
        "split": "test",
        "name_column": "team_name",
        "primary": "epdms",
        "metrics": two_stage_metrics(),
    },
    {
        "board_id": "drivelm-driving-qa",
        "space": "AGC2024/driving-with-language-official",
        "host": "agc2024-driving-with-language-official.hf.space",
        "split": "test",
        "name_column": "id",
        "primary": "bleu4",
        "metrics": [
            ("bleu4", "language/Bleu_4", "fraction", "fraction"),
            ("bleu3", "language/Bleu_3", "fraction", "fraction"),
            ("bleu2", "language/Bleu_2", "fraction", "fraction"),
            ("bleu1", "language/Bleu_1", "fraction", "fraction"),
            ("rouge_l", "language/ROUGE_L", "fraction", "fraction"),
            ("cider", "language/CIDEr", "score", "score"),
            ("gpt_score", "chatgpt", "percent", "score"),
            ("accuracy", "accuracy", "fraction", "fraction"),
            ("match", "match", "percent", "score"),
            ("final_score", "final_score", "fraction", "fraction"),
        ],
    },
]


# --- the one request ------------------------------------------------------------------------------------------------

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None          # a redirect (to a login page, for example) is an error here, not something to follow


def post_leaderboard(host, timeout=120):
    """The request the Space's own page makes when the Leaderboard tab opens; returns the raw body."""
    request = urllib.request.Request(
        "https://%s/leaderboard" % host,
        data=json.dumps({"lb": "public"}).encode("utf-8"),
        headers={"User-Agent": AGENT, "Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    with urllib.request.build_opener(_NoRedirect).open(request, timeout=timeout) as resp:
        return resp.read()


def cache_path(board):
    return CACHE / ("%s.json" % board["host"].split(".")[0])


def response_text(body):
    """The markdown table inside a raw answer; ValueError when the answer holds none (a message such as "No teams yet")."""
    try:
        data = json.loads(body.decode("utf-8") if isinstance(body, bytes) else body)
    except ValueError:
        raise ValueError("the answer is not JSON")
    text = data.get("response") if isinstance(data, dict) else None
    if not isinstance(text, str) or not text.lstrip().startswith("|"):
        raise ValueError("no table in the answer: %s" % (str(text)[:120] if text is not None else "no 'response' key"))
    return text


def get_response(board, refresh=False):
    """(text of the table, True when a request was sent). Without refresh a cached answer is used and nothing is sent."""
    path = cache_path(board)
    if path.exists() and not refresh:
        return response_text(path.read_bytes()), False
    body = post_leaderboard(board["host"])
    text = response_text(body)                      # checked before the cache is touched
    CACHE.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(body)
    tmp.replace(path)
    return text, True


# --- reading the table ----------------------------------------------------------------------------------------------

NUMBER = re.compile(r"^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$")


def split_row(line):
    cells = line.strip()
    if cells.startswith("|"):
        cells = cells[1:]
    if cells.endswith("|"):
        cells = cells[:-1]
    return [c.strip() for c in cells.split("|")]


def parse_table(text):
    """(columns, rows, problems): rows are dicts of the cell texts. A team name that holds a "|" spills over into extra
    cells; the cells between the rank and the numbers are joined again (the name is the second column)."""
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if len(lines) < 2:
        raise ValueError("the table has no rows")
    columns = split_row(lines[0])
    rows, problems = [], []
    for line in lines[2:]:                           # lines[1] is the alignment row
        cells = split_row(line)
        if len(cells) > len(columns):
            tail = len(columns) - 2
            cells = cells[:1] + [" | ".join(cells[1:len(cells) - tail])] + cells[len(cells) - tail:]
        if len(cells) != len(columns):
            problems.append("row skipped, %d cells instead of %d: %s" % (len(cells), len(columns), line.strip()[:80]))
            continue
        rows.append(dict(zip(columns, cells)))
    return columns, rows, problems


def number_text(cell):
    """The cell when it holds a plain number, else None ("nan", "None", empty)."""
    cell = (cell or "").strip()
    return cell if NUMBER.match(cell) else None


def to_unit(text, source, unit):
    """The number in `text` on the scale of the metric's unit. A fraction metric (0-1) read from a percent column (0-100)
    moves the decimal point two places down, a percent metric read from a fraction column two places up (the same moves
    normalise_value makes in build.py, here exact); a score keeps its own scale. Decimal arithmetic, so no float noise."""
    d = Decimal(text)
    if unit == "fraction" and source == "percent":
        d = d.scaleb(-2)
    elif unit == "percent" and source == "fraction":
        d = d.scaleb(2)
    return float(d)


# --- the team cell: name and links ----------------------------------------------------------------------------------

HTML_ANCHOR = re.compile(r"<a\b([^>]*)>(.*?)</a\s*>", re.I | re.S)
HTML_OPENER = re.compile(r"<a\b([^>]*)>", re.I)
HREF = re.compile(r"""href\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>"']+))""", re.I)
MD_LINK = re.compile(r"\[([^\]]*)\]\(\s*<?([^)\s>]+)>?(?:\s+(?:\"[^\"]*\"|'[^']*'))?\s*\)")
ANY_TAG = re.compile(r"<[^>]*>")
BARE_URL = re.compile(r"https?://[^\s<>)\]\"']+", re.I)
CONTROL = re.compile(r"[\x00-\x1f\x7f]")
# the same code hosts as build.CODE_HOSTS: a repository, not a user page
CODE_HOSTS = re.compile(r"^https?://(?:www\.)?(github\.com|gitlab\.com|gitee\.com|codeberg\.org|bitbucket\.org)/[^/]+/[^/]+", re.I)
PAPER_HOSTS = re.compile(
    r"^https?://(?:www\.)?(?:arxiv\.org/(?:abs|pdf|html)/|alphaxiv\.org/abs/|openreview\.net/(?:forum|pdf)|(?:dx\.)?doi\.org/|"
    r"ieeexplore\.ieee\.org/|link\.springer\.com/|dl\.acm\.org/|aclanthology\.org/|proceedings\.mlr\.press/|"
    r"openaccess\.thecvf\.com/|(?:papers|proceedings)\.neurips\.cc/|papers\.nips\.cc/|huggingface\.co/papers/|ar5iv\.)",
    re.I)
BASELINE = re.compile(r"(?<![A-Za-z])baseline(?![A-Za-z])", re.I)       # "Baseline: LTF", "CV Baseline", "baseline_constant_velocity"


def _href(attributes):
    m = HREF.search(attributes or "")
    return next((g for g in m.groups() if g), "") if m else ""


def clean_url(url):
    """An http(s) URL, or None (relative placeholders, javascript: and other schemes are dropped). The HTML version of an
    arXiv paper is given as the abstract page, which is where build.arxiv_of looks."""
    url = html.unescape((url or "").strip()).rstrip(".,;")
    if not re.match(r"^https?://[^\s]+$", url, re.I):
        return None
    return re.sub(r"^(https?://(?:www\.)?arxiv\.org)/html/", r"\1/abs/", url, flags=re.I)


def parse_team(cell):
    """(name, [urls]) of a team cell: link text replaces the link, markup (bold, tags, entities) is dropped."""
    links = []

    def anchor(m):
        links.append(_href(m.group(1)))
        return m.group(2)

    def markdown(m):
        links.append(m.group(2))
        return m.group(1)

    text = HTML_ANCHOR.sub(anchor, cell or "")
    links.extend(_href(m.group(1)) for m in HTML_OPENER.finditer(text))      # an anchor that is never closed
    text = MD_LINK.sub(markdown, text)
    text = ANY_TAG.sub("", text)
    for url in BARE_URL.findall(text):
        links.append(url)
    text = BARE_URL.sub(" ", text)
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = re.sub(r"(?<![\w])__(.+?)__(?![\w])", r"\1", text)
    text = CONTROL.sub(" ", html.unescape(text))
    name = re.sub(r"\s+", " ", text).strip()
    urls = []
    for link in links:
        url = clean_url(link)
        if url and url not in urls:
            urls.append(url)
    return name, urls


def sort_links(urls):
    """(paper_url, code_url, project_url): the first link of each kind. A repository is code, a paper host is a paper
    (or a link that ends in .pdf), everything else is a project page."""
    paper = code = project = None
    for url in urls:
        if CODE_HOSTS.match(url):
            code = code or url
        elif PAPER_HOSTS.match(url) or url.lower().split("?")[0].endswith(".pdf"):
            paper = paper or url
        else:
            project = project or url
    return paper, code, project


# --- table -> entries -----------------------------------------------------------------------------------------------

def entries_from_response(text, board):
    """(entries, problems) for one board. Rows without the board's primary metric or without a name are left out and
    listed in problems, as is a team name that appears more than once."""
    columns, rows, problems = parse_table(text)
    page = "https://huggingface.co/spaces/%s" % board["space"]
    missing = [c for c in (board["name_column"], "submission_datetime") + tuple(m[1] for m in board["metrics"] if m[0] == board["primary"])
               if c not in columns]
    if missing:
        raise ValueError("columns not found in the table: %s" % ", ".join(missing))
    entries = []
    for row in rows:
        name, urls = parse_team(row.get(board["name_column"]))
        if not name:
            problems.append("row skipped, no team name (rank %s)" % row.get("rank"))
            continue
        values = {}
        for metric_id, column, source, unit in board["metrics"]:
            cell = number_text(row.get(column))
            if cell is not None:
                values[metric_id] = to_unit(cell, source, unit)
        if board["primary"] not in values:
            problems.append("row skipped, no %s: %s (rank %s)" % (board["primary"], name, row.get("rank")))
            continue
        paper_url, code_url, project_url = sort_links(urls)
        notes = []
        seeds = number_text(row.get(board.get("seeds_column", ""), ""))
        if seeds is not None and Decimal(seeds) > 1:
            notes.append("Mean over %d seeds." % int(Decimal(seeds)))
        if BASELINE.search(name):
            notes.append("Listed as a baseline.")
        stamp = re.match(r"(\d{4}-\d{2}-\d{2})", row.get("submission_datetime") or "")
        entries.append({
            "name": name,
            "date": stamp.group(1) if stamp else None,
            "split": board["split"],
            "values": values,
            "paper_url": paper_url,
            "code_url": code_url,
            "team": None,                       # the listed name is the team's own; build.py shows `team` as the affiliation
            "source_url": page,
            "notes": " ".join(notes),
            "project_url": project_url,
        })
    seen = {}
    for e in entries:
        seen[e["name"].lower()] = seen.get(e["name"].lower(), 0) + 1
    problems.extend("team name listed %d times: %s" % (n, next(e["name"] for e in entries if e["name"].lower() == k))
                    for k, n in seen.items() if n > 1)
    return entries, problems


# --- entry point ----------------------------------------------------------------------------------------------------

def fetch(refresh=False, boards=None, pause=PAUSE):
    """Writes data/raw/<board_id>.hf_competition.json for every board (or those named in `boards`) and returns
    {board_id: number of entries}. A board that cannot be read is reported and left out."""
    RAW.mkdir(parents=True, exist_ok=True)
    written = {}
    for board in BOARDS:
        if boards and board["board_id"] not in boards:
            continue
        print(board["board_id"], flush=True)
        try:
            text, requested = get_response(board, refresh)
            entries, problems = entries_from_response(text, board)
        except (urllib.error.URLError, ValueError, OSError) as exc:
            print("  %s: skipped (%s)" % (board["space"], exc), flush=True)
            continue
        if not entries:
            print("  %s: no usable rows, nothing written" % board["space"], flush=True)
            continue
        out = RAW / ("%s.%s.json" % (board["board_id"], SOURCE_ID))
        out.write_text(json.dumps(entries, ensure_ascii=False, indent=1), encoding="utf-8")
        written[board["board_id"]] = len(entries)
        print("  %s: %d entries (%s)" % (board["space"], len(entries), "requested" if requested else "from the cache"), flush=True)
        for p in problems:
            print("  note: %s" % p, flush=True)
        if requested and pause:
            time.sleep(pause)
    return written


def main(argv=None):
    ap = argparse.ArgumentParser(description="Read the public leaderboards of the NAVSIM and DriveLM Hugging Face Spaces.")
    ap.add_argument("--refresh", action="store_true", help="send the request again instead of using the cached answer")
    ap.add_argument("boards", nargs="*", help="board ids (default: all)")
    args = ap.parse_args(argv)
    written = fetch(refresh=args.refresh, boards=set(args.boards) or None)
    return 0 if written else 1


if __name__ == "__main__":
    sys.exit(main())
