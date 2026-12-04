# Leaderboards

Benchmark results for autonomous driving tasks, one page per dataset and task, merged from several
sources. Everything that belongs to the leaderboards is in this folder; the rest of AV Atlas only
links to it (a nav entry and a copy step in `scripts/build_public_site.py`).

## Folder map

| Path | What |
|---|---|
| `benchmarks.json` | The one place that knows about tasks: metrics (direction, unit, decimals), filters, track presets, per-method breakdown charts, and where every source keeps every value. A new benchmark is a new entry. |
| `links.json` | For every board the official homepage of its dataset or benchmark and its paper (shown under the description). |
| `facets.json` | Reusable board-specific dropdowns ("facets": supervision, test-time tricks, future frames, privileged input, extra data). |
| `scripts/fetch.py` | Raw downloads of the sources, one request at a time. |
| `scripts/build.py` | Merge, flags, ranking, top 200 per split. |
| `scripts/tag_entries.py` | Fills the facet tags of entries (supervision, future frames) by asking a model about each paper; see "Board-specific dropdowns". |
| `scripts/paper_titles.py` | Finds the paper behind an entry that has no title: from the arXiv id, the paper page's meta tags, or the README of its code repository. Cached in `data/paper_titles.json`. |
| `scripts/merge_boards.py` | Joins boards that are one benchmark into the first of them: config, stored paper readings (no model call), files. See PAPER_READING.md, step 11. |
| `scripts/paper_results.py`, `scripts/compared_rows.py` | The other direction: for each paper, the benchmarks it reports on, its rank, whether it is on the official leaderboard and the methods its table compares with. Written to `data/built/papers/` and shown in the paper pages' Benchmarks panel. |
| `scripts/find_splits.py` | Finds the split of a table in the whole text of its paper when the table reader left it unknown (policy `final5`); see PAPER_READING.md. |
| `scripts/measure_reader.py` | Scores the current reader on the frozen gold sets. |
| `scripts/llm_bridge.py` | Answers model calls by hand when `claude -p` is blocked (`LLM_EXPORT`, `pack`, `unpack`; `LLM_OFFLINE` for a run that must not spend). |
| `scripts/extract_paper_results.py` | Optional: reads result tables from paper PDFs with a small model. |
| `scripts/check_pwc_coverage.py` | Which recent papers about a dataset are missing from Papers with Code. |
| `scripts/nuscenes_curves.py` | Reads the precision-recall curves of the top nuScenes detection methods out of their summary PDFs. |
| `scripts/pdfs/` | Collecting open-access PDFs (private, never published) and the list of where each came from. |
| `site/` | The pages: `index.html` (overview), `benchmark.html` + `benchmark.js` (one leaderboard), `facets.js` (filter helpers), `display.js` (short names, chart outliers and colours, best-in-column rule), `leaderboards.css`. Published as `/leaderboards/`. |
| `tests/` | Unit tests for the build (run by `scripts/run_tests.py`). |
| `docs/` | Design notes and ideas. |
| `data/` | Not tracked: `raw/` downloads, `built/` merged files, `paper_cache/`, `pdfs/` source lists. |

## Running it

```bash
python leaderboards/scripts/fetch.py                       # raw data into leaderboards/data/raw/
python leaderboards/scripts/build.py                       # merged files into leaderboards/data/built/
python scripts/build_public_site.py                        # copies site/ and built/ into the published site
```

Optional, for numbers read from papers (needs a folder of PDFs):

```bash
python leaderboards/scripts/pdfs/fetch_pdfs.py --dest <private folder>
python leaderboards/scripts/extract_paper_results.py nuscenes-detection --pdf-dir <private folder> --since 2024
```

## How a row is built

1. Each source is read into one common shape: method, date, split, inputs, metric values on the metric's own scale.
2. The same method is matched across sources by its arXiv paper, else by name, and never across different splits.
3. Every source's value is kept. The table shows the first available in the order official leaderboard,
   paper table, aggregator. A row is flagged when sources differ beyond rounding.
4. Rows link to the AV Atlas paper page when the arXiv id or title matches.
5. Ranking is by the benchmark's headline metric within each split; the top 200 per split are kept.

## Board-specific dropdowns (facets)

Besides the built-in filters (split, inputs, external data, map data, paper, year, code) a board can show
dropdowns of its own. A facet is defined once in `facets.json` (label, value ids with names, optional tips and
note). A board switches it on in `benchmarks.json` by putting its id in `filters` (a `facets` list is optional and
lets the board override label, values or note, or define a facet only it has):

```json
"filters": ["supervision", "paper", "year"],
"facets": ["supervision"]
```

