#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Compares decision policies on the cached table analyses against the gold labels.

  python leaderboards/scripts/eval_policies.py dev [--errors 20] [--policy NAME]
"""
import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import decide as dc  # noqa: E402
import evaluate_gold as eg  # noqa: E402
import gold_prepare as gp  # noqa: E402

LB = HERE.parent

POLICIES = {
    "rules": {"role": [], "cols": ["rules"], "rows": ["rules"], "split": ["rules"]},
    "haiku": {"role": ["haiku"], "cols": ["haiku"], "rows": ["haiku"], "split": ["haiku"]},
    "sonnet": {"role": ["sonnet"], "cols": ["sonnet"], "rows": ["sonnet"], "split": ["sonnet"]},
    "opus": {"role": ["opus"], "cols": ["opus"], "rows": ["opus"], "split": ["opus"]},
    "rules+haiku": {"role": ["haiku"], "cols": ["rules", "haiku"], "rows": ["rules", "haiku"], "split": ["rules", "haiku"]},
    "rules+sonnet": {"role": ["sonnet"], "cols": ["rules", "sonnet"], "rows": ["rules", "sonnet"], "split": ["rules", "sonnet"]},
    "haiku+sonnet": {"role": ["haiku", "sonnet"], "cols": ["haiku", "sonnet"], "rows": ["haiku", "sonnet"], "split": ["haiku", "sonnet"]},
    "sonnet+opus": {"role": ["sonnet", "opus"], "cols": ["sonnet", "opus"], "rows": ["sonnet", "opus"], "split": ["sonnet", "opus"]},
    "all three": {"role": ["haiku", "sonnet"], "cols": ["rules", "haiku", "sonnet"], "rows": ["rules", "haiku", "sonnet"],
                  "split": ["rules", "haiku", "sonnet"]},
}
AGREE = POLICIES["haiku+sonnet"]
SONNET_CHECKED = dict(POLICIES["sonnet"], checks=True)
SONNET_REF = dict(POLICIES["sonnet"], checks=True, require_reference=True)
POLICIES["haiku+sonnet, checks"] = dict(AGREE, checks=True)
POLICIES["tier: agree, then sonnet+reference"] = [dict(AGREE, checks=True), SONNET_REF]
POLICIES["sonnet, checks"] = SONNET_CHECKED
SONNET_OPUS = {"role": ["sonnet", "opus"], "cols": ["sonnet", "opus"], "rows": ["sonnet", "opus"], "split": ["sonnet", "opus"], "checks": True}
OPUS = {"role": ["opus"], "cols": ["opus"], "rows": ["opus"], "split": ["opus"], "checks": True}
POLICIES["tier: agree, then sonnet+opus"] = [dict(AGREE, checks=True), SONNET_OPUS]
POLICIES["final"] = [dict(AGREE, checks=True), SONNET_OPUS]    # v1, frozen before the test set was read
EV = {"require_split_evidence": True}
POLICIES["final2"] = [dict(AGREE, checks=True, **EV), dict(SONNET_OPUS, **EV)]    # v2: split claims need quoted evidence
# v3: the same agreement tiers. What changed is the evidence check in decide.py (a sentence that only describes how a
# dataset is divided is no proof of the split) and the prompt (a board says what it is not). Named separately so the
# frozen v2 numbers stay tied to the v2 name.
POLICIES["final3"] = POLICIES["final2"]
# v4: no cheap first reader. Opus and sonnet both read every kept table and a (row, split, metric) is accepted where
# the two agree, with the same checks and the same quoted-evidence rule as v2/v3. Only meaningful on analyses where both
# models answered every table (read_papers.py with models ("sonnet", "opus"), or data/analysis/dev_cmp).
POLICIES["final4"] = dict(SONNET_OPUS, **EV)
# final5: final4, and a table whose own text does not say the split gets the one that the scan of the whole paper finds
# (find_splits.py), when Sonnet and Opus find the same one with a quoted sentence that is about the evaluation.
POLICIES["final5"] = dict(POLICIES["final4"], scan_split=True)
POLICIES["tier: agree, then opus"] = [dict(AGREE, checks=True), OPUS]
POLICIES["tier: agree, sonnet+opus, haiku+opus"] = [dict(AGREE, checks=True), SONNET_OPUS, {"role": ["haiku", "opus"], "cols": ["haiku", "opus"], "rows": ["haiku", "opus"], "split": ["haiku", "opus"], "checks": True}]
ANCHOR_SPLIT = {"anchor_split": True, "checks": True}
POLICIES["haiku+sonnet, anchor split"] = dict(AGREE, **ANCHOR_SPLIT)
POLICIES["tier: agree, then sonnet+anchor"] = [dict(AGREE, **ANCHOR_SPLIT), dict(POLICIES["sonnet"], require_anchor=True, **ANCHOR_SPLIT)]
POLICIES["tier: agree, sonnet+anchor, sonnet+reference"] = [dict(AGREE, **ANCHOR_SPLIT), dict(POLICIES["sonnet"], require_anchor=True, **ANCHOR_SPLIT), SONNET_REF]
POLICIES["tier: agree, haiku+anchor, sonnet+anchor"] = [dict(AGREE, **ANCHOR_SPLIT), dict(POLICIES["sonnet"], require_anchor=True, **ANCHOR_SPLIT), dict(POLICIES["haiku"], require_anchor=True, **ANCHOR_SPLIT)]


def load_analyses(name):
    out = {}
    for p in sorted((LB / "data" / "analysis" / name).glob("*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        d["analyses"] = [dc.normalise_analysis(r) for r in d["analyses"]]
        out[(d["arxiv_id"], d["board"])] = d
    return out


_REFS = {}


def refs_for(bench):
    if bench["id"] not in _REFS:
        _REFS[bench["id"]] = dc.reference_entries(bench, LB / "data" / "built")
    return _REFS[bench["id"]]


def predict(analyses, cfg, policy, scan=None):
    """policy: one policy dict, or a list of tiers. With tiers, a (row, split) accepted by any tier is
    kept, the earlier tier winning. scan: the name of the analyses folder whose stored scans (find_splits.py) are put on
    the tables, for a policy with scan_split."""
    preds = {}
    for key, a in analyses.items():
        if scan:
            import find_splits as fs
            fs.attach(a, scan)
        tables = {t["id"]: t for t in gp.paper_tables(a["arxiv_id"])["tables"]}
        bench = cfg[a["board"]]
        results = []
        for rec in a["analyses"]:
            seen = {}
            for pol in (policy if isinstance(policy, list) else [policy]):
                res, _ = dc.decide_table(rec, tables[rec["table"]], bench, pol, refs=refs_for(bench))
                for r in res:
                    seen.setdefault((r["row"], r["split"]), r)
            results += list(seen.values())
        preds[key] = {"results": results}
    return preds


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("set", choices=["dev", "test", "test2", "test3"])
    ap.add_argument("--errors", type=int, default=0)
    ap.add_argument("--policy", default=None)
    ap.add_argument("--analysis", default=None, help="analysis folder name, default the set name")
    args = ap.parse_args()
    cfg = gp.config(args.set)
    gold = eg.load_gold(args.set)
    analyses = {k: v for k, v in load_analyses(args.analysis or args.set).items() if k in gold}
    print(f"{len(gold)} gold pairs, {len(analyses)} analysed; gold values: "
          f"{sum(len(eg.values_of(g.get('results', []))) for g in gold.values())}")
    for name, pol in POLICIES.items():
        if args.policy and name != args.policy:
            continue
        res = eg.evaluate(predict(analyses, cfg, pol), gold)
        print(eg.summary(res, name))
        if args.policy and args.errors:
            for e in res["errors"][:args.errors]:
                print("  FP", e)
            for m in res["misses"][:args.errors]:
                print("  FN", m)


if __name__ == "__main__":
    main()
