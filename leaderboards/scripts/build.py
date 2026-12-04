#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Merges the raw leaderboard downloads (leaderboards/scripts/fetch.py) into one
file per benchmark under leaderboards/data/built/, plus an index.json the overview
page reads.

Everything task-specific lives in leaderboards/benchmarks.json: metrics,
their direction and units, and where each source keeps them. This script only
knows about sources, not about tasks.

What it does, per benchmark:
  1. Reads every source into one common entry shape (method, date, split,
     modality flags, metric values on one scale).
  2. Matches the same method across sources (same arXiv paper, else the same
     normalised method name; never across different splits).
  3. Keeps every source's value next to the shown one and flags entries where
     sources disagree, so a reader can see it instead of trusting one site.
  4. Links entries to AV Atlas papers where the arXiv id or title matches.
  5. Ranks by the primary metric within each split and keeps the top N.
"""
import argparse
import json
import re
import unicodedata
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paper_results  # noqa: E402
import paper_titles  # noqa: E402
import tag_entries  # noqa: E402

LB = Path(__file__).resolve().parent.parent
BASE = LB.parent
CONFIG = LB / "benchmarks.json"
FACETS_FILE = LB / "facets.json"
# Filters the page knows without a definition; any other id in a board's `filters` has to be a facet.
CORE_FILTERS = ("split", "code", "modality", "external_data", "map_data", "year", "paper")
RAW = LB / "data" / "raw"
OUT = LB / "data" / "built"
PAPERS = BASE / "data" / "papers_full.json"
TITLE_CACHE = LB / "data" / "paper_titles.json"        # titles of papers by arXiv id, from the arXiv API (paper_titles.py)
TOP_N = 200
# A board is revealed (listed on the overview, shown on paper pages) once results of this many different papers are on it.
# A result with no paper behind it (a row of an official leaderboard) counts once for each different method name.
# It must also list at least MIN_METHODS methods on its page before a filter is touched (the number on its card): a board
# whose papers mostly report on other things or are left out by default is thin, however many papers touch it.
# A smaller board is still built and kept, and shows up by itself when a later update adds papers or methods. Changing the
# numbers here is all it takes.
MIN_PAPERS = 5
MIN_METHODS = 5
# arXiv v1 dates, written by fetch_dates.py ({arxiv_id: "YYYY-MM-DD"}); the exact day a paper first appeared.
ARXIV_DATES_FILE = RAW / "arxiv_dates.json"
# Two sources "agree" when they differ by no more than the rounding the weaker
# one can have: percent with one decimal is 0.0005 on a fraction, so allow 0.0015.
FRACTION_TOLERANCE = 0.0015
RELATIVE_TOLERANCE = 0.01
SOURCE_ORDER = {"official": 0, "extracted": 1, "aggregator": 2}
PAPER_KINDS = ("extracted", "paper")     # the source kind of a reading of a paper's own tables

ARXIV_RE = re.compile(r"arxiv\.org/(?:abs|pdf)/(\d{4}\.\d{4,5})", re.I)
TEST_RE = re.compile(r"official[^.;]*test|hidden test|test split|test set|test server|leaderboard test|\btest\b", re.I)
VAL_RE = re.compile(r"\bval\b|validation", re.I)


# --- small helpers ------------------------------------------------------------
SMALL_WORDS = {"a", "an", "and", "as", "at", "by", "for", "in", "of", "on", "or", "the", "to", "via", "with"}


def display_task(task):
    """A task as it is shown, in Title Case ("novel view synthesis" -> "Novel View Synthesis", "closed-loop driving" ->
    "Closed-Loop Driving", "end-to-end planning" -> "End-to-End Planning"). A word that already has a capital after its
    first letter (LiDAR, BEV, HD, 3D) is kept, a lower-case word with a digit is put in capitals (3d -> 3D), and small words
    (and, of, to) stay lower case except at the start. benchmarks.json keeps the task as free text because the reader's
    prompts quote it and their cache is keyed by the prompt; the capitals are added here, the same way for every board."""
    def fix(m):
        w = m.group(0)
        if any(c.isdigit() for c in w):
            return w.upper() if w == w.lower() else w
        if any(c.isupper() for c in w[1:]):
            return w
        if w.lower() in SMALL_WORDS and m.start() > 0 and task[m.start() - 1] != "(":
            return w.lower()
        return w[0].upper() + w[1:]
    return re.sub(r"[A-Za-z0-9][A-Za-z0-9']*", fix, task)


def capfirst(text):
    """The text with a capital at its start when it starts with an ordinary lower-case word ("table S4.T1, row 9" ->
    "Table S4.T1, row 9", "mean average precision" -> "Mean average precision"). A word that has a capital inside it
    (nuScenes, mIoU, arXiv) is a spelling of its own and stays as it is."""
    if not text or not text[0].islower():
        return text
    word = re.match(r"\S+", text).group(0)
    return text if any(c.isupper() for c in word) else text[0].upper() + text[1:]


def capfirst_parts(text, sep=" · "):
    """capfirst for each part of a text made of parts joined by a middle dot (a setup and the table it comes from)."""
    return sep.join(capfirst(p) for p in text.split(sep)) if text else text


def paper_count(entries):
    """How many different papers the results on a board come from. A result with no paper behind it (a row of an
    official leaderboard) counts once for each different method name, since those are different teams."""
    papers, unnamed = set(), set()
    for e in entries:
        key = e.get("arxiv_id") or e.get("paper_url")
        if key:
            papers.add(key)
        else:
            unnamed.add((e.get("method") or "").strip().lower())
    return len(papers) + len(unnamed)


def paper_keys(entries):
    """The different papers behind a list of results, by arXiv id (without the version) or paper address. Rows of an
    official leaderboard that name no paper are not papers and add nothing."""
    keys = set()
    for e in entries:
        key = e.get("arxiv_id") or e.get("paper_url")
        if key:
            keys.add(re.sub(r"v\d+$", "", str(key).strip().lower()) if e.get("arxiv_id") else str(key).strip().lower())
    return keys


def reveal(board):
    """What the overview needs to know: the number of papers, the number of methods the page lists, and whether the board has
    enough of both. A board that is part of another (hidden) is never revealed on its own."""
    n = paper_count(board["entries"])
    rows, tops = default_rows(board)
    methods = listed_count(tops, rows, board.get("facets"))
    return {"paper_count": n, "min_papers": MIN_PAPERS, "listed_methods": methods, "min_methods": MIN_METHODS,
            "revealed": n >= MIN_PAPERS and methods >= MIN_METHODS and not board.get("hidden")}



def getpath(obj, path):
    """Dotted path into nested dicts and lists ("a.b.0.c"); None when anything is missing."""
    for part in (path or "").split("."):
        if isinstance(obj, dict) and part in obj:
            obj = obj[part]
        elif isinstance(obj, list) and part.isdigit() and int(part) < len(obj):
            obj = obj[int(part)]
        else:
            return None
    return obj


CODE_HOSTS = re.compile(r"^https?://(?:www\.)?(github\.com|gitlab\.com|gitee\.com|codeberg\.org|bitbucket\.org)/[^/]+/[^/]+", re.I)
_CODE_LINKS = {}


def is_code_url(url):
    return bool(url and CODE_HOSTS.match(url))


def announced_code(arxiv_id):
    """The repository the paper itself announces (leaderboards/data/code_links.json, from scripts/extract_code_links.py)."""
    if not _CODE_LINKS:
        try:
            _CODE_LINKS.update(json.loads((LB / "data" / "code_links.json").read_text(encoding="utf-8")))
        except (OSError, ValueError):
            _CODE_LINKS["_"] = {}
    return (_CODE_LINKS.get(arxiv_id) or {}).get("url") if arxiv_id else None


_GITHUB_LINKS = {}
CODE_KIND_RANK = {"official": 0, "unclear": 1, "community": 2}


def github_candidates(arxiv_id):
    """Repositories found by scripts/find_code_github.py for a paper, best first:
    [{"url", "kind" (official, unclear or community), "why", "origin", "stars"}]."""
    if not _GITHUB_LINKS:
        try:
            _GITHUB_LINKS.update(json.loads((LB / "data" / "code_links_github.json").read_text(encoding="utf-8")))
        except (OSError, ValueError):
            _GITHUB_LINKS["_"] = {}
    return (_GITHUB_LINKS.get(arxiv_id) or {}).get("candidates", []) if arxiv_id else []


def repo_key(url):
    m = CODE_HOSTS.match(url or "")
    return re.sub(r"\.git$", "", "/".join((url or "").lower().rstrip("/").split("/")[2:5])) if m else (url or "").lower()


def choose_code(arxiv_id, listed):
    """(url, kind) of the code link to show: the repository the paper links, then the better of the one the
    sources list and the ones found on GitHub, official before unclear before community. The kind is None
    when the link was never checked."""
    options = []
    announced = announced_code(arxiv_id)
    if announced:
        options.append((0, 0, announced, "official"))
    cands = github_candidates(arxiv_id)
    known = {repo_key(c["url"]): c["kind"] for c in cands}
    if listed:
        kind = known.get(repo_key(listed))
        options.append((CODE_KIND_RANK.get(kind, 1), 1, listed, kind))
    for i, c in enumerate(cands):
        options.append((CODE_KIND_RANK.get(c["kind"], 1), 2 + i, c["url"], c["kind"]))
    if not options:
        return None, None
    _, _, url, kind = min(options, key=lambda o: o[:2])
    return url, kind


def code_alternatives(arxiv_id, chosen, limit=3):
    """The other repositories found for a paper, besides the one shown: [{"url", "kind", "stars"}], official first, then
    unclear, then community, the most starred first inside a kind."""
    out, seen = [], {repo_key(chosen)}
    for c in github_candidates(arxiv_id):
        k = repo_key(c["url"])
        if k in seen:
            continue
        seen.add(k)
        out.append({"url": c["url"], "kind": c["kind"], "stars": c.get("stars", 0)})
    out.sort(key=lambda c: (CODE_KIND_RANK.get(c["kind"], 1), -c["stars"]))
    return out[:limit]


def round_deep(obj, places=4):
    if isinstance(obj, float):
        return round(obj, places)
    if isinstance(obj, dict):
        return {k: round_deep(v, places) for k, v in obj.items()}
    if isinstance(obj, list):
        return [round_deep(v, places) for v in obj]
    return obj


def to_float(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def norm_name(name):
    name = re.sub(r"\([^)]*\)", " ", name or "")
    return re.sub(r"[^a-z0-9]", "", name.lower())


PLACEHOLDER_NAMES = {"ours", "our", "ourmethod", "ourmodel", "thiswork", "proposed", "baseline", "ourapproach", "method", "model",
                     "ourproposedmethod", "ourproposed", "ourproposedmodel", "proposedmethod", "proposedmodel", "ourfullmodel", "ourmethods"}


LATEX_MACRO = re.compile(r"\\[A-Za-z]+\d*")
# "[lin2023sparse4d]" or "[12]": a citation the table cell carries after a method name
CITATION = re.compile(r"\[(?:[A-Za-z][A-Za-z-]*\d{4}[A-Za-z0-9_:-]*|\d+(?:[,\s-]+\d+)*)\]")
# "(Jia et al., 2023a)": a citation in author-year form after a name
AUTHOR_YEAR = re.compile(r"\s*\(\s*[A-Z][^()]{1,60}?,?\s*(?:19|20)\d\d[a-z]?\s*\)\s*$")


def clean_name(name):
    """The name of a method as it is shown. Drops the "(Ours)" the papers put on their own row, leftovers of LaTeX
    (\rowcolor, \texorpdfstring), and what removing "Ours" leaves behind: empty brackets, a bracket that starts or ends
    with a comma, spaces inside brackets, a lone "+" at the end. A plus that belongs to the name ("DeepInteraction++")
    stays."""
    if "\\__" in (name or ""):                       # internal LaTeX code that a table cell leaked: there is no name in it
        return ""
    name = unicodedata.normalize("NFKC", name or "")                 # bold and fullwidth letters become plain ones
    name = re.sub(r"[⁡​‌‍⁠﻿]", "", name)     # invisible characters
    name = CITATION.sub(" ", LATEX_MACRO.sub(" ", name))
    name = AUTHOR_YEAR.sub("", name)
    name = re.sub(r"^[\s✓✔✗✘×•∙·◦▪●○†‡§¶*]+(?=\S)", "", name)   # a check or cross mark that was the row's label
    name = re.sub(r"\[\s*\]", " ", name)
    name = re.sub(r"\(\s*ours?\s*\)", " ", name, flags=re.I)
    name = re.sub(r"\bours\b", " ", name, flags=re.I)
    name = re.sub(r"\(\s*[,;:]+\s*", "(", name)
    name = re.sub(r"\s*[,;:]+\s*\)", ")", name)
    name = re.sub(r"\(\s+", "(", name)
    name = re.sub(r"\s+\)", ")", name)
    name = re.sub(r"\(\s*\)", " ", name)
    name = re.sub(r"\s+", " ", name).strip()
    name = re.sub(r"\s+[+\-]$", "", name)
    return name.strip(" -:,;")


def is_placeholder_name(name):
    """Extraction noise such as a row literally called "Ours" is not a method name."""
    return norm_name(name) in PLACEHOLDER_NAMES


# --- method and setup ------------------------------------------------------------------------------
# A row label often says two things: which method it is and which setup was measured ("RoboDistill (VoxelNet SAM)",
# "w/o dist. (SimLingo)", "C+T", "Run 2"). The page shows them apart: `method` and a free-text `setup`.

AUTO_PLACE = re.compile(r"\s*\(table ([A-Za-z0-9.]+) row (\d+)\)\s*$", re.I)       # added by the reader for rows that would read the same
ABLATION = re.compile(r"^(?P<prefix>w/o|w/|without|with)\s+(?P<what>[^()]+?)\s*(?:\((?P<base>.+)\))?$", re.I)
PROTOCOL = re.compile(r"^[A-Z](?:\s*[+/&,]\s*[A-Z]){0,6}$")          # "C+T+S+K+H": the training data, not a method
RUN = re.compile(r"^(?:run|seed|trial|setting|config|case)\s*#?\d+$", re.I)
# one word that says how a method was trained or how big it is, not which method it is
REGIME = re.compile(r"^(?:unsupervised|supervised|self-supervised|semi-supervised|zero-shot|few-shot|fine-?tuned|pre-?trained|"
                    r"nano|tiny|small|base|medium|large|huge|xl|average|avg|mean|median|default|full|offl\.?|offline|online)$", re.I)
SYMBOLS = "\u2020\u2021*\u2217\u22c6\u00a7\u00b6\u2061\u200b\u00a0"
# nuScenes submissions add "-e" to the name of an ensemble ("MV2DFusion-e" is MV2DFusion run as an ensemble)
ENSEMBLE_SUFFIX = re.compile(r"^(?P<base>.*[A-Za-z0-9]{3})-e$")
TTA_SUFFIX = re.compile(r"^(?P<base>.*[A-Za-z0-9]{3})[- ]TTA$")                       # "FocalFormer3D-TTA": test-time augmentation
# the AV2 scene flow page adds the track to the name ("SeFlow-av2 unsupervised")
TRAINING_WORD = re.compile(r"^(?P<base>.*\S)\s+(?P<word>unsupervised|supervised|self-supervised|semi-supervised)$", re.I)


def plain(text):
    """Letters and digits only, lower case: the same row written with another footnote symbol or spacing is the same."""
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def trailing_group(name):
    """(before, inside) when the name ends with a bracket group, else None."""
    if not name.endswith(")"):
        return None
    depth = 0
    for i in range(len(name) - 1, -1, -1):
        if name[i] == ")":
            depth += 1
        elif name[i] == "(":
            depth -= 1
            if depth == 0:
                return name[:i].rstrip(), name[i + 1:-1].strip()
    return None


def short_title(title, words=5):
    """The first words of a paper's title, for a row that has no name at all (the paper's own name is lost or absent)."""
    ws = re.sub(r"^[\s:\-\u2013\u2014]+", "", title or "").split()
    return " ".join(ws[:words]) + ("\u2026" if len(ws) > words else "")


def nameless(text):
    """A label that says no method: one letter, the training data ("C+T"), a run ("Run 2"), a size or training regime
    ("Tiny", "Unsupervised"), an average of runs."""
    return len(plain(text)) <= 1 or bool(PROTOCOL.match(text) or RUN.match(text) or REGIME.match(text))


def unbracket(text):
    """One layer of enclosing brackets taken off: "(+p)" becomes "+p"."""
    group = trailing_group(text)
    return group[1] if group is not None and group[0] == "" else text


def split_setup(name, own=""):
    """(method, setup) of a row label. The last bracket group of a name is its setup ("Hydra-MDP-C (256x1024 ViT-L)"); a
    row that starts with w/ or w/o is a variant of a method named in its bracket, or of the paper's own method; a label
    that names no method (the training data "C+T", a run "Run 2", one letter, an add-on "+ ALGM", only a bracket) is a setup
    of the paper's own method (own), whose name goes in front when it is known. Anything else stays one name with no setup."""
    text = AUTO_PLACE.sub("", re.sub(r"\s+", " ", name or "")).strip()
    whole = trailing_group(text)
    if whole is not None and whole[0] == "":                       # "(Online)": only a setup, the method's name is missing
        return (own, whole[1]) if own else (text, "")
    m = ABLATION.match(text)
    if m:
        setup = (m.group("prefix") + " " + m.group("what")).strip()
        base = (m.group("base") or "").strip()
        if len(plain(base)) >= 2:
            return base, setup
        return (own, setup) if own else (text, "")
    if text.startswith("+") and len(plain(text)) > 2:              # "+ ALGM": something added to a method that is not named
        return (own, text) if own else (text, "")
    group = trailing_group(text)
    base, inner = group if group and len(plain(group[0])) >= 1 and group[1] else (text, "")
    if nameless(base):
        label = base + (" (" + unbracket(inner) + ")" if inner else "")
        return (own, label) if own else (text, "")
    if inner and len(plain(base)) >= 2:
        return (base, "") if plain(inner) == plain(base) else (base, unbracket(inner))      # "TF++ (TF++)" says nothing twice
    m = ENSEMBLE_SUFFIX.match(text)
    if m:
        return m.group("base"), "ensemble"
    m = TTA_SUFFIX.match(text)
    if m:
        return m.group("base"), "TTA"
    m = TRAINING_WORD.match(text)
    if m:
        return m.group("base"), m.group("word").lower()
    return text, ""


