# Leaderboards

Benchmark results for autonomous driving tasks, one page per dataset and task, merged from several
sources. Everything that belongs to the leaderboards is in this folder; the rest of AV Atlas only
links to it (a nav entry and a copy step in `scripts/build_public_site.py`).

## Folder map

| Path | What |
|---|---|
| `benchmarks.json` | The one place that knows about tasks: metrics (direction, unit, decimals), filters, track presets, per-method breakdown charts, and where every source keeps every value. A new benchmark is a new entry. |
| `facets.json` | Reusable board-specific dropdowns ("facets": supervision, test-time tricks, future frames, privileged input, extra data). |
| `scripts/fetch.py` | Raw downloads of the sources, one request at a time. |
| `scripts/build.py` | Merge, flags, ranking, top 200 per split. |
| `scripts/tag_entries.py` | Fills the facet tags of entries (supervision so far) from names, notes and the papers; see "Board-specific dropdowns". |
| `scripts/extract_paper_results.py` | Optional: reads result tables from paper PDFs with a small model. |
| `scripts/check_pwc_coverage.py` | Which recent papers about a dataset are missing from Papers with Code. |
| `scripts/nuscenes_curves.py` | Reads the precision-recall curves of the top nuScenes detection methods out of their summary PDFs. |
| `scripts/pdfs/` | Collecting open-access PDFs (private, never published) and the list of where each came from. |
| `site/` | The pages: `index.html` (overview), `benchmark.html` + `benchmark.js` (one leaderboard), `facets.js` (filter helpers), `leaderboards.css`. Published as `/leaderboards/`. |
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
(`tags` in a `<board>.paper.json` row), a rule on the entry's own name or notes, then the cached decision about
the entry's paper (only for rows that are that paper's own method). The built file also carries the facet
definitions, so the page never reads `benchmarks.json`. The page keeps the choice in its address
(`?id=sceneflow-av2&supervision=unsupervised`).

`scripts/tag_entries.py` makes the paper decisions for the supervision facet. It shows a small model the title,
abstract and the most relevant sentences of the paper (from the arXiv HTML when downloaded) and keeps the answer
only when the quote the model gives is really in that text and a keyword rule agrees; anything else stays
untagged. Decisions are cached per arXiv id in `data/tags_supervision.json`, so reruns cost nothing, and
`--recheck` judges the cached answers again after a rule change.

## Sources and their terms

- **nuScenes.org**: the public JSON files the site itself serves (robots.txt allows them). nuScenes data and
  derived tables are CC BY-NC-SA 4.0. Its terms forbid using the owner's name, marks or logo without written
  consent, so sources are shown as neutral badges, not logos.
- **Papers with Code** (paperswithcode.co): the public read-only API, sequential requests, no key.
- **Paper tables**: numbers read from papers by a small model; a number is kept only when it appears in the
  table text as printed.

Each source's terms are repeated in `benchmarks.json` and in the badge tooltip on the page.

See `docs/design-notes.md` for what other leaderboards do and `docs/reproduction.md` for the idea of
independent reproductions.
