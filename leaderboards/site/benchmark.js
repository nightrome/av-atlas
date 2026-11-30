// One leaderboard: filters, sortable table, best-over-time chart and a per-method
// detail view. Nothing here is specific to a task: metrics, filters, board-specific
// dropdowns ("facets"), presets and breakdown charts all come from the benchmark's own
// JSON (built from leaderboards/benchmarks.json and leaderboards/facets.json).
(function () {
  'use strict';
  const params = new URLSearchParams(location.search);
  const id = (params.get('id') || '').replace(/[^a-z0-9\-]/gi, '');
  const PAGE = 50;
  const PALETTE = ['#4f46e5', '#0ea5e9', '#16a34a', '#f59e0b', '#ef4444', '#a855f7'];

  let data = null, shownMetrics = {}, sortKey = null, sortDir = -1, shown = PAGE;
  const expanded = new Set();
  const state = { q: '', diff: false, sel: {}, def: {}, preset: '' };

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

  function mark(sid) {
    const s = src(sid);
    const tip = s.label + (s.short ? ' · ' + s.short : '') + (s.licence_note ? '\n' + s.licence_note : '');
    if (s.logo) { const w = el('span', { class: 'mark img', title: tip }); w.appendChild(el('img', { src: s.logo, alt: s.label })); return w; }
    const m = s.mark || { text: (s.label || '?').slice(0, 2), color: '#64748b' };
    const e = el('span', { class: 'mark', text: m.text, title: tip });
    e.style.background = m.color;
    return e;
  }

  // ---- filters: every filter is a set of atoms; an entry passes when all its atoms are ticked
  const FILTERS = {
    split: { label: 'Split', order: ['test', 'val', 'unknown'], names: { test: 'Test', val: 'Val', unknown: 'Not stated' },
      tips: { test: 'Scored by the organisers on the hidden test set', val: 'Validation set, usually reported by the authors', unknown: 'No source says which split these numbers are for' },
      atoms: e => [e.split] },
    code: { label: 'Code', order: ['yes', 'no'], names: { yes: 'Code linked', no: 'No code' }, atoms: e => [e.code_url ? 'yes' : 'no'] },
    modality: { label: 'Inputs', order: ['camera', 'lidar', 'radar', 'unknown'], names: { camera: 'Camera', lidar: 'LiDAR', radar: 'Radar', unknown: 'Not stated' },
      atoms: e => (e.modality && e.modality.length ? e.modality : ['unknown']) },
    external_data: { label: 'External', order: ['no', 'yes', 'unknown'], names: { no: 'None used', yes: 'Used', unknown: 'Not stated' },
      atoms: e => [e.external_data === true ? 'yes' : e.external_data === false ? 'no' : 'unknown'] },
    map_data: { label: 'Map', order: ['no', 'yes', 'unknown'], names: { no: 'None used', yes: 'Used', unknown: 'Not stated' },
      atoms: e => [e.map_data === true ? 'yes' : e.map_data === false ? 'no' : 'unknown'] },
    year: { label: 'Year', order: null, names: {}, atoms: e => [yearOf(e) || 'unknown'] },
    paper: { label: 'Paper', order: ['linked', 'none'], names: { linked: 'Paper linked', none: 'No paper' },
      atoms: e => [(e.paper_url || e.atlas_title) ? 'linked' : 'none'] },
  };

  // Board-specific dropdowns: the board's JSON defines them and its entries carry tags (see facets.js).
  function registerFacets() {
    Object.keys(data.facets || {}).forEach(fid => { if (!FILTERS[fid]) FILTERS[fid] = LBFacets.facetFilter(fid, data.facets[fid]); });
  }
  const activeFilters = () => LBFacets.activeFilterIds(data.filters, FILTERS);
  const allAtoms = fid => LBFacets.atomList(FILTERS[fid], data.entries);
  function resetFilters() {
    activeFilters().forEach(fid => {
      const atoms = allAtoms(fid);
      state.sel[fid] = new Set(fid === 'split' ? [defaultSplit(atoms)] : atoms);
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
    if (state.diff && !differs(e)) return false;
    if (state.q && !((e.method || '') + ' ' + (e.paper_title || '')).toLowerCase().includes(state.q)) return false;
    return true;
  }

  function buildFilterMenus() {
    const box = document.getElementById('filter-menus');
    box.textContent = '';
    activeFilters().forEach(fid => {
      const f = FILTERS[fid], atoms = allAtoms(fid);
      if (atoms.length < 2) return; // nothing to choose
      const menu = el('div', { class: 'menu', 'data-filter': fid });
      const btn = dropButton(f.label, 'pop-' + fid, f.note);
      const pop = el('div', { class: 'pop', id: 'pop-' + fid });
      btn.onclick = ev => { ev.stopPropagation(); togglePop(btn, pop); };
      const all = el('div', { class: 'all' }, [el('a', { text: 'All' }), el('a', { text: 'None' })]);
      all.children[0].onclick = () => { state.sel[fid] = new Set(atoms); afterFilter(); };
      all.children[1].onclick = () => { state.sel[fid] = new Set(); afterFilter(); };
      pop.appendChild(all);
      if (f.note) pop.appendChild(el('div', { class: 'note', text: f.note }));
      atoms.forEach(a => {
        const cb = el('input', { type: 'checkbox' });
        cb.checked = state.sel[fid].has(a);
        cb.onchange = () => { cb.checked ? state.sel[fid].add(a) : state.sel[fid].delete(a); afterFilter(true); };
        const count = el('small', { 'data-count': fid + ':' + a, text: '' });
        pop.appendChild(el('label', { title: (f.tips || {})[a] || '' }, [cb, f.names[a] || a, count]));
      });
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
    writeUrlState();
    render();
  }

  function refreshMenuState() {
    // counts per option within the chosen split, and a highlight when the filter narrows the list
    const inSplit = data.entries.filter(e => state.sel.split.has(e.split));
    activeFilters().forEach(fid => {
      const menu = document.querySelector('[data-filter="' + fid + '"]');
      if (!menu) return;
      const atoms = allAtoms(fid);
      menu.querySelector('.btn').classList.toggle('on', !sameSet(state.sel[fid], state.def[fid]));
      atoms.forEach(a => {
        const c = menu.querySelector('[data-count="' + fid + ':' + a + '"]');
        if (c) c.textContent = String((fid === 'split' ? data.entries : inSplit).filter(e => FILTERS[fid].atoms(e).includes(a)).length);
      });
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
    d.metrics.forEach((m, i) => { shownMetrics[m.id] = i < 2; });
    sortKey = d.default_sort; sortDir = mdef(sortKey).direction === 'higher' ? -1 : 1;
    registerFacets();
    resetFilters();
    const marks = document.getElementById('marks');
    Object.keys(d.sources).forEach(sid => marks.appendChild(mark(sid)));
    buildPresets(); readUrlState(); buildFilterMenus(); buildMetricMenu(); wire(); render();
  }

  function buildMetricMenu() {
    const pop = document.getElementById('metrics-pop');
    pop.textContent = '';
    data.metrics.forEach(m => {
      const cb = el('input', { type: 'checkbox' });
      cb.checked = m.id === data.primary_metric || !!shownMetrics[m.id];
      cb.disabled = m.id === data.primary_metric;
      cb.onchange = () => { shownMetrics[m.id] = cb.checked; render(); };
      pop.appendChild(el('label', { title: m.name + ' (' + (m.direction === 'higher' ? 'higher' : 'lower') + ' is better)' }, [cb, m.label, el('small', { text: m.direction === 'higher' ? '↑' : '↓' })]));
    });
  }

  function wire() {
    document.getElementById('f-search').addEventListener('input', ev => { state.q = ev.target.value.trim().toLowerCase(); shown = PAGE; render(); });
    const diff = document.getElementById('diff-btn');
    diff.onclick = () => { state.diff = !state.diff; diff.classList.toggle('on', state.diff); shown = PAGE; render(); };
    const pop = document.getElementById('metrics-pop'), mb = document.getElementById('metrics-btn');
    mb.onclick = ev => { ev.stopPropagation(); togglePop(mb, pop); };
    document.addEventListener('click', ev => { if (!ev.target.closest('.pop')) closePops(null); });
    document.addEventListener('keydown', ev => {
      if (ev.key !== 'Escape') return;
      const open = document.querySelector('.pop.open'); if (!open) return;
      const b = popButton(open); closePops(null); if (b) b.focus();
    });
    document.getElementById('more').onclick = () => { shown += PAGE; render(); };
    const dp = document.getElementById('dl-pop'), db = document.getElementById('dl-btn');
    db.onclick = ev => { ev.stopPropagation(); togglePop(db, dp); };
    document.getElementById('dl-json').onclick = ev => { ev.preventDefault(); closePops(null); download('json'); };
    document.getElementById('dl-csv').onclick = ev => { ev.preventDefault(); closePops(null); download('csv'); };
  }

  function sorted(rows) {
    const get = e => sortKey === 'method' ? (e.method || '').toLowerCase() : sortKey === 'date' ? (e.date || '') : sortKey === 'rank' ? e.rank : (e.values[sortKey] ? e.values[sortKey].v : null);
    return rows.slice().sort((a, b) => { const x = get(a), y = get(b); if (x == null && y == null) return 0; if (x == null) return 1; if (y == null) return -1; return (x < y ? -1 : x > y ? 1 : 0) * sortDir; });
  }

  // ---- table ---------------------------------------------------------------------
  function render() {
    refreshMenuState();
    const rows = sorted(data.entries.filter(passes));
    document.getElementById('sub').textContent = rows.length + ' methods';
    const cols = data.metrics.filter(m => m.id === data.primary_metric || shownMetrics[m.id]);
    head(cols);
    const body = document.querySelector('#lb tbody'); body.textContent = '';
    const best = {};
    cols.forEach(m => { const v = rows.map(e => e.values[m.id] && e.values[m.id].v).filter(x => x != null); if (v.length) best[m.id] = m.direction === 'higher' ? Math.max.apply(null, v) : Math.min.apply(null, v); });
    rows.slice(0, shown).forEach(e => {
      const tr = el('tr', { class: 'row' });
      tr.appendChild(el('td', { class: 'num muted', text: e.rank != null ? String(e.rank) : '' }));
      const mt = el('td', { class: 'method' });
      const nm = e.atlas_title ? el('a', { text: e.method, href: '../paper.html?title=' + encodeURIComponent(e.atlas_title), title: 'Open the paper in AV Atlas' }) : el('span', { text: e.method });
      nm.classList.add('name'); mt.appendChild(nm);
      if (e.paper_title) mt.appendChild(el('span', { class: 'paper', text: e.paper_title, title: e.paper_title }));
      tr.appendChild(mt);
      tr.appendChild(el('td', { text: e.date || '', title: dateTip(e) }));
      tr.appendChild(el('td', { text: (e.modality || []).map(x => FILTERS.modality.names[x] || x).join(' + ') || '–' }));
      cols.forEach(m => {
        const v = e.values[m.id];
        const td = el('td', { class: 'num' + (v && best[m.id] === v.v ? ' best' : ''), text: v ? fmt(m, v.v) : '–' });
        if (v && !v.agree) td.title = 'Sources report different values for this metric';
        tr.appendChild(td);
      });
      const code = el('td'); code.appendChild(e.code_url ? ext('Code', e.code_url) : el('span', { class: 'muted', text: '–' })); tr.appendChild(code);
      const st = el('td'); if (differs(e)) st.appendChild(el('span', { class: 'warn', text: '⚠', title: e.flags.filter(f => f.code === 'value_mismatch').map(f => f.text).join('\n') }));
      tr.appendChild(st);
      const sm = el('td'); e.sources.forEach(s => sm.appendChild(mark(s.id))); tr.appendChild(sm);
      const key = e.method + '|' + e.split + '|' + (e.date || '');
      tr.onclick = ev => { if (ev.target.closest('a')) return; expanded.has(key) ? expanded.delete(key) : expanded.add(key); render(); };
      body.appendChild(tr);
      if (expanded.has(key)) body.appendChild(detail(e, 7 + cols.length));
    });
    document.getElementById('empty').style.display = rows.length ? 'none' : '';
    const more = document.getElementById('more');
    more.style.display = rows.length > shown ? '' : 'none';
    more.textContent = 'Show more (' + (rows.length - shown) + ')';
    chart(rows);
  }

  function dateTip(e) {
    if (!e.dates || !e.dates.length) return '';
    return 'First released ' + e.dates[0].date + ' (' + e.dates[0].label + ')' +
      (e.dates.length > 1 ? ' | also: ' + e.dates.slice(1).map(d => d.date + ' ' + d.label).join(', ') : '');
  }

  function head(cols) {
    const h = document.querySelector('#lb thead'); h.textContent = '';
    const tr = el('tr');
    const defs = [{ k: 'rank', t: '#', n: 1, tip: 'Rank by ' + mdef(data.primary_metric).label + ' on this split' }, { k: 'method', t: 'Method' }, { k: 'date', t: 'Date', tip: 'First release: the paper on arXiv when known, else the earliest source. Hover a date for where it comes from.' }, { k: null, t: 'Inputs' }]
      .concat(cols.map(m => ({ k: m.id, t: m.label, n: 1, tip: m.name + (m.direction === 'higher' ? ' (higher is better)' : ' (lower is better)') + (m.unit && !['fraction', 'count'].includes(m.unit) ? ', ' + m.unit : '') })))
      .concat([{ k: null, t: 'Code' }, { k: null, t: '' }, { k: null, t: 'Source' }]);
    defs.forEach(c => {
      const th = el('th', { class: (c.n ? 'num ' : '') + (c.k === sortKey ? 'sorted' : ''), title: c.tip || '' });
      th.appendChild(document.createTextNode(c.t));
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
    data.metrics.forEach(m => {
      const v = e.values[m.id]; if (!v) return;
      const r = el('tr', {}, [el('th', { text: m.label })]);
      if (ids.length > 1) ids.forEach(s => r.appendChild(el('td', { class: !v.agree && v.by[s] != null ? 'bad' : '', text: v.by[s] != null ? fmt(m, v.by[s]) : '–' })));
      else r.appendChild(el('td', { text: fmt(m, v.v) }));
      t.appendChild(r);
    });
    left.appendChild(t);
    const links = el('div', { class: 'links' });
    const add = n => { if (links.childNodes.length) links.appendChild(document.createTextNode(' · ')); links.appendChild(n); };
    if (e.paper_url) add(ext('Paper', e.paper_url));
    if (e.code_url) add(ext('Code', e.code_url));
    if (e.atlas_title) add(el('a', { text: 'AV Atlas', href: '../paper.html?title=' + encodeURIComponent(e.atlas_title) }));
    left.appendChild(links);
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
  // Smooth, non-overshooting curve through the best-so-far points (monotone cubic).
  function smooth(pts) {
    const n = pts.length;
    if (n < 3) return pts.map((p, i) => (i ? 'L' : 'M') + p[0] + ' ' + p[1]).join(' ');
    const dx = [], m = [];
    for (let i = 0; i < n - 1; i++) { dx.push(pts[i + 1][0] - pts[i][0]); m.push((pts[i + 1][1] - pts[i][1]) / (dx[i] || 1)); }
    const t = [m[0]];
    for (let i = 1; i < n - 1; i++) t.push(m[i - 1] * m[i] <= 0 ? 0 : (m[i - 1] + m[i]) / 2);
    t.push(m[n - 2]);
    for (let i = 0; i < n - 1; i++) {
      if (m[i] === 0) { t[i] = 0; t[i + 1] = 0; continue; }
      const a = t[i] / m[i], b = t[i + 1] / m[i], s = a * a + b * b;
      if (s > 9) { const k = 3 / Math.sqrt(s); t[i] = k * a * m[i]; t[i + 1] = k * b * m[i]; }
    }
    let d = 'M' + pts[0][0] + ' ' + pts[0][1];
    for (let i = 0; i < n - 1; i++) {
      const h = dx[i] / 3;
      d += ' C' + (pts[i][0] + h) + ' ' + (pts[i][1] + t[i] * h) + ' ' + (pts[i + 1][0] - h) + ' ' + (pts[i + 1][1] - t[i + 1] * h) + ' ' + pts[i + 1][0] + ' ' + pts[i + 1][1];
    }
    return d;
  }

  function chart(rows) {
    const box = document.getElementById('chart'); box.textContent = '';
    const pm = mdef(data.primary_metric);
    const pts = rows.filter(e => e.date && e.values[pm.id]).map(e => ({ t: Date.parse(e.date), v: e.values[pm.id].v, e }));
    if (pts.length < 3) { box.parentNode.style.display = 'none'; return; }
    box.parentNode.style.display = '';
    const W = 1000, H = 240, L = 48, R = 12, T = 10, B = 26;
    const t0 = Math.min.apply(null, pts.map(p => p.t)), t1 = Math.max.apply(null, pts.map(p => p.t));
    let v0 = Math.min.apply(null, pts.map(p => p.v)), v1 = Math.max.apply(null, pts.map(p => p.v));
    const pad = (v1 - v0) * .06 || .01; v0 -= pad; v1 += pad;
    const x = t => L + (t1 === t0 ? 0 : (t - t0) / (t1 - t0)) * (W - L - R);
    const y = v => T + (1 - (v - v0) / (v1 - v0)) * (H - T - B);
    const svg = svgEl(null, 'svg', { viewBox: '0 0 ' + W + ' ' + H });
    for (let i = 0; i <= 3; i++) { const v = v0 + (v1 - v0) * i / 3; svgEl(svg, 'line', { x1: L, x2: W - R, y1: y(v), y2: y(v), stroke: 'currentColor', 'stroke-opacity': .1 }); svgEl(svg, 'text', { x: L - 6, y: y(v) + 4, 'text-anchor': 'end', 'font-size': 11, fill: 'currentColor', 'fill-opacity': .55 }, v.toFixed(pm.decimals)); }
    for (let yr = new Date(t0).getFullYear(); yr <= new Date(t1).getFullYear() + 1; yr++) { const t = Date.UTC(yr, 0, 1); if (t >= t0 && t <= t1 + 3e9) svgEl(svg, 'text', { x: x(t), y: H - 7, 'text-anchor': 'middle', 'font-size': 11, fill: 'currentColor', 'fill-opacity': .55 }, String(yr)); }
    const order = pts.slice().sort((a, b) => a.t - b.t || (pm.direction === 'higher' ? b.v - a.v : a.v - b.v));
    let bv = null; const front = [];
    order.forEach(p => { if (bv == null || (pm.direction === 'higher' ? p.v > bv : p.v < bv)) { front.push([x(p.t), y(p.v)]); bv = p.v; } });
    front.push([W - R, front[front.length - 1][1]]);
    svgEl(svg, 'path', { d: smooth(front), fill: 'none', stroke: 'var(--accent)', 'stroke-width': 2.2, 'stroke-opacity': .6 });
    pts.forEach(p => { const c = svgEl(svg, 'circle', { cx: x(p.t), cy: y(p.v), r: 3.6, fill: differs(p.e) ? '#f59e0b' : 'var(--accent)', 'fill-opacity': .75 }); svgEl(c, 'title', {}, p.e.method + ' · ' + p.e.date + ' · ' + pm.label + ' ' + fmt(pm, p.v)); });
    box.appendChild(svg);
    const legend = el('div', { class: 'legend' });
    const swatch = (c, round) => { const i = el('i'); i.style.background = c; if (round) i.style.borderRadius = '50%'; return i; };
    legend.appendChild(el('span', {}, [swatch('var(--accent)', true), 'Method (' + pm.label + ' by first release date)']));
    if (pts.some(p => differs(p.e))) legend.appendChild(el('span', {}, [swatch('#f59e0b', true), 'Sources report different values']));
    const ln = el('i'); ln.style.background = 'var(--accent)'; ln.style.opacity = .6; ln.style.height = '3px'; ln.style.borderRadius = '2px';
    legend.appendChild(el('span', {}, [ln, 'Best so far (' + (pm.direction === 'higher' ? 'higher' : 'lower') + ' is better)']));
    box.appendChild(legend);
  }

  // ---- downloads ---------------------------------------------------------------------
  function download(kind) {
    const rows = sorted(data.entries.filter(passes)); let blob, name;
    if (kind === 'json') { blob = new Blob([JSON.stringify({ benchmark: data.id, splits: Array.from(state.sel.split), sources: data.sources, entries: rows }, null, 1)], { type: 'application/json' }); name = data.id + '.json'; }
    else {
      const q = s => '"' + String(s == null ? '' : s).replace(/"/g, '""') + '"';
      const fids = Object.keys(data.facets || {});
      const lines = [['rank', 'method', 'date', 'inputs', 'split'].concat(data.metrics.map(m => m.id), fids, ['sources', 'paper', 'code']).join(',')];
      rows.forEach(e => lines.push([e.rank, q(e.method), e.date || '', q((e.modality || []).join('+')), e.split].concat(data.metrics.map(m => e.values[m.id] ? e.values[m.id].v : ''), fids.map(f => (e.tags && e.tags[f]) || ''), [q(e.sources.map(s => src(s.id).label).join('; ')), q(e.paper_url), q(e.code_url)]).join(',')));
      blob = new Blob([lines.join('\n')], { type: 'text/csv' }); name = data.id + '.csv';
    }
    const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = name; document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }
})();
