#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Reads a paper's own results on a benchmark from its (arXiv HTML) tables.

Layers, each cheap and independent so they can check each other:
  1. rules   (no model): header rows, which column holds which metric, the split a column or table is
             about, which rows look like the paper's own method.
  2. model   (one table per call, a few thousand tokens): the same three judgements plus tags
             (test-time augmentation, ensemble, future frames, extra data, privileged). The model only
             returns row and column numbers; the numbers themselves are read from the cells, so a number
             can never be misspelled or invented.
  3. decide  (no model): accept a result only where the layers agree and the checks pass.

analyse_table() runs layers 1 and 2 and returns everything the decision step needs; model answers are
cached on disk, so decision policies can be compared without new calls.
"""
import hashlib
import threading
import os
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import html_tables as ht  # noqa: E402
import llm  # noqa: E402

LB = HERE.parent
CACHE = LB / "data" / "llm_cache"

CITE = re.compile(r"\[\s*\d+(?:\s*[,\-–]\s*\d+)*\s*\]|\([A-Z][A-Za-z\-]+(?: et al\.?)?,? ?\d{4}\)")
OURS = re.compile(r"\bours?\b|\bour (?:method|model|approach)\b", re.I)
NUM = re.compile(r"^[-+]?\d+(?:\.\d+)?$")
MARKS = "†‡*⋆•◦∗#§¶♯♭✓✗×"
SPLIT_WORDS = {"val": re.compile(r"\bval(?:idation)?\b|\bvalid\b", re.I), "test": re.compile(r"\btest\b|\bhidden test\b", re.I)}


# ----------------------------------------------------------------------------- numbers and headers

def cell_number(text):
    """The leading number of a cell ('47.30 ± 5.72' -> 47.3, '98.3%' -> 98.3); None for anything else
    (dashes, words, 'a/b' pairs)."""
    t = (text or "").replace("%", "").replace(",", ".").strip().strip(MARKS).strip()
    t = re.split(r"\s*(?:±|\+/-|\(|\+-)\s*", t)[0].strip().strip(MARKS).strip()
    if re.search(r"\d\s*/\s*\d", t):
        return None
    return float(t) if NUM.match(t) else None


PAIR = re.compile(r"^[-+]?\d+(?:\.\d+)?\s*/\s*[-+]?\d+(?:\.\d+)?$")


def looks_numeric(text):
    """A cell that holds a number: '47.3', '98.3%', '47.3 ± 0.5', '42.1 (+0.2)', or a pair '72.3/71.7'."""
    t = (text or "").replace("%", "").replace(",", ".").strip().strip(MARKS).strip()
    head = re.split(r"\s*(?:±|\+/-|\(|\+-)\s*", t)[0].strip().strip(MARKS).strip()
    return bool(NUM.match(head)) or bool(PAIR.match(head))


def all_numbers(text):
    """Every number printed in a cell (a pair gives two)."""
    return [float(x.replace(",", ".")) for x in re.findall(r"[-+]?\d+(?:[.,]\d+)?", text or "")]


def is_data_row(row):
    cells = [c["t"] for c in row[1:] if c["t"] and not c["x"]] or [c["t"] for c in row[1:] if c["t"]]
    if not cells:
        return False
    nums = sum(1 for t in cells if looks_numeric(t))
    return nums >= 2 and nums >= 0.25 * len(cells)     # tables with several descriptor columns (backbone, modality) have few numbers


def header_rows(grid):
    for i, row in enumerate(grid):
        if is_data_row(row):
            return list(range(i)) if i > 0 else []
    return []


def column_headers(grid, hrows):
    """Header text per column: the non-repeated header cells above it, joined."""
    out = []
    for c in range(len(grid[0])):
        parts = []
        for r in hrows:
            t = grid[r][c]["t"]
            if t and (not parts or parts[-1] != t):
                parts.append(t)
        out.append(" | ".join(parts))
    return out


def normalise_header(text):
    t = re.sub(r"[↑↓⇑⇓]|\\uparrow|\\downarrow|\\times|\\dagger", " ", text)
    return re.sub(r"\s+", " ", t).strip()


def metric_pattern(metric):
    """Regex for a column header: the metric label (tokens in order) or an explicit alias list."""
    pats = list(metric.get("aliases") or [])
    label = metric["label"]
    toks = [re.escape(t) for t in re.split(r"[\s.]+", label) if t]
    if toks:
        pats.append(r"(?<![A-Za-z0-9])" + r".{0,25}?".join(toks) + r"(?![A-Za-z])")
    return re.compile("|".join(pats), re.I)


def rule_columns(bench, headers):
    """{column index: metric id} for headers that match exactly one metric of the board."""
    pats = {m["id"]: metric_pattern(m) for m in bench["metrics"] if m.get("paper", True)}
    out = {}
    for c, h in enumerate(headers):
        if c == 0 or not h:
            continue
        hits = [mid for mid, p in pats.items() if p.search(normalise_header(h))]
        if len(hits) > 1:      # prefer the most specific (longest) label
            hits.sort(key=lambda mid: -len(next(m["label"] for m in bench["metrics"] if m["id"] == mid)))
            top = hits[0]
            if len(next(m["label"] for m in bench["metrics"] if m["id"] == top)) > len(next(m["label"] for m in bench["metrics"] if m["id"] == hits[1])):
                hits = [top]
        if len(hits) == 1:
            out[c] = hits[0]
    return out


def split_of(text):
    v, t = bool(SPLIT_WORDS["val"].search(text)), bool(SPLIT_WORDS["test"].search(text))
    if v and not t:
        return "val"
    if t and not v:
        return "test"
    return None


def rule_col_split(table, headers, cols):
    """Split per mapped column: from the header, else from caption and notes (one split for the table)."""
    tsplit = split_of(table["caption"]) or split_of(table["notes"])
    out = {}
    for c in cols:
        out[c] = split_of(headers[c]) or tsplit or "unknown"
    return out


def acronyms(title):
    head = re.split(r"[:\-–—]", title, 1)[0]
    words = {w.lower() for w in re.findall(r"[A-Za-z0-9À-ɏ\*+\.]{3,}", head)}
    return {re.sub(r"[^a-z0-9]", "", w) for w in words if re.sub(r"[^a-z0-9]", "", w)}


def rule_own_rows(table, title, hrows):
    """Rows that look like the paper's own method, with the signals that say so."""
    acr = acronyms(title)
    grid = table["grid"]
    out = {}
    for i in range(len(hrows), len(grid)):
        row = grid[i]
        if not is_data_row(row):
            continue
        label = row[0]["t"]
        low = re.sub(r"[^a-z0-9]", "", label.lower())
        sig = []
        if OURS.search(label):
            sig.append("ours")
        if low and any(a in low for a in acr if len(a) >= 3):
            sig.append("name")
        if row[0]["g"]:
            sig.append("shaded")
        if row[0]["b"]:
            sig.append("bold")
        if label and not CITE.search(label):
            sig.append("no_cite")
        out[i] = sig
    # In a table where most rows cite other work, an uncited row is the paper's own.
    cited = [bool(CITE.search(grid[i][0]["t"])) for i in out]
    if cited and sum(cited) >= 0.6 * len(cited):
        for i, c in zip(out, cited):
            if not c and grid[i][0]["t"]:
                out[i].append("uncited")
    return out


