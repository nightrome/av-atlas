#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Which recent AV Atlas papers about a benchmark's dataset are missing from
Papers with Code, and which of them report results there?

For every AV Atlas paper since --since whose title or abstract names the
benchmark's dataset and that has an arXiv id, asks the Papers with Code API
(one request at a time) whether the paper is in its catalogue and which
benchmarks it has results on. Also notes whether the paper appears in the
benchmark's official leaderboard data already downloaded by
fetch_leaderboards.py. Writes data/leaderboards_raw/<benchmark>.pwc_coverage.json
and prints a summary.

Usage: python scripts/check_pwc_coverage.py nuscenes-detection [--since 2024]
"""
import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
CONFIG = BASE / "data" / "leaderboard_benchmarks.json"
RAW = BASE / "data" / "leaderboards_raw"
PAPERS = BASE / "data" / "papers_full.json"
API = "https://paperswithcode.co/api/v1/papers/"
HEADERS = {"User-Agent": "av-atlas-leaderboards (reads public leaderboard data, one request at a time)"}
ARXIV = re.compile(r"arxiv\.org/(?:abs|pdf)/(\d{4}\.\d{4,5})", re.I)


def get(arxiv_id):
    delay = 5.0
    for attempt in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(f"{API}{arxiv_id}", headers=HEADERS), timeout=60) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if e.code in (429, 500, 502, 503, 504) and attempt < 3:
                retry = (e.headers or {}).get("Retry-After") or ""
                time.sleep(float(retry) if retry.isdigit() else delay)
                delay *= 2
                continue
            raise
        except (urllib.error.URLError, TimeoutError):
            if attempt == 3:
                raise
            time.sleep(delay)
            delay *= 2


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("benchmark")
    ap.add_argument("--since", type=int, default=2024)
    args = ap.parse_args()
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    bench = next(b for b in cfg["benchmarks"] if b["id"] == args.benchmark)
    ds = bench["dataset"].lower()
    official = set()
    path = RAW / f"{bench['id']}.nuscenes_org.json"
    if path.exists():
        for e in json.loads(path.read_text(encoding="utf-8")):
            m = ARXIV.search(((e.get("meta") or {}).get("submit_meta") or {}).get("publication_url") or "")
            if m:
                official.add(m.group(1))
    papers = []
    for p in json.loads(PAPERS.read_text(encoding="utf-8")):
        if p.get("av_relevance") == "non-AV" or (p.get("year") or 0) < args.since:
            continue
        m = ARXIV.search(p.get("arxiv_url") or "")
        if m and ds in ((p.get("abstract") or "") + " " + p["title"]).lower():
            papers.append((p, m.group(1)))
    print(f"{len(papers)} papers since {args.since} name {bench['dataset']} and have an arXiv id", flush=True)
    out = []
    for i, (p, aid) in enumerate(papers, 1):
        info = get(aid)
        time.sleep(1.0)
        rec = {"arxiv_id": aid, "title": p["title"], "year": p["year"], "on_official": aid in official, "in_pwc": info is not None}
        if info is not None:
            rec["pwc_benchmarks"] = [b if isinstance(b, str) else (b.get("name") or b.get("dataset_name") or json.dumps(b))[:60]
                                     for b in (info.get("evaluated_benchmarks") or [])][:12]
            rec["has_results"] = bool(info.get("evaluated_benchmarks"))
        out.append(rec)
        if i % 50 == 0:
            print(f"  {i}/{len(papers)}", flush=True)
    (RAW / f"{bench['id']}.pwc_coverage.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    n = len(out)
    in_pwc = sum(r["in_pwc"] for r in out)
    with_res = sum(bool(r.get("has_results")) for r in out)
    off = sum(r["on_official"] for r in out)
    print(f"in the Papers with Code catalogue: {in_pwc}/{n}; with any benchmark results: {with_res}/{n}; on the official leaderboard: {off}/{n}")
    print(f"missing from Papers with Code but on the official leaderboard: {sum(1 for r in out if not r['in_pwc'] and r['on_official'])}")


if __name__ == "__main__":
    sys.exit(main())
