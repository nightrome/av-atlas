#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Scores extracted results against gold labels.

A value (paper, board, split, metric, number) is a true positive when the gold set holds the same value
for the same metric and split in the same row (same table and row number, or the same printed method
name). A predicted value that is not in the gold set is a false positive; a gold value that is not
predicted is a false negative. Gold results with split "unknown" are scored as a pair-level miss only
when the predicted split is also missing, so "val" versus "unknown" is counted as a wrong split.

evaluate(preds, gold) -> dict with precision, recall and error lists. preds and gold are
{(arxiv_id, board): {"reports_benchmark": bool, "results": [...]}}.
"""
import json
import re
from pathlib import Path

LB = Path(__file__).resolve().parent.parent


def load_gold(name):
    out = {}
    for p in sorted((LB / "gold" / "labels" / name).glob("*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        out[(d["arxiv_id"], d["board"])] = d
    return out


def norm(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def values_of(results):
    """{(split, metric, value): [(table,row,method)]}"""
    out = {}
    for r in results:
        for mid, v in (r.get("values") or {}).items():
            out.setdefault((r["split"], mid, round(float(v), 6)), []).append((r["table"], r["row"], norm(r["method"])))
    return out


def split_class(split):
    return split if split in ("val", "test") else "nv"


def match_row(where, gwhere):
    """Same table and row, or the same printed method name."""
    return bool({(w[0], w[1]) for w in where} & {(w[0], w[1]) for w in gwhere}) or bool({w[2] for w in where} & {w[2] for w in gwhere})


def evaluate(preds, gold, mode="leaderboard"):
    """mode "leaderboard": what matters for a published val/test leaderboard.
         gold  = gold values whose split is val or test;
         preds = predicted values whose split is val or test; a prediction with split unknown or other
                 abstains (it is not published as a val/test number, so it is never a false positive).
       A predicted val/test value that is not in the gold set is a false positive, including a number the
       gold set holds under a non-standard protocol (split other/unknown) and a number under the other
       split. A gold value no prediction covers (also when the prediction abstained on the split) is a
       false negative.
       mode "strict": the split must match exactly, unknown and other included."""
    tp = fp = fn = abstained = 0
    errors, misses = [], []
    for key, g in gold.items():
        gres = g.get("results", [])
        pres = preds.get(key, {}).get("results", [])
        if mode == "leaderboard":
            gv = values_of([r for r in gres if split_class(r["split"]) != "nv"])
            gnv = values_of([r for r in gres if split_class(r["split"]) == "nv"])
            pv = values_of([r for r in pres if split_class(r["split"]) != "nv"])
            abstained += sum(len(r.get("values") or {}) for r in pres if split_class(r["split"]) == "nv")
            pnv = values_of([r for r in pres if split_class(r["split"]) == "nv"])
        else:
            gv, gnv, pv, pnv = values_of(gres), {}, values_of(pres), {}
        used = set()
        for k, where in pv.items():
            hit = next((gk for gk, gw in gv.items() if gk == k and match_row(where, gw)), None)
            if hit:
                tp += 1
                used.add(hit)
                continue
            fp += 1
            kind = "value_not_in_gold"
            if any(gk[1:] == k[1:] for gk in gv):
                kind = "wrong_split_or_row"
            elif any(gk[1:] == k[1:] for gk in gnv):
                kind = "nonstandard_protocol_as_standard"
            elif any(gk[1:2] == k[1:2] for gk in gv):
                kind = "wrong_value"
            errors.append({"pair": key, "kind": kind, "pred": k, "where": where[0]})
        for gk, gw in gv.items():
            if gk not in used:
                fn += 1
                why = "abstained_on_split" if any(pk[1:] == gk[1:] for pk in pnv) else "not_found"
                misses.append({"pair": key, "gold": gk, "where": gw[0], "why": why})
    prec = tp / (tp + fp) if tp + fp else None
    rec = tp / (tp + fn) if tp + fn else None
    return {"tp": tp, "fp": fp, "fn": fn, "abstained": abstained, "precision": prec, "recall": rec,
            "errors": errors, "misses": misses}


def wilson(k, n, z=1.96):
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / d
    return (max(0.0, c - h), min(1.0, c + h))


def summary(res, label=""):
    p, r = res["precision"], res["recall"]
    lo_p = wilson(res["tp"], res["tp"] + res["fp"])
    lo_r = wilson(res["tp"], res["tp"] + res["fn"])
    split_abst = sum(1 for m in res["misses"] if m.get("why") == "abstained_on_split")
    found = (res["tp"] + split_abst) / (res["tp"] + res["fn"]) if res["tp"] + res["fn"] else 0
    return (f"{label:28s} [found without split {100 * found:.0f}%] values TP {res['tp']:4d} FP {res['fp']:3d} FN {res['fn']:4d}  "
            f"precision {100 * p:5.1f}% [{100 * lo_p[0]:.0f}-{100 * lo_p[1]:.0f}]  recall {100 * r:5.1f}% [{100 * lo_r[0]:.0f}-{100 * lo_r[1]:.0f}]")