def name_quality(name):
    """0 for a name that says which method it is, 1 when the reader had to add where the row is, 2 for a name that
    says no method (one letter, the training data, a run, an ablation, an add-on, only a bracket)."""
    text = AUTO_PLACE.sub("", name or "").strip()
    group = trailing_group(text)
    base = group[0] if group and group[1] else text
    if nameless(base) or ABLATION.match(text) or text.startswith("+") or (group is not None and group[0] == ""):
        return 2
    return 1 if AUTO_PLACE.search(name or "") else 0


def table_order(table):
    """The main text before the appendix, then by table number: "S3.T2" before "S4.T6", both before "A1.T7" or "Sx3.T1"."""
    t = table or ""
    return (not re.match(r"S\d", t), tuple(int(x) for x in re.findall(r"\d+", t)))


def collapse_repeats(entries):
    """The same row printed in several tables of one paper (the main table, an ablation, the appendix) is one result:
    rows of one paper with the same values on every metric and a compatible split count once. The one kept has the
    clearest name, then the table nearest the front of the paper; a split that is stated beats "unknown"."""
    dropped = set()
    # one printed row read twice (another pass, another split guess) is one row: keep the fuller reading, add what only the
    # other had, and take a stated split over "unknown"
    places = {}
    for e in entries:
        paper = e.get("arxiv_id") or e.get("paper_url")
        if paper and e.get("table") and e.get("row") is not None:
            places.setdefault((paper, e["table"], e["row"]), []).append(e)
    for group in places.values():
        if len(group) < 2:
            continue
        group.sort(key=lambda e: (-len(e["values"]), e["split"] == "unknown"))
        first = group[0]
        for e in group[1:]:
            for k, v in e["values"].items():
                first["values"].setdefault(k, v)
            if first["split"] == "unknown":
                first["split"] = e["split"]
            dropped.add(id(e))
    entries = [e for e in entries if id(e) not in dropped]
    groups = {}
    for e in entries:
        paper = e.get("arxiv_id") or e.get("paper_url")
        if paper and e.get("values"):
            groups.setdefault((paper, tuple(sorted((k, round(v, 6)) for k, v in e["values"].items()))), []).append(e)
    for group in groups.values():
        if len(group) < 2:
            continue
        group.sort(key=lambda e: (name_quality(e.get("name")), table_order(e.get("table")), e.get("row") or 0, len(e.get("name") or "")))
        kept = []
        for e in group:
            same = next((k for k in kept if k["split"] == e["split"] or "unknown" in (k["split"], e["split"])), None)
            if same is None:
                kept.append(e)
                continue
            if same["split"] == "unknown":
                same["split"] = e["split"]
            dropped.add(id(e))
    # the same row printed again with fewer decimals (an ablation table rounds 90.58 to 90.6) is the same row too, and so is
    # a variant of one method with the same result as another variant (two valid variants hardly ever agree to the digit)
    named = {}
    for e in entries:
        paper = e.get("arxiv_id") or e.get("paper_url")
        if paper and id(e) not in dropped:
            named.setdefault((paper, plain(split_setup(AUTO_PLACE.sub("", e.get("name") or ""))[0])), []).append(e)
    for group in named.values():
        if len(group) < 2:
            continue
        group.sort(key=lambda e: (-len(e["values"]), name_quality(e.get("name")), table_order(e.get("table")), e.get("row") or 0))
        kept = []
        for e in group:
            same = next((k for k in kept if same_to_rounding(k, e)), None)
            if same is None:
                kept.append(e)
                continue
            if same["split"] == "unknown":
                same["split"] = e["split"]
            dropped.add(id(e))
    return [e for e in entries if id(e) not in dropped]


