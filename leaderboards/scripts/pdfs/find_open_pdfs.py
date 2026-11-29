#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Looks up a free, legal PDF for AV papers that have no arXiv link, using
Semantic Scholar's "open access PDF" field. That field points at copies the
authors put in a repository (arXiv, a university repository, HAL, ...), which
is the only way to reach papers from IEEE venues (ITSC, IV, T-ITS, ICRA, IROS,
RA-L, ...) without the publisher's paywalled copy. IEEE Xplore itself is never
contacted.

Result file: leaderboards/data/pdfs/oa_links.json, one entry per paper (same key as
fetch_pdfs.py):
  {"found": true/false, "url": ..., "arxiv_id": ..., "status": "GREEN", "via": "semanticscholar",
   "checked": "2026-11-29"}
Papers already checked are skipped, so the script can be stopped and resumed.

Usage: python leaderboards/scripts/pdfs/find_open_pdfs.py [--limit N] [--venues ITSC,IV,...]
"""
import argparse
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_citation_graph import normalize_title  # noqa: E402
from fetch_common import S2Auth  # noqa: E402
from fetch_pdfs import file_name  # noqa: E402

LB = Path(__file__).resolve().parents[2]
BASE = LB.parent
PAPERS = BASE / "data" / "papers_full.json"
OUT = LB / "data" / "pdfs" / "oa_links.json"
API = "https://api.semanticscholar.org/graph/v1/paper/search/match"
HEADERS = {"User-Agent": "av-atlas-oa-lookup (research corpus, polite crawler)"}
FIELDS = "title,year,externalIds,openAccessPdf"
TODAY = datetime.now(timezone.utc).strftime("%Y-%m-%d")
# Venues fetch_pdfs.py already handles through their own open site.
SKIP_VENUES = {"CVPR", "ICCV", "WACV", "NeurIPS"}
MAX_CONSECUTIVE_ERRORS = 20


def lookup(title, auth):
    """One title-match request. Returns the best match dict, None for no match."""
    url = f"{API}?{urllib.parse.urlencode({'query': title, 'fields': FIELDS})}"
    delay = 5.0
    for attempt in range(6):
        req = urllib.request.Request(url, headers={**HEADERS, **auth.headers()})
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                data = json.loads(resp.read().decode("utf-8")).get("data") or []
            return data[0] if data else None
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if e.code == 403 and auth.handle_forbidden(e):
                continue
            if e.code in (429, 403, 500, 502, 503, 504):
                time.sleep(delay)
                delay = min(delay * 2, 120)
                continue
            raise
        except (ConnectionError, TimeoutError, urllib.error.URLError):
            time.sleep(delay)
            delay = min(delay * 2, 120)
        finally:
            time.sleep(auth.delay)
    raise RuntimeError("Semantic Scholar kept failing")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--venues", default="", help="comma separated; default: every venue not handled elsewhere")
    args = ap.parse_args()
    only = {v for v in args.venues.split(",") if v}

    papers = [p for p in json.loads(PAPERS.read_text(encoding="utf-8"))
              if p.get("av_relevance") != "non-AV" and not p.get("arxiv_url") and p["venue"] not in SKIP_VENUES
              and (not only or p["venue"] in only)]
    results = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    todo = [p for p in papers if file_name(p) not in results]
    if args.limit:
        todo = todo[: args.limit]
    print(f"{len(papers)} candidate papers, {len(results)} already checked, {len(todo)} to look up", flush=True)

    auth = S2Auth.from_env(BASE / ".env", log=lambda m: print(m, flush=True))
    errors = 0
    found = 0
    for i, p in enumerate(todo, 1):
        try:
            hit = lookup(p["title"], auth)
            errors = 0
        except Exception as exc:
            errors += 1
            print(f"  lookup failed: {str(exc)[:100]}", flush=True)
            if errors >= MAX_CONSECUTIVE_ERRORS:
                print("too many errors in a row, stopping", flush=True)
                break
            continue
        entry = {"found": False, "via": "semanticscholar", "checked": TODAY}
        if hit and normalize_title(hit.get("title")) == normalize_title(p["title"]):
            oa = hit.get("openAccessPdf") or {}
            arxiv = (hit.get("externalIds") or {}).get("ArXiv")
            if oa.get("url") or arxiv:
                entry.update(found=True, url=oa.get("url"), status=oa.get("status"), arxiv_id=arxiv)
                found += 1
        results[file_name(p)] = entry
        if i % 50 == 0:
            OUT.write_text(json.dumps(results, ensure_ascii=False), encoding="utf-8")
            print(f"{i}/{len(todo)} looked up, {found} with a free PDF", flush=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(results, ensure_ascii=False), encoding="utf-8")
    print(f"done: {found} free PDFs found in this run", flush=True)


if __name__ == "__main__":
    main()
