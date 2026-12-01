#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Finds benchmarks that have no leaderboard of their own but are defined and used in papers.

Stage 1 (one cheap model call per paper): which of the paper's tables compare several named methods on one dataset,
and which dataset, task and metrics do they report. The model also names the datasets the paper introduces. Every
answer is cached in leaderboards/data/discovery/papers/<arxiv id>.json.
Stage 2 (no model): the answers of all papers are grouped by dataset and task. A benchmark that several papers
report on and that no existing board covers is a candidate; one that a paper introduces itself is marked, because
that is how an informal leaderboard starts. Result: leaderboards/data/discovery/candidates.json and
discovery_report.md.

Nothing here is specific to a benchmark: the lists of known task and dataset names come from benchmarks.json and
only steer the model towards one spelling, so that the answers of different papers can be grouped.

  python leaderboards/scripts/discover_benchmarks.py [--limit N] [--workers 4] [--model haiku] [--ids a,b]
  python leaderboards/scripts/discover_benchmarks.py --report        # only group the cached answers
"""
import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
LB = HERE.parent
HTML_DIR = Path("C:/Users/hcaesar/av-atlas-pdfs/html")
OUT = LB / "data" / "discovery"

PROMPT = """You help find benchmarks in research papers on autonomous driving.

Paper: {title}
Abstract: {abstract}

Below is a short skeleton of every table of the paper that contains numbers: its id, caption, header text and the first rows (cells separated by |).

{skeletons}

Task names already in use (use one of them when it fits, otherwise write a short new noun phrase): {tasks}
Dataset names already in use (write a dataset the way people usually do, for example "nuScenes", "KITTI 2015", "Waymo Open Dataset"; for a dataset that this paper introduces, use its own name): {datasets}

