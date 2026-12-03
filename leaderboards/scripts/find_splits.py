#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Finds the split of a table's numbers in the whole text of the paper, for the tables whose split the table reader left
unknown.

The table reader sees a table, its caption and the few sentences of the paper that name the dataset together with a split.
A paper often states its split once, in the setup section ("all results are on the validation set"), without the table
or those sentences saying it. This step gives a model the paper's own sentences that mention a split or an evaluation
(up to 40, numbered, quoted by code from the paper's text) and the list of the tables that have no split yet, and asks for
each table the split and the sentence that says it. One call per paper and board; a second model (Opus) is asked only
when the first (Sonnet) found a split. Nothing is written here that decide.py does not check again: the quoted words must
occur in the numbered sentence, name a split, and the sentence must be about evaluating, not about how the dataset is
divided (decide.scan_split). A result's split is set only when every model of the policy agrees on it.

Answers are stored in data/analysis/<analysis folder>_scan/<board>/<arxiv id>.json and the model calls are cached, so
a run can be stopped and continued.

  python leaderboards/scripts/find_splits.py nuscenes-detection [--limit 20] [--max-cost 5]
  python leaderboards/scripts/find_splits.py all                 # every board with stored analyses
  python leaderboards/scripts/find_splits.py --set dev            # the dev gold set, analyses in data/analysis/dev_cmp
"""
import argparse
import json
import re
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import decide as dc  # noqa: E402
import eval_policies as ep  # noqa: E402
import gold_prepare as gp  # noqa: E402
import llm  # noqa: E402
import read_tables as rt  # noqa: E402

LB = HERE.parent
ANALYSIS = LB / "data" / "analysis"
MAX_SENTENCES = 40
MAX_SENTENCE_CHARS = 420
MODELS = ("sonnet", "opus")
GATE = "sonnet"                      # opus is asked only when this model found a split for some table
BASE_POLICY = "final4"

SPLIT_MENTION = re.compile(r"\b(val|valid|validation|test|testing|dev|development)\b|leaderboard|(?:evaluation|test|submission|online|official) server|"
                           r"held[- ]out|hidden|submitted|submission|public split|official split|benchmark split|split", re.I)
EVAL_WORDS = re.compile(r"\b(evaluat|report|result|perform|benchmark|submit|leaderboard|server|metric|compar|experiment)", re.I)

PROMPT = """You decide which split of a dataset the numbers in results tables of a research paper are for.

Benchmark: {dataset}, task "{task}". {description}
Paper: {title}
Abstract: {abstract}

TABLES whose split is wanted (the numbers of the paper's own method on this benchmark):
{tables}

SENTENCES of the paper that mention a split or how the evaluation is done (numbered, quoted from the paper):
{sentences}

Return ONLY one JSON object, no prose, with one entry for each table id above:
{{"tables": {{"<table id>": {{"split": "val" | "test" | "other" | "unknown", "sentence": <the number of the sentence that states it> | null, "evidence": "<a few words copied exactly from that sentence that name the split>" | null}}}}}}

Rules:
- Use only what the numbered sentences or the table's own caption say. Do not use outside knowledge about the benchmark or about how such papers usually report: when the paper does not say, answer "unknown" with null.
- "val": the numbers are for the validation (val, dev) split. "test": the test set, the benchmark's test server or its leaderboard. "other": a non-standard protocol (reduced training data, transfer to the dataset, another label set).
- The sentence must say which split is EVALUATED ("we report results on the validation set", "all methods are evaluated on the test server"). A sentence that only describes the dataset ("the dataset has 700 training scenes and 150 validation scenes") says nothing about the paper's numbers.
- The sentence must be about {dataset}. If the paper uses several datasets, take only a sentence that names {dataset} or that is clearly about the evaluation on it. A sentence about training, or about another dataset, does not count.
- When the paper says that its results (or all its experiments) are on one split, that applies to every table above unless the table's own caption says another split.
- "evidence" must be words that really occur in that sentence and say val, validation, test, a test server or a leaderboard.
"""


def dataset_words(bench):
    return [w.lower() for w in {bench["dataset"].split()[0], bench.get("dataset_match", bench["dataset"]).split()[0]} if w]


def split_sentences(body, words, limit=MAX_SENTENCES):
    """Sentences of the paper's text about a split or the evaluation, at most `limit`, in the order of the paper. Sentences
    that name the dataset and report or evaluate come first when there are more than `limit`; a sentence that only describes
    how the dataset is divided is left out."""
    text = re.sub(r"\s+", " ", body or "")
    scored, seen = [], set()
    for pos, s in enumerate(re.split(r"(?<=[.!?]) ", text)):
        s = s.strip()
        if not 25 <= len(s) <= MAX_SENTENCE_CHARS or s in seen or not SPLIT_MENTION.search(s):
            continue
        if not dc.says_which_split_is_evaluated(s):
            continue
        seen.add(s)
        low = s.lower()
        scored.append((-(2 * any(w in low for w in words) + bool(EVAL_WORDS.search(s))), pos, s))
    best = sorted(scored)[:limit]
    return [s for _, _, s in sorted(best, key=lambda x: x[1])]


def table_line(table, rec):
    head = " | ".join((rec.get("headers") or [])[:10])
    notes = (table.get("notes") or "")[:200]
    return f"- {table['id']}: {(table.get('caption') or '')[:300]}" + (f" [notes: {notes}]" if notes else "") + (f" [columns: {head[:240]}]" if head else "")


def unknown_tables(analysis, bench, tables, policy):
    """Ids of the tables on which the policy writes a result whose split is unknown."""
    ids = []
    for rec in analysis["analyses"]:
        dc.normalise_analysis(rec)
        res, _ = dc.decide_table(rec, tables[rec["table"]], bench, policy, refs=ep.refs_for(bench))
        if any(r["split"] == "unknown" for r in res):
            ids.append(rec["table"])
    return ids


def build_prompt(bench, paper, table_ids, recs, sentences):
    tables = {t["id"]: t for t in paper["tables"]}
    return PROMPT.format(dataset=bench["dataset"], task=bench["task"], description=rt.board_description(bench), title=paper["title"],
                         abstract=(paper.get("abstract") or "")[:900],
                         tables="\n".join(table_line(tables[i], recs[i]) for i in table_ids),
                         sentences="\n".join(f"[{n}] {s}" for n, s in enumerate(sentences, 1)))


def clean_answer(ans, table_ids, sentences):
    """{table id: {"split", "sentence": the text of the numbered sentence, "evidence"}} for the well-formed claims of one answer."""
    out = {}
    tabs = ans.get("tables") if isinstance(ans, dict) else None
    if not isinstance(tabs, dict):
        return out
    for tid in table_ids:
        a = tabs.get(tid)
        if not isinstance(a, dict) or a.get("split") not in ("val", "test", "other", "unknown"):
            continue
        n = a.get("sentence")
        sent = sentences[n - 1] if isinstance(n, int) and 1 <= n <= len(sentences) else None
        ev = a.get("evidence") if isinstance(a.get("evidence"), str) else None
        out[tid] = {"split": a["split"], "sentence": sent, "evidence": ev}
    return out


def scan_pair(analysis, bench, name, models=MODELS, policy=None):
    """The stored scan of one paper and board, made when there is none: {"tables": {id: {model: claim}}, "sentences": [...]}.
    None when the paper has no table without a split or no sentence about a split."""
    path = ANALYSIS / f"{name}_scan" / bench["id"] / f"{analysis['arxiv_id']}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    paper = gp.paper_tables(analysis["arxiv_id"])
    tables = {t["id"]: t for t in paper["tables"]}
    policy = policy or ep.POLICIES[BASE_POLICY]
    ids = unknown_tables(analysis, bench, tables, policy)
    out = {"arxiv_id": analysis["arxiv_id"], "board": bench["id"], "tables": {}, "sentences": [], "usage": []}
    if ids:
        sentences = split_sentences(paper.get("body", ""), dataset_words(bench))
        out["sentences"] = sentences
        if sentences:
            recs = {r["table"]: r for r in analysis["analyses"]}
            prompt = build_prompt(bench, paper, ids, recs, sentences)
            for m in models:
                ans, usage, _ = rt.model_call(prompt, m, f"scan:{bench['id']}:{analysis['arxiv_id']}")
                if not isinstance(ans, dict):
                    return None                                            # a failed call: not stored, tried again next time
                out["usage"].append({"model": m, **{k: usage.get(k) for k in ("in", "out", "cost")}})
                for tid, claim in clean_answer(ans, ids, sentences).items():
                    out["tables"].setdefault(tid, {})[m] = claim
                if m == GATE and not any(c.get(m, {}).get("split") in ("val", "test") for c in out["tables"].values()):
                    break                                                  # the gate model found nothing: the others cannot agree
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return out


def load(name, board, arxiv_id):
    path = ANALYSIS / f"{name}_scan" / board / f"{arxiv_id}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def attach(analysis, name):
    """Puts the stored scan of the paper on each table record (rec["scan"]: {model: claim}) for decide.scan_split."""
    scan = load(name, analysis["board"], analysis["arxiv_id"]) if name else None
    for rec in analysis["analyses"]:
        rec["scan"] = ((scan or {}).get("tables") or {}).get(rec["table"])
    return analysis


def run(analyses, cfg, name, workers=4, max_cost=0.0, log=print):
    start = llm.total_usage()["cost"]
    done, lock = [0, 0], threading.Lock()

    def work(item):
        key, a = item
        if max_cost and llm.total_usage()["cost"] - start > max_cost:
            return None
        res = scan_pair(a, cfg[a["board"]], name)
        with lock:
            done[0] += 1
            if res and any(c for c in res["tables"].values()):
                done[1] += 1
            if done[0] % 20 == 0:
                log(f"  {done[0]}/{len(analyses)} pairs, {done[1]} with a claim, cost {llm.total_usage()['cost'] - start:.2f}")
        return res

    with ThreadPoolExecutor(workers) as pool:
        results = list(pool.map(work, analyses.items()))
    log(f"{len(analyses)} pairs scanned, {sum(1 for r in results if r and any(c for c in r['tables'].values()))} with a claim, "
        f"cost {llm.total_usage()['cost'] - start:.2f}")
    return results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("board", nargs="?")
    ap.add_argument("--set", default=None, help="a gold set (dev, test, ...): its analyses folder is --analysis")
    ap.add_argument("--analysis", default=None, help="analysis folder name, default prod (a board) or the set name")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--max-cost", type=float, default=0.0)
    args = ap.parse_args()
    if args.set:
        cfg = gp.config(args.set)
        name = args.analysis or args.set
        analyses = ep.load_analyses(name)
        gold = __import__("evaluate_gold").load_gold(args.set)
        analyses = {k: v for k, v in analyses.items() if k in gold}
    else:
        cfg = gp.config()
        name = args.analysis or "prod"
        analyses = {}
        boards = [d.name for d in sorted((ANALYSIS / name).iterdir()) if d.is_dir() and d.name in cfg] if args.board == "all" else [args.board]
        for board in boards:
            for f in sorted((ANALYSIS / name / board).glob("*.json")):
                d = json.loads(f.read_text(encoding="utf-8"))
                if "analyses" in d:
                    d["analyses"] = [dc.normalise_analysis(r) for r in d["analyses"]]
                    analyses[(d["arxiv_id"], d["board"])] = d
    if args.limit:
        analyses = dict(list(analyses.items())[:args.limit])
    run(analyses, cfg, name, args.workers, args.max_cost, log=lambda m: print(m, flush=True))


if __name__ == "__main__":
    main()
