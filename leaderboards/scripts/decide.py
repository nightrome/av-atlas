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


def printed_decimals(v, text=None):
    """Decimals as printed: from the cell text when known ('0.700' has three), else from the float with
    a floor of two (the float 0.7 may have been printed 0.700)."""
    if text:
        m = re.search(r"\d+[.,](\d+)", text)
        return len(m.group(1)) if m else 0
    s = repr(float(v))
    d = len(s.split(".")[1].rstrip("0")) if "." in s and "e" not in s else 6
    return max(d, 2)


def reference_entries(bench, built_dir):
    """Non-paper values of the board's built entries: [{"split", "values": {metric: v}}]. Used as an
    independent check: the official board and PwC were not read from this paper's tables."""
    import json
    path = Path(built_dir) / f"{bench['id']}.json"
    out = []
    if not path.exists():
        return out
    for e in json.loads(path.read_text(encoding="utf-8"))["entries"]:
        vals = {}
        for mid, cell in (e.get("values") or {}).items():
            for src, v in (cell.get("by") or {}).items():
                if src != "paper" and v is not None:
                    vals[mid] = v
                    break
        if vals:
            out.append({"split": e.get("split"), "values": vals, "method": e.get("method")})
    return out


def reference_match(vals, bench, refs, min_metrics=2, printed=None):
    """(matched metrics, entry) for the reference entry that agrees with the row on the most metrics
    and contradicts none; None when no entry agrees on at least min_metrics. `printed` holds the cell
    texts so the tolerance follows the printed precision."""
    printed = printed or {}
    units = {m["id"]: m.get("unit") for m in bench["metrics"]}
    best = None
    for ref in refs:
        n = bad = 0
        for mid, v in vals.items():
            r = ref["values"].get(mid)
            if r is None:
                continue
            scaled = units.get(mid) == "fraction" and v > 1.5
            sv = v / 100.0 if scaled else v
            tol = 10 ** (-printed_decimals(v, printed.get(mid))) / (100.0 if scaled else 1.0) + 1e-9   # one unit of the printed digit: papers round differently
            if abs(sv - r) <= tol:
                n += 1
            else:
                bad += 1
        if bad == 0 and n >= min(min_metrics, len(vals)) and n >= 1 and (best is None or n > best[0]):
            best = (n, ref)
    return best


def rule_rows_strong(rec, broad=False):
    """Own-row candidates from the rules: uncited rows that carry the paper's name or "ours"; with
    broad=True also uncited rows in a table where most other rows are cited."""
    return {r for r, sig in rec["rule_rows"].items()
            if "no_cite" in sig and (any(s in sig for s in STRONG) or (broad and "uncited" in sig))}


def model_view(rec, name):
    m = rec["models"].get(name)
    return m["answer"] if m and m.get("answer") else None


def decide_table(rec, table, bench, policy, refs=None):
    """Returns (results, reasons). results: [{"table","row","method","split","values","tags"}].
    policy["require_reference"]: keep only rows that another source confirms (see reference_match)."""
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
            cur = rule_rows_strong(rec, broad=policy.get("rule_rows") == "broad")
        else:
            a = model_view(rec, s)
            cur = set(a["own_rows"]) if a else set()
        rows = cur if rows is None else rows & cur
    out = []
    tag_models = [m for m in ("sonnet", "haiku") if model_view(rec, m)]
    for i in sorted(rows or []):
        row = grid[i]
        by_split, texts = {}, {}
        for c, mid in cols.items():
            sp = splits.get(c)
            v = rt.cell_number(row[c]["t"]) if c < len(row) else None
            if sp is None or v is None:
                continue
            by_split.setdefault(sp, {})[mid] = v
            texts.setdefault(sp, {})[mid] = row[c]["t"]
        tags = {}
        for tm in tag_models[:1]:
            tags = dict(model_view(rec, tm)["own_rows"].get(i, {}))
        for sp, vals in by_split.items():
            flags = check_values(vals, bench)
            if flags and policy.get("checks"):
                reasons.append(f"row {i}:{'+'.join(flags)}")
                continue
            if policy.get("require_reference") and not reference_match(vals, bench, refs or [], printed=texts[sp]):
                reasons.append(f"row {i}:no_reference")
                continue
            out.append({"table": table["id"], "row": i, "method": row[0]["t"], "split": sp, "values": vals,
                        "printed": texts[sp], "tags": tags})
    return out, reasons