# ----------------------------------------------------------------------------- the model layer

PROMPT = """You read ONE results table from a research paper for an automatic leaderboard.

Benchmark: {dataset}, task "{task}". {description}
Wanted metrics (id: label): {metrics}
Paper: {title}
{context}
TABLE (rows numbered from 0; cells separated by |; ~ repeats a spanning cell; **bold**, [[shaded]]; header cells carry [column number]):
{table}

Return ONLY one JSON object, no prose:
{{"role": "main_results" | "ablation" | "other_benchmark" | "not_results",
 "columns": {{"<column number>": "<metric id>"}},
 "standard_protocol": true | false | null,
 "split_evidence": "<a few words copied exactly from the caption, notes, a header cell, a section row of the table or the context sentences that state the split>" | null,
 "col_split": {{"<column number>": "val" | "test" | "other" | "unknown"}},
 "row_split": {{"<row number>": "val" | "test" | "other" | "unknown"}},
 "own_rows": [{{"row": <row number>, "tta": true|false|null, "ensemble": true|false|null, "future_frames": true|false|null, "extra_data": true|false|null, "privileged": true|false|null}}],
 "why": "at most 12 words"}}

Rules:
- Read the caption first: it usually states the split, the protocol, what the markers and abbreviations mean ("-E means ensemble and TTA") and whether the table is an ablation.
- "main_results": the table compares the paper's own method with other named methods, or lists its final results, on this benchmark. "ablation": it varies or removes parts of the method, adds components step by step, or uses reduced or non-standard settings (for example a fraction of the training data). "other_benchmark": a different dataset or task. "not_results": no benchmark numbers, or an efficiency, runtime, memory or parameter-count table.
- "split_evidence": required whenever any split is val or test. It must be words that really appear in the caption, notes, a header cell, a section row of the table or the context sentences, and they must say val, validation or test. Do not use outside knowledge about the benchmark: if the paper does not state the split, use "unknown" and null here.
- "columns": map a column only when its header states one of the wanted metrics. Use the column numbers shown in the header cells. Leave unmapped columns out. Do not output any table numbers.
- "standard_protocol": false when the numbers come from a non-standard protocol: reduced training data or label fractions, domain adaptation or transfer between datasets, a different or self-generated label set, linear probing or frozen features, zero-shot transfer, a smaller-scale ablation setup. true when they follow the benchmark's usual protocol (official split, official labels, full training data); null if you cannot tell.
- "col_split": for each mapped column, the split its numbers are for, from the headers, caption, notes and context: "val" (validation set), "test" (test set, test server, hidden test, the organisers' leaderboard), "other" when the numbers use a non-standard protocol (reduced training data or label fractions, domain adaptation, a different label set, linear probing, zero-shot transfer to this dataset), "unknown" if nothing states it.
- "row_split": only for own rows whose split is set per row, for example by a section row inside the table ("Validation set", "Test set") or by the row label; leave it out when the columns already say it.
- "own_rows": rows that report the paper's OWN method and its variants (other backbones, resolutions, "-E", test-time augmentation, ensembles, with or without extra data or future frames). Rows of other papers' methods are not own, even if re-run by the authors. Rows that remove or add one component of the method ("w/o X", "+ X", "without X", build-up steps) are ablation steps, not own results, unless the row is the full final model. A row without a citation number, marked "ours" or shaded is usually own; check against the paper title. Empty list if the table is not main_results.
- Tags: true or false only if the row label, a footnote or the caption states it; otherwise null.
"""


