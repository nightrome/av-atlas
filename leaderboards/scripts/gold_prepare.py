#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Gold labels for the paper reading: sample papers, write the per-paper work files the annotators read,
and check the labels they write.

  sample    draw development and test (paper, benchmark) pairs; papers never appear in both sets
  prepare   write leaderboards/gold/work/<set>/<arxiv>__<board>.md for every drawn pair
  validate  check label files (schema, every value is really printed in the cited cell)

The development labels are used to build the extractor; the test labels are only used once, at the end.
"""
import argparse
import hashlib
import json
import math
import random
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import html_tables as ht  # noqa: E402

LB = HERE.parent
GOLD = LB / "gold"
HTML_DIR = Path("C:/Users/hcaesar/av-atlas-pdfs/html")
TABLE_CACHE = LB / "data" / "tables"
BOARDS = ["nuscenes-detection", "nuscenes-tracking", "nuscenes-lidar-segmentation", "waymo-detection", "navsim-planning",
          "nuscenes-planning", "occ3d-nuscenes", "semantickitti-segmentation", "cityscapes-segmentation",
          "carla-leaderboard", "carla-longest6", "argoverse2-detection", "nuscenes-prediction", "nuscenes-panoptic",
          "sceneflow-av2", "sceneflow-waymo", "sceneflow-nuscenes"]
N_DEV, N_TEST = 40, 60
SEED = 20261130
ARXIV_RE = re.compile(r"arxiv\.org/(?:abs|pdf)/(\d{4}\.\d{4,5})", re.I)


def config(set_name=None):
    """The boards from benchmarks.json. With the name of a gold set, each board lists only the metrics it had
    when that set was labelled (gold/metric_ids.json): boards gain metrics over time, and a set must not
    score a metric nobody labelled."""
    cfg = {b["id"]: b for b in json.loads((LB / "benchmarks.json").read_text(encoding="utf-8"))["benchmarks"]}
    snap_file = GOLD / "metric_ids.json"
    snap = json.loads(snap_file.read_text(encoding="utf-8")) if snap_file.exists() else {}
    for bid, ids in (snap.get(set_name) or {}).items():
        if bid in cfg:
            cfg[bid] = dict(cfg[bid], metrics=[m for m in cfg[bid]["metrics"] if m["id"] in set(ids)])
    return cfg


def html_ok():
    ok = set()
    index = HTML_DIR / "index.jsonl"
    if index.exists():
        for line in index.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("status") == "ok" and (HTML_DIR / f"{r['arxiv_id']}.html").exists():
                ok.add(r["arxiv_id"])
    return ok


def paper_tables(arxiv_id):
    """Parsed tables of one paper, cached as JSON."""
    cache = TABLE_CACHE / f"{arxiv_id}.json"
    if cache.exists():
        return json.loads(cache.read_text(encoding="utf-8"))
    paper = ht.parse_paper((HTML_DIR / f"{arxiv_id}.html").read_text(encoding="utf-8", errors="replace"))
    TABLE_CACHE.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(paper, ensure_ascii=False), encoding="utf-8")
    return paper


def pair_universe(cfg, ok):
    pairs = []
    for bid in BOARDS:
        b = cfg[bid]
        seen = {x["arxiv_id"] for x in b.get("extra_papers", [])}
        path = LB / "data" / "built" / f"{bid}.json"
        for e in json.loads(path.read_text(encoding="utf-8"))["entries"]:
            aid = e.get("arxiv_id")
            if not aid:
                m = ARXIV_RE.search(e.get("paper_url") or "")
                aid = m.group(1) if m else None
            if aid:
                seen.add(aid)
        pairs += [(a, bid) for a in sorted(seen) if a in ok]
    return pairs


def in_dev(arxiv_id):
    return int(hashlib.sha1(("av-atlas-gold|" + arxiv_id).encode()).hexdigest(), 16) % 5 < 2


def draw(pool, n, rng):
    """Draw n pairs, about sqrt-proportional to the board size, at least 2 per board where possible."""
    by_board = {}
    for p in pool:
        by_board.setdefault(p[1], []).append(p)
    weights = {b: math.sqrt(len(v)) for b, v in by_board.items()}
    total = sum(weights.values())
    chosen = []
    for b, v in by_board.items():
        k = min(len(v), max(2, round(n * weights[b] / total)))
        chosen += rng.sample(v, k)
    rng.shuffle(chosen)
    return sorted(chosen[:n]) if len(chosen) > n else sorted(chosen)


def cmd_sample(_):
    cfg = config()
    ok = html_ok()
    pairs = pair_universe(cfg, ok)
    dev_pool = [p for p in pairs if in_dev(p[0])]
    test_pool = [p for p in pairs if not in_dev(p[0])]
    rng = random.Random(SEED)
    dev = draw(dev_pool, N_DEV, rng)
    test = draw(test_pool, N_TEST, rng)
    out = {"seed": SEED, "dev": dev, "test": test, "pairs_with_html": len(pairs)}
    GOLD.mkdir(exist_ok=True)
    (GOLD / "sample.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(f"{len(pairs)} (paper, board) pairs with HTML; dev pool {len(dev_pool)}, test pool {len(test_pool)}; drew {len(dev)} dev and {len(test)} test")
    for name, rows in (("dev", dev), ("test", test)):
        c = {}
        for _, b in rows:
            c[b] = c.get(b, 0) + 1
        print(name, c)


def aliases(bench):
    names = {bench["dataset"].lower(), bench.get("dataset_match", "").lower()}
    names |= {w.lower() for w in re.split(r"[\s/]+", bench["dataset"]) if len(w) > 3 and w.lower() not in ("open", "dataset", "leaderboard")}
    return {n for n in names if n}


def candidate(table, bench):
    """Annotators see every table with numbers in it (at least three numeric rows), so nothing is hidden by a
    filter that could share the extractor's blind spots."""
    import read_tables as rt
    return sum(1 for r in table["grid"] if rt.is_data_row(r)) >= 3


