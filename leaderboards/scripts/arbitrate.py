#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Adds a third, stronger reader to the tables where the first two readers disagree.

A table is disputed when the stronger of the two cheap readers (sonnet) claims results that the agreement
of the two does not give. Only those tables are sent to the arbiter model, so most papers cost nothing
extra. Answers are cached like every other model call.

  python leaderboards/scripts/arbitrate.py dev_triage [--model opus]
"""
import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import decide as dc  # noqa: E402
import eval_policies as ep  # noqa: E402
import gold_prepare as gp  # noqa: E402
import read_tables as rt  # noqa: E402

LB = HERE.parent


def keys(results):
    return {(r["row"], r["split"], m) for r in results for m in r["values"]}


def disputed(rec, table, bench, refs):
    agree, _ = dc.decide_table(rec, table, bench, ep.AGREE, refs=refs)
    sonnet, _ = dc.decide_table(rec, table, bench, ep.POLICIES["sonnet"], refs=refs)
    return bool(keys(sonnet) - keys(agree))


def table_setup(d, bench):
    """The paper, its tables by id and the evaluation sentences that go into a table's prompt: the same
    inputs run_pairs.analyse_pair uses, so an answer asked for later is the cached answer of the first run."""
    paper = gp.paper_tables(d["arxiv_id"])
    tables = {t["id"]: t for t in paper["tables"]}
    words = [w.lower() for w in {bench["dataset"].split()[0], bench.get("dataset_match", bench["dataset"]).split()[0]} if w]
    return paper, tables, rt.context_sentences(paper.get("body", ""), words)


def answered(rec, model):
    """The table's record holds a usable answer of the model, or the model was left out of it on purpose (see add_models), or
    there was nothing to ask: a table without header rows is kept in the analysis but never sent to a model, so no answer
    can ever come for it and the paper's other tables must not wait for one."""
    if "hrows" in rec and not rec["hrows"]:
        return True
    entry = rec["models"].get(model) or {}
    return bool(entry.get("answer")) or bool(entry.get("skipped"))


def claims(rec, table, bench, refs, model="sonnet"):
    """The model's own reading of the table, with the plausibility checks, gives at least one result: it claims the table."""
    view = dc.normalise_analysis(json.loads(json.dumps(rec)))
    res, _ = dc.decide_table(view, table, bench, dict(ep.POLICIES[model], checks=True), refs=refs)
    return bool(res)


def add_models(d, bench, models, gate=None):
    """Ask every model that has no answer for a table of one paper's analysis (in place); returns how many tables
    needed a call. An answer already in the call cache costs nothing.

    With `gate` (a model name that is among `models`), that model reads the table first and the others are asked only when
    its reading claims the table. Where it claims nothing they are not asked and the record says so ("skipped"). Policies that
    need the gate model and another one to agree cannot write a result on such a table, so no decision changes; on the dev
    set (177 tables) the gate model claims 19% of the tables and the Opus calls on the rest are saved."""
    paper, tables, ctx = table_setup(d, bench)
    refs = ep.refs_for(bench) if gate else None
    n = 0
    for rec in d["analyses"]:
        missing = [m for m in models if not answered(rec, m)]
        if not missing:
            continue
        n += 1
        table = tables[rec["table"]]
        if gate in models:
            if gate in missing:
                rec["models"].update(rt.analyse_table(table, bench, paper["title"], ctx, models=(gate,))["models"])
                missing.remove(gate)
            if not (rec["models"].get(gate) or {}).get("answer"):
                continue                                # the gate model's call failed: ask again next time, skip nothing
            if not claims(rec, table, bench, refs, gate):
                for m in missing:
                    rec["models"][m] = {"answer": None, "skipped": f"no result in the reading of {gate}"}
                continue
        if missing:
            rec["models"].update(rt.analyse_table(table, bench, paper["title"], ctx, models=tuple(missing))["models"])
    return n


def arbitrate_analysis(d, bench, model="opus"):
    """Add the arbiter's answer to every disputed table of one paper's analysis (in place); returns how many."""
    paper, tables, ctx = table_setup(d, bench)
    refs = ep.refs_for(bench)
    n = 0
    for rec in d["analyses"]:
        view = dc.normalise_analysis(json.loads(json.dumps(rec)))
        if model in rec.get("models", {}) or not disputed(view, tables[rec["table"]], bench, refs):
            continue
        extra = rt.analyse_table(tables[rec["table"]], bench, paper["title"], ctx, models=(model,))
        rec["models"][model] = extra["models"][model]
        n += 1
    return n


def arbitrate_pair(path, cfg, model):
    d = json.loads(path.read_text(encoding="utf-8"))
    n = arbitrate_analysis(d, cfg[d["board"]], model)
    path.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    return n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("analysis")
    ap.add_argument("--model", default="opus")
    ap.add_argument("--workers", type=int, default=3)
    args = ap.parse_args()
    cfg = gp.config(args.analysis.split("_")[0])         # "test2_triage" -> the metrics test2 was labelled with
    files = sorted((LB / "data" / "analysis" / args.analysis).glob("*.json"))
    with ThreadPoolExecutor(args.workers) as pool:
        counts = list(pool.map(lambda p: arbitrate_pair(p, cfg, args.model), files))
    print(f"{sum(counts)} disputed tables sent to {args.model} across {len(files)} papers")


if __name__ == "__main__":
    main()