def render_for_llm(table, hrows, max_rows=70):
    grid = table["grid"]
    lines = [f"{table['label'] or table['id']}: {table['caption']}"]
    keep = list(range(min(len(grid), max_rows)))
    if len(grid) > max_rows:
        keep = list(range(max_rows - 12)) + list(range(len(grid) - 12, len(grid)))
    last = -1
    for i in keep:
        if i != last + 1:
            lines.append("...")
        last = i
        cells, prev = [], None
        for ci, c in enumerate(grid[i]):
            t = c["t"] if not (c["x"] and c["t"] == prev) else "~"
            prev = c["t"]
            if c["b"] and t not in ("", "~"):
                t = f"**{t}**"
            if c["g"] and t not in ("", "~"):
                t = f"[[{t}]]"
            if i in hrows and t not in ("", "~"):
                t = f"[{ci}]{t}"
            cells.append(t)
        lines.append(f"{i}: " + " | ".join(cells))
    if table.get("notes"):
        lines.append("NOTES: " + table["notes"][:400])
    return "\n".join(lines)


def context_sentences(html_text, dataset_words, limit=5):
    """Sentences of the paper's text that say which split is evaluated: they name the dataset (or an
    evaluation verb) together with val, validation or test. Sentences that report results come first."""
    text = re.sub(r"\s+", " ", html_text)
    scored = []
    for s in re.split(r"(?<=[.!?]) ", text):
        if len(s) > 380 or not re.search(r"\b(val|validation|valid|test)\b", s, re.I):
            continue
        low = s.lower()
        ds = any(w in low for w in dataset_words)
        verb = bool(re.search(r"\b(evaluat|report|result|perform|benchmark|submit|leaderboard|server)", low))
        if ds or verb:
            scored.append((-(2 * ds + verb), len(scored), s.strip()))
    scored.sort()
    return [s for _, _, s in scored[:limit]]


_export_lock = threading.Lock()