def decimals(v):
    text = repr(round(v, 6))
    return len(text.split(".")[1]) if "." in text and not text.endswith(".0") else 0


def same_to_rounding(a, b):
    """Two readings of one row: a compatible split, at least one metric in common, and every common metric equal at the
    coarser of the two precisions."""
    if not (a["split"] == b["split"] or "unknown" in (a["split"], b["split"])):
        return False
    common = [k for k in a["values"] if k in b["values"]]
    if not common:
        return False
    for k in common:
        d = min(decimals(a["values"][k]), decimals(b["values"][k]))
        if abs(round(a["values"][k], d) - round(b["values"][k], d)) > 1e-9:
            return False
    return True


GENERIC_HEADS = {"baseline", "baselines", "base", "ours", "our", "method", "methods", "model", "models", "net", "network", "ablation",
                 "variant", "default", "large", "small", "tiny", "medium", "full", "the", "unknown",
                 # a backbone, an architecture family or a role is not the name of a method
                 "vit", "conv", "convnext", "resnet", "swin", "transformer", "cnn", "mlp", "lstm", "gru", "rnn", "sota", "offline", "online",
                 "ensemble", "student", "teacher", "pretrained", "finetuned", "oracle", "vanilla", "naive", "simple", "improved"}
CONNECTORS = {"w", "wo", "with", "without", "and", "plus", ""}


def sibling_tokens(text):
    """[(token, end)] of a name cut at spaces, hyphens and underscores (footnote symbols left out), end = where the token ends."""
    clean = re.sub("[" + SYMBOLS + "]+", "", text or "")
    return clean, [(m.group(0), m.end()) for m in re.finditer(r"[^\s_\-]+", clean)]


def group_siblings(entries):
    """Rows of one paper whose names start the same way are variants of one method: "GroupLane-Res18" and "GroupLane-Res50", or
    "Pro3D w/ BEVSpread" and "Pro3D w/ BEVHeight". The shared start (cut at a space, hyphen or underscore, and without a trailing
    "w/") becomes the method and the rest its setup. Only rows that name the same paper are put together; a name that is just
    the shared start stays as it is, and so does a paper whose rows share no start."""
    papers = {}
    for e in entries:
        paper = e.get("arxiv_id") or e.get("paper_url")
        if paper:
            papers.setdefault((paper, e["split"]), []).append(e)
    for rows in papers.values():
        if len({plain(e["method"]) for e in rows}) < 2:
            continue
        clusters = {}
        for e in rows:
            clean, toks = sibling_tokens(e["method"])
            head = plain(toks[0][0]) if toks else ""
            if head and head not in GENERIC_HEADS:
                clusters.setdefault(head, []).append((e, clean, toks))
        for members in clusters.values():
            if len({plain(e["method"]) for e, _, _ in members}) < 2:
                continue
            common = min(len(t) for _, _, t in members)
            first = members[0][2]
            for _, _, t in members[1:]:
                common = min(common, next((i for i in range(common) if plain(t[i][0]) != plain(first[i][0])), common))
            while common and plain(first[common - 1][0]) in CONNECTORS:
                common -= 1
            if not common or len(plain(" ".join(t for t, _ in first[:common]))) < 3:
                continue
            for e, clean, toks in members:
                if len(toks) <= common:
                    continue                                       # the name is the shared start itself
                base = clean[:toks[common - 1][1]].strip()
                tail = clean[toks[common - 1][1]:].strip(" -_")
                tail = unbracket(tail)
                if not tail:
                    continue
                e["method"] = base
                e["setup"] = tail + (" · " + e["setup"] if e.get("setup") and plain(e["setup"]) != plain(tail) else "")


