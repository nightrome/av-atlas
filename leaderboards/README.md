# Leaderboards

Benchmark results for autonomous driving tasks, one page per dataset and task, merged from several
sources. Everything that belongs to the leaderboards is in this folder; the rest of AV Atlas only
links to it (a nav entry and a copy step in `scripts/build_public_site.py`).

## Folder map

| Path | What |
|---|---|
| `benchmarks.json` | The one place that knows about tasks: metrics (direction, unit, decimals), filters, track presets, per-method breakdown charts, and where every source keeps every value. A new benchmark is a new entry. |
| `scripts/fetch.py` | Raw downloads of the sources, one request at a time. |
| `scripts/build.py` | Merge, flags, ranking, top 200 per split. |
| `scripts/extract_paper_results.py` | Optional: reads result tables from paper PDFs with a small model. |
| `scripts/check_pwc_coverage.py` | Which recent papers about a dataset are missing from Papers with Code. |
| `scripts/nuscenes_curves.py` | Reads the precision-recall curves of the top nuScenes detection methods out of their summary PDFs. |
| `scripts/pdfs/` | Collecting open-access PDFs (private, never published) and the list of where each came from. |
| `site/` | The pages: `index.html` (overview), `benchmark.html` + `benchmark.js` (one leaderboard), `leaderboards.css`. Published as `/leaderboards/`. |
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
