#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Downloads the open-access PDF of every AV paper we can find a legal link for,
into a private folder (never published, never committed), and records where
each file came from in leaderboards/data/pdfs/sources.jsonl.

One line per paper in that file ("the source list"): title, venue, year, the
exact URL the PDF was fetched from, which source that was (cvf / arxiv /
local-cache), the file's SHA-256, its size, the date, and the status.
Re-running skips papers that already have an "ok" line, so the job can be
stopped and resumed at any time.

Sources, in order of preference:
  1. CVF open access (CVPR / ICCV / WACV): link taken from the venue listing.
  2. arXiv, for any paper with an arxiv_url. arXiv's robots.txt asks for a
     15 second pause between requests, so that host is throttled to one
     request per 15 s (about 4 per minute). CVF is throttled to one per second.
  3. NeurIPS proceedings (proceedings.neurips.cc), link built from the venue listing.
  4. Free copies found by find_open_pdfs.py (leaderboards/data/pdfs/oa_links.json): arXiv ones go to the
     arXiv queue, anything else (university repositories etc.) is fetched with a 4 s pause.
  5. A file already in data/pdfs_cvf (copied, not re-downloaded).

Usage:
  python leaderboards/scripts/pdfs/fetch_pdfs.py --dest D:/some/private/folder [--limit N] [--max-minutes M]
