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


def classes(el):
    return el.get("class") or []


def is_tabular(el):
    return el.name == "table" or "ltx_tabular" in classes(el)


def is_row(el):
    return el.name == "tr" or "ltx_tr" in classes(el)


def is_cell(el):
    return el.name in ("td", "th") or "ltx_td" in classes(el) or "ltx_th" in classes(el)


def node_text(node):
    """Text of a node with LaTeX annotations dropped (math keeps its rendered symbols). Inline pieces are
    joined without a space, so a number split by markup ("9" + "6") stays one number; block pieces and
    line breaks are separated by a space."""
    for a in node.find_all(["annotation", "annotation-xml"]):
        a.decompose()
    for br in node.find_all("br"):
        br.replace_with(" ")
    for blk in node.find_all(["p", "div", "li", "tr", "td", "th"]) + node.find_all(class_=re.compile(r"ltx_p\b|ltx_td|ltx_th|ltx_inline-block")):
        blk.insert_before(" ")
        blk.insert_after(" ")
    return clean(node.get_text(""))


def cell_flags(td):
    text = clean(td.get_text(""))
    bold_len = sum(len(clean(b.get_text(""))) for b in td.find_all(class_=re.compile(r"ltx_font_bold")))
    bold = bool(text) and bold_len >= 0.5 * len(text)
    shaded = any(re.search(r"ltx_bg_|background-color", " ".join(classes(x)) + " " + (x.get("style") or ""))
                 for x in [td] + td.find_all(True))
    return bold, shaded


def tabular_rows(tab):
    return [r for r in tab.find_all(is_row) if r.find_parent(is_tabular) is tab]


def row_cells(row):
    return [c for c in row.find_all(is_cell) if c.find_parent(is_row) is row]


def table_grid(table):
    rows = []
    pending = {}      # (row, col) -> cell carried down by a rowspan
    for ri, tr in enumerate(tabular_rows(table)):
        row, ci = [], 0
        queue = row_cells(tr)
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


def caption_of(tab):
    """Label and caption of the nearest figure that has its own caption; an outer caption is prepended."""
    found = []
    for fig in tab.find_parents("figure"):
        caps = fig.find_all("figcaption", recursive=False)
        if caps:
            found.append(caps[0])
    if not found:
        return "", ""
    inner = found[0]
    tag = inner.find(class_=re.compile(r"ltx_tag"))
    label = clean(tag.get_text()).rstrip(":") if tag else ""
    text = node_text(inner)
    if tag and text.startswith(clean(tag.get_text())):
        text = text[len(clean(tag.get_text())):].strip()
    if len(found) > 1:
        outer = node_text(found[-1])
        text = f"{outer} | {text}"
    return label, text


def parse_paper(html):
    soup = BeautifulSoup(html, "lxml")
    title = clean(soup.title.get_text()) if soup.title else ""
    abstract = soup.find(class_=re.compile(r"ltx_abstract"))
    paras = [node_text(p) for p in soup.find_all("p", class_=re.compile(r"ltx_p\b"))
             if not p.find_parent(["table", "figure", "figcaption"]) and not p.find_parent(is_tabular)]
    out = {"title": title, "abstract": node_text(abstract)[:1500] if abstract else "",
           "body": " ".join(paras)[:200000], "tables": []}
    seen_ids, seen_tabs = set(), set()

    def add(fig):
        tabs = [t for t in fig.find_all(is_tabular) if not t.find_parent(is_tabular) and id(t) not in seen_tabs]
        notes_nodes = []
        for el in fig.find_all("p"):
            if not el.find_parent(is_tabular) and not el.find_parent("figcaption"):
                notes_nodes.append(node_text(el))
        notes = clean(" ".join(n for n in notes_nodes if n))[:700]
        for k, t in enumerate(tabs):
            seen_tabs.add(id(t))
            grid = table_grid(t)
            if len(grid) < 2:
                continue
            label, caption = caption_of(t)
            tid = (fig.get("id") or label or "T?") + ("" if len(tabs) == 1 else f".{k + 1}")
            if tid in seen_ids:
                continue
            seen_ids.add(tid)
            out["tables"].append({"id": tid, "label": label, "caption": caption, "notes": notes,
                                  "section": section_of(fig), "grid": grid})

    for fig in soup.find_all("figure", class_=re.compile(r"ltx_table")):
        add(fig)
    for fig in soup.find_all("figure"):          # tables that LaTeXML put in a plain figure
        add(fig)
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
