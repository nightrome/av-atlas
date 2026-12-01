// The overview of all leaderboards (leaderboards/index.html): header with a few numbers, a toolbar (search, area,
// group by task or dataset, sort) and one card per leaderboard with its progress curve and best result.
// The grouping, the curve and the marks are plain functions in display.js (tested in Node); this file only
// builds the page. The choices are kept in the address (?q=&area=&by=&sort=) so a view can be shared.
(function () {
  'use strict';
  const D = LBDisplay;
  const SVG = 'http://www.w3.org/2000/svg';
  const MIN_ENTRIES = 5;                          // smaller boards are not listed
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
  const listed = () => index.benchmarks.filter(b => b.entries >= MIN_ENTRIES);
  const isOfficial = b => (b.sources || []).some(s => (index.sources[s] || {}).kind === 'official');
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
    const results = boards.reduce((s, b) => s + b.entries, 0), official = boards.filter(isOfficial).length;
    [[boards.length, 'leaderboards'], [results.toLocaleString('en-US'), 'results'], [official, 'with the organisers’ own leaderboard']]
      .forEach(([n, t]) => box.appendChild(el('span', {}, [el('b', { text: String(n) }), document.createTextNode(' ' + t)])));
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

  function sparkle(b) {
    const w = 112, h = 40, c = D.sparkline(b.progress, b.metric && b.metric.direction, w, h, 3);
    const svg = svgEl('svg', { class: 'spark', viewBox: '0 0 ' + w + ' ' + h, width: w, height: h, role: 'img' });
    if (!c) return svg;
    const dir = b.metric && b.metric.direction === 'higher' ? 'rising' : 'falling';
    svg.setAttribute('aria-label', 'Best ' + (b.metric ? b.metric.label : 'result') + ' over time, from ' + c.from[1] + ' in ' + D.monthLabel(c.from[0]) + ' to ' + c.to[1] + ' in ' + D.monthLabel(c.to[0]) + ' (' + dir + ' is better)');
    svg.appendChild(svgEl('path', { class: 'area', d: c.area }));
    svg.appendChild(svgEl('path', { class: 'line', d: c.line }));
    svg.appendChild(svgEl('circle', { class: 'end', cx: c.end[0], cy: c.end[1], r: 2.8 }));
    return svg;
  }

  function card(b, group) {
    const title = group.label(b);
    const mark = D.datasetMark(b.dataset);
    const a = el('a', { class: 'ovcard', href: 'benchmark.html?id=' + encodeURIComponent(b.id) });
    const m = el('span', { class: 'mark', text: mark.text, 'aria-hidden': 'true' });
    m.style.setProperty('--h', mark.hue);
    const names = el('div', { class: 'names' }, [el('div', { class: 'title', text: title })]);
    // under the title: the full task when it has a remark, or in the dataset view the dataset variant
    const sub = state.by === 'task' ? (D.taskBase(b.task) !== b.task ? b.task : '') : (b.family && b.dataset !== b.family ? b.dataset : '');
    if (sub) names.appendChild(el('div', { class: 'sub', text: sub }));
    const top = el('div', { class: 'row1' }, [m, names]);
    if (isOfficial(b)) top.appendChild(el('span', { class: 'badge', text: 'Official', title: 'Includes the organisers’ own leaderboard' }));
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
    const side = el('div', { class: 'curve' }, [sparkle(b)]);
    if (b.progress && b.progress.length > 1) {
      const y0 = b.progress[0][0].slice(0, 4), y1 = b.progress[b.progress.length - 1][0].slice(0, 4);
      side.appendChild(el('div', { class: 'span', text: y0 === y1 ? y0 : y0 + '–' + y1 }));
    }
    mid.appendChild(side);
    a.appendChild(mid);

    const foot = el('div', { class: 'foot' }, [el('span', { text: b.entries.toLocaleString('en-US') + ' results' })]);
    if (b.newest) foot.appendChild(el('span', { text: 'Latest ' + D.monthLabel(b.newest) }));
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
      const head = el('div', { class: 'grp' }, [el('h3', { text: g.title }), el('span', { class: 'count', text: g.items.length + (g.items.length === 1 ? ' leaderboard' : ' leaderboards') })]);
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
