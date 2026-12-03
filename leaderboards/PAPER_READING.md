# Reading papers for the leaderboards

Many results on the leaderboards come from papers: the paper's own method, one or more variants, on a stated
split. This page describes how they are read from the paper's tables, how well that works, and what it costs.

## What is read

For a board (dataset, task, metrics in `benchmarks.json`) and a paper, every own result in a results table:
the numbers as printed, the split (val or test) with the words that state it, and tags for what the row did
(test-time augmentation, ensemble, future frames, extra data, privileged input). Variants such as "-E" are results,
not noise; they are kept and tagged. Rows of other papers' methods are not read, and neither are ablation steps
("w/o X", "+ X"), efficiency tables, or numbers under a non-standard protocol (reduced training data, domain
adaptation, a different label set); those are marked "other" and never shown as val or test.

## How

Source is the paper's arXiv HTML (`arxiv.org/html/<id>`, about 98% of papers), where tables have real cells,
captions and bold marks. Nothing in the code is specific to a board; a board is described by data only.

1. **Tables** (`fetch_html.py`, `html_tables.py`): every table with numbers is a candidate, about 7 per paper.
2. **Triage** (`triage.py`, Haiku): one call per paper reads the caption, header and first rows of each candidate
   and keeps the ones that could report the benchmark (about half of them).
3. **Read** (`read_tables.py`, Sonnet and Opus; until 2026-12-02 Haiku and Sonnet): each kept table is read independently by both,
   Opus only where Sonnet's reading claims the table, that is gives at least one result after the checks (`add_models`
   with `gate`, `--no-gate` asks Opus about every table). Two readers that must agree cannot write a result on a table
   one of them claims nothing on, so the decisions do not change; Sonnet claimed 34 of the 177 dev tables (19%) and
   no decision differed when Opus was left out of the other 143. They are told
   what the board is and, from `not_this` in `benchmarks.json`, what looks like it but is not (scene completion
   next to point-wise segmentation; v3). They answer with
   indices only: is it a main-results table, which column is which metric, the split of each column or row with a
   quoted phrase, the standard-protocol flag, the own rows and their tags. The numbers are copied from the cells
   by code, so a model cannot misspell or invent one.
4. **Top up** (`arbitrate.py`, `add_models`): a paper read before the switch holds Haiku and Sonnet answers, and
   Opus answers only on the tables where the two disagreed (an arbiter, `arbitrate_analysis`, which the earlier
   policy used). `read_papers.py` asks the readers a stored paper lacks, so only the missing Opus calls are made;
   answers already in the call cache are free. A paper records which readers read all its tables (`read_by` in
   its stored analysis) and is decided with the new policy only after that; until then it keeps the earlier one
   (`policy_for`), so nothing on a board or paper page changes until a paper has been read again. A table
   without header rows is kept in the analysis but never sent to a model; it counts as answered, so it does not
   keep the paper's other tables from being used (before this, such a paper stayed "not done" and lost them).
