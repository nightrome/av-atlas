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
    """Flags for a row whose numbers cannot all be right: a fraction metric above 100 or below 0, and the
    nuScenes detection identity NDS = (5 mAP + sum(1 - min(1, TP error))) / 10. Each metric may be printed
    as a fraction or a percent on its own (papers mix them), so scales are judged per metric."""
    flags = []
    units = {m["id"]: m.get("unit") for m in bench["metrics"]}
    if any(units.get(k) == "fraction" and (v > 100 or v < 0) for k, v in vals.items()):
        flags.append("range")
    if bench["id"] == "nuscenes-detection" and "nds" in vals and "map" in vals and all(k in vals for k in NDS_PARTS):
        frac = lambda v: v / 100.0 if v > 1.5 else v
        tp = [vals[k] for k in NDS_PARTS]
        if max(tp) > 5:                       # error terms printed times 100
            tp = [v / 100.0 for v in tp]
        ident = (5 * frac(vals["map"]) + sum(1 - min(1.0, v) for v in tp)) / 10
        if abs(ident - frac(vals["nds"])) > 0.003:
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


def row_label(row):
    """The first of a row's leading cells that is text, not a rank number. Only a guess at the method name: a table
    can put a class, a threshold or a group heading first. decide_table uses method_label, which knows the table."""
    for c in row[:4]:
        if c["t"] and not rt.looks_numeric(c["t"]):
            return c["t"]
    return row[0]["t"]


# A column header that says the column holds the methods. Several leading columns can hold text (a group heading, a class, a
# dataset, a protocol, then the method), and the header of the right one is what tells them apart.
METHOD_HEADER = re.compile(r"\b(?:methods?|models?|approach(?:es)?|planners?|algorithms?|networks?|architectures?|frameworks?|"
                           r"detectors?|trackers?|baselines?|systems?|techniques?|schemes?|solutions?|submissions?|teams?|entries|names?)\b", re.I)
# Text that states a quantity or a setting as a whole, not a name. A QUANTITY is a number with a short suffix ("1.5 m", "26.3M",
# "8B", "20 fps"); an ASSIGNMENT is a setting written out ("IoUthres = 0.25", "Car@IoU 0.7", "60 x 30 m"). A name with a setting
# inside ("CLLD (a=1)", "Ours, l=0.3") is still a name.
QUANTITY = re.compile(r"^[-+]?\d[\d.,]*\s*[A-Za-z%\u00b0]{0,3}\.?$")
ASSIGNMENT = re.compile(r"^\d[\d.,]*\s*[\u00d7x]\s*\d[\d.,]*\s*[A-Za-z]{0,2}$"
                        r"|^[A-Za-z][A-Za-z0-9 ]{0,24}?\s*[=@:]\s*[A-Za-z ]{0,8}[-+]?\d[\d.,]*\s*[A-Za-z%\u00b0]{0,3}$")
ZERO_WIDTH = re.compile("[\u200b\u200c\u200d\ufeff]")


def is_setting(text):
    t = ZERO_WIDTH.sub("", text or "").strip()
    return bool(QUANTITY.search(t) or ASSIGNMENT.search(t))


def names_a_method(text):
    """Could the cell text be a method's name: it has letters or digits, is no number, and states no quantity or setting."""
    t = ZERO_WIDTH.sub("", text or "").strip()
    return bool(t) and bool(re.search(r"\w", t)) and not rt.looks_numeric(t) and not is_setting(t)


def label_column(rec, grid):
    """The index of the column that holds the method names: among the four leading columns, those whose header (its lowest
    row: a heading above a group of columns is not what the column holds) names a method and whose cells are mostly text, the one
    with the fewest blank cells (the others are continuation columns of a group, such as a model family), the leftmost
    on a tie. None when no header says so."""
    body = grid[len(rec.get("hrows") or []):]
    found = []
    for c, h in enumerate((rec.get("headers") or [])[:4]):
        if h and METHOD_HEADER.search(rt.normalise_header(h.split(" | ")[-1])):
            cells = [r[c]["t"] for r in body if c < len(r)]
            texts = [x for x in cells if x]
            if texts and sum(1 for x in texts if not rt.looks_numeric(x)) * 2 >= len(texts):
                found.append((len(cells) - len(texts), c))
    return min(found)[1] if found else None


