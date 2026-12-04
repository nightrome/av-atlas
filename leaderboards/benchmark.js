// One leaderboard: filters, sortable table, best-over-time chart and a per-method
// detail view. Nothing here is specific to a task: metrics, filters, board-specific
// dropdowns ("facets"), presets and breakdown charts all come from the benchmark's own
// JSON (built from leaderboards/benchmarks.json and leaderboards/facets.json).
(function () {
  'use strict';
  const params = new URLSearchParams(location.search);
  const id = (params.get('id') || '').replace(/[^a-z0-9\-]/gi, '');
  // How many rows the table starts with: the rows that fit on the screen below the table's header (fitPage), between these two.
  const PAGE_MIN = 10, PAGE_MAX = 50, MORE = 25;
  let PAGE = PAGE_MAX;
  const PALETTE = ['#4f46e5', '#0ea5e9', '#16a34a', '#f59e0b', '#ef4444', '#a855f7'];

  let data = null, shownMetrics = {}, sortKey = null, sortDir = -1, shown = PAGE;
  const expanded = new Set();
  const state = { q: '', vopen: new Set(), sel: {}, def: {}, preset: '', variant: '', vmode: 'best', vchosen: new Set(), vseen: new Set() };
  let ranks = new Map();                                            // entry -> rank among the rows the variants setting keeps
  let allEntries = [], inputsShown = true, setupShown = false, caveatShown = false;
  const NARROW = window.matchMedia('(max-width: 640px)');

  const back = window.renderBackLink && renderBackLink();
  if (back) document.getElementById('detail-back-container').appendChild(back);

  // ---- small helpers -----------------------------------------------------------
  function el(tag, props, kids) {
    const e = document.createElement(tag);
    Object.entries(props || {}).forEach(([k, v]) => { if (k === 'text') e.textContent = v; else if (k === 'class') e.className = v; else e.setAttribute(k, v); });
    (kids || []).forEach(c => e.appendChild(typeof c === 'string' ? document.createTextNode(c) : c));
    return e;
  }
  const NS = 'http://www.w3.org/2000/svg';
  function svgEl(parent, tag, attrs, text) {
    const n = document.createElementNS(NS, tag);
    Object.entries(attrs || {}).forEach(([k, v]) => n.setAttribute(k, v));
    if (text != null) n.textContent = text;
    if (parent) parent.appendChild(n);
    return n;
  }
  const safe = u => /^https?:\/\//i.test(u || '') ? u : null;
  function ext(text, href) { const h = safe(href); return h ? el('a', { text, href: h, target: '_blank', rel: 'noopener noreferrer' }) : el('span', { text }); }
  const mdef = mid => data.metrics.find(m => m.id === mid);
  const fmt = (m, v) => v == null ? '–' : v.toFixed(m.decimals == null ? 3 : m.decimals);
  const yearOf = e => e.date ? e.date.slice(0, 4) : '';
  const differs = e => e.flags.some(f => f.code === 'value_mismatch');
  const src = sid => data.sources[sid] || { label: sid };
  const pretty = k => { const t = String(k).replace(/_/g, ' ').replace('construction vehicle', 'constr. vehicle'); return t.charAt(0).toUpperCase() + t.slice(1); };

  // Small inline icons (16 px, drawn in the text colour). The code link shows the GitHub mark for github.com
  // and a </> mark for any other host.
  const GITHUB_MARK = 'M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 8.013 0 0 0 16 8c0-4.42-3.58-8-8-8z';
  function isGithub(url) { try { return /(^|\.)github\.com$/i.test(new URL(url).hostname); } catch (err) { return false; } }
  function icon(kind, outline) {
    const svg = svgEl(null, 'svg', { viewBox: '0 0 16 16', width: 16, height: 16, 'aria-hidden': 'true', focusable: 'false', class: 'ico' });
    if (kind === 'github' && outline) svgEl(svg, 'path', { d: GITHUB_MARK, fill: 'none', stroke: 'currentColor', 'stroke-width': 1.1, 'stroke-linejoin': 'round' });
    else if (kind === 'github') svgEl(svg, 'path', { d: GITHUB_MARK, fill: 'currentColor' });
    else svgEl(svg, 'path', { d: 'M5.5 4 1.5 8l4 4M10.5 4l4 4-4 4M9.3 2.5 6.7 13.5', fill: 'none', stroke: 'currentColor', 'stroke-width': 1.5, 'stroke-linecap': 'round', 'stroke-linejoin': 'round' });
    return svg;
  }
  // The code link of an entry: an icon with a tooltip and an accessible label (null when there is no link).
  function codeLink(url, withText, kind) {
    const h = safe(url);
    if (!h) return null;
    const gh = isGithub(h), info = LBDisplay.codeKindInfo(kind, gh);
    const a = el('a', { class: 'codelink ' + info.cls, href: h, target: '_blank', rel: 'noopener noreferrer', title: info.tip, 'aria-label': info.tip });
    a.appendChild(icon(gh ? 'github' : 'code', kind === 'community'));
    if (withText) a.appendChild(document.createTextNode(info.text));
    return a;
  }

  // The code column: the repository shown for the entry and, when more were found, a "+n" that lists them with what each is.
  const KIND_TEXT = { official: 'Official', unclear: 'Not confirmed', community: 'Community' };
  function codeCell(e) {
    const td = el('td', { class: 'ctr' });
    const main = codeLink(e.code_url, false, e.code_kind);
    if (main) td.appendChild(main);
    const others = e.other_code || [];
    if (main && others.length) {
      const box = el('div', { class: 'more-list' });
      others.forEach(r => {
        const a = codeLink(r.url, true, r.kind);
        if (!a) return;
        a.lastChild.textContent = r.url.replace(/^https?:\/\/(www\.)?github\.com\//i, '');
        box.appendChild(el('div', { class: 'more-row' }, [a, el('small', { text: (KIND_TEXT[r.kind] || '') + (r.stars ? ' \u00b7 \u2605 ' + r.stars : '') })]));
      });
      const det = el('details', { class: 'more-code' }, [el('summary', { text: '+' + others.length, title: 'Other repositories found for this paper' }), box]);
      // the table sits in a scrolling box that cuts off what hangs out of it: near its bottom edge the list opens upward
      det.addEventListener('toggle', () => {
        box.classList.remove('up');
        if (!det.open) return;
        const wrap = det.closest('.table-wrap, .table-scroll');
        if (wrap && box.getBoundingClientRect().bottom > wrap.getBoundingClientRect().bottom) box.classList.add('up');
      });
      td.appendChild(det);
    }
    return td;
  }

  // A method or paper name as shown on the page: the short form, the full text kept in the tooltip.
  const D = LBDisplay;
  function nameNode(tag, text, cls, extraTip) {
    const short = D.shortName(text);
    const tip = [short !== text ? text : '', extraTip || ''].filter(Boolean).join('\n');
    const n = tag === 'a' ? el('a', { text: short }) : el('span', { text: short });
    if (cls) n.className = cls;
    if (tip) n.title = tip;
    return n;
  }

  function mark(sid) {
    const s = src(sid);
    const tip = s.label + (s.short ? ' · ' + s.short : '') + (s.licence_note ? '\n' + s.licence_note : '');
    if (s.logo) { const w = el('span', { class: 'mark img', title: tip }); w.appendChild(el('img', { src: s.logo, alt: s.label })); return w; }
    const m = s.mark || { text: (s.label || '?').slice(0, 2), color: '#64748b' };
    const e = el('span', { class: 'mark', text: m.text, title: tip });
    e.style.background = m.color;
    return e;
  }
  // The badge of a source in a row is the link to the page that row comes from: the paper for a result read from a paper (Pa),
  // the leaderboard or aggregator page otherwise. The paper's title is in the tooltip; there is no column for the paper.
  function sourceUrl(sid, e) {
    const s = (e.sources || []).find(x => x.id === sid);
    let u = sid === 'paper' && e.paper_url ? e.paper_url : (s && s.value_url) || '';
    if (u.charAt(0) === '/') u = String(src(sid).site || '').replace(/\/+$/, '') + u;       // a path on the source's own site (Papers with Code)
    return safe(u);
  }
  function sourceMark(sid, e) {
    const m = mark(sid), href = sourceUrl(sid, e);
    if (!href) return m;
    const tip = sid === 'paper' ? 'Open the paper' + (e.paper_title ? ': ' + e.paper_title : '') : 'Open this result on ' + (src(sid).label || sid);
    m.title += '\n' + tip;
    const a = el('a', { class: 'paperlink', href, target: '_blank', rel: 'noopener noreferrer', 'aria-label': tip });
    a.appendChild(m);
    return a;
  }

  // ---- filters: every filter is a set of atoms; an entry passes when all its atoms are ticked
  const FILTERS = {
    split: { label: 'Split', order: ['test', 'val', 'unknown'], names: { test: 'Test', val: 'Val', unknown: 'Not stated' },
      tips: { test: 'Results on the test set', val: 'Validation set, usually reported by the authors', unknown: 'No source says which split these numbers are for' },
      atoms: e => [e.split] },
    code: { label: 'Code', order: ['official', 'unclear', 'community', 'no'],
      names: { official: 'Official code', unclear: 'Code, author not confirmed', community: 'Community code', no: 'No code' },
      tips: { official: 'The paper links it, or the repository says it is the authors’ code', unclear: 'About the paper, but nothing says who wrote it',
        community: 'A reimplementation or fork by someone else', no: 'No code link found' },
      atoms: e => [LBDisplay.codeAtom(e)] },
    checked: { label: 'Checked', order: ['corroborated', 'listed', 'single'],
      names: { corroborated: 'Matches other sources', listed: 'On a leaderboard page', single: 'Read from one paper' },
      tips: { corroborated: 'Two sources agree, or the other rows of its table match numbers that other papers or sources print',
        listed: 'A leaderboard page or Papers with Code lists it; no paper reading confirms it', single: 'One reading of one paper; nothing else confirms it' },
      atoms: e => [e.checked || 'single'] },
    modality: { label: 'Inputs', order: ['camera', 'lidar', 'radar', 'unknown'], names: { camera: 'Camera', lidar: 'LiDAR', radar: 'Radar', unknown: 'Not stated' },
      atoms: e => (e.modality && e.modality.length ? e.modality : ['unknown']) },
    external_data: { label: 'External', order: ['no', 'yes', 'unknown'], names: { no: 'None used', yes: 'Used', unknown: 'Not stated' },
      atoms: e => [e.external_data === true ? 'yes' : e.external_data === false ? 'no' : 'unknown'] },
    map_data: { label: 'Map', order: ['no', 'yes', 'unknown'], names: { no: 'None used', yes: 'Used', unknown: 'Not stated' },
      atoms: e => [e.map_data === true ? 'yes' : e.map_data === false ? 'no' : 'unknown'] },
    year: { label: 'Year', order: null, names: { unknown: 'Not stated' }, atoms: e => [yearOf(e) || 'unknown'] },
    paper: { label: 'Paper', order: ['linked', 'none'], names: { linked: 'Paper linked', none: 'No paper' },
      atoms: e => [(e.paper_url || e.atlas_title) ? 'linked' : 'none'] },
    // These start with everything ticked (only submissions that name neither a paper nor code are left out): untick an option to leave those rows out.
    traceable: { label: 'Paper or code', order: ['yes', 'bare'], names: { yes: 'Has a paper or code', bare: 'No paper and no code' }, hiddenByDefault: ['bare'],
      tips: { yes: 'The submission links a paper or code, or one was found',
        bare: 'Nothing is linked and nothing was found, so there is nothing to check the result against; not listed until ticked' },
      atoms: e => [(e.paper_url || e.atlas_title || e.arxiv_id || e.code_url) ? 'yes' : 'bare'] },
    agreement: { label: 'Sources', order: ['agree', 'differ'], names: { agree: 'Sources agree', differ: 'Sources differ' },
      tips: { agree: 'Every source that reports the method gives the same numbers, or only one source does',
        differ: 'Sources report different numbers for at least one metric (marked ⚠ in the table)' },
      atoms: e => [differs(e) ? 'differ' : 'agree'] },
    listing: { label: 'Leaderboard', order: ['listed', 'paper'], names: { listed: 'On the leaderboard', paper: 'Paper only' },
      tips: { listed: 'A row of the official leaderboard (or a result from a split it does not cover)',
        paper: 'A test result printed in a paper; the official leaderboard has no submission with this name' },
      atoms: e => [notOnList(e) ? 'paper' : 'listed'] },
  };
  // A board has an official list when one of its sources is an official leaderboard that carries test results.
  let officialIds = new Set(), hasOfficialTest = false;
  const notOnList = e => hasOfficialTest && e.split === 'test' && !(e.sources || []).some(s => officialIds.has(s.id));
  const extraFilters = () => ['traceable', 'agreement'].concat(hasOfficialTest ? ['listing'] : []);

  // Board-specific dropdowns: the board's JSON defines them and its entries carry tags (see facets.js).
  function registerFacets() {
    Object.keys(data.facets || {}).forEach(fid => { if (!FILTERS[fid]) FILTERS[fid] = LBFacets.facetFilter(fid, data.facets[fid]); });
  }
  const activeFilters = () => LBFacets.activeFilterIds((data.filters || []).concat(extraFilters()), FILTERS);
  const allAtoms = fid => LBFacets.atomList(FILTERS[fid], data.entries);
  function resetFilters() {
    activeFilters().forEach(fid => {
      const atoms = allAtoms(fid);
      state.sel[fid] = new Set(fid === 'split' ? [defaultSplit(atoms)] : LBFacets.defaultAtoms(FILTERS[fid], atoms));
      state.def[fid] = new Set(state.sel[fid]);
    });
  }
  function defaultSplit(atoms) {
    const c = splitCounts();
    return c[data.default_split] ? data.default_split : atoms.slice().sort((a, b) => (c[b] || 0) - (c[a] || 0))[0];
  }

  function passes(e) {
    for (const fid of activeFilters()) {
      const sel = state.sel[fid];
      if (!FILTERS[fid].atoms(e).every(a => sel.has(a))) return false;
    }
    if (state.q && !((e.method || '') + ' ' + (e.setup || '') + ' ' + (e.paper_title || '')).toLowerCase().includes(state.q)) return false;
    return true;
  }

  // Filters that belong together share one menu, a section each. Protocol: what the result used besides the benchmark's own
  // training data and the current frame. Evidence: where a result comes from and how well it is backed.
  const GROUPS = [
    { id: 'protocol', label: 'Protocol', tip: 'What the result used: external or map data, test-time tricks, future frames, ground-truth inputs',
      members: ['external_data', 'map_data', 'test_time', 'future_frames', 'privileged', 'extra_data'] },
    { id: 'evidence', label: 'Evidence', tip: 'Paper, code and how well a result is backed',
      members: ['traceable', 'paper', 'code', 'checked', 'agreement', 'listing'] },
  ];
  function filterSection(fid, atoms, withHead) {
    const f = FILTERS[fid];
    const sec = el('div', { class: 'sect', 'data-section': fid });
    const all = el('div', { class: 'all' }, withHead ? [el('b', { class: 'shead', text: f.label })] : []);
    const link = (text, title, fn) => { const a = el('a', { text, title: title || '' }); a.onclick = fn; all.appendChild(a); };
    link('All', '', () => { state.sel[fid] = new Set(atoms); afterFilter(); });
    link('None', '', () => { state.sel[fid] = new Set(); afterFilter(); });
    if ((f.hiddenByDefault || []).length) link('Default', 'What is listed before anything is changed', () => { state.sel[fid] = new Set(state.def[fid]); afterFilter(); });
    sec.appendChild(all);
    if (f.note) sec.appendChild(el('div', { class: 'note', text: f.note }));
    atoms.forEach(a => {
      const cb = el('input', { type: 'checkbox' });
      cb.checked = state.sel[fid].has(a);
      cb.onchange = () => { cb.checked ? state.sel[fid].add(a) : state.sel[fid].delete(a); afterFilter(true); };
      const count = el('small', { 'data-count': fid + ':' + a, text: '' });
      sec.appendChild(el('label', { title: (f.tips || {})[a] || '' }, [cb, f.names[a] || a, count]));
    });
    return sec;
  }
  function buildFilterMenus() {
    const box = document.getElementById('filter-menus');
    box.textContent = '';
    const offered = activeFilters().filter(fid => allAtoms(fid).length >= 2);                       // nothing to choose otherwise
    const inGroup = fid => GROUPS.some(g => g.members.indexOf(fid) >= 0);
    offered.filter(fid => !inGroup(fid)).forEach(fid => {
      const f = FILTERS[fid];
      const menu = el('div', { class: 'menu', 'data-filter': fid });
      const btn = dropButton(f.label, 'pop-' + fid, f.note);
      const pop = el('div', { class: 'pop', id: 'pop-' + fid });
      btn.onclick = ev => { ev.stopPropagation(); togglePop(btn, pop); };
      pop.appendChild(filterSection(fid, allAtoms(fid), false));
      menu.appendChild(btn); menu.appendChild(pop);
      box.appendChild(menu);
    });
    GROUPS.forEach(g => {
      const members = g.members.filter(fid => offered.indexOf(fid) >= 0);
      if (!members.length) return;
      const menu = el('div', { class: 'menu', 'data-filter': g.id, 'data-members': members.join(' ') });
      const btn = dropButton(g.label, 'pop-' + g.id, g.tip);
      const pop = el('div', { class: 'pop group', id: 'pop-' + g.id });
      btn.onclick = ev => { ev.stopPropagation(); togglePop(btn, pop); };
      pop.addEventListener('click', ev => ev.stopPropagation());
      members.forEach(fid => pop.appendChild(filterSection(fid, allAtoms(fid), true)));
      menu.appendChild(btn); menu.appendChild(pop);
      box.appendChild(menu);
    });
    refreshMenuState();
  }

  function afterFilter(keepOpen) {
    state.preset = '';
    document.getElementById('preset').value = '';
    shown = PAGE;
    if (!keepOpen) buildFilterMenus();
    if (state.vmode === 'manual') { addUnseen(); buildVariantMenu(); }           // the list follows the chosen splits
    computeRanks();
    writeUrlState();
    render();
  }

  function refreshMenuState() {
    // counts per option within the chosen split, and a highlight when a filter narrows the list
    const inSplit = data.entries.filter(e => state.sel.split.has(e.split));
    activeFilters().forEach(fid => {
      const sec = document.querySelector('[data-section="' + fid + '"]');
      if (!sec) return;
      allAtoms(fid).forEach(a => {
        const c = sec.querySelector('[data-count="' + fid + ':' + a + '"]');
        if (c) c.textContent = String((fid === 'split' ? data.entries : inSplit).filter(e => FILTERS[fid].atoms(e).includes(a)).length);
      });
    });
    document.querySelectorAll('#filter-menus .menu').forEach(menu => {
      const ids = menu.getAttribute('data-members') ? menu.getAttribute('data-members').split(' ') : [menu.getAttribute('data-filter')];
      menu.querySelector('.btn').classList.toggle('on', ids.some(fid => state.sel[fid] && !sameSet(state.sel[fid], state.def[fid])));
    });
  }

  const sameSet = (a, b) => a.size === b.size && Array.from(a).every(x => b.has(x));

  // A dropdown button: label plus the shared chevron (drawn by CSS), announced as a menu button.
  function dropButton(label, popId, tip) {
    const b = el('button', { class: 'btn drop', type: 'button', 'aria-haspopup': 'true', 'aria-expanded': 'false', 'aria-controls': popId }, [el('span', { class: 'lbl', text: label })]);
    if (tip) b.title = tip;
    return b;
  }
  const popButton = p => p.parentNode.querySelector('[aria-haspopup]');
  function closePops(except) {
    document.querySelectorAll('.pop.open').forEach(p => {
      if (p === except) return;
      p.classList.remove('open');
      const b = popButton(p); if (b) b.setAttribute('aria-expanded', 'false');
    });
  }
  function togglePop(btn, pop) {
    const open = !pop.classList.contains('open');
    closePops(open ? pop : null);
    pop.classList.toggle('open', open);
    btn.setAttribute('aria-expanded', open ? 'true' : 'false');
  }

  // ---- filter state in the page address (?id=...&supervision=unsupervised&year=2025,2024) -----------
  // Only what differs from the defaults is written, so a plain board link stays plain.
  function readUrlState() {
    if (params.get('variants') === 'all') state.vmode = 'all';
    const track = params.get('track');
    if (track && (data.presets || []).some(p => p.id === track)) applyPreset(track);
    activeFilters().forEach(fid => {
      if (!params.has(fid)) return;
      const sel = LBFacets.decodeSelection(params.get(fid), allAtoms(fid));
      if (sel) state.sel[fid] = sel;
    });
  }
  function writeUrlState() {
    const q = new URLSearchParams(); q.set('id', id);
    if (state.preset) q.set('track', state.preset);
    if (state.variant && state.variant !== data.default_variant) q.set('variant', state.variant);
    if (state.vmode === 'all') q.set('variants', 'all');
    activeFilters().forEach(fid => { if (!sameSet(state.sel[fid], state.def[fid])) q.set(fid, LBFacets.encodeSelection(state.sel[fid], allAtoms(fid))); });
    try { history.replaceState(null, '', location.pathname + '?' + q.toString().replace(/%2C/g, ',')); } catch (err) { /* no history in this context */ }
  }

  function buildPresets() {
    const sel = document.getElementById('preset');
    const presets = data.presets || [];
    if (!presets.length) return;
    document.getElementById('preset-wrap').style.display = '';
    sel.textContent = '';
    sel.appendChild(el('option', { value: '', text: 'Track' }));
    presets.forEach(p => { const o = el('option', { value: p.id, text: p.label, title: p.note || '' }); sel.appendChild(o); });
    sel.onchange = () => {
      applyPreset(sel.value);
      shown = PAGE;
      buildFilterMenus();
      writeUrlState();
      render();
    };
  }

  // A track preset: back to the default filters, then the preset's own choices on top.
  function applyPreset(pid) {
    const p = (data.presets || []).find(x => x.id === pid);
    resetFilters();
    if (p) Object.entries(p.filters || {}).forEach(([fid, atoms]) => { if (state.sel[fid]) state.sel[fid] = new Set(atoms); });
    state.preset = p ? p.id : '';
    document.getElementById('preset').value = state.preset;
  }

  // ---- load ----------------------------------------------------------------------
  fetch('data/' + encodeURIComponent(id) + '.json').then(r => { if (!r.ok) throw 0; return r.json(); }).then(init).catch(() => {
    document.getElementById('title').textContent = 'Leaderboard not found';
  });

  function splitCounts() { return data.entries.reduce((a, e) => (a[e.split] = (a[e.split] || 0) + 1, a), {}); }

  function init(d) {
    data = d;
    document.title = 'AV Atlas: ' + d.dataset + ' ' + d.task + ' leaderboard';
    if (window.setDetailPageMeta) setDetailPageMeta(d.dataset + ' ' + d.task + ' leaderboard', 'Results for ' + d.task + ' on ' + d.dataset + '.');
    document.getElementById('title').textContent = d.dataset + ' · ' + d.task;
    allEntries = d.entries;
    officialIds = new Set(Object.keys(d.sources || {}).filter(s => d.sources[s].kind === 'official'));
    hasOfficialTest = allEntries.some(e => e.split === 'test' && (e.sources || []).some(s => officialIds.has(s.id)));      // the Official list filter and its caveat
    setupShown = D.setupInformative(allEntries);                      // a Variant column only where some method has a setup
    inputsShown = D.inputsInformative(allEntries);                  // the column and its filter only where the methods differ in inputs
    if (d.variants && d.variants.length > 1) {                        // a board of several subsets (NAVSIM v2 navtest, navhard)
      const asked = params.get('variant');
      state.variant = d.variants.some(v => v.id === asked) ? asked : d.default_variant;
      data.entries = allEntries.filter(e => e.variant === state.variant);
      buildVariantSwitch();
    }
    const mk = D.datasetMark(d.family || d.dataset), mkEl = document.getElementById('mark');
    mkEl.textContent = mk.text; mkEl.style.setProperty('--h', mk.hue);
    const desc = document.getElementById('desc');
    desc.textContent = d.description || '';
    // under the description: the official homepage of the dataset or benchmark and the paper that introduces it
    const links = (d.links || []).filter(l => safe(l.url));
    if (links.length) {
      const box = el('span', { class: 'lb-links' });
      links.forEach((l, i) => {
        if (i) box.appendChild(document.createTextNode(' · '));
        const a = ext(l.label, l.url);
        a.title = l.label === 'Paper' && l.title ? l.title : 'Official homepage';
        box.appendChild(a);
      });
      desc.appendChild(document.createTextNode(' '));
      desc.appendChild(box);
    }
    if (d.revealed === false && !d.hidden) {                          // too few papers to be listed: reachable by its address only, and not for search engines
      const robots = document.createElement('meta');
      robots.name = 'robots'; robots.content = 'noindex'; document.head.appendChild(robots);
    }
    const first = d.default_metrics && d.default_metrics.length ? d.default_metrics : d.metrics.slice(0, 2).map(m => m.id);
    d.metrics.forEach(m => { shownMetrics[m.id] = first.indexOf(m.id) >= 0; });
    sortKey = d.default_sort; sortDir = mdef(sortKey).direction === 'higher' ? -1 : 1;
    registerFacets();
    resetFilters();
    const marks = document.getElementById('marks');
    Object.keys(d.sources).forEach(sid => marks.appendChild(mark(sid)));
    buildPresets(); readUrlState(); buildFilterMenus(); buildMetricMenu(); buildVariantMenu(); computeRanks(); wire(); render();
    fitPage();
  }

  // On a screen of a usual size a board starts with the rows that fit below the table's header, so it is seen at once without
  // scrolling; "Show more" adds the rest. A small screen still starts with PAGE_MIN rows.
  function fitPage() {
    const head = document.querySelector('#lb thead'), row = document.querySelector('#lb tbody tr.row');
    if (!head || !row || !head.getBoundingClientRect || !window.innerHeight) return;
    const rowHeight = row.getBoundingClientRect().height, top = head.getBoundingClientRect().bottom + (window.scrollY || 0);
    const fit = Math.floor((window.innerHeight - top - 70) / rowHeight);            // 70: the button under the table
    if (!isFinite(fit)) return;
    PAGE = Math.max(PAGE_MIN, Math.min(PAGE_MAX, fit));
    shown = PAGE;
    render();
  }

  function buildMetricMenu() {
    const pop = document.getElementById('metrics-pop');
    pop.textContent = '';
    let group = null;
    data.metrics.forEach(m => {
      if (m.group && m.group !== group) pop.appendChild(el('div', { class: 'grp', text: m.group }));
      group = m.group || group;
      const cb = el('input', { type: 'checkbox' });
      cb.checked = m.id === data.primary_metric || !!shownMetrics[m.id];
      cb.disabled = m.id === data.primary_metric;
      cb.onchange = () => { shownMetrics[m.id] = cb.checked; render(); };
      pop.appendChild(el('label', { title: m.name + ' (' + (m.direction === 'higher' ? 'higher' : 'lower') + ' is better)' }, [cb, m.label, el('small', { text: m.direction === 'higher' ? '↑' : '↓' })]));
    });
  }

  function wire() {
    document.getElementById('f-search').addEventListener('input', ev => { state.q = ev.target.value.trim().toLowerCase(); shown = PAGE; render(); });
    const pop = document.getElementById('metrics-pop'), mb = document.getElementById('metrics-btn');
    mb.onclick = ev => { ev.stopPropagation(); togglePop(mb, pop); };
    document.addEventListener('click', ev => {
      if (!ev.target.closest('.pop')) closePops(null);
      document.querySelectorAll('details.more-code[open]').forEach(d => { if (!d.contains(ev.target)) d.removeAttribute('open'); });
    });
    document.addEventListener('keydown', ev => {
      if (ev.key !== 'Escape') return;
      const open = document.querySelector('.pop.open'); if (!open) return;
      const b = popButton(open); closePops(null); if (b) b.focus();
    });
    const vp = document.getElementById('variants-pop'), vb = document.getElementById('variants-btn');
    vb.onclick = ev => { ev.stopPropagation(); togglePop(vb, vp); };
    vp.addEventListener('click', ev => ev.stopPropagation());          // a click that rebuilds the panel must not close it
    document.getElementById('more').onclick = () => { shown += MORE; render(); };
    document.getElementById('reset').onclick = resetAll;
    if (NARROW.addEventListener) NARROW.addEventListener('change', render);        // a phone turned around: draw again
    const ft = document.getElementById('filters-toggle'), bar = document.getElementById('bar');
    ft.onclick = () => { const open = !bar.classList.contains('open'); bar.classList.toggle('open', open); ft.setAttribute('aria-expanded', open ? 'true' : 'false'); };
    const dp = document.getElementById('dl-pop'), db = document.getElementById('dl-btn');
    db.onclick = ev => { ev.stopPropagation(); togglePop(db, dp); };
    document.getElementById('dl-json').onclick = ev => { ev.preventDefault(); closePops(null); download('json'); };
    document.getElementById('dl-csv').onclick = ev => { ev.preventDefault(); closePops(null); download('csv'); };
  }

  function sorted(rows) {
    const get = e => sortKey === 'method' ? (e.method || '').toLowerCase() : sortKey === 'setup' ? (e.setup || '').toLowerCase() : sortKey === 'paper' ? (e.paper_title || '').toLowerCase() : sortKey === 'date' ? (e.date || '') : sortKey === 'rank' ? rankOf(e) : (e.values[sortKey] ? e.values[sortKey].v : null);
    return rows.slice().sort((a, b) => { const x = get(a), y = get(b); if (x == null && y == null) return 0; if (x == null) return 1; if (y == null) return -1; return (x < y ? -1 : x > y ? 1 : 0) * sortDir; });
  }

  // ---- table ---------------------------------------------------------------------
  function render() {
    refreshMenuState();
    const rows = shownRows();
    // in Best mode a method with other variants has a "+n": its other rows open right under it
    const groups = state.vmode === 'best' ? D.variantGroups(data.entries.filter(passes)) : new Map();
    const display = [], subRows = new Set();
    rows.forEach(e => {
      display.push(e);
      const g = groups.get(D.methodKey(e));
      if (g && g.length > 1 && state.vopen.has(D.methodKey(e))) g.filter(x => x !== e).sort(byPrimary(pmDef())).forEach(x => { subRows.add(x); display.push(x); });
    });
    caveatShown = display.some(e => caveats(e).length);
    summary(rows);
    const cols = data.metrics.filter(m => m.id === data.primary_metric || shownMetrics[m.id]);
    head(cols);
    const body = document.querySelector('#lb tbody'); body.textContent = '';
    // Bold = the best value of the column among the methods listed (by the metric's direction, compared as
    // displayed, so equal-looking values are all bold).
    const best = {};
    cols.forEach(m => { best[m.id] = D.bestValue(rows.map(e => e.values[m.id] && e.values[m.id].v), m.direction, m.decimals); });
    display.slice(0, shown).forEach(e => {
      const sub = subRows.has(e);
      const tr = el('tr', { class: 'row' + (sub ? ' subrow' : '') });
      tr.appendChild(el('td', { class: 'num muted', text: !sub && rankOf(e) != null ? String(rankOf(e)) : '' }));
      const mt = el('td', { class: 'method' });
      // the paper and the row it comes from are in the tooltip and in the opened row, not under the name
      const where = [e.paper_title, D.splitVariant(e.method).variant].filter(Boolean).join('\n');
      const nm = e.atlas_title ? nameNode('a', e.method, 'name', [where, 'Open the paper in AV Atlas'].filter(Boolean).join('\n')) : nameNode('span', e.method, 'name', where);
      if (e.atlas_title) nm.href = '../paper.html?title=' + encodeURIComponent(e.atlas_title);
      mt.appendChild(nm);
      const mg = sub ? null : groups.get(D.methodKey(e)), more = mg ? mg.length - 1 : 0;     // the other variants of this method that pass the filters
      if (more > 0) {
        const open = state.vopen.has(D.methodKey(e));
        const pill = el('a', { class: 'morevar' + (open ? ' open' : ''), text: (open ? '\u2212' : '+') + more,
          title: open ? 'Hide the other variants' : more + ' more variant' + (more > 1 ? 's' : '') + ' of this method. Click to show them under this row.' });
        pill.onclick = ev => { ev.stopPropagation(); open ? state.vopen.delete(D.methodKey(e)) : state.vopen.add(D.methodKey(e)); render(); };
        mt.appendChild(pill);
      }
      if (setupShown && e.setup) mt.appendChild(el('span', { class: 'setup-inline', text: e.setup }));
      if (caveatShown && caveats(e).length) mt.appendChild(el('span', { class: 'caveat-inline', text: caveats(e).map(c => c.text).join(' · ') }));     // a phone has no column for it

      tr.appendChild(mt);
      if (setupShown) tr.appendChild(el('td', { class: 'c-setup', text: e.setup || '', title: e.setup || '' }));
      if (caveatShown) tr.appendChild(commentCell(e));
      if (inputsShown) tr.appendChild(el('td', { class: 'c-inputs', text: (e.modality || []).map(x => FILTERS.modality.names[x] || x).join(' + ') || '–' }));
      tr.appendChild(el('td', { class: 'c-date', text: e.date || '', title: dateTip(e) }));
      cols.forEach(m => {
        const v = e.values[m.id];
        const isBest = !!v && D.isBest(v.v, best[m.id], m.decimals);
        const td = el('td', { class: 'num' + (isBest ? ' best' : ''), text: v ? fmt(m, v.v) : '–' });
        const tips = [isBest ? 'Best in this column' : '', v && !v.agree ? 'Sources report different values for this metric' : ''].filter(Boolean);
        if (tips.length) td.title = tips.join('\n');
        tr.appendChild(td);
      });
      tr.appendChild(codeCell(e));
      const st = el('td'); if (differs(e)) st.appendChild(el('span', { class: 'warn', text: '⚠', title: e.flags.filter(f => f.code === 'value_mismatch').map(f => f.text).join('\n') }));
      tr.appendChild(st);
      const sm = el('td', { class: 'c-source' }); e.sources.forEach(s => sm.appendChild(sourceMark(s.id, e))); tr.appendChild(sm);
      const key = [e.method, e.setup || '', e.table || '', e.row || '', e.split, e.date || ''].join('|');
      tr.onclick = ev => { if (ev.target.closest('a, details')) return; expanded.has(key) ? expanded.delete(key) : expanded.add(key); render(); };
      body.appendChild(tr);
      if (expanded.has(key)) body.appendChild(detail(e, (inputsShown ? 7 : 6) + (setupShown ? 1 : 0) + (caveatShown ? 1 : 0) + cols.length));
    });
    document.getElementById('empty').style.display = rows.length ? 'none' : '';
    const moreBtn = document.getElementById('more');
    moreBtn.style.display = display.length > shown ? '' : 'none';
    moreBtn.textContent = 'Show more (' + (display.length - shown) + ')';
    chart(rows);
  }

  // ---- the line under the title and the reset control -----------------------------------------
  // How many filter groups differ from their defaults (a search and the variants setting count too).
  function filtersChanged() {
    return activeFilters().filter(fid => !sameSet(state.sel[fid], state.def[fid])).length + (state.q ? 1 : 0) + (state.vmode !== 'best' ? 1 : 0);
  }
  // "200 methods · best NDS 0.788 (MV2DFusion-e) · latest Oct 2026"; with filters: "Showing 37 of 200 methods ...".
  function summary(rows) {
    const unit = state.vmode === 'best' ? 'methods' : 'rows';
    const total = D.pickVariants(data.entries.filter(e => state.sel.split.has(e.split)), state.vmode, state.vchosen, pmDef()).length;      // everything in the chosen splits
    const others = filtersChanged() - (state.vmode !== 'best' ? 1 : 0);
    const methodsNote = state.vmode === 'best' ? '' : ' of ' + D.variantGroups(rows).size.toLocaleString('en-US') + ' methods';
    const n = others > 0 ? 'Showing ' + rows.length.toLocaleString('en-US') + ' of ' + total.toLocaleString('en-US') + ' ' + unit + methodsNote : rows.length.toLocaleString('en-US') + ' ' + unit + methodsNote;
    const sub = document.getElementById('sub'); sub.textContent = '';
    sub.appendChild(document.createTextNode(n));
    const pm = mdef(data.primary_metric);
    const bestRow = rows.filter(e => e.values[pm.id]).sort((a, b) => (pm.direction === 'higher' ? b.values[pm.id].v - a.values[pm.id].v : a.values[pm.id].v - b.values[pm.id].v))[0];
    if (bestRow) {
      sub.appendChild(document.createTextNode(' · best ' + pm.label + ' '));
      sub.appendChild(el('b', { text: fmt(pm, bestRow.values[pm.id].v) }));
      sub.appendChild(document.createTextNode(' (' + D.shortName(bestRow.method) + ')'));
    }
    const newest = rows.map(e => e.date).filter(Boolean).sort().pop();
    if (newest) sub.appendChild(document.createTextNode(' · latest ' + D.monthLabel(newest)));
    if (data.informal) {
      const papers = new Set(rows.map(e => e.arxiv_id || e.paper_url || e.paper_title).filter(Boolean)).size;
      sub.appendChild(document.createTextNode(' · results read from ' + (papers ? papers + ' paper' + (papers === 1 ? '' : 's') : 'papers')));
    }
    const changed = filtersChanged();
    document.getElementById('reset').style.display = changed ? '' : 'none';
    const tg = document.getElementById('filters-toggle');
    tg.textContent = changed ? 'Filters (' + changed + ')' : 'Filters';
    tg.classList.toggle('on', changed > 0);
  }
  // The switch between the subsets of a board that has variants: one button each, the choice kept in the address.
  function buildVariantSwitch() {
    const box = document.getElementById('variant-seg');
    box.style.display = ''; box.textContent = '';
    data.variants.forEach(v => {
      const on = v.id === state.variant;
      const b = el('button', { type: 'button', text: v.label, 'aria-pressed': on ? 'true' : 'false' });
      b.className = on ? 'on' : '';
      b.title = allEntries.filter(e => e.variant === v.id).length + ' methods';
      b.onclick = () => { if (state.variant !== v.id) setVariant(v.id); };
      box.appendChild(b);
    });
  }
  function setVariant(id) {
    state.variant = id;
    data.entries = allEntries.filter(e => e.variant === id);
    buildVariantSwitch();
    resetAll();
  }
  function resetAll() {
    resetFilters();
    state.q = ''; state.preset = '';
    state.vmode = 'best'; state.vchosen = new Set(); state.vseen = new Set(); state.vopen = new Set();
    document.getElementById('f-search').value = '';
    const pr = document.getElementById('preset'); if (pr) pr.value = '';
    shown = PAGE;
    buildFilterMenus(); buildVariantMenu(); computeRanks(); writeUrlState(); render();
  }

  // ---- the variants of a method: best of each (default), all, or a manual choice ---------------------------
  const pmDef = () => mdef(data.primary_metric);
  // What makes a result not directly comparable: [{text, tip}] from the board's facets (oracle inputs, test-time augmentation,
  // future frames) and, on a board with an official list, a test result that only a paper prints.
  const caveats = e => LBFacets.caveatsOf(FILTERS, e).map(text => ({ text, tip: 'Not directly comparable with results without this' }))
    .concat(notOnList(e) ? [{ text: 'Not on the leaderboard', tip: 'This test result comes from a paper. The official leaderboard has no submission with this name, so it could not be checked there (it may be listed under a team name).' }] : []);
  // The Comment cell: the first remark as a pill and, when there are more, a "+n" with the others in its tooltip, so the column keeps one width.
  function commentCell(e) {
    const td = el('td', { class: 'c-caveat' }), cs = caveats(e);
    if (!cs.length) return td;
    td.appendChild(el('span', { class: 'caveat', text: cs[0].text, title: cs[0].text + ': ' + cs[0].tip }));
    if (cs.length > 1) td.appendChild(el('span', { class: 'caveat more', text: '+' + (cs.length - 1), title: cs.slice(1).map(c => c.text + ': ' + c.tip).join('\n') }));
    return td;
  }
  function rankOf(e) { return ranks.has(e) ? ranks.get(e) : e.rank; }
  // The rows the table shows: the entries that pass the filters, then the variants setting applied to those.
  function shownRows() { return sorted(D.pickVariants(data.entries.filter(passes), state.vmode, state.vchosen, pmDef())); }
  function computeRanks() {
    ranks = D.rankEntries(D.pickVariants(data.entries, state.vmode, state.vchosen, pmDef()), pmDef());
  }
  const VMODES = [['best', 'Best', m => 'One row per method: the variant with the best ' + m.label],
                  ['all', 'All', () => 'Every row of every variant'],
                  ['manual', 'Manual selection', () => 'Choose which variants to show']];
  const MODE_TITLE = { best: 'Variants: best of each method', all: 'Variants: all rows', manual: 'Variants: your selection' };
  // Where the chosen variants start: the best of every method (what the page shows in Best mode), among the chosen splits.
  function startManual() {
    const pool = data.entries.filter(e => state.sel.split.has(e.split));
    state.vchosen = new Set(D.pickVariants(pool, 'best', null, pmDef()).map(D.variantKey));
    state.vseen = new Set(Array.from(D.variantGroups(pool).keys()));
  }
  // A split ticked after the choice began brings methods the reader has not seen yet: their best variant starts ticked.
  function addUnseen() {
    const pool = data.entries.filter(e => state.sel.split.has(e.split));
    D.variantGroups(pool).forEach((g, k) => { if (!state.vseen.has(k)) { state.vseen.add(k); if (g.length > 1) state.vchosen.add(D.variantKey(D.bestOf(g, pmDef()))); } });
  }
  function setVMode(mode) {
    if (mode === 'manual' && state.vmode !== 'manual') startManual();
    state.vmode = mode;
    buildVariantMenu(); afterVariantChange();
  }
  function afterVariantChange() { shown = PAGE; computeRanks(); writeUrlState(); render(); }
  function buildVariantMenu() {
    const wrap = document.getElementById('variants-wrap'), pop = document.getElementById('variants-pop'), btn = document.getElementById('variants-btn');
    const has = D.hasVariants(data.entries);
    wrap.style.display = has ? '' : 'none';
    if (!has) return;
    btn.classList.toggle('on', state.vmode !== 'best');
    btn.title = MODE_TITLE[state.vmode];
    btn.querySelector('.lbl').textContent = state.vmode === 'best' ? 'Variants' : 'Variants: ' + (state.vmode === 'all' ? 'All' : 'Manual');     // the setting is on the button once it is not the default
    pop.textContent = '';
    pop.appendChild(el('div', { class: 'grp', text: 'Variants of a method' }));
    VMODES.forEach(([mode, label, hint]) => {
      const rb = el('input', { type: 'radio', name: 'vmode' });
      rb.checked = state.vmode === mode;
      rb.onchange = () => { if (rb.checked) setVMode(mode); };
      pop.appendChild(el('label', { class: 'vopt' }, [rb, el('span', {}, [el('b', { text: label }), el('small', { class: 'hint', text: hint(pmDef()) })])]));
    });
    if (state.vmode === 'manual') pop.appendChild(variantList());
  }
  // The manual list: every method that has several variants, with a checkbox for each; methods with one row are always shown.
  // best first by the primary metric, rows without a value last
  const byPrimary = pm => (a, b) => {
    const x = a.values[pm.id] ? a.values[pm.id].v : null, y = b.values[pm.id] ? b.values[pm.id].v : null;
    if (x == null || y == null) return x == null && y == null ? 0 : x == null ? 1 : -1;
    return pm.direction === 'higher' ? y - x : x - y;
  };
  function variantList() {
    const pm = pmDef();
    const groups = Array.from(D.variantGroups(data.entries.filter(e => state.sel.split.has(e.split))).values()).filter(g => g.length > 1)
      .sort((a, b) => a[0].method.toLowerCase() < b[0].method.toLowerCase() ? -1 : 1);
    const box = el('div', { class: 'vlist' });
    const tools = el('div', { class: 'vtools' });
    const find = el('input', { type: 'search', placeholder: 'Find a method', 'aria-label': 'Find a method' });
    const set = (fn) => { groups.forEach(g => g.forEach(e => fn(e, g))); box.querySelectorAll('input[type=checkbox]').forEach(cb => { cb.checked = state.vchosen.has(cb.getAttribute('data-key')); }); afterVariantChange(); };
    const lnk = (text, fn) => { const a = el('a', { text }); a.onclick = fn; return a; };
    tools.appendChild(find);
    tools.appendChild(lnk('Best', () => set((e, g) => { if (e === D.bestOf(g, pm)) state.vchosen.add(D.variantKey(e)); else state.vchosen.delete(D.variantKey(e)); })));
    tools.appendChild(lnk('All', () => set(e => state.vchosen.add(D.variantKey(e)))));
    tools.appendChild(lnk('None', () => set(e => state.vchosen.delete(D.variantKey(e)))));
    box.appendChild(tools);
    box.appendChild(el('div', { class: 'vnote', text: groups.length + ' methods have several variants. Others are always shown.' }));
    const list = el('div', { class: 'vbox' });
    groups.forEach(g => {
      const head = el('div', { class: 'vgroup', 'data-name': g[0].method.toLowerCase() }, [D.shortName(g[0].method), el('small', { text: ' · ' + g.length + ' variants' })]);
      list.appendChild(head);
      g.slice().sort(byPrimary(pm)).forEach(e => {
        const cb = el('input', { type: 'checkbox', 'data-key': D.variantKey(e) });
        cb.checked = state.vchosen.has(D.variantKey(e));
        cb.onchange = () => { cb.checked ? state.vchosen.add(D.variantKey(e)) : state.vchosen.delete(D.variantKey(e)); afterVariantChange(); };
        const v = e.values[pm.id];
        const row = el('label', { class: 'vrow', 'data-name': g[0].method.toLowerCase(), title: [e.method, e.setup, e.paper_title].filter(Boolean).join('\n') }, [cb, e.setup || 'Unlabelled', el('small', { text: v ? fmt(pm, v.v) : '–' })]);
        list.appendChild(row);
      });
    });
    find.oninput = () => { const q = find.value.trim().toLowerCase(); list.querySelectorAll('[data-name]').forEach(n => { n.style.display = !q || n.getAttribute('data-name').includes(q) ? '' : 'none'; }); };
    box.appendChild(list);
    return box;
  }

  function dateTip(e) {
    if (!e.dates || !e.dates.length) return '';
    return 'First released ' + e.dates[0].date + ' (' + e.dates[0].label + ')' +
      (e.dates.length > 1 ? ' | also: ' + e.dates.slice(1).map(d => d.date + ' ' + d.label).join(', ') : '');
  }

  function head(cols) {
    const h = document.querySelector('#lb thead'); h.textContent = '';
    const tr = el('tr');
    const defs = [{ k: 'rank', t: '#', n: 1, tip: 'Rank by ' + mdef(data.primary_metric).label + ' on this split' }, { k: 'method', t: 'Method' }]
      // the same order as the cells of a row in render(): Variant, Comment, Inputs, Date, then the metrics
      .concat(setupShown ? [{ k: 'setup', t: 'Variant', cls: 'c-setup', tip: 'What distinguishes this row from the same method\'s other rows: a backbone, a size, an ablation, a run. Free text from the paper.' }] : [])
      .concat(caveatShown ? [{ k: null, t: 'Comment', cls: 'c-caveat', tip: 'What makes this result not directly comparable with the others: ground-truth (oracle) inputs, test-time augmentation, an ensemble, future frames, or a test result that is not on the leaderboard. A "+n" means more comments; hover it.' }] : [])
      .concat(inputsShown ? [{ k: null, t: 'Inputs', cls: 'c-inputs' }] : [])
      .concat([{ k: 'date', t: 'Date', cls: 'c-date', tip: 'First release: the paper on arXiv when known, else the earliest source. Hover a date for where it comes from.' }])
      .concat(cols.map(m => ({ k: m.id, t: m.label, n: 1, tip: m.name + (D.unitText(m) ? ' (' + D.unitText(m) + ')' : '') + (m.direction === 'higher' ? ', higher is better' : ', lower is better') + '.' })))
      .concat([{ k: null, t: 'Code', icon: 'code', tip: 'Link to the code, when there is one' }, { k: null, t: '' }, { k: null, t: 'Source', cls: 'c-source' }]);
    defs.forEach(c => {
      const th = el('th', { class: (c.n ? 'num ' : '') + (c.icon ? 'ctr ' : '') + (c.cls ? c.cls + ' ' : '') + (c.k ? 'sortable' : ''), title: c.tip || '' });
      if (c.icon) { const h = el('span', { class: 'hico', role: 'img', 'aria-label': c.t }); h.appendChild(icon(c.icon)); th.appendChild(h); }
      else th.appendChild(document.createTextNode(c.t));
      if (c.k === sortKey) th.appendChild(el('span', { class: 'arrow', text: sortDir < 0 ? '▼' : '▲' }));
      if (c.k) th.onclick = () => { if (sortKey === c.k) sortDir = -sortDir; else { sortKey = c.k; const m = mdef(c.k); sortDir = m ? (m.direction === 'higher' ? -1 : 1) : (c.k === 'date' ? -1 : 1); } render(); };
      tr.appendChild(th);
    });
    h.appendChild(tr);
  }

  // ---- detail view: values per source, links and the breakdown charts ----------------
  function detail(e, span) {
    const tr = el('tr', { class: 'detail' });
    const td = el('td', { colspan: String(span) });
    const left = el('div');
    const ids = e.sources.map(s => s.id);
    const t = el('table', { class: 'vals' });
    if (ids.length > 1) t.appendChild(el('tr', {}, [el('th', { text: '' })].concat(ids.map(s => el('th', { text: src(s).label })))));
    let shownGroup = null;
    data.metrics.forEach(m => {
      const v = e.values[m.id]; if (!v) return;
      if (m.group && m.group !== shownGroup) { shownGroup = m.group; t.appendChild(el('tr', { class: 'grp' }, [el('th', { colspan: String(Math.max(ids.length, 1) + 1), text: m.group })])); }
      const r = el('tr', {}, [el('th', { text: m.label })]);
      if (ids.length > 1) ids.forEach(s => r.appendChild(el('td', { class: !v.agree && v.by[s] != null ? 'bad' : '', text: v.by[s] != null ? fmt(m, v.by[s]) : '–' })));
      else r.appendChild(el('td', { text: fmt(m, v.v) }));
      t.appendChild(r);
    });
    left.appendChild(t);
    const links = el('div', { class: 'links' });
    const add = n => { if (links.childNodes.length) links.appendChild(document.createTextNode(' · ')); links.appendChild(n); };
    if (e.paper_url) add(ext('Paper', e.paper_url));
    const cl = codeLink(e.code_url, true, e.code_kind); if (cl) add(cl);
    (e.other_code || []).forEach(r => add(codeLink(r.url, true, r.kind)));
    if (e.atlas_title) add(el('a', { text: 'AV Atlas', href: '../paper.html?title=' + encodeURIComponent(e.atlas_title) }));
    left.appendChild(links);
    // date, inputs and sources: columns of the table on a wide screen, here for everyone (a phone hides the columns)
    const inputs = (e.modality || []).map(x => FILTERS.modality.names[x] || x).join(' + ');
    const where = e.sources.map(s => src(s.id).label).join(', ');
    const basics = [e.setup ? 'Variant: ' + e.setup : '', e.date ? 'Released ' + e.date : '', inputs, where ? 'Source: ' + where : '', e.checked && FILTERS.checked.names[e.checked] ? FILTERS.checked.names[e.checked] : ''].filter(Boolean).join(' · ');
    if (basics) left.appendChild(el('div', { class: 'facts', text: basics }));
    const facts = [e.affiliation, e.methodology].filter(Boolean).join(' — ');
    if (facts) left.appendChild(el('div', { class: 'facts', text: facts }));
    const tagged = Object.keys(data.facets || {}).filter(fid => e.tags && e.tags[fid]).map(fid => data.facets[fid].label + ': ' + (data.facets[fid].values[e.tags[fid]] || e.tags[fid]));
    if (tagged.length) left.appendChild(el('div', { class: 'facts', text: tagged.join(' · ') }));
    const fl = e.flags.filter(f => f.code === 'value_mismatch' || f.code === 'source_rows_disagree');
    if (fl.length) { const ul = el('ul', { class: 'flaglist' }); fl.forEach(f => ul.appendChild(el('li', { text: f.text }))); left.appendChild(ul); }
    const cols = el('div', { class: 'cols' }, [left]);
    const charts = breakdownCharts(e);
    if (charts) cols.appendChild(charts);
    td.appendChild(cols);
    tr.appendChild(td);
    return tr;
  }

  function breakdownCharts(e) {
    if (!data.breakdowns || !data.breakdowns.length || (!e.detail && !e.curves)) return null;
    e.detail = e.detail || {};
    const wrap = el('div', { class: 'charts' });
    let any = false;
    data.breakdowns.forEach(def => {
      if (def.kind === 'curves') { if (e.curves) { any = true; wrap.appendChild(curvesBlock(def, e)); } return; }
      const d = e.detail[def.id];
      if (!d) return;
      any = true;
      if (def.kind === 'bars') wrap.appendChild(barsBlock(def.label, d, def));
      else if (def.facet) {
        const keys = Object.keys(def.series || firstSeries(d));
        keys.forEach(k => {
          const flat = {}; const na = (def.not_applicable || {})[k] || [];
          Object.keys(d).forEach(cls => { if (d[cls] && d[cls][k] != null && !na.includes(cls)) flat[cls] = d[cls][k]; });
          wrap.appendChild(barsBlock(def.label + ' – ' + ((def.series || {})[k] || k), flat, def, true));
        });
      } else wrap.appendChild(groupedBlock(def, d));
    });
    return any ? wrap : null;
  }
  const firstSeries = d => { const f = d[Object.keys(d)[0]] || {}; const o = {}; Object.keys(f).forEach(k => { o[k] = k; }); return o; };

  // Precision-recall curves, one small plot per class; the data comes from a side file loaded on first use.
  const curveFiles = {};
  function loadCurves(file) {
    if (!curveFiles[file]) curveFiles[file] = fetch('data/' + file).then(r => (r.ok ? r.json() : {})).catch(() => ({}));
    return curveFiles[file];
  }
  function curvesBlock(def, e) {
    const box = el('div', { style: 'grid-column: 1 / -1' }, [el('h4', { text: def.label })]);
    const legend = el('div', { class: 'legend' });
    ['0.5', '1.0', '2.0', '4.0'].forEach((s, i) => { const sw = el('i'); sw.style.background = PALETTE[i]; legend.appendChild(el('span', {}, [sw, s + ' m'])); });
    box.appendChild(legend);
    const grid = el('div', { style: 'display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:8px 12px;' });
    box.appendChild(grid);
    loadCurves(def.file).then(all => {
      const cur = all[e.curves];
      if (!cur) { box.style.display = 'none'; return; }
      Object.keys(cur).forEach(cls => {
        const cell = el('div', {}, [el('div', { class: 'small muted', text: pretty(cls) })]);
        const W = 150, H = 100, L = 4, B = 4;
        const svg = svgEl(null, 'svg', { viewBox: '0 0 ' + W + ' ' + H });
        svgEl(svg, 'rect', { x: L, y: 2, width: W - L - 2, height: H - B - 2, fill: 'none', stroke: 'currentColor', 'stroke-opacity': .15 });
        Object.keys(cur[cls]).forEach((th, i) => {
          const v = cur[cls][th], n = v.length;
          const pts = v.map((p, k) => (L + (k / (n - 1)) * (W - L - 2)).toFixed(1) + ',' + (2 + (1 - p) * (H - B - 2)).toFixed(1)).join(' ');
          svgEl(svg, 'polyline', { points: pts, fill: 'none', stroke: PALETTE[i % PALETTE.length], 'stroke-width': 1.4 });
        });
        cell.appendChild(svg);
        grid.appendChild(cell);
      });
    });
    return box;
  }

  function barsBlock(title, values, def, small) {
    const classes = Object.keys(values).filter(k => values[k] != null);
    const maxV = Math.max.apply(null, classes.map(k => values[k])) || 1;
    const top = (def.unit === 'fraction' && def.direction === 'higher') ? 1 : maxV * 1.05;
    const W = 320, rowH = 15, L = 92, R = 34, H = classes.length * rowH + 4;
    const box = el('div', {}, [el('h4', { text: title })]);
    const svg = svgEl(null, 'svg', { viewBox: '0 0 ' + W + ' ' + H });
    classes.forEach((k, i) => {
      const y = i * rowH + 2;
      svgEl(svg, 'text', { x: L - 6, y: y + 10, 'text-anchor': 'end', 'font-size': 10, fill: 'currentColor', 'fill-opacity': .7 }, pretty(k));
      const w = Math.max(1, (values[k] / top) * (W - L - R));
      svgEl(svg, 'rect', { x: L, y: y + 1, width: w, height: rowH - 5, rx: 2, fill: PALETTE[0], 'fill-opacity': .8 });
      svgEl(svg, 'text', { x: L + w + 4, y: y + 10, 'font-size': 10, fill: 'currentColor', 'fill-opacity': .75 }, values[k].toFixed(values[k] < 1.5 && def.unit === 'fraction' ? 3 : 2));
    });
    box.appendChild(svg);
    return box;
  }

  function groupedBlock(def, d) {
    const classes = Object.keys(d);
    const series = Object.keys(def.series || firstSeries(d));
    const all = [];
    classes.forEach(c => series.forEach(s => { if (d[c] && d[c][s] != null) all.push(d[c][s]); }));
    const top = (def.unit === 'fraction' && def.direction === 'higher') ? 1 : (Math.max.apply(null, all) || 1) * 1.05;
    const barH = 4, gap = 5, W = 320, L = 92, R = 10;
    const rowH = series.length * barH + gap;
    const H = classes.length * rowH + 4;
    const box = el('div', {}, [el('h4', { text: def.label })]);
    const legend = el('div', { class: 'legend' });
    series.forEach((s, i) => { const i2 = el('i'); i2.style.background = PALETTE[i % PALETTE.length]; legend.appendChild(el('span', {}, [i2, (def.series && def.series[s]) || (s + (def.series_label ? ' m' : ''))])); });
    box.appendChild(legend);
    const svg = svgEl(null, 'svg', { viewBox: '0 0 ' + W + ' ' + H });
    classes.forEach((c, ci) => {
      const y0 = ci * rowH + 2;
      svgEl(svg, 'text', { x: L - 6, y: y0 + rowH / 2 + 1, 'text-anchor': 'end', 'font-size': 10, fill: 'currentColor', 'fill-opacity': .7 }, pretty(c));
      series.forEach((s, si) => {
        const v = d[c] && d[c][s]; if (v == null) return;
        const b = svgEl(svg, 'rect', { x: L, y: y0 + si * barH, width: Math.max(1, (v / top) * (W - L - R)), height: barH - 0.8, fill: PALETTE[si % PALETTE.length], 'fill-opacity': .85 });
        svgEl(b, 'title', {}, pretty(c) + ' · ' + ((def.series && def.series[s]) || s) + ': ' + v.toFixed(3));
      });
    });
    box.appendChild(svg);
    return box;
  }

  // ---- best over time ---------------------------------------------------------------
  // The best-so-far frontier is drawn through every plotted method; a method far outside the rest (see
  // LBDisplay.splitOutliers) is left out of the picture and counted under it, and stays in the table. Dots are
  // coloured by inputs only when the plotted methods fall into at least two sizeable groups (then a small
  // legend names just those colours); otherwise they share one colour and there is no legend.
  function chart(rows) {
    const box = document.getElementById('chart'); box.textContent = '';
    const pm = mdef(data.primary_metric);
    const all = rows.filter(e => e.date && e.values[pm.id]).map(e => ({ t: Date.parse(e.date), v: e.values[pm.id].v, e }));
    // on a phone the same picture is drawn in a taller box, so the text and the dots stay readable
    const g = NARROW.matches ? { W: 440, H: 300, L: 50, R: 10, T: 10, B: 26, PADX: 8 } : { W: 1000, H: 250, L: 64, R: 14, T: 10, B: 26, PADX: 10 };
    const model = D.plotModel(all, pm.direction, g);
    if (!model) { box.parentNode.style.display = 'none'; return; }
    box.parentNode.style.display = '';
    const pts = model.pts, x = model.x, y = model.y, t0 = model.t0, t1 = model.t1, v0 = model.v0, v1 = model.v1;
    const { W, H, L, R, T, B } = g;
    const keyOf = p => D.modalityKey(p.e.modality);
    const mg = D.modalityGroups(pts, keyOf);
    const colorOf = p => (mg.colored ? D.modalityColor(keyOf(p), mg.groups) : 'var(--accent)');
    const svg = svgEl(null, 'svg', { viewBox: '0 0 ' + W + ' ' + H, role: 'img', 'aria-label': pm.label + ' of the methods over time' });
    const nt = D.niceTicks(v0, v1, 4);
    nt.ticks.forEach(v => {
      svgEl(svg, 'line', { x1: L, x2: W - R, y1: y(v), y2: y(v), stroke: 'currentColor', 'stroke-opacity': .1 });
      svgEl(svg, 'text', { x: L - 6, y: y(v) + 4, 'text-anchor': 'end', 'font-size': 11, fill: 'currentColor', 'fill-opacity': .55 }, v.toFixed(nt.decimals));
    });
    const label = D.axisLabel(pm), plotH = H - T - B;
    svgEl(svg, 'text', { transform: 'translate(13 ' + (T + plotH / 2) + ') rotate(-90)', 'text-anchor': 'middle', 'font-size': Math.min(11.5, plotH / (label.length * .56)), fill: 'currentColor', 'fill-opacity': .7 }, label);
    for (let yr = new Date(t0).getFullYear(); yr <= new Date(t1).getFullYear() + 1; yr++) { const t = Date.UTC(yr, 0, 1); if (t >= t0 && t <= t1 + 3e9) svgEl(svg, 'text', { x: x(t), y: H - 7, 'text-anchor': 'middle', 'font-size': 11, fill: 'currentColor', 'fill-opacity': .55 }, String(yr)); }
    svgEl(svg, 'path', { d: model.curve, fill: 'none', stroke: mg.colored ? 'currentColor' : 'var(--accent)', 'stroke-width': 2.2, 'stroke-opacity': mg.colored ? .3 : .6 });
    // grey dots first, so the coloured groups are never hidden behind them
    pts.slice().sort((a, b) => (colorOf(b) === D.OTHER_COLOR) - (colorOf(a) === D.OTHER_COLOR)).forEach(p => {
      const c = svgEl(svg, 'circle', { cx: x(p.t), cy: y(p.v), r: 3.8, fill: colorOf(p), 'fill-opacity': .85, stroke: '#fff', 'stroke-width': 1 });
      svgEl(c, 'title', {}, D.shortName(p.e.method) + ' · ' + p.e.date + ' · ' + pm.label + ' ' + fmt(pm, p.v));
    });
    box.appendChild(svg);

    const foot = el('div', { class: 'chart-foot' });
    if (mg.colored) {
      const legend = el('div', { class: 'legend' });
      const item = (color, text) => { const i = el('i'); i.style.background = color; legend.appendChild(el('span', {}, [i, text])); };
      mg.groups.forEach(k => item(D.modalityColor(k, mg.groups), k.split('+').map(m => FILTERS.modality.names[m] || m).join(' + ')));
      if (pts.some(p => colorOf(p) === D.OTHER_COLOR)) item(D.OTHER_COLOR, 'Other or not stated');
      foot.appendChild(legend);
    }
    if (foot.childNodes.length) box.appendChild(foot);
  }

  // ---- downloads ---------------------------------------------------------------------
  function download(kind) {
    const rows = shownRows(); let blob, name;
    if (kind === 'json') { blob = new Blob([JSON.stringify({ benchmark: data.id, splits: Array.from(state.sel.split), sources: data.sources, entries: rows }, null, 1)], { type: 'application/json' }); name = data.id + '.json'; }
    else {
      const q = s => '"' + String(s == null ? '' : s).replace(/"/g, '""') + '"';
      const fids = Object.keys(data.facets || {});
      const lines = [['rank', 'method', 'variant', 'date', 'inputs', 'split'].concat(data.metrics.map(m => m.id), fids, ['sources', 'paper', 'paper_title', 'code', 'code_kind']).join(',')];
      rows.forEach(e => lines.push([rankOf(e), q(e.method), q(e.setup), e.date || '', q((e.modality || []).join('+')), e.split].concat(data.metrics.map(m => e.values[m.id] ? e.values[m.id].v : ''), fids.map(f => (e.tags && e.tags[f]) || ''), [q(e.sources.map(s => src(s.id).label).join('; ')), q(e.paper_url), q(e.paper_title), q(e.code_url), q(e.code_kind)]).join(',')));
      blob = new Blob([lines.join('\n')], { type: 'text/csv' }); name = data.id + '.csv';
    }
    const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = name; document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }
})();