5. **Decide** (`decide.py`, policy `final5` in `eval_policies.py`, which is `final4` plus the split found in the whole paper): a result is written when Sonnet and Opus
   agree on the row, the columns and the split, and the checks pass (plausible range, the nuScenes
   detection identity NDS = (5 mAP + sum(1 - TP error)) / 10). The earlier policy `final2`/`final3` (Haiku and
   Sonnet agree, or Sonnet and Opus agree on a disputed table) is kept for papers not yet read again. A val or test split counts only when the quoted
   words really occur in the table's own text (caption, notes, a header or section cell) or in a sentence of the
   paper that is about the evaluation; a sentence that only describes the dataset ("700 training scenes and 150
   validation scenes", "the validation set has 6,019 samples") does not count (v3).
   Everything else abstains: nothing is written, or the result is written with split unknown.

   **Split from the whole paper** (`find_splits.py`, policy `final5`): a paper often states its split once, in the setup
   section, so neither the table nor the few sentences the table reader sees say it (397 of 440 rows with an unstated split
   had two readers who found no evidence; the scan fixed 33 of 505 rows on the stored papers, since most papers do not state a split at all). For each paper and board with a table whose split is unknown, one call gives
   Sonnet the paper's own sentences about a split or the evaluation (up to 40, numbered, cut from the text by code; a sentence
   that only describes how the dataset is divided is left out) and the list of those tables, and asks for each table the split
   and the sentence that states it. Opus is asked only when Sonnet found a split. All rows of a table share the answer, so
   a table is never split between rows. `decide.scan_split` accepts it when both models give the same val or test, the quoted
   words occur in the numbered sentence and name a split, and the sentence is about evaluating. A table the readers marked as
   non-standard stays "other". Answers are stored in `data/analysis/<folder>_scan/`. Checked against tables whose split is
   stated (45 papers, the split hidden from the scan): the scan agreed on 35 tables, abstained on 21 and was wrong on none.

   **Which cell is the method name** (`decide.method_label`): the leading columns of a table can hold a group heading, a
   class, a dataset, a protocol or a split before the method. The column whose header (the lowest header row) names a
   method, model, planner, approach and the like, and which has the fewest blank cells, holds the names. Without such a
   header the first leading text cell counts that is not a number, a symbol or a quantity or setting ("1.5 m", "26.3M",
   "IoU = 0.25", "Car@IoU 0.7") and is not the text of a cell that spans several rows (a heading over a group of rows).
   A heading that is the only text of its row still names it (a method whose rows differ in size), unless the row states a
   setting beside it. A row that names no method is left out, never given another cell's text.
6. **Names** (`read_papers.py`, `build.clean_name`): the row label is the method name. A row called "Ours" gets the
   name the paper gives its own method (one cached Haiku call per paper, `method_names.json`); a row that is only a
   setup in brackets ("Ours (6C)") gets that name in front, or the first words of the title when the paper names
   none. `build.clean_name` removes what a paper leaves around the name: "(Ours)", LaTeX macros, empty brackets,
   a lone "+", footnote symbols (the page also hides those). A plus that belongs to the name ("DeepInteraction++")
   stays. The paper title is not printed under a method; it is in the tooltip.
7. **Method and variant** (`build.split_setup`, `apply_setups`): a row label usually says which method it is and
   which setup was measured. Each entry therefore has `method` and a free-text `setup`, and the board page shows the
   setup in a Variant column (under the name on a phone). The last bracket group of a label is the setup
   ("Hydra-MDP-C (256x1024 ViT-L)"). A label that names no method ("C+T", "Run 2", "Tiny", "Average", one letter, only
   a bracket, "+ ALGM", "w/o dist.") is a setup of the paper's own method: the own name from `method_names.json` goes
   in front (`fill_method_names.py` asks for the missing ones), else the paper's best row that does name its method,
   else the first words of the title. The same method with the same setup twice in one paper, with different values,
   gets the table and row at the end of the setup ("360° · table S4.T5, row 8").
   On the board page a layers icon next to Metrics chooses which variants of a method are listed: **Best** (default:
   one row per method, the variant with the best primary metric among the rows that pass the filters), **All**, or
   **Manual selection** (a checkbox per variant of every method that has several; methods with one row always show).
   The rows of one method are those of one paper, one split and one method name (`display.js`, `pickVariants`). Next
   to a name in Best mode a "+n" says how many more variants there are and opens them. Ranks follow the rows listed.
8. **Repeated rows** (`build.collapse_repeats`): one result printed in several tables of a paper (the main table, an
   ablation, the appendix) is kept once: the same values on every metric, or equal at the coarser rounding, with a
   compatible split; the clearest name and the table nearest the front win. A row read twice from one table position is
   one row. The same method with identical values on every metric in two papers (a journal version repeats the table of
   its conference paper) is one row of the earlier paper (`build.collapse_across_papers`).
9. **Paper titles** (`build.paper_title`): the title of a row's paper is the one read from the paper's page when it is a
   title; a section heading ("1 Introduction"), a publisher's legal line or colour numbers of a figure are not, and the
   title of the paper's metadata is used instead (AV Atlas's own record, else the arXiv title in `paper_titles.json`).
10. **Facets read from a caption** (`read_papers.caption_tags`): a board can define a facet whose value is stated in the
    table's caption or notes (`caption_words` in the facet of `benchmarks.json`; OpenLane-V2 uses it for subset_A and
    subset_B). A table that names exactly one value gives it to its rows; a table that names two or none gives nothing,
    and the rows show as Not stated.
