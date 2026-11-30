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
