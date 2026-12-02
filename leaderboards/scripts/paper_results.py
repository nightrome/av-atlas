#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
The other direction of the leaderboards: for a paper, which benchmarks it reports results on, how it ranks there, whether
it is on a board's official leaderboard, and which methods it compares with.

Written to leaderboards/data/built/papers/shard-NN.json, {AV Atlas title: {"boards": [...]}}, in the same 64 title-hash
shards as the abstracts (so paper.html fetches one small file with fetchShardEntry). Built from
  - data/paper_rows/<board>.json: every ranked entry of a board that has an AV Atlas paper, also below the top-N cut of the
    board page (written by build.py),
  - the built boards (metric, official sources, how many rows a split has),
  - data/raw/<board>.compared.json: the other rows of the tables the reader accepted (compared_rows.py).
Called by build.py.

A board record:
  {"id", "dataset", "task", "metric": {"label", "direction", "decimals"}, "official": the board has an official leaderboard,
   "informal": results read from papers only,
   "own": [{"method", "setup", "split", "v", "rank", "of", "listed": on the official leaderboard, "variants": n}],   # best row per split
   "compared": {"split": [{"method", "v"}]}}                                                                         # best first
"""
import json
import re
import struct
from pathlib import Path

HERE = Path(__file__).resolve().parent
LB = HERE.parent
RAW = LB / "data" / "raw"
PAPER_ROWS = LB / "data" / "paper_rows"
SHARDS = 64
MAX_COMPARED = 30
SKIP = ("index.json",)


def shard_index(title, shards=SHARDS):
    """djb2 over UTF-16 code units, the same as shardIndex in site/filters.js and aggregate.py's shard_index()."""
    h = 5381
    for (unit,) in struct.iter_unpack("<H", title.encode("utf-16-le")):
        h = (h * 33 + unit) & 0xFFFFFFFF
    return h % shards


def plain(text):
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def better(direction, a, b):
    return a > b if direction == "higher" else a < b


def board_records(board, rows, compared, normalise, placeholder, clean):
    """{atlas title: record} for one board. `rows`: the compact rows build.py wrote (t, a, m, s, sp, v, r, src)."""
    pm_id = board["primary_metric"]
    metric = next(m for m in board["metrics"] if m["id"] == pm_id)
    direction = metric.get("direction", "higher")
    official_ids = {s for s, d in board["sources"].items() if d.get("kind") == "official"}
    sizes = (board.get("coverage") or {}).get("by_split") or {}
    by_title = {}
    for r in rows:
        by_title.setdefault(r["t"], []).append(r)
    out = {}
    for title, mine in by_title.items():
        own = []
        for split in sorted({r["sp"] for r in mine}):
            cand = [r for r in mine if r["sp"] == split]
            best = cand[0]
            for r in cand[1:]:
                if better(direction, r["v"], best["v"]):
                    best = r
            own.append({"method": best["m"], "setup": best.get("s"), "split": split, "v": best["v"], "rank": best.get("r"),
                        "of": sizes.get(split), "listed": any(s in official_ids for s in best["src"]), "variants": len(cand)})
        rec = {"id": board["id"], "dataset": board["dataset"], "task": board["task"], "official": bool(official_ids),
               "informal": bool(board.get("informal")),
               "metric": {"label": metric["label"], "direction": direction, "decimals": metric.get("decimals", 3)}, "own": own}
        arxiv = next((r["a"] for r in mine if r.get("a")), None)
        own_names = {plain(r["m"]) for r in mine}
        cmp = {}
        for c in compared.get(arxiv or "", []):
            v = c["values"].get(pm_id)
            nv = normalise(metric, v) if v is not None else None
            name = clean(c["method"])
            if nv is None or not name or placeholder(name) or plain(name) in own_names:
                continue
            cmp.setdefault(c["split"], {}).setdefault(plain(name), {"method": name, "v": nv})
        if cmp:
            rec["compared"] = {sp: sorted(d.values(), key=lambda x: -x["v"] if direction == "higher" else x["v"])[:MAX_COMPARED]
                               for sp, d in cmp.items()}
        out[title] = rec
    return out


def build_paper_results(out_dir, normalise, placeholder, clean):
    """Writes the shards from the built boards in out_dir; returns the number of papers."""
    papers = {}
    for f in sorted(out_dir.glob("*.json")):
        if f.name in SKIP or f.name.endswith(".curves.json"):
            continue
        board = json.loads(f.read_text(encoding="utf-8"))
        if not isinstance(board, dict) or "entries" not in board or board.get("variants"):     # a union repeats the entries of its parts
            continue
        if board.get("revealed") is False:                  # a board with too few papers is not shown yet, here either
            continue
        rf, cf = PAPER_ROWS / f"{board['id']}.json", RAW / f"{board['id']}.compared.json"
        if not rf.exists():
            continue
        rows = json.loads(rf.read_text(encoding="utf-8"))
        compared = json.loads(cf.read_text(encoding="utf-8")) if cf.exists() else {}
        for title, rec in board_records(board, rows, compared, normalise, placeholder, clean).items():
            papers.setdefault(title, {"boards": []})["boards"].append(rec)
    shards = {}
    for title, rec in papers.items():
        rec["boards"].sort(key=lambda b: (not b["official"], b["informal"], b["dataset"], b["task"]))
        shards.setdefault(shard_index(title), {})[title] = rec
    target = out_dir / "papers"
    target.mkdir(parents=True, exist_ok=True)
    for old in target.glob("shard-*.json"):
        old.unlink()
    for i in range(SHARDS):
        (target / f"shard-{i:02d}.json").write_text(json.dumps(shards.get(i, {}), ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return len(papers)