11. **Joining boards** (`merge_boards.py`): two boards that turn out to be one benchmark become one, as the BDD100K ones
    did. The kept board gets the other's metrics (a metric both call differently is renamed with `--rename`), match words
    and papers; the stored readings of its papers move over with their metric ids renamed and are decided again with no
    model call (a paper both boards read keeps each table once, the reading with more real answers winning).

**Checked.** Every entry carries a level in `checked` (`build.checked_level`), shown as a filter on boards that have
both levels. An entry is *corroborated* when two sources report the same value for it, or when its table is
*anchored*: the baseline rows of that table repeat what a leaderboard, Papers with Code or other papers print for the
same methods on the same split. The anchor test uses the reference rows of the board plus, in a second pass of
`read_papers.py` (`other_papers_refs`), the rows of the other papers read for the same board. Everything else is
*listed*. Agreement of values is a strong sign that the protocol is the same, since a table measured in another
system or on another split does not reproduce a published number. It says nothing about entries that no other
source lists, so *listed* does not mean wrong. About a third of the entries are corroborated (878 of 2,614 on
2026-12-01).

`read_papers.py` runs this for the papers behind a board and writes `data/raw/<board>.paper.json`, which
`build.py` reads as the "paper" source. Finished papers are cached in `data/analysis/prod/<board>/`, so a run can
be stopped and continued. `overnight.py` runs everything unattended (board papers, further AV Atlas papers from
`corpus_candidates.py`, staging refresh) with spending and time limits.

Calls go through `llm.py`, which starts `claude -p` with a short system prompt, no tools, no skills and no project
files: about 1,000 prompt tokens per call instead of about 83,000 with the default context. Rate limits are waited
out.

When `claude -p` cannot be used (a weekly limit of its login), `llm_bridge.py` answers the calls by hand: a step run with
`LLM_EXPORT=<folder>` collects its prompts instead of sending them, `pack` cuts them into batch files, another Claude
session answers each batch (a sub-agent with the same model), `unpack` puts the answers in the call cache, and the step run
again finds them there. `LLM_OFFLINE=1` makes any call that is not cached an error, to re-decide stored readings at no cost.

## How well it works

Scoring is leaderboard-grade: only val and test results count. A predicted val or test value that is not in the
gold set is an error (also when the gold set holds that number under a non-standard protocol); a gold value no
prediction covers is a miss, also when the prediction abstained on the split.

| Set | Papers (pairs) | Used for | Precision | Recall |
|---|---|---|---|---|
| dev | 40 | building the reader | 100% (CI 96-100) | 84-88% |
| dev, final4 (Sonnet and Opus agree) | 40 | the dev tables, both models on all 177 | 100% (CI 96-100), 101 of 101 values right | 84.9% (CI 77-90) |
| test, v1 policy, frozen | 60 | one-shot measurement of v1 | 86.0% as labelled, 94.3% after settling label gaps | 89.6% |
| test2, v2 policy, frozen | 40 | fresh set, no change based on it | 92.7% as labelled (CI 89-95), 94.3% after settling one label gap | 85.4% |
| test3, v3 reader, frozen | 40 | fresh set, read once | 91.9% as labelled (CI 87-95), about 94% after settling label gaps | 79.9%; 84.2% with the wider evidence words |

The fresh set did not reach the dev result. Of its 14 real errors, 9 are a split claimed from a dataset sentence
("150 validation scenes") that the check accepts because the sentence occurs in the paper, and 5 are a neighbouring
task read as the board (scene completion as LiDAR segmentation). In these cases the numbers match the table;
what is wrong is the split or the task they are filed under. Details in `gold/ADJUDICATION.md`.

The third fresh set (test3) did not improve on the second. Its errors are an earlier version of the paper's own method taken as the paper's own, a table measured inside another system, and the Waymo difficulty level the board did not name. The wider evidence words (a server or leaderboard phrase for a test claim, split names listed in the board data) raised recall on all four sets without a new false positive. One run of the models varies by a few points of recall on a set this small: the same dev set scored 84.0% and 78.2% in two runs.