Return one object for each table that COMPARES several named methods (at least three method rows, the paper's own and others) on ONE dataset or benchmark. Leave out ablations of the paper's own method, runtimes, parameter counts, dataset statistics, hyper-parameters, and tables that mix several datasets unless one dataset is clearly the subject.

Return ONLY one JSON object, no prose:
{{"tables": [{{"table": "<table id>", "dataset": "<dataset or benchmark>", "task": "<task>", "metrics": ["<metric names as in the header, at most 5>"], "split": "val" | "test" | "unknown", "methods": <number of method rows>}}],
 "introduces": ["<datasets or benchmarks that this paper itself introduces>"]}}"""

STOP = {"dataset", "benchmark", "the", "of", "set", "data", "challenge", "suite"}


# ---- names (no model) ---------------------------------------------------------------------------------------
def alnum(text):
    return re.sub(r"[^a-z0-9]+", "", (text or "").lower())


def dataset_key(name):
    """One key for the spellings of a dataset name: lower case, words like "dataset" dropped, only letters and digits."""
    words = [w for w in re.split(r"[^A-Za-z0-9]+", name or "") if w and w.lower() not in STOP]
    return alnum("".join(words))


def task_words(task):
    """The content words of a task, lightly stemmed, so "3D object detection" and "3d detection of objects" meet."""
    out = set()
    for w in re.findall(r"[a-z0-9]+", (task or "").lower()):
        if w in STOP or w in {"and", "for", "in", "on", "with", "from", "based", "estimation", "prediction", "task", "tasks"}:
            continue
        w = re.sub(r"(ing|ion|s)$", "", w) if len(w) > 5 else w.rstrip("s") if len(w) > 3 else w
        out.add(w)
    return out


def same_task(a, b):
    """Two task names are the same task when they share most of their content words."""
    ta, tb = task_words(a), task_words(b)
    if not ta or not tb:
        return False
    return len(ta & tb) / min(len(ta), len(tb)) >= 0.67


def covered_by(candidate, boards):
    """Existing boards that cover a candidate: the dataset names meet and the tasks are the same."""
    key = candidate["dataset_key"]
    hits = []
    for b in boards:
        names = {dataset_key(b.get("dataset")), dataset_key(b.get("family")), dataset_key(b.get("dataset_match"))}
        names.discard("")
        if any(len(n) >= 4 and (n in key or key in n) for n in names) and same_task(candidate["task"], b.get("task")):
            hits.append(b["id"])
    return hits


# ---- stage 1: one call per paper ------------------------------------------------------------------------------
def known_names():
    cfg = json.loads((LB / "benchmarks.json").read_text(encoding="utf-8"))["benchmarks"]
    tasks = sorted({re.sub(r"\s*\([^)]*\)\s*$", "", b["task"]) for b in cfg})
    datasets = sorted({b.get("family") or b["dataset"] for b in cfg} | {b["dataset"] for b in cfg})
    return cfg, tasks, datasets


def analyse_paper(aid, tasks, datasets, model="haiku", html_dir=HTML_DIR):
    """The discovery record of one paper, from the cache or one model call. None when the paper has no usable HTML."""
    import html_tables as ht
    import read_tables as rt
    import triage as tg
    cache = OUT / "papers" / f"{aid}.json"
    if cache.exists():
        return json.loads(cache.read_text(encoding="utf-8"))
    f = Path(html_dir) / f"{aid}.html"
    if not f.exists():
        return None
    paper = ht.parse_paper(f.read_text(encoding="utf-8", errors="replace"))
    tables = tg.numeric_tables(paper)[:14]
    rec = {"arxiv_id": aid, "title": paper["title"], "tables": [], "introduces": [], "n_tables": len(tables)}
    if len(tables) >= 1:
        prompt = PROMPT.format(title=paper["title"], abstract=(paper.get("abstract") or "")[:900],
                               skeletons="\n".join(tg.skeleton(t, rows=3) for t in tables),
                               tasks="; ".join(tasks), datasets="; ".join(datasets))
        ans, usage, _ = rt.model_call(prompt, model, f"discover:{aid}")
        ids = {t["id"] for t in tables}
        if isinstance(ans, dict):
            for t in ans.get("tables") or []:
                if isinstance(t, dict) and t.get("table") in ids and t.get("dataset") and t.get("task"):
                    rec["tables"].append({"table": t["table"], "dataset": str(t["dataset"])[:80], "task": str(t["task"])[:80],
                                          "metrics": [str(m)[:30] for m in (t.get("metrics") or [])][:5],
                                          "split": t.get("split") if t.get("split") in ("val", "test", "unknown") else "unknown",
                                          "methods": int(t["methods"]) if str(t.get("methods", "")).isdigit() else 0})
            rec["introduces"] = [str(x)[:80] for x in (ans.get("introduces") or []) if x][:4]
        else:
            rec["failed"] = True            # no usable answer: not cached, so a rerun tries again
            return rec
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
    return rec


# ---- stage 2: group the answers ---------------------------------------------------------------------------------
def aggregate(records, boards, min_papers=3):
    """Candidates: [{"dataset", "task", "dataset_key", "papers": [ids], "tables", "metrics": {name: n}, "splits", "introduced_by", "covered_by"}]."""
    groups = defaultdict(lambda: {"names": Counter(), "tasks": Counter(), "papers": set(), "tables": 0, "metrics": Counter(),
                                  "splits": Counter(), "introduced_by": set(), "methods": 0})
    intro = defaultdict(set)
    for r in records:
        for name in r.get("introduces", []):
            intro[dataset_key(name)].add(r["arxiv_id"])
        for t in r.get("tables", []):
            if t.get("methods", 0) < 3:
                continue
            k = dataset_key(t["dataset"])
            if not k:
                continue
            g = groups[(k, " ".join(sorted(task_words(t["task"]))))]
            g["names"][t["dataset"]] += 1
            g["tasks"][t["task"]] += 1
            g["papers"].add(r["arxiv_id"])
            g["tables"] += 1
            g["methods"] += t["methods"]
            g["splits"][t["split"]] += 1
            for m in t.get("metrics", []):
                g["metrics"][m] += 1
    out = []
    for (k, _tw), g in groups.items():
        if len(g["papers"]) < min_papers:
            continue
        c = {"dataset": g["names"].most_common(1)[0][0], "task": g["tasks"].most_common(1)[0][0], "dataset_key": k,
             "papers": sorted(g["papers"]), "tables": g["tables"], "avg_methods": round(g["methods"] / g["tables"], 1),
             "metrics": dict(g["metrics"].most_common(8)), "splits": dict(g["splits"]),
             "introduced_by": sorted(intro.get(k, set()))}
        c["covered_by"] = covered_by(c, boards)
        out.append(c)
    out.sort(key=lambda c: (-len(c["papers"]), c["dataset"]))
    return out


def write_report(cands, path):
    new = [c for c in cands if not c["covered_by"]]
    lines = ["# Benchmarks found in papers", "",
             f"{len(cands)} dataset and task pairs are compared in at least three papers; {len(new)} of them have no board yet.", "",
             "| Dataset | Task | Papers | Metrics | Defined in a paper |", "|---|---|---|---|---|"]
    for c in new[:120]:
        lines.append(f"| {c['dataset']} | {c['task']} | {len(c['papers'])} | {', '.join(list(c['metrics'])[:4])} | {'yes' if c['introduced_by'] else ''} |")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def load_records():
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted((OUT / "papers").glob("*.json"))]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--model", default="haiku")
    ap.add_argument("--ids", default="")
    ap.add_argument("--min-papers", type=int, default=3)
    ap.add_argument("--report", action="store_true", help="only group the cached answers")
    args = ap.parse_args()
    cfg, tasks, datasets = known_names()
    if not args.report:
        ids = [i for i in args.ids.split(",") if i] or sorted(p.stem for p in HTML_DIR.glob("*.html"))
        todo = [i for i in ids if not (OUT / "papers" / f"{i}.json").exists()]
        if args.limit:
            todo = todo[:args.limit]
        print(len(ids), "papers with HTML;", len(todo), "to analyse", flush=True)
        done = 0
        with ThreadPoolExecutor(args.workers) as pool:
            for rec in pool.map(lambda i: analyse_paper(i, tasks, datasets, args.model), todo):
                done += 1
                if done % 50 == 0:
                    print(done, "analysed", flush=True)
    records = load_records()
    cands = aggregate(records, cfg, args.min_papers)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "candidates.json").write_text(json.dumps(cands, ensure_ascii=False, indent=1), encoding="utf-8")
    write_report(cands, OUT / "discovery_report.md")
    print(len(records), "papers;", len(cands), "candidates,", sum(1 for c in cands if not c["covered_by"]), "without a board")


if __name__ == "__main__":
    main()
