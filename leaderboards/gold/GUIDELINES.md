# Gold labels for paper results: guidelines

Purpose: a reference set to measure how well the automatic reader finds a paper's own results on a
benchmark. Labels are written from the paper's tables, not from memory and not from any leaderboard.

You get one work file per (paper, benchmark): the benchmark's metrics, the paper's abstract, the
candidate tables (rows numbered from 0) and the captions of the other tables. If a table is unclear
or a split is not stated, open the paper's HTML file (path in the work file) and read the text.

**Read the caption first.** It usually says the split ("validation", "test set"), the protocol, what the
markers and abbreviations mean ("-E means ensemble and TTA", "* uses extra data"), and whether the table is
an ablation.

## What to label

Every row, in every table, that reports the results of the paper's **own** proposed method on this
benchmark. That includes all variants of the method that appear as separate rows (backbones,
resolutions, number of frames, "-E", test-time augmentation, ensembles, with/without extra data,
offline/future-frame versions, privileged/oracle versions). Variants are results, not noise: label them
and describe them in the tags.

Only tables that report the benchmark's main results are in scope: tables that compare the paper's
method with other named methods, or list the method's final results, on the benchmark's own test or
validation set.

Rows that remove or add a component of the method ("w/o X", "+ X", "without X", build-up steps in one
table) are ablation steps and are not labelled; only the full final model of such a table counts. Variants
that the paper presents as alternative final models (backbones, resolutions, ensemble, TTA, extra data) are
labelled.

Do not label:
- rows of other papers' methods, even if the authors re-ran them (the paper "owns" only its own method);
- ablation tables, where parts of the method are removed or changed, or training uses reduced data or a
  non-standard protocol (for example 30% of the training set). If the full final model appears in an
  ablation table only, still skip it when the same result is printed in a main table;
- tables about another dataset, another task or another benchmark (e.g. generation quality), and efficiency
  tables (runtime, memory, parameters) even when they print a metric next to them.

A paper may have no such results (the benchmark is only mentioned, or the paper evaluates something
else). Then `"reports_benchmark": false` and an empty result list. Say why in `notes`.

If a result could count but you are not sure, do not put it in `results`; describe it in `unsure`.

## Fields of one result

- `table`: the TABLE ID from the work file; `row`: the row number as shown; `method`: the row label as printed.
- `split`: `"val"` (validation set, "val" columns), `"test"` (test set, test server, hidden test, the
  organisers' leaderboard), `"other"` (trainval, mini, train, a different protocol), `"unknown"` (the
  table, caption, footnotes and the paper text do not say; do not use outside knowledge about the benchmark). Use the caption, column groups, footnotes
  and the text, in that order. A table with both a val and a test column group gives two results for the
  same row (one entry per split).
- `values`: `{metric id: number}` for the benchmark's metrics that the row prints for this split. Copy
  the number exactly as printed (keep 72.5 as 72.5, do not convert percent to fraction; for "47.3 ± 5.7"
  use 47.3; for "42.1 (+0.2)" use 42.1, the number in brackets is a difference). Leave out a metric when the cell is "-" or the metric is not printed. A cell that holds two
  numbers ("72.3/71.7", for example level 1 / level 2) is left out; mention it in `notes`. Only metrics of
  this benchmark.
- `tags` (secondary, graded leniently): `tta`, `ensemble`, `future_frames` (uses future frames or
  offline processing), `extra_data` (data beyond the benchmark's own training set, including pretraining on
  other datasets or nuImages), `privileged` (ground-truth or oracle inputs at test time) - each `true`,
  `false` or `null` when not stated; `backbone`, `resolution`, `frames` as printed or `null`;
  `note`: anything a reader would want to know (marker symbols, footnotes).

## Output

Write one JSON file per work file to the output folder named in your task, with the same base name:

```json
{
  "arxiv_id": "2408.05945",
  "board": "nuscenes-detection",
  "reports_benchmark": true,
  "results": [
    {"table": "S4.T1", "row": 21, "method": "MV2DFusion-E", "split": "test",
     "values": {"nds": 0.745, "map": 0.723},
     "tags": {"tta": true, "ensemble": true, "future_frames": false, "extra_data": false, "privileged": false,
              "backbone": "V2-99", "resolution": null, "frames": null, "note": "-E means ensemble and TTA (caption)"}}
  ],
  "unsure": ["Table 7 reports val results for a smaller backbone; looks like an ablation"],
  "notes": ""
}
```

Check before you finish: every value is literally printed in that row of that table; every `split` is
justified by the caption, header, footnote or text; no row of another paper's method is included; no
own-method row of a main table is missing (go through each candidate table again, row by row).

Do not look at any automatic extraction output or other labels while labelling.