The switch to Sonnet and Opus was decided on the dev set alone, with the same tables and prompts for every reader
(`data/analysis/dev_cmp`, 177 tables, both models on all of them). Scored as above: Sonnet alone 100% precision, 74.8%
recall; Opus alone 97.2% (3 wrong of 106) and 86.6%; Sonnet and Opus agreeing (`final4`) 100% and 84.9%. So the pair
keeps the precision of Sonnet and gains about ten points of recall over it, and about the recall of the earlier policy
on that set.

**Frozen sets with the current reader** (`measure_reader.py`, 2026-12-03; nothing was tuned on them). Their stored analyses
hold Haiku and Sonnet answers, so Opus was asked about the tables Sonnet claims (the gate, 46 tables in the last round) and
the whole-paper split search was run on the tables without a split:

| Set | Pairs | final4 precision | final4 recall | final5 precision | final5 recall |
|---|---|---|---|---|---|
| test | 60 | 97.6% | 87.0% | 97.6% | 87.0% |
| test2 | 40 | 100% | 74.5% | 100% | 80.1% |
| test3 | 40 | 95.8% | 85.9% | 94.6% | 85.9% |
| dev | 40 | 100% | 84.9% | 100% | 85.7% |

Pooled over the three frozen sets, final5 finds 15 more values than final4 (all on test2) at the price of two more wrong
ones (test3, a table of a non-standard protocol that both readers took for the standard one: with its split now stated it
is no longer filed as "unknown"). The wrong values of final4 on test and test3 are wrong values and non-standard protocols
read as standard, as before. The Opus answers and the scans of these sets were written by Sonnet and Opus sub-agents of a
desktop session through `llm_bridge.py`, not by `claude -p`, because both `claude` logins were at their weekly limit; the
prompts are the same and the code checks every claim the same way, but a run with `claude -p` can differ by a few points.
`anchor_split` (a table whose baseline rows match published results of one split is a table of that split) was tried on these
sets as well: it lowered recall (it drops rows) and, when it only fills unknown splits, added three wrong values on test and
no recall, so it stays off. On the stored readings it agreed with an evidence-based split on 458 of 490 tables.

Recall counts a number found but with an unstated split as a miss; without that, about 96% of the gold values
are found. The gold labels were written by model annotators (Sonnet, with Opus labelling a quarter of the pairs
again) and settled where the table decides; see `gold/GUIDELINES.md` and `gold/ADJUDICATION.md`. Treat all numbers
as having a few points of uncertainty: the sets are small.

Known limits: cells holding two numbers ("72.3/71.7", Waymo level 1/level 2) are not read; transposed tables
(one metric per row) are not read; a split that is only implied is left unknown.

## Cost

Measured on 60 (paper, board) pairs with the earlier readers (Haiku and Sonnet): $0.075 per pair, about 27,000 input
and 5,500 output tokens. Sonnet reading is 85% of it. Papers whose triage keeps nothing cost about $0.001. A monthly
update of about 250 new arXiv AV papers costs on the order of $5-20.

Sonnet reads every kept table ($0.017) and Opus only the claimed ones ($0.033; Haiku was $0.001 a table). A pair has 3.8
kept tables on average and Sonnet claims about a fifth to a quarter of them, so a pair costs roughly $0.10 instead of
$0.075; asking Opus about every table (`--no-gate`) would be about $0.19. Topping up the 4,165 kept tables of the
stored papers that lack an Opus answer takes about 1,100 Opus calls (about $37) instead of 4,165 ($138). These are API
prices; the calls run under a subscription, where the limit that matters is the usage window.

## Code links

Two steps, both free of model calls. `extract_code_links.py` takes the repository a paper announces in its abstract
or front matter, or in a sentence about its code, never from the bibliography. `find_code_github.py` searches
GitHub for the paper's exact title and its arXiv id (30 searches a minute, results cached) and keeps a hit only when
its README names this paper, the README is not a list of many papers, and the repository's name or description is
about this paper. Every repository then gets a kind, with the reason kept:

