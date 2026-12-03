#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Reads the public AV2 Scene Flow Challenge leaderboard (https://sceneflow.argoverse.org/), a plain HTML
page with one summary table and, per method, "details" tables for two distance ranges.

parse(html) -> list of rows:
  {rank, name, project_url, team, date, notes, summary: {column: value},
   details: {"0-35 m": {metric: {dataset: value}}, "35-70 m": {...}}}
Run directly on a saved page to print the result.
"""
import html as htmllib
import json
import re
import sys


def text(fragment):
    return htmllib.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", fragment))).strip()


def num(s):
    try:
        return float(s)
    except (TypeError, ValueError):
        return None


def cells(row_html):
    return re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row_html, re.S)


def parse_details(block):
    out = {}
    for head, table in re.findall(r'<h4 class="distance-header">(.*?)</h4>\s*(<table.*?</table>)', block, re.S):
        rng = text(head).replace("Distance range:", "").strip()
        rows = re.findall(r"<tr>(.*?)</tr>", table, re.S)
        if not rows:
            continue
        datasets = [text(c) for c in cells(rows[0])][1:]
        metrics = {}
        for r in rows[1:]:
            cs = [text(c) for c in cells(r)]
            if len(cs) != len(datasets) + 1:
                continue
            metrics[cs[0]] = {d: num(v) for d, v in zip(datasets, cs[1:])}
        out[rng] = metrics
    return out


def parse(page):
    start = page.find('<table class="leaderboard-table">')
    body = page[start:]
    head = re.search(r"<thead>(.*?)</thead>", body, re.S).group(1)
    columns = [text(c) for c in cells(head)]
    rows = []
    # each method is a <tr> with class-less opening followed by its details row
    pieces = re.split(r'(?=<tr>\s*<td class="rank">)', body)
    for piece in pieces[1:]:
        top = re.search(r"<tr>(.*?)</tr>", piece, re.S).group(1)
        tds = re.findall(r"<td[^>]*>(.*?)</td>", top, re.S)
        if len(tds) < len(columns) - 1:
            continue
        link = re.search(r'href="([^"]+)"', tds[1])
        notes = re.search(r"Notes:</strong>\s*<p[^>]*>(.*?)</p>", piece, re.S)
        name = text(re.sub(r"<a .*?</a>", "", tds[1], flags=re.S))
        summary = {}
        for col, c in zip(columns[3:-2], tds[3:]):
            summary[col] = num(text(c))
        rows.append({
            "rank": int(text(tds[0])) if text(tds[0]).isdigit() else None,
            "name": name,
            "project_url": link.group(1) if link else None,
            "team": text(tds[2]),
            "date": text(tds[len(columns) - 2]),
            "notes": text(notes.group(1)) if notes else "",
            "summary": summary,
            "details": parse_details(piece),
        })
    return rows


if __name__ == "__main__":
    rows = parse(open(sys.argv[1], encoding="utf-8").read())
    print(len(rows), "methods")
    print(json.dumps(rows[0], indent=1)[:2500])
    print(sorted({k for r in rows for rng in r["details"].values() for k in rng}))
