#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Reads the precision-recall curves out of the nuScenes per-method summary PDFs.

nuScenes publishes the curves behind a method's AP only as a PDF drawn from
vector graphics (one row per class: precision against recall at four match
distances, and the true-positive errors against recall). The numbers are not in
the public JSON. The lines in the PDF are exact polylines of 101 points, so they
can be read back: the axes are calibrated from the tick labels and each line is
assigned to its class by its row and to its match distance by its colour.

Writes leaderboards/data/raw/nuscenes-detection.curves.json, keyed by
"method|date" like the built entries, with precision sampled at every second
recall step (51 points per curve). Only the top methods by NDS are fetched, one
PDF every two seconds, and the PDFs are cached in leaderboards/data/raw/nuscenes_summaries/.

Usage: python leaderboards/scripts/nuscenes_curves.py [--top 50]
"""
import argparse
import json
import re
import time
import urllib.request
from pathlib import Path

import pymupdf

LB = Path(__file__).resolve().parent.parent
RAW = LB / "data" / "raw"
CACHE = RAW / "nuscenes_summaries"
SITE = "https://www.nuscenes.org/"
HEADERS = {"User-Agent": "av-atlas-leaderboards (reads public leaderboard files, one request at a time)"}
# Legend order of the match distances, by line colour (matplotlib's default cycle).
THRESHOLDS = ["0.5", "1.0", "2.0", "4.0"]
COLOURS = [(0.12, 0.47, 0.71), (1.0, 0.5, 0.05), (0.17, 0.63, 0.17), (0.84, 0.15, 0.16)]
CLASSES = {"Car": "car", "Truck": "truck", "Bus": "bus", "Trailer": "trailer", "Constr. Veh.": "construction_vehicle",
           "Pedestrian": "pedestrian", "Motorcycle": "motorcycle", "Bicycle": "bicycle", "Traffic Cone": "traffic_cone", "Barrier": "barrier"}


def nearest_colour(c):
    best, idx = 9, None
    for i, ref in enumerate(COLOURS):
        d = sum((a - b) ** 2 for a, b in zip(c, ref))
        if d < best:
            best, idx = d, i
    return idx if best < 0.01 else None


def resample(pts, x_zero, x_one, steps=51):
    """Precision at evenly spaced recall values. The plotted line stops at the method's highest
    recall; beyond that the precision is 0, as in the metric."""
    pts = sorted(pts)
    out = []
    for k in range(steps):
        r = x_zero + (x_one - x_zero) * k / (steps - 1)
        if r > pts[-1][0] + 1e-6:
            out.append(0.0)
            continue
        j = 0
        while j < len(pts) - 1 and pts[j + 1][0] < r:
            j += 1
        (xa, ya), (xb, yb) = pts[j], pts[min(j + 1, len(pts) - 1)]
        out.append(ya if xb == xa else ya + (yb - ya) * (r - xa) / (xb - xa))
    return out


def read_pr_curves(pdf_path):
    pg = pymupdf.open(pdf_path)[0]
    spans = []
    for b in pg.get_text("dict")["blocks"]:
        for line in b.get("lines", []):
            for s in line["spans"]:
                t = s["text"].replace("\u00a0", " ").strip()
                if t:
                    x0, y0, x1, y1 = s["bbox"]
                    spans.append((t, (x0 + x1) / 2, (y0 + y1) / 2))
    rows = sorted([(y, CLASSES[t]) for t, x, y in spans if t in CLASSES and x < 40])
    if len(rows) != 10:
        return None
    out = {name: {} for _, name in rows}
    xs1 = [x for t, x, y in spans if t == "1.0" and 500 < x < 600]
    if not xs1:
        return None
    x_one = xs1[0]
    curves = []
    for d in pg.get_drawings():
        items = d.get("items") or []
        if len(items) < 90 or not d.get("color") or d["rect"].x0 > 300:
            continue  # left column only: recall vs precision
        k = nearest_colour(d["color"])
        if k is not None:
            curves.append((d, k))
    if not curves:
        return None
    x_zero = min(d["rect"].x0 for d, _ in curves)  # every curve starts at recall 0
    for d, k in curves:
        items = d["items"]
        pts = [(it[1].x, it[1].y) for it in items if it[0] == "l"] + [(items[-1][2].x, items[-1][2].y)]
        mid_y = (d["rect"].y0 + d["rect"].y1) / 2
        row = min(range(10), key=lambda i: abs(rows[i][0] - mid_y))
        # the row's y axis: its "1.0" label, and the "0.0" label below it that sits furthest left
        ones = [y for t, x, y in spans if t == "1.0" and x < 130 and abs(y - rows[row][0]) < 200]
        if not ones:
            continue
        y_one = min(ones, key=lambda y: abs(y - mid_y))
        zeros = [(x, y) for t, x, y in spans if t == "0.0" and x < 130 and y_one + 100 < y < y_one + 400]
        if not zeros:
            continue
        y_zero = min(zeros)[1]
        curve = [(x, (y_zero - y) / (y_zero - y_one)) for x, y in pts]
        out[rows[row][1]][THRESHOLDS[k]] = [round(max(0.0, min(1.0, v)), 3) for v in resample(curve, x_zero, x_one)]
    return out if all(len(v) == 4 for v in out.values()) else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--top", type=int, default=50)
    args = ap.parse_args()
    raw = json.loads((RAW / "nuscenes-detection.nuscenes_org.json").read_text(encoding="utf-8"))
    raw.sort(key=lambda e: -(e["metrics_summary"].get("nd_score") or 0))
    CACHE.mkdir(parents=True, exist_ok=True)
    out_path = RAW / "nuscenes-detection.curves.json"
    result = json.loads(out_path.read_text(encoding="utf-8")) if out_path.exists() else {}
    for e in raw[: args.top]:
        sm = e["meta"]["submit_meta"]
        key = f"{sm.get('method_name')}|{(sm.get('submitted_at') or '')[:10]}"
        if key in result:
            continue
        rel = e["meta"].get("summary")
        if not rel:
            continue
        f = CACHE / (re.sub(r"[^A-Za-z0-9_.-]", "_", rel))
        if not f.exists():
            try:
                with urllib.request.urlopen(urllib.request.Request(SITE + rel, headers=HEADERS), timeout=60) as r:
                    f.write_bytes(r.read())
            except Exception as exc:
                print("  fetch failed:", key, str(exc)[:60], flush=True)
                time.sleep(2)
                continue
            time.sleep(2)
        try:
            curves = read_pr_curves(f)
        except Exception as exc:
            print("  unreadable:", key, str(exc)[:60], flush=True)
            continue
        if curves:
            result[key] = curves
        else:
            print("  no curves found:", key, flush=True)
    out_path.write_text(json.dumps(result, separators=(",", ":")), encoding="utf-8")
    print(f"{len(result)} methods with curves", flush=True)


if __name__ == "__main__":
    main()
