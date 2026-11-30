#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Decision step of the table reader: from the cached analysis of a table (rules + model answers) to
accepted results. A policy says which layers must agree. No model calls here.

A result is one (row, split) with the values of the board's metrics, read from the cells.
"""
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import read_tables as rt  # noqa: E402

OTHER_DATASETS = re.compile(r"\b(argoverse|av2|waymo|kitti|semantickitti|cityscapes|nuscenes|navsim|carla|occ3d|bdd|once|lyft|"
                            r"nuplan|openscene|modelnet|scannet|coco|imagenet|a2d2|pandaset|apolloscape)\b", re.I)
STRONG = ("name", "ours")


def dataset_signal(table, bench):
    """'yes' if the caption, notes or section name this benchmark's dataset, 'no' if they name only other
    datasets, 'unknown' otherwise."""
    text = " ".join([table["caption"], table["notes"], table["section"]]).lower()
    own = {w.lower() for w in [bench["dataset"], bench.get("dataset_match", "")] if w}
    own |= {w.lower() for w in re.split(r"[\s/]+", bench["dataset"]) if len(w) > 3 and w.lower() not in ("open", "dataset", "leaderboard")}
    if any(o and o in text for o in own):
        return "yes"
    others = {m.group(1).lower() for m in OTHER_DATASETS.finditer(text)}
    return "no" if others else "unknown"


NDS_PARTS = ("mate", "mase", "maoe", "mave", "maae")


def check_values(vals, bench):
    """Flags for a row whose numbers cannot all be right: out of range, fraction metrics printed in two
    scales, and the nuScenes detection identity NDS = (5 mAP + sum(1 - min(1, TP error))) / 10."""
    flags = []
    units = {m["id"]: m.get("unit") for m in bench["metrics"]}
    frac = [v for k, v in vals.items() if units.get(k) == "fraction"]
    if frac:
        big = [v > 1.5 for v in frac]
        if any(big) and not all(big):
            flags.append("scale_mixed")
        if any(v > 100 or v < 0 for v in frac):
            flags.append("range")
    if bench["id"] == "nuscenes-detection" and "nds" in vals and "map" in vals and all(k in vals for k in NDS_PARTS):
        s = 100.0 if vals["nds"] > 1.5 else 1.0
        ident = (5 * vals["map"] / s + sum(1 - min(1.0, vals[k]) for k in NDS_PARTS)) / 10
        if abs(ident - vals["nds"] / s) > 0.003:
            flags.append("nds_identity")
    return flags


def rule_rows_strong(rec):
    return {r for r, sig in rec["rule_rows"].items() if "no_cite" in sig and any(s in sig for s in STRONG)}


def model_view(rec, name):
    m = rec["models"].get(name)
    return m["answer"] if m and m.get("answer") else None


def decide_table(rec, table, bench, policy):
    """Returns (results, reasons). results: [{"table","row","method","split","values","tags"}]"""
    grid = table["grid"]
    sources = policy.get("rows", ["rules", "haiku"])
    col_sources = policy.get("cols", ["rules", "haiku"])
    roles = policy.get("role", ["haiku"])
    reasons = []
    # --- role and dataset checks
    for r in roles:
        a = model_view(rec, r)
        if a is None or a["role"] != "main_results":
            return [], [f"role:{r}"]
    if policy.get("dataset_check", True) and dataset_signal(table, bench) == "no":
        return [], ["dataset"]
    # --- columns
    claims = []
    for s in col_sources:
        if s == "rules":
            claims.append(dict(rec["rule_columns"]))
        else:
            a = model_view(rec, s)
            claims.append(dict(a["columns"]) if a else {})
    cols = {c: m for c, m in claims[0].items() if all(cl.get(c) == m for cl in claims[1:])}
    if policy.get("cols_union_rules") and "rules" not in col_sources:
        pass
    if not cols:
        return [], ["no_columns"]
    # --- split per column
    splits = {}
    for c in cols:
        votes = []
        if "rules" in policy.get("split", ["rules", "haiku"]):
            votes.append(rec["rule_col_split"].get(c, "unknown"))
        for s in policy.get("split", ["rules", "haiku"]):
            if s != "rules":
                a = model_view(rec, s)
                votes.append((a["col_split"].get(c, "unknown")) if a else "unknown")
        known = {v for v in votes if v != "unknown"}
        if len(known) == 1:
            splits[c] = known.pop()
        elif len(known) > 1:
            splits[c] = None        # conflict: no value for this column
        else:
            splits[c] = "unknown"
    # --- rows
    rows = None
    for s in sources:
        if s == "rules":
            cur = rule_rows_strong(rec)
        else:
            a = model_view(rec, s)
            cur = set(a["own_rows"]) if a else set()
        rows = cur if rows is None else rows & cur
    out = []
    tag_models = [m for m in ("sonnet", "haiku") if model_view(rec, m)]
    for i in sorted(rows or []):
        row = grid[i]
        by_split = {}
        for c, mid in cols.items():
            sp = splits.get(c)
            v = rt.cell_number(row[c]["t"]) if c < len(row) else None
            if sp is None or v is None:
                continue
            by_split.setdefault(sp, {})[mid] = v
        tags = {}
        for tm in tag_models[:1]:
            tags = dict(model_view(rec, tm)["own_rows"].get(i, {}))
        for sp, vals in by_split.items():
            flags = check_values(vals, bench)
            if flags and policy.get("checks"):
                reasons.append(f"row {i}:{'+'.join(flags)}")
                continue
            out.append({"table": table["id"], "row": i, "method": row[0]["t"], "split": sp, "values": vals, "tags": tags})
    return out, reasons
