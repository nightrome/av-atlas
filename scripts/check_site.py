#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Checks that a site has every page and every file its pages load, either in a
built folder or live.

Which pages there should be comes from the sources, so a new page is covered
without touching this file: the pages build_public_site.py publishes
(PUBLISHED_HTML) at the root, and every page in leaderboards/site/ under
/leaderboards/. From those pages it follows each local src= and href= (scripts,
styles, images, links, downloads) and every link in nav.js, and it needs the
data files the pages fetch (stats.json, leaderboards/data/index.json, ...).
Anything missing is listed.

This exists because the leaderboards once vanished from the live site: the
monthly job builds on a runner that has none of the gitignored leaderboard
data, and nothing noticed that /leaderboards/ was gone.

Usage:
    python check_site.py public                       # a built or cloned folder
    python check_site.py --url https://nightrome.github.io/av-atlas/
    python check_site.py --url URL --wait-minutes 10   # Pages can lag a few minutes
Exits 1 and prints what is missing.
"""
import argparse
import posixpath
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
LEADERBOARD_SITE_DIR = BASE / "leaderboards" / "site"

# Generated files the pages fetch; no page names them in a src= or href=.
REQUIRED_FILES = (
    "stats.json",
    "about.json",
    "BUILD_INFO.json",
    "sitemap.xml",
    "leaderboards/data/index.json",
)

REF_RE = re.compile(r"""\b(?:src|href)\s*=\s*["']([^"']*)["']""", re.I)
NAV_RE = re.compile(r"""href:\s*'([^']+)'""")
NOT_LOCAL_RE = re.compile(r"^(?:[a-z][a-z0-9+.-]*:|//|/|#)", re.I)
USER_AGENT = "av-atlas site check"


def expected_pages(leaderboard_dir=LEADERBOARD_SITE_DIR):
    """Page paths relative to the site root, from the sources."""
    from build_public_site import PUBLISHED_HTML
    pages = list(PUBLISHED_HTML)
    pages += sorted(f"leaderboards/{p.name}" for p in Path(leaderboard_dir).glob("*.html"))
    return pages


def target_of(base_dir, ref):
    """The file a reference points at, relative to the site root; None for an external one, an
    anchor, a template placeholder or anything else that is not a plain relative path."""
    ref = ref.split("#")[0].split("?")[0].strip()
    if not ref or NOT_LOCAL_RE.match(ref) or "${" in ref or "__AV_ATLAS_VERSION__" in ref:
        return None
    path = posixpath.join(base_dir, ref)
    if ref.endswith("/"):
        path += "index.html"
    return posixpath.normpath(path)


def page_refs(html, page):
    """The files a page loads or links to, relative to the site root."""
    base_dir = posixpath.dirname(page)
    return {t for t in (target_of(base_dir, m.group(1)) for m in REF_RE.finditer(html)) if t}


def nav_refs(nav_js):
    return {t for t in (target_of("", m.group(1)) for m in NAV_RE.finditer(nav_js)) if t}


def check_tree(root, pages=None, required=None):
    """Problems (strings) in a built or cloned site folder; empty when it is whole."""
    root = Path(root)
    problems = []
    for page in (expected_pages() if pages is None else pages):
        if not (root / page).is_file():
            problems.append(f"page missing: {page}")
    for name in (REQUIRED_FILES if required is None else required):
        if not (root / name).is_file():
            problems.append(f"file missing: {name}")
    html_files = sorted(p.relative_to(root).as_posix()
                        for p in [*root.glob("*.html"), *root.glob("leaderboards/*.html")])
    for page in html_files:
        html = (root / page).read_text(encoding="utf-8", errors="replace")
        for ref in sorted(page_refs(html, page)):
            if not (root / ref).is_file():
                problems.append(f"{page} loads {ref}, which is missing")
    nav = root / "nav.js"
    if nav.is_file():
        for ref in sorted(nav_refs(nav.read_text(encoding="utf-8", errors="replace"))):
            if not (root / ref).is_file():
                problems.append(f"nav.js links to {ref}, which is missing")
    return problems


def http(url, method="GET", timeout=60):
    """(status, body) -- body is empty for HEAD. Network errors give status 0."""
    req = urllib.request.Request(url, method=method, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, (resp.read() if method == "GET" else b"")
    except urllib.error.HTTPError as e:
        return e.code, b""
    except (urllib.error.URLError, TimeoutError, OSError):
        return 0, b""


def check_live_once(base_url, pages=None, required=None, fetch=http):
    """Problems on the live site right now: every page answers 200 and everything it loads exists."""
    base = base_url.rstrip("/") + "/"
    problems, seen = [], {}

    def status_of(rel, method):
        key = (rel, method)
        if key not in seen:
            seen[key] = fetch(urllib.parse.urljoin(base, urllib.parse.quote(rel)), method)
        return seen[key]

    refs = set(REQUIRED_FILES if required is None else required)
    for page in (expected_pages() if pages is None else pages):
        code, body = status_of(page, "GET")
        if code != 200:
            problems.append(f"page {page} answers {code}")
            continue
        refs |= page_refs(body.decode("utf-8", errors="replace"), page)
    code, body = status_of("nav.js", "GET")
    if code == 200:
        refs |= nav_refs(body.decode("utf-8", errors="replace"))
    for ref in sorted(refs):
        if (ref, "GET") in seen and seen[(ref, "GET")][0] != 200:
            continue  # already reported as a page
        code, _ = status_of(ref, "HEAD")
        if code != 200:
            problems.append(f"{ref} answers {code}")
    return problems


def check_live(base_url, wait_minutes=0, pages=None, required=None, fetch=http,
               sleep=time.sleep, clock=time.monotonic, pause=30):
    """check_live_once, tried again every `pause` seconds for up to wait_minutes: a page that was
    published a minute ago can still answer 404 from GitHub Pages' cache."""
    deadline = clock() + wait_minutes * 60
    while True:
        problems = check_live_once(base_url, pages, required, fetch)
        if not problems or clock() + pause > deadline:
            return problems
        print(f"  {len(problems)} problem(s), looking again in {pause} s: {problems[0]}", flush=True)
        sleep(pause)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", nargs="?", help="a built or cloned site folder")
    ap.add_argument("--url", help="the live site, e.g. https://nightrome.github.io/av-atlas/")
    ap.add_argument("--wait-minutes", type=float, default=0, help="with --url: keep looking this long")
    args = ap.parse_args(argv)
    if bool(args.folder) == bool(args.url):
        ap.error("give a folder or --url")
    problems = check_live(args.url, args.wait_minutes) if args.url else check_tree(args.folder)
    where = args.url or args.folder
    if problems:
        print(f"{where} has {len(problems)} problem(s):\n  " + "\n  ".join(problems))
        return 1
    print(f"{where}: every page and the files it loads are there.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