def work_text(arxiv_id, bench):
    paper = paper_tables(arxiv_id)
    lines = [f"# Label the own results of one paper on one benchmark", "",
             f"arXiv id: {arxiv_id}", f"Paper: {paper['title']}", f"HTML file (open it if a table is unclear): {HTML_DIR}/{arxiv_id}.html", "",
             "## Benchmark", f"id: {bench['id']}", f"dataset: {bench['dataset']}   task: {bench['task']}",
             "metrics (id: label, higher/lower is better, unit):"]
    for m in bench["metrics"]:
        if m.get("paper", True):
            lines.append(f"  - {m['id']}: {m['label']}, {m['direction']}, {m['unit']}")
    lines += ["", "## Abstract", paper["abstract"][:1200], "", "## Candidate tables (rows numbered from 0; **bold** and [[shaded]] cells marked; ~ = repeated span cell)", ""]
    cands = [t for t in paper["tables"] if candidate(t, bench)]
    for t in cands:
        lines += [f"### TABLE ID {t['id']}   (section: {t['section']})", ht.render(t, max_rows=90), ""]
    others = [t for t in paper["tables"] if t not in cands]
    lines += ["## Other tables in the paper (caption only; ask for the id if one could matter)", ""]
    for t in others:
        lines.append(f"- {t['id']}: {t['caption'][:110]}")
    return "\n".join(lines) + "\n"


def cmd_sample2(_):
    """A second held-out set, drawn after the first test set was used: papers not in dev or test."""
    cfg = config()
    sample = json.loads((GOLD / "sample.json").read_text(encoding="utf-8"))
    used = {a for a, _b in sample["dev"] + sample["test"]}
    pool = [p for p in pair_universe(cfg, html_ok()) if p[0] not in used]
    sample["test2"] = draw(pool, 40, random.Random(SEED + 1))
    (GOLD / "sample.json").write_text(json.dumps(sample, indent=1), encoding="utf-8")
    c = {}
    for _a, b in sample["test2"]:
        c[b] = c.get(b, 0) + 1
    print(f"pool {len(pool)} pairs from unused papers; drew {len(sample['test2'])}: {c}")


