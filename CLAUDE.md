# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working in this repository.

## What this is

AV Atlas is a static GitHub Pages site (`https://nightrome.github.io/av-atlas/`) that
tracks autonomous-vehicle research: who's publishing, which institutions/countries are
active, how topics have shifted over time, and which papers are most cited *within AV
research specifically*. Built from the complete, unfiltered proceedings of ~20 major
computer vision/robotics venues, not a keyword-filtered subset. See
[README.md](README.md) for the pipeline overview and [about.html](about.html)
(or the live About page) for exactly how papers are found, classified, and scored.

It used to live as a sub-app inside a private family monorepo (`family-portal`); it was
split out into this standalone repo so it can be developed and linked to independently.

## Commands

```bash
# Single command for everything: rebuilds the corpus (merge_corpus.py), rebuilds
# stats (aggregate.py), runs the full test suite, then publishes. Aborts before
# publishing if any step fails.
python scripts/build_public_site.py

# Preview on the staging site, then publish that build to production
python scripts/deploy.py --preview
python scripts/deploy.py --promote

# One-shot: build and push the built site to gh-pages (no preview). Deploys
# never commit to main; source changes go through pull requests.
python scripts/deploy.py

# Run just the test suite (stdlib unittest + plain-Node JS, no install needed)
python scripts/run_tests.py

# Serve the built site locally (run a build first so public/ exists)
cd public && python -m http.server 8747
# then open http://localhost:8747/index.html
```

GitHub Actions (`.github/workflows/tests.yml`) runs `run_tests.py` on every push to
`main` and every PR -- the Python unit tests only, since the smoke/regression tests
need the gitignored `data/stats.json`. `scripts/deploy.py` still runs the full
build/test pipeline locally before publishing, and `scripts/run_tests.py` should
be run before every commit.

**Never run `aggregate.py` or a raw build directly expecting freshly-crawled data to
already be reflected** -- always go through `scripts/build_public_site.py` (or
`scripts/deploy.py`, which calls it), since that's the one command that reruns
`merge_corpus.py` first. Crawler scripts (`mine_abstracts.py`,
`backfill_citing_venues.py`, `enrich_av_authors.py`, ...) write straight into
`data/papers_full.json` or `data/venues/*.json` and stop there -- nothing about running
one guarantees its results reach `stats.json` or the live site on its own.

**Don't run `merge_corpus.py`/`aggregate.py` directly against this checkout while a
crawler script is still running against it in the background** -- both would be writing
`papers_full.json` at once, and the crawler's next periodic save can silently clobber
the fresh merge.

## Architecture

- `site/` -- every source file the published site is built from: `index.html`,
  `authors.html`, `institutions.html`, `venues.html`, `countries.html`,
  `categories.html`, `network.html`, `insights.html`, `about.html`, `author.html`,
  `institution.html`, `venue.html`, `paper.html`, `compare.html` (the pages), the
  shared JS/CSS below, `logo.svg`/`og-image.png`, and `site/assets/` (vendored
  institution/venue logos). `build_public_site.py` copies this tree into `public/`
  alongside a fresh `stats.json`; there's no build step for the pages themselves.
  Each page reads `stats.json` (or the sharded `non_av_papers/shard-NN.json`
  files for the "include non-AV papers" view) at runtime.
- `site/nav.js` -- shared top nav bar, injected into every page via `<nav id="topnav">`.
- `site/filters.js` -- shared filter-bar component (`renderFilterBar`) used across the
  listing pages.
- `site/sortable.js` -- shared click-to-sort-any-column table behavior.
- `site/theme.css` + `site/theme-light.css` -- `theme.css` defines the base CSS custom
  properties (`--bg`, `--panel`, `--border`, `--text`, `--muted`, `--accent`,
  `--accent2`) and body reset; `theme-light.css` layers AV Atlas's actual light/modern
  palette on top (indigo `#4f46e5` + amber `#f59e0b`).
- `site/logo.svg` -- the site mark (car + LiDAR dome + scan), used as the favicon and in
  the nav bar brand.
- `site/og-image.png` -- static 1200x630 social share card (same mark/palette as
  logo.svg), referenced by every page's Open Graph/Twitter Card meta tags.
  Hand-generated, not rebuilt by any script -- regenerate only if the brand mark changes.
- `leaderboards/` -- everything for the benchmark leaderboards (config, scripts, pages, tests, notes);
  see its README. Published as `/leaderboards/`.
- `scripts/` -- the whole data pipeline (see README.md) plus `build_public_site.py` and
  `deploy.py`.
- `data/` -- the crawled/derived corpus. The large derived files (`papers_full.json`,
  `stats.json`, `non_av_papers/shard-NN.json`, `abstracts/shard-NN.json`,
  citation-graph side files, reference-list dumps) are gitignored -- regenerable
  from the smaller tracked source files (`data/venues/*.json`, `scholar_profiles.json`,
  `orcids.json`, ...), not worth the repo bloat or unreviewable diffs. `data/abstracts/`
  and `data/non_av_papers/` are both sharded out of `stats.json`-adjacent output the
  same way (see DECISIONS.md's "Abstracts sharded out of stats.json" entry) --
  `paper.html` fetches a single shard for a one-paper lookup (computing which one
  from the paper's title via the same hash `aggregate.py`'s `shard_index()` uses),
  while `filters.js`/`author.html` fetch and concatenate every `non_av_papers/`
  shard when they need the whole non-AV set.
- `tests/` -- pure-JS logic tests (`*.test.js`, plain Node) plus a smoke test
  (`qa_smoke_test.js`) and a structural UI regression test (`ui_regression_test.js`),
  both run via `dom_stub.js` against real page scripts and real data.
- `scripts/tests/` -- Python unit tests (stdlib `unittest`).

## Git conventions

- Commit author: Holger Caesar (nightrome), `1212780+nightrome@users.noreply.github.com`
- No `Co-Authored-By` or "Generated with" lines for Claude in commits or PR descriptions; commits show only the maintainer
- No researcher names in PR or MR titles; describe the change generically
- Never commit `.env` (real API keys) or anything under `data/` that's gitignored (see
  `.gitignore` for the reasoning behind each entry)

## Personal information

- Avoid saving information about specific people anywhere in the repo: no notes such as "we
  spot-checked X", no remarks about a named researcher, no special handling described by name.
  All authors are treated the same way.
- What the site needs to identify a researcher (names on papers, ORCID, Google Scholar profile
  links, affiliations from the papers) is bibliographic data and stays. Notes, examples and
  comments that single out a person do not.
- Use synthetic names ("Jane Doe") in docs, comments and tests.
- Never store e-mail addresses. Scraped text keeps only the domain
  (`scripts/email_addresses.py`), and a test fails if a tracked data file holds an address.
- This applies to Claude's own notes, commit messages and PR text as well.