def apply_setups(entries, own_names=None):
    """Split every entry's name into method and setup (own_names: {arxiv id: the paper's own method name}). Rows of one
    paper that would still read the same, with different values, get the table and row as the end of their setup."""
    own_names = own_names or {}
    for e in entries:
        e["_label"] = e["method"]
        method, setup = split_setup(e["method"], own_names.get(e.get("arxiv_id") or "", ""))
        e["method"] = method
        if setup:
            e["setup"] = setup
    # a label that names no method and a paper whose own name is not known: the paper's best row that does name its
    # method (the entries are in rank order) says which method the label is a setup of
    donors = {}
    for e in entries:
        paper = e.get("arxiv_id") or e.get("paper_url")
        if paper and name_quality(e["_label"]) == 0:
            donors.setdefault(paper, re.sub("[" + SYMBOLS + "]+", "", e["method"]).strip())
    for e in entries:
        paper = e.get("arxiv_id") or e.get("paper_url")
        if name_quality(e["_label"]) != 2 or e.get("setup") or e["method"] != AUTO_PLACE.sub("", e["_label"]).strip():
            continue
        base = donors.get(paper) or short_title(e.get("paper_title"))      # else the start of the paper's title
        if base and plain(e["method"]) != plain(base):
            e["setup"] = e["method"]
            e["method"] = base
    for e in entries:
        e.pop("_label", None)
    group_siblings(entries)
    groups = {}
    for e in entries:
        paper = e.get("arxiv_id") or e.get("paper_url")
        if paper and e.get("table"):
            groups.setdefault((paper, plain(e["method"]), plain(e.get("setup")), e["split"]), []).append(e)
    for group in groups.values():
        if len(group) < 2:
            continue
        for e in group:
            place = "Table %s" % e["table"] + (", row %s" % e["row"] if e.get("row") else "")
            e["setup"] = (e["setup"] + " \u00b7 " + place) if e.get("setup") else place
    # the same method and variant from different papers (two papers call their own methods alike): say which paper
    papers = {}
    for e in entries:
        papers.setdefault((plain(e["method"]), plain(e.get("setup")), e["split"]), []).append(e)
    for group in papers.values():
        if len({e.get("arxiv_id") or e.get("paper_url") for e in group}) < 2:
            continue
        for e in group:
            if e.get("arxiv_id"):
                e["setup"] = (e["setup"] + " \u00b7 " if e.get("setup") else "") + "arXiv " + e["arxiv_id"]
    for e in entries:                                              # the setup is shown as a note: it starts with a capital
        if e.get("setup"):
            e["setup"] = capfirst_parts(e["setup"])


