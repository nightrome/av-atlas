// Shared filter bar + metric switcher, used by every av-atlas page so
// filtering/ranking works consistently everywhere, not just the Overview page.
(function () {
  const style = document.createElement('style');
  style.textContent = `
    /* A wide table (many columns, or long text cells) must scroll inside
       its own box, not push the whole page wider -- without this, a table
       on a narrow/mobile viewport drags the entire <body> into horizontal
       scroll instead (reported: "on my phone all tables on Papers
       page go out of the limits"). Wrap any <table> that might overflow in
       <div class="table-scroll">...</div>. */
    .table-scroll { overflow-x: auto; }
    /* A soft shadow on whichever edge still has hidden columns, so a table
       that scrolls sideways on a phone does not look cut off by accident.
       The "local" layers cover the shadows once the edge is reached. */
    .table-scroll {
      background:
        linear-gradient(to right, var(--panel) 30%, rgba(255,255,255,0)) left center / 32px 100% no-repeat local,
        linear-gradient(to left, var(--panel) 30%, rgba(255,255,255,0)) right center / 32px 100% no-repeat local,
        radial-gradient(farthest-side at 0 50%, rgba(0,0,0,0.18), rgba(0,0,0,0)) left center / 10px 100% no-repeat scroll,
        radial-gradient(farthest-side at 100% 50%, rgba(0,0,0,0.18), rgba(0,0,0,0)) right center / 10px 100% no-repeat scroll;
    }

    /* A long paper title otherwise wraps unpredictably across a table's
       other columns, especially next to narrower numeric ones -- a fixed
       max-width + ellipsis keeps every row the same height, with the full
       title still available via the link's title="" attribute on hover. */
    .truncate-cell {
      display: inline-block; max-width: 420px; overflow: hidden;
      text-overflow: ellipsis; white-space: nowrap; vertical-align: bottom;
    }

    /* One consistent control panel per page: a top row of controls (search,
       then filter dropdowns, then sort), a middle row of active-filter chips
       + result count, and a bottom row for "Show N" -- same structure and
       same visual language (panel/border/radius) on every page, so a reader
       who's learned one page's controls already knows every other page's. */
    .controls-panel { background: var(--panel); border: 1px solid var(--border); border-radius: 10px; padding: 14px 16px; margin-bottom: 16px; }
    /* One grid for every page: equal-width cells, controls fill them in order
       (filters first, Sort by and Show top last), so all pages line up the same way. */
    .filter-bar { display: grid; grid-template-columns: repeat(6, 1fr); align-items: end; gap: 14px 16px; }
    @media (max-width: 1000px) { .filter-bar { grid-template-columns: repeat(4, 1fr); } }
    @media (max-width: 700px) { .filter-bar { grid-template-columns: repeat(2, 1fr); } }
    .filter-bar .field { display: flex; flex-direction: column; gap: 4px; }
    .filter-bar .field-label { font-size: 0.74em; color: var(--muted); text-transform: uppercase; letter-spacing: 0.03em; font-weight: 600; }
    .filter-bar select {
      background: var(--panel2); color: var(--text); border: 1px solid var(--border);
      border-radius: 6px; padding: 6px 8px; font-size: 0.88em; min-height: 32px;
      /* A long option (a venue/category name) otherwise sizes the closed
         select to fit it in full, which was routinely wide enough to push
         a later field (e.g. Venue) onto its own wrapped row -- capped so
         a run of several dropdowns has a real chance of sharing one row;
         the full text is still available in the open dropdown and via the
         title="" set below. */
      width: 100%; box-sizing: border-box; overflow: hidden; text-overflow: ellipsis;
    }
    .filter-bar .search-field {
      /* flex-grow: 0, not 1 -- the search box used to stretch to fill all
         leftover row width (past 500px on a typical viewport) purely
         because it came first, at the direct expense of later fields
         (Venue, Year, ...) having room to share that row instead of
         wrapping (reported: "the [Venue field] must be one row up").
         220-320px is already generous for a title/name search. */
      grid-column: span 2;
    }
    .filter-bar .checkbox-field {
      flex-direction: row; align-items: center; gap: 6px; cursor: pointer;
      font-size: 0.88em; padding-bottom: 6px; white-space: nowrap;
    }
    .filter-bar .checkbox-field input { margin: 0; cursor: pointer; }
    .filter-bar .search-field input {
      width: 100%; background: var(--panel2); color: var(--text); border: 1px solid var(--border);
      border-radius: 6px; padding: 6px 10px; font-size: 0.9em; box-sizing: border-box; min-height: 32px;
    }
    .filter-bar .search-field input:focus { outline: 2px solid var(--accent); outline-offset: -1px; }
    .pagination-row { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; font-size: 0.85em; color: var(--muted); margin: 8px 0; }
    .pagination-row button {
      background: var(--panel2); color: var(--text); border: 1px solid var(--border); border-radius: 6px;
      padding: 4px 10px; font-size: 0.95em; cursor: pointer;
    }
    .pagination-row button:hover:not(:disabled) { border-color: var(--accent); color: var(--accent); }
    .pagination-row button:disabled { opacity: 0.4; cursor: default; }
    .pagination-row .page-size { display: inline-flex; align-items: center; gap: 6px; margin-right: 4px; }
    .pagination-row .page-size select {
      background: var(--panel2); color: var(--text); border: 1px solid var(--border);
      border-radius: 6px; padding: 3px 6px; font-size: 0.95em; cursor: pointer;
    }
    /* An info affordance in a panel/section header row -- a hover/tap tooltip
       describing what a table shows. Uses a data-tip attribute + ::after so
       it works without JS. A base layout for .panel-title-row so the icon
       lands top-right consistently even on pages that don't style the class
       themselves. */
    .panel-title-row { position: relative; }
    .info-tip {
      display: inline-flex; align-items: center; justify-content: center;
      width: 16px; height: 16px; border-radius: 50%; border: 1px solid var(--border);
      color: var(--muted); font-size: 11px; font-style: normal; font-weight: 700;
      cursor: help; flex-shrink: 0; user-select: none; margin-left: auto;
    }
    .info-tip:hover, .info-tip:focus { color: var(--accent); border-color: var(--accent); outline: none; }
    .info-tip::after {
      content: attr(data-tip); position: absolute; right: 0; top: calc(100% + 6px);
      width: max-content; max-width: min(320px, 80vw); white-space: normal;
      background: var(--panel); color: var(--text); border: 1px solid var(--border);
      border-radius: 8px; padding: 8px 10px; font-size: 0.82em; font-weight: 400; line-height: 1.4;
      box-shadow: 0 4px 14px rgba(0,0,0,0.25); z-index: 20;
      opacity: 0; visibility: hidden; transition: opacity 0.12s;
    }
    .info-tip:hover::after, .info-tip:focus::after { opacity: 1; visibility: visible; }
    .controls-meta-row { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; width: 100%; box-sizing: border-box; margin-top: 12px; padding-top: 12px; border-top: 1px solid var(--border); }
    .controls-meta-row:empty { display: none; }
    .chip-row { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
    .chip { display: inline-flex; align-items: center; gap: 6px; background: var(--accent); color: #fff; border-radius: 14px; padding: 4px 6px 4px 12px; font-size: 0.82em; }
    .chip button { background: rgba(255,255,255,0.25); border: none; color: #fff; border-radius: 50%; width: 18px; height: 18px; cursor: pointer; font-size: 0.85em; line-height: 1; }
    .chip button:hover { background: rgba(255,255,255,0.4); }
    .result-count { color: var(--muted); font-size: 0.85em; margin-left: auto; white-space: nowrap; }
    .clear-all-btn {
      background: none; border: 1px solid var(--border); color: var(--muted); border-radius: 6px;
      padding: 4px 10px; font-size: 0.82em; cursor: pointer; white-space: nowrap;
    }
    .clear-all-btn:hover { border-color: var(--accent); color: var(--accent); }
    .legend-toggle-all { display: flex; gap: 10px; width: 100%; margin-bottom: 2px; }
    .legend-toggle-all button {
      background: none; border: none; color: var(--muted); font-size: 0.78em; cursor: pointer;
      padding: 0; text-decoration: underline;
    }
    .legend-toggle-all button:hover { color: var(--accent); }
    .empty-state {
      display: flex; flex-direction: column; align-items: flex-start; gap: 10px;
      padding: 24px 4px; color: var(--muted); font-size: 0.92em;
    }
    .empty-state p { margin: 0; }
    .av-loading-row {
      display: flex; align-items: center; gap: 10px; padding: 14px 16px; color: var(--muted); font-size: 0.9em;
      background: var(--panel); border: 1px solid var(--border); border-radius: 10px;
    }
    .av-spinner {
      width: 16px; height: 16px; border-radius: 50%; flex-shrink: 0;
      border: 2px solid var(--border); border-top-color: var(--accent);
      animation: av-spin 0.7s linear infinite;
    }
    @keyframes av-spin { to { transform: rotate(360deg); } }
    @media (prefers-reduced-motion: reduce) { .av-spinner { animation: none; } }
    .detail-back-link {
      display: inline-block; color: var(--muted); text-decoration: none; font-size: 0.88em;
      margin-bottom: 12px;
    }
    .detail-back-link:hover { color: var(--accent); text-decoration: underline; }
    .limit-row { display: flex; align-items: center; gap: 8px; font-size: 0.85em; color: var(--muted); }
    .limit-row select { background: var(--panel2); color: var(--text); border: 1px solid var(--border); border-radius: 6px; padding: 4px 6px; font-size: 0.95em; }
    .panel-title-row { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
    .export-csv-btn {
      background: var(--panel2); color: var(--text); border: 1px solid var(--border); border-radius: 6px;
      padding: 5px 10px; font-size: 0.82em; cursor: pointer;
    }
    .export-csv-btn:hover { border-color: var(--accent); color: var(--accent); }
    .export-row { display: inline-flex; gap: 6px; }
    .export-badge {
      display: inline-flex; align-items: center; gap: 4px;
      background: var(--panel2); color: var(--muted); border: 1px solid var(--border);
      border-radius: 6px; padding: 3px 8px; font-size: 0.74em; font-weight: 700;
      letter-spacing: 0.03em; cursor: pointer;
    }
    .export-badge:hover { border-color: var(--accent); color: var(--accent); }
    .export-badge::before { content: "\\2913"; font-weight: 400; font-size: 1.1em; line-height: 1; }
    .sum-row td { font-weight: 600; border-top: 2px solid var(--border); border-bottom: none; color: var(--text); }

    .av-toast {
      position: fixed; left: 50%; bottom: 24px; transform: translate(-50%, 12px);
      background: var(--text); color: var(--panel); padding: 9px 18px; border-radius: 8px;
      font-size: 0.86em; box-shadow: 0 6px 20px rgba(0,0,0,0.3); opacity: 0; pointer-events: none;
      transition: opacity 0.18s, transform 0.18s; z-index: 200; max-width: 90vw;
      overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
    }
    .av-toast.show { opacity: 1; transform: translate(-50%, 0); }

    /* Below ~480px, the filter bar's several fields wrapping mid-row reads
       as cramped/misaligned rather than a clean stack -- force every field
       (including the search box) to its own full-width row instead. */
    @media (max-width: 480px) {
      .filter-bar { grid-template-columns: 1fr; }
      .filter-bar .search-field { grid-column: auto; }
    }

    /* Collapsible filter panel -- see renderFilterBar's syncToggle. The
       button is hidden entirely on wide screens, where the panel is short
       enough that hiding it would only add a click. */
    .filter-toggle {
      display: none; width: 100%; text-align: left; background: var(--panel2);
      color: var(--text); border: 1px solid var(--border); border-radius: 6px;
      padding: 8px 10px; font: inherit; font-size: 0.9em; font-weight: 600; cursor: pointer;
    }
    .filter-toggle:hover { border-color: var(--accent); color: var(--accent); }
    @media (max-width: 700px) {
      .filter-toggle { display: block; }
      .filter-bar-rows.collapsed { display: none; }
      .filter-bar-rows { margin-top: 12px; }
    }

    /* Compare selection (renderCompareSelection). The bar sits above
       back-to-top and only appears once something is ticked, so it costs
       nothing on a page nobody is comparing on. */
    .compare-col { width: 26px; padding-right: 0 !important; }
    .compare-check { cursor: pointer; }
    .compare-bar {
      position: fixed; left: 50%; bottom: 20px; transform: translateX(-50%) translateY(8px);
      z-index: 60; display: flex; align-items: center; gap: 12px;
      background: var(--panel); border: 1px solid var(--border); border-radius: 10px;
      padding: 10px 14px; font-size: 0.88em; box-shadow: 0 6px 20px rgba(0,0,0,0.18);
      opacity: 0; pointer-events: none; transition: opacity 0.15s, transform 0.15s;
    }
    .compare-bar.show { opacity: 1; pointer-events: auto; transform: translateX(-50%) translateY(0); }
    .compare-bar .compare-clear {
      background: none; border: 1px solid var(--border); border-radius: 6px;
      color: var(--muted); font: inherit; padding: 4px 10px; cursor: pointer;
    }
    .compare-bar .compare-clear:hover { border-color: var(--accent); color: var(--accent); }
    .compare-bar .compare-go {
      background: var(--accent); color: #fff; border-radius: 6px; padding: 5px 12px;
      text-decoration: none; font-weight: 600;
    }
    .compare-bar .compare-go.disabled { background: var(--border); color: var(--muted); cursor: default; }
    @media (max-width: 480px) { .compare-bar { left: 12px; right: 12px; transform: none; } }

    .back-to-top-btn {
      position: fixed; right: 20px; bottom: 20px; z-index: 50;
      background: var(--panel); color: var(--text); border: 1px solid var(--border);
      border-radius: 50%; width: 42px; height: 42px; font-size: 1.1em; cursor: pointer;
      box-shadow: 0 4px 14px rgba(0,0,0,0.25); opacity: 0; pointer-events: none;
      transition: opacity 0.15s, transform 0.15s;
    }
    .back-to-top-btn.show { opacity: 1; pointer-events: auto; }
    .back-to-top-btn:hover { border-color: var(--accent); color: var(--accent); transform: translateY(-2px); }

    /* Ranking pills shown near the top of every detail page (author, institution,
       venue, paper) -- each is this entity's position on the matching overview
       page's default ranking, and links back to it. */
    .rank-badges { display: flex; flex-wrap: wrap; gap: 8px; margin: 10px 0 4px; }
    .rank-badges:empty { display: none; }
    .rank-badge {
      display: inline-flex; align-items: baseline; gap: 5px;
      background: var(--panel2); border: 1px solid var(--border); border-radius: 20px;
      padding: 3px 11px; font-size: 0.82em; color: var(--muted); text-decoration: none;
      white-space: nowrap;
    }
    .rank-badge:hover { border-color: var(--accent); color: var(--accent); }
    .rank-badge b { color: var(--text); font-variant-numeric: tabular-nums; font-weight: 700; }
    .rank-badge:hover b { color: var(--accent); }
    .rank-badge .rank-of { font-size: 0.92em; opacity: 0.8; }
  `;
  document.head.appendChild(style);

  // stats.json is tens of MB -- on a slow connection a first-time visitor
  // otherwise stares at a blank page for several seconds with zero
  // indication anything is happening. #filter-bar-container already sits in
  // every page's static markup before this <script> tag runs, so this fills
  // it with a spinner immediately; renderFilterBar's own `container.innerHTML
  // = ''` (once stats.json actually resolves) clears it automatically --
  // no separate "hide the spinner" call needed anywhere.
  (function showInitialLoadingSpinner() {
    const el = document.getElementById('filter-bar-container');
    if (!el) return;
    el.innerHTML = '';
    const row = document.createElement('div');
    row.className = 'av-loading-row';
    const spinner = document.createElement('span');
    spinner.className = 'av-spinner';
    row.appendChild(spinner);
    row.appendChild(document.createTextNode('Loading…'));
    el.appendChild(row);
  })();

  // Citations always come from the in-corpus count -- how many other papers
  // already in this corpus cite it -- never OpenAlex or any other external
  // provider. There is no user-facing choice here (there used to be a
  // picker; it's gone): a blend of an external global count and this
  // in-corpus one mixes two incomparable scales into one number with no way
  // to tell which source produced it, and OpenAlex's own counts can't be
  // redistributed the way a number computed entirely in-house can. See
  // Methodology.
  function inCorpusCitations(p) {
    // No in_corpus entry means the citation graph found nothing citing this
    // paper -- a real 0, not "unknown". aggregate.py's citation_count()
    // makes the same call server-side; kept in sync here for the client's
    // own re-derivation off citations_by_source.
    // The published stats.json leaves citations_by_source off when it only repeats
    // `citations`, so a paper without it keeps the number it already has.
    if (p.citations_by_source == null) return p.citations || 0;
    const c = (p.citations_by_source["in_corpus"] || {}).count;
    return c != null ? c : 0;
  }

  // Every page already reads p.citations directly off stats.all_papers
  // (Papers table, aggregateByDimension, the researcher/venues/timelines
  // pages' own client-side grouping -- see DECISIONS.md's "Filters compute
  // client-side" section). Rather than thread the citation field through
  // every one of those call sites, mutate it in place once, right after
  // fetching stats.json and before anything renders.
  // The newest, still-incomplete year in the corpus. Set once from
  // corpus_stats when a page loads stats.json, so every chart applies the
  // same rule without each page having to remember to.
  window.PARTIAL_YEAR = null;

  window.applyCitationSource = function (stats) {
    const py = (stats.corpus_stats || {}).partial_year;
    if (py != null) window.PARTIAL_YEAR = py;
    const mutate = p => { p.citations = inCorpusCitations(p); };
    // top_papers is a server-side slice of the same underlying list as
    // all_papers, but after JSON.parse each paper that appears in both is
    // two independent JS objects, not shared references -- mutating one
    // array would silently leave the other showing stale numbers.
    (stats.all_papers || []).forEach(mutate);
    (stats.top_papers || []).forEach(mutate);
    return stats;
  };

  // ---- Glossary -------------------------------------------------------
  //
  // One canonical definition per term the site puts in front of a reader.
  // Every table header, stat tile and info tip that names one of these
  // pulls its wording from here via data-term="..." + applyGlossary(),
  // instead of carrying its own hand-written title="" string. Before this,
  // the citation-column tooltip alone was copy-pasted into nine separate
  // files, which is exactly how they drift apart -- and several terms the
  // UI uses as if they were self-explanatory ("Early citations", "Citing
  // instances", "Career span") had no definition anywhere at all.
  //
  // `short` is the hover/tooltip text (must stand alone out of context);
  // `label` is the human name; about.html renders the whole table as a
  // visible glossary from this same object, so the page a reader is sent
  // to and the tooltip they hovered can never say different things.
  window.GLOSSARY = {
    citations: {
      label: 'Citations',
      short: 'How many papers in this corpus cite this one -- AV papers and non-AV papers together. '
        + "Counted only within this corpus, never from an external citation database, so it is far "
        + 'lower than a Google Scholar count and measures standing within AV research specifically. '
        + 'Reference lists have been parsed for part of the corpus, not all of it, so this is a '
        + 'lower bound that only grows -- 0 means no citer found yet, not confirmed uncited.',
    },
    citations_group: {
      label: 'Citations',
      short: 'How many papers in this corpus cite a paper in this group -- AV and non-AV citers '
        + 'together. Counted only within this corpus, never from an external citation database, and '
        + 'a lower bound: reference lists have been parsed for part of the corpus, not all of it.',
    },
    citations_per_paper: {
      label: 'Citations / paper',
      short: 'Average in-corpus citations per paper: the group\'s citations divided by all its papers, '
        + 'uncited ones included, rounded to a whole number. A small group with one famous paper can score '
        + 'very highly here, so read it alongside the paper count.',
    },
    h_index: {
      label: 'h-index',
      short: 'The largest h such that h of the group\'s papers each have at least h in-corpus citations. '
        + 'Counted only within this corpus, like the citation counts, so it is far lower than an h-index '
        + 'from Google Scholar or Scopus and measures standing within AV research specifically. '
        + 'It rewards a body of well-cited work over one famous paper, and it can only grow as reference '
        + 'lists are parsed.',
    },
    early_citations: {
      label: 'Early citations',
      short: 'In-corpus citations received within 2 years of publication: a leading indicator of '
        + 'uptake, not a substitute for the total. Blank for papers not yet 2 years old.',
    },
    career_span: {
      label: 'Career span',
      short: "Years between this author's first and last AV paper in this corpus (0 if both fall in "
        + 'the same year). Not their real career length -- work before, after or outside AV is not counted.',
    },
    self_citation_pct: {
      label: 'Self-citation %',
      short: "Share of this author's in-corpus citations that come from their own later papers rather "
        + 'than from an independent author.',
    },
    non_av_papers: {
      label: 'Non-AV papers',
      short: 'How many other papers by this author are in the corpus but were not classified as '
        + 'AV-relevant. Shown because the corpus holds complete proceedings, not an AV-only subset.',
    },
    citing_instances: {
      label: 'Citing instances',
      short: 'How many separate papers by this author cite the work being viewed. One author citing '
        + 'it across five of their own papers counts as five.',
    },
    av_paper_ratio: {
      label: 'AV paper ratio',
      short: "Share of this venue's collected papers that were classified AV-relevant. A measure of "
        + "how much of the venue is about AV, not of the venue's quality or size.",
    },
    most_cited_paper: {
      label: 'Most-cited paper',
      short: 'The paper from this venue with the most in-corpus citations. Not a best-paper award.',
    },
    cd_index: {
      label: 'Disruption index (CD)',
      short: 'How later work engages with a paper: +1 means citers cite it instead of its own '
        + 'references (disruptive); -1 means they cite it alongside those references (consolidating). '
        + 'Funk & Owen-Smith (2017). Only computed where enough in-corpus citers exist.',
    },
    affiliation_coverage: {
      label: 'Affiliation coverage',
      short: 'Author affiliations are read from paper PDFs and preprint HTML, a process that is still '
        + 'incomplete. Institution and country figures are computed only over papers whose affiliations '
        + 'have been resolved, so they describe that subset, not the whole corpus.',
    },
  };

  // Fills in title= and aria-label= from GLOSSARY for every element under
  // `root` carrying data-term. Safe to call more than once and safe to call
  // on a page that has no data-term elements at all.
  window.applyGlossary = function (root) {
    (root || document).querySelectorAll('[data-term]').forEach(el => {
      const entry = GLOSSARY[el.getAttribute('data-term')];
      if (!entry) return;
      el.title = entry.short;
      if (!el.getAttribute('aria-label')) el.setAttribute('aria-label', `${entry.label}: ${entry.short}`);
    });
  };
  document.addEventListener('DOMContentLoaded', () => applyGlossary(document));

  // Human-readable labels for the raw category slugs papers are tagged with
  // -- used to be duplicated (categories.html had its own private copy;
  // every other page just showed the raw slug, e.g. "llm-vlm-driving",
  // straight from the data). Centralized here so the Category dropdown and
  // every table's Category column show the same friendly name everywhere.
  window.CATEGORY_LABELS = {
    'control': 'Control',
    'llm-vlm-driving': 'LLM/VLM for Driving',
    'dataset-benchmark-paper': 'Datasets',
    'simulation-benchmarking': 'Simulation',
    'end-to-end-driving': 'End-to-End Driving & Planning',
    'world-models': 'World Models',
    'reinforcement-learning': 'Reinforcement Learning',
    'domain-adaptation': 'Domain Adaptation & Generalization',
    'adversarial-robustness-safety': 'Adversarial Robustness & Safety',
    'tracking': 'Tracking',
    'mapping': 'Mapping',
    'localization': 'Localization',
    'segmentation': 'Segmentation',
    'occupancy': 'Occupancy Prediction',
    'v2x-cooperative': 'V2X / Cooperative Perception',
    'depth-3d-geometry': 'Depth & 3D Geometry',
    'novel-view-synthesis': 'Novel View Synthesis',
    'optical-flow': 'Optical & Scene Flow',
    'object-detection-2d': '2D Object Detection',
    'object-detection-3d': '3D Object Detection',
    'motion-prediction': 'Motion Prediction',
    'uncategorized': 'Uncategorized',
    'misc': 'Misc',
    'survey-review-paper': 'Surveys & Reviews',
    'explainability': 'Explainability & Interpretability',
    'sensor-fusion': 'Sensor Fusion',
    'driver-behavior-hmi': 'Driver Behavior & Human-Machine Interaction',
    'general-cv-ml-method': 'General CV/ML Method',
    'traffic-flow-management': 'Traffic Flow & Management',
    'platooning-cruise-control': 'Platooning & Cruise Control',
    'testing-validation': 'Testing, Validation & Safety Assurance',
    'sensor-calibration': 'Sensor Calibration & Setup',
    'vehicle-dynamics-powertrain': 'Vehicle Dynamics & Powertrain',
    'radar-perception': 'Radar Perception',
    'planning-decision-making': 'Planning & Decision-Making',
    'traffic-sign-signal-perception': 'Traffic Sign & Signal Perception',
  };
  // Matches if every word in the (already-lowercased) query appears
  // somewhere in text, in any order -- not just as one contiguous
  // substring. Flagged in review: searching a first and last name found nothing for
  // a name with a middle name in the corpus (after two prior
  // name-spelling variants got merged into this canonical one) because a
  // plain text.includes(query) requires the words to be adjacent with
  // nothing in between. A multi-word name search should work the way a
  // reader actually types a name they half-remember, not require they
  // guess the exact on-file spelling.
  window.matchesSearchQuery = function (text, query) {
    if (!query) return true;
    const words = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
    const haystack = (text || '').toLowerCase();
    return words.every(w => haystack.includes(w));
  };

  window.categoryLabel = function (cat) {
    if (!cat) return cat;
    return CATEGORY_LABELS[cat] || cat.split('-').map(w => w[0].toUpperCase() + w.slice(1)).join(' ');
  };

  // Venue codes stored on papers are the short form used in tables. This
  // maps each to its full name for the venue detail-page heading only.
  // Entries whose stored code is already the full name (most journals) are
  // deliberately absent -- venueDisplayName() then shows the code as-is.
  window.VENUE_LONG_NAMES = {
    '3DV': 'International Conference on 3D Vision',
    'AAAI': 'AAAI Conference on Artificial Intelligence',
    'ACC': 'American Control Conference',
    'ACM MM': 'ACM International Conference on Multimedia',
    'CDC': 'IEEE Conference on Decision and Control',
    'CVPR': 'IEEE/CVF Conference on Computer Vision and Pattern Recognition',
    'CVPRW': 'CVPR Workshops',
    'CoRL': 'Conference on Robot Learning',
    'ECCV': 'European Conference on Computer Vision',
    'ECCVW': 'ECCV Workshops',
    'IAVVC': 'IEEE International Automated Vehicle Validation Conference',
    'ICASSP': 'IEEE International Conference on Acoustics, Speech and Signal Processing',
    'ICCV': 'IEEE/CVF International Conference on Computer Vision',
    'ICCVW': 'ICCV Workshops',
    'ICLR': 'International Conference on Learning Representations',
    'ICPR': 'International Conference on Pattern Recognition',
    'ICRA': 'IEEE International Conference on Robotics and Automation',
    'IJCAI': 'International Joint Conference on Artificial Intelligence',
    'IJCNN': 'International Joint Conference on Neural Networks',
    'IROS': 'IEEE/RSJ International Conference on Intelligent Robots and Systems',
    'ITSC': 'IEEE International Conference on Intelligent Transportation Systems',
    'IV': 'IEEE Intelligent Vehicles Symposium',
    'NeurIPS': 'Conference on Neural Information Processing Systems',
    'RA-L': 'IEEE Robotics and Automation Letters',
    'SMC': 'IEEE International Conference on Systems, Man, and Cybernetics',
    'T-CST': 'IEEE Transactions on Control Systems Technology',
    'T-CSVT': 'IEEE Transactions on Circuits and Systems for Video Technology',
    'T-IP': 'IEEE Transactions on Image Processing',
    'T-ITS': 'IEEE Transactions on Intelligent Transportation Systems',
    'T-IV': 'IEEE Transactions on Intelligent Vehicles',
    'T-MM': 'IEEE Transactions on Multimedia',
    'T-RO': 'IEEE Transactions on Robotics',
    'TNNLS': 'IEEE Transactions on Neural Networks and Learning Systems',
    'TPAMI': 'IEEE Transactions on Pattern Analysis and Machine Intelligence',
    'TVT': 'IEEE Transactions on Vehicular Technology',
    'WACV': 'IEEE/CVF Winter Conference on Applications of Computer Vision',
    'WACVW': 'WACV Workshops',
  };
  // A handful of venues are stored under their full name but have a short
  // code readers know them by; show "Full Name (CODE)" for those too.
  window.VENUE_SHORT_CODES = {
    'IEEE Transactions on Vehicular Technology': 'TVT',
  };

  // Heading text for the venue detail page: "Full Name (CODE)" when both are
  // known, otherwise whichever single form we have.
  window.venueDisplayName = function (venue) {
    if (!venue) return 'Unknown venue';
    var long = VENUE_LONG_NAMES[venue];
    if (long) return venue === long ? long : long + ' (' + venue + ')';
    var code = VENUE_SHORT_CODES[venue];
    if (code) return venue + ' (' + code + ')';
    return venue;
  };

  const FILTER_KEYS = ['category', 'venue', 'year', 'country', 'institution', 'author'];

  window.getFilters = function () {
    const p = new URLSearchParams(location.search);
    const out = {};
    FILTER_KEYS.forEach(k => { out[k] = p.get(k) || null; });
    return out;
  };

  // A pagination URL param is either "page" or "<something>_page" (a page
  // with more than one independently paged table -- e.g. author.html --
  // gives each its own key so they don't fight over a single "page").
  const PAGE_PARAM_RE = /(^|_)page$/;

  window.withParam = function (page, key, value) {
    const p = new URLSearchParams(location.search);
    if (value) p.set(key, value); else p.delete(key);
    // Changing any filter/sort/search resets pagination to page 1 -- without
    // this, a reader on page 3 of one filter combination who then narrows
    // the category would land on page 3 of the new, much shorter list,
    // which is silently either empty or the wrong slice. A change to one
    // table's own page key leaves the others alone.
    if (!PAGE_PARAM_RE.test(key)) {
      [...p.keys()].forEach(k => { if (PAGE_PARAM_RE.test(k)) p.delete(k); });
    }
    return page + (p.toString() ? '?' + p.toString() : '');
  };

  // Region helpers, shared by the Region control and the pages that apply it.
  // Pure functions of stats, so they can be tested without a DOM.
  window.regionNames = function (stats) {
    const named = (stats && stats.author_regions && stats.author_regions.regions) || [];
    if (named.length) return named;
    return [...new Set(Object.values((stats && stats.country_regions) || {}))].sort();
  };
  window.regionOfCountry = function (stats, country) {
    return ((stats && stats.country_regions) || {})[country] || null;
  };
  // The countries to offer when `region` is chosen: all of them when it is empty.
  window.countriesInRegion = function (stats, region, countries) {
    if (!region) return countries.slice();
    return countries.filter(c => window.regionOfCountry(stats, c) === region);
  };
  // URL after choosing `value` for the region parameter. A country parameter
  // on the same page (dependentParam) that is outside the new region is dropped.
  window.regionHref = function (stats, page, param, value, dependentParam) {
    const href = window.withParam(page, param, value || null);
    if (!dependentParam || !value) return href;
    const q = new URLSearchParams(href.split('?')[1] || '');
    const dep = q.get(dependentParam);
    if (dep && window.regionOfCountry(stats, dep) !== value) q.delete(dependentParam);
    return page + (q.toString() ? '?' + q.toString() : '');
  };

  // Same djb2-hash-mod-N as aggregate.py's shard_index() -- must stay in
  // sync by construction, not convention. Shared here (not copy-pasted per
  // page) since abstracts/, non_av_papers/ and citations/ are all sharded
  // by this exact scheme, and paper.html/index.html/network.html all need
  // to resolve a paper title to its shard number.
  const SHARD_COUNT = 64;
  window.shardIndex = function (title, numShards = SHARD_COUNT) {
    let h = 5381;
    for (let i = 0; i < title.length; i++) h = ((h * 33) + title.charCodeAt(i)) >>> 0;
    return h % numShards;
  };

  // Every sharded {key: value} directory aggregate.py writes via its
  // write_sharded_json() (citations/, author_detail/, institution_authors/,
  // non_av_author_stats/) uses this exact shape: SHARD_COUNT files, each a
  // flat object, a key living in shard shardIndex(key). Resolves exactly
  // the given keys by fetching only the shards they hash into, not all
  // SHARD_COUNT of them -- most callers only need a handful of entries
  // (one paper's citers, one author's own record, a page of authors), so
  // this is typically a few shard fetches, not the whole multi-MB set.
  // Returns a Map<key, value> covering whichever of the given keys actually
  // have an entry -- a key absent from the map has none, same as an old
  // inline field being undefined.
  function fetchNamedShards(dirName, keys) {
    const shardsNeeded = new Set(keys.map(k => window.shardIndex(k)));
    return Promise.all([...shardsNeeded].map(i => {
      const shard = String(i).padStart(2, '0');
      return fetch(`${dirName}/shard-${shard}.json`).then(r => r.json()).catch(() => ({}));
    })).then(shards => {
      const merged = new Map();
      shards.forEach(shard => { for (const k in shard) merged.set(k, shard[k]); });
      return merged;
    });
  }

  // Same shard set as fetchNamedShards, but every shard is fetched and
  // merged into one plain object -- for the rare page that genuinely needs
  // the WHOLE set (countries.html scans every author on every filtered
  // paper, so no fixed list of names would cover it). Same "fetch
  // everything, still split into parallel-fetchable pieces, same total
  // bytes as one big file" fallback fetchAllNonAvPapers below already uses.
  function fetchAllShards(dirName) {
    const shardUrls = Array.from({length: SHARD_COUNT},
      (_, i) => `${dirName}/shard-${String(i).padStart(2, '0')}.json`);
    return Promise.all(shardUrls.map(u => fetch(u).then(r => r.json())))
      .then(shards => Object.assign({}, ...shards));
  }

  // citing_papers is stripped from most papers' stats.json entries and
  // sharded into citations/shard-NN.json instead -- see aggregate.py's
  // CITATIONS_DIR comment.
  window.fetchCitingPapers = titles => fetchNamedShards('citations', titles);
  // author_detail/institution_authors/non_av_paper_counts+citations used to
  // live together in one stats_detail.json fetched in full by five pages --
  // each is now its own directory sharded by name (see aggregate.py's
  // AUTHOR_DETAIL_DIR comment), so a page fetches only the specific
  // authors/institutions it's actually about to render.
  window.fetchAuthorDetail = names => fetchNamedShards('author_detail', names);
  window.fetchAllAuthorDetail = () => fetchAllShards('author_detail');
  window.fetchInstitutionAuthors = names => fetchNamedShards('institution_authors', names);
  window.fetchNonAvAuthorStats = names => fetchNamedShards('non_av_author_stats', names);

  // Non-AV papers are sharded into non_av_papers/shard-00.json..shard-63.json
  // (see aggregate.py's NON_AV_DIR comment) rather than one 80MB+ file --
  // fixes a real GitHub 50MB-single-file warning and lets paper.html fetch
  // just one shard for a single-title lookup. A page that needs the WHOLE
  // non-AV set (this file's fetchStatsWithRelevance, author.html's per-
  // author lookup) has no single title to hash against, so it fetches
  // every shard in parallel and flattens them -- same total bytes as the
  // old single file, just split into size-capped, parallel-fetchable
  // pieces. Shared here so both call sites -- and any future one -- stay
  // in sync on the shard count instead of each hardcoding it.
  const NON_AV_SHARD_COUNT = 64;
  window.fetchAllNonAvPapers = function () {
    const shardUrls = Array.from({length: NON_AV_SHARD_COUNT},
      (_, i) => `non_av_papers/shard-${String(i).padStart(2, '0')}.json`);
    return Promise.all(shardUrls.map(u => fetch(u).then(r => r.json())))
      .then(shards => shards.flat());
  };

  // Fetches stats.json (always) and every non_av_papers/ shard (only when a
  // page has actually switched away from the default "AV relevant" view,
  // since the non-AV set is large -- see fetchAllNonAvPapers above), then
  // swaps stats.all_papers to whichever set the relevance param asks for.
  // Centralized here so every listing page's Show dropdown behaves
  // identically instead of each page re-implementing its own fetch-and-swap
  // (which is how the Papers page's version of this first shipped, before
  // the dropdown moved into the shared filter bar).
  window.fetchStatsWithRelevance = function (relevance) {
    const statsFetch = fetch('stats.json').then(r => r.json()).then(applyCitationSource);
    const nonAvFetch = relevance ? window.fetchAllNonAvPapers() : Promise.resolve(null);
    return Promise.all([statsFetch, nonAvFetch]).then(([stats, nonAv]) => {
      // The true AV-relevant-only paper list, kept around under its own key
      // regardless of what the "Show" toggle does to stats.all_papers below.
      // A per-venue/category/etc. "AV paper ratio" only means anything
      // against this count specifically -- computing it from all_papers
      // instead made every ratio read ~100% under "Both" (numerator and
      // denominator became the same total-papers count) and an inverted
      // number under "Non-AV papers" (see venues.html for the actual use).
      stats.av_papers = stats.all_papers;
      if (relevance === 'non-AV') {
        stats.all_papers = nonAv || [];
      } else if (relevance === 'both') {
        stats.all_papers = [...(stats.all_papers || []), ...(nonAv || [])];
      } else {
        return stats;
      }
      // renderResults()-style code on some pages reads stats.top_papers (a
      // server-precomputed, AV-only top-50) instead of stats.all_papers
      // whenever no filter is active, as a size optimization -- recomputed
      // the same way aggregate.py builds it (already-citation-sorted top
      // 50) from whatever all_papers now actually is, so that shortcut
      // doesn't silently keep showing (only) AV papers after the swap.
      stats.top_papers = [...stats.all_papers]
        .sort((a, b) => (b.citations != null) - (a.citations != null) || (b.citations || 0) - (a.citations || 0))
        .slice(0, 50);
      return stats;
    });
  };

  window.filterPapers = function (papers, filters) {
    let out = papers;
    if (filters.category) out = out.filter(p => p.category === filters.category);
    if (filters.venue) {
      // 'Other' is the synthetic bucket for every venue below the
      // big_venues threshold (see renderFilterBar's showVenue block) -- no
      // real paper's own venue field is ever literally "Other", so this
      // needs the big-venues set, not a plain equality check.
      if (filters.venue === 'Other' && filters.bigVenues) {
        out = out.filter(p => p.venue && !filters.bigVenues.has(p.venue));
      } else {
        out = out.filter(p => p.venue === filters.venue);
      }
    }
    if (filters.year) out = out.filter(p => String(p.year) === filters.year);
    if (filters.minCitations) out = out.filter(p => (p.citations || 0) >= filters.minCitations);
    if (filters.country) out = out.filter(p => (p.countries || []).includes(filters.country));
    if (filters.institution) out = out.filter(p => (p.institutions || []).includes(filters.institution));
    if (filters.author) out = out.filter(p => (p.authors || []).includes(filters.author));
    return out;
  };

  // Renders one consistent control panel per page: a single flowing bar with
  // every filter (SEARCH, Show (AV relevance), Category, Venue, Year, which
  // narrow WHICH papers are in play, and Min. papers, Career span, Region,
  // which narrow which authors, institutions... are listed), then Sort by and
  // Show top at the right-hand end (.order-start). Under it, a row of
  // removable chips for whichever of the 5 filter dimensions is active --
  // country/institution/author arrive via links from other pages, not a
  // dropdown here, but are still shown and clearable like the rest -- plus
  // the result count. Every page builds this same panel from the same
  // function so the controls always look and behave the same way.
  window.renderFilterBar = function (container, stats, page, opts) {
    opts = opts || {};
    const filters = getFilters();
    container.innerHTML = '';
    const panel = document.createElement('div');
    panel.className = 'controls-panel';
    const bar = document.createElement('div');
    bar.className = 'filter-bar';
    // Sort by and Show top join the filters in the same bar, at its end;
    // the first one is pushed to the right edge.
    // Chips for every control that is set away from its default, beyond the
    // URL-driven FILTER_KEYS (those are chipped further down): each is
    // {label, text, clear}, where clear(chipEl) puts the control back.
    const extraChips = [];
    const orderFields = [];
    const orderField = el => {
      el.className += orderFields.length ? ' order-field' : ' order-field order-start';
      orderFields.push(el);
    };

    function field(labelText, el) {
      const wrap = document.createElement('div');
      wrap.className = 'field';
      const label = document.createElement('span');
      label.className = 'field-label';
      label.textContent = labelText;
      wrap.appendChild(label);
      wrap.appendChild(el);
      return wrap;
    }

    // opts.search is either one search-field config or an array of them (a
    // page like Papers wants two independent free-text boxes -- title and
    // institution -- side by side). Each needs its own `param` (and, when
    // there's more than one, its own `id`, since 'search-input' is the
    // shared default).
    const searchFields = Array.isArray(opts.search) ? opts.search : (opts.search ? [opts.search] : []);
    searchFields.forEach(searchOpts => {
      const wrap = document.createElement('div');
      wrap.className = 'field search-field';
      if (searchOpts.span) wrap.style.gridColumn = 'span ' + searchOpts.span;
      const label = document.createElement('span');
      label.className = 'field-label';
      label.textContent = searchOpts.label || 'Search';
      const input = document.createElement('input');
      input.type = 'search';
      input.autocomplete = 'off';
      input.placeholder = searchOpts.placeholder || 'Search…';
      input.id = searchOpts.id || 'search-input';
      const param = searchOpts.param || 'q';
      const q = new URLSearchParams(location.search).get(param);
      if (q) input.value = q;
      // The URL updates on every keystroke (cheap, and keeps "copy link"
      // accurate mid-typing), but the actual re-render (re-scanning the
      // full paper/author/institution list) is debounced -- on the largest
      // lists (40k+ authors) re-filtering on literally every keystroke was
      // visibly janky while typing a longer name.
      let debounceTimer = null;
      input.addEventListener('input', () => {
        const u = new URL(location.href);
        if (input.value) u.searchParams.set(param, input.value);
        else u.searchParams.delete(param);
        // A new query means a different (usually shorter) result set, so
        // reset every table's pagination to page 1 -- same rule withParam
        // applies to the dropdowns. Without this a reader on page 2 sees
        // "11 to 20 of N" of a fresh search instead of the first results.
        [...u.searchParams.keys()].forEach(k => { if (PAGE_PARAM_RE.test(k)) u.searchParams.delete(k); });
        history.replaceState(null, '', u.toString());
        clearTimeout(debounceTimer);
        debounceTimer = setTimeout(() => searchOpts.onInput(input.value), 200);
      });
      wrap.appendChild(label);
      wrap.appendChild(input);
      bar.appendChild(wrap);
    });

    // AV-relevance dropdown ("AV relevant" / "Not AV relevant" / "Both"),
    // the same control and behavior on every page that opts in -- previously
    // only existed as a one-off hand-rolled dropdown at the very top of the
    // Papers page, above the whole filter bar including SEARCH (user-
    // requested: move it down into the filter bar, below SEARCH, and reuse
    // it on every listing page for a consistent place/behavior). Adjacent
    // (not AV) papers are shipped as a separate sharded non_av_papers/ set
    // (see aggregate.py's NON_AV_DIR comment for the size reasoning);
    // fetchStatsWithRelevance below does the actual fetch-and-swap.
    // "Both" (re-added, requested) unions the two sets -- category/venue/
    // year counts and chart series computed client-side from the resulting
    // all_papers describe that union same as any other selection; the one
    // place that stays AV-only regardless is the Category dropdown's own
    // per-option counts below (stats.category_breakdown is a server-side
    // precomputation over AV papers only -- recomputing it for every
    // possible relevance selection wasn't worth it for a count next to an
    // option label, not a hard filter).
    if (opts.relevance) {
      const relValue = new URLSearchParams(location.search).get('relevance') || '';
      const sel = document.createElement('select');
      [['', 'AV papers'], ['non-AV', 'Non-AV papers'], ['both', 'Both']].forEach(([value, text]) => {
        const opt = document.createElement('option');
        opt.value = value;
        opt.textContent = text;
        if (value === relValue) opt.selected = true;
        sel.appendChild(opt);
      });
      sel.addEventListener('change', () => { location.href = withParam(page, 'relevance', sel.value); });
      bar.appendChild(field('Show', sel));
      filters.relevance = relValue;
      if (relValue) {
        extraChips.push({ label: 'Show', text: { 'non-AV': 'Non-AV papers', both: 'Both' }[relValue] || relValue,
          clear: () => { location.href = withParam(page, 'relevance', null); } });
      }
    }

    if (opts.showCategory !== false) {
      const sel = document.createElement('select');
      sel.innerHTML = '<option value="">All categories</option>';
      (stats.category_breakdown || []).forEach(c => {
        const opt = document.createElement('option');
        opt.value = c.category;
        opt.textContent = `${categoryLabel(c.category)} (${c.papers})`;
        if (c.category === filters.category) opt.selected = true;
        sel.appendChild(opt);
      });
      sel.addEventListener('change', () => { location.href = withParam(page, 'category', sel.value); });
      bar.appendChild(field('Category', sel));
    }

    if (opts.showVenue !== false) {
      const sel = document.createElement('select');
      sel.innerHTML = '<option value="">All venues</option>';
      // Only venues aggregate.py already flagged as common enough to list
      // individually (corpus_stats.big_venues, >25 AV papers)
      // get their own option -- everything else collapses into one "Other"
      // entry. Replaces reading every distinct venue straight off
      // corpus_stats.by_venue, which blew this dropdown from ~60 entries to
      // 3,000+ once backfill_citing_venues.py started filling in real
      // per-paper venues for ~68k citation-discovered papers (reported:
      // "the All Venues menu is messed up (too long)"). Counts shown are
      // still from the CURRENTLY ACTIVE paper set (stats.all_papers, which
      // already respects the AV / non-AV "Show" toggle above) -- only
      // which venues QUALIFY for their own row is fixed by the AV count.
      const bigVenues = new Set((stats.corpus_stats || {}).big_venues || []);
      const venueCounts = {};
      let otherCount = 0;
      (stats.all_papers || []).forEach(p => {
        if (!p.venue) return;
        if (bigVenues.has(p.venue)) venueCounts[p.venue] = (venueCounts[p.venue] || 0) + 1;
        else otherCount++;
      });
      const venueEntries = Object.entries(venueCounts);
      if (filters.venue && filters.venue !== 'Other' && !bigVenues.has(filters.venue)) {
        // Reached via a direct link to a below-threshold venue -- keep it
        // selected rather than silently reverting to "All venues".
        venueEntries.push([filters.venue, null]);
      }
      venueEntries.sort((a, b) => a[0].localeCompare(b[0]));
      venueEntries.forEach(([v, c]) => {
        const opt = document.createElement('option');
        opt.value = v;
        opt.textContent = c == null ? v : `${v} (${c})`;
        if (v === filters.venue) opt.selected = true;
        sel.appendChild(opt);
      });
      if (otherCount) {
        const opt = document.createElement('option');
        opt.value = 'Other';
        opt.textContent = `Other (${otherCount})`;
        if (filters.venue === 'Other') opt.selected = true;
        sel.appendChild(opt);
      }
      sel.addEventListener('change', () => { location.href = withParam(page, 'venue', sel.value); });
      bar.appendChild(field('Venue', sel));
      // filterPapers() needs this to know what "Other" means -- see there.
      filters.bigVenues = bigVenues;
    }

    // Year is a WHICH-papers filter like Category and Venue, so it belongs
    // on every page that has those -- it used to be opt-in (opts.showYear:
    // true) and, in practice, opted into by exactly one page, so "restrict
    // to 2024" was possible on Venues and nowhere else for no reason a
    // reader could see. Now it's on by default and pages opt OUT the same
    // way they do for Category/Venue, which is the convention the other two
    // already follow.
    if (opts.showYear !== false) {
      const sel = document.createElement('select');
      sel.innerHTML = '<option value="">All years</option>';
      const years = Object.keys((stats.corpus_stats || {}).by_year || {}).sort().reverse();
      const currentYear = new URLSearchParams(location.search).get('year') || '';
      years.forEach(y => {
        const opt = document.createElement('option');
        opt.value = y;
        opt.textContent = y;
        if (y === currentYear) opt.selected = true;
        sel.appendChild(opt);
      });
      sel.addEventListener('change', () => { location.href = withParam(page, 'year', sel.value); });
      bar.appendChild(field('Year', sel));
    }

    // A WHICH-papers filter: keep only papers with at least this many
    // in-corpus citations. Navigates via ?mincites= like the other row-1
    // filters; filters.minCitations is the parsed integer (0 == off).
    if (opts.minCitations) {
      const cur = parseInt(new URLSearchParams(location.search).get('mincites'), 10) || 0;
      const sel = document.createElement('select');
      [[0, 'Any'], [1, '1+'], [5, '5+'], [10, '10+'], [25, '25+'], [50, '50+'], [100, '100+']].forEach(([v, t]) => {
        const o = document.createElement('option');
        o.value = String(v); o.textContent = t;
        if (v === cur) o.selected = true;
        sel.appendChild(o);
      });
      sel.addEventListener('change', () => { location.href = withParam(page, 'mincites', sel.value === '0' ? null : sel.value); });
      bar.appendChild(field('Min citations', sel));
      filters.minCitations = cur;
      if (cur) extraChips.push({ label: 'Min citations', text: cur + '+', clear: () => { location.href = withParam(page, 'mincites', null); } });
    }

    // One optional boolean toggle in the bar (currently only Categories'
    // "Exclude dataset papers") -- used to be its own standalone checkbox
    // sitting above that page's chart, disconnected from every other
    // control (flagged in review, same complaint and same fix as topN's comment
    // above: "the [control] must be in the SEARCH menu"). Like topN, a
    // change here does not navigate -- it persists to sessionStorage and
    // calls onChange directly, since the caller already has what it needs
    // to redraw in memory.
    // One or more optional include/exclude controls, each rendered as a
    // labelled Yes/No dropdown so it matches every other field in the bar
    // (was a lone checkbox). opts.checkbox is either one config object or
    // an array of them (same either-one-or-many normalization as
    // opts.search above -- Venues needs a second one, for "seed venues
    // only", alongside its existing "PREPRINTS" toggle). cbOpts.dropdownLabel
    // is the short field label (e.g. "DATASETS", "PREPRINTS"); "Yes" means
    // include those papers, "No" means exclude them. Each writes to
    // filters[cbOpts.key || 'checkbox'] (true == "exclude"), defaulting to
    // the original single-checkbox key so existing callers don't change.
    // cbOpts.defaultExcluded (default false, i.e. "Yes"/include) picks the
    // pre-storage default -- Venues' seed-venues toggle wants to default to
    // "No" (seed-only), matching what the page always did before this was
    // made adjustable.
    const checkboxFields = Array.isArray(opts.checkbox) ? opts.checkbox : (opts.checkbox ? [opts.checkbox] : []);
    checkboxFields.forEach(cbOpts => {
      const key = cbOpts.key || 'checkbox';
      let excluded = !!cbOpts.defaultExcluded;
      if (cbOpts.storageKey) {
        try {
          const stored = sessionStorage.getItem(cbOpts.storageKey);
          if (stored === '1') excluded = true;
          else if (stored === '0') excluded = false;
        } catch (e) { /* ignore */ }
      }
      const sel = document.createElement('select');
      sel.id = cbOpts.id;
      // Default option text is Yes (include) / No (exclude); cbOpts.labels
      // lets a caller name the two states in the reader's own terms instead
      // (Venues: "All" vs "Seed"). The stored/returned meaning is unchanged
      // -- "no" still means exclude, whatever it's labelled.
      const includeLabel = (cbOpts.labels && cbOpts.labels.include) || 'Yes';
      const excludeLabel = (cbOpts.labels && cbOpts.labels.exclude) || 'No';
      [['yes', includeLabel], ['no', excludeLabel]].forEach(([v, t]) => {
        const o = document.createElement('option');
        o.value = v; o.textContent = t;
        if ((v === 'no') === excluded) o.selected = true;
        sel.appendChild(o);
      });
      sel.addEventListener('change', () => {
        const nowExcluded = sel.value === 'no';
        if (cbOpts.storageKey) { try { sessionStorage.setItem(cbOpts.storageKey, nowExcluded ? '1' : '0'); } catch (e) { /* ignore */ } }
        filters[key] = nowExcluded;
        if (cbOpts.onChange) cbOpts.onChange(nowExcluded);
      });
      bar.appendChild(field(cbOpts.dropdownLabel || 'Include', sel));
      filters[key] = excluded;
      if (excluded !== !!cbOpts.defaultExcluded) {
        extraChips.push({
          label: cbOpts.dropdownLabel || 'Include', text: excluded ? excludeLabel : includeLabel,
          clear: chipEl => {
            sel.value = cbOpts.defaultExcluded ? 'no' : 'yes';
            sel.dispatchEvent(new Event('change'));
            if (chipEl.remove) chipEl.remove();
          },
        });
      }
    });

    if (opts.metrics && opts.metrics.length) {
      const sel = document.createElement('select');
      const currentMetric = new URLSearchParams(location.search).get('metric') || opts.metrics[0].key;
      opts.metrics.forEach(m => {
        const o = document.createElement('option');
        o.value = m.key;
        o.textContent = m.label;
        if (m.key === currentMetric) o.selected = true;
        sel.appendChild(o);
      });
      sel.addEventListener('change', () => { location.href = withParam(page, 'metric', sel.value); });
      orderField(field('Sort by', sel));
    }

    // Min-papers threshold, in the second row (a ranking/thresholding
    // control, not a WHICH-papers filter) -- still navigates via a URL
    // param on change, same as every row-1 control, and its current value
    // is returned on `filters` the same way. Row-count is no longer a
    // dropdown here at all -- see renderPagination below, which replaced
    // it (a 50/100/250/All picker whose "All" could mean rendering
    // thousands of rows at once, vs. fixed 50-per-page with Prev/Next).
    if (opts.minPapers) {
      // One ladder for every page. Pages differ only in which rung they
      // DEFAULT to (Institutions 10+, Authors 50+, Venues 1+), never in
      // which rungs exist -- three pages offering three different sets of
      // thresholds for an identically-labeled control gave a reader no way
      // to carry an intuition from one page to the next.
      const choices = opts.minPapers.options || [
        { value: 1, label: '1+ papers' },
        { value: 2, label: '2+ papers' },
        { value: 10, label: '10+ papers' },
        { value: 25, label: '25+ papers' },
        { value: 50, label: '50+ papers' },
        { value: 100, label: '100+ papers' },
        { value: 250, label: '250+ papers' },
      ];
      const defaultVal = String(opts.minPapers.default != null ? opts.minPapers.default : 2);
      const current = new URLSearchParams(location.search).get('minPapers') || defaultVal;
      const sel = document.createElement('select');
      choices.forEach(o => {
        const opt = document.createElement('option');
        opt.value = String(o.value);
        opt.textContent = o.label;
        if (String(o.value) === current) opt.selected = true;
        sel.appendChild(opt);
      });
      sel.addEventListener('change', () => {
        location.href = withParam(page, 'minPapers', sel.value === defaultVal ? null : sel.value);
      });
      sel.title = 'Only show rows with at least this many papers in the current filtered set';
      const minField = field('Min.', sel);
      minField.title = sel.title;
      bar.appendChild(minField);
      filters.minPapers = parseInt(current, 10);
      if (current !== defaultVal) extraChips.push({ label: 'Min. papers', text: current + '+', clear: () => { location.href = withParam(page, 'minPapers', null); } });
    }

    // Min. career span (years) -- a ranking/thresholding control like Min.
    // papers just above, not a WHICH-papers filter: career span is a
    // property of the aggregated author (first-to-last AV paper year),
    // not of any one paper, so it can't be applied inside filterPapers.
    // The calling page (currently only authors.html) applies
    // filters.minCareerSpan itself once it has computed each row's own
    // lifetime -- same division of labour as Min. papers above.
    if (opts.minCareerSpan) {
      const choices = opts.minCareerSpan.options || [
        { value: 0, label: 'Any' },
        { value: 1, label: '1+ years' },
        { value: 3, label: '3+ years' },
        { value: 5, label: '5+ years' },
        { value: 10, label: '10+ years' },
        { value: 15, label: '15+ years' },
      ];
      const defaultVal = String(opts.minCareerSpan.default != null ? opts.minCareerSpan.default : 0);
      const current = new URLSearchParams(location.search).get('minSpan') || defaultVal;
      const sel = document.createElement('select');
      choices.forEach(o => {
        const opt = document.createElement('option');
        opt.value = String(o.value);
        opt.textContent = o.label;
        if (String(o.value) === current) opt.selected = true;
        sel.appendChild(opt);
      });
      sel.addEventListener('change', () => {
        location.href = withParam(page, 'minSpan', sel.value === defaultVal ? null : sel.value);
      });
      sel.title = 'Only show authors whose first-to-last AV paper span is at least this many years';
      const spanField = field('Career span', sel);
      spanField.title = sel.title;
      bar.appendChild(spanField);
      filters.minCareerSpan = parseInt(current, 10);
      if (current !== defaultVal) extraChips.push({ label: 'Career span', text: current + '+ years', clear: () => { location.href = withParam(page, 'minSpan', null); } });
    }

    // Region -- one control shared by Authors, Institutions and Countries
    // (world regions per the UN geoscheme, see scripts/regions.py). Like Min.
    // career span it is not a property of any one paper, so the calling page
    // applies filters.region itself: authors via stats.author_regions,
    // institutions and countries via stats.country_regions.
    // opts.region is true or { param, dependentParam }: param is the URL
    // parameter (default "region") and dependentParam names a country
    // parameter on the same page that is dropped when it falls outside the
    // newly chosen region.
    if (opts.region) {
      const ro = typeof opts.region === 'object' ? opts.region : {};
      const param = ro.param || 'region';
      const names = window.regionNames(stats);
      if (names.length) {
        const current = new URLSearchParams(location.search).get(param) || '';
        const sel = document.createElement('select');
        sel.id = 'region-filter';
        [['', 'All regions']].concat(names.map(n => [n, n])).forEach(([value, label]) => {
          const opt = document.createElement('option');
          opt.value = value;
          opt.textContent = label;
          if (value === current) opt.selected = true;
          sel.appendChild(opt);
        });
        sel.addEventListener('change', () => {
          location.href = window.regionHref(stats, page, param, sel.value, ro.dependentParam);
        });
        sel.title = ro.title || 'Only show entries in this world region (UN geoscheme). '
          + 'Entries with no known country are left out while a region is chosen.';
        const regionField = field('Region', sel);
        regionField.title = sel.title;
        bar.appendChild(regionField);
        filters.region = names.includes(current) ? current : null;
        if (filters.region) extraChips.push({ label: 'Region', text: filters.region, clear: () => {
          location.href = window.regionHref(stats, page, param, '', ro.dependentParam);
        } });
      }
    }

    // "Show top N" for a page's adoption-over-time chart (or, on Network,
    // how many authors the graph itself draws) -- used to be its own
    // standalone control sitting above that chart/graph, disconnected from
    // every other control on the page (flagged in review: "the show menu must be
    // in the SEARCH menu", after multiple rounds of consolidating every
    // other control here already). Unlike every other field in this bar, a
    // change here does NOT navigate -- it calls opts.topN.onChange(n)
    // directly, same as the search field above, since the caller already
    // has everything it needs (the current filtered papers) in memory and
    // redrawing a chart doesn't need a fresh fetch or a URL change.
    if (opts.topN) {
      const tOpts = opts.topN;
      // A dropdown of fixed choices (requested, replacing the earlier
      // free-typed number field) -- also now the same value that caps the
      // page's table/list, not just its chart (see each page's render()),
      // so the choices are round numbers a reader would actually recognize
      // as "how many rows am I looking at", not an arbitrary spinner value.
      const choices = tOpts.options || [10, 25, 50, 100, 250];
      const defaultN = tOpts.default || 10;
      let stored = null;
      if (tOpts.storageKey) { try { stored = sessionStorage.getItem(tOpts.storageKey); } catch (e) { /* ignore */ } }
      let current = parseInt(stored, 10);
      if (!current || !choices.includes(current)) current = defaultN;
      const sel = document.createElement('select');
      choices.forEach(n => {
        const opt = document.createElement('option');
        opt.value = String(n);
        opt.textContent = String(n);
        if (n === current) opt.selected = true;
        sel.appendChild(opt);
      });
      sel.addEventListener('change', () => {
        const n = parseInt(sel.value, 10);
        if (tOpts.storageKey) { try { sessionStorage.setItem(tOpts.storageKey, String(n)); } catch (e) { /* ignore */ } }
        // filters.topN is on the same object the page is holding as
        // currentFilters (renderFilterBar's return value) -- mutate it in
        // place so a page's render()/renderResults(), called from
        // tOpts.onChange right below, reads the NEW value instead of
        // whatever topN was at the moment the filter bar was first built
        // (confirmed as a real bug: the dropdown and sessionStorage both
        // updated, but the table stayed capped at the original default
        // since renderResults() read filters.topN off the stale object).
        filters.topN = n;
        if (tOpts.onChange) tOpts.onChange(n);
      });
      orderField(field(tOpts.label || 'Show top', sel));
      filters.topN = current;
    }

    // Everything the toggle below collapses lives in this wrapper, which is
    // built here rather than by reparenting the panel's children afterwards
    // -- reparenting relies on appendChild detaching a node from its old
    // parent, which the test harness's DOM stub does not implement.
    const rows = document.createElement('div');
    rows.className = 'filter-bar-rows';
    rows.id = 'filter-bar-rows';
    panel.appendChild(rows);

    orderFields.forEach(el => bar.appendChild(el));
    rows.appendChild(bar);

    const metaRow = document.createElement('div');
    metaRow.className = 'controls-meta-row';
    metaRow.id = 'controls-meta-row';

    const chipRow = document.createElement('div');
    chipRow.className = 'chip-row';
    const active = FILTER_KEYS.filter(k => filters[k]).map(k => [k, filters[k]]);
    const addChip = (label, text, onClear) => {
      const chip = document.createElement('span');
      chip.className = 'chip';
      chip.append(`${label}: ${text} `);
      const clear = document.createElement('button');
      clear.textContent = '×';
      clear.title = `Remove ${label} filter`;
      clear.onclick = () => onClear(chip);
      chip.appendChild(clear);
      chipRow.appendChild(chip);
    };
    chipRow.id = 'chip-row';
    window.addActiveChip = addChip;  // for filters a page adds to the bar itself
    active.forEach(([key, value]) => {
      addChip(key, key === 'category' ? categoryLabel(value) : value, () => { location.href = withParam(page, key, null); });
    });
    extraChips.forEach(c => addChip(c.label, c.text, c.clear));
    metaRow.appendChild(chipRow);

    // "Clear all" -- previously a reader had to click each filter chip's own
    // × one at a time to get back to the page's default view. Only shown
    // when something is actually active (any URL param at all -- covers
    // filters, search, sort, minPapers, and page, not just the chip-tracked
    // FILTER_KEYS), and drops every one of them at once by navigating to the
    // bare page URL.
    if (new URLSearchParams(location.search).toString()) {
      const clearAll = document.createElement('button');
      clearAll.type = 'button';
      clearAll.className = 'clear-all-btn';
      clearAll.textContent = 'Clear all';
      clearAll.addEventListener('click', () => { location.href = page; });
      metaRow.appendChild(clearAll);
    }

    const count = document.createElement('span');
    count.className = 'result-count';
    count.id = 'result-count';
    metaRow.appendChild(count);

    rows.appendChild(metaRow);

    // On a narrow screen the controls stack one per row, which put six or
    // seven full-width dropdowns between the top of the page and any actual
    // content -- a whole phone screen of filters before the first number.
    // Collapsed behind a toggle below 700px, expanded by default above it.
    // The toggle summarises what's currently active so a reader can see at a
    // glance whether anything is filtered without opening it.
    const toggle = document.createElement('button');
    toggle.type = 'button';
    toggle.className = 'filter-toggle';
    toggle.setAttribute('aria-controls', 'filter-bar-rows');
    panel.insertBefore(toggle, rows);

    const activeCount = ['category', 'venue', 'year', 'country', 'institution', 'author', 'minCitations']
      .filter(k => filters[k]).length;
    // Guarded: the test harness's DOM stub has no matchMedia, and an
    // exception here would abort renderFilterBar before the panel is ever
    // attached, silently leaving every page showing only its spinner.
    // Defaults to expanded, which is also the right answer for any
    // environment that can't report a viewport width.
    let open = !(window.matchMedia && window.matchMedia('(max-width: 700px)').matches);
    const syncToggle = () => {
      rows.classList.toggle('collapsed', !open);
      toggle.setAttribute('aria-expanded', String(open));
      toggle.textContent = open
        ? 'Hide filters'
        : `Filters${activeCount ? ` (${activeCount} active)` : ''}`;
    };
    toggle.addEventListener('click', () => { open = !open; syncToggle(); });
    syncToggle();

    container.appendChild(panel);
    return filters;
  };

  window.getMetric = function (defaultKey) {
    return new URLSearchParams(location.search).get('metric') || defaultKey;
  };

  // Small "i" info icon with a hover/tap tooltip, dropped into a panel or
  // section header so every table can say what it shows. Pure CSS tooltip
  // (see .info-tip in the style block above); tabindex so it's keyboard- and
  // touch-reachable. `text` is set as an attribute, never as markup.
  window.infoTip = function (text) {
    const el = document.createElement('span');
    el.className = 'info-tip';
    el.textContent = 'i';
    el.setAttribute('role', 'img');
    el.setAttribute('tabindex', '0');
    el.setAttribute('aria-label', text);
    el.setAttribute('data-tip', text);
    return el;
  };

  // Appends an info icon to an element (typically a panel's title row). If
  // the target isn't a flex row already, it still lands top-right via the
  // .info-tip { margin-left: auto } rule when the row is display:flex.
  window.addInfoTip = function (headerEl, text) {
    if (headerEl && !headerEl.querySelector('.info-tip')) headerEl.appendChild(infoTip(text));
  };

  // Pagination: a "Show N" page-size dropdown (10 / 25 / 50 / 100, default
  // 10) plus Prev/Next. Replaced an older fixed-50 design (itself a
  // replacement for a "Rows: 50/100/250/All" picker whose "All" could dump
  // thousands of rows and, on pages like Institutions, only ever meant "all
  // of the already-narrowed set"). The dropdown gives control back without
  // reintroducing an unbounded "All": the ceiling is 100 and Prev/Next
  // reach the rest.
  //
  // `total` is the length of the list the caller is about to render (after
  // every other filter/search). Returns {offset, pageSize, page,
  // totalPages} so the caller slices list.slice(offset, offset + pageSize).
  //
  // Prev/Next and the size dropdown update the URL via history.replaceState
  // and call opts.onChange() -- they do NOT navigate (clicking them used to
  // reload the whole page just to swap rows already in memory). replaceState
  // (not pushState) so Back leaves the list page rather than stepping one
  // page at a time.
  //
  // opts.paramKey ("page" by default) namespaces the page param so several
  // independently paged tables can coexist on one page (author.html); the
  // matching size param is "<base>_show" (or plain "show"). opts.pageSizes
  // and opts.defaultPageSize override the 10/25/50/100 default-10 choices.
  window.renderPagination = function (container, page, total, opts) {
    opts = opts || {};
    const paramKey = opts.paramKey || 'page';
    const sizeKey = paramKey === 'page' ? 'show' : paramKey.replace(/page$/, 'show');
    const sizes = opts.pageSizes || [10, 25, 50, 100];
    const defaultSize = opts.defaultPageSize || 10;
    const params = new URLSearchParams(location.search);

    // A caller can suppress the "Show N" dropdown (opts.showSizeControl:
    // false) and/or dictate the page size from an outside control
    // (opts.pageSize) -- e.g. the Papers page, where the filter bar's
    // "Show top" is the single control for both the table and the chart.
    const showSizeControl = opts.showSizeControl !== false && opts.pageSize == null;
    let pageSize;
    if (opts.pageSize != null) {
      pageSize = opts.pageSize;
    } else {
      pageSize = parseInt(params.get(sizeKey), 10);
      if (!sizes.includes(pageSize)) pageSize = defaultSize;
    }

    const totalPages = Math.max(1, Math.ceil(total / pageSize));
    let current = parseInt(params.get(paramKey), 10) || 1;
    if (current < 1) current = 1;
    if (current > totalPages) current = totalPages;
    const offset = (current - 1) * pageSize;

    // Touches only this table's own two params -- leaves other tables'
    // page/size state on the same URL alone.
    function apply(updates) {
      const u = new URL(location.href);
      Object.entries(updates).forEach(([k, v]) => {
        if (v == null) u.searchParams.delete(k); else u.searchParams.set(k, v);
      });
      if (opts.onChange) { history.replaceState(null, '', u); opts.onChange(); }
      else location.href = u.pathname + u.search;
    }
    const goTo = newPage => apply({ [paramKey]: newPage == null ? null : String(newPage) });

    container.innerHTML = '';
    const row = document.createElement('div');
    row.className = 'pagination-row';

    // A caller-supplied control (e.g. author.html's AV/Non-AV papers
    // dropdown) rendered on the same line, before the page-size box.
    if (opts.leadingControl) row.appendChild(opts.leadingControl);

    if (showSizeControl) {
      const showWrap = document.createElement('span');
      showWrap.className = 'page-size';
      showWrap.append('Show ');
      const sizeSel = document.createElement('select');
      sizes.forEach(n => {
        const o = document.createElement('option');
        o.value = String(n); o.textContent = String(n);
        if (n === pageSize) o.selected = true;
        sizeSel.appendChild(o);
      });
      sizeSel.addEventListener('change', () => {
        // New size -> back to page 1 for this table (drop its page param).
        apply({ [sizeKey]: sizeSel.value === String(defaultSize) ? null : sizeSel.value, [paramKey]: null });
      });
      showWrap.appendChild(sizeSel);
      row.appendChild(showWrap);
    }

    const prev = document.createElement('button');
    prev.type = 'button';
    prev.textContent = '‹ Prev';
    prev.disabled = current <= 1;
    prev.addEventListener('click', () => goTo(current > 2 ? current - 1 : null));
    row.appendChild(prev);

    const label = document.createElement('span');
    label.textContent = total
      ? `${(offset + 1).toLocaleString()} to ${Math.min(offset + pageSize, total).toLocaleString()} of ${total.toLocaleString()}`
      : '0 of 0';
    row.appendChild(label);

    const next = document.createElement('button');
    next.type = 'button';
    next.textContent = 'Next ›';
    next.disabled = current >= totalPages;
    next.addEventListener('click', () => goTo(current + 1));
    row.appendChild(next);

    container.appendChild(row);
    return { offset, pageSize, page: current, totalPages };
  };

  // "Citations / paper", the one definition every page uses: total in-corpus
  // citations divided by every paper in the group, uncited ones included,
  // rounded to a whole number. The listing pages used to divide by cited
  // papers only while the detail pages divided by all of them, so the same
  // author or country showed two different averages one click apart. A
  // paper with no citation number at all (null, not 0) is left out of both
  // sides; applyCitationSource gives every paper a number, so in practice
  // that never happens on the site. null when there is nothing to average.
  function citationsPerPaper(total, paperCount) {
    return paperCount ? Math.round(total / paperCount) : null;
  }
  window.citationsPerPaper = citationsPerPaper;
  // The h-index on the same in-corpus citation counts as everything else:
  // the largest h such that h papers have at least h citations each. A paper
  // with no citation number (null) counts as 0, which cannot raise h.
  function hIndex(counts) {
    const sorted = (counts || []).map(c => c || 0).sort((a, b) => b - a);
    let h = 0;
    while (h < sorted.length && sorted[h] >= h + 1) h += 1;
    return h;
  }
  window.hIndex = hIndex;
  window.hIndexOf = function (papers) {
    return hIndex((papers || []).map(p => p.citations));
  };
  window.avgCitations = function (papers) {
    let total = 0, n = 0;
    (papers || []).forEach(p => {
      if (p.citations == null) return;
      total += p.citations;
      n += 1;
    });
    return citationsPerPaper(total, n);
  };

  // Aggregates a set of papers by an arbitrary dimension (authors,
  // institutions, countries, category, venue, ...), so every page can compute
  // its own ranking from whatever subset of all_papers the active filters
  // leave behind, instead of relying on a single precomputed leaderboard that
  // ignores filters.
  window.aggregateByDimension = function (papers, accessor, options) {
    options = options || {};
    const minPapers = options.minPapers || 0;
    // Separate from minPapers: a paper counts toward minPapers even with no
    // citation data (see citedCounts below), so an entry can clear minPapers
    // while its avg_citations is really an average of just one or two real
    // data points -- easy to mistake for a well-supported ranking. minCitedPapers
    // requires that many papers with an actual citation number specifically.
    const minCitedPapers = options.minCitedPapers || 0;
    // Different from minCitedPapers: that one drops the whole entry (right
    // for a ranked-by-average leaderboard like Researchers, where an
    // unreliable average isn't worth showing at all). Countries/Institutions/
    // Venues also show paper count and total citations, which stay
    // meaningful even with thin citation coverage -- so instead of hiding
    // the row, just null out avg_citations until there's enough data to
    // trust it (caught in practice: Singapore/France showed "0 avg
    // citations/paper" off a single cited paper, reading as a real zero
    // rather than "we only have data for 1 paper from this country").
    const minCitedForAvg = options.minCitedForAvg || 0;
    // The average divides by every paper with a citation number (a real 0
    // included), the same as avgCitations above. citedCounts, papers with at
    // least one citation, only drives the two reliability floors above.
    const citations = {}, counts = {}, citedCounts = {}, withCountCounts = {}, citeLists = {};
    papers.forEach(p => {
      const vals = accessor(p) || [];
      new Set(vals).forEach(v => {
        if (!v) return;
        counts[v] = (counts[v] || 0) + 1;
        if (p.citations != null) withCountCounts[v] = (withCountCounts[v] || 0) + 1;
        if (p.citations) {
          citations[v] = (citations[v] || 0) + p.citations;
          citedCounts[v] = (citedCounts[v] || 0) + 1;
          (citeLists[v] = citeLists[v] || []).push(p.citations);
        }
      });
    });
    // Citations and their average are always whole numbers (see Methodology).
    return Object.keys(counts)
      .filter(k => counts[k] > minPapers && (citedCounts[k] || 0) >= minCitedPapers)
      .map(k => ({
        name: k, citations: Math.round(citations[k] || 0), papers: counts[k],
        avg_citations: (citedCounts[k] || 0) >= Math.max(1, minCitedForAvg)
          ? citationsPerPaper(citations[k] || 0, withCountCounts[k] || 0) : null,
        // How many papers the average is actually built from. Exposed so a
        // table can mark a thin average rather than presenting "112
        // citations/paper" off two data points exactly like one off fifty --
        // the site's own About page tells readers to judge a row by its
        // paper count, which is the wrong count for this column.
        cited_papers: citedCounts[k] || 0,
        // Same definition as hIndexOf on a detail page's papers.
        h_index: hIndex(citeLists[k]),
      }));
  };

  // Where an entity sits on the matching overview page's ranking, so a
  // detail page (author/institution/venue/paper) can show it up top and
  // link back. Deliberately reproduces each overview page's *own* default
  // ranking -- same aggregateByDimension call, same reliability floors
  // (minCitedPapers/minCitedForAvg 3), same sorters, same identity-conflict
  // exclusion for authors -- with only the adjustable "Min. papers" knob
  // lowered to its floor (1), so every badge is reproducible by opening the
  // linked overview page (the hrefs carry ?metric=&minPapers=1). Each list
  // is built once and cached; a page only ever asks for one dimension.
  window.computeEntityRanks = function (stats) {
    const allPapers = stats.all_papers || [];
    const detail = stats.author_detail || {};
    const cache = {};
    const sorters = {
      total: (a, b) => b.citations - a.citations,
      papers: (a, b) => b.papers - a.papers,
      avg: (a, b) => (b.avg_citations == null ? -Infinity : b.avg_citations)
                   - (a.avg_citations == null ? -Infinity : a.avg_citations),
    };
    const METRIC_LABEL = { total: 'by citations', papers: 'by papers', avg: 'by citations / paper' };

    function byMetric(list) {
      return { total: [...list].sort(sorters.total),
               papers: [...list].sort(sorters.papers),
               avg: [...list].sort(sorters.avg) };
    }
    function badgesFor(lists, name, overviewPage, metrics) {
      const out = [];
      metrics.forEach(key => {
        const arr = lists[key];
        const i = arr.findIndex(e => e.name === name);
        if (i === -1) return;
        out.push({
          rank: i + 1, total: arr.length, label: METRIC_LABEL[key],
          href: overviewPage + '?metric=' + key + '&minPapers=1',
        });
      });
      return out;
    }

    function authorLists() {
      if (!cache.author) {
        let list = window.aggregateByDimension(allPapers, p => p.authors, { minPapers: 0, minCitedPapers: 3 });
        // authors.html drops identity-conflict names from the ranking (not
        // from search) -- match that, so a conflicted name simply shows no
        // author-ranking badges rather than a position it doesn't hold.
        list = list.filter(a => !(detail[a.name] && detail[a.name].identity_conflict));
        cache.author = byMetric(list);
      }
      return cache.author;
    }
    function institutionLists() {
      if (!cache.institution) {
        cache.institution = byMetric(
          window.aggregateByDimension(allPapers, p => p.institutions, { minPapers: 0, minCitedForAvg: 3 }));
      }
      return cache.institution;
    }
    function venueLists() {
      if (!cache.venue) {
        let list = window.aggregateByDimension(allPapers, p => [p.venue], { minPapers: 0, minCitedForAvg: 3 });
        const seed = new Set(((stats.corpus_stats || {}).big_venues) || []);
        if (seed.size) list = list.filter(r => seed.has(r.name));
        cache.venue = byMetric(list);
      }
      return cache.venue;
    }
    function countryLists() {
      if (!cache.country) {
        cache.country = byMetric(
          window.aggregateByDimension(allPapers, p => p.countries, { minPapers: 0, minCitedForAvg: 3 }));
      }
      return cache.country;
    }
    function papersByCitations() {
      if (!cache.paper) {
        cache.paper = [...allPapers].sort((a, b) =>
          (b.citations == null ? -Infinity : b.citations) - (a.citations == null ? -Infinity : a.citations));
      }
      return cache.paper;
    }

    return {
      author: name => badgesFor(authorLists(), name, 'authors.html', ['total', 'papers', 'avg']),
      institution: name => badgesFor(institutionLists(), name, 'institutions.html', ['total', 'papers', 'avg']),
      venue: name => badgesFor(venueLists(), name, 'venues.html', ['total', 'papers', 'avg']),
      country: name => badgesFor(countryLists(), name, 'countries.html', ['total', 'papers', 'avg']),
      paper(title) {
        const list = papersByCitations();
        const p = list.find(q => q.title === title);
        if (!p) return [];
        const cites = p.citations == null ? -Infinity : p.citations;
        // Papers with the same citation count share a rank, shown as the
        // range they span. Numbering them one after another would put a paper
        // with 0 citations at "#2,127 of 25,749" just because of where it sits
        // among thousands of equals, which says nothing about it.
        function badge(sub, label, href) {
          let ahead = 0, tiedOrAhead = 0;
          sub.forEach(q => {
            const c = q.citations == null ? -Infinity : q.citations;
            if (c > cites) ahead++;
            if (c >= cites) tiedOrAhead++;
          });
          const out = { rank: ahead + 1, total: sub.length, label, href };
          if (tiedOrAhead > ahead + 1) {
            const tied = tiedOrAhead - ahead;
            out.rankTo = tiedOrAhead;
            out.tip = `${tied.toLocaleString()} papers ${p.citations == null ? 'have no citation count'
              : `have ${p.citations.toLocaleString()} citation${p.citations === 1 ? '' : 's'}`}, `
              + `so they share ranks ${out.rank.toLocaleString()} to ${out.rankTo.toLocaleString()}.`;
          }
          return out;
        }
        const out = [badge(list, 'by citations', 'index.html')];
        // Within its own venue / year -- the "most-cited first" paper tables
        // on venue.html and index.html?year= are exactly these orderings.
        if (p.venue) {
          out.push(badge(list.filter(q => q.venue === p.venue), 'at ' + p.venue,
            'venue.html?name=' + encodeURIComponent(p.venue)));
        }
        if (p.year) {
          out.push(badge(list.filter(q => q.year === p.year), 'in ' + p.year, 'index.html?year=' + p.year));
        }
        return out;
      },
    };
  };

  // Renders the ranking pills into `container` (cleared first). `items` is
  // whatever window.computeEntityRanks(stats).<dimension>(key) returned.
  window.renderRankBadges = function (container, items) {
    if (!container) return;
    container.innerHTML = '';
    container.className = 'rank-badges';
    (items || []).forEach(it => {
      const a = document.createElement('a');
      a.className = 'rank-badge';
      a.href = it.href;
      if (it.tip) a.title = it.tip;
      const b = document.createElement('b');
      b.textContent = '#' + it.rank.toLocaleString()
        + (it.rankTo ? ' to ' + it.rankTo.toLocaleString() : '');
      a.appendChild(b);
      a.append(' ' + it.label + ' ');
      const of = document.createElement('span');
      of.className = 'rank-of';
      of.textContent = 'of ' + it.total.toLocaleString();
      a.appendChild(of);
      container.appendChild(a);
    });
  };

  // Every page's render() calls renderBody(shown) once and then
  // makeSortable(table, shown, columns, renderBody) right after -- if
  // sortable.js (loaded via its own <script src>, after this file) hasn't
  // finished loading for any reason (a transient fetch hiccup, e.g. right
  // after a fresh deploy while GitHub Pages' CDN is still propagating --
  // confirmed as the actual cause once, see DECISIONS.md), calling the bare
  // global directly throws a ReferenceError that the page's own top-level
  // .catch(err => ...) swallows into a misleading "Could not load
  // stats.json" message, blanking a table that in fact loaded fine and just
  // isn't click-to-sort this pageview. This wrapper lives in filters.js
  // (always the first script tag on every page, so always defined) and
  // degrades to "render once, skip sorting" instead of taking the whole
  // page down over one optional feature.
  //
  // Paginated tables pass a 5th argument { rerender, paramKey }: `data` is then
  // only the current page of a list the page already sorted IN FULL through
  // applyTableSortSafe(table, rows, columns) before slicing. A header click
  // drops the table's page param (back to page 1, via history.replaceState
  // like renderPagination does) and calls rerender(), which must redraw the
  // whole table from the full row list. Without it the table is treated as
  // one unpaginated piece and only `data` is sorted.
  window.makeSortableSafe = function (table, data, columns, renderBody, opts) {
    renderBody(data);
    if (typeof window.makeSortable === 'function') {
      let sortOpts;
      if (opts && opts.rerender) {
        sortOpts = {
          onSort() {
            const u = new URL(location.href);
            u.searchParams.delete(opts.paramKey || 'page');
            history.replaceState(null, '', u);
            opts.rerender();
          },
        };
      }
      window.makeSortable(table, data, columns, renderBody, sortOpts);
    } else {
      console.warn('sortable.js did not load in time -- table is not click-to-sort this pageview.');
    }
  };

  // Sorts the FULL row list of a paginated table by whatever header the user
  // last clicked (see makeSortable in sortable.js); returns `rows` unchanged
  // when nothing was clicked or sortable.js is missing. Call it before slicing
  // out the current page.
  window.applyTableSortSafe = function (table, rows, columns) {
    return typeof window.applyTableSort === 'function' ? window.applyTableSort(table, rows, columns) : rows;
  };

  // One entry out of a sharded data directory (similar_authors/ and the like),
  // sharded by name exactly like abstracts/. Resolves to undefined when the
  // directory or the name is missing, so a page can simply hide its panel.
  window.fetchShardEntry = function (dir, key) {
    const shard = String(shardIndex(key)).padStart(2, '0');
    return fetch(`${dir}/shard-${shard}.json`).then(r => r.json()).then(d => d[key]).catch(() => undefined);
  };

  // Figures for a list of entities (venues, institutions, countries) taken from the loaded
  // papers, so the "similar ..." tables can show more than a name and a score.
  // keysOf(paper) returns the entity names a paper counts for; `wanted` is a Set of the names
  // to summarise. Returns Map name -> { papers, citations, avg, first, last, topCategory }.
  window.summarizeEntities = function (papers, keysOf, wanted) {
    const out = new Map();
    (papers || []).forEach(p => {
      (keysOf(p) || []).forEach(k => {
        if (!wanted.has(k)) return;
        let e = out.get(k);
        if (!e) { e = { papers: 0, citations: 0, first: null, last: null, cats: {} }; out.set(k, e); }
        e.papers += 1;
        e.citations += p.citations || 0;
        const y = parseInt(p.year, 10);
        if (y) { e.first = e.first == null ? y : Math.min(e.first, y); e.last = e.last == null ? y : Math.max(e.last, y); }
        if (p.category) e.cats[p.category] = (e.cats[p.category] || 0) + 1;
      });
    });
    out.forEach(e => {
      e.avg = e.papers ? e.citations / e.papers : 0;
      const top = Object.entries(e.cats).sort((a, b) => b[1] - a[1])[0];
      e.topCategory = top ? (window.categoryLabel ? window.categoryLabel(top[0]) : top[0]) : '';
    });
    return out;
  };

  window.formatYearSpan = function (e) {
    if (!e || e.first == null) return '';
    return e.first === e.last ? String(e.first) : `${e.first} to ${e.last}`;
  };

  // A promise for the loaded stats, resolved by each detail page's render(), so a second script
  // on the page can wait for them without fetching stats.json again.
  (function () {
    let resolve;
    const ready = new Promise(r => { resolve = r; });
    window.provideStats = resolve;
    window.whenStats = () => ready;
  })();

  // A ranked table with the site's usual "Show N" dropdown, Prev/Next and
  // click-to-sort headers, used by the "similar ..." panels. o = { table, body,
  // pagination (container), rows, columns (sortable accessors), cells(row) ->
  // array of strings/numbers/Nodes, paramKey }. Starts at 5 rows; the
  // dropdown reveals 10 or 20.
  window.renderRankedTable = function (o) {
    function renderBody(data) {
      o.body.innerHTML = '';
      data.forEach(r => {
        const tr = document.createElement('tr');
        o.cells(r).forEach((c, i) => {
          const td = document.createElement('td');
          if (i > 0 && typeof c === 'number') td.className = 'num';
          if (c instanceof Node) td.appendChild(c); else td.textContent = c;
          tr.appendChild(td);
        });
        o.body.appendChild(tr);
      });
    }
    function draw() {
      const pg = renderPagination(o.pagination, location.pathname.split('/').pop(), o.rows.length,
        { paramKey: o.paramKey, pageSizes: o.pageSizes || [5, 10, 20], defaultPageSize: 5, onChange: draw });
      const sorted = applyTableSortSafe(o.table, o.rows, o.columns);
      makeSortableSafe(o.table, sorted.slice(pg.offset, pg.offset + pg.pageSize), o.columns, renderBody,
        { rerender: draw, paramKey: o.paramKey });
    }
    draw();
  };

  // Appends a "Total" row summing whichever columns have a numeric
  // accessor. accessors is one entry per column, aligned with the table's
  // actual <td>s (including the leading name/link column) -- pass null for
  // any column that isn't a plain integer count (averages, ratios, years,
  // text/links), since summing those would be meaningless or misleading.
  window.appendSumRow = function (tbody, data, accessors) {
    if (!data.length || !accessors.some(a => a)) return;
    const tr = document.createElement('tr');
    tr.className = 'sum-row';
    accessors.forEach((acc, i) => {
      const td = document.createElement('td');
      if (i === 0) {
        td.textContent = 'Total';
        td.style.fontWeight = '600';
      } else if (acc) {
        const total = data.reduce((sum, r) => sum + (acc(r) || 0), 0);
        td.textContent = total.toLocaleString();
        td.className = 'num';
      }
      tr.appendChild(td);
    });
    tbody.appendChild(tr);
  };

  function csvField(v) {
    const s = String(v == null ? '' : v);
    return /[",\r\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
  }
  window.csvField = csvField;

  // A brief, self-dismissing confirmation in the bottom corner -- a download
  // click is otherwise silent (the browser's own download indicator is easy
  // to miss, especially on mobile), so this is the only feedback a reader
  // gets that the export actually happened.
  window.showToast = function (message) {
    let toast = document.getElementById('av-toast');
    if (!toast) {
      toast = document.createElement('div');
      toast.id = 'av-toast';
      toast.className = 'av-toast';
      document.body.appendChild(toast);
    }
    toast.textContent = message;
    toast.classList.add('show');
    clearTimeout(toast._hideTimer);
    toast._hideTimer = setTimeout(() => toast.classList.remove('show'), 2200);
  };

  window.downloadText = function (filename, text, mime) {
    const blob = new Blob([text], { type: mime });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
    showToast(`Exported ${filename}`);
  };

  // Reads whatever is CURRENTLY rendered in the table's <thead>/<tbody> --
  // one field per <td>, always exactly as many fields as header columns,
  // which is what actually guarantees every row has the same column count
  // (a from-data-object CSV builder that special-cases a multi-value field
  // like "authors" is what caused a real bug: joining authors with "; "
  // inside a single field looks fine in a plain-comma-delimited reader, but
  // many regional Excel builds (semicolon as the default list separator)
  // instead split on every "; ", so a paper's column count silently grew
  // with its author count). DOM-based export has no such special case --
  // every table on the site gets the same button wired to the same
  // function, not a bespoke per-page CSV builder.
  window.exportTableToCsv = function (table, filename) {
    const rows = [];
    rows.push([...table.querySelectorAll('thead th')].map(th => th.textContent.trim()));
    table.querySelectorAll('tbody tr').forEach(tr => {
      rows.push([...tr.children].map(td => td.textContent.trim()));
    });
    // Excel's own CSV import (rather than double-click-open) always
    // respects an explicit sep= directive on line 1, regardless of the
    // system's regional list-separator default -- belt-and-suspenders
    // alongside the DOM-based per-cell approach above.
    const csv = 'sep=,\r\n' + rows.map(r => r.map(csvField).join(',')).join('\r\n');
    downloadText(filename, csv, 'text/csv;charset=utf-8');
  };

  // Self citations: how much of an author's OWN incoming citation count
  // (within this corpus) comes from their own later papers vs. an
  // independent paper. p.citations counts every in-corpus edge including
  // self-citations (they're no longer excluded from the total -- see
  // aggregate.py's in_corpus_counts), so it already contains whatever
  // p.self_citations reports; otherCitations here is the REMAINDER after
  // subtracting self_citations back out, not a second independent figure,
  // to avoid double-counting self-citations into the total. Takes the
  // author's own papers (already filtered by the caller) and returns a
  // {selfCitations, otherCitations} pair rather than a raw percentage,
  // since "no citation data at all" and "0% self-cited" both come out as 0
  // self-citations and need to stay distinguishable at render time.
  // Picks which of an author's institutions (author_detail's chronological
  // {name, first_year, last_year} list) to show alongside them on a table
  // about a specific *relationship* (co-authoring with page X, citing paper
  // Y) -- the institution whose own year range overlaps the years of the
  // papers that relationship is actually about, not just whichever
  // institution happens to be that author's most recent one on file. Those
  // can be years apart (flagged in review: a co-author who wrote papers with the
  // page's subject in 2018-2021 was shown at an institution first credited
  // in 2023, reading like a plainly wrong "current employer" line). Falls
  // back to the latest institution when no overlap exists, same as before.
  window.institutionForYears = function (institutions, relevantYears) {
    if (!institutions || !institutions.length) return null;
    const years = (relevantYears || []).filter(y => y != null);
    if (years.length) {
      const minY = Math.min(...years), maxY = Math.max(...years);
      const overlapping = institutions.filter(inst =>
        inst.first_year != null && inst.last_year != null &&
        inst.first_year <= maxY && inst.last_year >= minY);
      if (overlapping.length) {
        overlapping.sort((a, b) => {
          const overlapA = Math.min(a.last_year, maxY) - Math.max(a.first_year, minY);
          const overlapB = Math.min(b.last_year, maxY) - Math.max(b.first_year, minY);
          return overlapB - overlapA || b.last_year - a.last_year;
        });
        return overlapping[0];
      }
    }
    return institutions[institutions.length - 1];
  };

  // The country to show next to an institution in a detail-page table.
  //
  // Always derived from the institution actually being displayed, so the two
  // cells agree. Detail pages used to read the author's own flat `countries`
  // list for this while picking the institution by year overlap -- two
  // unrelated lookups, which on real data produced rows that contradicted
  // themselves ("United States" beside "University of Tubingen", "Singapore"
  // beside "Berkeley AIR"). The author's own list is only a fallback now,
  // for an institution the country map doesn't know, and even then only when
  // it holds exactly one country -- with two or more there is no way to tell
  // which one goes with this institution, and guessing is what caused the
  // original problem.
  window.countryForInstitution = function (stats, instName, authorCountries) {
    const map = (stats && stats.institution_countries) || {};
    if (instName && map[instName]) return map[instName];
    const list = authorCountries || [];
    return list.length === 1 ? list[0] : null;
  };

  // Some abstracts still carry the LaTeX they were written in: "$52.5 \%$",
  // "$256\times 704$", "\textbf{40\%}". About 6% of them. latexToPlain() turns
  // that into readable text, using Unicode for symbols and super/subscripts,
  // instead of shipping a maths renderer for a few hundred abstracts. Anything
  // it doesn't recognise is left exactly as written, so an unknown macro shows
  // up as itself rather than vanishing.
  const LATEX_SYMBOLS = {
    times: '×', cdot: '·', pm: '±', mp: '∓', div: '÷', sim: '∼', approx: '≈', neq: '≠', ne: '≠',
    leq: '≤', le: '≤', geq: '≥', ge: '≥', ll: '≪', gg: '≫', infty: '∞', circ: '°', deg: '°', degree: '°',
    rightarrow: '→', to: '→', leftarrow: '←', leftrightarrow: '↔', Rightarrow: '⇒', Leftarrow: '⇐',
    implies: '⟹', in: '∈', notin: '∉', subset: '⊂', cup: '∪', cap: '∩', forall: '∀', exists: '∃',
    partial: '∂', nabla: '∇', sum: '∑', prod: '∏', int: '∫', ell: 'ℓ', ldots: '…', dots: '…',
    cdots: '⋯', propto: '∝', equiv: '≡', ie: 'i.e.', eg: 'e.g.', etal: 'et al.',
    ast: '∗', succ: '≻', prec: '≺', subseteq: '⊆', lceil: '⌈', rceil: '⌉', lfloor: '⌊', rfloor: '⌋',
    circledR: '®',
    alpha: 'α', beta: 'β', gamma: 'γ', delta: 'δ', epsilon: 'ε', varepsilon: 'ε', zeta: 'ζ', eta: 'η',
    theta: 'θ', vartheta: 'ϑ', iota: 'ι', kappa: 'κ', lambda: 'λ', mu: 'μ', nu: 'ν', xi: 'ξ', pi: 'π',
    rho: 'ρ', sigma: 'σ', tau: 'τ', upsilon: 'υ', phi: 'φ', varphi: 'φ', chi: 'χ', psi: 'ψ', omega: 'ω',
    Gamma: 'Γ', Delta: 'Δ', Theta: 'Θ', Lambda: 'Λ', Xi: 'Ξ', Pi: 'Π', Sigma: 'Σ', Phi: 'Φ', Psi: 'Ψ',
    Omega: 'Ω',
  };
  // Commands that only style their argument: drop the command, keep the text.
  // The first group is read as maths inside the braces, the second as text
  // (so spaces survive: \text{m W} keeps its space, \mathrm{1 5} does not).
  const LATEX_MATH_WRAPPERS = new Set(['mathrm', 'mathbf', 'mathit', 'mathsf', 'mathtt', 'mathcal',
    'mathscr', 'mathfrak', 'boldsymbol', 'bm', 'operatorname']);
  const LATEX_TEXT_WRAPPERS = new Set(['text', 'textbf', 'textit', 'textrm', 'textsf', 'texttt',
    'textsc', 'textnormal', 'emph', 'mbox', 'hbox', 'underline']);
  const LATEX_IGNORED = new Set(['left', 'right', 'bf', 'it', 'rm', 'em', 'tt', 'sc', 'sf', 'itshape',
    'bfseries', 'displaystyle', 'limits', 'big', 'Big', 'bigg', 'Bigg']);
  const LATEX_OPERATORS = new Set(['log', 'ln', 'exp', 'sin', 'cos', 'tan', 'sec', 'cot', 'min', 'max',
    'lim', 'sup', 'inf', 'det', 'arg', 'argmax', 'argmin']);
  // Text-mode accents (\'e, \"o, \v{C}): a combining mark on the letter.
  const LATEX_TEXT_ACCENTS = { "'": '\u0301', '`': '\u0300', '^': '\u0302', '"': '\u0308', '~': '\u0303',
    '.': '\u0307', '=': '\u0304', v: '\u030c', c: '\u0327', u: '\u0306', H: '\u030b' };
  const LATEX_CITES = new Set(['cite', 'citep', 'citet', 'citeauthor', 'label']);
  const LATEX_ACCENTS = { tilde: '\u0303', widetilde: '\u0303', hat: '\u0302', widehat: '\u0302',
    bar: '\u0304', vec: '\u20d7', dot: '\u0307' };
  const LATEX_BLACKBOARD = { R: 'ℝ', N: 'ℕ', Z: 'ℤ', Q: 'ℚ', C: 'ℂ' };
  const SUPERSCRIPTS = { '0': '⁰', '1': '¹', '2': '²', '3': '³', '4': '⁴', '5': '⁵', '6': '⁶', '7': '⁷',
    '8': '⁸', '9': '⁹', '+': '⁺', '-': '⁻', '−': '⁻', '=': '⁼', '(': '⁽', ')': '⁾', a: 'ᵃ', b: 'ᵇ',
    c: 'ᶜ', d: 'ᵈ', e: 'ᵉ', f: 'ᶠ', g: 'ᵍ', h: 'ʰ', i: 'ⁱ', j: 'ʲ', k: 'ᵏ', l: 'ˡ', m: 'ᵐ', n: 'ⁿ',
    o: 'ᵒ', p: 'ᵖ', r: 'ʳ', s: 'ˢ', t: 'ᵗ', u: 'ᵘ', v: 'ᵛ', w: 'ʷ', x: 'ˣ', y: 'ʸ', z: 'ᶻ' };
  const SUBSCRIPTS = { '0': '₀', '1': '₁', '2': '₂', '3': '₃', '4': '₄', '5': '₅', '6': '₆', '7': '₇',
    '8': '₈', '9': '₉', '+': '₊', '-': '₋', '−': '₋', '=': '₌', '(': '₍', ')': '₎', a: 'ₐ', e: 'ₑ',
    h: 'ₕ', i: 'ᵢ', j: 'ⱼ', k: 'ₖ', l: 'ₗ', m: 'ₘ', n: 'ₙ', o: 'ₒ', p: 'ₚ', r: 'ᵣ', s: 'ₛ', t: 'ₜ',
    u: 'ᵤ', v: 'ᵥ', x: 'ₓ' };

  function scriptText(text, table, marker) {
    if (marker === '^' && text === '°') return text; // ^{\circ} is just the degree sign
    const mapped = [...text].map(c => table[c]);
    if (text && mapped.every(Boolean)) return mapped.join('');
    return [...text].length === 1 || /^[A-Za-z0-9.]+$/.test(text) ? marker + text : `${marker}(${text})`;
  }

  const LATEX_CMD = /\\([A-Za-z]+|[^A-Za-z])/y;
  const has = (obj, key) => Object.prototype.hasOwnProperty.call(obj, key);

  function convertLatex(src, math) {
    let out = '';
    let i = 0;
    const n = src.length;
    // One {group}, one backslash command, or one character -- what a
    // command like \frac or ^ takes as its argument.
    function readArg() {
      while (i < n && src[i] === ' ') i++;
      if (src[i] === '{') {
        let depth = 0;
        const start = i + 1;
        for (; i < n; i++) {
          if (src[i] === '{') depth++;
          else if (src[i] === '}' && --depth === 0) break;
        }
        const inner = src.slice(start, i);
        i = Math.min(i + 1, n);
        return inner;
      }
      if (src[i] === '\\') {
        LATEX_CMD.lastIndex = i;
        const m = LATEX_CMD.exec(src);
        if (m) { i += m[0].length; return m[0]; }
      }
      return i < n ? src[i++] : '';
    }
    const simple = s => /^[A-Za-z0-9.]+$/.test(s);

    while (i < n) {
      const ch = src[i];
      if (ch === '\\') {
        LATEX_CMD.lastIndex = i;
        const m = LATEX_CMD.exec(src);
        if (!m) { out += ch; i++; continue; }
        const name = m[1];
        const start = i;
        i += m[0].length;
        if (has(LATEX_SYMBOLS, name)) out += LATEX_SYMBOLS[name];
        else if ('%&_#{}$'.includes(name)) out += name;
        else if (name === ',' || name === ';' || name === ':' || name === 'quad' || name === 'qquad') out += ' ';
        else if (name === ' ' || name === '\\') out += ' ';
        else if (name === '!') { /* nothing to show */ }
        else if (LATEX_IGNORED.has(name)) { while (src[i] === ' ') i++; } // a control word eats the space after it
        else if (LATEX_OPERATORS.has(name)) out += name;
        else if (LATEX_CITES.has(name)) {
          // A citation key means nothing to a reader. Drop the space or ~ that led into it too.
          readArg();
          out = out.replace(/[ \u00a0~]+$/, '');
        } else if (name === 'textcolor') {
          if (src[i] === '[') i = src.indexOf(']', i) + 1 || n; // optional colour model, e.g. [RGB]
          readArg(); // the colour
          out += convertLatex(readArg(), false);
        } else if (name === 'enquote') out += `“${convertLatex(readArg(), false)}”`;
        else if (name === 'textsubscript') out += scriptText(convertLatex(readArg(), false), SUBSCRIPTS, '_');
        else if (name === 'textsuperscript') out += scriptText(convertLatex(readArg(), false), SUPERSCRIPTS, '^');
        else if (name === 'unicodex' || name === 'unicode') {
          const hex = /^[0-9A-Fa-f]{4}/.exec(src.slice(i, i + 4));
          if (hex) { out += String.fromCodePoint(parseInt(hex[0], 16)); i += 4; } else out += src.slice(start, i);
        } else if (name === 'SI') {
          const a = convertLatex(readArg(), true), b = convertLatex(readArg(), false);
          out += `${a} ${b}`;
        } else if (has(LATEX_TEXT_ACCENTS, name)) {
          const a = convertLatex(readArg(), false);
          out += [...a].length === 1 ? (a + LATEX_TEXT_ACCENTS[name]).normalize('NFC') : a;
        } else if (LATEX_MATH_WRAPPERS.has(name)) out += convertLatex(readArg(), math);
        else if (LATEX_TEXT_WRAPPERS.has(name)) out += convertLatex(readArg(), false);
        else if (name === 'mathbb') { const a = convertLatex(readArg(), true); out += LATEX_BLACKBOARD[a] || a; }
        else if (name === 'url') out += readArg();
        else if (name === 'href') { readArg(); out += convertLatex(readArg(), false); }
        else if (name === 'frac') {
          const a = convertLatex(readArg(), true), b = convertLatex(readArg(), true);
          out += `${simple(a) ? a : `(${a})`}/${simple(b) ? b : `(${b})`}`;
        } else if (name === 'sqrt') {
          const a = convertLatex(readArg(), true);
          out += '√' + (simple(a) ? a : `(${a})`);
        } else if (has(LATEX_ACCENTS, name)) {
          const a = convertLatex(readArg(), true);
          out += [...a].length === 1 ? a + LATEX_ACCENTS[name] : a;
        } else out += src.slice(start, i); // unknown: keep it as written
        continue;
      }
      if (!math && ch === '{') {
        // "\degree{}" leaves an empty group, and "{\em changes}" / "{\deg}" are
        // groups whose braces only served the command inside them. (After a
        // macro we couldn't read, the {} stays with it, as written.)
        if (src[i + 1] === '}' && !/\\[A-Za-z]+$/.test(out)) { i += 2; continue; }
        if (/^\{\s*\\/.test(src.slice(i, i + 12))) { out += convertLatex(readArg(), false); continue; }
      }
      if (math) {
        if (ch === '^' || ch === '_') {
          i++;
          out += scriptText(convertLatex(readArg(), true), ch === '^' ? SUPERSCRIPTS : SUBSCRIPTS, ch);
          continue;
        }
        // Maths mode ignores spaces, and a bare {group} is only grouping.
        if (ch === ' ' || ch === '\n' || ch === '\t' || ch === '{' || ch === '}') { i++; continue; }
        if (ch === '~') { out += '\u00a0'; i++; continue; }
      }
      out += ch;
      i++;
    }
    return out;
  }

  // "$5 million and $10 million" is money, not maths: a digit run followed by
  // an ordinary word between two dollar signs.
  const LOOKS_LIKE_MONEY = /^\d[\d,.]*\s+[A-Za-z]{3,}/;

  window.latexToPlain = function (text) {
    if (!text || (text.indexOf('\\') === -1 && text.indexOf('$') === -1)) return text || '';
    const ESCAPED_DOLLAR = '';
    // Publisher leftovers first: a whole LaTeX preamble pasted after the value
    // it typesets (the plain version is already in the sentence), and the XML
    // tags around an inline formula.
    let s = text.replace(/\\documentclass[\s\S]*?\\end\s*\{document\}/g, '')
      .replace(/<\/?(?:inline-formula|disp-formula|tex-math)\b[^>]*>/g, '')
      .replace(/\\\$/g, ESCAPED_DOLLAR);
    s = s.replace(/\$\$([\s\S]{1,400}?)\$\$|\$([^$]{1,400}?)\$|\\\(([\s\S]{1,400}?)\\\)|\\\[([\s\S]{1,400}?)\\\]/g,
      (whole, display, inline, paren, bracket) => {
        const body = [display, inline, paren, bracket].find(x => x != null);
        return LOOKS_LIKE_MONEY.test(body.trim()) ? whole : convertLatex(body, true);
      });
    return convertLatex(s, false).split(ESCAPED_DOLLAR).join('$');
  };

  // Google Scholar's own logo (the blue hat), from Wikimedia Commons'
  // Google_Scholar_logo.svg. It is four shapes, so it is inlined as a data URI
  // rather than shipped as a separate file. Shown instead of the word
  // "Scholar" wherever a paper links to its Scholar page.
  const SCHOLAR_LOGO_SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">'
    + '<path fill="#4285f4" d="M256 411.12L0 202.667 256 0z"/>'
    + '<path fill="#356ac3" d="M256 411.12l256-208.453L256 0z"/>'
    + '<circle fill="#a0c3ff" cx="256" cy="362.667" r="149.333"/>'
    + '<path fill="#76a7fa" d="M121.037 298.667c23.968-50.453 75.392-85.334 134.963-85.334s110.995 34.881 134.963 85.334H121.037z"/>'
    + '</svg>';
  window.scholarIcon = function () {
    const img = document.createElement('img');
    img.src = 'data:image/svg+xml,' + encodeURIComponent(SCHOLAR_LOGO_SVG);
    img.alt = 'Google Scholar';
    img.style.cssText = 'width:14px;height:14px;vertical-align:middle;';
    return img;
  };

  // Row-selection for the Compare view (compare.html).
  //
  // "How do we compare to X?" is the question a reader of a leaderboard
  // actually has, and every page here could only ever show one entity at a
  // time -- answering it meant opening tabs and holding numbers in your head.
  // This adds a checkbox column to a ranked table and a floating bar that
  // appears once two rows are ticked.
  //
  // Selection lives in sessionStorage rather than the URL: it is a transient
  // "I'm picking things" state, not a view worth sharing or restoring, and
  // putting it in the URL would fight with the pagination and sort params
  // that are already there. The comparison itself IS in a URL -- that's what
  // the button navigates to.
  // Marks a citations-per-paper cell whose average rests on very few papers
  // with a real citation count. Not a warning icon and not a colour -- a
  // small superscript count plus a tooltip, so a reader who cares can see
  // the support and everyone else reads the number as before.
  window.THIN_AVERAGE_BELOW = 5;
  window.markThinAverage = function (cell, citedPapers, totalPapers) {
    if (citedPapers == null || citedPapers >= THIN_AVERAGE_BELOW) return cell;
    const mark = document.createElement('sup');
    mark.textContent = ' *';
    mark.style.color = 'var(--muted)';
    cell.appendChild(mark);
    cell.title = `Only ${citedPapers} of these ${totalPapers} papers are cited by anything in the `
      + `corpus yet. The rest count as 0 in the average, so it rests on very few papers.`;
    return cell;
  };

  // markThinAverage's own explanation is a hover title="" -- invisible on
  // touch, where there's no hover to trigger it at all (reported: the
  // "*" is "not explained and looks bad", on a page checked from a phone).
  // A persistent, visible caption works regardless of input method. Callers
  // compute how many of the CURRENTLY shown rows actually got marked (not
  // the whole unfiltered list) and set it into their own small note element
  // each time their table body redraws, so it stays accurate through
  // sorting and pagination; empty string when nothing shown is marked.
  window.thinAverageNoteText = function (thinCount) {
    return thinCount
      ? `* ${thinCount} of the Citations / paper figures shown ${thinCount === 1 ? 'is' : 'are'} based on `
        + `fewer than ${THIN_AVERAGE_BELOW} cited papers.`
      : '';
  };

  window.renderCompareSelection = function (opts) {
    const { table, type, nameFor, rows } = opts;
    if (!table) return;
    const MAX = 4;
    const key = `av-atlas-compare-${type}`;
    let selected;
    try {
      selected = new Set(JSON.parse(sessionStorage.getItem(key) || '[]'));
    } catch (e) {
      selected = new Set();
    }
    const persist = () => {
      try { sessionStorage.setItem(key, JSON.stringify([...selected])); } catch (e) { /* ignore */ }
    };

    let bar = document.getElementById('compare-bar');
    if (!bar) {
      bar = document.createElement('div');
      bar.id = 'compare-bar';
      bar.className = 'compare-bar';
      document.body.appendChild(bar);
    }

    function syncBar() {
      bar.innerHTML = '';
      if (!selected.size) { bar.classList.remove('show'); return; }
      bar.classList.add('show');
      const count = document.createElement('span');
      count.textContent = selected.size === 1
        ? '1 selected — pick one more to compare'
        : `${selected.size} selected`;
      bar.appendChild(count);
      const clear = document.createElement('button');
      clear.type = 'button';
      clear.className = 'compare-clear';
      clear.textContent = 'Clear';
      clear.addEventListener('click', () => {
        selected.clear();
        persist();
        table.querySelectorAll('input.compare-check').forEach(cb => { cb.checked = false; });
        syncBar();
      });
      bar.appendChild(clear);
      const go = document.createElement('a');
      go.className = 'compare-go';
      go.textContent = `Compare ${selected.size}`;
      go.href = `compare.html?type=${encodeURIComponent(type)}`
        + `&names=${encodeURIComponent([...selected].join('|'))}`;
      if (selected.size < 2) {
        go.setAttribute('aria-disabled', 'true');
        go.classList.add('disabled');
        go.removeAttribute('href');
      }
      bar.appendChild(go);
    }

    // The caller re-renders its <tbody> on every sort and page change, so
    // this re-runs against the current rows rather than wiring listeners
    // once. Header cell added only if it isn't already there.
    const headRow = table.querySelector('thead tr');
    if (headRow && !headRow.querySelector('.compare-col')) {
      const th = document.createElement('th');
      th.className = 'compare-col';
      th.title = `Tick up to ${MAX} rows, then use the Compare button`;
      th.setAttribute('aria-label', 'Select for comparison');
      headRow.insertBefore(th, headRow.firstChild);
    }
    const bodyRows = table.querySelectorAll('tbody tr');
    bodyRows.forEach((tr, i) => {
      if (tr.querySelector('.compare-col')) return;
      const td = document.createElement('td');
      td.className = 'compare-col';
      // `bodyRows` is every <tr> in the tbody, which includes the totals row
      // appendSumRow appends -- `rows` (the data) has no entry for it, so
      // rows[i] is undefined there. Guarding only the RESULT of nameFor
      // wasn't enough: nameFor is `c => c.name`, which throws on undefined
      // before any guard downstream can run, and the page's own top-level
      // .catch turned that into "Could not load stats.json" with the map
      // blanked out. Checked before the call, not after.
      const name = rows[i] ? nameFor(rows[i]) : null;
      if (name) {
        const cb = document.createElement('input');
        cb.type = 'checkbox';
        cb.className = 'compare-check';
        cb.checked = selected.has(name);
        cb.setAttribute('aria-label', `Compare ${name}`);
        cb.addEventListener('change', () => {
          if (cb.checked) {
            if (selected.size >= MAX) {
              cb.checked = false;
              showToast(`Compare up to ${MAX} at a time.`);
              return;
            }
            selected.add(name);
          } else {
            selected.delete(name);
          }
          persist();
          syncBar();
        });
        td.appendChild(cb);
      }
      tr.insertBefore(td, tr.firstChild);
    });
    syncBar();
  };

  // The parameters that say which entity a detail page shows: ?name= on
  // author/institution/venue/country, ?title= on paper, ?type=&names= on
  // compare. Listed in the order they go into the URL.
  const IDENTITY_PARAMS = ['type', 'name', 'names', 'title'];

  // Same escaping as Python's urllib.parse.quote(v, safe=''), which is what
  // build_public_site.py's write_sitemap uses, so the canonical URL of a
  // page and its sitemap entry are the same string. encodeURIComponent
  // alone leaves ! ' ( ) * as they are, and paper titles have brackets.
  function quoteParam(value) {
    return encodeURIComponent(value).replace(/[!'()*]/g,
      c => '%' + c.charCodeAt(0).toString(16).toUpperCase());
  }

  function detailCanonicalUrl(loc) {
    const params = new URLSearchParams(loc.search || '');
    const query = IDENTITY_PARAMS
      .filter(k => params.get(k))
      .map(k => `${k}=${quoteParam(params.get(k))}`)
      .join('&');
    const origin = loc.origin || `${loc.protocol}//${loc.host}`;
    return origin + loc.pathname + (query ? `?${query}` : '');
  }
  window.detailCanonicalUrl = detailCanonicalUrl;

  // Sets a detail page's title and description to the entity it is actually
  // showing.
  //
  // Every author, paper, institution and venue page is the same HTML file
  // with a different query string, so all of them shipped one static
  // <title>AV Atlas: Author</title> and one meta description. Consequences:
  // a browser with several open showed four identical tabs, a bookmark or a
  // shared link said nothing about which researcher it pointed at, and
  // search engines had no per-entity title to index -- for a site whose main
  // use is looking up a specific person or paper.
  //
  // This runs after the entity is known, so search engines that execute JS
  // (Google does) see the real title. Link-preview crawlers generally do not
  // run JS and will still show the site-level card; fixing that would need
  // pre-rendered per-entity HTML, which is a much larger change.
  //
  // It also adds the page's canonical link. The detail pages ship without
  // one on purpose: a static <link rel="canonical"> pointing at the bare
  // author.html told search engines that every ?name= page was a copy of
  // the empty template, and Google advises against changing a canonical
  // from JS once the HTML has set one. So the only canonical these pages
  // get is this one, built from the path plus the parameter that says which
  // entity it is. Filter, sort and paging parameters are left out so every
  // view of one author folds into one URL. og:url gets the same value.
  window.setDetailPageMeta = function (title, description) {
    const head = document.head;
    if (head && head.querySelector) {
      const url = detailCanonicalUrl(location);
      let link = head.querySelector('link[rel="canonical"]');
      if (!link) {
        link = document.createElement('link');
        link.setAttribute('rel', 'canonical');
        head.appendChild(link);
      }
      link.setAttribute('href', url);
      let og = head.querySelector('meta[property="og:url"]');
      if (!og) {
        og = document.createElement('meta');
        og.setAttribute('property', 'og:url');
        head.appendChild(og);
      }
      og.setAttribute('content', url);
    }
    if (!title) return;
    document.title = `${title} — AV Atlas`;
    const set = (selector, value) => {
      const el = head && head.querySelector(selector);
      if (el && value) el.setAttribute('content', value);
    };
    set('meta[name="description"]', description);
    set('meta[property="og:title"]', document.title);
    set('meta[property="og:description"]', description);
    set('meta[name="twitter:title"]', document.title);
    set('meta[name="twitter:description"]', description);
  };

  window.computeSelfCitationStats = function (ownPapers) {
    let selfCitations = 0, otherCitations = 0;
    (ownPapers || []).forEach(p => {
      const self = p.self_citations || 0;
      selfCitations += self;
      otherCitations += (p.citations || 0) - self;
    });
    return { selfCitations, otherCitations };
  };

  // Total paper count and total citations for every author in the corpus,
  // computed in one pass over all_papers -- shared so a "Citing authors"
  // table (author.html, paper.html) can show each citing author's own
  // overall standing (papers/citations columns, requested) without
  // each page re-scanning all_papers once per citing author found.
  window.computeAuthorPaperStats = function (allPapers) {
    const stats = {};
    (allPapers || []).forEach(p => (p.authors || []).forEach(a => {
      const rec = stats[a] || (stats[a] = { papers: 0, citations: 0 });
      rec.papers += 1;
      if (p.citations != null) rec.citations += p.citations;
    }));
    return stats;
  };

  // A small "Export CSV" button, styled to match the rest of the site's
  // controls, meant to sit in a panel's title row next to its <h2>. Kept
  // here (not duplicated per page) so every table's export button looks
  // and behaves identically.
  // A "← Back" link for detail pages (researcher/institution/venue/paper),
  // using history.back() rather than a static href to the bare list page --
  // arriving here from a filtered/searched/sorted/paginated list is a real
  // <a href> navigation, so the browser's own history already has that exact
  // view; a plain link back to e.g. institutions.html would silently drop
  // whatever filters got the reader here in the first place (flagged in review).
  // Only rendered when there's actually a same-site page to return to --
  // arriving via a bookmark, a shared link, or a fresh tab has no useful
  // "back" destination, so history.back() there would do nothing or leave
  // the site entirely.
  window.renderBackLink = function () {
    if (!(window.history && history.length > 1 && document.referrer)) return null;
    let sameSite = false;
    try { sameSite = new URL(document.referrer).origin === location.origin; } catch (e) { /* ignore */ }
    if (!sameSite) return null;
    const a = document.createElement('a');
    a.href = '#';
    a.className = 'detail-back-link';
    a.textContent = '← Back';
    a.addEventListener('click', ev => { ev.preventDefault(); history.back(); });
    return a;
  };

  // BibTeX for a list of paper objects. A stable key = first-author surname
  // + year + a short title slug -- unique enough for a corpus this size and
  // what most reference managers generate on import anyway.
  function bibtexField(v) { return String(v == null ? '' : v).replace(/[{}]/g, ''); }
  window.papersToBibtex = function (papers) {
    const seen = new Set();
    return (papers || []).map(p => {
      const surname = ((p.authors || [])[0] || 'anon').trim().split(/\s+/).pop().replace(/[^a-zA-Z]/g, '') || 'anon';
      const firstWord = (p.title || '').split(/\s+/).find(w => /[a-zA-Z]{3,}/.test(w)) || '';
      let key = `${surname}${p.year || ''}${firstWord.replace(/[^a-zA-Z0-9]/g, '')}`;
      let unique = key, n = 2;
      while (seen.has(unique)) { unique = key + n; n += 1; }
      seen.add(unique);
      const fields = [
        ['title', bibtexField(p.title)],
        ['author', (p.authors || []).join(' and ')],
        ['year', p.year || ''],
        ['booktitle', p.venue || ''],
      ];
      if (p.doi) fields.push(['doi', p.doi]);
      const body = fields.filter(([, v]) => v).map(([k, v]) => `  ${k} = {${v}}`).join(',\n');
      return `@inproceedings{${unique},\n${body}\n}`;
    }).join('\n\n');
  };

  function exportBadge(label, onClick, title) {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'export-badge';
    b.textContent = label;
    b.title = title || `Download ${label}`;
    b.addEventListener('click', onClick);
    return b;
  }

  // CSV badge for any table; optionally a BibTeX badge too when the caller
  // has the underlying paper objects (a table alone doesn't carry authors
  // or DOIs). Returns a small inline row of one or two icon badges.
  window.renderExportButtons = function (opts) {
    const row = document.createElement('span');
    row.className = 'export-row';
    row.appendChild(exportBadge('CSV', () => exportTableToCsv(opts.table, opts.csvName || 'export.csv'),
      opts.csvTitle || 'Download the rows currently shown, as CSV'));
    if (opts.bibtexPapers) {
      // The BibTeX export has always covered every paper matching the
      // current filters, not just the rows on screen -- which makes
      // "filter to a topic and a year, then export" a ready-made
      // related-work bibliography. Nothing said so, so nobody could know:
      // the button looked like a companion to the CSV one, which does
      // export only what is shown.
      row.appendChild(exportBadge('BibTeX', () => downloadText(
        opts.bibtexName || 'export.bib',
        papersToBibtex(typeof opts.bibtexPapers === 'function' ? opts.bibtexPapers() : opts.bibtexPapers),
        'application/x-bibtex;charset=utf-8'),
        opts.bibtexTitle
          || 'Download every paper matching the current filters as BibTeX, not just the rows shown '
             + '-- filter to a topic and a year to get a ready-made bibliography'));
    }
    return row;
  };

  // Back-compat: the CSV-only badge, same shape callers already append.
  window.renderExportButton = function (table, filename) {
    return renderExportButtons({ table, csvName: filename });
  };

  // Animates a stat tile's number counting up from 0 to its real value on
  // first render, instead of the value just appearing -- a small bit of
  // life on pages whose whole job is showing a handful of big numbers.
  // Skips the animation entirely under prefers-reduced-motion, and for
  // anyone who opens the page with the tab backgrounded (no visible frames
  // to animate into anyway).
  const REDUCE_MOTION = typeof window.matchMedia === 'function'
    && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const CAN_ANIMATE = typeof requestAnimationFrame === 'function' && typeof performance !== 'undefined';
  window.animateCount = function (el, target, opts) {
    opts = opts || {};
    const duration = opts.duration || 900;
    const decimals = opts.decimals || 0;
    const suffix = opts.suffix || '';
    const format = v => v.toLocaleString(undefined, { minimumFractionDigits: decimals, maximumFractionDigits: decimals }) + suffix;
    if (REDUCE_MOTION || !CAN_ANIMATE || !isFinite(target)) {
      el.textContent = format(target);
      return;
    }
    const start = performance.now();
    function tick(now) {
      const t = Math.min(1, (now - start) / duration);
      const eased = 1 - Math.pow(1 - t, 3); // ease-out cubic -- fast start, gentle settle
      el.textContent = format(target * eased);
      if (t < 1) requestAnimationFrame(tick);
    }
    requestAnimationFrame(tick);
  };

  // Shared "N series over time" line chart + Top-N control, extracted out of
  // categories.html and the since-retired datasets.html (which each had their
  // own copy of this ~150-line renderer) so Papers/Institutions/Venues/Countries can get the
  // same "top N over time" panel without re-duplicating it a fourth and
  // fifth time. A page using this must still define its own .line-chart-wrap
  // /.series-line/.axis-line/.crosshair/.legend-row/.legend-item/.tooltip-box
  // CSS (kept per-page, not injected here, since some pages already ship
  // slight variants like .series-line.dimmed).
  const TIMELINE_PALETTE = [
    '#e6614f', '#3987e5', '#3fae6a', '#e6a53f', '#9366d9', '#3fb8bd',
    '#d9527a', '#7a9e3f', '#c98e3f', '#5f7de6', '#4fa88a', '#c95fd0',
  ];
  window.TIMELINE_PALETTE = TIMELINE_PALETTE;

  // Sequential (magnitude, one hue, light->dark) ramp -- shared so every
  // heat-shaded grid on the site (countries.html's world map, the
  // correlation matrices on insights.html) reads the same "darker means
  // more" scale instead of each picking its own.
  window.SEQ_RAMP = ['#cde2fb', '#9ec5f4', '#6da7ec', '#3987e5', '#256abf', '#184f95', '#0d366b'];

  // Builds a legend-item's content (color swatch + a text label sourced from
  // scraped third-party data -- an institution/venue/country/category/paper
  // name) via real DOM nodes, not an innerHTML template literal. Every one
  // of those names came from a PDF/HTML scrape at some point in the
  // pipeline; a garbled parse could in principle contain markup, and
  // interpolating it straight into innerHTML would let it execute. Replaces
  // the `item.innerHTML = \`<span class="swatch" ...>${name}...\`` pattern
  // that was previously duplicated across every legend on the site.
  window.renderSwatchLabel = function (container, color, text) {
    container.textContent = '';
    const swatch = document.createElement('span');
    swatch.className = 'swatch';
    swatch.style.background = color;
    container.appendChild(swatch);
    container.appendChild(document.createTextNode(text));
  };

  // "Show all" / "Hide all" for a legend whose entries can be toggled
  // individually (click a swatch to hide that series) -- with several
  // toggled off there was no quick way back to "everything visible" short
  // of clicking each one again. `hiddenSet` is the caller's own Set of
  // hidden keys (mutated in place); `allKeys` is every key currently shown
  // in the legend; `redraw` is the caller's own full legend+chart rebuild
  // function, called again after mutating the set so the legend items'
  // struck-through state and the chart lines stay in sync the same way a
  // single legend-item click already keeps them in sync.
  window.renderLegendToggleAll = function (legendEl, hiddenSet, allKeys, redraw) {
    const row = document.createElement('div');
    row.className = 'legend-toggle-all';
    const showAll = document.createElement('button');
    showAll.type = 'button';
    showAll.textContent = 'Show all';
    showAll.addEventListener('click', () => { hiddenSet.clear(); redraw(); });
    const hideAll = document.createElement('button');
    hideAll.type = 'button';
    hideAll.textContent = 'Hide all';
    hideAll.addEventListener('click', () => { allKeys.forEach(k => hiddenSet.add(k)); redraw(); });
    row.appendChild(showAll);
    row.appendChild(hideAll);
    legendEl.appendChild(row);
  };

  // A helpful empty state ("0 authors match the current filters" on its own
  // is a dead end) -- explains what to try next and gives a one-click way
  // to actually do it, instead of making the reader hunt for which of the
  // several active filters to loosen by hand.
  window.renderEmptyState = function (container, page, message) {
    container.innerHTML = '';
    const wrap = document.createElement('div');
    wrap.className = 'empty-state';
    const msg = document.createElement('p');
    msg.textContent = message || 'Nothing matches the current filters.';
    wrap.appendChild(msg);
    if (new URLSearchParams(location.search).toString()) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'clear-all-btn';
      btn.textContent = 'Clear all filters';
      btn.addEventListener('click', () => { location.href = page; });
      wrap.appendChild(btn);
    }
    container.appendChild(wrap);
  };

  // Rounds a chart's data maximum up to a "nice" axis top so the 4 evenly
  // spaced gridlines land on readable numbers (0 / 750 / 1500 / 2250 / 3000)
  // instead of raw quarter-fractions of the data max (0 / 554 / 1108 / ...).
  // Small integer ranges get plain integer steps; a data point up to ~5%
  // above the nice top is tolerated rather than doubling the axis height for
  // it (it just sits a hair above the top gridline).
  window.niceAxisMax = function (dataMax) {
    if (!(dataMax > 0)) return 1;
    // Small integer-count ranges get plain integer steps. Guarded to
    // dataMax >= 1 so normalized/fractional charts (e.g. a 0..0.14 "share of
    // papers" axis) fall through to the nice-number path instead of being
    // snapped up to 4.
    if (dataMax >= 1 && dataMax <= 12) return Math.max(1, Math.ceil(dataMax / 4)) * 4;
    const rough = dataMax / 4;
    const base = Math.pow(10, Math.floor(Math.log10(rough)));
    const f = rough / base;
    const nice = f <= 1.05 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 3 ? 3
      : f <= 4 ? 4 : f <= 5 ? 5 : f <= 7.5 ? 7.5 : 10;
    return nice * base * 4;
  };

  window.lineChart = function (svgEl, tooltipEl, series, years, formatValue, opts) {
    opts = opts || {};
    svgEl.innerHTML = '';
    if (!years.length || !series.some(s => Object.values(s.values).some(v => v != null))) {
      const msg = document.createElementNS(svgEl.namespaceURI, 'text');
      msg.setAttribute('x', 20); msg.setAttribute('y', 30);
      msg.setAttribute('fill', 'var(--muted)'); msg.setAttribute('font-size', '13');
      msg.textContent = 'No data for the current filters.';
      svgEl.appendChild(msg);
      return;
    }

    // A left-margin label naming what the numbers actually count -- plain
    // tick numbers with no unit read as ambiguous on a page with several
    // different metrics nearby (flagged in review on Venues: "the y axis is
    // unclear" -- a paper count next to a table whose columns include
    // citations, ratios, and "citations/paper" all at once).
    const PAD_L = opts.yLabel ? 56 : 46;
    const W = 1100, H = 340, PAD_R = 16, PAD_T = 16, PAD_B = 28;
    svgEl.setAttribute('viewBox', `0 0 ${W} ${H}`);
    const ns = svgEl.namespaceURI;
    if (opts.yLabel) {
      const yLabelEl = document.createElementNS(ns, 'text');
      yLabelEl.setAttribute('x', 14); yLabelEl.setAttribute('y', (PAD_T + (H - PAD_B)) / 2);
      yLabelEl.setAttribute('text-anchor', 'middle'); yLabelEl.setAttribute('class', 'axis-label');
      yLabelEl.setAttribute('transform', `rotate(-90, 14, ${(PAD_T + (H - PAD_B)) / 2})`);
      yLabelEl.textContent = opts.yLabel;
      svgEl.appendChild(yLabelEl);
    }

    const allValues = series.flatMap(s => years.map(y => s.values[y])).filter(v => v != null);
    const dataMax = opts.fixedMax != null ? opts.fixedMax : Math.max(1e-9, ...allValues);
    // opts.log -> logarithmic y axis (gridlines at powers of ten).
    // opts.tightAxis -> round the top up only to the next 50, so the axis
    // sits just above the data instead of niceAxisMax's roomier ceiling.
    const useLog = !!opts.log;
    const logLo = 1;
    const logHi = Math.max(10, Math.pow(10, Math.ceil(Math.log10(Math.max(logLo + 1e-9, dataMax)))));
    const maxV = opts.fixedMax != null ? dataMax
      : opts.tightAxis ? Math.max(1, Math.ceil(dataMax / 50) * 50)
      : niceAxisMax(dataMax);
    const x = i => PAD_L + (years.length <= 1 ? 0 : (i / (years.length - 1)) * (W - PAD_L - PAD_R));
    const y = useLog
      ? v => H - PAD_B - ((Math.log10(Math.max(logLo, v)) - Math.log10(logLo)) / (Math.log10(logHi) - Math.log10(logLo))) * (H - PAD_T - PAD_B)
      : v => H - PAD_B - (Math.max(0, v) / maxV) * (H - PAD_T - PAD_B);

    const gridVals = useLog
      ? Array.from({ length: Math.round(Math.log10(logHi)) + 1 }, (_, e) => Math.pow(10, e))
      : Array.from({ length: 5 }, (_, i) => (maxV / 4) * i);
    gridVals.forEach((v, i) => {
      const gy = y(v);
      const line = document.createElementNS(ns, 'line');
      line.setAttribute('x1', PAD_L); line.setAttribute('x2', W - PAD_R);
      line.setAttribute('y1', gy); line.setAttribute('y2', gy);
      line.setAttribute('class', 'axis-line'); line.setAttribute('stroke-opacity', i === 0 ? 0.6 : 0.25);
      svgEl.appendChild(line);
      const label = document.createElementNS(ns, 'text');
      label.setAttribute('x', PAD_L - 6); label.setAttribute('y', gy + 3);
      label.setAttribute('text-anchor', 'end'); label.setAttribute('class', 'axis-label');
      label.textContent = opts.formatAxis ? opts.formatAxis(v)
        : useLog ? v.toLocaleString() : Math.round(v);
      svgEl.appendChild(label);
    });
    const xStep = Math.max(1, Math.ceil(years.length / 18));
    years.forEach((yr, i) => {
      if (i % xStep !== 0 && i !== years.length - 1) return;
      const label = document.createElementNS(ns, 'text');
      label.setAttribute('x', x(i)); label.setAttribute('y', H - PAD_B + 16);
      label.setAttribute('text-anchor', 'middle'); label.setAttribute('class', 'axis-label');
      label.textContent = yr;
      svgEl.appendChild(label);
    });

    const crosshair = document.createElementNS(ns, 'line');
    crosshair.setAttribute('class', 'crosshair');
    crosshair.setAttribute('y1', PAD_T); crosshair.setAttribute('y2', H - PAD_B);
    crosshair.style.display = 'none';
    svgEl.appendChild(crosshair);

    const seriesEls = series.map(s => {
      let d = '';
      let drawing = false;
      years.forEach((yr, i) => {
        const v = s.values[yr];
        if (v == null) { drawing = false; return; }
        d += (drawing ? 'L' : 'M') + x(i) + ',' + y(v) + ' ';
        drawing = true;
      });
      const path = document.createElementNS(ns, 'path');
      path.setAttribute('d', d.trim());
      path.setAttribute('class', 'series-line');
      path.setAttribute('stroke', s.color);
      svgEl.appendChild(path);

      years.forEach((yr, i) => {
        const v = s.values[yr];
        if (v == null) return;
        const dot = document.createElementNS(ns, 'circle');
        dot.setAttribute('cx', x(i)); dot.setAttribute('cy', y(v)); dot.setAttribute('r', opts.dotRadius || 3);
        dot.setAttribute('fill', s.color);
        dot.setAttribute('class', 'series-dot');
        svgEl.appendChild(dot);
      });
      return { series: s };
    });

    years.forEach((yr, i) => {
      const colW = years.length > 1 ? (W - PAD_L - PAD_R) / (years.length - 1) : (W - PAD_L - PAD_R);
      const hit = document.createElementNS(ns, 'rect');
      hit.setAttribute('x', x(i) - colW / 2); hit.setAttribute('y', PAD_T);
      hit.setAttribute('width', colW); hit.setAttribute('height', H - PAD_T - PAD_B);
      hit.setAttribute('fill', 'transparent');
      hit.addEventListener('mouseenter', () => {
        crosshair.style.display = '';
        crosshair.setAttribute('x1', x(i)); crosshair.setAttribute('x2', x(i));
        // Built via DOM nodes, not an innerHTML template -- se.series.name is
        // scraped third-party text (institution/venue/paper/etc. name), not
        // safe to interpolate straight into markup (see renderSwatchLabel's
        // comment for why).
        tooltipEl.textContent = '';
        const yearEl = document.createElement('div');
        yearEl.className = 'tt-year';
        yearEl.textContent = yr;
        tooltipEl.appendChild(yearEl);
        const visible = seriesEls
          .filter(se => se.series.values[yr] != null)
          .sort((a, b) => b.series.values[yr] - a.series.values[yr]);
        if (!visible.length) {
          const none = document.createElement('div');
          none.style.color = 'var(--muted)';
          none.textContent = 'no data';
          tooltipEl.appendChild(none);
        }
        visible.forEach(se => {
          const rowEl = document.createElement('div');
          rowEl.className = 'tt-row';
          const swatch = document.createElement('span');
          swatch.className = 'tt-swatch';
          swatch.style.background = se.series.color;
          rowEl.appendChild(swatch);
          rowEl.appendChild(document.createTextNode(se.series.name));
          const val = document.createElement('span');
          val.className = 'tt-val';
          val.textContent = formatValue(se.series.values[yr]);
          rowEl.appendChild(val);
          tooltipEl.appendChild(rowEl);
        });
        tooltipEl.style.display = 'block';
        tooltipEl.style.left = Math.min(W - 220, Math.max(0, x(i) - 60)) / W * 100 + '%';
        tooltipEl.style.top = '8px';
      });
      hit.addEventListener('mouseleave', () => {
        crosshair.style.display = 'none';
        tooltipEl.style.display = 'none';
      });
      svgEl.appendChild(hit);
    });
    svgEl.appendChild(crosshair);
  };

  // A "Show top N" number input, same URL/sessionStorage-persisted pattern
  // as renderLimitControl/renderMinPapersControl above -- how many series a
  // timeline chart draws at once. Kept separate from renderLimitControl
  // (which caps table ROWS, a much larger and page-scoped number) because a
  // chart with more than ~20 lines stops being readable regardless of how
  // many rows the table below it shows.
  window.renderTopNControl = function (container, storageKey, opts) {
    opts = opts || {};
    const min = opts.min || 1, max = opts.max || 30;
    const defaultN = opts.default || 10;
    // sessionStorage can throw (private-browsing storage lockdowns, or this
    // running inside the qa_smoke_test.js sandbox, which has no Storage
    // implementation at all) -- same defensive pattern already used for the
    // legend show/hide state below, so a blocked/missing sessionStorage
    // degrades to "always the default N" instead of crashing the page.
    let stored = null;
    try { stored = sessionStorage.getItem(storageKey); } catch (e) { /* ignore */ }
    let current = parseInt(stored, 10);
    if (!current || current < min || current > max) current = defaultN;
    container.innerHTML = '';
    const row = document.createElement('div');
    row.className = 'limit-row topn-row';
    row.append('Show top ');
    const input = document.createElement('input');
    input.type = 'number';
    input.min = String(min);
    input.max = String(max);
    input.value = String(current);
    input.setAttribute('aria-label', 'Number of lines to show in the chart');
    input.style.cssText = 'width:56px;background:var(--panel2);color:var(--text);border:1px solid var(--border);border-radius:6px;padding:4px 6px;font-size:0.95em;';
    input.addEventListener('change', () => {
      let n = parseInt(input.value, 10);
      if (!n || n < min) n = min;
      if (n > max) n = max;
      input.value = String(n);
      try { sessionStorage.setItem(storageKey, String(n)); } catch (e) { /* ignore */ }
      if (opts.onChange) opts.onChange(n);
    });
    row.appendChild(input);
    row.append(' over time');
    container.appendChild(row);
    return current;
  };

  // Groups papers by an arbitrary dimension (institutions/venues/countries/
  // category/...) and draws the top-N groups (by paper count) as a shared
  // line chart, with a legend that persists its own show/hide toggles. The
  // Top-N control itself lives in the page's SEARCH filter bar (opts.topN on
  // renderFilterBar), not here -- this used to render its own standalone
  // control via renderTopNControl, disconnected from every other control on
  // the page (flagged in review, see renderFilterBar's opts.topN comment). Returns
  // `draw` so the caller wires the filter bar's topN.onChange straight to it.
  window.renderDimensionTimeline = function (opts) {
    const { papers, dimensionFn, labelFor, elIds, rankedNames } = opts;
    const label = labelFor || (v => v);

    const byGroup = {};
    const eligibleNames = rankedNames ? new Set(rankedNames) : null;
    papers.forEach(p => {
      if (!p.year) return;
      const vals = new Set(dimensionFn(p) || []);
      vals.forEach(v => {
        if (!v) return;
        // Restricted to the same min-papers-filtered set the list/cards
        // below use, when the caller passes one.
        if (eligibleNames && !eligibleNames.has(v)) return;
        (byGroup[v] = byGroup[v] || []).push(p);
      });
    });
    // Trend lines stop at the last COMPLETE year. The newest year in the
    // corpus is always still being collected, and plotting it alongside
    // finished years drew a cliff at the right-hand edge of every chart that
    // is an artifact of the collection date, not a real decline -- while the
    // Insights page, which already excluded it, disagreed with these charts
    // about the same year. Counts and tables still include it; only the
    // trend lines stop short. See corpus_stats.partial_year in aggregate.py.
    const allYears = [...new Set(papers.map(p => p.year).filter(Boolean))]
      .filter(y => y !== window.PARTIAL_YEAR).sort();
    // Denominator for the optional "normalize by total papers that year"
    // toggle: papers per year that actually HAVE a value for this dimension,
    // not every paper in the filtered set.
    //
    // This was a real and badly misleading bug. Author affiliations are only
    // resolved for about a third of the corpus, so counting every paper in
    // the denominator while the numerator can only ever count papers with a
    // known country/institution deflated every line by ~3x -- and, far worse,
    // by a factor that itself changes year to year (recent arXiv-backed
    // papers have much better affiliation coverage than 2013 ITSC papers).
    // The "% of that year's papers" trend was therefore substantially a
    // picture of this site's own crawl coverage rather than of the research.
    // On Countries the toggle is on by default, so that was the default view.
    //
    // Dividing by papers with a known value instead makes the shares answer
    // the question a reader actually reads them as ("of the papers we can
    // attribute, what share is China's?") and makes them sum to ~100% across
    // groups. Papers can carry several values for a dimension (a paper with
    // authors in two countries counts once for each), so the shares can still
    // exceed 100% in total -- that is inherent to the dimension, not to
    // coverage. Callers pass `coverageNote` to state the caveat on the page.
    const totalByYear = {};
    papers.forEach(p => {
      if (!p.year) return;
      const vals = (dimensionFn(p) || []).filter(Boolean);
      if (vals.length) totalByYear[p.year] = (totalByYear[p.year] || 0) + 1;
    });

    const normalizeCheckbox = elIds.normalize ? document.getElementById(elIds.normalize) : null;
    // The normalize toggle changes what the chart is showing (counts vs
    // shares), so it belongs in the URL alongside every other control that
    // does -- otherwise "Copy link" hands someone a link that reopens on a
    // different chart than the one being talked about. Written with
    // replaceState so toggling doesn't push history entries, matching how
    // Prev/Next and the size control already behave.
    if (normalizeCheckbox) {
      const params = new URLSearchParams(location.search);
      const fromUrl = params.get('norm');
      if (fromUrl === '1') normalizeCheckbox.checked = true;
      else if (fromUrl === '0') normalizeCheckbox.checked = false;
      normalizeCheckbox.addEventListener('change', () => {
        const next = new URLSearchParams(location.search);
        // Only recorded when it differs from this page's own default, so a
        // URL stays clean until a reader actually changes something.
        if (normalizeCheckbox.checked === normalizeCheckbox.defaultChecked) next.delete('norm');
        else next.set('norm', normalizeCheckbox.checked ? '1' : '0');
        const qs = next.toString();
        history.replaceState(null, '', qs ? `?${qs}` : location.pathname);
      });
    }

    const legend = document.getElementById(elIds.legend);
    const chart = document.getElementById(elIds.chart);
    const tooltip = document.getElementById(elIds.tooltip);

    // Which series are toggled off, in memory only for this pageview -- NOT
    // persisted (flagged in review: a struck-out legend entry surviving a
    // refresh reads as a stuck/broken toggle, not a remembered preference).
    // Every reload starts with every series visible again.
    const hidden = new Set();

    function draw(topN) {
      // When the caller supplies the list/cards' own ranking (rankedNames,
      // already sorted by whatever metric the page is currently using --
      // avg citations by default on Institutions/Countries), the chart's
      // "top N" means the same N as the list right below it. Falls back to
      // ranking by raw paper count here only when no ranking was supplied.
      // Without this, the chart always ranked by paper count regardless of
      // the list's own sort, so its #1 could silently differ from the
      // list's #1 (reported: Institutions' chart didn't include
      // Google, #1 in the list by average citations, since Google isn't
      // top-10 by raw paper count).
      const topGroups = rankedNames
        ? rankedNames.filter(g => byGroup[g]).slice(0, topN)
        : Object.entries(byGroup).sort((a, b) => b[1].length - a[1].length).slice(0, topN).map(kv => kv[0]);

      legend.innerHTML = '';
      renderLegendToggleAll(legend, hidden, topGroups, () => draw(topN));
      topGroups.forEach((g, i) => {
        const item = document.createElement('div');
        item.className = 'legend-item' + (hidden.has(g) ? ' off' : '');
        renderSwatchLabel(item, TIMELINE_PALETTE[i % TIMELINE_PALETTE.length], `${label(g)} (${byGroup[g].length})`);
        item.addEventListener('click', () => {
          if (hidden.has(g)) hidden.delete(g); else hidden.add(g);
          item.classList.toggle('off');
          drawSeries();
        });
        legend.appendChild(item);
      });

      function drawSeries() {
        const normalize = !!(normalizeCheckbox && normalizeCheckbox.checked);
        const series = topGroups
          .filter(g => !hidden.has(g))
          .map((g, i) => {
            const byYear = {};
            byGroup[g].forEach(p => { byYear[p.year] = (byYear[p.year] || 0) + 1; });
            const values = {};
            allYears.forEach(yr => {
              if (normalize) {
                const total = totalByYear[yr] || 0;
                values[yr] = total && byYear[yr] ? byYear[yr] / total : (byYear[yr] ? 0 : null);
              } else if (opts.skipZeros) {
                // For a dimension whose "0 that year" usually means "didn't
                // publish at all that year" rather than "had a slow year"
                // (a biannual venue like ECCV/ICCV, which simply doesn't run
                // on its off years) -- a plotted 0 reads as a crash-to-zero
                // every other year instead of the gap it actually is.
                values[yr] = byYear[yr] || null;
              } else {
                values[yr] = byYear[yr] || 0;
              }
            });
            return { name: label(g), color: TIMELINE_PALETTE[topGroups.indexOf(g) % TIMELINE_PALETTE.length], values };
          });
        // Wording follows the denominator above, which is "papers that have
        // a value for this dimension that year", not "all papers that year".
        // On Countries/Institutions those differ a lot (affiliations are
        // resolved for only part of the corpus), so the caller states which
        // subset via opts.normalizeUnit rather than every page claiming the
        // generic "of that year's papers" the old denominator implied.
        const unit = opts.normalizeUnit || "that year's papers";
        const fmt = normalize ? (v => `${(v * 100).toFixed(1)}% of ${unit}`) : (v => `${v} paper${v === 1 ? '' : 's'}`);
        const axisFmt = normalize ? (v => `${Math.round(v * 100)}%`) : undefined;
        const yLabel = normalize ? `% of ${unit}` : (opts.yLabel || 'Papers per year');
        lineChart(chart, tooltip, series, allYears, fmt, { formatAxis: axisFmt, yLabel });
      }
      if (normalizeCheckbox) normalizeCheckbox.onchange = drawSeries;
      drawSeries();
    }

    return draw;
  };

  // Every <table> on every page gets auto-wrapped in .table-scroll, not
  // just the ones a page author remembered to wrap by hand -- a table this
  // was missed on (venues.html's, flagged in review: its "Best paper" column
  // straddled the table on a laptop-width viewport) is exactly the failure
  // mode a manual per-page wrapper can't prevent, and neither can a page
  // author remember to do this for every table a FUTURE page adds either.
  // Runs on DOMContentLoaded since filters.js's <script> tag loads before
  // the page's own static <table> markup appears later in the body.
  // Header cells say which way they apply (column or row), for screen readers.
  window.markTableHeaders = function (table) {
    if (!table || !table.querySelectorAll) return;
    table.querySelectorAll('th').forEach(th => {
      if (th.getAttribute('scope')) return;
      const row = th.parentElement;
      const headerRow = (th.closest && th.closest('thead')) ||
        (row && row.children && Array.prototype.every.call(row.children, c => c.tagName === 'TH'));
      th.setAttribute('scope', headerRow ? 'col' : 'row');
    });
  };

  function autoWrapTables() {
    document.querySelectorAll('table').forEach(table => {
      window.markTableHeaders(table);
      if (table.parentElement && table.parentElement.classList.contains('table-scroll')) return;
      const wrap = document.createElement('div');
      wrap.className = 'table-scroll';
      table.parentNode.insertBefore(wrap, table);
      wrap.appendChild(table);
    });
  }
  // Tables whose headers are built after load (compare, insights, the ranked
  // tables) get their scope attributes as they appear. Debounced, so a page
  // that renders thousands of rows only pays for one pass.
  function watchTableHeaders() {
    if (typeof MutationObserver !== 'function') return;
    let timer = null;
    new MutationObserver(() => {
      clearTimeout(timer);
      timer = setTimeout(() => {
        document.querySelectorAll('table').forEach(window.markTableHeaders);
      }, 250);
    }).observe(document.body, { childList: true, subtree: true });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', autoWrapTables);
    document.addEventListener('DOMContentLoaded', watchTableHeaders);
  } else {
    autoWrapTables();
    watchTableHeaders();
  }

  // A floating "back to top" button -- the longest paginated tables here
  // are still 50 rows a page, easy to scroll well past the filter bar
  // controls with no quick way back up short of the Home key. Injected once
  // per page (same as nav.js's reload/report buttons), shown only once the
  // reader has actually scrolled a meaningful distance.
  function initBackToTop() {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'back-to-top-btn';
    btn.title = 'Back to top';
    btn.setAttribute('aria-label', 'Back to top');
    btn.textContent = '↑';
    btn.addEventListener('click', () => window.scrollTo({ top: 0, behavior: 'smooth' }));
    document.body.appendChild(btn);
    window.addEventListener('scroll', () => {
      btn.classList.toggle('show', window.scrollY > 600);
    }, { passive: true });
  }
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initBackToTop);
  } else {
    initBackToTop();
  }

  // A header or cell's title="" attribute (e.g. "Self-citation %", Network's
  // "Centrality", a correlation-matrix cell's exact reading) is invisible on
  // touch devices -- there's no hover to trigger it. Tapping one with an
  // explanation shows it as a toast instead, the same confirmation surface
  // exports already use.
  document.addEventListener('touchend', ev => {
    const cell = ev.target && ev.target.closest && ev.target.closest('th[title], td[title]');
    if (!cell) return;
    showToast(cell.getAttribute('title'));
  }, { passive: true });
})();
