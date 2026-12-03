#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Downloads the arXiv HTML version of every paper behind a leaderboard entry (arxiv.org/html/<id>).
The HTML has real table cells, captions and bold markup, which the table reader uses instead of
guessing a table layout from the PDF.

One request every few seconds, a plain client name, results cached on disk. Papers without an HTML
version are recorded in the index and skipped next time.

Usage:
  python leaderboards/scripts/fetch_html.py --out <folder> [--delay 5] [--limit N]
"""
import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

LB = Path(__file__).resolve().parent.parent
HEADERS = {"User-Agent": "av-atlas-html-fetch (research corpus, polite crawler)"}
PAPER_BOARDS_FIRST = ["nuscenes-detection", "nuscenes-tracking", "nuscenes-lidar-segmentation", "waymo-detection", "navsim-planning",
                      "nuscenes-planning", "occ3d-nuscenes", "semantickitti-segmentation", "cityscapes-segmentation",
                      "carla-leaderboard", "carla-longest6", "argoverse2-detection", "nuscenes-prediction", "nuscenes-panoptic",
                      "kitti-3d-detection"]
ARXIV_RE = re.compile(r"arxiv\.org/(?:abs|pdf)/(\d{4}\.\d{4,5})", re.I)


def wanted_ids():
    """arXiv ids behind the built entries, the boards that read papers first."""
    cfg = json.loads((LB / "benchmarks.json").read_text(encoding="utf-8"))["benchmarks"]
    order = {b: i for i, b in enumerate(PAPER_BOARDS_FIRST)}
    boards = sorted(cfg, key=lambda b: order.get(b["id"], 99))
    seen = {}
    for b in boards:
        for x in b.get("extra_papers", []):
            seen.setdefault(x["arxiv_id"], b["id"])
        path = LB / "data" / "built" / f"{b['id']}.json"
        if not path.exists():
            continue
        for e in json.loads(path.read_text(encoding="utf-8"))["entries"]:
            aid = e.get("arxiv_id")
            if not aid:
                m = ARXIV_RE.search(e.get("paper_url") or "")
                aid = m.group(1) if m else None
            if aid:
                seen.setdefault(aid, b["id"])
    return list(seen)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--delay", type=float, default=5.0)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--ids-file", default=None, help="fetch the arXiv ids listed in this file (one per line) instead of the papers behind the boards")
    ap.add_argument("--shard", default="0/1", help="i/n: this process takes every n-th paper, so n processes share the list")
    args = ap.parse_args()
    shard, shards = (int(x) for x in args.shard.split("/"))
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    index_file = out / "index.jsonl"
    done = {}
    if index_file.exists():
        for line in index_file.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(line)
                done[r["arxiv_id"]] = r
            except ValueError:
                pass
    ids = ([l.strip() for l in Path(args.ids_file).read_text(encoding="utf-8").splitlines() if l.strip()]
           if args.ids_file else wanted_ids())
    todo = [a for a in ids if a not in done or done[a].get("status") == "error"]
    todo = todo[shard::shards]
    if args.limit:
        todo = todo[:args.limit]
    print(f"{len(todo)} papers to fetch, {len(done)} already in the index", flush=True)
    for i, aid in enumerate(todo, 1):
        url = f"https://arxiv.org/html/{aid}"
        row = {"arxiv_id": aid, "url": url, "fetched": time.strftime("%Y-%m-%d")}
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=60) as resp:
                body = resp.read()
                row.update(status="ok", final_url=resp.geturl(), bytes=len(body))
            (out / f"{aid}.html").write_bytes(body)
        except urllib.error.HTTPError as exc:
            row.update(status="none" if exc.code in (403, 404) else "error", http=exc.code)
        except Exception as exc:
            row.update(status="error", error=str(exc)[:120])
        with index_file.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
        if i % 25 == 0:
            print(f"  {i}/{len(todo)}", flush=True)
        time.sleep(args.delay if row["status"] != "error" else args.delay * 4)
    print("done", flush=True)


if __name__ == "__main__":
    main()