def own_names():
    """{arxiv id: the name the paper gives its own method}, from the reader's cache; empty when there is none."""
    try:
        return json.loads((LB / "data" / "analysis" / "prod" / "method_names.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def norm_title(title):
    return re.sub(r"[^a-z0-9]", "", (title or "").lower())


def arxiv_of(text):
    m = ARXIV_RE.search(text or "")
    return m.group(1) if m else None


def day(text):
    m = re.match(r"(\d{4}-\d{2}-\d{2})", text or "")
    return m.group(1) if m else None


def modalities(camera, lidar, radar):
    out = [n for n, on in (("camera", camera), ("lidar", lidar), ("radar", radar)) if on]
    return out


def modalities_from_text(text):
    t = (text or "").lower()
    out = []
    if "camera" in t or "image" in t or "vision" in t or "multi-view" in t:
        out.append("camera")
    if "lidar" in t or "point cloud" in t:
        out.append("lidar")
    if "radar" in t:
        out.append("radar")
    return out


def split_from_text(text, default):
    if TEST_RE.search(text or ""):
        return "test"
    if VAL_RE.search(text or ""):
        return "val"
    return default or "unknown"


def normalise_value(metric, value, notes):
    """Put a reported value on the metric's own scale. Some sources print a
    fraction metric as a percent; that is converted and noted, not flagged."""
    v = to_float(value)
    if v is None:
        return None
    # A fraction metric printed as a percent is divided by 100. A metric can name its own limit ("percent_above" in
    # benchmarks.json) when it is no fraction but papers print it times 100 all the same (relative depth error,
    # the nuScenes true-positive errors): no real value is above the limit, so a value above it is one of those.
    limit = metric.get("percent_above", 1.5 if metric["unit"] == "fraction" else None)
    if limit is not None and v > limit:
        notes.add("percent_to_fraction")
        v = v / 100.0
    # The opposite case: a metric that is a percentage (0 to 100) and printed as a fraction (0 to 1) by some source.
    # "fraction_up_to" names the largest value that is taken for a fraction; no real score is that small.
    up = metric.get("fraction_up_to")
    if up is not None and 0 < v <= up:
        notes.add("fraction_to_percent")
        v = round(v * 100.0, 6)
    return v


def agree(metric, a, b):
    if metric["unit"] == "fraction":
        return abs(a - b) <= FRACTION_TOLERANCE
    return abs(a - b) <= max(abs(a), abs(b)) * RELATIVE_TOLERANCE + 0.0005


# --- sources -> common entries -------------------------------------------------

def entries_nuscenes_org(bench, spec, raw):
    metric_ids = {m["id"]: m for m in bench["metrics"]}
    out = []
    for e in raw:
        values = {}
        for mid, path in spec["metrics"].items():
            v = to_float(getpath(e, path))
            if v is not None and mid in metric_ids:
                values[mid] = v
        if not values:
            continue
        flags = {k: getpath(e, p) for k, p in spec["flags"].items()}
        paper_url = getpath(e, spec["paper_url"])
        project = getpath(e, spec["project_url"])
        out.append({
            "source": "nuscenes_org",
            "name": getpath(e, spec["name"]) or "(unnamed)",
            "date": day(getpath(e, spec["date"])),
            "paper_url": paper_url if (paper_url or "").startswith("http") else None,
            "arxiv_id": arxiv_of(paper_url),
            "code_url": project if is_code_url(project) else None,       # a project page is not code
            "affiliation": (getpath(e, spec["affiliation"]) or "").strip() or None,
            "split": spec.get("split", "test"),
            "modality": modalities(flags.get("camera"), flags.get("lidar"), flags.get("radar")),
            "external_data": flags.get("external_data"),
            "map_data": flags.get("map_data"),
            "values": values,
            "notes": set(),
            "source_url": spec.get("page"),
            "detail": {k: round_deep(getpath(e, p)) for k, p in (spec.get("breakdowns") or {}).items() if getpath(e, p) is not None},
        })
    return out


def entries_pwc(bench, spec, raw):
    metrics = bench["metrics"]
    by_pwc_name = {}
    for m in metrics:
        for n in m.get("pwc", []):
            by_pwc_name[n] = m
    groups = {}
    for row in raw.get("results", []):
        key = (row.get("paper_id"), norm_name(row.get("model_name")), row.get("_split"))     # "_split": a dataset that is one split of the board
        groups.setdefault(key, []).append(row)
    out = []
    for rows in groups.values():
        first = rows[0]
        if is_placeholder_name(first.get("model_name")) or not clean_name(first.get("model_name")):
            continue
        values, notes, conflicts = {}, set(), []
        text = " ".join((r.get("methodology") or "") for r in rows)
        for r in rows:
            for name, val in (r.get("metrics") or {}).items():
                m = by_pwc_name.get(name)
                if not m:
                    continue
                v = normalise_value(m, val, notes)
                if v is None:
                    continue
                if m["id"] in values and not agree(m, values[m["id"]], v):
                    conflicts.append(m["id"])
                values.setdefault(m["id"], v)
        if not values:
            continue
        if conflicts:
            notes.add("pwc_rows_disagree")
        mods = modalities_from_text(text)
        out.append({
            "source": "pwc",
            "name": clean_name(re.sub(r"[†‡⋆*�]+$", "", first.get("model_name") or "")) or "(unnamed)",
            "date": day(first.get("paper_published_date")),
            "paper_url": first.get("result_url") or first.get("source_url"),
            "paper_title": first.get("paper_title"),
            "arxiv_id": first.get("paper_arxiv_id") or arxiv_of(first.get("result_url")) or arxiv_of(first.get("source_url")),
            "code_url": first.get("code_url"),
            "affiliation": None,
            "split": first.get("_split") or split_from_text(text, spec.get("default_split")),
            "modality": mods,
            "external_data": True if any(r.get("uses_additional_data") for r in rows) else None,
            "map_data": None,
            "values": values,
            "notes": notes,
            "source_url": first.get("source_url") or spec.get("page"),
            "methodology": (text.strip() or None),
        })
    return out


def entries_paper(bench, spec, raw):
    """Entries extracted from paper tables (written by the extraction step)."""
    out = []
    for e in raw.get("entries", []):
        notes = set()
        metrics = {m["id"]: m for m in bench["metrics"]}
        values = {}
        for k, v in (e.get("values") or {}).items():
            nv = normalise_value(metrics[k], v, notes) if k in metrics else None
            if nv is not None:
                values[k] = nv
        if not values or is_placeholder_name(e.get("name")) or not clean_name(e.get("name")):
            continue
        out.append({
            "source": "paper", "name": clean_name(e.get("name")) or "(unnamed)", "date": day(e.get("date")),
            "paper_url": e.get("paper_url"), "paper_title": paper_title(e.get("arxiv_id"), e.get("paper_title")), "arxiv_id": e.get("arxiv_id"),
            "code_url": e.get("code_url"), "affiliation": None, "split": e.get("split") or "unknown",
            "modality": e.get("modality") or [], "external_data": e.get("external_data"), "map_data": None,
            "values": values, "notes": notes, "source_url": e.get("paper_url"),
            "table": e.get("table"), "row": e.get("row"),
            # facet tags the extraction step already knows
            "tags": e.get("tags"),
            # the table reader keeps only the paper's own rows (its method and the variants of it), so a row is the paper's own unless
            # the raw row says "own": false (the name used to decide: only a row still called "Ours" counted, 40% of them)
            "own_row": e.get("own", True) is not False,
            "anchored": bool(e.get("anchored")),        # the table's baseline rows match what other papers or sources print
        })
    return collapse_across_papers(collapse_repeats(out))


def collapse_across_papers(entries):
    """One method with the same values on every metric in several papers (a journal version repeats the table of its
    conference paper) is one result: the row of the earliest paper stays. The same name and the same numbers in the same
    split (or an unknown one) are what makes two rows one; the same name with other numbers stay apart."""
    groups = {}
    for e in entries:
        if e.get("values"):
            key = (plain(split_setup(AUTO_PLACE.sub("", e.get("name") or ""))[0]), tuple(sorted((k, round(v, 6)) for k, v in e["values"].items())))
            groups.setdefault(key, []).append(e)
    dropped = set()
    for group in groups.values():
        if len({e.get("arxiv_id") or e.get("paper_url") for e in group}) < 2:
            continue
        group.sort(key=lambda e: (e.get("date") or "9999", e.get("arxiv_id") or "", table_order(e.get("table")), e.get("row") or 0))
        kept = []
        for e in group:
            same = next((k for k in kept if (k.get("arxiv_id") or k.get("paper_url")) != (e.get("arxiv_id") or e.get("paper_url"))
                         and (k["split"] == e["split"] or "unknown" in (k["split"], e["split"]))), None)
            if same is None:
                kept.append(e)
                continue
            if same["split"] == "unknown":
                same["split"] = e["split"]
            dropped.add(id(e))
    return [e for e in entries if id(e) not in dropped]


def entries_sceneflow_av2(bench, spec, raw):
    """Rows of the AV2 scene flow leaderboard. spec["metrics"] maps a metric id to
    [distance range, metric name] (read in spec["dataset"]'s column; a third item names another dataset's
    column) or ["summary", column]."""
    metric_ids = {m["id"] for m in bench["metrics"]}
    out = []
    for r in raw:
        notes_text = r.get("notes") or ""
        only_near = bool(re.search(r"only\s+0-35\s*m", notes_text, re.I))
        values = {}
        for mid, ref in spec["metrics"].items():
            rng, name = ref[0], ref[1]
            dataset = ref[2] if len(ref) > 2 else spec["dataset"]
            if mid not in metric_ids:
                continue
            if rng == "summary":
                v = (r.get("summary") or {}).get(name)
            else:
                if only_near and rng != "0-35 m":
                    continue
                v = ((r.get("details") or {}).get(rng) or {}).get(name, {}).get(dataset)
            v = to_float(v)
            if v is not None:
                values[mid] = v
        if not values:
            continue
        link = r.get("project_url") or ""
        is_code = "://github.com/" in link
        is_paper = bool(arxiv_of(link)) or link.lower().endswith(".pdf")
        track = "Unsupervised track." if re.search(r"unsupervised", r.get("name", ""), re.I) else ""
        out.append({
            "source": "sceneflow_av2",
            "name": clean_name(r.get("name")) or "(unnamed)",
            "date": day(r.get("date")),
            "paper_url": link if is_paper else None,
            "arxiv_id": arxiv_of(link),
            "code_url": link if is_code else None,
            "affiliation": r.get("team") or None,
            "split": "test",
            "modality": ["lidar"],
            "external_data": None,
            "map_data": None,
            "values": values,
            "notes": set(),
            "source_url": spec.get("page"),
            "methodology": " ".join(x for x in (track, notes_text) if x) or None,
        })
    return out


NO_TEAM_SOURCES = ("idd", "evalai")       # the uploader and team columns of these pages can hold personal names: not kept


def entries_normalised(source_id):
    """A reader for a source whose fetcher (scripts/official/) already wrote the common shape: a list of
    {"name", "date", "split", "values": {metric id: number}, "paper_url", "code_url", "team", "source_url", "notes"}.
    The numbers are the ones the leaderboard prints; only the scale is put right (a percent printed for a fraction metric)."""
    def read(bench, spec, raw):
        metrics = {m["id"]: m for m in bench["metrics"]}
        out = []
        for r in raw:
            notes, values = set(), {}
            for mid, v in (r.get("values") or {}).items():
                nv = normalise_value(metrics[mid], v, notes) if mid in metrics else None
                if nv is not None:
                    values[mid] = nv
            name = clean_name(r.get("name"))
            if not values or not name:
                continue
            link = r.get("paper_url") or ""
            out.append({
                "source": source_id, "name": name, "date": day(r.get("date")),
                "paper_url": link or None, "arxiv_id": arxiv_of(link), "code_url": r.get("code_url") or None,
                "affiliation": None if source_id in NO_TEAM_SOURCES else (r.get("team") or None), "split": r.get("split") or "unknown",
                "modality": list(r.get("modality") or []), "external_data": r.get("external_data"), "map_data": None,
                "values": values, "notes": notes, "source_url": r.get("source_url") or spec.get("page"),
                "methodology": r.get("notes") or None,
            })
        return out
    return read


READERS = {"nuscenes_org": entries_nuscenes_org, "pwc": entries_pwc, "paper": entries_paper, "sceneflow_av2": entries_sceneflow_av2}
# official leaderboards read by the fetchers in scripts/official/ (see docs/source-terms.md for why these and not others)
for _sid in ("carla_leaderboard", "hf_competition", "once_benchmark", "smiyc", "idd", "vod", "evalai"):
    READERS[_sid] = entries_normalised(_sid)


# --- facets: board-specific dropdowns --------------------------------------------------

def load_facets():
    """The shared facet definitions (facets.json), {id: {label, values, tips, note}}."""
    try:
        raw = json.loads(FACETS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in raw.items() if not k.startswith("_") and isinstance(v, dict)}


def resolve_facets(bench, shared):
    """(filters, facets) for a board. A facet is switched on by listing its id in the board's `filters`
    and/or in its `facets`; an entry of `facets` is an id or an object whose fields override the shared
    definition (label, values, tips, note) or define a facet only this board has. The facet ids end up in
    `filters` (appended when missing) and each definition is returned in the shape the page reads."""
    filters = list(bench.get("filters", []))
    listed = list(bench.get("facets", []))
    ids = [(f if isinstance(f, str) else f.get("id")) for f in listed]
    ids += [f for f in filters if f not in CORE_FILTERS and f not in ids and f in shared]
    facets = {}
    for fid, item in zip(ids, listed + [None] * len(ids)):
        spec = dict(shared.get(fid) or {})
        if isinstance(item, dict):
            spec.update({k: v for k, v in item.items() if k != "id"})
        values = spec.get("values")
        if not fid or fid in CORE_FILTERS or not isinstance(values, dict) or not values:
            raise ValueError("%s: facet %r has no values (define it in facets.json or give `values`)" % (bench.get("id"), fid))
        facets[fid] = {"label": spec.get("label") or fid.replace("_", " ").capitalize(), "values": dict(values), "order": list(values)}
        for key in ("tips", "note", "caveats", "hidden_by_default"):
            if spec.get(key):
                facets[fid][key] = spec[key]
        if fid not in filters:
            filters.append(fid)
    return filters, facets


def clean_tags(tags, facets):
    """Keep tags of this board's facets whose value the facet defines; anything else shows as Not stated."""
    return {f: v for f, v in (tags or {}).items() if f in facets and v in facets[f]["values"]}


def merge_tags(by_source, ordered):
    """One tag per facet for a merged entry; the first source (official, then paper tables) that has one wins."""
    out = {}
    for s in ordered:
        for f, v in (by_source[s].get("tags") or {}).items():
            out.setdefault(f, v)
    return out


# --- merging -------------------------------------------------------------------

def compatible(a, b):
    return a["split"] == b["split"] or "unknown" in (a["split"], b["split"])


def merge_sources(bench, per_source, source_defs):
    """per_source: {source_id: [entries]}. Returns merged entries.

    A paper often has several rows (variants, splits) and a source often lists several of them, so the rows of
    one source are matched to the merged entries one to one, closest primary value first. Two rows with the
    same name always match; two rows tied only by the paper must agree on the primary metric, otherwise they
    are different variants of the paper's method and stay separate entries."""
    primary = bench["primary_metric"]
    pdef = next(m for m in bench["metrics"] if m["id"] == primary)
    order = sorted(per_source, key=lambda s: SOURCE_ORDER.get(source_defs[s]["kind"], 9))
    merged = []
    for sid in order:
        ents = per_source[sid]
        cands = []
        for ei, ent in enumerate(ents):
            for mi, m in enumerate(merged):
                if sid in m["by_source"] or not compatible(m["base"], ent):
                    continue
                same_paper = ent.get("arxiv_id") and any(x.get("arxiv_id") == ent["arxiv_id"] for x in m["by_source"].values())
                same_name = norm_name(ent["name"]) and any(norm_name(x["name"]) == norm_name(ent["name"]) for x in m["by_source"].values())
                if not (same_paper or same_name):
                    continue
                a, b = m["base"]["values"].get(primary), ent["values"].get(primary)
                if a is not None and b is not None:
                    dist = abs(a - b)
                    if not same_name and not agree(pdef, a, b):
                        continue
                else:
                    dist = 1.0
                cands.append((dist, 0 if same_name else 1, ei, mi))
        cands.sort()
        used_e, used_m = set(), set()
        for dist, _, ei, mi in cands:
            if ei in used_e or mi in used_m:
                continue
            merged[mi]["by_source"][sid] = ents[ei]
            used_e.add(ei)
            used_m.add(mi)
        for ei, ent in enumerate(ents):
            if ei not in used_e:
                merged.append({"base": ent, "by_source": {sid: ent}})
    return merged


def load_arxiv_dates():
    try:
        return json.loads(ARXIV_DATES_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def first_release(arxiv_id, by_source, ordered, source_defs, arxiv_dates=None):
    """Every date we know for an entry, earliest first: [{"date", "label"}].
    The paper's arXiv v1 day beats everything else; a paper table only knows the arXiv month, so its
    date is used only when no exact arXiv day is known."""
    arxiv_dates = load_arxiv_dates() if arxiv_dates is None else arxiv_dates
    out = []
    if arxiv_id and arxiv_dates.get(arxiv_id):
        out.append({"date": arxiv_dates[arxiv_id], "label": "arXiv v1"})
    for s in ordered:
        d = by_source[s].get("date")
        if not d:
            continue
        if source_defs[s]["kind"] == "extracted":
            if not out:
                out.append({"date": d, "label": "arXiv month (from the paper's id)"})
            continue
        out.append({"date": d, "label": source_defs[s]["label"] + (" submission" if source_defs[s]["kind"] == "official" else " paper date")})
    out.sort(key=lambda x: x["date"])
    return out


def build_entry(bench, m, source_defs, atlas):
    metric_defs = {x["id"]: x for x in bench["metrics"]}
    base = m["base"]
    by_source = m["by_source"]
    ordered = sorted(by_source, key=lambda s: SOURCE_ORDER.get(source_defs[s]["kind"], 9))

    def first(field):
        for s in ordered:
            if by_source[s].get(field) not in (None, "", []):
                return by_source[s][field]
        return None

    released = first_release(first("arxiv_id"), by_source, ordered, source_defs)
    values, flags = {}, []
    for mid, mdef in metric_defs.items():
        reported = [(s, by_source[s]["values"][mid]) for s in ordered if mid in by_source[s]["values"]]
        if not reported:
            continue
        shown = reported[0][1]
        consistent = all(agree(mdef, shown, v) for _, v in reported[1:])
        values[mid] = {"v": shown, "from": reported[0][0], "by": {s: v for s, v in reported}, "agree": consistent}
        if not consistent:
            flags.append({"code": "value_mismatch", "metric": mid,
                          "text": "Sources disagree on %s: %s." % (mdef["label"], ", ".join(
                              "%s %s" % (source_defs[s]["label"], format_value(mdef, v)) for s, v in reported))})
    notes = set().union(*[by_source[s]["notes"] for s in ordered])
    if "percent_to_fraction" in notes:
        flags.append({"code": "unit_converted", "text": "One source printed a metric times 100 (as a percent); converted to the metric's own scale."})
    if "fraction_to_percent" in notes:
        flags.append({"code": "unit_converted", "text": "One source printed a percent metric as a fraction (0 to 1); converted to the metric's own scale."})
    if "pwc_rows_disagree" in notes:
        flags.append({"code": "source_rows_disagree", "text": "A source lists this method twice with different values for the same metric."})
    split = base["split"]
    for s in ordered:
        if by_source[s]["split"] != "unknown":
            split = by_source[s]["split"]
            break
    if split == "unknown":
        flags.append({"code": "split_not_stated", "text": "No source says which split these numbers are for."})
    arxiv = first("arxiv_id")
    title = first("paper_title")
    paper = atlas["by_arxiv"].get(arxiv) if arxiv else None
    if paper is None and title:
        paper = atlas["by_title"].get(norm_title(title))
    if not (arxiv or first("paper_url")):
        flags.append({"code": "no_paper", "text": "No paper is linked for this entry."})
    mods = first("modality") or []
    kinds = [source_defs[s]["kind"] for s in ordered]
    checked = checked_level(kinds, not any(f["code"] == "value_mismatch" for f in flags),
                            any(by_source[s].get("anchored") for s in ordered))
    code_url, code_kind = choose_code(arxiv, first("code_url"))
    entry = {
        "method": first("name"),
        "date": released[0]["date"] if released else first("date"),
        "date_source": released[0]["label"] if released else None,
        "dates": released,
        "split": split,
        "modality": mods,
        "external_data": first("external_data"),
        "map_data": first("map_data"),
        "affiliation": first("affiliation"),
        "paper_url": first("paper_url"),
        "paper_title": title or (paper or {}).get("title"),
        "arxiv_id": arxiv,
        "code_url": code_url,
        "code_kind": code_kind,
        "other_code": code_alternatives(arxiv, code_url) if code_url else None,
        "checked": checked,
        "atlas_title": (paper or {}).get("title"),
        "sources": [{"id": s, "value_url": by_source[s].get("source_url")} for s in ordered],
        "values": values,
        "flags": flags,
        "methodology": capfirst(first("methodology")),
        "table": first("table"),
        "row": first("row"),
        "detail": first("detail"),
        "tags": merge_tags(by_source, ordered) or None,
    }
    return {k: v for k, v in entry.items() if v not in (None, [], "")} | {"values": values, "flags": flags, "sources": entry["sources"]}


def format_value(mdef, v):
    return ("%.*f" % (mdef.get("decimals", 3), v))


MODALITY_ORDER = ("camera", "lidar", "radar")


def modality_key(modality):
    """One key per set of inputs in a fixed order ("camera+lidar" whichever way a source listed them), 'unknown'
    when there are none. The same rule as modalityKey in site/display.js, which colours the dots."""
    have = list(modality or [])
    parts = [m for m in MODALITY_ORDER if m in have] + [m for m in have if m not in MODALITY_ORDER]
    return "+".join(dict.fromkeys(parts)) or "unknown"


def checked_level(kinds, agree, anchored):
    """How well an entry is backed. kinds: the kinds of its sources ("extracted" is the paper reading, "official", "aggregator");
    agree: the sources that report it agree; anchored: a paper row from a table whose baseline rows match what other papers or
    sources print. "corroborated": two sources agree, or the table is anchored; "listed": a leaderboard or Papers with Code gave
    it and nothing else did; "single": one paper reading that nothing else confirms."""
    if (len(kinds) > 1 and agree) or anchored:
        return "corroborated"
    return "listed" if any(k not in PAPER_KINDS for k in kinds) else "single"


def levels_informative(entries):
    """The filter on the level says something only when the entries are not all at one level."""
    return len({e.get("checked") for e in entries}) >= 2


def inputs_informative(entries):
    """Do the entries differ in their inputs: at least two different known sets (camera, camera+lidar, ...). When
    everyone uses the same inputs, or nothing is known, an inputs column and filter say nothing. The same rule
    as inputsInformative in site/display.js, which decides the column."""
    return len({k for k in (modality_key(e.get("modality")) for e in entries) if k != "unknown"}) >= 2


def chart_points(entries, split, primary):
    """The points of the best-over-time picture of a board: [date, value, inputs] of every dated row of one
    split. These are the rows the board page plots, so the card on the overview can draw the same picture."""
    return [[e["date"], round(e["values"][primary]["v"], 6), modality_key(e.get("modality"))]
            for e in entries if e["split"] == split and e.get("date") and primary in e["values"]]


def rank_entries(bench, entries):
    primary = bench["primary_metric"]
    mdef = next(m for m in bench["metrics"] if m["id"] == primary)
    sign = -1 if mdef["direction"] == "higher" else 1
    kept = []
    by_split = {}
    for e in entries:
        if primary in e["values"]:
            by_split.setdefault(e["split"], []).append(e)
    for split, rows in by_split.items():
        rows.sort(key=lambda e: (sign * e["values"][primary]["v"], e.get("date") or ""))
        last_v, last_rank = None, 0
        for i, e in enumerate(rows, 1):
            v = round(e["values"][primary]["v"], 6)
            if v != last_v:
                last_rank = i
                last_v = v
            e["rank"] = last_rank
        kept.extend(rows[:TOP_N])
    return kept, {s: len(r) for s, r in by_split.items()}


def compact_paper_rows(entries, kept, primary):
    """Every ranked entry that has an AV Atlas paper, with what the paper pages need (also the rows below the top-N cut)."""
    names = own_names()
    kept_ids = {id(e) for e in kept}
    rows = []
    for e in entries:
        v = (e.get("values") or {}).get(primary)
        if not e.get("atlas_title") or not v:
            continue
        if id(e) in kept_ids:
            method, setup = e["method"], e.get("setup")
        else:
            method, setup = split_setup(e["method"], names.get(e.get("arxiv_id") or "", ""))
            setup = capfirst_parts(setup)
        rows.append({"t": e["atlas_title"], "a": e.get("arxiv_id"), "m": method, "s": setup, "sp": e["split"], "v": v["v"],
                     "r": e.get("rank"), "src": [x["id"] for x in e["sources"]]})
    return rows


SECTION_HEADING = re.compile(r"^\W*(?:\d+(?:\.\d+)*\.?|[IVX]+\.)?\s*(?:abstract|introduction|related work|background|preliminaries|overview|"
                             r"methods?|methodology|experiments?|results|discussion|conclusions?|references|acknowledg\w*|appendix)\W*$", re.I)
BOILERPLATE = re.compile(r"copyright|©|all rights reserved|personal use|authorized licensed|downloaded from|permission to (?:make|reprint|republish)", re.I)


def looks_like_title(text):
    """False for what the page parse of a paper sometimes returns in place of its title: a section heading ("1 Introduction"),
    a publisher's legal line, colour numbers of a figure, or nothing readable."""
    t = (text or "").strip()
    if len(t) < 4 or len(t) > 250 or SECTION_HEADING.match(t) or BOILERPLATE.search(t):
        return False
    if len(re.findall(r"\d\.\d{3,}", t)) >= 2:
        return False
    return sum(c.isalpha() for c in t) * 2 >= len(t.replace(" ", ""))


_metadata_titles = {}


def metadata_title(arxiv_id):
    """The title the metadata gives for an arXiv id: AV Atlas's own record of the paper, else the arXiv title cached by
    paper_titles.py. None when neither has it. Nothing is fetched."""
    if not _metadata_titles:
        _metadata_titles["atlas"] = load_atlas()["by_arxiv"]
        cache = TITLE_CACHE
        _metadata_titles["cache"] = json.loads(cache.read_text(encoding="utf-8")) if cache.exists() else {}
    return (_metadata_titles["atlas"].get(arxiv_id) or {}).get("title") or (_metadata_titles["cache"].get(f"arxiv:{arxiv_id}") or {}).get("title")


def paper_title(arxiv_id, title):
    """The title read from a paper's page when it is one, else the title of the paper's metadata, else what was read."""
    if looks_like_title(title):
        return title
    return metadata_title(arxiv_id) or title


def load_atlas():
    by_arxiv, by_title = {}, {}
    if not PAPERS.exists():
        return {"by_arxiv": by_arxiv, "by_title": by_title}
    for p in json.loads(PAPERS.read_text(encoding="utf-8")):
        if p.get("av_relevance") == "non-AV":
            continue
        rec = {"title": p["title"]}
        a = arxiv_of(p.get("arxiv_url"))
        if a:
            by_arxiv.setdefault(a, rec)
        by_title.setdefault(norm_title(p["title"]), rec)
    return {"by_arxiv": by_arxiv, "by_title": by_title}


def attach_curves(bench, kept):
    """Per-method curves (read from the organisers' summary PDFs) live in one side file that the page
    loads when a row is opened. Keep only the methods that are on the page, and mark them."""
    if not any(b.get("kind") == "curves" for b in bench.get("breakdowns", [])):
        return
    src = RAW / f"{bench['id']}.curves.json"
    if not src.exists():
        return
    curves = json.loads(src.read_text(encoding="utf-8"))
    out = {}
    for e in kept:
        key = "%s|%s" % (e.get("method"), e.get("date"))
        if key in curves:
            out[key] = curves[key]
            e["curves"] = key
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{bench['id']}.curves.json").write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")


def load_sources(bench, cfg):
    """Reads every raw source of a board into common entries: (per_source, counts, source_defs)."""
    source_defs = dict(cfg["sources"])
    source_defs.setdefault("paper", {"label": "Paper tables", "kind": "extracted", "site": None, "mark": {"text": "Pa", "color": "#7c3aed"},
                                     "licence_note": "Numbers read from the paper's own result tables by AV Atlas."})
    per_source, counts = {}, {}
    for sid, spec in bench["sources"].items():
        path = RAW / f"{bench['id']}.{sid}.json"
        if not path.exists() or sid not in READERS:
            continue
        raw = json.loads(path.read_text(encoding="utf-8"))
        per_source[sid] = READERS[sid](bench, spec, raw)
        counts[sid] = len(per_source[sid])
    paper_path = RAW / f"{bench['id']}.paper.json"
    if paper_path.exists():
        per_source["paper"] = READERS["paper"](bench, {}, json.loads(paper_path.read_text(encoding="utf-8")))
        counts["paper"] = len(per_source["paper"])
    for alias in bench.get("also_raw", []):
        add_folded_board(bench, alias, per_source, counts)
    return per_source, counts, source_defs


def raw_row_key(row):
    """What makes two raw rows the same row: the same table row of a paper, or else the same name, split, date and numbers."""
    if row.get("table") is not None:
        return ("table", row.get("paper_url") or row.get("arxiv_id"), row.get("table"), row.get("row"))
    return ("row", (row.get("name") or "").lower(), row.get("split"), row.get("date"), json.dumps(row.get("values"), sort_keys=True, default=str))


def add_folded_board(bench, alias, per_source, counts):
    """A board that was folded into this one (its split is a filter here, not a board of its own): its stored raw rows are read
    too, and a row the board already has is not added twice."""
    for sid in list(bench["sources"]) + ["paper"]:
        path = RAW / f"{alias}.{sid}.json"
        if not path.exists() or sid not in READERS:
            continue
        rows = READERS[sid](bench, bench["sources"].get(sid, {}), json.loads(path.read_text(encoding="utf-8")))
        have = {raw_row_key(r) for r in per_source.get(sid, [])}
        new = [r for r in rows if raw_row_key(r) not in have]
        if new:
            per_source[sid] = per_source.get(sid, []) + new
            counts[sid] = len(per_source[sid])


def build_benchmark(bench, cfg, atlas):
    per_source, counts, source_defs = load_sources(bench, cfg)
    if not per_source:
        return None
    filters, facets = resolve_facets(bench, load_facets())
    paper_titles.fill_missing_papers(per_source)         # a title found from a link or a README (paper_titles.py)
    tag_entries.attach(per_source, list(facets), source_defs)
    tag_entries.fill_modality(per_source, source_defs)    # the inputs of a paper's own method, where the source does not say
    merged = merge_sources(bench, per_source, source_defs)
    entries = [build_entry(bench, m, source_defs, atlas) for m in merged]
    for e in entries:
        tags = clean_tags(e.get("tags"), facets)
        if tags:
            e["tags"] = tags
        else:
            e.pop("tags", None)
    kept, split_counts = rank_entries(bench, entries)
    filters = [f for f in filters if f != "modality"]
    if inputs_informative(entries):                      # the filter goes with the column: both only where the methods differ
        filters.insert(0, "modality")
    filters = [f for f in filters if f != "checked"]
    if levels_informative(entries):                      # how well an entry is backed: a filter only where entries differ in it
        filters.append("checked")
    attach_curves(bench, kept)
    apply_setups(kept, own_names())
    paper_rows = compact_paper_rows(entries, kept, bench["primary_metric"])
    used = {s["id"] for e in kept for s in e["sources"]}
    multi = sum(1 for e in kept if len(e["sources"]) > 1)
    flagged = sum(1 for e in kept if any(f["code"] == "value_mismatch" for f in e["flags"]))
    out = {
        "id": bench["id"], "dataset": bench["dataset"], "family": bench.get("family"), "task": display_task(bench["task"]), "area": bench.get("area"),
        "hidden": bool(bench.get("hidden")), "informal": bool(bench.get("informal")),
        "description": bench.get("description"), "primary_metric": bench["primary_metric"],
        "default_sort": bench.get("default_sort", bench["primary_metric"]), "default_split": default_split(bench, kept),
        "metrics": [dict(m, name=capfirst(m["name"])) if m.get("name") else m for m in bench["metrics"]],
        "default_metrics": bench.get("default_metrics"),
        "filters": filters,
        "facets": facets,
        "presets": bench.get("presets", []),
        "breakdowns": [dict(b, series_label=capfirst(b["series_label"])) if b.get("series_label") else b for b in bench.get("breakdowns", [])],
        "sources": {s: {**{k: v for k, v in source_defs[s].items()}, "entries": counts.get(s, 0)} for s in per_source},
        "generated": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "top_n": TOP_N,
        "coverage": {"entries_before_cut": sum(split_counts.values()), "by_split": split_counts,
                     "in_several_sources": multi, "with_mismatch": flagged},
        "entries": kept,
        "paper_rows": paper_rows,                        # taken out again in main(): for the paper pages, not for the board page
    }
    if facets:
        out["coverage"]["facets"] = {f: facet_counts(kept, f, facets[f]) for f in facets}
    return out


def facet_counts(entries, fid, facet):
    """Kept entries per value of a facet, with "unknown" for the ones that carry none."""
    counts = {v: 0 for v in facet["values"]}
    counts["unknown"] = 0
    for e in entries:
        counts[(e.get("tags") or {}).get(fid) or "unknown"] += 1
    return counts


def default_split(bench, kept):
    """The configured split, unless another one holds clearly more rows (a board whose sources rarely
    state the split would otherwise open on an almost empty page)."""
    want = bench.get("split", "test")
    counts = {}
    for e in kept:
        counts[e["split"]] = counts.get(e["split"], 0) + 1
    if not counts or counts.get(want, 0) * 2 >= max(counts.values()):
        return want
    return max(counts, key=counts.get)


def traceable(entry):
    return bool(entry.get("paper_url") or entry.get("atlas_title") or entry.get("arxiv_id") or entry.get("code_url"))


def default_off(rows, facets):
    """{filter id: the options its dropdown starts without}, for the rows of a board. The page leaves out a submission that
    names neither a paper nor code ("Paper or code") and the rows whose tag a facet hides by default (`hidden_by_default`),
    but a filter whose every option would be left out starts with all of them (LBFacets.defaultAtoms). Keep this in step
    with FILTERS.traceable and LBFacets.facetFilter in site/."""
    off = {}
    if any(traceable(e) for e in rows):
        off["traceable"] = {"bare"}
    for fid, facet in (facets or {}).items():
        hide = set(facet.get("hidden_by_default") or [])
        present = {(e.get("tags") or {}).get(fid) or "unknown" for e in rows}
        if hide and present - hide:
            off[fid] = hide
    return off


def listed_by_default(entry, off):
    """Whether the board page lists a row before the visitor touches a filter (off: default_off of the board)."""
    if "bare" in off.get("traceable", ()) and not traceable(entry):
        return False
    return not any(((entry.get("tags") or {}).get(fid) or "unknown") in hide for fid, hide in off.items() if fid != "traceable")


def listed_count(entries, rows, facets):
    """How many methods the page lists for these entries before a filter is touched (rows: every row of the board, which
    decides what the filters start without): the rows it lists, and of the several variants of one method of one paper
    (same split) only the best, so one row each. The same key as methodKey in site/display.js. This is the number on the
    card of a board."""
    off = default_off(rows, facets)
    return len({(plain(e.get("arxiv_id") or e.get("paper_url") or ""), plain(e.get("method")), e.get("split"))
                for e in entries if listed_by_default(e, off)})


def default_rows(out):
    """(rows, tops) of a board as its page starts: the rows of the variant it opens on, and of those the rows of the default split."""
    dv = out.get("default_variant")
    rows = [e for e in out["entries"] if dv is None or e.get("variant") == dv]     # a board with variants shows its first one
    return rows, [e for e in rows if e.get("split") == out.get("default_split")] or rows


def index_entry(out):
    rows, tops = default_rows(out)
    rv = reveal(out)
    top = min(tops, key=lambda e: e.get("rank", 1e9)) if tops else None
    dates = [e["date"] for e in rows if e.get("date")]
    pdef = next(m for m in out["metrics"] if m["id"] == out["primary_metric"])
    return {"id": out["id"], "dataset": out["dataset"], "family": out.get("family"), "task": out["task"], "area": out.get("area"),
            "description": out.get("description"), "primary_metric": out["primary_metric"],
            "metric": {"label": pdef["label"], "direction": pdef["direction"], "unit": pdef.get("unit")},
            "points": chart_points(rows, out["default_split"], out["primary_metric"]),
            "hidden": bool(out.get("hidden")), "informal": bool(out.get("informal")), "variants": [{"id": v["id"], "label": v["label"]} for v in out.get("variants", [])] or None,
            "entries": listed_count(tops, rows, out.get("facets")), "sources": sorted(out["sources"]),
            "paper_count": rv["paper_count"], "revealed": rv["revealed"],
            "newest": max(dates) if dates else None,
            "top": {"method": top["method"], "value": top["values"][out["primary_metric"]]["v"],
                    "decimals": next(m.get("decimals", 3) for m in out["metrics"] if m["id"] == out["primary_metric"])} if top else None,
            "with_mismatch": out["coverage"]["with_mismatch"]}


def build_union(bench):
    """A board made of the boards of one family, one per variant (the NAVSIM v2 navtest and navhard splits): its rows are
    the rows of the member boards, built before, each tagged with its variant and keeping its rank within the member.
    The page lets the visitor choose the variant. Returns None when no member has been built."""
    members, entries, sources = [], [], {}
    coverage = {"entries_before_cut": 0, "by_split": {}, "in_several_sources": 0, "with_mismatch": 0}
    first = None
    for m in bench["union_of"]:
        f = OUT / f"{m['board']}.json"
        if not f.exists():
            continue
        sub = json.loads(f.read_text(encoding="utf-8"))
        first = first or sub
        members.append({"id": m["variant"], "label": capfirst(m.get("label") or m["variant"]), "board": m["board"], "entries": len(sub["entries"])})
        entries += [dict(e, variant=m["variant"]) for e in sub["entries"]]
        for sid, sd in sub["sources"].items():
            cur = sources.setdefault(sid, dict(sd, entries=0))
            cur["entries"] += sd.get("entries", 0)
        c = sub["coverage"]
        coverage["entries_before_cut"] += c.get("entries_before_cut", 0)
        coverage["in_several_sources"] += c.get("in_several_sources", 0)
        coverage["with_mismatch"] += c.get("with_mismatch", 0)
        for split, n in c.get("by_split", {}).items():
            coverage["by_split"][split] = coverage["by_split"].get(split, 0) + n
    if not first:
        return None
    return {"id": bench["id"], "dataset": bench["dataset"], "family": bench.get("family"), "task": display_task(bench["task"]), "area": bench.get("area"),
            "hidden": False, "description": bench.get("description"), "primary_metric": first["primary_metric"],
            "default_sort": first["default_sort"], "default_split": first["default_split"], "default_variant": members[0]["id"],
            "variants": members, "metrics": first["metrics"], "default_metrics": first.get("default_metrics"), "filters": first["filters"],
            "facets": first["facets"], "presets": first.get("presets", []), "breakdowns": first.get("breakdowns", []), "sources": sources,
            "generated": first["generated"], "top_n": TOP_N, "coverage": coverage, "entries": entries}


LINKS_FILE = LB / "links.json"


def board_links(board_id):
    """[{label, url, title?}] for a board's description: the official homepage of the dataset or benchmark and the paper that
    introduces it (links.json, one entry per board; every board has at least one)."""
    try:
        entry = json.loads(LINKS_FILE.read_text(encoding="utf-8")).get(board_id) or {}
    except (OSError, ValueError):
        entry = {}
    links = []
    if entry.get("homepage"):
        links.append({"label": "Homepage", "url": entry["homepage"]})
    if entry.get("paper"):
        links.append({"label": "Paper", "url": entry["paper"], **({"title": entry["paper_title"]} if entry.get("paper_title") else {})})
    return links


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("ids", nargs="*")
    args = ap.parse_args()
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    atlas = load_atlas()
    OUT.mkdir(parents=True, exist_ok=True)
    for bench in sorted(cfg["benchmarks"], key=lambda b: "union_of" in b):         # boards made of other boards come last
        if args.ids and bench["id"] not in args.ids:
            continue
        out = build_union(bench) if "union_of" in bench else build_benchmark(bench, cfg, atlas)
        if out is None:
            print(bench["id"], "no raw data, skipped")
            continue
        out.update(reveal(out))
        out["links"] = board_links(bench["id"])
        rows = out.pop("paper_rows", None)
        if rows is not None:
            paper_results.PAPER_ROWS.mkdir(parents=True, exist_ok=True)
            (paper_results.PAPER_ROWS / f"{bench['id']}.json").write_text(json.dumps(rows, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        (OUT / f"{bench['id']}.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        print(bench["id"], "entries", len(out["entries"]), "papers", out["paper_count"], "" if out["revealed"] or out["hidden"] else f"(not revealed: needs {MIN_PAPERS})",
              "sources", sorted(out["sources"]), out["coverage"], flush=True)
    # The index has every benchmark that has a built file, in the order of the config; the overview shows those marked revealed.
    index, papers = [], set()
    for bench in cfg["benchmarks"]:
        f = OUT / f"{bench['id']}.json"
        if f.exists():
            built = json.loads(f.read_text(encoding="utf-8"))
            index.append(index_entry(built))
            if built.get("revealed"):
                papers |= paper_keys(built["entries"])      # the header counts each paper once, however many boards it is on
    if index:
        (OUT / "index.json").write_text(json.dumps({"benchmarks": index, "generated": datetime.now(timezone.utc).strftime("%Y-%m-%d"), "min_papers": MIN_PAPERS, "min_methods": MIN_METHODS,
                                                    "papers": len(papers), "areas": cfg.get("areas", []), "sources": cfg["sources"]}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    if not args.ids:                                     # the paper pages' "Benchmarks" panel (paper_results.py)
        n = paper_results.build_paper_results(OUT, lambda m, v: normalise_value(m, v, set()), is_placeholder_name, clean_name)
        print("paper results:", n, "papers")


if __name__ == "__main__":
    main()
