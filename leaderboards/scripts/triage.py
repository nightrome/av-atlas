#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Stage 1 of the table reader: which tables of a paper could hold results on a benchmark.

Every table with numbers is a candidate (this alone reaches every gold result, at about 7 tables a
paper). One cheap model call per paper then reads a one-line skeleton of each candidate (caption,
header, first rows) and keeps the ones that could report the benchmark's results on any split or
protocol, erring on the side of keeping a table. Nothing here is specific to a benchmark: the board is
described by its dataset, task, metrics and the free-text description in benchmarks.json.
"""
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import read_tables as rt  # noqa: E402

PROMPT = """You help build an automatic leaderboard from research papers.

Benchmark: {dataset}, task "{task}".
{description}
Metrics of the benchmark (id: label): {metrics}

Paper: {title}

Below is a short skeleton of every table in the paper that contains numbers: its id, caption, header text and the first rows (cells separated by |).

{skeletons}

Which tables could contain this paper's own results on this benchmark, on any split (validation, test or another) and under any protocol? Include a table when it might: results tables that compare methods, tables that list the paper's own results, ablations or analyses that also report the benchmark's metrics. Leave out tables that are clearly about another dataset or task, or that show only runtimes, parameter counts, dataset statistics or hyper-parameters. When unsure, include the table.

Return ONLY one JSON object: {{"relevant": ["<table id>", ...]}}"""


def numeric_tables(paper):
    return [t for t in paper["tables"] if sum(1 for r in t["grid"] if rt.is_data_row(r)) >= 2]


def skeleton(table, rows=3, cell_chars=18, max_cols=9):
    grid = table["grid"]
    hrows = rt.header_rows(grid)
    heads = rt.column_headers(grid, hrows) if hrows else []
    head = " | ".join(h[:30] for h in heads[:max_cols] if h) if heads else ""
    body = []
    for r in grid[len(hrows):][:rows]:
        body.append(" | ".join(c["t"][:cell_chars] for c in r[:max_cols]))
    cap = table["caption"][:700]      # the caption states the split, protocol and abbreviations: keep (nearly) all of it
    return (f"[{table['id']}] {cap}\n    header: {head}\n" + "".join(f"    row: {b}\n" for b in body) +
            f"    ({len(grid)} rows)")


def triage_prompt(paper, bench, tables):
    return PROMPT.format(dataset=bench["dataset"], task=bench["task"],
                         description=(bench.get("description") or "")[:400],
                         metrics="; ".join(f"{m['id']}: {m['label']}" for m in bench["metrics"] if m.get("paper", True)),
                         title=paper["title"], skeletons="\n".join(skeleton(t) for t in tables))


def triage(paper, bench, model="haiku"):
    """(relevant table ids, usage). Falls back to every numeric table when the model gives no usable answer."""
    tables = numeric_tables(paper)
    if len(tables) <= 1:
        return [t["id"] for t in tables], {}
    prompt = triage_prompt(paper, bench, tables)
    ans, usage, _ = rt.model_call(prompt, model, f"triage:{bench['id']}")
    ids = {t["id"] for t in tables}
    if not isinstance(ans, dict) or not isinstance(ans.get("relevant"), list):
        return [t["id"] for t in tables], usage
    return [i for i in ans["relevant"] if i in ids], usage
