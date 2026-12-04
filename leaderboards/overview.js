// The overview of all leaderboards (leaderboards/index.html): header with a few numbers, a toolbar (search, area,
// group by task or dataset, sort) and one card per leaderboard with its progress curve and best result.
// The grouping, the curve and the marks are plain functions in display.js (tested in Node); this file only
// builds the page. The choices are kept in the address (?q=&area=&by=&sort=) so a view can be shared.
(function () {
  'use strict';
  const D = LBDisplay;
  const SVG = 'http://www.w3.org/2000/svg';
  const state = { q: '', area: 'all', by: 'task', sort: 'results' };
  let index = null;

  function el(tag, props, kids) {
    const e = document.createElement(tag);
    Object.entries(props || {}).forEach(([k, v]) => { if (k === 'text') e.textContent = v; else if (k === 'class') e.className = v; else e.setAttribute(k, v); });
    (kids || []).forEach(c => e.appendChild(c));
    return e;
  }
  function svgEl(tag, attrs) {
    const e = document.createElementNS(SVG, tag);
    Object.entries(attrs || {}).forEach(([k, v]) => e.setAttribute(k, v));
    return e;
  }
  const areaOrder = () => (index.areas && index.areas.length ? index.areas : D.AREA_ORDER);
  const listed = () => index.benchmarks.filter(b => b.revealed);          // build.py: enough papers, and not a part of another board
  const matchesText = b => !state.q || [b.dataset, b.task, b.top && b.top.method, b.metric && b.metric.label].join(' ').toLowerCase().includes(state.q);

  // ---- the address ------------------------------------------------------------------------
  function readUrl() {
    const p = new URLSearchParams(location.search);
    state.q = (p.get('q') || '').trim().toLowerCase();
    state.area = p.get('area') || 'all';
    state.by = p.get('by') === 'dataset' ? 'dataset' : 'task';
    state.sort = ['results', 'newest', 'name'].indexOf(p.get('sort')) >= 0 ? p.get('sort') : 'results';
  }
  function writeUrl() {
    const p = new URLSearchParams();
    if (state.q) p.set('q', state.q);
    if (state.area !== 'all') p.set('area', state.area);
    if (state.by !== 'task') p.set('by', state.by);
    if (state.sort !== 'results') p.set('sort', state.sort);
    const s = p.toString();
    try { history.replaceState(null, '', location.pathname + (s ? '?' + s : '')); } catch (err) { /* a preview without history */ }
  }

  // ---- parts --------------------------------------------------------------------------------
  function renderStats() {
    const boards = listed(), box = document.getElementById('stats');
    box.textContent = '';
    const results = boards.reduce((s, b) => s + b.entries, 0);
    const stats = [[boards.length, 'leaderboards'], [results.toLocaleString('en-US'), 'results']];
    if (index.papers > 0) stats.push([index.papers.toLocaleString('en-US'), 'papers']);        // each paper once (build.py)
    stats.forEach(([n, t]) => box.appendChild(el('span', {}, [el('b', { text: String(n) }), document.createTextNode(' ' + t)])));
    if (index.generated) box.appendChild(el('span', { class: 'when', text: 'Updated ' + (D.monthLabel(index.generated) || index.generated) }));
  }

  function renderAreas() {
    const box = document.getElementById('areas');
    box.textContent = '';
    const base = listed().filter(matchesText), counts = {};
    base.forEach(b => { counts[b.area || 'Other'] = (counts[b.area || 'Other'] || 0) + 1; });
    const order = areaOrder(), rank = a => order.indexOf(a) < 0 ? order.length : order.indexOf(a);
    const names = Object.keys(counts).sort((a, b) => rank(a) - rank(b) || a.localeCompare(b));
    const chip = (key, label, n) => {
      const b = el('button', { type: 'button', class: 'chip' + (state.area === key ? ' on' : ''), 'aria-pressed': state.area === key ? 'true' : 'false' }, [document.createTextNode(label), el('small', { text: String(n) })]);
      b.onclick = () => { state.area = key; update(); };
      return b;
    };
    box.appendChild(chip('all', 'All', base.length));
    names.forEach(a => box.appendChild(chip(a, a, counts[a])));
  }

  // The card's picture is the board's own best-over-time chart in small: the same points, the same outlier rule,
  // the same curve and the same dot colours (D.plotModel, as on the board page), without axes.
  const MINI = { W: 136, H: 34, L: 2, R: 3, T: 3, B: 3, PADX: 3 };
  function miniChart(b) {
    const svg = svgEl('svg', { class: 'spark', viewBox: '0 0 ' + MINI.W + ' ' + MINI.H, width: MINI.W, height: MINI.H, role: 'img' });
    const dir = b.metric && b.metric.direction;
    const pts = (b.points || []).map(p => ({ t: Date.parse(p[0]), v: p[1], k: p[2] || 'unknown' })).filter(p => isFinite(p.t) && isFinite(p.v));
    const m = D.plotModel(pts, dir, MINI);
    if (!m) return { svg, span: '' };
    const mg = D.modalityGroups(m.pts, p => p.k);
    const colorOf = p => (mg.colored ? D.modalityColor(p.k, mg.groups) : 'var(--accent)');
    svg.setAttribute('aria-label', (b.metric ? b.metric.label : 'Result') + ' of the methods over time, from ' + D.monthLabel(new Date(m.t0).toISOString()) + ' to ' + D.monthLabel(new Date(m.t1).toISOString()) + ' (' + (dir === 'higher' ? 'higher' : 'lower') + ' is better)');
    svg.appendChild(svgEl('path', { class: 'line', d: m.curve, style: mg.colored ? 'stroke: currentColor; stroke-opacity: .3' : '' }));
    m.pts.slice().sort((a, c) => (colorOf(c) === D.OTHER_COLOR) - (colorOf(a) === D.OTHER_COLOR)).forEach(p => {
      svg.appendChild(svgEl('circle', { class: 'dot', cx: Math.round(m.x(p.t) * 10) / 10, cy: Math.round(m.y(p.v) * 10) / 10, r: 1.7, fill: colorOf(p) }));
    });
    const y0 = new Date(m.t0).getUTCFullYear(), y1 = new Date(m.t1).getUTCFullYear();
    return { svg, span: y0 === y1 ? String(y0) : y0 + '–' + y1 };
  }

  function card(b, group) {
    const title = group.label(b);
    const mark = D.datasetMark(b.dataset);
    const a = el('a', { class: 'ovcard', href: 'benchmark.html?id=' + encodeURIComponent(b.id) });
    const m = el('span', { class: 'dsmark', text: mark.text, 'aria-hidden': 'true' });
    m.style.setProperty('--h', mark.hue);
    const names = el('div', { class: 'names' }, [el('div', { class: 'title', text: title })]);
    // under the title: the full task when it has a remark, or in the dataset view the dataset variant
    const sub = b.variants && b.variants.length > 1 ? b.variants.map(v => v.label).join(' · ') : state.by === 'task' ? D.taskRemark(b.task) : (b.family && b.dataset !== b.family ? b.dataset : '');
    if (sub) names.appendChild(el('div', { class: 'sub', text: sub }));
    const top = el('div', { class: 'row1' }, [m, names]);
    a.appendChild(top);

    const mid = el('div', { class: 'mid' });
    const best = el('div', { class: 'best' });
    if (b.top) {
      const dir = b.metric ? (b.metric.direction === 'higher' ? '↑' : '↓') : '';
      best.appendChild(el('div', { class: 'metric', text: (b.metric ? b.metric.label : '') + ' ' + dir, title: b.metric ? (b.metric.direction === 'higher' ? 'Higher is better' : 'Lower is better') : '' }));
      best.appendChild(el('div', { class: 'val', text: b.top.value.toFixed(b.top.decimals == null ? 3 : b.top.decimals) }));
      const nm = el('div', { class: 'method', text: D.shortName(b.top.method) });
      if (nm.textContent !== b.top.method) nm.title = b.top.method;
      best.appendChild(nm);
    }
    mid.appendChild(best);
    const chart = miniChart(b);
    const side = el('div', { class: 'curve' }, [chart.svg]);
    if (chart.span) side.appendChild(el('div', { class: 'span', text: chart.span }));
    mid.appendChild(side);
    a.appendChild(mid);

    const foot = el('div', { class: 'foot' }, [el('span', { text: b.entries.toLocaleString('en-US') + ' results' })]);
    if (b.informal) foot.appendChild(el('span', { class: 'tag', text: 'From papers', title: 'No public leaderboard: the results are read from the papers\u2019 tables' }));
    else if (b.newest) foot.appendChild(el('span', { text: 'Latest ' + D.monthLabel(b.newest) }));
    a.appendChild(foot);
    return a;
  }

  function render() {
    const box = document.getElementById('groups');
    box.textContent = '';
    const shown = listed().filter(matchesText).filter(b => state.area === 'all' || (b.area || 'Other') === state.area);
    if (!shown.length) {
      box.appendChild(el('p', { class: 'muted empty', text: 'No leaderboard matches. Try fewer words, or choose All.' }));
      return;
    }
    D.groupBoards(shown, state.by, state.sort, areaOrder()).forEach(g => {
      const head = el('div', { class: 'grp' }, [el('h3', { text: g.short, title: g.title }), el('span', { class: 'count', text: g.items.length + (g.items.length === 1 ? ' leaderboard' : ' leaderboards') })]);
      const grid = el('div', { class: 'cards' });
      g.items.forEach(b => grid.appendChild(card(b, g)));
      box.appendChild(el('section', { class: 'group' }, [head, grid]));
    });
  }

  function syncControls() {
    document.getElementById('q').value = state.q;
    document.getElementById('sort').value = state.sort;
    document.querySelectorAll('#by button').forEach(b => { const on = b.dataset.by === state.by; b.classList.toggle('on', on); b.setAttribute('aria-pressed', on ? 'true' : 'false'); });
  }
  function update() { writeUrl(); syncControls(); renderAreas(); render(); }

  fetch('data/index.json').then(r => { if (!r.ok) throw 0; return r.json(); }).then(d => {
    index = d;
    readUrl();
    if (state.area !== 'all' && !listed().some(b => (b.area || 'Other') === state.area)) state.area = 'all';
    renderStats();
    document.getElementById('q').addEventListener('input', ev => { state.q = ev.target.value.trim().toLowerCase(); update(); });
    document.getElementById('sort').addEventListener('change', ev => { state.sort = ev.target.value; update(); });
    document.querySelectorAll('#by button').forEach(b => { b.onclick = () => { state.by = b.dataset.by; update(); }; });
    update();
    const active = document.querySelector('.topbar a.active');            // on a phone the menu scrolls: show the current page
    if (active && active.scrollIntoView) active.scrollIntoView({ inline: 'center', block: 'nearest' });
  }).catch(() => {
    document.getElementById('groups').textContent = 'Could not load the leaderboards.';
  });
})();
