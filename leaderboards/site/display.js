// Small pure helpers for what the leaderboard pages show, kept apart from benchmark.js so they can be
// tested in plain Node (leaderboards/tests/display.test.js): short method names, the outlier rule of the
// best-over-time chart, which modality groups get their own colour, and the "best in this column" rule.
(function (root) {
  'use strict';

  // ---- short names ----------------------------------------------------------------------
  // Some entries are named by their full paper title. The page shows the part before the first ": ",
  // else the text cut at a word boundary (names up to 40 characters are left alone); the caller keeps
  // the full text in a tooltip.
  const NAME_MAX = 40, NAME_CUT = 37;

  function clip(s) {
    if (s.length <= NAME_MAX) return s;
    let cut = s.slice(0, NAME_CUT);
    const sp = cut.lastIndexOf(' ');
    if (sp >= 24) cut = cut.slice(0, sp);
    return cut.replace(/[\s,;:(\-–]+$/, '') + '…';
  }

  function shortName(text) {
    const t = String(text == null ? '' : text).replace(/\s+/g, ' ').trim();
    const m = /:\s/.exec(t);
    if (m && m.index >= 2) return clip(t.slice(0, m.index).trim());
    return clip(t);
  }

  const norm = s => String(s == null ? '' : s).toLowerCase().replace(/[^a-z0-9]+/g, '');

  // True when the paper's short name only repeats the method's name ("Flow4D" / "Flow4D: Leveraging ...",
  // "UniFlow-ssf" / "UniFlow: ..."), so the page can leave the paper line out.
  function repeatsMethod(method, paperTitle) {
    const a = norm(method), b = norm(shortName(paperTitle));
    if (!b) return true;
    if (a === b) return true;
    return b.length >= 3 && a.length >= 3 && (a.indexOf(b) >= 0 || b.indexOf(a) >= 0);
  }

  // ---- outliers of the best-over-time chart ----------------------------------------------
  // Tukey's far-out fences: a value is plotted outside the range when it lies more than 3 interquartile
  // ranges below the first or above the third quartile. That works for either direction of a metric (one
  // huge value of a lower-is-better metric, one tiny value of a higher-is-better one). The rule stays off
  // when there are too few values for quartiles to mean anything, when the middle half is one single
  // value, and when it would drop a quarter of the points or more (then the spread is real).
  const FENCE_K = 3, FENCE_MIN_N = 6, FENCE_MAX_SHARE = 0.25;

  function quantile(sorted, q) {
    const pos = (sorted.length - 1) * q, lo = Math.floor(pos), hi = Math.min(lo + 1, sorted.length - 1);
    return sorted[lo] + (sorted[hi] - sorted[lo]) * (pos - lo);
  }

  // {kept, dropped}: the items split by the fences of valueOf(item).
  function splitOutliers(items, valueOf) {
    const all = { kept: items.slice(), dropped: [] };
    if (items.length < FENCE_MIN_N) return all;
    const sorted = items.map(valueOf).sort((a, b) => a - b);
    const q1 = quantile(sorted, 0.25), q3 = quantile(sorted, 0.75), iqr = q3 - q1;
    if (!(iqr > 0)) return all;
    const lo = q1 - FENCE_K * iqr, hi = q3 + FENCE_K * iqr;
    const kept = [], dropped = [];
    items.forEach(it => { const v = valueOf(it); (v < lo || v > hi ? dropped : kept).push(it); });
    if (!dropped.length || dropped.length >= items.length * FENCE_MAX_SHARE) return all;
    return { kept, dropped };
  }

  // ---- modality groups and colours ------------------------------------------------------
  const MODALITY_ORDER = ['camera', 'lidar', 'radar'];
  const MODALITY_COLORS = {
    camera: '#0ea5e9', lidar: '#4f46e5', 'camera+lidar': '#16a34a', 'camera+radar': '#a855f7',
    'camera+lidar+radar': '#e11d48', radar: '#0d9488', 'lidar+radar': '#78716c',
  };
  const OTHER_COLOR = '#94a3b8';

  // One key per set of inputs, in a fixed order ("camera+lidar" whichever way the source listed them);
  // 'unknown' when the entry does not say.
  function modalityKey(list) {
    const have = new Set(list || []);
    const parts = MODALITY_ORDER.filter(m => have.has(m));
    (list || []).forEach(m => { if (parts.indexOf(m) < 0) parts.push(m); });
    return parts.length ? parts.join('+') : 'unknown';
  }

  // Which groups get a colour. Only groups that say what they use count, and a group needs at least 3
  // entries and 3% of those entries. Colours are used only when there are at least two such groups; the
  // page then shows a legend of just those. `colored` false means one colour and no legend.
  function modalityGroups(items, keyOf) {
    const count = {};
    let known = 0;
    items.forEach(it => { const k = keyOf(it); if (k !== 'unknown') { count[k] = (count[k] || 0) + 1; known++; } });
    const need = Math.max(3, Math.ceil(known * 0.03));
    const groups = Object.keys(count).filter(k => count[k] >= need).sort((a, b) => count[b] - count[a] || (a < b ? -1 : 1));
    return { colored: groups.length >= 2, groups, count };
  }

  function modalityColor(key, groups) {
    if (groups.indexOf(key) < 0) return OTHER_COLOR;
    return MODALITY_COLORS[key] || OTHER_COLOR;
  }

  // ---- "best in this column" -------------------------------------------------------------
  const roundTo = (v, decimals) => Number(v.toFixed(decimals == null ? 3 : decimals));

  // The best value of a column as displayed (rounded to the metric's decimals), so values that look equal
  // are all best. null when fewer than two methods have a value (nothing to compare).
  function bestValue(values, direction, decimals) {
    const r = values.filter(v => v != null && isFinite(v)).map(v => roundTo(v, decimals));
    if (r.length < 2) return null;
    return direction === 'higher' ? Math.max.apply(null, r) : Math.min.apply(null, r);
  }
  const isBest = (v, best, decimals) => best != null && v != null && roundTo(v, decimals) === best;

  // ---- chart axis ---------------------------------------------------------------------
  // Round tick values (1, 2 or 5 times a power of ten) inside [lo, hi], with the decimals to print them.
  function niceTicks(lo, hi, want) {
    const n = want || 4, range = hi - lo;
    if (!(range > 0)) return { ticks: [lo], decimals: 3 };
    const raw = range / n, mag = Math.pow(10, Math.floor(Math.log10(raw))), f = raw / mag;
    const step = (f < 1.5 ? 1 : f < 3 ? 2 : f < 7 ? 5 : 10) * mag;
    const decimals = Math.max(0, -Math.floor(Math.log10(step) + 1e-9));
    const ticks = [];
    for (let v = Math.ceil(lo / step - 1e-9) * step; v <= hi + step * 1e-9; v += step) ticks.push(Number(v.toFixed(decimals)));
    return { ticks, decimals };
  }

  // The unit worth printing next to a metric name: fractions, counts and plain scores have none.
  function unitText(metric) {
    const u = metric && metric.unit;
    if (!u || u === 'fraction' || u === 'count' || u === 'score') return '';
    return u === 'percent' ? '%' : u;
  }

  // "Dyn (lower is better)", "L2 3s (m, lower is better)", "Fl-all (%, lower is better)".
  function axisLabel(metric) {
    const u = unitText(metric);
    return metric.label + ' (' + (u ? u + ', ' : '') + (metric.direction === 'higher' ? 'higher' : 'lower') + ' is better)';
  }

  // ---- code links ------------------------------------------------------------------------
  // What a code link says about whose code it is. kind is "official", "unclear" (about the paper, but nothing
  // says who wrote it) or "community" (a fork or reimplementation); none when the link was never checked.
  // Returns the tooltip, the text next to the icon in the detail view and a CSS class for the icon.
  function codeKindInfo(kind, onGithub) {
    const where = onGithub ? ' on GitHub' : '';
    if (kind === 'official') return { tip: 'Official code' + where, text: 'Code', cls: 'official' };
    if (kind === 'community') return { tip: 'Community code' + where + ' (a reimplementation or fork, not by the authors)', text: 'Community code', cls: 'community' };
    if (kind === 'unclear') return { tip: 'Code' + where + ' (not confirmed as the authors’)', text: 'Code (author not confirmed)', cls: 'unclear' };
    return { tip: 'Code' + where, text: 'Code', cls: '' };
  }

  // The value of the "Code" filter for an entry.
  function codeAtom(entry) {
    if (!entry.code_url) return 'no';
    return entry.code_kind === 'official' || entry.code_kind === 'community' ? entry.code_kind : 'unclear';
  }

  // ---- the overview of all leaderboards --------------------------------------------------
  // The order of the areas normally comes from benchmarks.json ("areas"); this is the fallback.
  const AREA_ORDER = ['Detection and tracking', 'Segmentation and occupancy', 'Depth, flow and geometry', 'Prediction', 'Planning and driving', 'Localisation', 'Scene understanding'];
  const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

  // "LiDAR scene flow (five datasets)" -> "LiDAR scene flow": the task without a closing remark in brackets.
  function taskBase(task) { return String(task == null ? '' : task).replace(/\s*\([^)]*\)\s*$/, '').trim(); }

  // "2026-10-21" -> "Oct 2026"; '' for anything else.
  function monthLabel(date) {
    const m = /^(\d{4})-(\d{2})/.exec(String(date || ''));
    return m && +m[2] >= 1 && +m[2] <= 12 ? MONTHS[+m[2] - 1] + ' ' + m[1] : '';
  }

  // Two letters and a hue for a dataset, the same every time: "nuScenes" NS, "Waymo Open Dataset" WO,
  // "KITTI 2015" KI, "Argoverse 2" AR. Stands in for a logo.
  function datasetMark(name) {
    const words = String(name || '').match(/[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+/g) || [];
    let text = '?';
    if (words.length >= 2 && !/^\d+$/.test(words[1]) && words[1].length > 1) text = words[0][0] + words[1][0];
    else if (words.length) text = words[0].slice(0, 2);
    let h = 5381;
    for (let i = 0; i < String(name || '').length; i++) h = ((h * 33) ^ String(name).charCodeAt(i)) >>> 0;
    return { text: text.toUpperCase(), hue: h % 360 };
  }

  // The curve of the best result over time as an SVG path, drawn so that up always means better (a metric
  // where lower is better is flipped). progress: [[date, value], ...] from the build. null when there is no
  // curve to draw (fewer than two dates).
  function sparkline(progress, direction, w, h, pad) {
    const pts = (progress || []).map(p => ({ t: Date.parse(p[0]), v: p[1] })).filter(p => isFinite(p.t) && isFinite(p.v));
    if (pts.length < 2 || pts[pts.length - 1].t <= pts[0].t) return null;
    const t0 = pts[0].t, t1 = pts[pts.length - 1].t;
    const vs = pts.map(p => p.v), lo = Math.min.apply(null, vs), hi = Math.max.apply(null, vs), span = hi - lo || 1;
    const x = t => pad + (w - 2 * pad) * (t - t0) / (t1 - t0);
    const y = v => { const u = (v - lo) / span; return pad + (h - 2 * pad) * (1 - (direction === 'higher' ? u : 1 - u)); };
    const f = n => Math.round(n * 10) / 10;
    let line = '';
    pts.forEach((p, i) => { line += (i === 0 ? 'M' : 'H') + f(x(p.t)) + (i === 0 ? ',' : 'V') + f(y(p.v)); });
    const last = pts[pts.length - 1];
    return { line, area: line + 'V' + f(h - pad) + 'H' + f(x(t0)) + 'Z', end: [f(x(last.t)), f(y(last.v))],
      from: progress[0], to: progress[progress.length - 1] };
  }

  // Group the boards for the overview. mode "task" (the group is the task, the card shows the dataset) or
  // "dataset" (the opposite); sort "results", "newest" or "name" orders the cards inside a group. Groups are
  // ordered by area, then by how many results they hold.
  function groupBoards(boards, mode, sort, areaOrder) {
    const order = areaOrder && areaOrder.length ? areaOrder : AREA_ORDER;
    const byDataset = mode === 'dataset';
    const groups = new Map();
    boards.forEach(b => {
      const key = byDataset ? (b.family || b.dataset) : taskBase(b.task);
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(b);
    });
    const label = b => byDataset ? taskBase(b.task) : b.dataset;
    const cmp = {
      results: (a, b) => b.entries - a.entries || label(a).localeCompare(label(b)),
      newest: (a, b) => String(b.newest || '').localeCompare(String(a.newest || '')) || label(a).localeCompare(label(b)),
      name: (a, b) => label(a).localeCompare(label(b)),
    }[sort] || ((a, b) => b.entries - a.entries);
    const areaRank = a => { const i = order.indexOf(a); return i < 0 ? order.length : i; };
    const out = [];
    groups.forEach((items, title) => {
      items.sort(cmp);
      const count = {};
      items.forEach(b => { count[b.area || 'Other'] = (count[b.area || 'Other'] || 0) + 1; });
      const area = Object.keys(count).sort((a, b) => count[b] - count[a] || areaRank(a) - areaRank(b))[0];
      out.push({ title, area, items, total: items.reduce((s, b) => s + b.entries, 0), label });
    });
    out.sort((a, b) => areaRank(a.area) - areaRank(b.area) || b.total - a.total || a.title.localeCompare(b.title));
    return out;
  }

  const api = {
    shortName, repeatsMethod, splitOutliers, modalityKey, modalityGroups, modalityColor, OTHER_COLOR,
    MODALITY_COLORS, bestValue, isBest, niceTicks, unitText, axisLabel, codeKindInfo, codeAtom,
    AREA_ORDER, taskBase, monthLabel, datasetMark, sparkline, groupBoards,
  };
  root.LBDisplay = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
})(typeof window !== 'undefined' ? window : globalThis);