- **official**: the paper links it, or the repository calls itself the official code of this paper ("Official code
  of ...", "code for our paper"), or its description has a venue tag and the paper's title, or the owner's profile
  name is one of the authors. When several repositories claim to be official, the paper's own link wins, else the
  one with most stars; the others are marked as copies.
- **community**: a fork, or the description or README says unofficial, reimplementation or third-party port.
- **unclear**: about the paper, but nothing says whose code it is (no official code may exist).

`build.py` shows one link per entry: the paper's own, then official, then unclear, then community. The page tells the
three states apart by colour and shape: a solid indigo mark for official, a solid grey one for unclear, an amber
outline for community, with the kind in the tooltip and a "Code" filter. When more repositories were found for the
paper (`other_code`, at most three), a "+n" next to the icon opens a list with the name of each, its kind and its
stars. A claim only counts when it is about this
paper: a repository that says "official implementation of" a different paper is not official for this one, and a
sentence like "built on the official implementation of X" is skipped. Measured on 49 papers whose repository was
already known, title search plus README check found the same repository for 38, a fork or moved copy for 5, another
one for 2 and none for 4. It cannot find code that is not public or lives on another host.

## Metrics

A board lists every metric its sources publish, not only the main ones (`benchmarks.json`, `metrics`, with a
`group` for long lists and `default_metrics` for the columns shown first). The AV2 scene flow boards carry all 15
metrics of the challenge page in both distance ranges; the challenge board adds their mean over the five datasets.
Per-class numbers of nuScenes.org (AP, TP errors, IoU) are charts in the detail view. Rows of the paper tables are
read for the metrics the board lists, so adding a metric to a board also makes the paper reader look for it; a
metric that only the leaderboard page can give carries `"paper": false`. Some papers print a metric times 100
(relative depth error, the nuScenes true-positive errors, AMOTP); such a metric names a limit
(`"percent_above"`), and a value above it is divided by 100 when the board is built. A gold set is scored with the
metrics its board had when the set was labelled (`gold/metric_ids.json`), so later metrics do not count against it.

## Boards defined from papers

Not every benchmark has a public leaderboard: a paper introduces a dataset, later papers report on it, and the
numbers sit only in tables. Such boards are found and defined from the papers themselves, in four steps:

1. `discover_benchmarks.py`: one cheap model call per paper lists the tables that compare several named methods on
   one dataset, with the dataset, task, metrics and split, and the datasets the paper introduces. The answers are
   cached per paper. A dataset and task pair that three or more papers report on, and that no board covers by name
   and task, is a candidate; the report is `data/discovery/discovery_report.md`.
2. `define_boards.py`: a cheap call judges each candidate (is it about road driving; does an existing board already
   report the same dataset and task, which the name rule misses for "motion forecasting" next to "trajectory
   prediction") and a stronger call drafts the board: id, dataset, task, area, description, split, the headline
   metrics with direction, unit and decimals, the primary metric. A draft is checked (new slug id, known area, valid
   metrics) before it is used; `--apply` adds the valid ones to `benchmarks.json` marked `"informal": true`, with
   the papers that compare methods on it as its explicit paper list.
3. `read_papers.py <board>`: the usual table reader, on those papers.
4. `build.py`: the board page says "results read from papers"; its card on the overview carries a "From papers" tag.
   A board can end up with no ranked row. The usual cause is a metric the reader cannot take from a cell, such as one column
   that prints two AP values as `50/70`: `read_tables.cell_number` returns nothing for a pair, so only the other columns (for
   example message size) reach the board.

On the first 656 downloaded papers this gave 80 pairs reported in three or more papers, 39 without a board, and 18
valid drafts (14 kept after removing near-duplicates). Papers that mention a benchmark or leaderboard are fetched
from arXiv's HTML (`fetch_html.py`, one request every five seconds) so the search covers more of the field.

## Files

`scripts/fetch_html.py`, `html_tables.py`, `triage.py`, `read_tables.py`, `decide.py`, `arbitrate.py`,
`read_papers.py`, `overnight.py`, `llm.py`, `corpus_candidates.py`, `extract_code_links.py`, `find_code_github.py`, `discover_benchmarks.py`, `define_boards.py`; evaluation:
`gold_prepare.py`, `evaluate_gold.py`, `eval_policies.py`, `run_pairs.py`, `compare_labels.py`, `remap_gold.py`;
gold labels in `gold/`.
