#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Downloads the raw leaderboard data every benchmark in leaderboards/benchmarks.json
points at, into leaderboards/data/raw/ (not tracked).

  nuScenes.org   one public JSON file per task, the same file the site's own
                 "Export as JSON" button serves (robots.txt allows it).
  Papers with Code   the public read-only API of paperswithcode.co, which asks
                 for sequential requests and caching. This script sends one
                 request at a time with a pause and follows the Retry-After
                 header if it is rate limited.

Usage:
  python leaderboards/scripts/fetch.py              # every benchmark
  python leaderboards/scripts/fetch.py nuscenes-detection
"""
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

LB = Path(__file__).resolve().parent.parent
CONFIG = LB / "benchmarks.json"
RAW = LB / "data" / "raw"
HEADERS = {"User-Agent": "av-atlas-leaderboards (reads public leaderboard data, one request at a time)"}
PWC_API = "https://paperswithcode.co/api/v1"
PAUSE = 2.0


def get(url, tries=4):
    delay = 5.0
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=120) as resp:
                return resp.read()
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < tries - 1:
                retry = (e.headers or {}).get("Retry-After") or ""
                time.sleep(float(retry) if retry.isdigit() else delay)
                delay *= 2
                continue
            if e.code >= 500 and attempt < tries - 1:
                time.sleep(delay)
                delay *= 2
                continue
            raise
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if attempt == tries - 1:
                raise
            time.sleep(delay)
            delay *= 2
    raise RuntimeError("unreachable")


def fetch_nuscenes_org(bench, spec):
    raw = get(spec["url"])
    data = json.loads(raw.decode("utf-8"))
    (RAW / f"{bench['id']}.nuscenes_org.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    print(f"  nuscenes_org: {len(data)} entries", flush=True)


def pwc_rows(dataset_id, task_id):
    rows, page = [], 1
    while True:
        url = (f"{PWC_API}/evaluations/?dataset_id={dataset_id}&task_id={task_id}"
               f"&ordering=best_rank&page_size=100&page={page}")
        data = json.loads(get(url).decode("utf-8"))
        rows.extend(data.get("results") or [])
        time.sleep(PAUSE)
        if not data.get("next_page"):
            break
        page = data["next_page"]
    return rows


def fetch_pwc(bench, spec):
    """One Papers with Code dataset, or several that are splits of one benchmark ("datasets": [{"dataset_id", "default_split"}]):
    every row of the latter carries the split of the dataset it came from in "_split"."""
    if spec.get("datasets"):
        rows = []
        for item in spec["datasets"]:
            got = pwc_rows(item["dataset_id"], spec["task_id"])
            rows.extend(dict(r, _split=item.get("default_split"), _dataset_id=item["dataset_id"]) for r in got)
        out = {"datasets": spec["datasets"], "task_id": spec["task_id"], "results": rows}
    else:
        rows = pwc_rows(spec["dataset_id"], spec["task_id"])
        out = {"dataset_id": spec["dataset_id"], "task_id": spec["task_id"], "results": rows}
    (RAW / f"{bench['id']}.pwc.json").write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    print(f"  pwc: {len(rows)} evaluations", flush=True)


def fetch_sceneflow_av2(bench, spec):
    """The AV2 scene flow leaderboard is a public HTML page; parse it into rows."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import sceneflow_av2
    rows = sceneflow_av2.parse(get(spec["url"]).decode("utf-8", "replace"))
    if not rows:
        raise RuntimeError("no rows found on the page")
    (RAW / f"{bench['id']}.sceneflow_av2.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    print(f"  sceneflow_av2: {len(rows)} entries", flush=True)


def main():
    wanted = set(sys.argv[1:])
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    RAW.mkdir(parents=True, exist_ok=True)
    for bench in cfg["benchmarks"]:
        if wanted and bench["id"] not in wanted:
            continue
        print(bench["id"], flush=True)
        for name, spec in bench["sources"].items():
            try:
                if name == "nuscenes_org":
                    fetch_nuscenes_org(bench, spec)
                elif name == "pwc":
                    fetch_pwc(bench, spec)
                elif name == "sceneflow_av2":
                    fetch_sceneflow_av2(bench, spec)
                else:
                    print(f"  unknown source {name}, skipped")
            except Exception as exc:
                print(f"  {name} failed: {exc}", flush=True)
            time.sleep(PAUSE)


if __name__ == "__main__":
    main()
