#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Reads the tables of an arXiv HTML paper (LaTeXML output) into plain structures.

parse_paper(html) -> {"title", "abstract", "tables": [table, ...]}
table = {"id", "label", "caption", "notes", "section", "grid": [[cell, ...], ...]}
cell  = {"t": text, "b": bold, "g": shaded, "r": row span start?, "x": True when the text is repeated from a span}

Spans are expanded so every row has the same number of cells; the first copy of a spanning cell has
"x": False, the repeats "x": True. Needs beautifulsoup4 and lxml (not used by the CI tests).
"""
import re

from bs4 import BeautifulSoup

SPACE = re.compile(r"\s+")
LATEX_SYMBOLS = {"\\uparrow": "↑", "\\downarrow": "↓", "\\dagger": "†", "\\ddagger": "‡", "\\times": "×", "\\star": "⋆",
                 "\\ast": "*", "\\checkmark": "✓", "\\%": "%", "\\pm": "±"}


def clean(text):
    return SPACE.sub(" ", (text or "").replace("\xa0", " ")).strip()


def node_text(node):
    """Text of a node with LaTeX annotations dropped (math keeps its rendered symbols)."""
    for a in node.find_all("annotation"):
        a.decompose()
    for a in node.find_all("annotation-xml"):
        a.decompose()
    return clean(node.get_text(" ", strip=True))


def cell_flags(td):
    text = clean(td.get_text(" ", strip=True))
    bold_len = sum(len(clean(b.get_text(" ", strip=True))) for b in td.find_all(class_=re.compile(r"ltx_font_bold")))
    bold = bool(text) and bold_len >= 0.5 * len(text)
    classes = " ".join(td.get("class") or []) + " " + (td.get("style") or "")
    shaded = bool(re.search(r"ltx_bg_|background-color", classes))
    if not shaded:
        shaded = any(re.search(r"ltx_bg_|background-color", " ".join(x.get("class") or []) + " " + (x.get("style") or ""))
                     for x in td.find_all(True))
    return bold, shaded


def table_grid(table):
    rows = []
    pending = {}      # (row, col) -> cell carried down by a rowspan
    for ri, tr in enumerate(table.find_all("tr")):
        row, ci = [], 0
        cells = tr.find_all(["td", "th"], recursive=False) or tr.find_all(["td", "th"])
        queue = list(cells)
        while queue or (ri, ci) in pending:
            if (ri, ci) in pending:
                row.append(dict(pending.pop((ri, ci)), x=True))
                ci += 1
                continue
            td = queue.pop(0)
            bold, shaded = cell_flags(td)
            text = node_text(td)
            span_c = int(td.get("colspan") or 1)
            span_r = int(td.get("rowspan") or 1)
            cell = {"t": text, "b": bold, "g": shaded, "x": False}
            for k in range(span_c):
                row.append(cell if k == 0 else dict(cell, x=True))
                for rr in range(1, span_r):
                    pending[(ri + rr, ci + k)] = cell
                ci += 1
        rows.append(row)
    width = max((len(r) for r in rows), default=0)
    for r in rows:
        r.extend({"t": "", "b": False, "g": False, "x": True} for _ in range(width - len(r)))
    return [r for r in rows if any(c["t"] for c in r)]


def section_of(fig):
    for prev in fig.find_all_previous(["h2", "h3", "h4"]):
        t = node_text(prev)
        if t:
            return t[:80]
    return ""


def parse_paper(html):
    soup = BeautifulSoup(html, "lxml")
    title = clean(soup.title.get_text()) if soup.title else ""
    abstract = soup.find(class_=re.compile(r"ltx_abstract"))
    paras = [node_text(p) for p in soup.find_all("p", class_=re.compile(r"ltx_p\b"))
             if not p.find_parent(["table", "figure", "figcaption"])]
    out = {"title": title, "abstract": node_text(abstract)[:1500] if abstract else "",
           "body": " ".join(paras)[:200000], "tables": []}
    seen = set()
    for fig in soup.find_all("figure", class_=re.compile(r"ltx_table")):
        cap = fig.find("figcaption")
        label, caption = "", ""
        if cap:
            tag = cap.find(class_=re.compile(r"ltx_tag"))
            label = clean(tag.get_text()).rstrip(":") if tag else ""
            if tag:
                tag.extract()
            caption = node_text(cap)
        tables = [t for t in fig.find_all("table") if not t.find_parent("table")]
        notes_nodes = []
        for el in fig.find_all(["p", "div"], class_=re.compile(r"ltx_(para|p|note|figure_note)|ltx_inline")):
            if not el.find_parent("table") and not el.find_parent("figcaption") and el.name == "p":
                notes_nodes.append(node_text(el))
        notes = clean(" ".join(n for n in notes_nodes if n))[:700]
        for k, t in enumerate(tables):
            grid = table_grid(t)
            if len(grid) < 2:
                continue
            tid = (fig.get("id") or label or "T?") + ("" if len(tables) == 1 else f".{k + 1}")
            if tid in seen:
                continue
            seen.add(tid)
            out["tables"].append({"id": tid, "label": label, "caption": caption, "notes": notes,
                                  "section": section_of(fig), "grid": grid})
    return out


def render(table, max_rows=80, with_flags=True):
    """Compact text of one table for a model: caption, then one line per row, cells joined by ' | '.
    Bold cells are wrapped in ** and shaded cells in [[ ]]. Rows are numbered from 0."""
    lines = [f"{table['label'] or table['id']}: {table['caption']}"]
    for i, row in enumerate(table["grid"][:max_rows]):
        cells = []
        prev = None
        for c in row:
            t = c["t"] if not (c["x"] and c["t"] == prev) else "~"
            prev = c["t"]
            if with_flags and c["b"] and t not in ("", "~"):
                t = f"**{t}**"
            if with_flags and c["g"] and t not in ("", "~"):
                t = f"[[{t}]]"
            cells.append(t)
        lines.append(f"{i}: " + " | ".join(cells))
    if len(table["grid"]) > max_rows:
        lines.append(f"... {len(table['grid']) - max_rows} more rows")
    if table.get("notes"):
        lines.append("NOTES: " + table["notes"])
    return "\n".join(lines)


if __name__ == "__main__":
    import sys
    paper = parse_paper(open(sys.argv[1], encoding="utf-8", errors="replace").read())
    print(paper["title"], len(paper["tables"]), "tables")
    for t in paper["tables"][: int(sys.argv[2]) if len(sys.argv) > 2 else 2]:
        print(render(t, 12))
        print()