Entries carry `tags: {"supervision": "unsupervised"}` in the built file; an entry without a value shows as
"Not stated", so a missing tag never hides a method. A tag comes from, in this order: the raw source entry
(`tags` in a `<board>.paper.json` row; the table reader sets test-time, future-frames and privileged tags per row),
the track named in an official entry's name (the AV2 scene flow page), then the cached decision about the entry's
paper (only for rows that are that paper's own method). The built file also carries the facet
definitions, so the page never reads `benchmarks.json`. The page keeps the choice in its address
(`?id=sceneflow-av2&supervision=unsupervised`).

`scripts/tag_entries.py` makes the paper decisions for the supervision and future-frames facets. A model reads the
title, abstract and the most relevant sentences of the paper (from the arXiv HTML when downloaded) and answers with a
value and a sentence copied from that text. What the paper says is the model's call, and the prompt says what counts
(for example that future frames only count when used as input at test time); the code only checks that the value is an
allowed one and that the sentence is really in the text. An unclear paper stays untagged. Decisions are cached per
arXiv id in `data/tags_<facet>.json`, so reruns cost nothing, and `--recheck` re-applies the quote check to the cache.

A facet can mark its results (`caveats`: a short note shown in the Comment column, for example "Oracle inputs", "Uses
future frames", "Ensemble"; the column shows the first note and a "+n" for more, so it keeps one width). Everything stays in the table by default. Only a value that makes a result not
comparable at all can be left out until it is ticked (`hidden_by_default`; today only ground-truth inputs).

Filters about where a result comes from and how well it is backed share one **Evidence** menu, a section each: Paper or
code (has a paper or code / has neither), Paper, Code, Checked, Sources and Leaderboard. **Paper or code** leaves out the
submissions that link neither a paper nor code, since there is nothing to check them against; tick it to see them. **Sources**
(sources agree / sources differ) separates the methods whose sources report different numbers, marked ⚠. **Leaderboard**
(on the leaderboard / paper only) appears on a board whose official leaderboard carries test results; a test result that
only a paper prints gets the caveat "Not on the leaderboard" (the official page may list it under a team name). A row whose
name starts with "Baseline: " keeps the whole name, so the baselines of a challenge are not all shown as "Baseline". Apart from
the submissions with neither paper nor code, everything starts ticked; untick an option to leave those rows out.

In Best mode a method that has other variants shows a "+n"; it opens those rows directly under the method. A trailing "-e" on a
nuScenes submission is an ensemble and counts as a variant of the method; the track words of the AV2 scene flow page
("unsupervised") move out of the name into the Variant column. Rows of one paper whose names start the same way are variants of
one method too (`group_siblings` in `build.py`): "GroupLane-Res18" and "GroupLane-Res50" become the method GroupLane with the
variants Res18 and Res50, "Pro3D w/ BEVSpread" and "Pro3D w/ BEVHeight" become Pro3D. The start is cut at a space, hyphen or
underscore, a generic start (a backbone such as ViT, or a word such as Baseline) never counts, and rows of different papers are
never put together.

A board with a split of its own is not a board of its own: the validation results of a dataset are the Val option of the Split
filter. A board that used to exist apart keeps its stored readings through `also_raw` (an entry of `benchmarks.json` naming the
old board id), and a row both have is shown once.

Every board has a description with a link to the official homepage of its dataset or benchmark and to the paper that introduces
it (`links.json`, one entry per board; a test fails for a board without any link).

A board shows the rows that fit on the screen below its header when it opens (at least 10, at most 50); "Show more" adds 25. The
badge of a source in the Source column is a link to the page that row comes from.

## Entries without a paper, inputs from the paper

An entry that links no paper still has something to start from. `paper_titles.py` looks the title up from an arXiv id (arXiv
API), from a link to the paper on another site (its meta tags) or from the README of the code repository: a model names the
paper the repository accompanies, and the title is only accepted when it occurs in the README word for word (an arXiv link in the
README is taken as it stands). A page that shows nothing without scripts (IEEE Xplore) stays unresolved and is listed, so a title
can be added by hand (`--add URL "Title" --arxiv ID`). `build.py` reads the cache and fills in the title, the arXiv id and the
paper link, which also lets the paper be read and linked to its AV Atlas page. Entries whose source does not say which sensors
they use (camera, LiDAR, radar) inherit the answer found for their paper (`tag_entries.py --facet modality`); that applies only
to the paper's own method, never to a baseline row.

## Paper pages

`paper.html` has a Benchmarks panel: for each board the paper has own results on, its best result per split, the rank among all
rows of that split (also below the top 200 of the board page), whether the result is on the board's official leaderboard, and the
methods its results table compares with (`compared_rows.py` keeps the other rows of the tables the reader accepted, so no model
is called). The data is `data/built/papers/shard-NN.json`, 64 shards by title hash like `abstracts/`. A benchmark that no board
follows is not listed; the panel stays hidden for a paper without results. A board that is not revealed yet (below) is left out of
the panel too.

## Which boards are shown

Every board in `benchmarks.json` is built and kept, but the overview (and the paper pages' panel) show it only once results of
`MIN_PAPERS` different papers (5, in `scripts/build.py`) are on it and its page lists at least `MIN_METHODS` methods (5; the
number on its card) before a filter is touched, so a board that is thin on its page is not shown however many papers
touch it. A row with no paper behind it, as on an official leaderboard, counts once for each different method name. A smaller board stays reachable by its address: its page looks like any other (no note about
it) and is marked `noindex`. It appears by itself when a later update adds papers; nothing else has to be done.
`data/built/index.json` carries `paper_count` and `revealed` per board for the overview, and `papers` once for the whole index: the
different papers behind the listed boards, each counted once (rows with no paper add nothing), shown in the header next to the numbers
of leaderboards and results. The headings of the overview groups use `shortTask()` in `display.js` for the long tasks (21 characters at
most; a test checks every task of the config). The reason for five: the boards with
bad row labels or repeated numbers in the December 2026 review were mostly the ones with fewer papers, since there a single
paper's table is most of the board. Boards that are part of another (`hidden`) are never shown on their own.

The task of a board is free text in `benchmarks.json` (the reader's prompts quote it, and their cache is keyed by the prompt,
so changing its letters would make every stored answer miss). `build.py` shows it in Title Case ("Novel View Synthesis",
"Closed-Loop Driving"), the same for every board, which also makes "Closed-loop driving" and "closed-loop driving" one group on the
overview. The same goes for every other text that is shown as a note or label and comes from papers or from the config (a
row's setup and its "Table S4.T1, row 9", the methodology, metric names, variant labels): `capfirst` in `build.py` puts a
capital at its start, except where the first word has a capital of its own (nuScenes, mIoU, arXiv).

## What the page shows

- **Numbers:** a bold number is the best value of its column among the methods listed (higher or lower by the
  metric's direction; values that look equal at the printed precision are all bold). Nothing else in the table is
  coloured, the sorted column is shown by the arrow in its header, and a row is only highlighted under the pointer.
- **Names:** an entry named by its paper title shows the part before the first colon, longer names are cut at a word
  boundary (`LBDisplay.shortName`); the full text is in the tooltip. A paper line under a method is left out when it
  only repeats the method's name.
- **Code:** an icon link (GitHub mark for github.com, `</>` otherwise); entries without code show nothing.
- **Best over time:** the y axis names the metric, its unit and which way is better. A point far from the rest is
  left out of the picture, counted under the chart ("1 method outside the plotted range", names on hover) and kept in
  the table. The rule is Tukey's far-out fence on the plotted metric (3 interquartile ranges beyond the quartiles);
  it needs 6 plotted methods and is off when it would drop a quarter of them. Dots are coloured by inputs only when at
  least two groups of inputs each have 3 entries and 3% of the entries that name their inputs; then a small legend
  names those colours (everything else is grey, "Other or not stated"). With one group there is one colour and no legend.

## Sources and their terms

- **nuScenes.org**: the public JSON files the site itself serves (robots.txt allows them). nuScenes data and
  derived tables are CC BY-NC-SA 4.0. Its terms forbid using the owner's name, marks or logo without written
  consent, so sources are shown as neutral badges, not logos.
- **Papers with Code** (paperswithcode.co): the public read-only API, sequential requests, no key.
- **Paper tables**: numbers read from papers by a small model; a number is kept only when it appears in the
  table text as printed.
- **Other official leaderboards**, read by one fetcher per site in `scripts/official/` (`python scripts/fetch_official.py`):
  the CARLA leaderboard (four public JSON files), the NAVSIM and DriveLM competition Spaces on Hugging Face (the public
  leaderboard tab), the static ONCE tables, SegmentMeIfYouCan (its `leaderboard.json`), IDD, and the leaderboards that EvalAI's
  public API returns without a login (Argoverse 1 and 2, nuPlan, Occ3D, OpenLane-V2). Each makes one request per page or
  endpoint, identifies itself as `av-atlas-leaderboards`, honours a Crawl-delay, caches the raw answer in `data/raw/_cache/` and
  reads the cache on a rerun (`--refresh` fetches again). A fetcher never logs in and never works around a bot check, and drops
  personal data the pages carry (uploader names, e-mail addresses). `docs/source-terms.md` lists which official leaderboards are
  read, which are left out because their terms or robots.txt forbid automated reading, and why; the overview page says the same
  in one note.

Each source's terms are repeated in `benchmarks.json` and in the badge tooltip on the page.

See `docs/design-notes.md` for what other leaderboards do and `docs/reproduction.md` for the idea of
independent reproductions.
