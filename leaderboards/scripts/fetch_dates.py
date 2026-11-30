#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Looks up the exact first-release day (arXiv v1) of every paper behind the built leaderboards,
through the public arXiv API (export.arxiv.org, 50 ids per request, one request every 4 s).
Writes leaderboards/data/raw/arxiv_dates.json ({arxiv_id: "YYYY-MM-DD"}); build.py uses it for the
Date column. Ids already known are not asked again.

Usage: python leaderboards/scripts/fetch_dates.py   (run build.py before and after)
"""
import json
import re
import time
import urllib.request
from pathlib import Path

LB = Path(__file__).resolve().parent.parent
BUILT = LB / "data" / "built"
OUT = LB / "data" / "raw" / "arxiv_dates.json"
HEADERS = {"User-Agent": "av-atlas-leaderboards (research; polite, 1 request / 4 s)"}


def wanted():
    ids = set()
    for f in BUILT.glob("*.json"):
        if f.name == "index.json" or f.name.endswith(".curves.json"):
            continue
        try:
            for e in json.loads(f.read_text(encoding="utf-8")).get("entries", []):
                if e.get("arxiv_id"):
                    ids.add(e["arxiv_id"])
        except ValueError:
            pass
    return ids


def main():
    known = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    todo = sorted(wanted() - set(known))
    print(f"{len(known)} dates known, {len(todo)} to look up", flush=True)
    for i in range(0, len(todo), 50):
        batch = todo[i:i + 50]
        url = "https://export.arxiv.org/api/query?max_results=%d&id_list=%s" % (len(batch), ",".join(batch))
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=60) as r:
                xml = r.read().decode("utf-8", "replace")
        except Exception as exc:
            print("  request failed:", str(exc)[:100], flush=True)
            time.sleep(10)
            continue
        for entry in re.findall(r"<entry>(.*?)</entry>", xml, re.S):
            m = re.search(r"<id>https?://arxiv.org/abs/(\d{4}\.\d{4,5})(?:v\d+)?</id>", entry)
            d = re.search(r"<published>(\d{4}-\d{2}-\d{2})T", entry)
            if m and d:
                known[m.group(1)] = d.group(1)
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(known, indent=0), encoding="utf-8")
        print(f"  {min(i + 50, len(todo))}/{len(todo)}", flush=True)
        time.sleep(4)
    print(f"{len(known)} dates saved", flush=True)


if __name__ == "__main__":
    main()