def method_label(grid, i, col=None):
    """The method name of row i, or None when the row names none (a row must then be left out, never given another cell's text).
    With the method column known (label_column), its cell. Without it, the first leading text cell that is not
      - the text of a cell that spans several rows: that is a heading of a group of rows (a class, a planner family, a split),
        whether this is a row it is carried down into or the one where it starts (the next row leaves the cell blank);
      - a number, a symbol, or a quantity or setting (names_a_method).
    A heading that is the only text of its row still names the row (a method whose rows differ in size or backbone), unless the
    row states a setting next to it (a class with a threshold per row): then the heading is a class and the row names no method."""
    row = grid[i]
    if col is not None:
        t = row[col]["t"] if col < len(row) else ""
        return t if names_a_method(t) else None
    nxt = grid[i + 1] if i + 1 < len(grid) else None
    heading, setting = None, False
    for k, c in enumerate(row[:4]):
        t = c["t"]
        if not names_a_method(t):
            setting = setting or bool(ASSIGNMENT.search(ZERO_WIDTH.sub("", t).strip()))
            continue
        spans = c["x"] or (nxt is not None and k < len(nxt) and ((nxt[k]["x"] and nxt[k]["t"] == t) or
                                                                  (not nxt[k]["t"] and any(c2["t"] and not rt.looks_numeric(c2["t"]) for c2 in nxt[k + 1:4]))))
        if spans:
            heading = heading or t                # the next row carries the same text down, or leaves the cell blank under it and has its own name
            continue
        return t
    return heading if heading and not setting else None


SPLIT_WORD =re.compile(r"(?:^|[^a-z])(val|valid|validation|test|testing)(?:$|[^a-z])", re.I)


def squash_text(text):
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


SPLIT_KINDS = {"train": re.compile(r"\btrain(?:ing)?\b", re.I), "val": re.compile(r"\bval(?:id(?:ation)?)?\b", re.I),
               "test": re.compile(r"\btest(?:ing)?\b", re.I)}
COUNT_RE = re.compile(r"\d[\d,.]*\s*k?\s+(?:[\w-]+\s+){0,2}(?:scenes?|samples?|sequences?|frames?|images?|clips?|instances?|scans?|logs?|"
                      r"trajectories|videos?|routes?|episodes?|keyframes?|annotations?)\b", re.I)
DESCRIBES = re.compile(r"\b(contains?|consists?\s+of|comprises?|provides?|includes?|has|have|is\s+(?:split|divided)\s+into|are\s+(?:split|divided)\s+into|"
                       r"(?:split|divided)\s+into|composed\s+of|made\s+up\s+of)\b", re.I)


def says_which_split_is_evaluated(sentence):
    """A sentence of the paper's text can prove the split of a table unless it only describes the dataset. A
    description lists how the dataset is divided ("700 training scenes and 150 validation scenes", the sizes of
    the train, val and test parts) or says what it contains ("the validation set has 6,019 samples"); that
    tells nothing about which part the paper's numbers are for."""
    counted = bool(COUNT_RE.search(sentence))
    kinds = sum(1 for p in SPLIT_KINDS.values() if p.search(sentence))
    if counted and kinds >= 2:
        return False
    return not (counted and DESCRIBES.search(sentence))


# Words that show the hidden test set without saying "test": a result from an evaluation server or a leaderboard
# is a test result. They count for a test claim only.
TEST_HINT = re.compile(r"(?:evaluation|test|submission|online|official) server|leaderboard|hidden|held[- ]out|secret", re.I)