"""
import argparse
import hashlib
import json
import re
import shutil
import sys
import threading
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
from build_citation_graph import build_cvf_pdf_url_index, normalize_title  # noqa: E402

LB = Path(__file__).resolve().parents[2]
BASE = LB.parent
PAPERS = BASE / "data" / "papers_full.json"
SOURCES = LB / "data" / "pdfs" / "sources.jsonl"
LOCAL_CACHE = BASE / "data" / "pdfs_cvf"
HEADERS = {"User-Agent": "av-atlas-pdf-fetch (research corpus, polite crawler)"}
DELAY = {"arxiv": 15.0, "cvf": 1.0, "neurips": 1.0, "oa": 4.0}
MAX_BYTES = 150 * 1024 * 1024
MAX_CONSECUTIVE_FAILURES = 15
TODAY = datetime.now(timezone.utc).strftime("%Y-%m-%d")
ARXIV_ID_RE = re.compile(r"arxiv\.org/(?:abs|pdf)/([^?#\s]+?)(?:\.pdf)?(?:v\d+)?$", re.I)

write_lock = threading.Lock()


def arxiv_pdf_url(arxiv_url):
    m = ARXIV_ID_RE.search((arxiv_url or "").strip())
    return f"https://arxiv.org/pdf/{m.group(1)}" if m else None


def neurips_pdf_index():
    """normalized title -> PDF url, built from the NeurIPS listing paths."""
    index = {}
    for f in sorted((BASE / "data" / "venues").glob("neurips*.json")):
        for p in json.loads(f.read_text(encoding="utf-8")):
            path, key = p.get("path"), normalize_title(p.get("title"))
            if path and key and "/hash/" in path:
                pdf = path.replace("/hash/", "/file/").replace("-Abstract", "-Paper").replace(".html", ".pdf")
                index[key] = "https://proceedings.neurips.cc" + pdf
    return index


def file_name(paper):
    key = normalize_title(paper["title"])[:60]
    short = hashlib.sha1(f"{paper['title']}|{paper['venue']}|{paper['year']}".encode()).hexdigest()[:8]
    return f"{key}-{short}.pdf"


def load_done():
    done = set()
    if SOURCES.exists():
        for line in SOURCES.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("status") == "ok":
                done.add(r["key"])
    return done


def record(row):
    with write_lock:
        with open(SOURCES, "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def download(url, target):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = resp.read(MAX_BYTES + 1)
        final_url = resp.geturl()
    if len(data) > MAX_BYTES:
        raise ValueError("file too large")
    if not data.startswith(b"%PDF"):
        raise ValueError("not a PDF")
    tmp = target.with_suffix(".part")
    tmp.write_bytes(data)
    tmp.replace(target)
    return final_url, hashlib.sha256(data).hexdigest(), len(data)


def worker(source, jobs, dest, stats, deadline):
    fails = 0
    for paper, url in jobs:
        if deadline and time.time() > deadline:
            return
        key = file_name(paper)
        target = dest / str(paper["year"]) / key
        target.parent.mkdir(parents=True, exist_ok=True)
        row = {"key": key, "title": paper["title"], "venue": paper["venue"], "year": paper["year"],
               "source": source, "requested_url": url, "fetched": TODAY}
        try:
            for attempt in range(3):
                try:
                    final_url, sha, size = download(url, target)
                    break
                except Exception:
                    if attempt == 2:
                        raise
                    time.sleep(DELAY[source] * (attempt + 2))
            row.update(status="ok", final_url=final_url, sha256=sha, bytes=size, path=f"{paper['year']}/{key}")
            fails = 0
            stats[source] = stats.get(source, 0) + 1
        except Exception as exc:
            row.update(status="failed", error=str(exc)[:200])
            fails += 1
        record(row)
        if fails >= MAX_CONSECUTIVE_FAILURES:
            print(f"[{source}] {fails} failures in a row, stopping this source", flush=True)
            return
        time.sleep(DELAY[source])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dest", required=True, help="private folder for the PDFs (not inside the repo)")
    ap.add_argument("--max-minutes", type=float, default=0, help="stop starting new downloads after this long")
    ap.add_argument("--limit", type=int, default=0, help="only this many papers per source (testing)")
    args = ap.parse_args()
    dest = Path(args.dest)
    if BASE in dest.resolve().parents or dest.resolve() == BASE:
        sys.exit("refusing to store PDFs inside the repository")
    dest.mkdir(parents=True, exist_ok=True)
    SOURCES.parent.mkdir(parents=True, exist_ok=True)

    papers = [p for p in json.loads(PAPERS.read_text(encoding="utf-8")) if p.get("av_relevance") != "non-AV"]
    done = load_done()
    cvf_index = build_cvf_pdf_url_index()
    cache = {f.stem: f for f in LOCAL_CACHE.glob("*.pdf")} if LOCAL_CACHE.exists() else {}

    neurips_index = neurips_pdf_index()
    oa_file = LB / "data" / "pdfs" / "oa_links.json"
    oa_links = json.loads(oa_file.read_text(encoding="utf-8")) if oa_file.exists() else {}
    jobs = {"cvf": [], "neurips": [], "arxiv": [], "oa": []}
    adopted = 0
    for p in papers:
        key = file_name(p)
        if key in done:
            continue
        norm = normalize_title(p["title"])
        cached = cache.get(norm)
        cvf_url = cvf_index.get(norm) if p["venue"] in ("CVPR", "ICCV", "WACV") else None
        if cached is not None:
            target = dest / str(p["year"]) / key
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(cached, target)
            data = target.read_bytes()
            record({"key": key, "title": p["title"], "venue": p["venue"], "year": p["year"],
                    "source": "local-cache", "requested_url": cvf_url, "fetched": TODAY, "status": "ok",
                    "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data),
                    "path": f"{p['year']}/{key}"})
            adopted += 1
        elif cvf_url:
            jobs["cvf"].append((p, cvf_url))
        elif p["venue"] == "NeurIPS" and neurips_index.get(norm):
            jobs["neurips"].append((p, neurips_index[norm]))
        elif arxiv_pdf_url(p.get("arxiv_url")):
            jobs["arxiv"].append((p, arxiv_pdf_url(p["arxiv_url"])))
        elif oa_links.get(key, {}).get("found"):
            link = oa_links[key]
            if link.get("arxiv_id"):
                jobs["arxiv"].append((p, f"https://arxiv.org/pdf/{link['arxiv_id']}"))
            elif link.get("url") and "arxiv.org" in link["url"]:
                jobs["arxiv"].append((p, link["url"]))
            elif link.get("url"):
                jobs["oa"].append((p, link["url"]))
    for lst in jobs.values():
        lst.sort(key=lambda j: -(j[0].get("year") or 0))  # newest papers first
    if args.limit:
        jobs = {k: v[: args.limit] for k, v in jobs.items()}
    print(f"already done {len(done)}, adopted from local cache {adopted}, "
          f"to fetch: " + ", ".join(f"{k} {len(v)}" for k, v in jobs.items()), flush=True)

    stats = {}
    deadline = time.time() + args.max_minutes * 60 if args.max_minutes else 0
    threads = [threading.Thread(target=worker, args=(s, j, dest, stats, deadline)) for s, j in jobs.items() if j]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    print("fetched this run:", stats, flush=True)


if __name__ == "__main__":
    main()
