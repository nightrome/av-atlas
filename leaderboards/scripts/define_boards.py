#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Turns the benchmark candidates found in papers (discover_benchmarks.py) into board definitions.

For every candidate that the rule-based check did not match to an existing board:
  1. judge (cheap model): is the dataset about road driving, and does an existing board already report the same
     dataset and task (the rule check misses "motion forecasting" next to "trajectory prediction")?
  2. draft (stronger model): the definition of the board as benchmarks.json data: id, dataset, task, area,
     description, split, the headline metrics with direction, unit and decimals, and the primary metric. The
     papers that compare methods on it become the board's explicit paper list ("extra_papers"), because a board
     defined in papers has no leaderboard page to take its papers from.
Drafts are checked (unique id, known area, valid metrics) and written to leaderboards/data/discovery/drafts.json;
--apply adds the valid ones to benchmarks.json, marked "informal": the results of such a board are read from papers.

  python leaderboards/scripts/define_boards.py [--min-papers 4] [--limit N]          # judge and draft
  python leaderboards/scripts/define_boards.py --apply                                # add the drafts to benchmarks.json
"""
import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
LB = HERE.parent
CONFIG = LB / "benchmarks.json"
DISC = LB / "data" / "discovery"

JUDGE = """Candidate benchmark found in papers: dataset "{dataset}", task "{task}". Metrics in its tables: {metrics}. Compared in {n} papers, for example: {titles}

Existing leaderboards (id: dataset, task):
{boards}

Answer with ONE JSON object, no prose:
{{"driving": true or false,   // true when the dataset is about road driving or driving scenes (vehicles, roads, traffic, driving simulators, driving cameras or LiDAR), false for indoor, general-purpose or other domains
 "same_as": "<id of an existing leaderboard that already reports this dataset AND this task>" or null,
 "reason": "<at most 15 words>"}}"""

DRAFT = """Define a leaderboard for a benchmark that papers compare methods on.

Candidate: dataset "{dataset}", task "{task}". Compared in {n} papers.
Metric names as they appear in the table headers, with the number of tables: {metrics}
Splits stated: {splits}
Example tables (caption, header, first rows):
{examples}

Two existing definitions for the format:
{shots}

Areas: {areas}

