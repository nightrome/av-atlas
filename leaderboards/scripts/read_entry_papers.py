#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Finds the paper behind every entry of a built leaderboard, downloads its PDF (arXiv, 15 s apart,
source link saved in leaderboards/data/pdfs/sources.jsonl) and reads its tables with
extract_paper_results.read_paper. Unlike extract_paper_results.py this is driven by the leaderboard's
own entries, whatever the year, so older papers on the official board are read too.

Result rows are merged into leaderboards/data/raw/<benchmark>.paper.json (existing rows are kept).

Usage:
  python leaderboards/scripts/read_entry_papers.py nuscenes-detection --pdf-dir <folder> [--top 200] [--max-minutes 60]
"""
import argparse
import hashlib
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "pdfs"))
import extract_paper_results as ex  # noqa: E402
import fetch_pdfs as fp  # noqa: E402

BUILT = ex.LB / "data" / "built"
ARXIV_RE = re.compile(r"arxiv\.org/(?:abs|pdf)/(\d{4}\.\d{4,5})", re.I)


def targets(bench_id, top, extra=()):
    """One record per distinct paper behind the top entries: arxiv id, title, year, entry names.
    `extra` is a list of {"arxiv_id", "title"} for papers that belong to the board but whose
    methods are not (or no longer) on its official leaderboard."""
    built = json.loads((BUILT / f"{bench_id}.json").read_text(encoding="utf-8"))
    per_split, seen = {}, {}
    for x in extra:
        seen[x["arxiv_id"]] = {"arxiv_id": x["arxiv_id"], "names": [x["title"]], "title": x["title"]}
    for e in built["entries"]:
        per_split[e["split"]] = per_split.get(e["split"], 0) + 1
        if per_split[e["split"]] > top:
            continue
        aid = e.get("arxiv_id")
        if not aid:
            m = ARXIV_RE.search(e.get("paper_url") or "")
            aid = m.group(1) if m else None
        if not aid:
            continue
        t = seen.setdefault(aid, {"arxiv_id": aid, "names": [], "title": None})
        t["names"].append(e["method"])
        t["title"] = t["title"] or e.get("atlas_title") or e.get("paper_title")
    return list(seen.values())


def known_pdfs():
    out = {}
    if fp.SOURCES.exists():
        for line in fp.SOURCES.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            m = ARXIV_RE.search(r.get("requested_url") or "")
            if r.get("status") == "ok" and m:
                out[m.group(1)] = r["path"]
    return out


def fetch(t, dest, deadline):
    key = f"arxiv-{t['arxiv_id']}.pdf"
    target = dest / "leaderboard" / key
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        return str(target)
    if deadline and time.time() > deadline:
        return None
    url = f"https://arxiv.org/pdf/{t['arxiv_id']}"
    row = {"key": key, "title": t["title"] or t["names"][0], "venue": "leaderboard", "year": 2000 + int(t["arxiv_id"][:2]),
           "source": "arxiv", "requested_url": url, "fetched": fp.TODAY}
    try:
        final_url, sha, size = fp.download(url, target)
        row.update(status="ok", final_url=final_url, sha256=sha, bytes=size, path=f"leaderboard/{key}")
    except Exception as exc:
        row.update(status="failed", error=str(exc)[:200])
    fp.record(row)
    time.sleep(fp.DELAY["arxiv"])
    return str(target) if row["status"] == "ok" else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("benchmark")
    ap.add_argument("--pdf-dir", required=True)
    ap.add_argument("--top", type=int, default=200)
    ap.add_argument("--max-minutes", type=float, default=0)
    ap.add_argument("--workers", type=int, default=3)
    args = ap.parse_args()
    cfg = json.loads(ex.CONFIG.read_text(encoding="utf-8"))
    bench = next(b for b in cfg["benchmarks"] if b["id"] == args.benchmark)
    dest = Path(args.pdf_dir)
    if not dest.exists():
        raise SystemExit(f"{dest} is not reachable")
    deadline = time.time() + args.max_minutes * 60 if args.max_minutes else 0
    todo = targets(args.benchmark, args.top, bench.get("extra_papers", []))
    have = known_pdfs()
    print(f"{len(todo)} papers behind the top {args.top} entries; {sum(t['arxiv_id'] in have for t in todo)} already downloaded", flush=True)

    jobs = []
    for t in todo:
        if t["arxiv_id"] in have and (dest / have[t["arxiv_id"]]).exists():
            path = str(dest / have[t["arxiv_id"]])
        else:
            path = fetch(t, dest, deadline)
        if path:
            jobs.append((t, path))
    print(f"{len(jobs)} PDFs available; reading tables", flush=True)

    def work(job):
        t, path = job
        paper = {"title": t["title"] or t["names"][0], "year": 2000 + int(t["arxiv_id"][:2]),
                 "arxiv_url": "https://arxiv.org/abs/" + t["arxiv_id"]}
        try:
            return paper, ex.read_paper(bench, paper, path)
        except Exception as exc:
            print("  failed:", paper["title"][:60], str(exc)[:80], flush=True)
            return paper, None

    rows = []
    with ThreadPoolExecutor(args.workers) as pool:
        for i, (paper, result) in enumerate(pool.map(work, jobs), 1):
            if result:
                rows.extend(ex.to_entries(bench, paper, result))
            if i % 10 == 0:
                print(f"  {i}/{len(jobs)} papers, {len(rows)} rows", flush=True)

    out_file = ex.RAW / f"{bench['id']}.paper.json"
    old = json.loads(out_file.read_text(encoding="utf-8"))["entries"] if out_file.exists() else []
    new_ids = {r["arxiv_id"] for r in rows if r.get("arxiv_id")}
    merged = [r for r in old if r.get("arxiv_id") not in new_ids] + rows
    if rows or not old:
        out_file.write_text(json.dumps({"entries": merged}, ensure_ascii=False), encoding="utf-8")
    print(f"paper rows: {len(old)} before, {len(merged)} now ({len(rows)} from this run)", flush=True)


if __name__ == "__main__":
    main()
