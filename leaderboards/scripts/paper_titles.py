#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Finds the paper behind a leaderboard entry that has no paper title, so the row can link to the paper's page and its
paper-level facts (inputs, supervision, ...) can be read from it.

Where an entry has no title it may still have something to start from, tried in this order:
  1. an arXiv id (or an arXiv link): the title comes from the arXiv API;
  2. a link to the paper on another site (CVF, PMLR, MDPI, ...): the title is in the page's own meta tags;
  3. a code repository: a model is shown the start of its README and names the paper it belongs to. The title it
     gives has to occur in the README word for word; an arXiv link in the README is taken as it stands and gives the
     canonical title.
A page that shows nothing without scripts (IEEE Xplore) stays unresolved and is listed, so a title can be added by hand.

Results are cached per link in leaderboards/data/paper_titles.json, so a rerun costs nothing. build.py reads the cache
(fill_missing_papers) and never fetches or calls a model.

Usage:
  python leaderboards/scripts/paper_titles.py [--boards ID ...] [--max-calls 60] [--dry-run] [--retry]
  python leaderboards/scripts/paper_titles.py --add URL "Title" [--arxiv ID]     # a title found by hand
"""
import argparse
import json
import re
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urlparse

HERE = Path(__file__).resolve().parent
LB = HERE.parent
DATA = LB / "data"
CACHE = DATA / "paper_titles.json"
UA = {"User-Agent": "Mozilla/5.0 (compatible; av-atlas-leaderboards)"}
ARXIV_RE = re.compile(r"arxiv\.org/(?:abs|pdf)/(\d{4}\.\d{4,5})", re.I)
README_CHARS = 3500
MIN_TITLE = 12                 # characters; a shorter "title" is not one


def norm(text):
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def arxiv_of(url):
    m = ARXIV_RE.search(url or "")
    return m.group(1) if m else None


def repo_of(url):
    """owner/repo of a GitHub link, else None."""
    try:
        u = urlparse(url or "")
    except ValueError:
        return None
    if u.netloc.lower() not in ("github.com", "www.github.com"):
        return None
    parts = [p for p in u.path.split("/") if p]
    return "/".join(parts[:2]) if len(parts) >= 2 else None


def fetch(url, timeout=30):
    try:
        return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout).read().decode("utf-8", "replace")
    except Exception:
        return ""


# --- the three sources -----------------------------------------------------------------------

def arxiv_titles(ids):
    """{arXiv id: title} from the arXiv API (one request for all)."""
    ids = sorted(set(ids))
    if not ids:
        return {}
    xml = fetch("https://export.arxiv.org/api/query?max_results=%d&id_list=%s" % (len(ids), ",".join(ids)), timeout=60)
    out = {}
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return out
    ns = {"a": "http://www.w3.org/2005/Atom"}
    for ent in root.findall("a:entry", ns):
        link = (ent.findtext("a:id", "", ns) or "")
        title = re.sub(r"\s+", " ", ent.findtext("a:title", "", ns) or "").strip()
        m = re.search(r"/abs/(\d{4}\.\d{4,5})", link)
        if m and title and title.lower() != "error":
            out[m.group(1)] = title
    return out


def page_title(html):
    """The title a paper page states in its meta tags, else None (an empty or script-only page has none)."""
    for pat in (r'<meta[^>]+name=["\']citation_title["\'][^>]+content=["\']([^"\']+)["\']',
                r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+name=["\']citation_title["\']',
                r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\']([^"\']+)["\']'):
        m = re.search(pat, html or "", re.I)
        if m and len(m.group(1).strip()) >= MIN_TITLE:
            return re.sub(r"\s+", " ", m.group(1)).strip()
    m = re.search(r"<title>([^<]+)</title>", html or "", re.I)
    if m and len(m.group(1).strip()) >= MIN_TITLE and "ieee xplore" not in m.group(1).lower():
        return re.sub(r"\s+", " ", m.group(1)).strip()
    return None


def readme_text(repo):
    for name in ("README.md", "readme.md", "README.MD", "README.rst", "README"):
        t = fetch("https://raw.githubusercontent.com/%s/HEAD/%s" % (repo, name))
        if t.strip():
            return t
    return ""


def readme_prompt(repo, text):
    return ("This is the start of the README of the code repository %s.\n"
            "Which research paper does the repository accompany (the paper that proposes the method)? Reply with JSON only: "
            '{"title": "<the paper\'s title, copied exactly from the README>"}. If the README names no paper, reply '
            '{"title": null}.\n\nREADME:\n%s' % (repo, text[:README_CHARS]))


def title_from_readme(repo, text, ask):
    """(title, arxiv id, why) for a README; the title is only accepted when it occurs in the README word for word."""
    arx = ARXIV_RE.search(text)
    obj, usage = ask(readme_prompt(repo, text), model="haiku", tag="title:" + repo)
    title = str((obj or {}).get("title") or "").strip() if isinstance(obj, dict) else ""
    if title and len(title) >= MIN_TITLE and norm(title) in norm(text):
        return title, (arx.group(1) if arx else None), ""
    if arx:                                        # no title the model could quote, but the README links the paper
        return None, arx.group(1), ""
    return None, None, "no paper named in the README" if isinstance(obj, dict) else "no usable answer"


# --- cache -------------------------------------------------------------------------------------

def load_cache():
    try:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_cache(cache):
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")


def urls_of(entry):
    """The links an entry can be found by in the cache."""
    return [u for u in (entry.get("arxiv_id") and "arxiv:" + entry["arxiv_id"], entry.get("paper_url"), entry.get("code_url")) if u]


def lacks_title(entry):
    return not entry.get("paper_title") and bool(urls_of(entry))


def fill_missing_papers(per_source, cache=None):
    """Gives every entry without a paper title the title (and arXiv id) found for one of its links. In place; returns the count."""
    cache = load_cache() if cache is None else cache
    filled = 0
    for rows in per_source.values():
        for e in rows:
            if e.get("paper_title") and e.get("arxiv_id"):
                continue
            rec = next((cache[u] for u in urls_of(e) if u in cache and (cache[u].get("title") or cache[u].get("arxiv_id"))), None)
            if not rec:
                continue
            if rec.get("title") and not e.get("paper_title"):
                e["paper_title"] = rec["title"]
                filled += 1
            if rec.get("arxiv_id") and not e.get("arxiv_id"):
                e["arxiv_id"] = rec["arxiv_id"]
            if not e.get("paper_url") and rec.get("arxiv_id"):
                e["paper_url"] = "https://arxiv.org/abs/" + rec["arxiv_id"]
    return filled


# --- the run -----------------------------------------------------------------------------------

def collect(boards=None):
    """{link: entry} for every entry of the chosen boards that has no title, keyed by all of its links."""
    sys.path.insert(0, str(HERE))
    import build
    cfg = json.loads(build.CONFIG.read_text(encoding="utf-8"))
    out = {}
    for bench in cfg["benchmarks"]:
        if boards and bench["id"] not in boards:
            continue
        per_source, _, _ = build.load_sources(bench, cfg)
        for rows in per_source.values():
            for e in rows:
                if lacks_title(e):
                    out.setdefault(urls_of(e)[0], e)
    return out


def resolve(entries, cache, ask, max_calls, retry=False, dry=False):
    """Fills `cache` for the entries; returns (resolved, unresolved link list)."""
    todo = {}
    for first, e in entries.items():
        links = urls_of(e)
        if any(u in cache and (cache[u].get("title") or cache[u].get("arxiv_id")) for u in links):
            continue
        if not retry and all(u in cache for u in links):
            continue
        todo[first] = e
    print("%d entries without a title, %d to look up" % (len(entries), len(todo)))
    ids = {}
    for first, e in todo.items():
        aid = e.get("arxiv_id") or arxiv_of(e.get("paper_url"))
        if aid:
            ids[first] = aid
    titles = {} if dry else arxiv_titles(ids.values())
    calls, resolved, unresolved = 0, 0, []
    for first, e in todo.items():
        links = urls_of(e)
        rec = None
        if first in ids and ids[first] in titles:
            rec = {"title": titles[ids[first]], "arxiv_id": ids[first], "via": "arXiv"}
        elif e.get("paper_url") and not arxiv_of(e["paper_url"]) and not dry:
            t = page_title(fetch(e["paper_url"]))
            if t:
                rec = {"title": t, "arxiv_id": None, "via": "paper page"}
        repo = repo_of(e.get("code_url"))
        if rec is None and repo and not dry and calls < max_calls:
            text = readme_text(repo)
            if text:
                calls += 1
                title, aid, why = title_from_readme(repo, text, ask)
                if aid and not title:
                    title = arxiv_titles([aid]).get(aid)
                elif aid:
                    title = arxiv_titles([aid]).get(aid) or title
                if title or aid:
                    rec = {"title": title, "arxiv_id": aid, "via": "README of " + repo}
        if dry:
            print("  would look up:", e.get("name") or e.get("method"), "|", e.get("paper_url") or "-", "|", e.get("code_url") or "-")
            continue
        stamp = time.strftime("%Y-%m-%d")
        for u in links:
            cache[u] = dict(rec or {"title": None, "why": "not found"}, date=stamp)
        if rec:
            resolved += 1
            print("  %s -> %s (%s)" % (e.get("name") or e.get("method"), rec.get("title") or rec.get("arxiv_id"), rec["via"]))
        else:
            unresolved.append((e.get("name") or e.get("method"), e.get("paper_url") or e.get("code_url")))
    return resolved, unresolved


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--boards", nargs="*")
    ap.add_argument("--max-calls", type=int, default=60)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--retry", action="store_true", help="look again at links that found nothing before")
    ap.add_argument("--add", nargs=2, metavar=("URL", "TITLE"), help="record a title found by hand")
    ap.add_argument("--arxiv", help="with --add: the arXiv id")
    args = ap.parse_args()
    cache = load_cache()
    if args.add:
        cache[args.add[0]] = {"title": args.add[1], "arxiv_id": args.arxiv, "via": "by hand", "date": time.strftime("%Y-%m-%d")}
        save_cache(cache)
        print("saved", args.add[0])
        return
    sys.path.insert(0, str(HERE))
    import llm
    entries = collect(args.boards)
    resolved, unresolved = resolve(entries, cache, llm.ask_json, args.max_calls, args.retry, args.dry_run)
    if not args.dry_run:
        save_cache(cache)
    print("%d resolved, %d not found" % (resolved, len(unresolved)))
    for name, link in unresolved:
        print("  not found:", name, "|", link)


if __name__ == "__main__":
    main()