def cmd_sample3(_):
    """A third held-out set, for the v3 reader: papers not in dev, test or test2. The metric ids the boards
    have now are recorded, so later metrics added to a board do not count against this set."""
    cfg = config()
    sample = json.loads((GOLD / "sample.json").read_text(encoding="utf-8"))
    used = {a for name in ("dev", "test", "test2") for a, _b in sample[name]}
    pool = [p for p in pair_universe(cfg, html_ok()) if p[0] not in used]
    sample["test3"] = draw(pool, 40, random.Random(SEED + 2))
    (GOLD / "sample.json").write_text(json.dumps(sample, indent=1), encoding="utf-8")
    snap_file = GOLD / "metric_ids.json"
    snap = json.loads(snap_file.read_text(encoding="utf-8")) if snap_file.exists() else {}
    snap["test3"] = {b: [m["id"] for m in cfg[b]["metrics"]] for b in BOARDS}
    snap_file.write_text(json.dumps(snap, indent=1), encoding="utf-8")
    c = {}
    for _a, b in sample["test3"]:
        c[b] = c.get(b, 0) + 1
    print(f"pool {len(pool)} pairs from unused papers; drew {len(sample['test3'])}: {c}")


def cmd_prepare(args):
    sample = json.loads((GOLD / "sample.json").read_text(encoding="utf-8"))
    for name in [n for n in (args.sets or ["test3"]) if n in sample]:
        cfg = config(name)
        d = GOLD / "work" / name
        d.mkdir(parents=True, exist_ok=True)
        for arxiv_id, bid in sample[name]:
            (d / f"{arxiv_id}__{bid}.md").write_text(work_text(arxiv_id, cfg[bid]), encoding="utf-8")
        print(name, len(sample[name]), "work files in", d)


def row_numbers(row):
    """Every number printed in the row's cells ('58.36 ± 2.24' gives 58.36 and 2.24, '72.3/71.7' gives both)."""
    import read_tables as rt
    out = []
    for c in row:
        out += rt.all_numbers(c["t"])
    return out


def cmd_validate(args):
    cfg = config(args.set)
    bad = 0
    for path in sorted((GOLD / "labels" / args.set).glob("*.json")):
        lab = json.loads(path.read_text(encoding="utf-8"))
        arxiv_id, bid = lab["arxiv_id"], lab["board"]
        tables = {t["id"]: t for t in paper_tables(arxiv_id)["tables"]}
        ids = {m["id"] for m in cfg[bid]["metrics"]}
        for r in lab.get("results", []):
            t = tables.get(r.get("table"))
            if not t or not (0 <= r.get("row", -1) < len(t["grid"])):
                print(path.name, "unknown table/row", r.get("table"), r.get("row")); bad += 1; continue
            if r.get("split") not in ("val", "test", "other", "unknown"):
                print(path.name, "bad split", r.get("split")); bad += 1
            cells = row_numbers(t["grid"][r["row"]])
            for mid, v in (r.get("values") or {}).items():
                if mid not in ids:
                    print(path.name, "unknown metric", mid); bad += 1
                elif not any(abs(c - v) < 1e-9 for c in cells):
                    print(path.name, f"value {v} for {mid} is not printed in {r['table']} row {r['row']}"); bad += 1
    print("labels checked in", args.set, "- problems:", bad)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("sample").set_defaults(fn=cmd_sample)
    p = sub.add_parser("prepare")
    p.add_argument("sets", nargs="*", help="sets to write work files for (default: test3)")
    p.set_defaults(fn=cmd_prepare)
    sub.add_parser("sample2").set_defaults(fn=cmd_sample2)
    sub.add_parser("sample3").set_defaults(fn=cmd_sample3)
    v = sub.add_parser("validate")
    v.add_argument("set", choices=["dev", "test", "test2", "test3", "dev_b", "test_b", "test3_b"])
    v.set_defaults(fn=cmd_validate)
    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
