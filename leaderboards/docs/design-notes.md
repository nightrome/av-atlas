# Design notes

What other leaderboards do, and what we took from them. Read from the sites and the nuScenes
retrospective paper (arXiv 2512.02448) in November 2026; items marked "unread" could not be fetched.

## nuScenes

- One leaderboard per task, so all submissions compare directly. Finer breakdowns (class, distance)
  are kept for analysis, not for the headline rank.
- The headline score is decomposable: NDS is mAP plus five true-positive errors, so a reader can see
  what drives a rank.
- Tracks (lidar, vision, open) and a fixed set of facets (sensor modality, map use, external data) keep
  non-comparable entries apart. Search by name and date.
- Each method has a summary page with, per class, precision-recall curves at four match distances and
  the five error types against recall. It is a PDF made from vector graphics and the curves are not in the
  public JSON. The lines in the PDF are exact polylines, so `scripts/nuscenes_curves.py` reads the
  precision-recall curves back for the top methods, and the page also shows what the JSON has (AP per class
  and distance, error per class). The error-against-recall curves are not read yet.
- Validation and test numbers track each other closely for nuScenes, so a large gap between them is a signal.

## KITTI

- One table per class, ranked by the Moderate difficulty only. The retrospective paper criticises this:
  most papers then report one slice. We rank by one headline metric and show the others as columns.
- Useful: a "setting" column (extra inputs such as stereo or extra training data), a code link or TBD,
  runtime and environment (self-reported, often missing), an "only published methods" filter, best value
  per column in bold, a LaTeX export.
- Evaluation protocol changed in 2019 and old rows were marked as such. We should do the same when a
  metric changes.

## Waymo

- Rules are printed on the page (current and earlier frames only, range limit). The retrospective paper
  criticises that methods may choose how many frames they use, which hurts comparison. We keep the number
  of frames as a field when a source gives it.
- Disqualified entries stay visible as a notice. Worth copying: retractions should stay visible as a status.

## Cityscapes, Argoverse 2 (partly read)

- Cityscapes: several tasks, each with its own metrics; per-class numbers on a separate detail page.
- Argoverse 2: entry through an evaluation server; table columns unread.

## What this led to

- One headline metric per benchmark; the rest in a column menu.
- Atomic filters (each sensor, external data, map data, paper linked, year) plus track presets.
- Per-method detail with the breakdowns the source provides.
- A visible flag when sources disagree, with each source's value one click away.
- Source badges instead of logos, explanation in the tooltip.

## Not done yet

- Error-against-recall curves and curves for methods outside the top 60.
- Frames used, pretraining and runtime as fields.
- A status for withdrawn or disqualified entries.
- Marking rows computed under an older protocol.