def says_split(quote, split, split_words=None):
    """Does the quoted phrase name the split it is evidence for: the words val, validation or test, for a test claim
    also a server or leaderboard phrase, and any split name the board lists ({"test": ["navtest"]})."""
    if SPLIT_WORD.search(quote):
        return True
    if split == "test" and TEST_HINT.search(quote):
        return True
    low = quote.lower()
    return any(w.lower() in low for w in (split_words or {}).get(split, []))


def evidence_ok(quote, table, rec, split=None, split_words=None):
    """The words a model gives as proof of a val or test split really occur in the table's own text (caption,
    notes, a header or section cell) or in a sentence of the paper that is about evaluating, and they name the
    split: val, validation or test, a server or leaderboard phrase for a test claim, or a split name from the
    board's data. split is the claimed split; without it only the plain words count."""
    if not quote or not (says_split(quote, split, split_words) if split else SPLIT_WORD.search(quote)):
        return False
    q = squash_text(quote)
    if not q:
        return False
    own = [table["caption"], table["notes"], table.get("section", "")] + [c["t"] for row in table["grid"] for c in row]
    if f" {q} " in f" {squash_text(' '.join(own))} ":
        return True
    return any(f" {q} " in f" {squash_text(s)} " and says_which_split_is_evaluated(s) for s in rec.get("context", []))


def scan_split(rec, bench, policy):
    """The split a scan of the whole paper (find_splits.py) gives a table whose own text did not say it, or None. Every model
    of the policy must have found val or test for the table, the same one, and each claim is checked again here: the quoted
    words occur in the sentence it names, name a split, and the sentence is about evaluating, not about how the dataset is
    divided. policy["scan_split"] switches it on."""
    scan = rec.get("scan")
    if not policy.get("scan_split") or not scan:
        return None
    found = set()
    for m in [s for s in policy.get("split", []) if s != "rules"]:
        c = scan.get(m)
        if not c or c.get("split") not in ("val", "test") or not c.get("sentence") or not c.get("evidence"):
            return None
        q = squash_text(c["evidence"])
        if not q or f" {q} " not in f" {squash_text(c['sentence'])} " or not says_split(c["evidence"], c["split"], bench.get("split_words")):
            return None
        if not says_which_split_is_evaluated(c["sentence"]):
            return None
        found.add(c["split"])
    return found.pop() if len(found) == 1 else None


def vote(rec, model, value):
    """A model's val or test claim only counts when its evidence checks out (when the policy asks for it)."""
    if value in ("val", "test") and rec.get("_ev") is not None and not rec["_ev"].get(model, {}).get(value, True):
        return "unknown"
    return value


def row_descr(row, label=None):
    """Short setup text of a row: its text cells other than the method name (backbone, modality, input...)."""
    label = row_label(row) if label is None else label
    parts = []
    for c in row:
        t = c["t"]
        if t and not c["x"] and t != label and not rt.looks_numeric(t) and t not in ("-", "—", "✓", "✗") and t not in parts:
            parts.append(t)
    return " ".join(parts)[:48]


def row_split_vote(rec, policy, i):
    """A split set for one row (a section row such as 'Test set' inside the table): the split the models
    agree on, None when none states one, "conflict" when they disagree."""
    votes = set()
    for s in policy.get("split", ["rules", "haiku"]):
        if s == "rules":
            continue
        a = model_view(rec, s)
        if a and a.get("row_split", {}).get(i) not in (None, "unknown"):
            v = vote(rec, s, a["row_split"][i])
            if v != "unknown":
                votes.add(v)
    if not votes:
        return None
    return votes.pop() if len(votes) == 1 else "conflict"