Return ONLY one JSON object with these keys:
- "id": a short lower-case slug with dashes, for example "kitti-mot"
- "dataset": the dataset as people write it; "family": the dataset family (the same word for variants of one dataset); "task": a short noun phrase
- "area": one of the areas above
- "description": one or two plain sentences saying what is estimated and how the benchmark is scored. No marketing words.
- "split": "val" or "test", the split most results are reported on
- "primary_metric": the id of the metric the ranking uses
- "metrics": 2 to 6 headline metrics, each {{"id": snake_case, "label": short, "name": what it is, "direction": "higher" or "lower" (which value is better), "unit": "fraction" for a share that papers print as 0.xx or as a percent (mIoU, AP, accuracy, MOTA, recall), "percent" for an error rate in percent, "score" for a plain score, "m" for metres, "s" for seconds, "count" for a count, "decimals": 0 to 4, "description": ""}}. Merge spellings of one metric (for example "MOTA", "MOTA%" and "MOTA ↑") into one.
- "dataset_match": a list of lower-case words that name the dataset in a paper
- "not_this": what looks like this benchmark but is not (another task on the same data, another split protocol), one sentence"""

SLUG = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
METRIC_ID = re.compile(r"^[a-z][a-z0-9_]*$")
UNITS = {"fraction", "percent", "score", "m", "s", "count", "rad", "m/s"}


TASK_REMARK = re.compile(r"\s*\([^)]*\)\s*$")


def board_lines(boards):
    """One line per existing board, for the judge: id, dataset, task."""
    return "\n".join("%s: %s, %s" % (b["id"], b["dataset"], TASK_REMARK.sub("", b["task"])) for b in boards if "union_of" not in b)


def validate(draft, boards, areas):
    """(problems) of a drafted definition; an empty list means it can be added."""
    p = []
    if not isinstance(draft, dict):
        return ["not an object"]
    bid = draft.get("id", "")
    if not SLUG.match(str(bid)):
        p.append("bad id")
    if any(b["id"] == bid for b in boards):
        p.append("id exists")
    for k in ("dataset", "task", "description", "primary_metric"):
        if not draft.get(k) or not isinstance(draft.get(k), str):
            p.append("missing " + k)
    if draft.get("area") not in areas:
        p.append("unknown area")
    if draft.get("split") not in ("val", "test"):
        p.append("bad split")
    ms = draft.get("metrics")
    if not isinstance(ms, list) or not 1 <= len(ms) <= 8:
        p.append("metrics count")
        return p
    ids = [m.get("id") for m in ms if isinstance(m, dict)]
    if len(ids) != len(ms) or len(set(ids)) != len(ids) or not all(METRIC_ID.match(str(i)) for i in ids):
        p.append("bad metric ids")
    for m in ms:
        if not isinstance(m, dict):
            continue
        if m.get("direction") not in ("higher", "lower"):
            p.append("direction of " + str(m.get("id")))
        if m.get("unit") not in UNITS:
            p.append("unit of " + str(m.get("id")))
        if not isinstance(m.get("decimals"), int) or not 0 <= m["decimals"] <= 4:
            p.append("decimals of " + str(m.get("id")))
        if not m.get("label") or not m.get("name"):
            p.append("label of " + str(m.get("id")))
    if draft.get("primary_metric") not in ids:
        p.append("primary metric is not a metric")
    return p


def to_board(draft, cand, titles):
    """The benchmarks.json entry for a valid draft."""
    metrics = []
    for m in draft["metrics"]:
        # a share is shown with at most three decimals: papers print percents with one or two, the drafts often say four
        decimals = min(m["decimals"], 3) if m["unit"] == "fraction" else m["decimals"]
        metrics.append({"id": m["id"], "label": m["label"], "name": m["name"], "direction": m["direction"], "unit": m["unit"],
                        "decimals": decimals, "description": m.get("description") or "", "pwc": []})
    return {"id": draft["id"], "dataset": draft["dataset"], "family": draft.get("family") or draft["dataset"], "task": draft["task"],
            "area": draft["area"], "informal": True, "description": draft["description"], "split": draft["split"],
            "primary_metric": draft["primary_metric"], "default_sort": draft["primary_metric"], "metrics": metrics, "sources": {},
            "filters": ["paper", "year"], "dataset_match": " ".join(draft.get("dataset_match") or [draft["dataset"].lower()]),
            **({"not_this": draft["not_this"]} if draft.get("not_this") else {}),
            "extra_papers": [{"arxiv_id": a, "title": titles.get(a) or ""} for a in cand["papers"]]}


def candidate_key(c):
    """The identity of a candidate across runs: its dataset and the content words of its task."""
    import discover_benchmarks as db
    return c["dataset_key"] + "|" + " ".join(sorted(db.task_words(c["task"])))


def load_rejected():
    f = DISC / "rejected.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def paper_titles():
    out = {}
    for p in (DISC / "papers").glob("*.json"):
        r = json.loads(p.read_text(encoding="utf-8"))
        out[r["arxiv_id"]] = r.get("title")
    return out


def examples_for(cand, limit=3):
    import html_tables as ht
    import triage as tg
    import discover_benchmarks as db
    out = []
    for aid in cand["papers"][:6]:
        f = db.HTML_DIR / f"{aid}.html"
        rec = json.loads((DISC / "papers" / f"{aid}.json").read_text(encoding="utf-8"))
        want = [t["table"] for t in rec["tables"] if db.dataset_key(t["dataset"]) == cand["dataset_key"]]
        if not f.exists() or not want:
            continue
        paper = ht.parse_paper(f.read_text(encoding="utf-8", errors="replace"))
        for t in paper["tables"]:
            if t["id"] in want[:1]:
                out.append(tg.skeleton(t, rows=2))
        if len(out) >= limit:
            break
    return "\n".join(out) or "(none)"


def main():
    import read_tables as rt
    import discover_benchmarks as db
    ap = argparse.ArgumentParser()
    ap.add_argument("--min-papers", type=int, default=4)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--judge-model", default="haiku")
    ap.add_argument("--draft-model", default="sonnet")
    args = ap.parse_args()
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    boards, areas = cfg["benchmarks"], cfg.get("areas", [])
    drafts_path = DISC / "drafts.json"
    if args.apply:
        drafts = json.loads(drafts_path.read_text(encoding="utf-8"))
        titles = paper_titles()
        added = 0
        rejected = load_rejected()
        for d in drafts:
            if d.get("rejected"):
                rejected[candidate_key(d["candidate"])] = d["rejected"]            # kept, so the next run does not draft it again
            if d.get("problems") or d.get("rejected") or not d.get("draft") or any(b["id"] == d["draft"]["id"] for b in boards):
                continue
            boards.append(to_board(d["draft"], d["candidate"], titles))
            added += 1
        CONFIG.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
        (DISC / "rejected.json").write_text(json.dumps(rejected, ensure_ascii=False, indent=1), encoding="utf-8")
        print(added, "boards added to benchmarks.json")
        return
    rejected = load_rejected()
    cands = [c for c in json.loads((DISC / "candidates.json").read_text(encoding="utf-8"))
             if not c["covered_by"] and len(c["papers"]) >= args.min_papers and candidate_key(c) not in rejected]
    if args.limit:
        cands = cands[:args.limit]
    titles = paper_titles()
    lines = board_lines(boards)
    out, taken = [], {b["id"] for b in boards}
    for c in cands:
        ex = ", ".join(f"\"{(titles.get(a) or '')[:50]}\"" for a in c["papers"][:4])
        verdict, _, _ = rt.model_call(JUDGE.format(dataset=c["dataset"], task=c["task"], metrics=", ".join(list(c["metrics"])[:6]), n=len(c["papers"]), titles=ex, boards=lines),
                                      args.judge_model, f"judge:{c['dataset_key']}")
        rec = {"candidate": c, "judge": verdict}
        if not isinstance(verdict, dict) or not verdict.get("driving") or verdict.get("same_as"):
            rec["skipped"] = "not about driving" if isinstance(verdict, dict) and not verdict.get("driving") else \
                ("covered by " + str(verdict.get("same_as")) if isinstance(verdict, dict) else "no verdict")
            out.append(rec)
            continue
        prompt = DRAFT.format(dataset=c["dataset"], task=c["task"], n=len(c["papers"]), metrics=json.dumps(c["metrics"]),
                              splits=json.dumps(c["splits"]), examples=examples_for(c), areas="; ".join(areas),
                              shots="\n".join(json.dumps({k: b[k] for k in ("id", "dataset", "task", "area", "description", "split", "primary_metric")}, ensure_ascii=False)
                                              + " metrics: " + json.dumps(b["metrics"][:2], ensure_ascii=False) for b in boards if b["id"] in ("nuscenes-tracking", "kitti-3d-detection")))
        draft, _, _ = rt.model_call(prompt, args.draft_model, f"draft:{c['dataset_key']}")
        if isinstance(draft, dict) and draft.get("id") in taken:
            draft["id"] = draft["id"] + "-2"
        problems = validate(draft, boards, areas)
        rec.update({"draft": draft, "problems": problems})
        if not problems:
            taken.add(draft["id"])
        out.append(rec)
        print(("ok   " if not problems else "FAIL ") + c["dataset"] + " / " + c["task"], problems or draft["id"], flush=True)
    DISC.mkdir(parents=True, exist_ok=True)
    drafts_path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(len(out), "candidates judged;", sum(1 for r in out if r.get("draft") and not r.get("problems")), "drafts valid;",
          sum(1 for r in out if r.get("skipped")), "skipped")


if __name__ == "__main__":
    main()
