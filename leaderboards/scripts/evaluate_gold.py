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


def evaluate(preds, gold):
    tp = fp = fn = 0
    errors, misses = [], []
    for key, g in gold.items():
        gv = values_of(g.get("results", []))
        pv = values_of(preds.get(key, {}).get("results", []))
        used = set()
        for k, where in pv.items():
            hit = None
            for gk, gwhere in gv.items():
                if gk == k and (set(where) & set(gwhere) or {w[2] for w in where} & {w[2] for w in gwhere}):
                    hit = gk
                    break
            if hit:
                tp += 1
                used.add(hit)
            else:
                fp += 1
                kind = "value_not_in_gold"
                if any(gk[1:] == k[1:] for gk in gv):
                    kind = "wrong_split_or_row"
                elif any(gk[:2] == k[:2] for gk in gv):
                    kind = "wrong_value"
                errors.append({"pair": key, "kind": kind, "pred": k, "where": where[0]})
        for gk, gwhere in gv.items():
            if gk not in used:
                fn += 1
                misses.append({"pair": key, "gold": gk, "where": gwhere[0]})
    prec = tp / (tp + fp) if tp + fp else None
    rec = tp / (tp + fn) if tp + fn else None
    return {"tp": tp, "fp": fp, "fn": fn, "precision": prec, "recall": rec, "errors": errors, "misses": misses}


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
    return (f"{label:28s} values TP {res['tp']:4d} FP {res['fp']:3d} FN {res['fn']:4d}  "
            f"precision {100 * p:5.1f}% [{100 * lo_p[0]:.0f}-{100 * lo_p[1]:.0f}]  recall {100 * r:5.1f}% [{100 * lo_r[0]:.0f}-{100 * lo_r[1]:.0f}]")