def rule_rows_strong(rec, broad=False):
    """Own-row candidates from the rules: uncited rows that carry the paper's name or "ours"; with
    broad=True also uncited rows in a table where most other rows are cited."""
    return {r for r, sig in rec["rule_rows"].items()
            if "no_cite" in sig and (any(s in sig for s in STRONG) or (broad and "uncited" in sig))}


def int_keys(d):
    return {int(k): v for k, v in (d or {}).items()}


def normalise_analysis(rec):
    """JSON stores dict keys as strings; the decision step works with integer row and column numbers."""
    rec["rule_columns"] = int_keys(rec.get("rule_columns"))
    rec["rule_col_split"] = int_keys(rec.get("rule_col_split"))
    rec["rule_rows"] = int_keys(rec.get("rule_rows"))
    for m in rec.get("models", {}).values():
        a = m.get("answer")
        if a:
            a["columns"], a["col_split"], a["own_rows"] = int_keys(a.get("columns")), int_keys(a.get("col_split")), int_keys(a.get("own_rows"))
            a["row_split"] = int_keys(a.get("row_split"))
    return rec


def model_view(rec, name):
    m = rec["models"].get(name)
    return m["answer"] if m and m.get("answer") else None


def row_values(row, cols, splits, rsp):
    """{split: {metric: value}} and the printed texts for one table row."""
    by_split, texts = {}, {}
    if rsp == "conflict":
        return by_split, texts
    for c, mid in cols.items():
        sp = rsp or splits.get(c)
        v = rt.cell_number(row[c]["t"]) if c < len(row) else None
        if sp is None or v is None:
            continue
        by_split.setdefault(sp, {})[mid] = v
        texts.setdefault(sp, {})[mid] = row[c]["t"]
    return by_split, texts


def anchor_counts(rec, table, bench, cols, splits, policy, skip_rows, refs):
    """How many rows of the table other than skip_rows (the candidate own rows) agree with a known
    reference entry on at least two metrics. These baseline rows tie the table to the benchmark: the column
    mapping and the split are the ones the reference uses.
    Returns ({predicted split: rows matching a reference of that split or of unknown split},
             {reference split: rows matching a reference of that split})."""
    by_pred, by_ref = {}, {}
    if not refs:
        return by_pred, by_ref
    grid = table["grid"]
    for i in range(len(rec["hrows"]), len(grid)):
        if i in skip_rows or not rt.is_data_row(grid[i]):
            continue
        by_split, texts = row_values(grid[i], cols, splits, row_split_vote(rec, policy, i))
        for sp, vals in by_split.items():
            if len(vals) < 2:
                continue
            hit = reference_match(vals, bench, [r for r in refs if r["split"] in (sp, "unknown", None)], printed=texts[sp])
            if hit:
                by_pred[sp] = by_pred.get(sp, 0) + 1
            for rs in ("val", "test"):
                if reference_match(vals, bench, [r for r in refs if r["split"] == rs], printed=texts[sp]):
                    by_ref[rs] = by_ref.get(rs, 0) + 1
    return by_pred, by_ref