def llm_export(folder, key, model, prompt, tag):
    """Append one prompt to <folder>/pending.jsonl unless it is there already."""
    path = Path(folder) / "pending.jsonl"
    with _export_lock:
        path.parent.mkdir(parents=True, exist_ok=True)
        seen = {json.loads(l)["key"] for l in path.read_text(encoding="utf-8").splitlines() if l.strip()} if path.exists() else set()
        if key not in seen:
            with path.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"key": key, "model": model, "tag": tag, "prompt": prompt}, ensure_ascii=False) + chr(10))


def model_call(prompt, model, tag):
    key = hashlib.sha1((model + "|" + prompt).encode("utf-8")).hexdigest()[:20]
    f = CACHE / f"{key}.json"
    if f.exists():
        rec = json.loads(f.read_text(encoding="utf-8"))
        return rec["answer"], rec.get("usage", {}), True
    export = os.environ.get("LLM_EXPORT")
    if export:
        # collect the prompts that need a model instead of calling one (llm_bridge.py): nothing is answered, so the caller
        # sees the same "no answer" as for a failed call and tries again next time
        llm_export(export, key, model, prompt, tag)
        return None, {}, False
    answer, usage = llm.ask_json(prompt, model=model, tag=tag)
    if answer is not None:
        CACHE.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"answer": answer, "usage": usage}, ensure_ascii=False), encoding="utf-8")
    return answer, usage, False


def board_description(bench):
    """What the reader is told about the board: its description and, when the board has one, what looks like it
    but is not (benchmarks.json "not_this", for example scene completion next to point-wise segmentation)."""
    text = (bench.get("description") or "")[:400]
    if bench.get("not_this"):
        text += " NOT this benchmark: " + bench["not_this"]
    return text


def metrics_text(bench):
    return "; ".join(f"{m['id']}: {m['label']}" for m in bench["metrics"] if m.get("paper", True))


def clean_model_answer(ans, table, hrows):
    """Keep only well-formed claims: existing columns and rows."""
    if not isinstance(ans, dict):
        return None
    grid = table["grid"]
    width = len(grid[0])
    cols, csplit = {}, {}
    for k, v in (ans.get("columns") or {}).items():
        try:
            c = int(k)
        except ValueError:
            continue
        if 0 < c < width and isinstance(v, str):
            cols[c] = v
    for k, v in (ans.get("col_split") or {}).items():
        try:
            c = int(k)
        except ValueError:
            continue
        if c in cols and v in ("val", "test", "other", "unknown"):
            csplit[c] = v
    rsplit = {}
    for k, v in (ans.get("row_split") or {}).items():
        try:
            r_ = int(k)
        except ValueError:
            continue
        if v in ("val", "test", "other", "unknown"):
            rsplit[r_] = v
    rows = {}
    for r in ans.get("own_rows") or []:
        if isinstance(r, dict) and isinstance(r.get("row"), int) and len(hrows) <= r["row"] < len(grid):
            rows[r["row"]] = {k: r.get(k) for k in ("tta", "ensemble", "future_frames", "extra_data", "privileged")}
    return {"role": ans.get("role"), "standard_protocol": ans.get("standard_protocol"),
            "split_evidence": ans.get("split_evidence") if isinstance(ans.get("split_evidence"), str) else None, "columns": cols, "col_split": csplit, "row_split": rsplit, "own_rows": rows, "why": ans.get("why", "")}


def analyse_table(table, bench, title, ctx, models=("haiku",), call=True):
    grid = table["grid"]
    hrows = header_rows(grid)
    headers = column_headers(grid, hrows)
    rcols = rule_columns(bench, headers)
    rec = {"table": table["id"], "context": list(ctx or []), "hrows": hrows, "headers": headers, "rule_columns": rcols,
           "rule_col_split": rule_col_split(table, headers, rcols), "rule_rows": rule_own_rows(table, title, hrows), "models": {}}
    if not hrows or not call:
        return rec
    prompt = PROMPT.format(dataset=bench["dataset"], task=bench["task"], description=board_description(bench), metrics=metrics_text(bench), title=title,
                           context=("Evaluation context from the paper: " + " ".join(ctx) + "\n") if ctx else "",
                           table=render_for_llm(table, hrows))
    rec["prompt_chars"] = len(prompt)
    for m in models:
        ans, usage, cached = model_call(prompt, m, f"table:{bench['id']}:{table['id']}")
        rec["models"][m] = {"answer": clean_model_answer(ans, table, hrows), "usage": usage, "cached": cached}
    return rec
