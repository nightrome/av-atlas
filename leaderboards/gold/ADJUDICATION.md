# Adjudication of gold labels

Gold = the first annotator's labels, corrected where a second annotator or a system check showed a
labelling error that the table itself settles. Splits other than val and test ("other", "unknown") are not
scored as results of a leaderboard; a system value shown as val or test where the gold set says "other" or
"unknown" counts as an error.

## Development set (settled after comparing 20 doubly labelled pairs)

- 2106.07545 (nuscenes-panoptic): the numbers use panoptic labels the authors generated themselves, not the
  official benchmark. Split set to "other" (the second annotator had it right).
- 2011.10033, 2304.14365, 2309.05257: the first annotator's val results stay; the second annotator could not
  see the table because the early table parser dropped it (rotated headers, span-based tables, a figure
  that holds a table).
- 2403.07532: a single mIoU in a caption-only table with an assumed row; removed from the gold set (the
  second annotator found no result either).

Other disagreements between the two annotators were about non-standard protocols (domain adaptation,
20% labels) where both agree the result is not a val or test result.

## First test set (60 pairs), after the frozen v1 run

The system's false positives were checked against the tables. Rules used: a row counts as a gold gap when it is
a main-results row of the paper's own method and the value is the number printed in its cell; it counts as an
extraction error otherwise.

Gold gaps (the system read the right number), added to the labels:
- 2512.23635 (nuscenes-detection): cells like "42.1 (+0.2)" had been left empty by the annotator (the old
  validator rejected them); an appendix table that was not in the work file.
- 2206.00630: appendix Table 11, UVTR-M-CBGS on the validation set.
- 2404.10633: "DeepLabV3 + Ours" etc. in the public-datasets table, same bracket cells.
- 2510.19981: the "smoother off" variant rows (the second annotator had labelled them, the first had not).
- 2609.25860: bracket cells.

Extraction errors that stayed errors:
- 2306.10014 (21 values): "w/o X" ablation steps and build-up rows taken as own results, and a split called
  test where the paper states none.
- 2604.03581 (2): a split inferred from outside knowledge, the paper never names it.
- 2306.10013 (1): a number from an efficiency table.

Result of the frozen v1 policy on this set: 86.0% precision before adjudication, 94.3% after; recall 89.6%.
These errors led to the v2 changes (quoted split evidence, ablation-step and efficiency-table rules), which were
measured on a fresh held-out set (test2, 40 pairs) that no change was based on.

## Fresh held-out set test2 (40 pairs), after the frozen v2 run

18 values counted as false positives. They were checked against the tables the same way as above; the labels
were not changed, so the "as labelled" number can be reproduced.

Gold gap (the system read the right number):
- 2301.06051 (waymo-detection, 4 values): Table 9 prints L2 mAP and mAPH on the validation set next to latency.
  The labels left it out because they treat it as a latency table; Table 1 holds the same numbers in
  two-number cells that are not read.

Extraction errors (14 values):
- 2005.02545 (5 values): the split was called test. The only quote offered, "9,041 instances in the test set",
  describes the dataset and does not say which split the table reports.
- 2312.01919 (4 values): same pattern, val from "150 validation scenes" in the dataset description. The numbers
  are right and val is probably right, but the paper does not tie it to the table.
- 2608.26737 (5 values): mIoU of semantic scene completion read as LiDAR semantic segmentation; the labels say
  the paper does not report this benchmark.

Result of the frozen v2 policy on this set: 92.7% precision as labelled, 94.3% after settling the one gap;
recall 85.4%. Two causes, both of which the current checks do not catch: a dataset sentence accepted as split
evidence (the check only confirms that the quote occurs in the paper), and a board whose name fits a
neighbouring task. Both are fixed through data and checks, not per board; the fixes need a fresh set to measure.