def decide_table(rec, table, bench, policy, refs=None):
    """Returns (results, reasons). results: [{"table","row","method","split","values","tags"}].
    policy["require_reference"]: keep only rows that another source confirms (see reference_match)."""
    grid = table["grid"]
    rec["_ev"] = None
    if policy.get("require_split_evidence"):
        sw = bench.get("split_words")
        rec["_ev"] = {m: {s: evidence_ok((model_view(rec, m) or {}).get("split_evidence"), table, rec, s, sw) for s in ("val", "test")}
                      for m in rec.get("models", {})}
    sources = policy.get("rows", ["rules", "haiku"])
    col_sources = policy.get("cols", ["rules", "haiku"])
    roles = policy.get("role", ["haiku"])
    reasons = []
    # --- role and dataset checks
    for r in roles:
        a = model_view(rec, r)
        if a is None or a["role"] != "main_results":
            return [], [f"role:{r}"]
    if policy.get("dataset_check", False) and dataset_signal(table, bench) == "no":   # off by default: a fixed list of dataset names does not scale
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
    nonstandard = any((model_view(rec, s) or {}).get("standard_protocol") is False
                      for s in policy.get("split", ["rules", "haiku"]) if s != "rules")
    # --- split per column
    splits = {}
    scanned = scan_split(rec, bench, policy)          # a split the whole paper states for this table
    for c in cols:
        votes = []
        if "rules" in policy.get("split", ["rules", "haiku"]):
            votes.append(rec["rule_col_split"].get(c, "unknown"))
        for s in policy.get("split", ["rules", "haiku"]):
            if s != "rules":
                a = model_view(rec, s)
                votes.append(vote(rec, s, a["col_split"].get(c, "unknown")) if a else "unknown")
        known = {v for v in votes if v != "unknown"}
        if len(known) == 1:
            splits[c] = known.pop()
        elif len(known) > 1:
            splits[c] = None        # conflict: no value for this column
        else:
            splits[c] = scanned or "unknown"
        if nonstandard and splits[c] in ("val", "test", "unknown"):
            splits[c] = "other"       # not the benchmark's protocol: never shown as a val or test result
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
    amin = policy.get("anchor_min", 2)
    anchors, by_ref = anchor_counts(rec, table, bench, cols, splits, policy, set(rows or []), refs or [])
    if policy.get("anchor_split"):
        # a table whose baseline rows match reference entries of one split is a table of that split
        known = [rs for rs in ("val", "test") if by_ref.get(rs, 0) >= amin]
        for c in list(splits):
            if splits[c] == "unknown" and len(known) == 1:
                splits[c] = known[0]
            elif splits[c] in ("val", "test") and by_ref.get(splits[c], 0) == 0 and len(known) == 1 and known[0] != splits[c]:
                splits[c] = None            # the references say the other split: drop rather than guess
                reasons.append("anchor_split_conflict")
        anchors, by_ref = anchor_counts(rec, table, bench, cols, splits, policy, set(rows or []), refs or [])
    lcol = label_column(rec, grid)
    for i in sorted(rows or []):
        row = grid[i]
        label = method_label(grid, i, lcol)
        if label is None:                       # a row that names no method (a class, a threshold, a group heading) is no result
            reasons.append(f"row {i}:no_method_name")
            continue
        by_split, texts = row_values(row, cols, splits, row_split_vote(rec, policy, i))
        tags = {}
        for tm in tag_models[:1]:
            tags = dict(model_view(rec, tm)["own_rows"].get(i, {}))
        for sp, vals in by_split.items():
            flags = check_values(vals, bench)
            if flags and policy.get("checks"):
                reasons.append(f"row {i}:{'+'.join(flags)}")
                continue
            anchored = anchors.get(sp, 0) >= amin
            if policy.get("require_anchor") and not anchored:
                reasons.append(f"row {i}:no_anchor")
                continue
            if policy.get("require_reference") and not reference_match(vals, bench, refs or [], printed=texts[sp]):
                reasons.append(f"row {i}:no_reference")
                continue
            out.append({"table": table["id"], "row": i, "method": label, "split": sp, "values": vals,
                        "printed": texts[sp], "tags": tags, "anchored": anchored, "descr": row_descr(row, label)})
    # the other rows of an accepted table: the methods the paper compares with (read the same way, never listed as results)
    rec["_compared"] = []
    if out:
        own = set(rows or [])
        for i in range(len(rec["hrows"]), len(grid)):
            if i in own or not rt.is_data_row(grid[i]):
                continue
            label = method_label(grid, i, lcol)
            if label is None:
                continue
            by_split, _ = row_values(grid[i], cols, splits, row_split_vote(rec, policy, i))
            for sp, vals in by_split.items():
                rec["_compared"].append({"table": table["id"], "row": i, "method": label, "split": sp, "values": vals})
    return out, reasons
